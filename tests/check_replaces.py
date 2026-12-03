"""
Automatic test of the tagging window's notices (ADR 0023): missing Files, and replaced photos
(move / copy / keep the tags, Undo, conflicts, re-load safety), against the TEST database (neo4j-test) only.

Run (from the project root), with neo4j-test running and the test data loaded (see README "Testing"):
    .venv\\Scripts\\python tests\\check_replaces.py

What it does:
- Same safety rules as tests/check_scan_button.py (whose helpers it uses): refuses to run unless connected to
  neo4j-test, the graph holds only the location 'test:fixtures', and data/test/ has no uncommitted changes.
- Builds the cases on copies of the fixtures in a temporary folder outside the project, scanned through
  scan_runner.py (the Scan button's code) as extra locations "Replace check" and "Replace other".
- At the end (also after an error) resets the test database to the committed state: deletes ALL nodes,
  `git restore data/test`, loads data/test/ with load.cypher and restores data/test/tags_fixture/.
Prints PASS/FAIL per check. Exit code: 0 all passed, 1 a check failed, 2 could not run.
Only synthetic test data is used, so the output is safe to share.
"""

import csv
import shutil
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
import check_scan_button as base  # noqa: E402  (also puts the project root and tools/ on sys.path)
from check_scan_button import check, one, tp, sr  # noqa: E402
from graph_db import connect  # noqa: E402

FIXTURES = base.FIXTURES
REF = "test:replace-check"
OTHER_REF = "test:replace-other"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def scan(folder, name, ref, new=False):
    """Scan + verify + load a whole location through scan_runner (as the Scan button does)."""
    info = {"location": {"name": name, "type": ""}, "root": folder}
    cmd = tp.scan_command_for("test", folder, info, "new" if new else "whole", name, "", ref)
    r = sr.ScanRun("test", cmd).run()
    if not r["load_ok"]:
        raise RuntimeError("scan failed:\n" + sr.window_text(r))


def open_s(driver, q, folder, ref=REF):
    return tp.open_folder(driver, q, folder, ref)


def row_of(s, name):
    return next(rid for rid, r in s.rows.items() if any(p.name == name for p in r["paths"]))


def photo_of(driver, file_name, storage_id="replace-check"):
    return one(driver, "MATCH (:StorageLocation {storage_id: $sid})<-[:STORED_ON]-(f:File {file_name: $n})"
                       "-[:FILE_OF]->(p:Photo) RETURN p.photo_id", sid=storage_id, n=file_name)


def names_on(driver, photo_id):
    return sorted(r["n"] for r in tp.run_read(
        driver, "MATCH (pe:Person)<-[:OF_PERSON]-(:Face)-[:DETECTED_IN {identified_by_model:'manual'}]->"
                "(:Photo {photo_id: $p}) RETURN pe.fullname AS n", p=photo_id))


def decision_of(driver, new_photo_id):
    rows = tp.run_read(driver, "MATCH (:Photo {photo_id: $p})-[r:REPLACES]->() "
                               "RETURN r.tags_decision AS d, valueType(r.tags_decided_on) AS t", p=new_photo_id)
    return [(r["d"], r["t"]) for r in rows]


def entry_of(s, rid):
    return s.rows[rid]["replaces"][0]


def save_conflict(driver, q, s):
    try:
        tp.save_changes(driver, q, s.changes())
    except tp.SaveConflict:
        return True
    return False


