"""
Automatic test of tools/tag_photos.py against the TEST database (neo4j-test) only.

Run (from the project root), with neo4j-test running and the test data loaded (see README "Testing"):
    .venv\\Scripts\\python tests\\check_tag_photos.py

What it does:
- Refuses to run unless it is connected to neo4j-test (port 7688) AND the graph holds exactly one
  StorageLocation, source_ref 'test:fixtures', with File 9 / Photo 8 (the loaded test fixtures).
- Resets the tags at the start and at the end: deletes all Person, Face and Counter nodes and restores
  data/test/tags_fixture/ with restore_tags.cypher (docker exec photo_project_graph_test).
- Checks reading, editing, Save (incl. conflicts and the person_id counter), backups and the window.
- Its own backups go to data/test/tags_backup_check/ (deleted at the end, never your tags_backup/);
  modified copies of the fixtures go to a temporary folder outside the project.
Prints PASS/FAIL per check. Exit code: 0 all passed, 1 a check failed, 2 could not run.
Only synthetic test data is used, so the output is safe to share.
"""

import csv
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "tools"))
import tag_photos as tp  # noqa: E402

FIXTURES = (PROJECT_ROOT / "tests" / "fixtures").resolve()
TAGS_FIXTURE = PROJECT_ROOT / "data" / "test" / "tags_fixture"
BACKUP_CHECK = PROJECT_ROOT / "data" / "test" / "tags_backup_check"  # seen by neo4j-test as /import/test/...
SOURCE_REF = "test:fixtures"
CONTAINER = "photo_project_graph_test"
# The password is taken from the container's NEO4J_AUTH and never printed.
AUTH = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
LOAD_HELP = """Start and load the test database first (from the project root):
  docker compose --profile test up -d neo4j-test
  $auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/load.cypher --param `"file_path_root => 'file:///test/'`\""""

failures = []
count = 0


def check(label, got, want):
    global count
    count += 1
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f"  (expected {want!r})"))
    if not ok:
        failures.append(label)


