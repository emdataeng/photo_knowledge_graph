# Photo Knowledge Graph

A personal photo knowledge graph in [Neo4j](https://neo4j.com/docs/), running locally in Docker.
It records where every copy of every photo is stored, finds duplicates, and links photos to
people, faces and events.

> **Status:** work in progress. See [docs/roadmap.md](docs/roadmap.md) for what is done and what is next.
> Sections marked *(planned)* describe agreed designs that are not built yet.

## Core idea

- **Photo** = the logical image, identified by the SHA-256 of its content.
- **File** = one physical copy at one location.
- **Duplicates** = several Files pointing (`FILE_OF`) to one Photo.
- **StorageLocation** = one scanned source (a laptop folder, an external drive...).

The full model (constraints, indexes, nodes, relationships, properties) is defined in
[`neo4j_scripts/load.cypher`](neo4j_scripts/load.cypher), the **source of truth**.
Model changes are made in that file and committed, never directly in Neo4j.
Decisions and their reasons are in [docs/adr/](docs/adr/README.md).

## Privacy by design

The photo library is private; this repository is public.

- Real photos live **outside** the project (path in the `PHOTO_ROOT` environment variable).
- Real scan output goes to `data/real/`, which is never committed.
- Development and tests use **synthetic** images only (`tests/fixtures/`).
- `.gitignore` excludes `.env`, `neo4j_db/`, `neo4j_db_test/`, and everything in `data/` except `data/test/`.
- Scripts print counts only; anything that could contain a path goes to a log file in the
  (ignored) output folder.

See [ADR 0003](docs/adr/0003-privacy-boundary.md).

## Project structure

```
photo_project/
├── scan_photos.py        ← scanner: photos → CSVs, and --verify
├── graph_db.py           ← Neo4j connection shared by scan_photos.py and tools/tag_photos.py
├── compose.yaml          ← Neo4j container(s)
├── requirements.txt      ← Python dependencies (Pillow, pillow-heif, neo4j driver)
├── neo4j_scripts/
│   ├── load.cypher       ← model + load script (source of truth)
│   ├── check_test_load.cypher ← read-only checks after a test load
│   ├── scan_photos/      ← queries the scanner runs (read_locations.cypher)
│   └── tag_photos/       ← queries tools/tag_photos.py runs
├── tests/
│   ├── make_fixtures.py  ← generates the synthetic test images
│   └── fixtures/         ← synthetic JPGs, expected.json, README (test cases)
├── data/                 ← mounted to /import in Neo4j
│   ├── test/             ← CSVs from scanning tests/fixtures/ (committed)
│   └── real/             ← CSVs from scanning PHOTO_ROOT (never committed)
├── neo4j_db/             ← real database files (never committed)
├── neo4j_db_test/        ← test database files (never committed, can be wiped)
├── tools/                ← helper programs, each with its own .md (e.g. tag_photos.py + tag_photos.md)
├── docs/
│   ├── roadmap.md        ← status and next steps
│   ├── browser-queries.md ← Cypher queries to explore the graph in Neo4j Browser
│   ├── cleaning-up.md    ← missing files, photos with new content, orphan Photos: how to find and fix
│   └── adr/              ← architecture decision records
├── .env                  ← NEO4J_AUTH, PHOTO_ROOT (never committed)
└── CLAUDE.md             ← working rules for the AI assistant
```

## Setup

Requirements: [Docker Desktop](https://docs.docker.com/desktop/) and Python 3.12.

1. **Environment file.** Create `.env` in the project root with:
   - `NEO4J_AUTH=neo4j/<your-password>` ([Neo4j Docker auth](https://neo4j.com/docs/operations-manual/current/docker/introduction/))
   - `PHOTO_ROOT=<folder with your real photos>`
2. **Python environment** ([venv docs](https://docs.python.org/3/library/venv.html)):
   ```powershell
   python -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```
   Optional: `.venv\Scripts\Activate.ps1` so that `python` means the venv's Python.
3. **Start Neo4j:**
   ```powershell
   docker compose up -d neo4j-real      # start the real database
   docker compose down neo4j-real       # stop and remove its container (data stays in neo4j_db/)
   ```
   Browser: http://localhost:7474. The image version is pinned
   ([ADR 0008](docs/adr/0008-pin-neo4j-image-version.md)).

## How the scanner works

`scan_photos.py` walks a folder and writes the CSVs that `load.cypher` loads.

```powershell
.venv\Scripts\python scan_photos.py --db real --source <folder> --out data\real --location-name "<name>" [--location-type "<type>"] [--source-ref "<kind:id:folder>"] [--scope <folder inside --source>] [--full]
.venv\Scripts\python scan_photos.py --verify --out data\real
```

**Incremental:** a file with the same path, size and modification time as its File in the graph is not
read again, so a re-scan of an unchanged library is fast. `--full` reads every file anyway (for an edit
that kept both size and time). The summary line shows `N files (X read, Y unchanged)`
([ADR 0021](docs/adr/0021-incremental-scan.md)).

**Clean-up warnings:** a file that is no longer on disk is marked missing in the graph, and a file whose
content changed gets a new Photo linked to the old one with `REPLACES` (the old Photo keeps its tags).
Nothing is deleted automatically; the scanner warns and points to
**[docs/cleaning-up.md](docs/cleaning-up.md)**, which explains each situation, how to find it and what to do.

`--db` (`real` or `test`) is the database the scan will be loaded into. It must be running
(`docker compose up -d neo4j-real`): before writing anything, the scanner reads its StorageLocations to
warn about a mistyped or reused location name. If it cannot reach the database, nothing is written
([ADR 0020](docs/adr/0020-scanner-reads-locations-from-graph.md)). `--verify` needs no database.

`--source` is always the root of the storage location. To scan only one folder of it (with its
subfolders), add `--scope` with that folder; paths stay relative to `--source`, so `file_id`s are the
same as in a whole scan. Example with the test fixtures:

```powershell
.venv\Scripts\python scan_photos.py --db test --source tests\fixtures --scope tests\fixtures\backup --out data\test --location-name "fixtures" --location-type "local disk" --source-ref "test:fixtures"
```

The scope (`"."` = whole location) is recorded in `scan_manifest.json` and in `storage_locations.csv`
([ADR 0019](docs/adr/0019-scoped-scan.md)). The terminal only says "whole location" or "one folder".

For every image file (`.jpg .jpeg .png .tif .tiff .heic .heif`, any case):

| Value | How it is computed |
|---|---|
| `photo_id`, `File.sha256` | SHA-256 of the file content: identical copies → same Photo |
| `file_id` | SHA-256 of `storage_id + "/" + File.path` ([ADR 0006](docs/adr/0006-file-id-from-storage-and-relative-path.md)) |
| `File.path` | path relative to `--source`, forward slashes ([ADR 0011](docs/adr/0011-file-path-relative-to-location.md)) |
| `storage_id` | slug of `--location-name` ([ADR 0004](docs/adr/0004-storage-location-is-one-scan-source.md)) |
| `source_ref` | `vol:<volume serial>:<folder>`, detected (or `--source-ref`); used to warn about a mistyped or reused location name ([ADR 0010](docs/adr/0010-storage-location-source-ref.md)) |
| `datetime_taken` | EXIF `DateTimeOriginal` (fallback `DateTimeDigitized`), ISO 8601, `OffsetTimeOriginal` appended if present; empty if missing |
| `latitude`, `longitude` | EXIF GPS → decimal degrees (6 places), negative for S/W; empty if missing |
| `file_name`, `size_bytes`, `date_time_created` | from the file system |
| `File.modified` | last modification time from the file system, UTC to the microsecond; with `size_bytes` it decides whether the file is read again ([ADR 0021](docs/adr/0021-incremental-scan.md)) |
| `scan_id` | one per run, in every row of the scan-owned CSVs ([ADR 0012](docs/adr/0012-scan-id-manifest-and-verify.md)) |

Rules:
- Each Photo is written once to `photos.csv`, however many copies might exist; Photos of unchanged files
  are not written (they are already in the graph).
- Scan-owned CSVs (files, photos, storage_locations, file_of, stored_on) are rewritten on every scan.
  All other CSVs (persons, faces, events, ...) are created empty if missing and **never overwritten**,
  so hand-entered data survives re-scans.
- Files are written to `<out>/.tmp/` first and moved into place at the end; `scan_manifest.json`
  (scan_id, row counts, checksums) is written last. `--verify` checks the CSVs against it.
- The load sets on each StorageLocation `first_scan_id`, `last_scan_id`, `last_scan_scope`,
  `last_scan_date` and `last_full_scan_id` (last scan of the whole location)
  ([ADR 0020](docs/adr/0020-scanner-reads-locations-from-graph.md)). No CSV keeps locations: the graph does.
- HEIC/HEIF files are read via the `pillow-heif` plugin ([ADR 0013](docs/adr/0013-read-heic-with-pillow-heif.md)).
- Unreadable images (e.g. a corrupt or unsupported file) still get File and Photo rows, with empty EXIF fields.
- The terminal shows counts only; details go to `<out>/scan_errors.log` (relative paths only).
- Aggregates (counts, percentages) are not in the CSVs; the load script recomputes them
  ([ADR 0002](docs/adr/0002-cypher-schema-is-source-of-truth.md)).

## Loading into Neo4j

Each time there are new photos, **once per storage location** (the CSVs only hold the latest scan;
the load only adds, so loading after each scan builds up the full graph):

1. Scan into `data/real/` (command above).
2. Verify: `scan_photos.py --verify --out data\real` must print `OK`.
3. Run `neo4j_scripts/load.cypher` with `file_path_root = 'file:///real/'`
   (set at run time: [ADR 0007](docs/adr/0007-file-path-root-set-at-run-time.md);
   run with cypher-shell inside the container: [ADR 0009](docs/adr/0009-scripts-folder-mounted-load-cypher.md)).
4. Loads use `MERGE`, so re-running is safe. The final block recomputes all aggregates.
   `STORED_ON.last_scan_id` records which scan last saw each File.

## Tagging persons

`tools/tag_photos.py` opens a local window with two tabs. **Photos:** one row per unique photo, the
photo on the right, and a field to type who is in it. **Persons:** every tagged name becomes a person
(`p0001`, …) whose first/last name and birth date you fill in. The tool reads and writes the graph
directly: Save writes all changes in one transaction (Person, Face, `DETECTED_IN`, `OF_PERSON`) and then
a dated backup to `data\<db>\tags_backup\` ([ADR 0016](docs/adr/0016-graph-is-source-of-truth-for-tags.md),
[ADR 0017](docs/adr/0017-dated-tag-backups.md)). Its **Scan...** button scans, verifies and loads the open
folder, so new photos can be tagged right away ([ADR 0022](docs/adr/0022-scan-button-runs-scan-verify-load.md)).

```powershell
docker compose up -d neo4j-real
.venv\Scripts\python tools\tag_photos.py --folder <folder with photos> --db real
```

Details (the window, Save, backups and restore, notices, limits): [tools/tag_photos.md](tools/tag_photos.md).

## Exploring the graph

Open Neo4j Browser (real: http://localhost:7474, test: http://localhost:7475) and run the read-only
queries in [docs/browser-queries.md](docs/browser-queries.md): overview, storage locations,
duplicates, Photos by date and place, and people and faces.

## Cleaning up

When the scanner warns about missing files or photos with new content, see
**[docs/cleaning-up.md](docs/cleaning-up.md)**: for each situation, what happened, a read-only query to
find it, and the options (queries that change data are clearly marked). New features that leave
something for you to decide add their section there.

## Testing

- **Synthetic fixtures:** `tests/fixtures/` holds 9 generated images (8 JPGs, 1 HEIC) covering normal
  EXIF, missing GPS, south/west GPS, HEIC, no EXIF, a re-saved copy and an exact duplicate. The cases and expected values are
  in [tests/fixtures/README.md](tests/fixtures/README.md) and `expected.json`. Regenerate with
  `.venv\Scripts\python tests\make_fixtures.py`.
- **Test scan:** `data/test/` holds the committed CSVs from scanning the fixtures:
  ```powershell
  .venv\Scripts\python scan_photos.py --db test --source tests\fixtures --out data\test --location-name "fixtures" --location-type "local disk" --source-ref "test:fixtures"
  ```
  The scan needs `neo4j-test` running (start command below).
  **Note:** every re-scan changes these CSVs even when nothing changed (new `scan_id`,
  `last_date_verified` and manifest; `date_time_created` differs after a fresh checkout).
  Only re-scan and commit `data/test/` when the scanner changed; otherwise `git restore data/test`
  ([ADR 0012](docs/adr/0012-scan-id-manifest-and-verify.md)).
- **Separate test database** ([ADR 0005](docs/adr/0005-separate-test-database.md)):
  a second service, `neo4j-test`, in the Compose profile `test`, that only sees `data/test/`:
  ```powershell
  docker compose --profile test up -d neo4j-test     # start the test database; browser: http://localhost:7475
  docker compose --profile test down neo4j-test      # stop and remove its container (data stays in neo4j_db_test/)
  ```
  Always name the service: `docker compose --profile test up -d` without it starts **both**
  `neo4j-test` and `neo4j-real`, and `docker compose --profile test down` without it stops both
  (services without a profile are always enabled: [Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)).
  Test data never touches the real database. Load and check the test data
  (the password is taken from the container's `NEO4J_AUTH` and never printed):
  ```powershell
  $auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/load.cypher --param `"file_path_root => 'file:///test/'`""
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell --format plain -f /scripts/check_test_load.cypher"
  ```
  [`check_test_load.cypher`](neo4j_scripts/check_test_load.cypher) is read-only and lists the
  expected value of each check, with comments explaining the Cypher.
- **Test tags (Persons and Faces):** tags live only in the graph
  ([ADR 0016](docs/adr/0016-graph-is-source-of-truth-for-tags.md)), so the test tags are a committed
  backup folder, `data/test/tags_fixture/` (10 persons, 18 faces on 7 of the 8 test photos, `person_id`
  counter 10: [ADR 0018](docs/adr/0018-person-id-counter.md)), restored
  with [`restore_tags.cypher`](neo4j_scripts/restore_tags.cypher). Run it **after** the load above
  (Faces need the Photos), then the checks:
  ```powershell
  $auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/restore_tags.cypher --param `"file_path_root => 'file:///test/tags_fixture/'`""
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell --format plain -f /scripts/check_test_restore.cypher"
  ```
  [`check_test_restore.cypher`](neo4j_scripts/check_test_restore.cypher) checks the counts, date
  types, `person_count`, every `age_in_photo` (worked out by hand), and that names differing only in
  upper/lower case are one person. Its results must be the same after restoring a second time and
  after re-running `load.cypher` (tags survive a re-load). After a restore, `check_test_load.cypher`
  also shows Face 18 and Person 10.
- **Tag backups:** after each Save, `tools/tag_photos.py --db test` writes a backup folder
  `data\test\tags_backup\<UTC time>\` (same five files as `tags_fixture/`; not committed;
  [ADR 0017](docs/adr/0017-dated-tag-backups.md)). Restoring one uses the same command with that folder:
  ```powershell
  docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/restore_tags.cypher --param `"file_path_root => 'file:///test/tags_backup/20261201T143000Z/'`""
  ```
  A restore only adds and updates; to get exactly the backup's state, first delete all Person, Face and
  Counter nodes (`MATCH (n) WHERE n:Person OR n:Face OR n:Counter DETACH DELETE n` in the test browser,
  port 7475). Backing up the fixture state gives files with the same rows as `tags_fixture/`.
- **Tagging tool:** [`tests/check_tag_photos.py`](tests/check_tag_photos.py) tests `tools/tag_photos.py`
  (reading a folder, greyed-out files, editing, Save with conflicts and the `person_id` counter,
  backups, the window) against `neo4j-test`, after the test load above:
  ```powershell
  .venv\Scripts\python tests\check_tag_photos.py
  ```
  It must end with `0 failed` (exit code 0). It refuses to run unless the graph holds only the test
  location `test:fixtures` with File 9 / Photo 8, resets the tags to `tags_fixture/` at the start and at
  the end, and writes its backups to `data/test/tags_backup_check/` (deleted at the end). What only a
  person can check (the picture, clicks, messages) is in the manual checklist
  [`tests/manual_tag_photos.md`](tests/manual_tag_photos.md).
- **Scan button:** [`tests/check_scan_button.py`](tests/check_scan_button.py) tests the tagging window's
  Scan button ([ADR 0022](docs/adr/0022-scan-button-runs-scan-verify-load.md)): the commands it runs, the
  progress lines, new / scoped / whole scans into `neo4j-test`, where it stops (scanner error, verify failure,
  load failure, database down), Cancel, and the hidden window. Run it after the test load above:
  ```powershell
  .venv\Scripts\python tests\check_scan_button.py
  ```
  It must end with `0 failed` (exit code 0). It refuses to run unless the graph holds only `test:fixtures` and
  `data/test/` has no uncommitted changes. **Be aware:** it scans copies of the fixtures as extra locations,
  **stops and restarts the `photo_project_graph_test` container** once, and at the end **resets the test
  database**: it deletes all nodes, runs `git restore data/test`, loads `data/test/` and restores
  `tags_fixture/`. It never touches `neo4j-real`.
- **Notices (missing Files, replaced photos):** [`tests/check_replaces.py`](tests/check_replaces.py) tests the
  tagging window's notices ([ADR 0023](docs/adr/0023-replaced-photo-tag-decision.md)): the missing-Files bar,
  and move / copy / keep of the tags of a replaced photo, Undo, conflicts between windows, and that a re-load
  keeps the decisions. Run it after the test load above:
  ```powershell
  .venv\Scripts\python tests\check_replaces.py
  ```
  It must end with `0 failed` (exit code 0). Same safety rules as `check_scan_button.py`: it refuses to run unless
  the graph holds only `test:fixtures` and `data/test/` has no uncommitted changes. **Be aware:** it scans copies
  of the fixtures as extra locations and at the end **resets the test database** (deletes all nodes,
  `git restore data/test`, loads `data/test/`, restores `tags_fixture/`). It never touches `neo4j-real`.
- **Reset the test database** to the committed state by hand (e.g. after the manual checklist, or when a check
  refuses to run because of extra locations): the commands are in
  [`tests/manual_tag_photos.md`](tests/manual_tag_photos.md), "After the test".

## License

Not chosen yet.
