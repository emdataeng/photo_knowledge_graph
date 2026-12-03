"""
Automatic test of the Scan button (scan_runner.py and the Scan parts of tools/tag_photos.py, ADR 0022)
against the TEST database (neo4j-test) only.

Run (from the project root), with neo4j-test running and the test data loaded (see README "Testing"):
    .venv\\Scripts\\python tests\\check_scan_button.py

What it does:
- Refuses to run unless it is connected to neo4j-test (port 7688), the graph holds exactly one
  StorageLocation (source_ref 'test:fixtures'), and data/test/ has no uncommitted changes (the button's scans
  write data/test/, like any test scan; the script puts back the committed files at the end).
- Scans copies of the fixtures in a temporary folder outside the project as extra test locations
  ("Scan check", "Scan new", "Scan cancel", source_ref test:...), through the same code the button uses.
- Stops and starts the test container once, to check a scan with the database down.
- At the end (also after an error) resets the test database to the committed state: deletes ALL nodes,
  `git restore data/test`, loads data/test/ with load.cypher and restores data/test/tags_fixture/.
Prints PASS/FAIL per check. Exit code: 0 all passed, 1 a check failed, 2 could not run.
Only synthetic test data is used, so the output is safe to share.
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "tools"))
import scan_photos  # noqa: E402
import scan_runner as sr  # noqa: E402
import tag_photos as tp  # noqa: E402
from graph_db import DATABASES, connect  # noqa: E402

FIXTURES = (PROJECT_ROOT / "tests" / "fixtures").resolve()
DATA_TEST = PROJECT_ROOT / "data" / "test"
CONTAINER = DATABASES["test"]["container"]
AUTH = sr.AUTH  # the password is taken from the container's NEO4J_AUTH and never printed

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


def one(driver, cypher, **params):
    rows = tp.run_read(driver, cypher, **params)
    return list(rows[0].values())[0] if rows else None


def location(driver, storage_id):
    rows = tp.run_read(driver, "MATCH (s:StorageLocation {storage_id: $sid}) "
                               "RETURN s.name AS name, s.type AS type, s.source_ref AS ref, "
                               "s.last_scan_id AS last, s.last_scan_scope AS scope, "
                               "COUNT { (:File)-[:STORED_ON]->(s) } AS files", sid=storage_id)
    return rows[0] if rows else None


def scan_ids_by_path(driver, storage_id):
    return {r["path"]: r["scan"] for r in tp.run_read(
        driver, "MATCH (f:File)-[r:STORED_ON]->(:StorageLocation {storage_id: $sid}) "
                "RETURN f.path AS path, r.last_scan_id AS scan", sid=storage_id)}


def manifest_scan_id():
    path = DATA_TEST / scan_photos.MANIFEST
    return json.loads(path.read_text(encoding="utf-8"))["scan_id"] if path.exists() else None


def run(command, **kwargs):
    events = []
    result = sr.ScanRun("test", command, **kwargs).run(events.append)
    return result, events


def wait_for_database(seconds=90):
    """After `docker start`: wait until neo4j-test accepts connections again."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            connect("test").close()
            return True
        except ConnectionError:
            time.sleep(2)
    return False


def git_data_test_clean():
    out = subprocess.run(["git", "status", "--porcelain", "--", "data/test"], cwd=PROJECT_ROOT,
                         check=True, capture_output=True, text=True).stdout
    return out.strip() == ""


def reset(driver):
    """Test database back to the committed state (README "Testing")."""
    driver.execute_query("MATCH (n) DETACH DELETE n", database_="neo4j")
    shutil.rmtree(DATA_TEST / scan_photos.TMP_DIR, ignore_errors=True)
    subprocess.run(["git", "restore", "--", "data/test"], cwd=PROJECT_ROOT, check=True)
    cypher_shell("-f /scripts/load.cypher --param \"file_path_root => 'file:///test/'\"")
    cypher_shell("-f /scripts/restore_tags.cypher --param \"file_path_root => 'file:///test/tags_fixture/'\"")


