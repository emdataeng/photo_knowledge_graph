"""
Runs scan -> verify -> load for the Scan button of tools/tag_photos.py (ADR 0022).

Not a program: imported by tools/tag_photos.py. No window code here, so it can be tested without a window.
Each step is the documented command, run as a separate program (subprocess.Popen with a list of arguments, no
shell quoting): https://docs.python.org/3/library/subprocess.html#popen-objects
  1. scan_photos.py --db <db> --source <location root> --out data\\<db> --location-name "<name>" ...
  2. scan_photos.py --verify --out data\\<db>
  3. docker exec <container> sh -c "<auth>; cypher-shell -f /scripts/load.cypher --param ..."
The password for step 3 is taken from the container's own NEO4J_AUTH, inside the container; it never passes
through Python and is never printed.
"""

import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from graph_db import DATABASES
from scan_photos import PROGRESS_PREFIX

PROJECT_ROOT = Path(__file__).resolve().parent
SCANNER = PROJECT_ROOT / "scan_photos.py"
AUTH = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
STEPS = ("Scanning", "Verifying", "Loading")
ERROR_TAIL = 15  # last lines of cypher-shell's error output shown when the load fails
PROGRESS = re.compile(re.escape(PROGRESS_PREFIX) + r"(\d+) / (\d+) files \((\d+) unchanged\)$")


# ---------------------------------------------------------------------------
# Commands (ADR 0022 §1)
# ---------------------------------------------------------------------------
def out_dir(db):
    """data\\test or data\\real: the folder Neo4j sees as /import/<db>/ (compose.yaml)."""
    return PROJECT_ROOT / "data" / db


def scan_command(db, source, name, location_type="", scope=None, source_ref=None, python=sys.executable):
    """The scanner command. location_type is always passed when not empty: the load sets StorageLocation.type
    from it, and an empty value would remove the type already in the graph."""
    cmd = [python, str(SCANNER), "--db", db, "--source", str(source), "--out", str(out_dir(db)),
           "--location-name", name]
    if location_type:
        cmd += ["--location-type", location_type]
    if scope is not None:
        cmd += ["--scope", str(scope)]
    if source_ref is not None:
        cmd += ["--source-ref", source_ref]
    return cmd


def verify_command(db, python=sys.executable):
    return [python, str(SCANNER), "--verify", "--out", str(out_dir(db))]


def load_command(db):
    """cypher-shell inside the container; it stops at the first error (--fail-fast is the default):
    https://neo4j.com/docs/operations-manual/current/cypher-shell/"""
    script = (f"{AUTH}; cypher-shell -f /scripts/load.cypher "
              f"--param \"file_path_root => 'file:///{db}/'\"")
    return ["docker", "exec", DATABASES[db]["container"], "sh", "-c", script]


def parse_progress(line):
    """'Progress: 12 / 40 files (3 unchanged)' -> (12, 40, 3); None for any other line."""
    m = PROGRESS.match(line)
    return tuple(int(g) for g in m.groups()) if m else None


# ---------------------------------------------------------------------------
# Running the three steps (ADR 0022 §2, §3)
# ---------------------------------------------------------------------------
def new_result():
    return {"reached": 0,          # last step started: 1 scan, 2 verify, 3 load
            "cancelled": False,
            "scan_exit": None, "scan_lines": [],
            "verify_ok": False, "verify_lines": [],
            "load_ok": False, "load_exit": None, "load_error": [],
            "error": ""}           # a step could not be started at all (e.g. docker not found)