# ---------------------------------------------------------------------------
# Setup: a location with three uniquely tagged photos, then new content
# ---------------------------------------------------------------------------
def setup(driver, q, tmp):
    print("Setup: copy of the fixtures + 3 unique photos, scanned as 'Replace check', tagged, then changed")
    rc = tmp / "rc"
    shutil.copytree(FIXTURES, rc)
    beach = (FIXTURES / "beach_2019.jpg").read_bytes()  # has an EXIF date, so ages can be checked
    originals = {}
    for i, name in enumerate(["unique_move.jpg", "unique_keep.jpg", "unique_conflict.jpg"]):
        originals[name] = beach + b"unique" + bytes([i])  # bytes after the JPEG end: still a valid image
        (rc / name).write_bytes(originals[name])
    scan(rc, "Replace check", REF, new=True)
    s, _ = open_s(driver, q, rc)
    s.set_names(row_of(s, "unique_move.jpg"), "Dady finger; Momy finger")
    s.set_names(row_of(s, "unique_keep.jpg"), "baby finger")
    s.set_names(row_of(s, "unique_conflict.jpg"), "sister finger")
    tp.save_changes(driver, q, s.changes())
    old = {n: photo_of(driver, n) for n in originals}
    old["party_2022.jpg"] = photo_of(driver, "party_2022.jpg")
    check("setup: unique photos tagged", [names_on(driver, old[n]) for n in originals],
          [["Dady finger", "Momy finger"], ["baby finger"], ["sister finger"]])

    for name in list(originals) + ["party_2022.jpg"]:  # new content: same path, other bytes
        with open(rc / name, "ab") as f:
            f.write(b"edited")
    (rc / "no_exif.jpg").unlink()  # a missing file
    scan(rc, "Replace check", REF)
    return rc, old, originals


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_reading(driver, q, rc, old):
    print("A. Reading: pending replacements and the missing notice")
    s, info = open_s(driver, q, rc)
    check("missing Files of the location", info["missing"], 1)
    pending = {s.rows[rid]["paths"][0].name: (e["old_photo_id"] == old[s.rows[rid]["paths"][0].name],
                                              e["old_has_file"], s.old_names_text(e))
               for rid in s.rows for e in s.pending(rid)}
    check("4 pending: old Photo, has File, old names (sorted)", pending, {
        "party_2022.jpg": (True, True, "baby finger; Kompis 1; Kompis 2"),  # old content still in 'fixtures'
        "unique_move.jpg": (True, False, "Dady finger; Momy finger"),
        "unique_keep.jpg": (True, False, "baby finger"),
        "unique_conflict.jpg": (True, False, "sister finger")})
    check("new photos have no tags yet", {s.rows[rid]["paths"][0].name: s.names_text(rid)
                                          for rid in s.rows if s.pending(rid)},
          {n: "" for n in pending})
    check("not dirty after open", s.is_dirty(), False)


def check_undo(driver, q, rc):
    print("B. Decide and Undo, in memory")
    s, _ = open_s(driver, q, rc)
    rid = row_of(s, "unique_move.jpg")
    e = entry_of(s, rid)
    usage_before = s.usage("p0001")
    check("same picture -> moved (old Photo has no File)", s.decide(rid, e, True), "moved")
    check("names added", s.names_text(rid), "Dady finger; Momy finger")
    check("Dady's photo count unchanged by a pending move (new +1, old -1)", s.usage("p0001"), usage_before)
    check("dirty", s.is_dirty(), True)
    ch = s.changes()
    check("changes: 2 old faces removed, 2 added, 1 decision",
          (len(ch["removed_faces"]), len(ch["added_faces"]), [d["decision"] for d in ch["decisions"]]),
          (2, 2, ["moved"]))
    check("deciding twice refused", s.decide(rid, e, False), None)
    check("undo", s.undo(rid, e), True)
    check("back: no names, not dirty, pending again", (s.names_text(rid), s.is_dirty(), len(s.pending(rid))),
          ("", False, 1))
    s.set_names(rid, "Kompis 1")
    s.decide(rid, e, True)
    check("names typed before are kept", s.names_text(rid), "Kompis 1; Dady finger; Momy finger")
    s.undo(rid, e)
    check("undo puts back the typed names", s.names_text(rid), "Kompis 1")
    check("keep: no tag change, but dirty", (s.decide(rid, e, False), s.names_text(rid), s.is_dirty()),
          ("kept", "Kompis 1", True))
    other = row_of(s, "city_2021.jpg")
    check("a row without this replacement cannot decide it", s.decide(other, e, True), None)