# ---------------------------------------------------------------------------
# A. Commands and progress lines (no database)
# ---------------------------------------------------------------------------
def check_commands():
    print("A. Commands and progress lines (ADR 0022)")
    py = sys.executable
    out = str(PROJECT_ROOT / "data" / "test")
    check("scan, all options", sr.scan_command("test", Path("C:/x"), "Name", "disk", Path("C:/x/sub"), "test:x"),
          [py, str(sr.SCANNER), "--db", "test", "--source", str(Path("C:/x")), "--out", out,
           "--location-name", "Name", "--location-type", "disk", "--scope", str(Path("C:/x/sub")),
           "--source-ref", "test:x"])
    check("scan, no type / scope / ref", sr.scan_command("real", Path("C:/x"), "Name"),
          [py, str(sr.SCANNER), "--db", "real", "--source", str(Path("C:/x")),
           "--out", str(PROJECT_ROOT / "data" / "real"), "--location-name", "Name"])
    check("verify", sr.verify_command("test"), [py, str(sr.SCANNER), "--verify", "--out", out])
    check("load test", sr.load_command("test"),
          ["docker", "exec", "photo_project_graph_test", "sh", "-c",
           f"{AUTH}; cypher-shell -f /scripts/load.cypher --param \"file_path_root => 'file:///test/'\""])
    check("load real: container and root", (sr.load_command("real")[2], "file:///real/" in sr.load_command("real")[5]),
          ("photo_project_graph_real", True))
    check("parse progress", sr.parse_progress("Progress: 12 / 40 files (3 unchanged)"), (12, 40, 3))
    check("other line is not progress", sr.parse_progress("Progress of something"), None)

    lines, t = [], [0.0]
    p = scan_photos.Progress(10, clock=lambda: t[0], write=lines.append)
    for done, now in enumerate([0.0, 0.5, 1.0, 1.99, 2.0, 2.5, 4.1, 4.2, 4.3, 4.4], start=1):
        t[0] = now
        p.update(done, done // 2)
    check("progress lines at files 1, 5, 7, 10", [sr.parse_progress(ln)[0] for ln in lines], [1, 5, 7, 10])
    check("progress line format", lines[-1], "Progress: 10 / 10 files (5 unchanged)")

    print("A1b. Result colour (level) and headline")
    loaded = dict(sr.new_result(), reached=3, load_ok=True, scan_exit=0, verify_ok=True, scan_lines=["Scan x: 9 files"])
    cases = [("all loaded", loaded, "ok", "✔ Scan done, all OK"),
             ("scanner warning", dict(loaded, scan_lines=["WARNING: 1 file was not found"]), "attention",
              "⚠ Scan done, needs attention: see below"),
             ("unreadable files (exit 1)", dict(loaded, scan_exit=1), "attention",
              "⚠ Scan done, needs attention: see below"),
             ("load failed", dict(loaded, load_ok=False, load_exit=1), "failed",
              "✖ Load failed (exit code 1). Running the scan again is safe (load.cypher uses MERGE)."),
             ("scan stopped", dict(sr.new_result(), reached=1, scan_exit=2), "failed",
              "✖ Scan stopped (exit code 2), nothing loaded."),
             ("cancelled", dict(sr.new_result(), reached=1, cancelled=True), "failed",
              "✖ Scan cancelled, nothing loaded.")]
    for label, r, want_level, want_headline in cases:
        check(f"level and headline: {label}", (sr.level(r), sr.headline(r)), (want_level, want_headline))

    print("A2. scan_command_for (choices of the Scan dialog)")
    info = {"location": {"name": "Photos", "type": "external drive"}, "root": Path("E:/Photos")}
    whole = tp.scan_command_for("test", Path("E:/Photos/2019"), info, "whole")
    check("whole: root, name and type of the location, no scope",
          (whole[whole.index("--source") + 1], whole[whole.index("--location-name") + 1],
           whole[whole.index("--location-type") + 1], "--scope" in whole),
          (str(Path("E:/Photos")), "Photos", "external drive", False))
    folder = tp.scan_command_for("test", Path("E:/Photos/2019"), info, "folder")
    check("folder: scope = open folder", folder[folder.index("--scope") + 1], str(Path("E:/Photos/2019")))
    info_no_type = {"location": {"name": "Photos", "type": None}, "root": Path("E:/Photos")}
    check("location without type: no --location-type",
          "--location-type" in tp.scan_command_for("test", Path("E:/Photos"), info_no_type, "whole"), False)
    new = tp.scan_command_for("test", Path("F:/Pics"), {"location": None, "root": None}, "new",
                              "  My   Pics ", " usb ", "test:new")
    check("new: folder is source, cleaned name and type, source_ref",
          (new[new.index("--source") + 1], new[new.index("--location-name") + 1],
           new[new.index("--location-type") + 1], new[new.index("--source-ref") + 1]),
          (str(Path("F:/Pics")), "My Pics", "usb", "test:new"))

    print("A3. check_new_location (made-up vol: refs)")
    locs = [{"storage_id": "photos", "name": "Photos", "source_ref": "vol:AAAA-0001:/Data/Photos"}]
    cases = [("contains a location", "New", "vol:AAAA-0001:/Data", False, "contains the location 'Photos'"),
             ("contains, case ignored", "New", "vol:aaaa-0001:/DATA", False, "contains the location"),
             ("drive root contains it", "New", "vol:AAAA-0001:/", False, "contains the location"),
             ("sibling /Photos2 allowed", "New", "vol:AAAA-0001:/Data/Photos2", False, None),
             ("other drive allowed", "New", "vol:BBBB-0002:/Data", False, None),
             ("name already used (ID)", "PHOTOS", "vol:BBBB-0002:/X", False, "already uses"),
             ("empty name", "   ", "vol:BBBB-0002:/X", False, "Type a name"),
             ("no letter or digit", "!!", "vol:BBBB-0002:/X", False, "letter or digit"),
             ("no source_ref", "New", "", False, "could not be identified"),
             ("test mode (exact)", "New", "test:other", True, None)]
    for label, name, ref, exact, want in cases:
        got = tp.check_new_location(name, ref, locs, exact)
        check(label, got is None if want is None else (got is not None and want in got), True)


# ---------------------------------------------------------------------------
# B. Real runs: new location, scoped, whole (scan -> verify -> load into neo4j-test)
# ---------------------------------------------------------------------------
def check_runs(driver, q, tmp):
    print("B. New location through the Scan dialog's command")
    fx = tmp / "check"
    shutil.copytree(FIXTURES, fx)
    s, info = tp.open_folder(driver, q, fx, "test:scan-check")
    check("before: no location, 9 files greyed out", (info["location"], {r["kind"] for r in s.rows.values()},
                                                      len(s.rows)), (None, {"no_location"}, 9))
    check("new location allowed", tp.check_new_location("Scan check", info["own_ref"], info["locations"], True), None)
    cmd = tp.scan_command_for("test", fx, info, "new", "Scan check", "test copy", "test:scan-check")
    r, events = run(cmd)
    check("result: load done", (r["reached"], r["scan_exit"], r["verify_ok"], r["load_ok"], r["cancelled"]),
          (3, 0, True, True, False))
    steps = [e[1] for e in events if e[0] == "step"]
    progress = [e[1:] for e in events if e[0] == "progress"]
    check("steps in order", steps, [1, 2, 3])
    check("last progress event", progress[-1] if progress else None, (9, 9, 0))
    check("no progress line in the result lines", any(ln.startswith("Progress:") for ln in r["scan_lines"]), False)
    check("outcome", sr.outcome(r), "Scan, verify and load done.")
    loc = location(driver, "scan-check")
    check("graph: location, type, ref, 9 Files, whole scope",
          (loc["name"], loc["type"], loc["ref"], loc["files"], loc["scope"]),
          ("Scan check", "test copy", "test:scan-check", 9, "."))
    s, info = tp.open_folder(driver, q, fx, "test:scan-check")
    check("after: location found, 8 taggable photo rows",
          (info["text"], len(s.rows), {r["kind"] for r in s.rows.values()}), ("Scan check", 8, {"photo"}))
    check("now refused as a new location (name in use)",
          "already uses" in (tp.check_new_location("Scan check", "test:x", info["locations"], True) or ""), True)

    print("B2. Only this folder (--scope): backup/")
    before = scan_ids_by_path(driver, "scan-check")
    r, _ = run(tp.scan_command_for("test", fx / "backup", info, "folder", source_ref="test:scan-check"))
    after = scan_ids_by_path(driver, "scan-check")
    changed = sorted(p for p in after if after[p] != before[p])
    check("load done", (r["reached"], r["load_ok"]), (3, True))
    check("only backup/beach_2019.jpg got the new scan", changed, ["backup/beach_2019.jpg"])
    loc = location(driver, "scan-check")
    check("scope recorded, type kept", (loc["scope"], loc["type"]), ("backup", "test copy"))

    print("B3. Whole location again: type kept, all 9 unchanged")
    r, events = run(tp.scan_command_for("test", fx, info, "whole", source_ref="test:scan-check"))
    progress = [e[1:] for e in events if e[0] == "progress"]
    check("load done, 9 of 9 unchanged", (r["load_ok"], progress[-1]), (True, (9, 9, 9)))
    loc = location(driver, "scan-check")
    check("type kept, whole scope, still 9 Files", (loc["type"], loc["scope"], loc["files"]), ("test copy", ".", 9))
    check("graph last_scan_id = data/test manifest", loc["last"], manifest_scan_id())
    return fx, info


# ---------------------------------------------------------------------------
# C. Stops: scanner exit 2, verify failure, load failure, database down
# ---------------------------------------------------------------------------
def check_stops(driver, fx, info):
    print("C. Scanner exits 2 (scope outside the location): nothing verified or loaded")
    last = location(driver, "scan-check")["last"]
    cmd = tp.scan_command_for("test", fx, info, "whole", source_ref="test:scan-check") + ["--scope", str(FIXTURES)]
    r, _ = run(cmd)
    check("stopped at step 1, exit 2", (r["reached"], r["scan_exit"], r["load_ok"]), (1, 2, False))
    check("outcome", sr.outcome(r), "Scan stopped (exit code 2), nothing loaded.")
    check("graph unchanged", location(driver, "scan-check")["last"], last)

    print("C2. Verify fails (leftover .tmp\\ in data\\test): nothing loaded")
    make_tmp = [sys.executable, "-c", f"import os; os.makedirs({str(DATA_TEST / scan_photos.TMP_DIR)!r}, exist_ok=True)"]
    r, _ = run(make_tmp)
    check("stopped at step 2", (r["reached"], r["verify_ok"], r["load_exit"]), (2, False, None))
    check("verify says why", any(".tmp/ exists" in ln for ln in r["verify_lines"]), True)
    check("outcome", sr.outcome(r), "Verify failed, nothing loaded.")
    check("graph unchanged", location(driver, "scan-check")["last"], last)
    shutil.rmtree(DATA_TEST / scan_photos.TMP_DIR)

    print("C3. Load fails (no such container)")
    r, _ = run(tp.scan_command_for("test", fx, info, "whole", source_ref="test:scan-check"),
               load_cmd=["docker", "exec", "no_such_container_for_check", "true"])
    check("reached load, failed", (r["reached"], r["verify_ok"], r["load_ok"], r["load_exit"] != 0), (3, True, False, True))
    check("error lines kept for the window", bool(r["load_error"]), True)
    check("window text shows them", "cypher-shell said:" in sr.window_text(r), True)
    check("terminal lines do not", any(ln in sr.terminal_lines(r) for ln in r["load_error"]), False)
    check("graph unchanged", location(driver, "scan-check")["last"], last)

    print("C4. docker not found")
    r, _ = run(tp.scan_command_for("test", fx, info, "whole", source_ref="test:scan-check"),
               load_cmd=["no_such_program_for_check"])
    check("error, not a crash", (r["reached"], r["load_ok"], "docker not found" in r["error"]), (3, False, True))

    print("C5. Database down (test container stopped, then started again)")
    driver.close()
    subprocess.run(["docker", "stop", CONTAINER], check=True, capture_output=True)
    try:
        manifest = manifest_scan_id()
        r, _ = run(tp.scan_command_for("test", fx, info, "whole", source_ref="test:scan-check"))
        check("stopped at step 1, exit 2", (r["reached"], r["scan_exit"]), (1, 2))
        check("scanner says how to start it", any("docker compose --profile test up -d neo4j-test" in ln
                                                  for ln in r["scan_lines"]), True)
        check("nothing written to data\\test", manifest_scan_id(), manifest)
    finally:
        subprocess.run(["docker", "start", CONTAINER], check=True, capture_output=True)
        if not wait_for_database():
            stop("neo4j-test did not come back after `docker start`. Start it with: "
                 "docker compose --profile test up -d neo4j-test")
    return connect("test")


# ---------------------------------------------------------------------------
# D. Cancel during a real scan
# ---------------------------------------------------------------------------
def check_cancel(driver, tmp):
    print("D. Cancel during the scan step (3000 files, cancelled at the first progress line)")
    many = tmp / "cancel"
    many.mkdir()
    data = (FIXTURES / "no_exif.jpg").read_bytes()
    for i in range(3000):
        (many / f"img_{i:04d}.jpg").write_bytes(data + i.to_bytes(4, "big"))  # different content each
    manifest = manifest_scan_id()
    cmd = sr.scan_command("test", many, "Scan cancel", source_ref="test:scan-cancel")
    runner = sr.ScanRun("test", cmd)
    cancel_answers = []

    def on_event(event):
        if event[0] == "progress" and not cancel_answers:
            cancel_answers.append(runner.cancel())

    r = runner.run(on_event)
    check("cancel accepted during the scan", cancel_answers, [True])
    check("result", (r["cancelled"], r["reached"], r["verify_ok"], r["load_ok"]), (True, 1, False, False))
    check("outcome", sr.outcome(r), "Scan cancelled, nothing loaded.")
    check("no new location in the graph", location(driver, "scan-cancel"), None)
    check("data\\test manifest is not a new scan", manifest_scan_id() in (manifest, None), True)
    check("cancel after the run does nothing", runner.cancel(), False)
    shutil.rmtree(DATA_TEST / scan_photos.TMP_DIR, ignore_errors=True)


# ---------------------------------------------------------------------------
# E. The window (hidden): new location through the button, then whole scan
# ---------------------------------------------------------------------------
def check_window(driver, q, tmp):
    print("E. Window: Scan on a folder in no location (dialog answered by the test)")
    fx = tmp / "new"
    shutil.copytree(FIXTURES, fx)
    shown = []
    original = (tp.messagebox.showinfo, tp.messagebox.showwarning, tp.show_scan_result)
    tp.messagebox.showinfo = lambda title, text: shown.append(("info", text))
    tp.messagebox.showwarning = lambda title, text: shown.append(("warning", text))
    tp.show_scan_result = lambda parent, r: shown.append((sr.level(r), sr.headline(r)))
    win = tk.Tk()
    win.withdraw()
    try:
        app = tp.TagApp(win, fx, "test", *tp.open_folder(driver, q, fx, "test:scan-new"),
                        save_fn=lambda ch: tp.save_changes(driver, q, ch),
                        reload_fn=lambda: tp.open_folder(driver, q, fx, "test:scan-new"),
                        backup_fn=lambda: (None, []), source_ref="test:scan-new")
        check("before: location label, greyed out rows", (app.location_var.get(), app.s.editable(
            next(iter(app.s.rows)))), ("none (not scanned)", False))
        check("before: row label", app.table.item(next(iter(app.s.rows)), "values")[0].endswith("(location not scanned)"),
              True)
        app.ask_scan_command = lambda: tp.scan_command_for("test", fx, app.info, "new", "Scan new", "",
                                                          "test:scan-new")
        app.scan()
        check("while running: busy, buttons disabled, progress window",
              (app.busy, {str(b["state"]) for b in app.action_buttons}, app.progress is not None),
              (True, {"disabled"}, True))
        check("Save refused while busy", app.save(), False)
        n = len(shown)
        app.on_close()
        check("closing refused while busy (message shown)", (len(shown), app.busy), (n + 1, True))
        while app.busy:
            win.update()
            time.sleep(0.02)
        check("after: not busy, buttons enabled", (app.busy, {str(b["state"]) for b in app.action_buttons}),
              (False, {"normal"}))
        check("result window: green, headline", shown[-1], ("ok", "✔ Scan done, all OK"))
        check("status after the scan", app.status.get().split("|")[-1].strip().endswith(", ready to tag"), True)
        check("folder read again: label and rows", (app.location_var.get(), len(app.s.rows),
                                                    {r["kind"] for r in app.s.rows.values()}),
              ("Scan new", 8, {"photo"}))
        check("photo table refilled", len(app.table.get_children()), 8)
        check("location without type has no type", location(driver, "scan-new")["type"], None)
    finally:
        tp.messagebox.showinfo, tp.messagebox.showwarning, tp.show_scan_result = original
        win.destroy()


# ---------------------------------------------------------------------------
def connect_to_test():
    try:
        driver = connect("test")
    except (ConnectionError, ValueError) as e:
        stop(str(e))
    refs = [r["ref"] for r in tp.run_read(driver, "MATCH (s:StorageLocation) RETURN s.source_ref AS ref")]
    if refs != ["test:fixtures"]:
        driver.close()
        stop(f"expected exactly one StorageLocation 'test:fixtures', found {len(refs)}. Reset the test database "
             "first (README \"Testing\").")
    if not git_data_test_clean():
        driver.close()
        stop("data/test has uncommitted changes; this script restores data/test at the end. "
             "Commit them or run `git restore data/test` first.")
    return driver


def main():
    driver = connect_to_test()
    q = tp.load_queries()
    try:
        with tempfile.TemporaryDirectory() as tmp_name:  # https://docs.python.org/3/library/tempfile.html
            tmp = Path(tmp_name).resolve()
            check_commands()
            fx, info = check_runs(driver, q, tmp)
            driver = check_stops(driver, fx, info)
            check_cancel(driver, tmp)
            check_window(driver, q, tmp)
    finally:
        print("Reset: delete all nodes, git restore data/test, load.cypher, restore_tags.cypher (tags_fixture)")
        try:
            driver.close()
        except Exception:
            pass
        driver = connect("test")
        reset(driver)
        refs = [r["ref"] for r in tp.run_read(driver, "MATCH (s:StorageLocation) RETURN s.source_ref AS ref")]
        check("after reset: only test:fixtures, File 9, Photo 8, data/test clean",
              (refs, one(driver, "MATCH (f:File) RETURN count(f)"), one(driver, "MATCH (p:Photo) RETURN count(p)"),
               git_data_test_clean()), (["test:fixtures"], 9, 8, True))
        driver.close()
    print(f"\n{count} checks, {len(failures)} failed" + (f": {failures}" if failures else ""))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