class ScanRun:
    """One run of scan -> verify -> load. run() blocks (call it in a background thread); cancel() may be
    called from another thread and only works during the scan step."""

    def __init__(self, db, scan_cmd, python=sys.executable, load_cmd=None):
        self.db = db
        self.scan_cmd = scan_cmd
        self.verify_cmd = verify_command(db, python)
        self.load_cmd = load_cmd or load_command(db)
        self._lock = threading.Lock()  # https://docs.python.org/3/library/threading.html#lock-objects
        self._proc = None
        self._step = 0
        self._cancelled = False

    def cancel(self):
        """Stop the scanner (ADR 0022 §3). Returns True if a running scan was stopped."""
        with self._lock:
            if self._step != 1 or self._proc is None or self._proc.poll() is not None:
                return False
            self._cancelled = True
            # On Windows this ends the process at once:
            # https://docs.python.org/3/library/subprocess.html#subprocess.Popen.terminate
            self._proc.terminate()
            return True

    def _start(self, step, cmd, **kwargs):
        with self._lock:
            self._step = step
            self._proc = subprocess.Popen(cmd, cwd=PROJECT_ROOT, text=True, encoding="utf-8",
                                          errors="replace", **kwargs)
            return self._proc

    def run(self, on_event=lambda event: None):
        """Events: ('step', n, name), ('progress', done, total, unchanged), ('line', text).
        Returns the result dict (see new_result)."""
        r = new_result()
        # The scanner's output is a pipe, not a console: on Windows Python would then write in the ANSI code page,
        # so it is told to use UTF-8. https://docs.python.org/3/using/cmdline.html#envvar-PYTHONIOENCODING
        env = dict(os.environ, PYTHONIOENCODING="utf-8")

        # 1. Scan
        r["reached"] = 1
        on_event(("step", 1, STEPS[0]))
        try:
            proc = self._start(1, self.scan_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        except OSError as e:
            r["error"] = f"the scanner could not be started ({type(e).__name__})"
            return r
        for line in proc.stdout:
            line = line.rstrip("\r\n")
            progress = parse_progress(line)
            if progress:
                on_event(("progress", *progress))
            elif line:
                r["scan_lines"].append(line)
                on_event(("line", line))
        r["scan_exit"] = proc.wait()
        with self._lock:
            r["cancelled"] = self._cancelled
            self._step = 0
        if r["cancelled"] or r["scan_exit"] not in (0, 1):  # 1 = some files unreadable, CSVs still complete
            return r

        # 2. Verify
        r["reached"] = 2
        on_event(("step", 2, STEPS[1]))
        try:
            proc = self._start(2, self.verify_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        except OSError as e:
            r["error"] = f"verify could not be started ({type(e).__name__})"
            return r
        output, _ = proc.communicate()
        r["verify_lines"] = [ln for ln in output.splitlines() if ln.strip()]
        r["verify_ok"] = proc.returncode == 0 and bool(r["verify_lines"]) and r["verify_lines"][0].startswith("OK")
        if not r["verify_ok"]:
            return r

        # 3. Load
        r["reached"] = 3
        on_event(("step", 3, STEPS[2]))
        try:
            proc = self._start(3, self.load_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError as e:  # FileNotFoundError: docker is not installed or not on PATH
            r["error"] = f"the load could not be started: docker not found ({type(e).__name__})"
            return r
        _, errors = proc.communicate()
        r["load_exit"] = proc.returncode
        r["load_ok"] = proc.returncode == 0
        if not r["load_ok"]:
            r["load_error"] = [ln for ln in errors.splitlines() if ln.strip()][-ERROR_TAIL:]
        return r


# ---------------------------------------------------------------------------
# Texts (ADR 0022 §6)
# ---------------------------------------------------------------------------
def outcome(r):
    """One line: how the run ended."""
    if r["cancelled"]:
        return "Scan cancelled, nothing loaded."
    if r["error"]:
        return f"Stopped: {r['error']}." + (" Nothing loaded." if r["reached"] < 3 else "")
    if r["reached"] == 1:
        return f"Scan stopped (exit code {r['scan_exit']}), nothing loaded."
    if r["reached"] == 2:
        return "Verify failed, nothing loaded."
    if not r["load_ok"]:
        return (f"Load failed (exit code {r['load_exit']}). Running the scan again is safe "
                "(load.cypher uses MERGE).")
    return "Scan, verify and load done." + (" Some files could not be read: see the scan's error count."
                                            if r["scan_exit"] == 1 else "")


def level(r):
    """How the run went, for the colour of the result: 'ok' (all loaded, no warning), 'attention' (all loaded,
    but some files were unreadable or the scanner warned, e.g. missing files or new content), 'failed'
    (cancelled, stopped, or the load failed)."""
    if r["cancelled"] or r["error"] or r["reached"] < 3 or not r["load_ok"]:
        return "failed"
    if r["scan_exit"] == 1 or any(line.startswith("WARNING:") for line in r["scan_lines"]):
        return "attention"
    return "ok"


def headline(r):
    """One short line with a mark, above the details of the result."""
    return {"ok": "✔ Scan done, all OK",
            "attention": "⚠ Scan done, needs attention: see below",
            "failed": f"✖ {outcome(r)}"}[level(r)]


def terminal_lines(r):
    """For the terminal: the scanner's and verify's own lines (counts, warnings; no paths) and the outcome.
    Never cypher-shell's error text."""
    return r["scan_lines"] + r["verify_lines"] + [outcome(r)]


def window_text(r):
    """For the result message in the window: as terminal_lines, plus the load's error lines when it failed
    (local window only)."""
    lines = [outcome(r), ""] + r["scan_lines"]
    if r["verify_lines"]:
        lines += [""] + r["verify_lines"]
    if r["load_error"]:
        lines += ["", "cypher-shell said:"] + r["load_error"]
    return "\n".join(lines)