def stop(message):
    print(f"NOT RUN: {message}", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def cypher_shell(args):
    """Run cypher-shell inside the test container. https://neo4j.com/docs/operations-manual/current/cypher-shell/"""
    return subprocess.run(["docker", "exec", CONTAINER, "sh", "-c", f"{AUTH}; cypher-shell {args}"],
                          check=True, capture_output=True, text=True).stdout


def restore(path_root):
    cypher_shell(f"-f /scripts/restore_tags.cypher --param \"file_path_root => '{path_root}'\"")


def restore_checks():
    return cypher_shell("--format plain -f /scripts/check_test_restore.cypher")


def reset(driver):
    """Tags back to the committed fixture."""
    driver.execute_query("MATCH (n) WHERE n:Person OR n:Face OR n:Counter DETACH DELETE n", database_="neo4j")
    restore("file:///test/tags_fixture/")


def one(driver, cypher, **params):
    rows = tp.run_read(driver, cypher, **params)
    return list(rows[0].values())[0] if rows else None


def open_s(driver, q, folder=FIXTURES, source_ref=SOURCE_REF):
    return tp.open_folder(driver, q, folder, source_ref)[0]


def row_of(s, rel_path, folder=FIXTURES):
    """Row id of the row that contains this file (path relative to the folder)."""
    return next(rid for rid, r in s.rows.items() if any(p.relative_to(folder).as_posix() == rel_path
                                                        for p in r["paths"]))


def add(s, photo, names):
    rid = row_of(s, photo)
    s.set_names(rid, s.names_text(rid) + "; " + names)


def remove(s, photo, name):
    rid = row_of(s, photo)
    s.set_names(rid, "; ".join(n for n in s.names_text(rid).split("; ") if n.casefold() != name.casefold()))


def age(driver, photo_file, person):
    return one(driver, "MATCH (:File {file_name: $f})-[:FILE_OF]->(:Photo)<-[:DETECTED_IN]-(fa:Face)"
                       "-[:OF_PERSON]->(:Person {fullname: $n}) RETURN DISTINCT fa.age_in_photo", f=photo_file, n=person)


def person_count(driver, photo_file):
    return one(driver, "MATCH (:File {file_name: $f})-[:FILE_OF]->(p:Photo) RETURN DISTINCT p.person_count",
               f=photo_file)


def faces(driver):
    return one(driver, "MATCH (f:Face) RETURN count(f)")


def csv_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        r = list(csv.reader(f))
    return r[0], sorted(r[1:])


def save_expect_conflict(driver, q, s, label):
    try:
        tp.save_changes(driver, q, s.changes())
        check(label, "saved", "SaveConflict")
    except tp.SaveConflict:
        check(label, "SaveConflict", "SaveConflict")


# ---------------------------------------------------------------------------
# Safety: only neo4j-test, only the loaded fixtures
# ---------------------------------------------------------------------------
def connect_to_test():
    if not tp.DATABASES["test"]["uri"].endswith(":7688"):
        stop("tag_photos.DATABASES['test'] is not port 7688 (neo4j-test).")
    try:
        queries = tp.load_queries()
        driver = tp.connect("test")
    except (FileNotFoundError, ValueError, ConnectionError) as e:
        stop(f"{e}\n{LOAD_HELP}")
    locations = tp.run_read(driver, queries["read_locations"])
    if [loc["source_ref"] for loc in locations] != [SOURCE_REF]:
        driver.close()
        stop(f"this graph does not hold exactly one StorageLocation '{SOURCE_REF}'; nothing was changed.")
    files = one(driver, "MATCH (f:File) RETURN count(f)")
    photos = one(driver, "MATCH (p:Photo) RETURN count(p)")
    if (files, photos) != (9, 8):
        driver.close()
        stop(f"expected File 9 / Photo 8, found {files} / {photos}.\n{LOAD_HELP}")
    return driver, queries


# ---------------------------------------------------------------------------
# A. Reading
# ---------------------------------------------------------------------------
def check_reading(driver, q):
    print("A. Reading the fixtures folder")
    s, info = tp.open_folder(driver, q, FIXTURES, SOURCE_REF)
    check("location", (info["text"], info["warning"]), ("fixtures", None))
    check("counter read on open", s.counter_last, 10)
    check("all rows taggable photos", {r["kind"] for r in s.rows.values()}, {"photo"})
    check("8 photo rows (duplicate grouped)", len(s.rows), 8)
    check("duplicate: one row, two paths", sorted(p.relative_to(FIXTURES).as_posix()
                                                 for p in s.rows[row_of(s, "beach_2019.jpg")]["paths"]),
          ["backup/beach_2019.jpg", "beach_2019.jpg"])
    expected = {
        "beach_2019.jpg": "baby finger; Dady finger; Momy finger",
        "city_2021.jpg": "Brother finger; Dady finger",
        "city_2021_resaved.jpg": "",
        "family_2023.jpg": "Grama finger; Grandpa Finger; Momy finger",
        "mountain_2020.jpg": "Brother finger; sister finger",
        "no_exif.jpg": "baby finger; Brother finger; sister finger",
        "party_2022.jpg": "baby finger; Kompis 1; Kompis 2",
        "phone_2024.heic": "Grama finger; Grama2 finger",
    }
    check("tags per photo (sorted by name)", {f: s.names_text(row_of(s, f)) for f in expected}, expected)
    check("10 persons", len(s.persons), 10)
    check("photos per person", {pid: s.usage(pid) for pid in sorted(s.persons)},
          {"p0001": 2, "p0002": 2, "p0003": 3, "p0004": 3, "p0005": 2, "p0006": 1, "p0007": 2,
           "p0008": 1, "p0009": 1, "p0010": 1})
    check("not dirty after open", s.is_dirty(), False)

    print("A2. A copy with one changed file and one new file (temporary folder)")
    with tempfile.TemporaryDirectory() as tmp:  # https://docs.python.org/3/library/tempfile.html
        copy_dir = Path(tmp).resolve() / "fixtures_copy"
        shutil.copytree(FIXTURES, copy_dir)
        with open(copy_dir / "party_2022.jpg", "ab") as f:
            f.write(b"x")  # size changes
        shutil.copy(copy_dir / "no_exif.jpg", copy_dir / "new_unscanned.jpg")
        s2 = open_s(driver, q, copy_dir)
        grey = sorted((r["paths"][0].name, r["kind"], r["reason"]) for r in s2.rows.values() if r["kind"] != "photo")
        check("greyed out rows", grey, [("new_unscanned.jpg", "not_scanned", tp.REASON_NOT_SCANNED),
                                        ("party_2022.jpg", "changed", tp.REASON_CHANGED)])
        rid = row_of(s2, "party_2022.jpg", copy_dir)
        check("greyed out row cannot be tagged", (s2.editable(rid), s2.set_names(rid, "Someone")), (False, False))

    print("A3. A folder in no scanned location (real drive serial; only the test location exists)")
    s3, info3 = tp.open_folder(driver, q, FIXTURES)
    check("location", info3["text"], "none (not scanned)")
    check("all 9 files greyed out, no_location", (len(s3.rows), {r["kind"] for r in s3.rows.values()}),
          (9, {"no_location"}))

    print("A4. find_location (made-up vol: refs, no database)")
    locs = [{"storage_id": "photos", "name": "Photos", "source_ref": "vol:AAAA-0001:/Photos"},
            {"storage_id": "y2019", "name": "2019", "source_ref": "vol:AAAA-0001:/Photos/2019"},
            {"storage_id": "other", "name": "Other", "source_ref": "vol:BBBB-0002:/Photos"}]
    cases = {"vol:AAAA-0001:/photos/2020/summer": ("photos", 2, False),  # case ignored, 2 levels down
             "vol:AAAA-0001:/Photos/2019/x": ("y2019", 1, True),        # innermost of nested; warning
             "vol:AAAA-0001:/Photos2": (None, 0, False),                # /Photos does not contain /Photos2
             "vol:aaaa-0001:/PHOTOS": ("photos", 0, False),             # serial and folder case ignored
             "vol:CCCC-0003:/Photos": (None, 0, False)}                 # other drive
    for ref, want in cases.items():
        loc, up, warning = tp.find_location(ref, locs, exact=False)
        check(ref, (loc["storage_id"] if loc else None, up, warning is not None), want)


# ---------------------------------------------------------------------------
# B. Editing in memory (nothing saved)
# ---------------------------------------------------------------------------
def check_editing(driver, q):
    print("B. Editing in memory")
    s = open_s(driver, q)
    beach = row_of(s, "beach_2019.jpg")
    check("typed names applied", s.set_names(beach, "  dady   FINGER ; New Person; momy finger;Momy Finger"), True)
    check("case-insensitive match, duplicates dropped", s.names_text(beach), "Dady finger; New Person; Momy finger")
    check("new person gets the next id", s.find_by_name("new person"), "p0011")
    check("dirty", s.is_dirty(), True)
    check("baby removed from beach: 2 photos", s.usage("p0003"), 2)
    check("rename onto an existing name refused", s.update_person("p0011", "dady finger", "", "", ""),
          "p0001 already has this name. Merging two persons is not supported yet.")
    check("empty first name refused", s.update_person("p0011", "New Person", "  ", "Person", ""),
          "The first name cannot be empty.")
    check("empty last name accepted", s.update_person("p0011", "New Person", "New", "", ""), None)
    check("impossible date refused", s.update_person("p0011", "New Person", "New", "Person", "1990-02-30"),
          "This date does not exist.")
    check("wrong date format refused", s.update_person("p0011", "New Person", "New", "Person", "02/03/1990")
          is not None, True)
    check("future date refused", s.update_person("p0011", "New Person", "New", "Person", "2999-01-01"),
          "The birth date is in the future.")
    check("';' in a name refused", s.update_person("p0011", "A; B", "", "", "") is not None, True)
    check("person in a photo cannot be deleted", s.can_delete("p0001"), False)
    s.set_names(beach, "Dady finger; Momy finger; baby finger")
    check("undo: tags as before, order ignored", s.tags_changed(beach), False)
    check("unused new person can be deleted", s.can_delete("p0011"), True)
    check("delete it", s.delete_person("p0011"), True)
    check("back to no changes", (s.is_dirty(), s.changes()),
          (False, {"new_ids": [], "persons": [], "removed_faces": [], "added_faces": [], "deleted_persons": [],
                   "decisions": []}))


# ---------------------------------------------------------------------------
# C. Save to the graph
# ---------------------------------------------------------------------------
def check_save(driver, q):
    print("C1. Add an existing person (Momy -> city_2021)")
    s = open_s(driver, q)
    add(s, "city_2021.jpg", "momy FINGER")
    tp.save_changes(driver, q, s.changes())
    check("faces", faces(driver), 19)
    check("city person_count", person_count(driver, "city_2021.jpg"), 3)
    check("Momy age in city (2021-05-20, born 1968-01-02)", age(driver, "city_2021.jpg", "Momy finger"), 53)
    check("matching_date is a DATE", one(driver, "MATCH (:Person {person_id:'p0002'})<-[o:OF_PERSON]-(:Face)"
                                                 "-[:DETECTED_IN]->(:Photo)<-[:FILE_OF]-(:File {file_name:'city_2021.jpg'}) "
                                                 "RETURN valueType(o.matching_date)"), "DATE NOT NULL")

    print("C2. A new name -> p0011, counter 11")
    s = open_s(driver, q)
    add(s, "city_2021_resaved.jpg", "New Person")
    check("new id", s.find_by_name("new person"), "p0011")
    tp.save_changes(driver, q, s.changes())
    check("counter", one(driver, "MATCH (c:Counter {name:'person_id'}) RETURN c.last"), 11)
    check("resaved person_count", person_count(driver, "city_2021_resaved.jpg"), 1)
    check("age without birth date is null", age(driver, "city_2021_resaved.jpg", "New Person"), None)

    print("C3. Remove a tag (baby from beach)")
    s = open_s(driver, q)
    remove(s, "beach_2019.jpg", "baby finger")
    tp.save_changes(driver, q, s.changes())
    check("faces", faces(driver), 19)
    check("beach person_count", person_count(driver, "beach_2019.jpg"), 2)
    check("baby still a person", one(driver, "MATCH (p:Person {person_id:'p0003'}) RETURN count(p)"), 1)
    check("baby photos", one(driver, "MATCH (:Person {person_id:'p0003'})<-[:OF_PERSON]-(f:Face) RETURN count(f)"), 2)

    print("C4. Rename p0011")
    s = open_s(driver, q)
    check("rename accepted", s.update_person("p0011", "Renamed Person", "New", "Person", ""), None)
    tp.save_changes(driver, q, s.changes())
    check("fullname", one(driver, "MATCH (p:Person {person_id:'p0011'}) RETURN p.fullname"), "Renamed Person")
    check("first/last re-split", one(driver, "MATCH (p:Person {person_id:'p0011'}) "
                                             "RETURN p.first_name + '|' + p.last_name"), "Renamed|Person")
    check("still tagged", one(driver, "MATCH (:Person {person_id:'p0011'})<-[:OF_PERSON]-(f:Face) RETURN count(f)"), 1)
    s = open_s(driver, q)
    check("empty last name accepted", s.update_person("p0011", "Renamed Person", "Renamed", "", ""), None)
    tp.save_changes(driver, q, s.changes())
    check("empty last name removes the property (as a restore does)",
          one(driver, "MATCH (p:Person {person_id:'p0011'}) RETURN p.last_name IS NULL"), True)
    check("read back as empty", open_s(driver, q).persons["p0011"]["last_name"], "")

    print("C5. Birth date of Dady 1969-01-01 -> 1970-01-01: ages change in all his photos")
    s = open_s(driver, q)
    p = s.persons["p0001"]
    check("date accepted", s.update_person("p0001", p["fullname"], p["first_name"], p["last_name"], "1970-01-01"),
          None)
    tp.save_changes(driver, q, s.changes())
    check("birth_date", one(driver, "MATCH (p:Person {person_id:'p0001'}) RETURN toString(p.birth_date)"),
          "1970-01-01")
    check("Dady age beach (2019-07-14)", age(driver, "beach_2019.jpg", "Dady finger"), 49)
    check("Dady age city (2021-05-20)", age(driver, "city_2021.jpg", "Dady finger"), 51)
    s = open_s(driver, q)
    p = s.persons["p0001"]
    s.update_person("p0001", p["fullname"], p["first_name"], p["last_name"], "")
    tp.save_changes(driver, q, s.changes())
    check("empty birth date removes the property",
          one(driver, "MATCH (p:Person {person_id:'p0001'}) RETURN p.birth_date IS NULL"), True)
    check("age then null", age(driver, "beach_2019.jpg", "Dady finger"), None)

    print("C6. Untag and delete p0011 in one Save; the next new person is p0012, not p0011")
    s = open_s(driver, q)
    remove(s, "city_2021_resaved.jpg", "Renamed Person")
    check("can delete after untag", s.can_delete("p0011"), True)
    s.delete_person("p0011")
    tp.save_changes(driver, q, s.changes())
    check("p0011 gone", one(driver, "MATCH (p:Person {person_id:'p0011'}) RETURN count(p)"), 0)
    s = open_s(driver, q)
    add(s, "city_2021_resaved.jpg", "Another Person")
    check("next id", s.find_by_name("another person"), "p0012")
    tp.save_changes(driver, q, s.changes())
    check("counter", one(driver, "MATCH (c:Counter {name:'person_id'}) RETURN c.last"), 12)

    print("C7. Conflict: two windows create a new person")
    a, b = open_s(driver, q), open_s(driver, q)
    add(a, "no_exif.jpg", "Conflict A")
    add(b, "no_exif.jpg", "Conflict B")
    check("both got p0013", (a.find_by_name("conflict a"), b.find_by_name("conflict b")), ("p0013", "p0013"))
    tp.save_changes(driver, q, a.changes())
    faces_before = faces(driver)
    save_expect_conflict(driver, q, b, "second save cancelled")
    check("p0013 is A", one(driver, "MATCH (p:Person {person_id:'p0013'}) RETURN p.fullname"), "Conflict A")
    check("no Conflict B", one(driver, "MATCH (p:Person {fullname:'Conflict B'}) RETURN count(p)"), 0)
    check("faces unchanged by the cancelled save", faces(driver), faces_before)

    print("C8. Conflict: two windows remove the same tag")
    a, b = open_s(driver, q), open_s(driver, q)
    remove(a, "no_exif.jpg", "Conflict A")
    remove(b, "no_exif.jpg", "Conflict A")
    tp.save_changes(driver, q, a.changes())
    save_expect_conflict(driver, q, b, "second save cancelled")


# ---------------------------------------------------------------------------
# D. Backups
# ---------------------------------------------------------------------------
def check_backups(driver, q, expected_checks):
    print("D1. Backup of the fixture state = the fixture files")
    reset(driver)
    name, removed = tp.backup_tags(driver, q, BACKUP_CHECK)
    check("folder written", name is not None and tp.BACKUP_NAME.match(name) is not None, True)
    check("nothing deleted", removed, [])
    check("five files", sorted(p.name for p in (BACKUP_CHECK / name).iterdir()),
          sorted(f"{t}.csv" for t in tp.BACKUP_TABLES))
    for t in tp.BACKUP_TABLES:
        check(f"{t}.csv = fixture (header + sorted rows)",
              csv_rows(BACKUP_CHECK / name / f"{t}.csv") == csv_rows(TAGS_FIXTURE / f"{t}.csv"), True)
    raw = (BACKUP_CHECK / name / "persons.csv").read_bytes()
    check("UTF-8 without BOM, LF only", (raw[:3] != b"\xef\xbb\xbf", b"\r\n" not in raw), (True, True))
    check("no .tmp left", (BACKUP_CHECK / ".tmp").exists(), False)

    print("D2. Unchanged -> no new folder")
    check("skipped", tp.backup_tags(driver, q, BACKUP_CHECK)[0], None)
    check("still one folder", len(tp.list_backups(BACKUP_CHECK)), 1)

    print("D3. Round trip: delete all tags, restore FROM THE BACKUP, same checks as the fixture")
    driver.execute_query("MATCH (n) WHERE n:Person OR n:Face OR n:Counter DETACH DELETE n", database_="neo4j")
    restore(f"file:///test/{BACKUP_CHECK.name}/{name}/")
    check("check_test_restore.cypher output identical", restore_checks() == expected_checks, True)

    print("D4. Save with a change -> new backup")
    s = open_s(driver, q)
    add(s, "city_2021.jpg", "New Person")
    tp.save_changes(driver, q, s.changes())
    name2, _ = tp.backup_tags(driver, q, BACKUP_CHECK)
    check("new folder", name2 is not None and name2 != name, True)
    check("faces.csv rows", len(csv_rows(BACKUP_CHECK / name2 / "faces.csv")[1]), 19)
    check("counters.csv", csv_rows(BACKUP_CHECK / name2 / "counters.csv")[1], [["person_id", "11"]])
    check("new person: empty birth date", [r for r in csv_rows(BACKUP_CHECK / name2 / "persons.csv")[1]
                                           if r[0] == "p0011"], [["p0011", "New Person", "New", "Person", ""]])

    tables = tp.export_tags(driver, q)

    def variant(i):  # different content each time, so no backup is skipped as unchanged
        return dict(tables, counters=(["name", "last"], [["person_id", i]]))

    with tempfile.TemporaryDirectory() as tmp:
        pr = Path(tmp) / "tags_backup"
        (pr / "my notes").mkdir(parents=True)
        base = datetime(2026, 1, 1, tzinfo=timezone.utc)

        print("D5. Keep 30; only time-named folders count")
        names = []
        for i in range(31):
            n, rem = tp.write_backup(pr, variant(i), base + timedelta(hours=i))
            names.append(n)
        check("31st write deletes the oldest", rem, [names[0]])
        check("30 backups remain, the newest ones", [d.name for d in tp.list_backups(pr)], names[1:])
        check("other folder left alone", (pr / "my notes").is_dir(), True)

        print("D6. Same second -> next second; clock went back -> after the newest")
        check("same second", tp.write_backup(pr, variant(100), base + timedelta(hours=30))[0],
              (base + timedelta(hours=30, seconds=1)).strftime(tp.BACKUP_TIME_FORMAT))
        check("clock back", tp.write_backup(pr, variant(101), base)[0],
              (base + timedelta(hours=30, seconds=2)).strftime(tp.BACKUP_TIME_FORMAT))

        print("D7. Leftover .tmp cleaned; a failed write deletes nothing")
        (pr / ".tmp").mkdir()
        (pr / ".tmp" / "junk.txt").write_text("x")
        n = tp.write_backup(pr, variant(102), base + timedelta(days=5))[0]
        check("written after a leftover .tmp", n is not None and not (pr / ".tmp").exists(), True)
        before = [d.name for d in tp.list_backups(pr)]
        broken = {k: v for k, v in tables.items() if k != "counters"}  # writing stops at the missing table
        try:
            tp.write_backup(pr, broken, base + timedelta(days=6))
            check("failed write raises", False, True)
        except KeyError:
            check("failed write raises", True, True)
        check("backups unchanged after the failure", [d.name for d in tp.list_backups(pr)], before)


# ---------------------------------------------------------------------------
# E. Window (hidden)
# ---------------------------------------------------------------------------
def check_window(driver, q):
    print("E. Window: type, Save, backup in the status line, selection kept")
    reset(driver)
    win = tk.Tk()
    win.withdraw()
    app = tp.TagApp(win, FIXTURES, "test", *tp.open_folder(driver, q, FIXTURES, SOURCE_REF),
                    save_fn=lambda ch: tp.save_changes(driver, q, ch),
                    reload_fn=lambda: tp.open_folder(driver, q, FIXTURES, SOURCE_REF),
                    backup_fn=lambda: tp.backup_tags(driver, q, BACKUP_CHECK))
    rid = row_of(app.s, "no_exif.jpg")
    app.table.selection_set(rid)
    win.update()  # handle the selection event as the running window would (no mainloop in a test)
    check("row selected", app.current, rid)
    app.entry.insert("end", "; Window Person")
    n_before = len(tp.list_backups(BACKUP_CHECK))
    check("save returns True", app.save(), True)
    win.update()
    check("one more backup", len(tp.list_backups(BACKUP_CHECK)), n_before + 1)
    newest = tp.list_backups(BACKUP_CHECK)[-1].name
    check("status line", app.status.get().endswith(f"test database  |  saved, backup {newest}"), True)
    check("selection kept", (app.table.selection(), app.current), ((rid,), rid))
    check("row shows the new name", "Window Person" in app.table.set(rid, "persons"), True)
    check("in the graph", one(driver, "MATCH (p:Person {fullname:'Window Person'}) RETURN count(p)"), 1)

    print("E2. A failing backup does not undo the Save")
    original_warning = tp.messagebox.showwarning
    tp.messagebox.showwarning = lambda *a, **k: None  # no dialog in an automatic test
    try:
        app.backup_fn = lambda: (_ for _ in ()).throw(OSError("disk full (simulated)"))
        app.entry.insert("end", "; Second Window Person")
        check("save still True", app.save(), True)
        check("status shows the failure", app.status.get().endswith("saved, backup FAILED"), True)
        check("the Save is in the graph",
              one(driver, "MATCH (p:Person {fullname:'Second Window Person'}) RETURN count(p)"), 1)
    finally:
        tp.messagebox.showwarning = original_warning
        win.destroy()


# ---------------------------------------------------------------------------
def main():
    driver, q = connect_to_test()
    if BACKUP_CHECK.exists():
        shutil.rmtree(BACKUP_CHECK)
    try:
        print("Reset tags to data/test/tags_fixture/")
        reset(driver)
        expected_checks = restore_checks()
        check_reading(driver, q)
        check_editing(driver, q)
        check_save(driver, q)
        check_backups(driver, q, expected_checks)
        check_window(driver, q)
        print("Reset tags to data/test/tags_fixture/")
        reset(driver)
        check("check_test_restore.cypher output as at the start", restore_checks() == expected_checks, True)
    except BaseException:
        print("Stopped by an error: resetting the tags to data/test/tags_fixture/ before exiting.", file=sys.stderr)
        reset(driver)
        raise
    finally:
        if BACKUP_CHECK.exists():
            shutil.rmtree(BACKUP_CHECK)
        driver.close()
    print(f"\n{count} checks, {len(failures)} failed" + (f": {failures}" if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
