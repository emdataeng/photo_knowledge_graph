"""
Tag the persons in each photo, and enter their details, in a small local window (Tkinter).
Tags and persons live in the Neo4j graph: the tool reads and writes the graph directly (ADR 0016).

Run (from the project root):
    .venv\\Scripts\\python tools\\tag_photos.py --folder <folder with photos> --db test|real
Test example (the fixtures are scanned with source_ref "test:fixtures", not a drive serial):
    .venv\\Scripts\\python tools\\tag_photos.py --folder tests\\fixtures --db test --source-ref test:fixtures

- The folder must be inside a scanned storage location; the tool finds it via StorageLocation.source_ref
  (ADR 0010). No hashing here: files are matched to the graph by file_id (ADR 0006), computed with the
  scanner's own functions. Files not in the graph, or changed since the scan, are shown greyed out.
- Photos tab: one row per Photo; type persons separated by ";" and press Enter. ADR 0014.
- Persons tab: every Person in the graph; edit first/last name and birth date. ADR 0015.
- Save (button or Ctrl+S) writes all changes in ONE transaction: all or nothing. New person_ids come from a
  counter in the graph, so a deleted person_id is never reused (ADR 0018).
- After each Save all tags are backed up to data\\<db>\\tags_backup\\<UTC time>\\ (five CSVs that
  restore_tags.cypher reads); unchanged backups are skipped, the last 30 are kept (ADR 0017).
- Scan button: scan -> verify -> load for the whole location, only this folder, or a new location, then the
  folder is read again (ADR 0016 §4, ADR 0022; the steps are run by scan_runner.py).
- Notices (ADR 0023): a yellow bar when the location has missing Files; on a photo that REPLACES a tagged photo,
  "same picture" (move or copy the tags, decided by the graph) or "different picture", saved with the next Save.

The Cypher queries are in neo4j_scripts/tag_photos/ (one query per file, ADR 0016).
Full documentation: tools/tag_photos.md.
Privacy: everything runs locally. The terminal shows counts only, never paths or names.
"""

import argparse
import copy
import csv
import hashlib
import os
import queue
import re
import shutil
import sys
import threading
import time
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tkinter import messagebox, ttk

from neo4j.exceptions import Neo4jError, ServiceUnavailable
from PIL import Image, ImageOps, ImageTk

# Reuse the scanner's file walk, file_id and source_ref, so the IDs here are exactly the IDs in the graph.
# Importing scan_photos also registers the HEIC plugin (ADR 0013).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from scan_photos import detect_source_ref, find_images, make_file_id, slugify  # noqa: E402
# Connection code shared with scan_photos.py (graph_db.py in the project root).
from graph_db import DATABASE_NAME, DATABASES, connect, read_neo4j_auth, run_read  # noqa: E402,F401
# The Scan button's scan -> verify -> load (scan_runner.py in the project root, ADR 0022).
import scan_runner  # noqa: E402

QUERY_DIR = PROJECT_ROOT / "neo4j_scripts" / "tag_photos"
QUERY_NAMES = ["read_locations", "read_folder", "read_persons", "read_counter", "read_missing", "save_replaces",
               "save_counter", "save_persons", "delete_faces", "save_faces", "delete_persons",
               "recompute_person_count", "recompute_ages",
               "export_persons", "export_faces", "export_detected_in", "export_of_person", "export_counters"]
# Backup after Save (ADR 0017, 0018): data\<db>\tags_backup\<UTC time>\<table>.csv, the files restore_tags.cypher reads.
BACKUP_TABLES = ["persons", "faces", "detected_in", "of_person", "counters"]
BACKUP_KEEP = 30
BACKUP_TIME_FORMAT = "%Y%m%dT%H%M%SZ"  # same format as scan_id (ADR 0012)
BACKUP_NAME = re.compile(r"^\d{8}T\d{6}Z$")  # only folders named like this are backups (counted, pruned)
NAME_SEPARATOR = ";"
MANUAL = "manual"
# Replaced-photo decisions (ADR 0023): REPLACES.tags_decision value -> text in the window.
DECISION_TEXT = {"moved": "same picture, tags moved", "copied": "same picture, tags copied",
                 "kept": "different picture, kept separate"}

REASON_NO_LOCATION = ("This folder is not inside any scanned storage location. Use the Scan button to add it "
                      "as a new location.")
REASON_NOT_SCANNED = "Not scanned yet: this file is not in the graph. Use the Scan button before tagging."
REASON_CHANGED = "Changed since the last scan (file size differs). Use the Scan button before tagging."
REASON_UNREADABLE = "This file cannot be read."
# Shown after the file name of a greyed-out row.
KIND_LABEL = {"no_location": "location not scanned", "not_scanned": "not scanned", "changed": "changed",
              "unreadable": "unreadable"}


# ---------------------------------------------------------------------------
# Names
# ---------------------------------------------------------------------------
def clean_name(name):
    """'  Ana   Test ' -> 'Ana Test'."""
    return re.sub(r"\s+", " ", name).strip()


def name_key(name):
    """Key for comparing names: ignores upper/lower case."""
    return clean_name(name).casefold()


def parse_names(text):
    """'Ana Test; bruno test;ana test' -> ['Ana Test', 'bruno test'] (duplicates ignoring case dropped)."""
    names, seen = [], set()
    for part in text.split(NAME_SEPARATOR):
        name = clean_name(part)
        if name and name_key(name) not in seen:
            seen.add(name_key(name))
            names.append(name)
    return names


def split_fullname(fullname):
    """'Maria del Carmen' -> ('Maria', 'del Carmen'): first word / the rest. Only a pre-fill."""
    first, _, last = fullname.partition(" ")
    return first, last


def birth_date_problem(text):
    """None if text is '' or a valid past date YYYY-MM-DD, else a short explanation."""
    if text == "":
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return "Use the format YYYY-MM-DD (e.g. 1985-03-02), or leave it empty."
    try:
        value = date.fromisoformat(text)
    except ValueError:
        return "This date does not exist."
    if value > date.today():
        return "The birth date is in the future."
    return None


def id_number(person_id):
    return int(person_id[1:])