def check_saves(driver, q, rc, old, originals, tmp):
    print("C. Copy: old Photo still has a File in 'fixtures'")
    s, _ = open_s(driver, q, rc)
    rid = row_of(s, "party_2022.jpg")
    check("decision", s.decide(rid, entry_of(s, rid), True), "copied")
    tp.save_changes(driver, q, s.changes())
    new_party = s.rows[rid]["photo_id"]
    check("new Photo has the names", names_on(driver, new_party), ["Kompis 1", "Kompis 2", "baby finger"])
    check("old Photo keeps them", names_on(driver, old["party_2022.jpg"]), ["Kompis 1", "Kompis 2", "baby finger"])
    check("REPLACES: copied, date", decision_of(driver, new_party), [("copied", "DATE NOT NULL")])
    check("person_count new / old", (one(driver, "MATCH (p:Photo {photo_id:$p}) RETURN p.person_count", p=new_party),
                                     one(driver, "MATCH (p:Photo {photo_id:$p}) RETURN p.person_count",
                                         p=old["party_2022.jpg"])), (3, 3))

    print("C2. Move: old Photo has no File")
    s, _ = open_s(driver, q, rc)
    rid = row_of(s, "unique_move.jpg")
    check("decision", s.decide(rid, entry_of(s, rid), True), "moved")
    tp.save_changes(driver, q, s.changes())
    new_move = s.rows[rid]["photo_id"]
    check("new Photo has the names", names_on(driver, new_move), ["Dady finger", "Momy finger"])
    check("old Photo has no tags left", names_on(driver, old["unique_move.jpg"]), [])
    check("REPLACES: moved", decision_of(driver, new_move), [("moved", "DATE NOT NULL")])
    check("person_count new / old", (one(driver, "MATCH (p:Photo {photo_id:$p}) RETURN p.person_count", p=new_move),
                                     one(driver, "MATCH (p:Photo {photo_id:$p}) RETURN p.person_count",
                                         p=old["unique_move.jpg"])), (2, 0))
    check("ages on the new Photo (beach 2019 date)", sorted(r["a"] for r in tp.run_read(
        driver, "MATCH (f:Face)-[:DETECTED_IN]->(:Photo {photo_id:$p}) RETURN f.age_in_photo AS a", p=new_move)),
          [50, 51])
    check("old Photo is now an untagged orphan (cleaning-up.md)", one(
        driver, "MATCH (p:Photo {photo_id:$p}) WHERE NOT EXISTS { (p)<-[:FILE_OF]-() } "
                "AND NOT EXISTS { (:Face)-[:DETECTED_IN]->(p) } RETURN count(p)", p=old["unique_move.jpg"]), 1)
    backup = tmp / "backup"
    tp.backup_tags(driver, q, backup)
    with open(tp.list_backups(backup)[-1] / "detected_in.csv", newline="", encoding="utf-8") as f:
        photos = [r["photo_id"] for r in csv.DictReader(f)]
    check("backup: faces on the new Photo, none on the old", (photos.count(new_move),
                                                             photos.count(old["unique_move.jpg"])), (2, 0))

    print("C3. Keep, and two windows deciding the same replacement")
    s1, _ = open_s(driver, q, rc)
    s2, _ = open_s(driver, q, rc)
    rid = row_of(s1, "unique_keep.jpg")
    s1.decide(rid, entry_of(s1, rid), False)
    s2.decide(rid, entry_of(s2, rid), True)
    tp.save_changes(driver, q, s1.changes())
    new_keep = s1.rows[rid]["photo_id"]
    check("first window saved: kept", decision_of(driver, new_keep), [("kept", "DATE NOT NULL")])
    check("second window: SaveConflict", save_conflict(driver, q, s2), True)
    check("nothing of the second window saved", (names_on(driver, new_keep), names_on(driver, old["unique_keep.jpg"])),
          ([], ["baby finger"]))

    print("C4. Move refused when the old Photo got a File in between (another location scanned)")
    s, _ = open_s(driver, q, rc)
    rid = row_of(s, "unique_conflict.jpg")
    check("decision", s.decide(rid, entry_of(s, rid), True), "moved")
    other = tmp / "other"
    other.mkdir()
    (other / "unique_conflict.jpg").write_bytes(originals["unique_conflict.jpg"])  # the old content
    scan(other, "Replace other", OTHER_REF, new=True)
    check("SaveConflict", save_conflict(driver, q, s), True)
    new_conflict = s.rows[rid]["photo_id"]
    check("nothing saved: old keeps its tag, new has none, no decision",
          (names_on(driver, old["unique_conflict.jpg"]), names_on(driver, new_conflict), decision_of(driver, new_conflict)),
          (["sister finger"], [], [(None, "NULL")]))
    s, _ = open_s(driver, q, rc)
    rid = row_of(s, "unique_conflict.jpg")
    check("re-opened: now offered as copy", entry_of(s, rid)["old_has_file"], True)


def check_reload(driver, q, rc):
    print("D. Re-scan and re-load keep the decisions; only the undecided one is pending")
    before = {r["d"] for r in tp.run_read(driver, "MATCH ()-[r:REPLACES]->() RETURN r.tags_decision AS d")}
    dates = one(driver, "MATCH ()-[r:REPLACES]->() WHERE r.tags_decision IS NOT NULL RETURN count(r)")
    scan(rc, "Replace check", REF)
    after = {r["d"] for r in tp.run_read(driver, "MATCH ()-[r:REPLACES]->() RETURN r.tags_decision AS d")}
    check("decisions unchanged", (after, one(driver, "MATCH ()-[r:REPLACES]->() WHERE r.tags_decision IS NOT NULL "
                                                     "RETURN count(r)")), (before, dates))
    s, _ = open_s(driver, q, rc)
    check("pending rows", sorted(s.rows[rid]["paths"][0].name for rid in s.rows if s.pending(rid)),
          ["unique_conflict.jpg"])


