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

The Cypher queries are in neo4j_scripts/tag_photos/ (one query per file, ADR 0016).
Full documentation: tools/tag_photos.md.
Privacy: everything runs locally. The terminal shows counts only, never paths or names.
"""

import argparse
import copy
import csv
import hashlib
import os
import re
import shutil
import sys
import tkinter as tk
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tkinter import messagebox, ttk

from neo4j import GraphDatabase
from neo4j.exceptions import AuthError, Neo4jError, ServiceUnavailable
from PIL import Image, ImageOps, ImageTk

# Reuse the scanner's file walk, file_id and source_ref, so the IDs here are exactly the IDs in the graph.
# Importing scan_photos also registers the HEIC plugin (ADR 0013).
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
from scan_photos import detect_source_ref, find_images, make_file_id  # noqa: E402

QUERY_DIR = PROJECT_ROOT / "neo4j_scripts" / "tag_photos"
QUERY_NAMES = ["read_locations", "read_folder", "read_persons", "read_counter",
               "save_counter", "save_persons", "delete_faces", "save_faces", "delete_persons",
               "recompute_person_count", "recompute_ages",
               "export_persons", "export_faces", "export_detected_in", "export_of_person", "export_counters"]
# Backup after Save (ADR 0017, 0018): data\<db>\tags_backup\<UTC time>\<table>.csv, the files restore_tags.cypher reads.
BACKUP_TABLES = ["persons", "faces", "detected_in", "of_person", "counters"]
BACKUP_KEEP = 30
BACKUP_TIME_FORMAT = "%Y%m%dT%H%M%SZ"  # same format as scan_id (ADR 0012)
BACKUP_NAME = re.compile(r"^\d{8}T\d{6}Z$")  # only folders named like this are backups (counted, pruned)
DATABASES = {  # compose.yaml: neo4j-real publishes 7687, neo4j-test publishes 7688
    "real": {"uri": "bolt://localhost:7687", "start": "docker compose up -d neo4j-real"},
    "test": {"uri": "bolt://localhost:7688", "start": "docker compose --profile test up -d neo4j-test"},
}
DATABASE_NAME = "neo4j"  # the default database of Neo4j Community
NAME_SEPARATOR = ";"
MANUAL = "manual"

REASON_NO_LOCATION = ("This folder is not inside any scanned storage location. Scan and load it first "
                      "(scan_photos.py; a Scan button comes in step 6G).")
REASON_NOT_SCANNED = "Not scanned yet: this file is not in the graph. Scan and load this location first."
REASON_CHANGED = "Changed since the last scan (file size differs). Scan and load again before tagging."
REASON_UNREADABLE = "This file cannot be read."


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


def read_neo4j_auth(env_path):
    """(user, password) from NEO4J_AUTH=user/password in .env. The values are never printed."""
    if not env_path.exists():
        raise ValueError(".env not found in the project root")
    for line in env_path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == "NEO4J_AUTH":
            user, sep, password = value.strip().strip('"').strip("'").partition("/")
            if sep and user and password:
                return user, password
            raise ValueError("NEO4J_AUTH in .env is not in the form user/password")
    raise ValueError("NEO4J_AUTH not found in .env")


def connect(db):
    """An open driver for the chosen database, or a ConnectionError with what to do."""
    auth = read_neo4j_auth(PROJECT_ROOT / ".env")
    driver = GraphDatabase.driver(DATABASES[db]["uri"], auth=auth)
    try:
        driver.verify_connectivity()
    except (ServiceUnavailable, OSError):
        driver.close()
        raise ConnectionError(f"cannot reach the {db} database. Is it running? "
                              f"Start it with: {DATABASES[db]['start']}") from None
    except AuthError:
        driver.close()
        raise ConnectionError(f"the {db} database refused the user/password from NEO4J_AUTH in .env") from None
    return driver


def run_read(driver, query, **params):
    """Run one read query; returns the records as dicts.
    https://neo4j.com/docs/python-manual/current/query-simple/"""
    records, _summary, _keys = driver.execute_query(query, params, database_=DATABASE_NAME,
                                                    routing_="r")
    return [r.data() for r in records]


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
                rows[rid] = {"kind": "photo", "photo_id": rec["photo_id"], "paths": [],
                             "manual": manual, "fixed": fixed, "reason": ""}
            rows[rid]["paths"].append(path)
    for i, (path, kind, reason) in enumerate(file_rows):
        rows[f"file:{i}"] = {"kind": kind, "photo_id": None, "paths": [path],
                             "manual": [], "fixed": [], "reason": reason}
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
        """Number of photos the person is in: outside this folder + tags here + read-only faces here."""
        here = sum(1 for pids in self.tags.values() if pid in pids)
        return self.outside.get(pid, 0) + here + self.fixed_count.get(pid, 0)

    def find_by_name(self, name):
        key = name_key(name)
        return next((pid for pid, p in self.persons.items() if name_key(p["fullname"]) == key), None)

    def tags_changed(self, rid):
        """The order of names in a photo does not matter, only which persons."""
        return set(self.tags[rid]) != set(self.tags_orig[rid])

    def is_dirty(self):
        if self.deleted or any(self.tags_changed(rid) for rid in self.tags):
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
        return {"new_ids": new_ids, "persons": persons, "removed_faces": removed, "added_faces": added,
                "deleted_persons": sorted(self.deleted, key=id_number)}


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
        tx.run(queries["recompute_person_count"]).consume()  # 6.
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
class TagApp:
    def __init__(self, root, folder, db, location_text, session, save_fn, reload_fn, backup_fn):
        """save_fn(changes) writes to the graph; reload_fn() returns a fresh TagSession read from the graph;
        backup_fn() writes the backup after a Save and returns (folder name or None if unchanged, deleted)."""
        self.root = root
        self.db = db
        self.location_text = location_text
        self.s = session
        self.save_fn = save_fn
        self.reload_fn = reload_fn
        self.backup_fn = backup_fn
        self.saved_once = False
        self.backup_text = ""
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
        ttk.Label(top, text=location_text).pack(side="left", padx=(4, 0))

        # Bottom: status line.
        self.status = tk.StringVar()
        ttk.Label(root, textvariable=self.status, padding=(8, 4), relief="sunken").pack(side="bottom", fill="x")

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        self.build_photos_tab()
        self.build_persons_tab()
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self.apply_entry())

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
        ttk.Button(entry_row, text="Save", command=self.save).pack(side="left")

        entry_row.pack(side="bottom", fill="x", pady=(6, 0))
        scroll.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)

        right = ttk.Frame(panes, padding=6)
        panes.add(right, weight=2)
        self.file_label = ttk.Label(right, text="", wraplength=700, justify="left")
        self.file_label.pack(side="bottom", fill="x", pady=(6, 0))
        self.image_label = ttk.Label(right, anchor="center")
        self.image_label.pack(fill="both", expand=True)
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
            return f"{name}  ({row['kind'].replace('_', ' ')})"
        return f"{name} ({len(row['paths'])})" if len(row["paths"]) > 1 else name

    def persons_cell(self, rid):
        text = self.s.names_text(rid)
        fixed = self.s.fixed_text(rid)
        if fixed:
            text = f"{text}  [not editable: {fixed}]" if text else f"[not editable: {fixed}]"
        return text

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
        try:
            with Image.open(row["paths"][0]) as img:
                self.pil_image = ImageOps.exif_transpose(img)  # rotate as the camera intended
                self.pil_image.load()
        except Exception as e:  # corrupt or unsupported file
            self.pil_image = None
            self.image_label.config(image="", text=f"Cannot display this image ({type(e).__name__})")
            return
        self.render_image()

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
        ttk.Button(editor, text="Save", command=self.save).grid(row=1, column=6)
        ttk.Label(editor, text="Photos = photos in the whole graph. ⚠ = in no photo (can be deleted).",
                  foreground="gray").grid(row=2, column=0, columnspan=7, sticky="w", pady=(6, 0))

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
        self.backup_text = self.run_backup()
        self.reload_after_save()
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

    def reload_after_save(self):
        """Show exactly what is now in the graph; keep the selected photo and person when they still exist."""
        selected, person = self.current, self.current_person
        self.s = self.reload_fn()
        self.current = self.current_person = None
        self.fill_photo_table()
        self.refresh_persons_table()
        if selected and self.table.exists(selected):
            self.table.selection_set(selected)
            self.table.focus(selected)
            self.table.see(selected)
        if person and self.ptable.exists(person):
            self.ptable.selection_set(person)
        self.update_status()

    def on_close(self):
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
        state = ("unsaved changes" if self.s.is_dirty()
                 else f"saved, {self.backup_text}" if self.saved_once else "no changes")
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
    """Everything the window needs: (session, location text, warning or None). No window code."""
    locations = run_read(driver, queries["read_locations"])
    own_ref = source_ref if source_ref is not None else detect_source_ref(folder)
    location, up, warning = find_location(own_ref, locations, exact=source_ref is not None)
    rows = read_folder(driver, queries, folder, location, up)
    persons = read_persons(driver, queries)
    counter = run_read(driver, queries["read_counter"])
    text = location["name"] if location else "none (not scanned)"
    return TagSession(rows, persons, counter[0]["last"] if counter else 0), text, warning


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
        session, location_text, warning = open_folder(driver, queries, folder, args.source_ref)
        if warning:
            print(f"WARNING: {warning}")
        kinds = {}
        for row in session.rows.values():
            kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
        print(f"{args.db} database: {kinds.get('photo', 0)} photos; greyed out: "
              f"{sum(v for k, v in kinds.items() if k != 'photo')}; {len(session.persons)} persons.")

        root = tk.Tk()
        TagApp(root, folder, args.db, location_text, session,
               save_fn=lambda changes: save_changes(driver, queries, changes),
               reload_fn=lambda: open_folder(driver, queries, folder, args.source_ref)[0],
               backup_fn=lambda: backup_tags(driver, queries, backup_root(args.db)))
        root.mainloop()
    finally:
        driver.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