def make_face_id(photo_id, person_id):
    """ADR 0015: SHA-256 of 'photo_id/person_id', so the same tag always gets the same Face."""
    return hashlib.sha256(f"{photo_id}/{person_id}".encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Connection and queries
# ---------------------------------------------------------------------------
def load_queries():
    """{name: Cypher text}. All files are read at start, so a missing one stops the tool at once."""
    missing = [n for n in QUERY_NAMES if not (QUERY_DIR / f"{n}.cypher").exists()]
    if missing:
        raise FileNotFoundError(f"missing query file(s) in neo4j_scripts/tag_photos/: {', '.join(missing)}")
    return {n: (QUERY_DIR / f"{n}.cypher").read_text(encoding="utf-8") for n in QUERY_NAMES}


# ---------------------------------------------------------------------------
# Storage location of the folder (ADR 0010, 0016)
# ---------------------------------------------------------------------------
def split_ref(ref):
    """'vol:1A2B-3C4D:/Photos/2019' -> ('vol', '1A2B-3C4D', ['Photos', '2019']); None if not in that form."""
    parts = (ref or "").split(":", 2)
    if len(parts) != 3 or not parts[2].startswith("/"):
        return None
    return parts[0], parts[1], [p for p in parts[2].split("/") if p]


def find_location(own_ref, locations, exact):
    """(location, levels up from the folder to the location root, warning or None).
    exact=True (--source-ref given): the folder is the location root with exactly this source_ref.
    Otherwise: the location whose folder contains this folder, on the same drive; folder names are
    compared ignoring case (as Windows does), whole names only (/Photos does not contain /Photos2)."""
    if not own_ref:
        return None, 0, None
    if exact:
        match = [loc for loc in locations if loc["source_ref"] == own_ref]
        return (match[0], 0, None) if match else (None, 0, None)
    own = split_ref(own_ref)
    if own is None:
        return None, 0, None
    candidates = []
    for loc in locations:
        ref = split_ref(loc["source_ref"])
        if ref is None or ref[0] != own[0] or ref[1].casefold() != own[1].casefold():
            continue
        loc_parts, own_parts = ref[2], own[2]
        if len(loc_parts) <= len(own_parts) and \
                [p.casefold() for p in loc_parts] == [p.casefold() for p in own_parts[:len(loc_parts)]]:
            candidates.append((len(loc_parts), loc, len(own_parts) - len(loc_parts)))
    if not candidates:
        return None, 0, None
    candidates.sort(key=lambda c: c[0])
    _depth, loc, up = candidates[-1]
    warning = None
    if len(candidates) > 1:
        warning = ("this folder is inside more than one storage location (nested locations); "
                   "using the innermost one")
    return loc, up, warning


def check_new_location(name, own_ref, locations, exact):
    """Refusal text for a new location for the open folder, or None when allowed (ADR 0022 §5).
    own_ref: the folder's source_ref; exact: True in test mode (--source-ref given)."""
    name = clean_name(name)
    if not name:
        return "Type a name for the new location."
    try:
        storage_id = slugify(name)
    except ValueError:
        return "The name must contain at least one letter or digit."
    taken = next((loc for loc in locations if loc["storage_id"] == storage_id), None)
    if taken:
        return (f"The name gives the ID '{storage_id}', which the location '{taken['name']}' already uses. "
                "Choose another name.")
    if not own_ref:
        return ("The drive of this folder could not be identified (no source_ref), so this tool could never "
                "find the location again (ADR 0010).")
    if exact:
        return None
    own = split_ref(own_ref)
    if own is None:
        return "The source_ref of this folder is not in the form kind:id:/folder (ADR 0010)."
    for loc in locations:
        ref = split_ref(loc["source_ref"])
        if ref is None or ref[0] != own[0] or ref[1].casefold() != own[1].casefold():
            continue
        if len(ref[2]) > len(own[2]) and \
                [p.casefold() for p in ref[2][:len(own[2])]] == [p.casefold() for p in own[2]]:
            return (f"This folder contains the location '{loc['name']}'. Nested locations would give its files "
                    "two File nodes (false duplicates, ADR 0016). Choose a folder that contains no location.")
    return None


def scan_command_for(db, folder, info, choice, name="", location_type="", source_ref=None):
    """The scanner command for a choice of the Scan dialog (ADR 0022 §5):
    'whole' = the whole location of the folder, 'folder' = only the open folder (--scope),
    'new' = the open folder as a new location with this name and type."""
    if choice == "new":
        return scan_runner.scan_command(db, folder, clean_name(name), location_type.strip(), None, source_ref)
    loc = info["location"]
    scope = folder if choice == "folder" else None
    return scan_runner.scan_command(db, info["root"], loc["name"], loc.get("type") or "", scope, source_ref)


# ---------------------------------------------------------------------------
# Reading the folder from the graph
# ---------------------------------------------------------------------------
def read_folder(driver, queries, folder, location, up):
    """Rows for the window: {row_id: row}. Row kinds:
    'photo' (scanned, taggable; one row per Photo, copies grouped), or a greyed-out file row:
    'no_location', 'not_scanned', 'changed', 'unreadable' (one row per file)."""
    paths = find_images(folder)
    rows, file_rows = {}, []
    if location is None:
        file_rows = [(p, "no_location", REASON_NO_LOCATION) for p in paths]
    else:
        root = folder
        for _ in range(up):
            root = root.parent
        file_ids = {make_file_id(location["storage_id"], p.relative_to(root).as_posix()): p for p in paths}
        found = {r["file_id"]: r for r in run_read(driver, queries["read_folder"], file_ids=list(file_ids))}
        for fid, path in file_ids.items():
            rec = found.get(fid)
            if rec is None:
                file_rows.append((path, "not_scanned", REASON_NOT_SCANNED))
                continue
            try:
                size = path.stat().st_size
            except OSError:
                file_rows.append((path, "unreadable", REASON_UNREADABLE))
                continue
            if size != rec["size_bytes"]:
                file_rows.append((path, "changed", REASON_CHANGED))
                continue
            rid = "ph:" + rec["photo_id"]
            if rid not in rows:
                manual, fixed = [], []
                for face in rec["faces"]:
                    if face["model"] == MANUAL and face["person_ids"]:
                        manual.append(face["person_ids"][0])
                    else:
                        fixed.append(face)  # not manual (e.g. Immich, later) or no person yet: read-only
                # Replacements still to decide (ADR 0023). They belong to the Photo, so every File of it returns
                # the same list: taken once. Only persons of tags with a Person count.
                replaces = []
                for r in rec["replaces"]:
                    pids = [pid for pid in r["old_person_ids"] if pid]
                    if pids:
                        replaces.append({**r, "old_person_ids": pids})
                rows[rid] = {"kind": "photo", "photo_id": rec["photo_id"], "paths": [],
                             "manual": manual, "fixed": fixed, "replaces": replaces, "reason": ""}
            rows[rid]["paths"].append(path)
    for i, (path, kind, reason) in enumerate(file_rows):
        rows[f"file:{i}"] = {"kind": kind, "photo_id": None, "paths": [path],
                             "manual": [], "fixed": [], "replaces": [], "reason": reason}
    return rows


def read_persons(driver, queries):
    """{person_id: person} from the graph. birth_date as 'YYYY-MM-DD' or ''."""
    persons = {}
    for r in run_read(driver, queries["read_persons"]):
        persons[r["person_id"]] = {
            "person_id": r["person_id"], "fullname": r["fullname"] or "",
            "first_name": r["first_name"] or "", "last_name": r["last_name"] or "",
            "birth_date": r["birth_date"] or "", "faces": r["faces"], "links": r["links"]}
    return persons


# ---------------------------------------------------------------------------
# Tag session: the tags and persons as shown, compared with what was read (no window code here,
# so it can be tested without a window)
# ---------------------------------------------------------------------------
EDITABLE = ("fullname", "first_name", "last_name", "birth_date")


class TagSession:
    def __init__(self, rows, persons, counter_last=0):
        self.rows = rows
        self.persons = persons
        self.counter_last = counter_last  # highest person_id number ever handed out (ADR 0018)
        self.persons_orig = copy.deepcopy(persons)
        # Names shown alphabetically on open (the graph returns them in no particular order).
        self.tags = {rid: sorted(row["manual"], key=lambda pid: name_key(persons[pid]["fullname"]))
                     for rid, row in rows.items() if row["kind"] == "photo"}
        self.tags_orig = copy.deepcopy(self.tags)
        self.deleted = set()  # person_ids read from the graph and deleted here
        in_folder = {}
        for row in rows.values():
            for pid in row["manual"] + [p for f in row["fixed"] for p in f["person_ids"]]:
                in_folder[pid] = in_folder.get(pid, 0) + 1
        # Faces of each person on photos that are NOT in this folder (they don't change here).
        self.outside = {pid: p["faces"] - in_folder.get(pid, 0) for pid, p in persons.items()}
        self.fixed_count = {}
        for row in rows.values():
            for f in row["fixed"]:
                for pid in f["person_ids"]:
                    self.fixed_count[pid] = self.fixed_count.get(pid, 0) + 1
        # Replaced-photo decisions not saved yet (ADR 0023), in the order they were made:
        # {(rid, old_photo_id, file_id): {"entry", "decision", "before" (the row's tags before it)}}
        self.decisions = {}

    # --- replaced photos (ADR 0023) ------------------------------------------
    @staticmethod
    def replace_key(rid, entry):
        return rid, entry["old_photo_id"], entry["file_id"]

    def replacements(self, rid):
        return self.rows[rid].get("replaces", [])

    def decision(self, rid, entry):
        """'moved' / 'copied' / 'kept' when decided here (not saved yet), else None."""
        d = self.decisions.get(self.replace_key(rid, entry))
        return d["decision"] if d else None

    def pending(self, rid):
        """Replacements of this row still to decide."""
        return [e for e in self.replacements(rid) if self.decision(rid, e) is None]

    def rows_to_decide(self):
        """How many photo rows still have a replacement to decide (the notice line, H1)."""
        return sum(1 for rid in self.rows if self.pending(rid))

    def old_person_ids(self, entry):
        """The old Photo's persons, alphabetically (as names are shown on open)."""
        return sorted((pid for pid in entry["old_person_ids"] if pid in self.persons),
                      key=lambda pid: name_key(self.persons[pid]["fullname"]))

    def old_names_text(self, entry):
        return "; ".join(self.persons[pid]["fullname"] for pid in self.old_person_ids(entry))

    def decide(self, rid, entry, same):
        """Answer for one replacement. same=True: same picture, the old Photo's persons are added to this row's
        tags; moved when the old Photo has no File, copied when it still has one (decided by the graph).
        same=False: different picture, kept separate. Returns the decision, or None if not possible."""
        key = self.replace_key(rid, entry)
        if not self.editable(rid) or key in self.decisions or entry not in self.replacements(rid):
            return None
        decision = "kept" if not same else ("copied" if entry["old_has_file"] else "moved")
        self.decisions[key] = {"entry": entry, "decision": decision, "before": list(self.tags[rid])}
        if same:
            self.tags[rid] = self.tags[rid] + [pid for pid in self.old_person_ids(entry) if pid not in self.tags[rid]]
        return decision

    def undo(self, rid, entry):
        """Drop a decision not saved yet: the row's tags go back to what they were before it. Decisions made
        later on the same row are dropped too (their tags were added on top). Returns True if undone."""
        key = self.replace_key(rid, entry)
        if key not in self.decisions:
            return False
        keys = list(self.decisions)
        later = [k for k in keys[keys.index(key):] if k[0] == rid]
        self.tags[rid] = self.decisions[key]["before"]
        for k in later:
            del self.decisions[k]
        return True

    def moved_away(self, pid):
        """Faces of this person on old Photos that a pending 'moved' decision deletes on Save."""
        return sum(1 for d in self.decisions.values()
                   if d["decision"] == "moved" and pid in d["entry"]["old_person_ids"])

    # --- reading -----------------------------------------------------------
    def editable(self, rid):
        return self.rows[rid]["kind"] == "photo"

    def names_text(self, rid):
        return "; ".join(self.persons[pid]["fullname"] for pid in self.tags.get(rid, []))

    def fixed_text(self, rid):
        """Faces not tagged by hand (read-only here): their persons, or 'unknown'."""
        names = []
        for f in self.rows[rid]["fixed"]:
            names += [self.persons[p]["fullname"] for p in f["person_ids"] if p in self.persons] or ["unknown"]
        return "; ".join(names)

    def usage(self, pid):
        """Number of photos the person is in: outside this folder (minus old Photos whose tags are moved away)
        + tags here + read-only faces here."""
        here = sum(1 for pids in self.tags.values() if pid in pids)
        return self.outside.get(pid, 0) - self.moved_away(pid) + here + self.fixed_count.get(pid, 0)

    def find_by_name(self, name):
        key = name_key(name)
        return next((pid for pid, p in self.persons.items() if name_key(p["fullname"]) == key), None)

    def tags_changed(self, rid):
        """The order of names in a photo does not matter, only which persons."""
        return set(self.tags[rid]) != set(self.tags_orig[rid])

    def is_dirty(self):
        if self.deleted or self.decisions or any(self.tags_changed(rid) for rid in self.tags):
            return True
        if set(self.persons) != set(self.persons_orig):
            return True
        return any(self.persons[pid][k] != self.persons_orig[pid][k] for pid in self.persons for k in EDITABLE)

    # --- editing -----------------------------------------------------------
    def next_person_id(self):
        """Counter in the graph, highest person_id in the graph, IDs created here: + 1 (ADR 0018)."""
        known = set(self.persons) | set(self.persons_orig) | self.deleted
        highest = max([self.counter_last] + [id_number(pid) for pid in known])
        return f"p{highest + 1:04d}"

    def create_person(self, fullname):
        pid = self.next_person_id()
        first, last = split_fullname(fullname)
        self.persons[pid] = {"person_id": pid, "fullname": fullname, "first_name": first, "last_name": last,
                             "birth_date": "", "faces": 0, "links": 0}
        return pid

    def set_names(self, rid, text):
        """Apply the typed names to a photo row; unknown names become new persons. True if changed."""
        if not self.editable(rid):
            return False
        pids = []
        for name in parse_names(text):
            pid = self.find_by_name(name) or self.create_person(name)
            if pid not in pids:
                pids.append(pid)
        if pids == self.tags[rid]:
            return False
        self.tags[rid] = pids
        return True

    def update_person(self, pid, fullname, first, last, birth):
        """Apply edited fields; returns an error text, or None when accepted."""
        p = self.persons[pid]
        fullname, first, last, birth = clean_name(fullname), clean_name(first), clean_name(last), birth.strip()
        if not fullname:
            return "The full name cannot be empty."
        if NAME_SEPARATOR in fullname:
            return f"A name cannot contain '{NAME_SEPARATOR}'."
        other = self.find_by_name(fullname)
        if other is not None and other != pid:
            return f"{other} already has this name. Merging two persons is not supported yet."
        if not first:
            return "The first name cannot be empty."
        problem = birth_date_problem(birth)
        if problem:
            return problem
        if fullname != p["fullname"] and (first, last) == split_fullname(p["fullname"]):
            first, last = split_fullname(fullname)  # still the automatic split: re-split the new name
        p.update(fullname=fullname, first_name=first, last_name=last, birth_date=birth)
        return None

    def can_delete(self, pid):
        """Only when nothing points to the person: no tag anywhere, no other relationship in the graph."""
        p = self.persons[pid]
        return self.usage(pid) == 0 and p["links"] - p["faces"] == 0

    def delete_person(self, pid):
        if not self.can_delete(pid):
            return False
        if pid in self.persons_orig:
            self.deleted.add(pid)
        del self.persons[pid]
        return True

    # --- what Save sends ---------------------------------------------------
    def changes(self):
        """Differences between the window and what was read from the graph, as query parameters."""
        new_ids = sorted((pid for pid in self.persons if pid not in self.persons_orig), key=id_number)
        changed = [pid for pid in self.persons if pid in self.persons_orig
                   and any(self.persons[pid][k] != self.persons_orig[pid][k] for k in EDITABLE)]
        # Empty last_name / birth_date go as None: SET with null removes the property, as a restore from
        # a backup does with an empty CSV cell, so "unknown" is always "no property".
        persons = [{"person_id": pid, "fullname": self.persons[pid]["fullname"],
                    "first_name": self.persons[pid]["first_name"],
                    "last_name": self.persons[pid]["last_name"] or None,
                    "birth_date": self.persons[pid]["birth_date"] or None}
                   for pid in new_ids + changed]
        removed, added = [], []
        for rid in self.tags:
            photo_id = self.rows[rid]["photo_id"]
            before, now = set(self.tags_orig[rid]), set(self.tags[rid])
            removed += [make_face_id(photo_id, pid) for pid in sorted(before - now)]
            added += [{"face_id": make_face_id(photo_id, pid), "photo_id": photo_id, "person_id": pid}
                      for pid in sorted(now - before)]
        # Replaced photos (ADR 0023): the persons added to the new Photo are in `added` above; a move also
        # deletes the old Photo's manual Faces.
        decisions = []
        for (rid, old_id, file_id), d in self.decisions.items():
            decisions.append({"new_photo_id": self.rows[rid]["photo_id"], "old_photo_id": old_id,
                              "file_id": file_id, "decision": d["decision"]})
            if d["decision"] == "moved":
                removed += [make_face_id(old_id, pid) for pid in d["entry"]["old_person_ids"]
                            if make_face_id(old_id, pid) not in removed]
        return {"new_ids": new_ids, "persons": persons, "removed_faces": removed, "added_faces": added,
                "deleted_persons": sorted(self.deleted, key=id_number), "decisions": decisions}


# ---------------------------------------------------------------------------
# Save: one transaction, all or nothing (ADR 0016)
# ---------------------------------------------------------------------------
class SaveConflict(Exception):
    """The graph changed since the folder was opened; the transaction is rolled back."""


def save_changes(driver, queries, ch):
    """Write the changes of TagSession.changes() in one transaction. Raises SaveConflict (nothing saved)
    when the graph no longer matches what the window read.
    execute_write: one transaction, retried on temporary errors, rolled back when the function raises.
    https://neo4j.com/docs/python-manual/current/transactions/"""

    def expect(result, key, wanted, what):
        got = result.single()[key]
        if got != wanted:
            raise SaveConflict(f"{what}: expected {wanted}, got {got}")

    def work(tx):
        if ch["new_ids"]:  # 1. counter first: it also locks the counter until the end (ADR 0018)
            numbers = [id_number(pid) for pid in ch["new_ids"]]
            before = tx.run(queries["save_counter"], highest_new=max(numbers)).single()["before"]
            if min(numbers) <= before:
                raise SaveConflict("new person IDs were already handed out by another Save")
        if ch["persons"]:  # 2. persons, new and changed
            tx.run(queries["save_persons"], persons=ch["persons"]).consume()
        if ch["removed_faces"]:  # 3. before deleting persons: a person's last tag may be removed now
            expect(tx.run(queries["delete_faces"], face_ids=ch["removed_faces"]), "deleted",
                   len(ch["removed_faces"]), "faces deleted")
        if ch["added_faces"]:  # 4.
            expect(tx.run(queries["save_faces"], faces=ch["added_faces"]), "saved",
                   len(ch["added_faces"]), "faces saved")
        if ch["deleted_persons"]:  # 5.
            expect(tx.run(queries["delete_persons"], person_ids=ch["deleted_persons"]), "deleted",
                   len(ch["deleted_persons"]), "persons deleted")
        if ch.get("decisions"):  # 6. replaced-photo decisions (ADR 0023); its tags are in steps 3 and 4
            expect(tx.run(queries["save_replaces"], decisions=ch["decisions"]), "saved",
                   len(ch["decisions"]), "replaced-photo decisions saved")
        tx.run(queries["recompute_person_count"]).consume()  # 7.
        tx.run(queries["recompute_ages"]).consume()

    with driver.session(database=DATABASE_NAME) as session:
        session.execute_write(work)


# ---------------------------------------------------------------------------
# Backup after Save: dated folders, unchanged skipped, last 30 kept (ADR 0017)
# ---------------------------------------------------------------------------
def backup_root(db):
    return PROJECT_ROOT / "data" / db / "tags_backup"


def export_tags(driver, queries):
    """All tags as {table: (header, rows)}, read in ONE read transaction so the five files fit together.
    https://neo4j.com/docs/python-manual/current/transactions/"""

    def work(tx):
        tables = {}
        for name in BACKUP_TABLES:
            result = tx.run(queries[f"export_{name}"])
            tables[name] = (result.keys(), [list(r.values()) for r in result])
        return tables

    with driver.session(database=DATABASE_NAME) as session:
        return session.execute_read(work)


def write_csv(path, header, rows):
    """UTF-8 without BOM, '\\n' line endings; None becomes an empty cell. https://docs.python.org/3/library/csv.html"""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def file_sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def list_backups(root):
    """Backup folders, oldest first (the names are UTC times, so name order = time order)."""
    if not root.is_dir():
        return []
    return sorted((d for d in root.iterdir() if d.is_dir() and BACKUP_NAME.match(d.name)), key=lambda d: d.name)


def same_backup(a, b):
    files = [f"{name}.csv" for name in BACKUP_TABLES]
    return all((b / f).is_file() and file_sha256(a / f) == file_sha256(b / f) for f in files)


def write_backup(root, tables, now=None):
    """Write the tables as a new backup folder. Returns (folder name, or None when identical to the newest
    backup; names of the old folders deleted). Written to .tmp\\ first, then renamed: a folder with a time
    name is always complete. Old folders are deleted only after the new one exists."""
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / ".tmp"
    if tmp.exists():  # left over by a run that crashed
        shutil.rmtree(tmp)  # https://docs.python.org/3/library/shutil.html#shutil.rmtree
    tmp.mkdir()
    for name in BACKUP_TABLES:
        write_csv(tmp / f"{name}.csv", *tables[name])
    backups = list_backups(root)
    if backups and same_backup(tmp, backups[-1]):
        shutil.rmtree(tmp)
        return None, []
    stamp = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    if backups and stamp.strftime(BACKUP_TIME_FORMAT) <= backups[-1].name:  # same second, or clock went back
        stamp = datetime.strptime(backups[-1].name, BACKUP_TIME_FORMAT) + timedelta(seconds=1)
    final = root / stamp.strftime(BACKUP_TIME_FORMAT)
    os.replace(tmp, final)  # https://docs.python.org/3/library/os.html#os.replace
    removed = []
    for old in list_backups(root)[:-BACKUP_KEEP]:
        shutil.rmtree(old)
        removed.append(old.name)
    return final.name, removed


def backup_tags(driver, queries, root):
    """Export + write; prints the folder name and row counts only. Returns what write_backup returns."""
    tables = export_tags(driver, queries)
    name, removed = write_backup(root, tables)
    counts = ", ".join(f"{t} {len(tables[t][1])}" for t in BACKUP_TABLES)
    print(f"Backup {name}: {counts}" if name else f"Backup unchanged, not written ({counts}).")
    if removed:
        print(f"Old backups deleted (keeping {BACKUP_KEEP}): {len(removed)}")
    return name, removed


# ---------------------------------------------------------------------------
# Window
# ---------------------------------------------------------------------------
RESULT_COLOURS = {"ok": ("#d9f2d9", "#1e5e1e"), "attention": ("#fff3c4", "#5c4400"),
                  "failed": ("#f8d7d7", "#7a1f1f")}  # (background, text)


def show_scan_result(parent, result):
    """The Scan button's result: a coloured headline (green ✔ / yellow ⚠ / red ✖, scan_runner.level) above the
    full text (scan_runner.window_text). Our own window, because a standard message box only has the info,
    warning, error and question icons: https://docs.python.org/3/library/tkinter.messagebox.html.
    Waits until it is closed: https://www.tcl-lang.org/man/tcl8.6/TkCmd/tkwait.htm"""
    win = tk.Toplevel(parent)
    win.title("Scan")
    win.transient(parent)
    win.resizable(False, False)
    bg, fg = RESULT_COLOURS[scan_runner.level(result)]
    tk.Label(win, text=scan_runner.headline(result), bg=bg, fg=fg, font=("", 11, "bold"), anchor="w",
             justify="left", padx=14, pady=10).pack(fill="x")
    frame = ttk.Frame(win, padding=14)
    frame.pack(fill="both", expand=True)
    ttk.Label(frame, text=scan_runner.window_text(result), foreground="black", font=("", 8), justify="left",
              wraplength=640).pack(anchor="w")
    ok = ttk.Button(frame, text="OK", command=win.destroy)
    ok.pack(anchor="e", pady=(10, 0))
    ok.focus_set()
    win.bind("<Return>", lambda e: win.destroy())
    win.bind("<Escape>", lambda e: win.destroy())
    win.grab_set()  # https://www.tcl-lang.org/man/tcl8.6/TkCmd/grab.htm
    parent.wait_window(win)


class ProgressWindow:
    """Shown while the Scan button's steps run (ADR 0022 §3): step, elapsed time, files done / total during the
    scan, and Cancel during the scan step only. It takes all input (grab), so nothing else can be started.
    https://docs.python.org/3/library/tkinter.ttk.html#progressbar"""

    def __init__(self, parent, db, cancel_fn):
        self.cancel_fn = cancel_fn
        self.started = time.monotonic()
        self.win = tk.Toplevel(parent)
        self.win.title(f"Scan ({db} database)")
        self.win.transient(parent)
        self.win.resizable(False, False)
        self.win.protocol("WM_DELETE_WINDOW", self.on_cancel)  # closing = Cancel, only possible while scanning
        frame = ttk.Frame(self.win, padding=14)
        frame.pack(fill="both", expand=True)
        self.step = tk.StringVar(value="1/3 Scanning")
        self.detail = tk.StringVar(value="Reading the graph and listing the files...")
        self.elapsed = tk.StringVar(value="Elapsed: 0:00:00")
        ttk.Label(frame, textvariable=self.step, font=("", 10, "bold")).pack(anchor="w")
        self.bar = ttk.Progressbar(frame, length=380, mode="indeterminate")
        self.bar.pack(fill="x", pady=8)
        self.bar.start(15)
        ttk.Label(frame, textvariable=self.detail).pack(anchor="w")
        ttk.Label(frame, textvariable=self.elapsed, foreground="gray").pack(anchor="w", pady=(2, 8))
        self.cancel_button = ttk.Button(frame, text="Cancel scan", command=self.on_cancel)
        self.cancel_button.pack(anchor="e")
        self.win.grab_set()  # all input goes to this window: https://www.tcl-lang.org/man/tcl8.6/TkCmd/grab.htm

    def handle(self, event):
        if event[0] == "step":
            _, n, name = event
            self.step.set(f"{n}/{len(scan_runner.STEPS)} {name}")
            if n > 1:  # verify and load: no progress, no Cancel (ADR 0022 §3)
                self.cancel_button.config(state="disabled")
                self.detail.set("")
                self.bar.config(mode="indeterminate", value=0)
                self.bar.start(15)
        elif event[0] == "progress":
            _, done, total, unchanged = event
            if str(self.bar["mode"]) != "determinate":
                self.bar.stop()
                self.bar.config(mode="determinate", maximum=max(total, 1))
            self.bar["value"] = done
            self.detail.set(f"{done} / {total} files ({unchanged} unchanged)")

    def tick(self):
        seconds = int(time.monotonic() - self.started)
        self.elapsed.set(f"Elapsed: {seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}")

    def on_cancel(self):
        if self.cancel_fn():
            self.step.set("Cancelling the scan...")
            self.cancel_button.config(state="disabled")

    def close(self):
        self.bar.stop()
        self.win.grab_release()
        self.win.destroy()


class TagApp:
    def __init__(self, root, folder, db, session, info, save_fn, reload_fn, backup_fn, source_ref=None,
                 make_run=None):
        """info: from open_folder. save_fn(changes) writes to the graph; reload_fn() returns a fresh
        (session, info) read from the graph; backup_fn() writes the backup after a Save and returns
        (folder name or None if unchanged, deleted). source_ref: test mode, passed on to the scanner.
        make_run(scan command) returns the object that runs scan -> verify -> load (scan_runner.ScanRun)."""
        self.root = root
        self.folder = folder
        self.db = db
        self.info = info
        self.s = session
        self.save_fn = save_fn
        self.reload_fn = reload_fn
        self.backup_fn = backup_fn
        self.source_ref = source_ref
        self.make_run = make_run or (lambda command: scan_runner.ScanRun(db, command))
        self.busy = False                 # a scan is running
        self.progress = None
        self.action_buttons = []          # Save and Scan buttons, disabled while a scan runs
        self.saved_once = False
        self.backup_text = ""
        self.scan_text = ""  # set by finish_scan, e.g. "scanned 14:32, ready to tag"; cleared by Save
        self.current = None               # row id shown on the right
        self.current_person = None        # person_id in the Persons editor
        self.pil_image = None
        self.tk_image = None

        root.title(f"Tag persons in photos ({db} database)")
        root.geometry("1200x750")
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Control-s>", lambda e: self.save())

        # Top: the full folder path and its storage location, always visible.
        top = ttk.Frame(root, padding=(8, 6))
        top.pack(side="top", fill="x")
        ttk.Label(top, text="Folder:", font=("", 9, "bold")).pack(side="left")
        ttk.Label(top, text=str(folder)).pack(side="left", padx=(4, 16))
        ttk.Label(top, text="Location:", font=("", 9, "bold")).pack(side="left")
        self.location_var = tk.StringVar(value=info["text"])
        ttk.Label(top, textvariable=self.location_var).pack(side="left", padx=(4, 0))
        self.top_frame = top
        # Yellow notice under the top line: missing Files (ADR 0023 §1) and photos that need a decision;
        # shown by update_notice.
        self.notice = tk.Label(root, text="", bg="#fff3c4", fg="#5c4400", anchor="w", justify="left",
                               padx=8, pady=4)

        # Bottom: status line.
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=(8, 4), relief="sunken").pack(side="bottom", fill="x")

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        self.build_photos_tab()
        self.build_persons_tab()
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self.apply_entry())
        self.update_notice()

        self.refresh_persons_table()
        first = self.table.get_children()
        if first:
            self.table.selection_set(first[0])
            self.table.focus(first[0])

    # =======================================================================
    # Photos tab
    # =======================================================================
    def build_photos_tab(self):
        panes = ttk.PanedWindow(self.tabs, orient="horizontal")
        self.tabs.add(panes, text="Photos")

        left = ttk.Frame(panes, padding=6)
        panes.add(left, weight=1)
        self.table = ttk.Treeview(left, columns=("photo", "persons"), show="headings", selectmode="browse")
        self.table.heading("photo", text="Photo")
        self.table.heading("persons", text="Persons")
        self.table.column("photo", width=220)
        self.table.column("persons", width=260)
        self.table.tag_configure("grey", foreground="gray")
        scroll = ttk.Scrollbar(left, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)

        entry_row = ttk.Frame(left)
        ttk.Label(entry_row, text="Persons (separate with ;):").pack(side="left")
        self.entry = ttk.Entry(entry_row)
        self.entry.pack(side="left", fill="x", expand=True, padx=4)
        self.entry.bind("<Return>", self.on_enter)
        for text, command in (("Save", self.save), ("Scan...", self.scan)):
            button = ttk.Button(entry_row, text=text, command=command)
            button.pack(side="left", padx=(0, 4))
            self.action_buttons.append(button)

        entry_row.pack(side="bottom", fill="x", pady=(6, 0))
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

        right = ttk.Frame(panes, padding=6)
        panes.add(right, weight=2)
        self.file_label = ttk.Label(right, text="", wraplength=700, justify="left")
        self.file_label.pack(side="bottom", fill="x", pady=(6, 0))
        self.image_label = ttk.Label(right, anchor="center")
        self.image_label.pack(fill="both", expand=True)
        # Replaced-photo panel above the file path (ADR 0023 §3); shown by refresh_replace_panel.
        self.replace_frame = ttk.Frame(right, padding=(0, 6, 0, 0))
        self.image_label.bind("<Configure>", lambda e: self.render_image())

        self.fill_photo_table()
        self.table.bind("<<TreeviewSelect>>", self.on_select)

    def fill_photo_table(self):
        self.table.delete(*self.table.get_children())
        rows = sorted(self.s.rows.items(), key=lambda item: item[1]["paths"][0].name.casefold())
        for rid, row in rows:
            self.table.insert("", "end", iid=rid, values=(self.display_name(rid), self.persons_cell(rid)),
                              tags=() if self.s.editable(rid) else ("grey",))

    def display_name(self, rid):
        row = self.s.rows[rid]
        name = row["paths"][0].name
        if row["kind"] != "photo":
            return f"{name}  ({KIND_LABEL[row['kind']]})"
        return f"{name} ({len(row['paths'])})" if len(row["paths"]) > 1 else name

    def persons_cell(self, rid):
        text = self.s.names_text(rid)
        fixed = self.s.fixed_text(rid)
        if fixed:
            text = f"{text}  [not editable: {fixed}]" if text else f"[not editable: {fixed}]"
        extra = []
        for entry in self.s.replacements(rid):  # ADR 0023
            decision = self.s.decision(rid, entry)
            extra.append(f"({DECISION_TEXT[decision]}: not saved yet)" if decision else "⚠")
        extra = list(dict.fromkeys(extra))  # one ⚠ per row, also with several replacements
        return "  ".join([text] + extra) if text else "  ".join(extra)

    def on_select(self, _event=None):
        selected = self.table.selection()
        if not selected or selected[0] == self.current:
            return
        self.apply_entry()  # keep what was typed for the previous photo
        self.current = selected[0]
        editable = self.s.editable(self.current)
        self.entry.config(state="normal")
        self.entry.delete(0, "end")
        self.entry.insert(0, self.s.names_text(self.current))
        if editable:
            self.entry.focus_set()
        else:
            self.entry.config(state="disabled")
        self.show_photo()

    def on_enter(self, _event=None):
        self.apply_entry()
        nxt = self.table.next(self.current) if self.current else ""
        if nxt:
            self.table.selection_set(nxt)
            self.table.focus(nxt)
            self.table.see(nxt)

    def apply_entry(self):
        if self.current is None or not self.s.editable(self.current):
            return
        if self.s.set_names(self.current, self.entry.get()):
            self.refresh_persons_table()
        self.table.set(self.current, "persons", self.persons_cell(self.current))
        self.update_status()

    def show_photo(self):
        row = self.s.rows[self.current]
        lines = [str(p) for p in row["paths"]]
        if row["reason"]:
            lines.insert(0, row["reason"])
        self.file_label.config(text="\n".join(lines))
        self.refresh_replace_panel()
        try:
            with Image.open(row["paths"][0]) as img:
                self.pil_image = ImageOps.exif_transpose(img)  # rotate as the camera intended
                self.pil_image.load()
        except Exception as e:  # corrupt or unsupported file
            self.pil_image = None
            self.image_label.config(image="", text=f"Cannot display this image ({type(e).__name__})")
            return
        self.render_image()

    # --- replaced photos (ADR 0023) -----------------------------------------
    def refresh_replace_panel(self):
        """Under the picture: decisions made here (with Undo), then the first replacement still to decide
        (one after the other). Hidden when the row has none."""
        for child in self.replace_frame.winfo_children():
            child.destroy()
        rid = self.current
        entries = self.s.replacements(rid) if rid is not None and self.s.editable(rid) else []
        if not entries:
            self.replace_frame.pack_forget()
            return
        for entry in entries:
            decision = self.s.decision(rid, entry)
            if decision:
                line = ttk.Frame(self.replace_frame)
                line.pack(fill="x", pady=(0, 4))
                ttk.Label(line, text=f"Replaced photo tagged {self.s.old_names_text(entry)}: "
                                     f"{DECISION_TEXT[decision]} (not saved yet).").pack(side="left")
                ttk.Button(line, text="Undo", command=lambda e=entry: self.undo_replace(e)).pack(side="left", padx=6)
        pending = self.s.pending(rid)
        if pending:
            entry = pending[0]
            more = f" ({len(pending) - 1} more after this one)" if len(pending) > 1 else ""
            tk.Label(self.replace_frame, anchor="w", justify="left", wraplength=700, bg="#fff3c4", fg="#5c4400",
                     padx=6, pady=4,
                     text=f"⚠ This file had other content before. That photo is tagged: "
                          f"{self.s.old_names_text(entry)}.{more}\nIs it the same picture (e.g. rotated or "
                          f"edited)? See docs/cleaning-up.md, \"Photos with new content\".").pack(fill="x")
            buttons = ttk.Frame(self.replace_frame)
            buttons.pack(anchor="w", pady=(4, 0))
            same = "copy" if entry["old_has_file"] else "move"
            ttk.Button(buttons, text=f"Same picture ({same} the tags)",
                       command=lambda: self.decide_replace(entry, True)).pack(side="left", padx=(0, 6))
            ttk.Button(buttons, text="Different picture (keep separate)",
                       command=lambda: self.decide_replace(entry, False)).pack(side="left")
        self.replace_frame.pack(side="bottom", fill="x", before=self.image_label)

    def after_replace_change(self):
        self.entry.config(state="normal")
        self.entry.delete(0, "end")
        self.entry.insert(0, self.s.names_text(self.current))
        self.table.set(self.current, "persons", self.persons_cell(self.current))
        self.refresh_persons_table()  # "Photos" counts change with a move
        self.refresh_replace_panel()
        self.update_notice()

    def decide_replace(self, entry, same):
        if self.busy or self.current is None:
            return
        self.apply_entry()  # keep what was typed first
        if self.s.decide(self.current, entry, same):
            self.after_replace_change()

    def undo_replace(self, entry):
        if self.busy or self.current is None:
            return
        self.apply_entry()
        if self.s.undo(self.current, entry):
            self.after_replace_change()

    def notice_lines(self):
        """The yellow bar's lines: Files a scan did not find (ADR 0023 §1, count only) and photos whose
        replaced photo still needs a decision (the ⚠ rows)."""
        lines = []
        n = self.info.get("missing", 0)
        if n:
            files = "1 file of this location was" if n == 1 else f"{n} files of this location were"
            lines.append(f"⚠ {files} not found by a scan. See docs/cleaning-up.md, \"Missing files\".")
        n = self.s.rows_to_decide()
        if n:
            photos = "1 photo needs" if n == 1 else f"{n} photos need"
            lines.append(f"⚠ {photos} a decision: click each ⚠ row and read the details under the picture.")
        return lines

    def update_notice(self):
        lines = self.notice_lines()
        if lines:
            self.notice.config(text="\n".join(lines))
            self.notice.pack(side="top", fill="x", after=self.top_frame)
        else:
            self.notice.pack_forget()

    def render_image(self):
        if self.pil_image is None:
            return
        w, h = self.image_label.winfo_width(), self.image_label.winfo_height()
        if w < 10 or h < 10:
            return
        img = self.pil_image.copy()
        img.thumbnail((w, h))
        self.tk_image = ImageTk.PhotoImage(img)  # keep a reference, or Tkinter shows nothing
        self.image_label.config(image=self.tk_image, text="")

    # =======================================================================
    # Persons tab
    # =======================================================================
    def build_persons_tab(self):
        frame = ttk.Frame(self.tabs, padding=6)
        self.tabs.add(frame, text="Persons")

        cols = ("person_id", "fullname", "first_name", "last_name", "birth_date", "photos")
        titles = ("ID", "Full name", "First name", "Last name", "Birth date", "Photos")
        widths = (70, 220, 150, 150, 100, 80)
        self.ptable = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for col, title, width in zip(cols, titles, widths):
            self.ptable.heading(col, text=title)
            self.ptable.column(col, width=width, anchor="w")
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.ptable.yview)
        self.ptable.configure(yscrollcommand=scroll.set)
        self.ptable.bind("<<TreeviewSelect>>", self.on_person_select)

        editor = ttk.Frame(frame)
        self.pvars = {k: tk.StringVar() for k in EDITABLE}
        labels = (("fullname", "Full name"), ("first_name", "First name"), ("last_name", "Last name"),
                  ("birth_date", "Birth date (YYYY-MM-DD)"))
        for col, (key, text) in enumerate(labels):
            ttk.Label(editor, text=text).grid(row=0, column=col, sticky="w", padx=(0, 6))
            field = ttk.Entry(editor, textvariable=self.pvars[key], width=26 if key == "fullname" else 18)
            field.grid(row=1, column=col, sticky="we", padx=(0, 6))
            field.bind("<Return>", lambda e: self.apply_person())
        ttk.Button(editor, text="Apply", command=self.apply_person).grid(row=1, column=4, padx=(0, 6))
        self.delete_button = ttk.Button(editor, text="Delete person", command=self.delete_person,
                                        state="disabled")
        self.delete_button.grid(row=1, column=5, padx=(0, 6))
        for col, (text, command) in enumerate((("Save", self.save), ("Scan...", self.scan)), start=6):
            button = ttk.Button(editor, text=text, command=command)
            button.grid(row=1, column=col, padx=(0, 6))
            self.action_buttons.append(button)
        ttk.Label(editor, text="Photos = photos in the whole graph. ⚠ = in no photo (can be deleted).",
                  foreground="gray").grid(row=2, column=0, columnspan=8, sticky="w", pady=(6, 0))

        editor.pack(side="bottom", fill="x", pady=(6, 0))
        scroll.pack(side="right", fill="y")
        self.ptable.pack(side="left", fill="both", expand=True)

    def refresh_persons_table(self):
        selected = self.current_person
        self.ptable.delete(*self.ptable.get_children())
        for pid in sorted(self.s.persons, key=id_number):
            p = self.s.persons[pid]
            used = self.s.usage(pid)
            self.ptable.insert("", "end", iid=pid,
                               values=(pid, p["fullname"], p["first_name"], p["last_name"],
                                       p["birth_date"], used if used else "0 ⚠"))
        if selected and self.ptable.exists(selected):
            self.ptable.selection_set(selected)
        self.update_status()

    def on_person_select(self, _event=None):
        selected = self.ptable.selection()
        if not selected or selected[0] == self.current_person:
            return
        previous = self.current_person if self.person_fields_changed() else None
        self.current_person = selected[0]  # first, so a table refresh keeps the new selection
        if previous:
            # A valid edit is applied; a refused one is dropped and the stored values come back.
            error = self.s.update_person(previous, *(self.pvars[k].get() for k in EDITABLE))
            if error:
                messagebox.showinfo("Person", f"Change to {previous} not applied: {error}\n\n"
                                              "The previous values were put back.")
            else:
                self.show_person_applied()
        p = self.s.persons[self.current_person]
        for key, var in self.pvars.items():
            var.set(p[key])
        self.delete_button.config(state="normal" if self.s.can_delete(self.current_person) else "disabled")

    def person_fields_changed(self):
        if not self.current_person or self.current_person not in self.s.persons:
            return False
        p = self.s.persons[self.current_person]
        return any(clean_name(var.get()) != p[key] for key, var in self.pvars.items())

    def apply_person(self):
        """Apply the editor fields to the selected person. Returns False if refused."""
        if not self.current_person:
            return True
        error = self.s.update_person(self.current_person, *(self.pvars[k].get() for k in EDITABLE))
        if error:
            messagebox.showerror("Person", error)
            return False
        self.show_person_applied()
        return True

    def show_person_applied(self):
        """After an accepted person edit: show the selected person's stored values and the rename in every view."""
        p = self.s.persons[self.current_person]
        for key, var in self.pvars.items():
            var.set(p[key])
        self.refresh_persons_table()
        for rid in self.table.get_children():  # a rename shows in every photo row
            self.table.set(rid, "persons", self.persons_cell(rid))
        if self.current and self.s.editable(self.current):
            self.entry.delete(0, "end")
            self.entry.insert(0, self.s.names_text(self.current))

    def delete_person(self):
        if not self.current_person or not self.s.can_delete(self.current_person):
            return
        p = self.s.persons[self.current_person]
        if not messagebox.askyesno("Delete person", f"Delete {p['person_id']} {p['fullname']}?"):
            return
        self.s.delete_person(self.current_person)
        self.current_person = None
        for var in self.pvars.values():
            var.set("")
        self.delete_button.config(state="disabled")
        self.refresh_persons_table()

    # =======================================================================
    # Save, close, status
    # =======================================================================
    def save(self):
        """Write all changes in one transaction, then re-read from the graph. Returns True when saved."""
        if self.busy:
            return False
        self.apply_entry()
        if self.person_fields_changed() and not self.apply_person():
            return False
        if not self.s.is_dirty():
            self.update_status()
            return True
        try:
            self.save_fn(self.s.changes())
        except SaveConflict as e:
            messagebox.showerror("Nothing saved",
                                 f"The graph changed since this folder was opened ({e}).\n\nNothing was saved. "
                                 "Your changes are still shown but cannot be saved from this window: "
                                 "note them, close the window and open the folder again.")
            return False
        except (Neo4jError, ServiceUnavailable, OSError) as e:
            messagebox.showerror("Nothing saved", f"Saving to the {self.db} database failed "
                                                  f"({type(e).__name__}). Nothing was saved; your changes "
                                                  "are still in the window.")
            return False
        self.saved_once = True
        self.scan_text = ""  # the status shows the latest of Save and Scan
        self.backup_text = self.run_backup()
        self.reload()
        return True

    def run_backup(self):
        """Backup after a Save (ADR 0017). The Save is already committed: a failed backup cannot undo it."""
        try:
            name, _ = self.backup_fn()
        except (Neo4jError, ServiceUnavailable, OSError) as e:
            messagebox.showwarning("Backup failed",
                                   f"Your changes ARE saved in the {self.db} database, but the backup after "
                                   f"Save failed ({type(e).__name__}: {e}).\n\nThe next Save tries again.")
            return "backup FAILED"
        return f"backup {name}" if name else "backup unchanged"

    def reload(self):
        """After a Save or a scan: show exactly what is now in the graph (also a new location); keep the
        selected photo and person when they still exist."""
        selected, person = self.current, self.current_person
        self.s, self.info = self.reload_fn()
        self.location_var.set(self.info["text"])
        self.update_notice()
        self.current = self.current_person = None
        self.fill_photo_table()
        self.refresh_replace_panel()  # hidden until a row is selected again
        self.refresh_persons_table()
        if selected and self.table.exists(selected):
            self.table.selection_set(selected)
            self.table.focus(selected)
            self.table.see(selected)
        if person and self.ptable.exists(person):
            self.ptable.selection_set(person)
        self.update_status()

    # =======================================================================
    # Scan button (ADR 0016 §4, ADR 0022)
    # =======================================================================
    def scan(self):
        if self.busy:
            return
        self.apply_entry()
        if self.person_fields_changed() and not self.apply_person():
            return
        if self.s.is_dirty():
            if not messagebox.askokcancel(
                    "Unsaved changes", "The folder is read again after the scan, so unsaved changes must be "
                                       "saved first.\n\nSave them and scan?"):
                return
            if not self.save():
                return
        command = self.ask_scan_command()
        if command is not None:
            self.start_scan(command)

    def ask_scan_command(self):
        """The Scan dialog (ADR 0022 §5). Returns the scanner command, or None when cancelled."""
        info = self.info
        dlg = tk.Toplevel(self.root)
        dlg.title(f"Scan ({self.db} database)")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        frame = ttk.Frame(dlg, padding=14)
        frame.pack(fill="both", expand=True)
        name_var, type_var = tk.StringVar(), tk.StringVar()
        if info["location"] is not None:
            choice = tk.StringVar(value="whole")
            ttk.Label(frame, text=f"Scan and load into the {self.db} database:").pack(anchor="w")
            ttk.Radiobutton(frame, text=f"Whole location '{info['location']['name']}'", variable=choice,
                            value="whole").pack(anchor="w", pady=(8, 0))
            if self.folder != info["root"]:
                ttk.Radiobutton(frame, text="Only this folder (with its subfolders)", variable=choice,
                                value="folder").pack(anchor="w")
        else:
            choice = tk.StringVar(value="new")
            ttk.Label(frame, text="This folder is in no storage location. It is added as a new location,\n"
                                  f"scanned as a whole and loaded into the {self.db} database.").pack(anchor="w")
            fields = ttk.Frame(frame)
            fields.pack(anchor="w", pady=(8, 0))
            for row, (label, var) in enumerate((("Location name (required):", name_var),
                                                ("Type (optional, e.g. external drive):", type_var))):
                ttk.Label(fields, text=label).grid(row=row, column=0, sticky="w", padx=(0, 6), pady=2)
                field = ttk.Entry(fields, textvariable=var, width=32)
                field.grid(row=row, column=1, sticky="w", pady=2)
                if row == 0:
                    field.focus_set()
        error = tk.StringVar()
        ttk.Label(frame, textvariable=error, foreground="red", wraplength=420, justify="left").pack(
            anchor="w", pady=(8, 0))
        result = {}

        def ok(_event=None):
            if choice.get() == "new":
                problem = check_new_location(name_var.get(), info["own_ref"], info["locations"], info["exact"])
                if problem:
                    error.set(problem)
                    return
            result["command"] = scan_command_for(self.db, self.folder, info, choice.get(), name_var.get(),
                                                 type_var.get(), self.source_ref)
            dlg.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(anchor="e", pady=(8, 0))
        ttk.Button(buttons, text="Scan", command=ok).pack(side="left", padx=(0, 6))
        ttk.Button(buttons, text="Cancel", command=dlg.destroy).pack(side="left")
        dlg.bind("<Return>", ok)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        dlg.grab_set()
        dlg.wait_window()  # waits until the dialog is closed: https://www.tcl-lang.org/man/tcl8.6/TkCmd/tkwait.htm
        return result.get("command")

    def start_scan(self, command):
        """Run scan -> verify -> load in a background thread; events come back through a queue, read with
        after() in the main thread (Tkinter is used from the main thread only, ADR 0022 §3).
        https://docs.python.org/3/library/tkinter.html#threading-model"""
        self.busy = True
        for button in self.action_buttons:
            button.config(state="disabled")
        self.status.set(f"Scanning ({self.db} database)...")
        run = self.make_run(command)
        events = queue.Queue()  # https://docs.python.org/3/library/queue.html
        self.progress = ProgressWindow(self.root, self.db, run.cancel)

        def work():
            try:
                result = run.run(events.put)
            except Exception as e:  # never leave the window busy forever
                result = scan_runner.new_result()
                result["error"] = f"unexpected error ({type(e).__name__})"
            events.put(("done", result))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(100, self.poll_scan, events)

    def poll_scan(self, events):
        try:
            while True:
                event = events.get_nowait()
                if event[0] == "done":
                    self.finish_scan(event[1])
                    return
                self.progress.handle(event)
        except queue.Empty:
            pass
        self.progress.tick()
        self.root.after(100, self.poll_scan, events)

    def finish_scan(self, result):
        """Close the progress window, re-read the folder if the load was reached, show the result."""
        self.progress.close()
        self.progress = None
        self.busy = False
        for button in self.action_buttons:
            button.config(state="normal")
        for line in scan_runner.terminal_lines(result):  # counts and warnings only, never cypher-shell's text
            print(line)
        if result["reached"] == 3:  # the graph may have changed, also after a failed load
            try:
                self.reload()
            except (Neo4jError, ServiceUnavailable, OSError) as e:
                messagebox.showerror("Scan", f"Reading the folder again from the {self.db} database failed "
                                             f"({type(e).__name__}). Close the window and open the folder again.")
        if scan_runner.level(result) != "failed":
            self.scan_text = f"scanned {time.strftime('%H:%M')}, ready to tag"
        elif result["cancelled"]:
            self.scan_text = "scan cancelled, nothing loaded"
        elif result["reached"] == 3:
            self.scan_text = "load failed"
        else:
            self.scan_text = "scan failed, nothing loaded"
        self.update_status()
        show_scan_result(self.root, result)

    def on_close(self):
        if self.busy:
            messagebox.showinfo("Scan running", "Wait until the scan has finished. Cancel is possible while "
                                                "the files are being scanned.")
            return
        self.apply_entry()
        if self.person_fields_changed() and not self.apply_person():
            return
        if self.s.is_dirty():
            answer = messagebox.askyesnocancel("Unsaved changes", "Save changes before closing?")
            if answer is None:
                return
            if answer and not self.save() and not messagebox.askyesno(
                    "Nothing saved", "Close anyway, without saving?"):
                return
        self.root.destroy()

    def update_status(self):
        rows = self.s.rows.values()
        photos = sum(1 for r in rows if r["kind"] == "photo")
        grey = sum(1 for r in rows if r["kind"] != "photo")
        tagged = sum(1 for pids in self.s.tags.values() if pids)
        no_birth = sum(1 for p in self.s.persons.values() if not p["birth_date"])
        state = ("unsaved changes" if self.s.is_dirty() else self.scan_text
                 or (f"saved, {self.backup_text}" if self.saved_once else "no changes"))
        self.status.set(f"{photos} photos, {tagged} tagged, {grey} greyed out  |  {len(self.s.persons)} persons, "
                        f"{no_birth} without birth date  |  {self.db} database  |  {state}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args(argv):
    p = argparse.ArgumentParser(description="Tag the persons in each photo; reads and writes the Neo4j graph.")
    p.add_argument("--folder", required=True, help="folder with the photos (searched recursively)")
    p.add_argument("--db", required=True, choices=sorted(DATABASES), help="which database: test or real")
    p.add_argument("--source-ref", default=None,
                   help="TEST ONLY: treat --folder as the root of the location with this source_ref "
                        "(the fixtures use test:fixtures)")
    return p.parse_args(argv)


def open_folder(driver, queries, folder, source_ref=None):
    """Everything the window needs: (session, info). No window code. info:
    location (or None), root (the location's root folder, or None), own_ref (the folder's source_ref),
    exact (test mode), locations (all in the graph), text (for the window), warning (or None)."""
    locations = run_read(driver, queries["read_locations"])
    exact = source_ref is not None
    own_ref = source_ref if exact else detect_source_ref(folder)
    location, up, warning = find_location(own_ref, locations, exact=exact)
    rows = read_folder(driver, queries, folder, location, up)
    persons = read_persons(driver, queries)
    counter = run_read(driver, queries["read_counter"])
    root = None
    if location is not None:
        root = folder
        for _ in range(up):
            root = root.parent
    missing = 0  # Files of the location not found by a scan (ADR 0021, 0023 §1)
    if location is not None:
        missing = run_read(driver, queries["read_missing"], storage_id=location["storage_id"])[0]["missing"]
    info = {"location": location, "root": root, "own_ref": own_ref, "exact": exact, "locations": locations,
            "missing": missing,
            "text": location["name"] if location else "none (not scanned)", "warning": warning}
    return TagSession(rows, persons, counter[0]["last"] if counter else 0), info


def print_opened(db, session, info):
    """Terminal: counts only."""
    if info["warning"]:
        print(f"WARNING: {info['warning']}")
    kinds = {}
    for row in session.rows.values():
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    print(f"{db} database: {kinds.get('photo', 0)} photos; greyed out: "
          f"{sum(v for k, v in kinds.items() if k != 'photo')}; {len(session.persons)} persons.")


def main(argv=None):
    args = parse_args(argv)
    folder = Path(args.folder).resolve()  # resolve() also gives the real upper/lower case of the path
    if args.source_ref is not None and args.db != "test":
        print("ERROR: --source-ref is only for the test database (--db test).", file=sys.stderr)
        return 2
    if not folder.is_dir():
        print("ERROR: --folder is not a folder.", file=sys.stderr)
        return 2
    try:
        queries = load_queries()
        driver = connect(args.db)
    except (FileNotFoundError, ValueError, ConnectionError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    try:
        session, info = open_folder(driver, queries, folder, args.source_ref)
        print_opened(args.db, session, info)

        def reload():
            session, info = open_folder(driver, queries, folder, args.source_ref)
            print_opened(args.db, session, info)
            return session, info

        root = tk.Tk()
        TagApp(root, folder, args.db, session, info,
               save_fn=lambda changes: save_changes(driver, queries, changes),
               reload_fn=reload,
               backup_fn=lambda: backup_tags(driver, queries, backup_root(args.db)),
               source_ref=args.source_ref)
        root.mainloop()
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