def check_window(driver, q, rc):
    print("E. Window (hidden): notice bar, warning cell, panel, decide, Undo")
    win = tk.Tk()
    win.withdraw()
    try:
        app = tp.TagApp(win, rc, "test", *open_s(driver, q, rc),
                        save_fn=lambda ch: tp.save_changes(driver, q, ch),
                        reload_fn=lambda: open_s(driver, q, rc), backup_fn=lambda: (None, []))
        win.update()
        missing_line = '⚠ 1 file of this location was not found by a scan. See docs/cleaning-up.md, "Missing files".'
        decide_line = "⚠ 1 photo needs a decision: click each ⚠ row and read the details under the picture."
        check("notice bar shown, both lines", (bool(app.notice.winfo_manager()), app.notice.cget("text")),
              (True, f"{missing_line}\n{decide_line}"))
        rid = row_of(app.s, "unique_conflict.jpg")
        check("warning in the Persons cell: only ⚠", app.table.set(rid, "persons"), "⚠")
        app.table.selection_set(rid)
        win.update()
        check("panel buttons", buttons(app.replace_frame),
              ["Same picture (copy the tags)", "Different picture (keep separate)"])
        entry = entry_of(app.s, rid)
        app.decide_replace(entry, True)
        win.update()
        check("after decide: cell, entry, Undo button", (app.table.set(rid, "persons"), app.entry.get(),
                                                        buttons(app.replace_frame)),
              ("sister finger  (same picture, tags copied: not saved yet)", "sister finger", ["Undo"]))
        check("after decide: decision line gone from the bar", app.notice.cget("text"), missing_line)
        app.undo_replace(entry)
        win.update()
        check("after Undo: warning and decision line again, not dirty",
              (app.table.set(rid, "persons"), app.notice.cget("text"), app.s.is_dirty()),
              ("⚠", f"{missing_line}\n{decide_line}", False))
        other = row_of(app.s, "city_2021.jpg")
        app.table.selection_set(other)
        win.update()
        check("row without replacement: panel hidden", bool(app.replace_frame.winfo_manager()), False)

        print("E2. Missing file back: missing line gone after a scan; bar hidden once nothing is left to decide")
        shutil.copy(FIXTURES / "no_exif.jpg", rc / "no_exif.jpg")
        scan(rc, "Replace check", REF)
        app.reload()
        win.update()
        check("missing line gone, decision line stays", (app.info["missing"], app.notice.cget("text")),
              (0, decide_line))
        app.table.selection_set(rid)
        win.update()
        app.decide_replace(entry_of(app.s, rid), False)
        win.update()
        check("decided: bar hidden", bool(app.notice.winfo_manager()), False)
    finally:
        win.destroy()


def buttons(widget):
    found = []
    for child in widget.winfo_children():
        found += [child.cget("text")] if isinstance(child, ttk.Button) else buttons(child)
    return found


# ---------------------------------------------------------------------------
def main():
    # Labels contain '⚠': never fail on a console that cannot show it.
    # https://docs.python.org/3/library/io.html#io.TextIOWrapper.reconfigure
    sys.stdout.reconfigure(errors="backslashreplace")
    driver = base.connect_to_test()
    q = tp.load_queries()
    try:
        with tempfile.TemporaryDirectory() as tmp_name:  # https://docs.python.org/3/library/tempfile.html
            tmp = Path(tmp_name).resolve()
            rc, old, originals = setup(driver, q, tmp)
            check_reading(driver, q, rc, old)
            check_undo(driver, q, rc)
            check_saves(driver, q, rc, old, originals, tmp)
            check_reload(driver, q, rc)
            check_window(driver, q, rc)
            time.sleep(0.2)  # let Windows release the image files before the folder is deleted
    finally:
        print("Reset: delete all nodes, git restore data/test, load.cypher, restore_tags.cypher (tags_fixture)")
        driver.close()
        driver = connect("test")
        base.reset(driver)
        refs = [r["ref"] for r in tp.run_read(driver, "MATCH (s:StorageLocation) RETURN s.source_ref AS ref")]
        check("after reset: only test:fixtures, File 9, Photo 8, no REPLACES, data/test clean",
              (refs, one(driver, "MATCH (f:File) RETURN count(f)"), one(driver, "MATCH (p:Photo) RETURN count(p)"),
               one(driver, "MATCH ()-[r:REPLACES]->() RETURN count(r)"), base.git_data_test_clean()),
              (["test:fixtures"], 9, 8, 0, True))
        driver.close()
    print(f"\n{base.count} checks, {len(base.failures)} failed" + (f": {base.failures}" if base.failures else ""))
    return 1 if base.failures else 0


if __name__ == "__main__":
    sys.exit(main())
