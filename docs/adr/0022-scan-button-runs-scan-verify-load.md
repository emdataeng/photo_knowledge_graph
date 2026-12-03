# 0022 — The Scan button runs scan, verify and load as separate programs

- **Status:** Accepted (2026-12-03). Details how §4 of [0016](0016-graph-is-source-of-truth-for-tags.md) is built.

## Context
[0016](0016-graph-is-source-of-truth-for-tags.md) §4 decided that the tagging window gets a Scan button. The button
runs `scan_photos.py`, then `scan_photos.py --verify`, then `load.cypher` for the open folder, and then reloads the
folder. Scoped scans ([0019](0019-scoped-scan.md)), reading locations from the graph ([0020](0020-scanner-reads-locations-from-graph.md))
and incremental scans ([0021](0021-incremental-scan.md)) are already built. Still open: how the window runs these
three steps, when it stops, what it shows, and which new locations it refuses.

## Decision

### 1. Each step runs as a separate program, with exactly the documented command
Each step is started with `subprocess.Popen` and a list of arguments, so no shell quoting is involved. Its output is
read line by line while it runs, which is what makes the progress in §3 possible
(https://docs.python.org/3/library/subprocess.html#popen-objects):

| Step | Command (`<db>` = `test` or `real`) |
|---|---|
| Scan | `<python> scan_photos.py --db <db> --source <location root> --out data\<db> --location-name "<name>" [--location-type "<type>"] [--scope <folder>] [--source-ref <ref>]` |
| Verify | `<python> scan_photos.py --verify --out data\<db>` |
| Load | `docker exec <container> sh -c "<auth>; cypher-shell -f /scripts/load.cypher --param \"file_path_root => 'file:///<db>/'\""` |

- `<python>` is the interpreter running the window (`sys.executable`, https://docs.python.org/3/library/sys.html#sys.executable),
  which is the project venv. Paths are absolute, and the working directory is the project root.
- `<container>`: `photo_project_graph_test` / `photo_project_graph_real` (`compose.yaml`). These names are stored
  next to the URIs in `DATABASES` in `graph_db.py`, so there is one place to change them.
- `<auth>` sets `NEO4J_USERNAME` / `NEO4J_PASSWORD` from the container's own `NEO4J_AUTH`, as in the README. The
  password never passes through Python and is never printed.
- `--source-ref` is passed only when the tool itself was started with `--source-ref` (test only, [0016](0016-graph-is-source-of-truth-for-tags.md) §2).

Why separate programs and not a call to `scan_photos.main()` inside the window:
- The button does **exactly** what the documented commands do. There is one way to scan, and a test of the
  commands is also a test of the button.
- The load needs cypher-shell, which is only inside the container ([0009](0009-scripts-folder-mounted-load-cypher.md)),
  so that step has to be a separate program anyway.
- A crash or a `sys.exit` in the scanner cannot close the window and lose unsaved state.

### 2. When the button stops
| Step result | What happens next |
|---|---|
| Scan exits 0 | Verify runs |
| Scan exits 1 (some files could not be read; the CSVs are still complete) | Verify runs; the result shows the error count |
| Scan exits 2, or any other code (bad option, database down; nothing written) | Stop. Nothing is loaded |
| Verify does not print `OK` / does not exit 0 | Stop. Nothing is loaded |
| Load exits non-zero (cypher-shell stops at the first error by default, `--fail-fast`: https://neo4j.com/docs/operations-manual/current/cypher-shell/) | Show "load failed". Running it again is safe, because `load.cypher` uses `MERGE` |

The folder is reloaded from the graph after every run that reached the load, whether the load succeeded or failed,
so the window always shows what is in the graph.

### 3. Progress while it runs, and Cancel
A first scan of a large library reads every byte of every photo and can take a long time, so the user must be able
to see that it is still working and how far it has got.
- The three steps run in a background thread. The thread passes each output line to the window through a queue
  (https://docs.python.org/3/library/queue.html), and the window reads the queue with `after()`, because Tkinter must
  only be used from the main thread (https://docs.python.org/3/library/tkinter.html#threading-model).
- **Progress window** (on top of the tagging window while the steps run) shows:
  - the step: `1/3 Scanning`, `2/3 Verifying`, `3/3 Loading`;
  - the elapsed time;
  - during the scan, the files done out of the total and a bar that fills
    (https://docs.python.org/3/library/tkinter.ttk.html#progressbar), from the scanner's progress lines (§3a);
  - during verify and load, which report no progress, a moving bar (`indeterminate` mode).
- **Cancel** is offered **only during the scan step**. It stops the scanner (`Popen.terminate()`, which on Windows
  ends the process at once: https://docs.python.org/3/library/subprocess.html#subprocess.Popen.terminate), and
  verify and load do not run. This is safe:
  - the scanner writes nothing into the graph (it only reads);
  - it writes its CSVs to `.tmp\` and moves the manifest into place last
    ([0012](0012-scan-id-manifest-and-verify.md)), so a stopped scan leaves either the previous complete scan or no
    manifest, and a leftover `.tmp\` makes `--verify` fail until the next scan removes it.

  During verify and load the Cancel button is disabled. Stopping a load halfway would leave the graph consistent
  (every statement is `MERGE`), but in a state that is hard to explain. A verify is fast.
- While the steps run, the Scan and Save buttons, Ctrl+S, editing and closing the window are disabled. There is no
  timeout.

### 3a. Scanner change: progress lines
`scan_photos.py` prints a progress line while it works through the files:
```
Progress: 1200 / 48000 files (1150 unchanged)
```
- The total is known before reading starts, because `find_images` lists all files first.
- A line is printed for the first file, then at most every 2 seconds, and for the last file, with `flush=True` so a
  program reading the output gets each line at once (https://docs.python.org/3/library/functions.html#print).
- Counts only, no paths ([0003](0003-privacy-boundary.md)). On the command line the lines show progress too.
- The window recognises these lines by their `Progress:` start. All other scanner lines are shown in the result, as
  in §6.

### 4. Before a scan: unsaved tags must be saved
The folder is re-read after the scan, so unsaved changes would be lost. If there are unsaved changes, the button
asks **Save and scan** / **Cancel**.

### 5. The dialog
- **Folder inside a location:** **Whole location** (`--source` = location root, no `--scope`) or **Only this
  folder** (`--scope` = the open folder, with its subfolders). The second option is not offered when the folder is
  the location root. The location's name is used as `--location-name`, so the name cannot change by accident.
- **Folder in no location:** a new location is created for this folder (always a whole scan). The user types a
  **name** (required) and a **type** (optional, e.g. `external drive`). The button **refuses** the new location, and
  explains why, when:
  - the name gives a `storage_id` that is already in the graph ([0004](0004-storage-location-is-one-scan-source.md)):
    it would mix two folders under one location;
  - the folder **contains** an existing location on the same drive (compared the same way as when finding the location:
    whole folder names, case ignored). Nested locations give each file two File nodes, which would show up as false
    duplicates ([0016](0016-graph-is-source-of-truth-for-tags.md) §4). The case "inside an existing location" cannot
    happen here, because then the folder would already have a location;
  - the folder's `source_ref` cannot be detected (not a Windows drive). The tool finds a location only through its
    `source_ref`, so it could never open that location again.

### 6. What is shown (privacy, [0003](0003-privacy-boundary.md))
- The result window shows the scanner's own terminal lines except the `Progress:` lines: the summary counts and the
  `WARNING:` lines. A cancelled scan shows "Scan cancelled, nothing loaded". The
  scanner already writes no paths to the terminal, and per-file details stay in `data\<db>\scan_errors.log`. It also
  shows the verify line and "load OK" or "load failed".
- If the load fails, the window shows the last lines of cypher-shell's error output, because an error can only be
  fixed if it is visible. This stays in the local window and is never printed to the terminal. The terminal shows
  only the step results and counts.

## Consequences
- The Docker command line (`docker`) must be on `PATH` for the load step. If it is missing, the load step fails with
  a clear message, and running the scan, verify and load commands by hand still works.
- With `--db real` the button scans and loads **real** data. The user runs it, as with the commands in the
  `CLAUDE.md` workflow. Claude tests only with `--db test`.
- After a cancelled scan, `data\<db>\` may hold a leftover `.tmp\` folder. `--verify` then fails until the next
  scan removes it, as after any interrupted scan.
- `data\<db>\` holds the CSVs of the **last** scan, whether it came from the button or from the command line, as before.
- The pipeline is written as plain functions without window code (like `TagSession`), so it can be tested headless
  on `neo4j-test`.
- In test mode (`--source-ref test:fixtures`) the open folder is always the location root, so "Only this folder"
  can only be tested headless, not in the window.

## Update (2026-12-03, roadmap 6H1)
Display only, after the manual test; what is shown (§6) is unchanged.
- **Result window:** a small window of the tool's own instead of a standard message box, because a message box has
  only the info, warning, error and question icons (https://docs.python.org/3/library/tkinter.messagebox.html). A
  coloured headline on top, the §6 text under it in small black type. The colour comes from `scan_runner.level()`:
  green `✔ Scan done, all OK` (loaded, no warning); yellow `⚠ Scan done, needs attention: see below` (loaded, but
  the scanner exited 1 or printed a `WARNING:` line); red `✖ <outcome>` (cancelled, stopped, or the load failed; a
  cancel is red too, because nothing was loaded).
- **Status line:** after a scan its last part shows `scanned <HH:MM>, ready to tag`, or `scan cancelled, nothing
  loaded` / `scan failed, nothing loaded` / `load failed`, until the next edit or Save. A scan needs no Save.
- **Dialog (§5):** the name field is labelled "Location name"; rows of a folder in no location show
  `(location not scanned)` instead of `(no location)`.
