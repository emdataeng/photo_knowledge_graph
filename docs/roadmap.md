# Roadmap and current status

**Last updated:** 2026-12-03 · **Resume at:** Step 7 (three test Cypher queries); not planned in detail yet.

## Steps

| # | Step | Status |
|---|---|---|
| 1 | `CLAUDE.md` with context, privacy rules, structure, IDs, workflow | ✅ Done |
| 2 | Verify `compose.yaml` mounts, `.gitignore`; pin Neo4j version | ✅ Done |
| 3 | Commit importer script unchanged, then edit it (File sha256/size/name + indexes, relationship dates, recomputed aggregates) | ✅ Done (`26eda1a`, `a2f206c`) |
| 4 | Python venv + synthetic fixtures with expected values | ✅ Done (`3cb7249`, `816392b`) |
| 5 | `scan_photos.py`, test container, test load + checks | ✅ Done (2026-11-29) |
| 6 | Tagging window that reads and writes the graph (ADR 0016), Scan button, load changes | ✅ Done (2026-12-03) |
| 7 | Three test Cypher queries (person at an age, two people together, Photos with > 1 File) | ⬜ To do |

## Decisions made for Step 5 (2026-11-29)

1. **`file_id`** = SHA-256 of `storage_id + "/" + relative path` — [ADR 0006](adr/0006-file-id-from-storage-and-relative-path.md).
2. **`source_ref`** on StorageLocation (`vol:<serial>:<folder>`, cloud prefixes later) as a
   warning-only safety check — [ADR 0010](adr/0010-storage-location-source-ref.md).
3. **`file_path_root`** passed at run time; `:param` maps become one-line `:param name => value` —
   [ADR 0007](adr/0007-file-path-root-set-at-run-time.md).
4. **Scripts folder** mounted read-only into both containers; `schema.cypher` renamed to
   `load.cypher` — [ADR 0009](adr/0009-scripts-folder-mounted-load-cypher.md).
5. **`File.path`** relative to the scanned folder — [ADR 0011](adr/0011-file-path-relative-to-location.md).
6. **`scan_id`** in every scan-owned CSV row, safe write order + `scan_manifest.json`, `--verify`,
   `locations_registry.csv`, `STORED_ON.last_scan_id`; re-scans changing the test CSVs is accepted
   (option A) — [ADR 0012](adr/0012-scan-id-manifest-and-verify.md).

## Step 5 plan

Order: B → C → A → D (containers and script first, so the scanner can be tested as soon as it exists).

### A. `scan_photos.py` (project root) ✅ (2026-11-29)

Test scan of `tests/fixtures`: 8 files, 7 photos, 0 errors; `--verify` OK; all values match
`expected.json`; no absolute paths in `data/test/`.

```powershell
.venv\Scripts\python scan_photos.py --source tests\fixtures --out data\test --location-name "fixtures" --source-ref "test:fixtures" [--location-type "local disk"]
```

- Walks `--source` recursively; extensions `.jpg .jpeg .png .tif .tiff .heic .heif` (any case).
- IDs: `photo_id` = `sha256` = SHA-256 of content (read in 1 MB chunks);
  `file_id` as in [ADR 0006](adr/0006-file-id-from-storage-and-relative-path.md);
  `storage_id` = slug of `--location-name` ([ADR 0004](adr/0004-storage-location-is-one-scan-source.md)).
- `source_ref` detected from the volume serial unless `--source-ref` is given; warnings as in
  [ADR 0010](adr/0010-storage-location-source-ref.md).
- EXIF via Pillow:
  - `datetime_taken` = `DateTimeOriginal`, else `DateTimeDigitized`, else empty; ISO 8601;
    `OffsetTimeOriginal` appended when present (otherwise Neo4j treats the time as UTC).
  - GPS → decimal degrees, negative for S/W.
  - HEIC/HEIF read via the `pillow-heif` plugin ([ADR 0013](adr/0013-read-heic-with-pillow-heif.md)).
  - Unreadable files (e.g. corrupt or unsupported) still get File + Photo rows, with empty EXIF fields.
- `File.date_time_created` = file system creation time (ISO 8601 with local offset).
  `STORED_ON.last_date_verified` = scan time.
- `photos.csv` contains each `photo_id` once.
- **Overwrite rules:** files, photos, storage_locations, file_of, stored_on are rewritten every scan.
  All other CSVs the load script reads (events, alerts,
  suggestions, shared_with, part_of, capacity_alert, triggered_by, suggestion_for, referenced_in)
  are created **header-only if missing** and **never overwritten**, so hand-made data survives re-scans.
- **Privacy:** terminal shows counts only; details (with paths) go to `<out>/scan_errors.log`.

CSV columns (must match `load.cypher`):

| File | Columns |
|---|---|
| files.csv | file_id, path, file_name, sha256, size_bytes, date_time_created, scan_id |
| photos.csv | photo_id, datetime_taken, latitude, longitude, scan_id |
| storage_locations.csv | storage_id, storage_location_name, storage_location_type, source_ref, scan_id |
| file_of.csv | file_id, photo_id, scan_id |
| stored_on.csv | file_id, storage_id, last_date_verified, scan_id |
| persons.csv | **moved (Step 6C, ADR 0016):** only in tag backups / test seed, read by `restore_tags.cypher`: person_id, fullname, first_name, last_name, birth_date |
| faces.csv | **moved (Step 6C, ADR 0016):** face_id, accessories, person_of_interest (`age_in_photo` is computed) |
| detected_in.csv | **moved (Step 6C, ADR 0016):** face_id, photo_id, identified_by_model |
| of_person.csv | **moved (Step 6C, ADR 0016):** face_id, person_id, matching_date |
| events.csv | event_id, event_name, description |
| alerts.csv | alert_id, severity, acknowledged, trigger_date |
| suggestions.csv | suggestion_id, created_date, text, suggestion_type, status |
| shared_with.csv | photo_id, person_id, read_only, sharing_date |
| part_of.csv | photo_id, event_id |
| capacity_alert.csv | storage_id, alert_id |
| triggered_by.csv | alert_id, file_id |
| suggestion_for.csv | suggestion_id, photo_id |
| referenced_in.csv | suggestion_id, file_id |

### B. `compose.yaml` ✅ (2026-11-29)
- Test service `neo4j-test` as in [ADR 0005](adr/0005-separate-test-database.md) (includes the scripts mount).
- Real service renamed `neo4j` → `neo4j-real` (container `photo_project_graph_real`), with
  `./neo4j_scripts:/scripts:ro` ([ADR 0009](adr/0009-scripts-folder-mounted-load-cypher.md)).
- `neo4j_db/` (mockup data only) deleted; both databases start empty.
- `neo4j_db_test/` in `.gitignore`; test container in `CLAUDE.md`.
- **User to do:** remove the old container `photo_project_graph` (Docker Desktop, or
  `docker rm photo_project_graph`).

### C. `load.cypher` ✅ (2026-11-29)
- Remove `file_path_root`; turn both `:param { ... }` maps into `:param name => value` lines
  ([ADR 0007](adr/0007-file-path-root-set-at-run-time.md)).
- Load `StorageLocation.source_ref` ([ADR 0010](adr/0010-storage-location-source-ref.md)).

### D. Test run and checks ✅ (2026-11-29)

All checks passed, after the first load and again after a second load (no duplicates: MERGE is
safe to re-run). Checks are in [`neo4j_scripts/check_test_load.cypher`](../neo4j_scripts/check_test_load.cypher)
(commented for learning Cypher). Results: File 8, Photo 7, StorageLocation 1; FILE_OF 8, STORED_ON 8;
aggregates 8 / 7 / 100.0 / 100.0; 1 duplicate Photo; 0 empty strings; nulls 1 date / 2 GPS;
S/W negative; all `last_scan_id` = manifest scan_id; size INTEGER, created ZONED DATETIME.
Fixture dates without offset are stored as UTC (expected).

**HEIC follow-up (2026-11-30):** HEIC fixture `phone_2024.heic` added, read via `pillow-heif`
([ADR 0013](adr/0013-read-heic-with-pillow-heif.md)). Re-scan (scan_id `20261130T134902Z-0d23`):
9 files, 8 photos, `--verify` OK. Re-load into `neo4j-test`: all checks passed with the new expected
values (File 9, Photo 8, FILE_OF 9, STORED_ON 9, aggregates 9 / 8 / 100.0 / 100.0, all 9 `last_scan_id`
= manifest scan_id); the HEIC Photo has its EXIF date and GPS as in `expected.json`.
Docs now name the Compose service in every command (`docker compose --profile test up -d neo4j-test`):
without it, `--profile test` also starts/stops `neo4j-real`.

Steps as planned:
1. Scan `tests/fixtures` → `data/test/` ✅ (done in 5A), then `--verify`.
2. `docker compose --profile test up -d neo4j-test`.
3. Load: `docker exec photo_project_graph_test cypher-shell -f /scripts/load.cypher --param "file_path_root => 'file:///test/'"`;
   password taken from the container's `NEO4J_AUTH`, never printed.
4. Show node/relationship counts and recomputed aggregates; compare with
   `tests/fixtures/expected.json` (8 Files, 7 Photos).
5. Verify that empty CSV cells arrive as `null`, not `''` (`datetime('')` would fail).
6. Verify that the `:param name => value` lines work under cypher-shell.
7. Check `STORED_ON.last_scan_id` = the scan_id in `scan_manifest.json`.

## Step 6 plan

Decisions: [ADR 0014](adr/0014-tag-persons-in-a-local-window.md) (tagging window),
[ADR 0015](adr/0015-persons-and-faces-from-manual-tags.md) (persons, faces, `fullname`, `face_id`,
`age_in_photo` computed, `birth_date` as `date()`), and
[ADR 0016](adr/0016-graph-is-source-of-truth-for-tags.md) (**revised 2026-12-01:** tags and persons live
in the graph; the tool reads/writes Neo4j, works on scanned folders, has a Scan button).
Face node kept: automatic detection will come via Immich ([plan](idea_to_integrate_with_immich)).

Done, with the CSV storage of 0014/0015 (the window and its rules are reused in E):
- **A. Tagging window** `tools/tag_photos.py`, Photos tab → `face_tags.csv` ✅ (2026-11-30, `86965bc`)
- **B. Persons tab** → `persons.csv` ✅ (2026-11-30, `dcdb416`).
  Test data: `data/test/face_tags.csv` (7 photos tagged), `data/test/persons.csv` (10 persons, all with birth dates).

Dropped: `tools/build_faces.py` (conversion script of the first plan), replaced by ADR 0016.

Revised order: model first, then test data in the graph, then the tool on top of it.
- **C. `load.cypher`, `restore_tags.cypher`, scanner** ✅ (2026-12-01): `--verify` OK; load into `neo4j-test`,
  all checks as before (File 9, Photo 8, StorageLocation 1, no Person/Face). `restore_tags.cypher` is tested in D.
  - Move the Person, Face, `DETECTED_IN`, `OF_PERSON` loads to `neo4j_scripts/restore_tags.cypher`.
  - Person `fullname`; `birth_date` and `OF_PERSON.matching_date` with `date()`; no `age_in_photo` in the Face load.
  - `load.cypher` AGGREGATE: `Face.age_in_photo = duration.between(birth_date, date(datetime_taken)).years`.
  - Scanner stops creating `persons.csv`, `faces.csv`, `detected_in.csv`, `of_person.csv`; `--verify` updated.
- **D. Test tags fixture** ✅ (2026-12-01): one-time conversion of `data/test/face_tags.csv` + `persons.csv`
  into `data/test/tags_fixture/` (`persons.csv` 10, `faces.csv` / `detected_in.csv` / `of_person.csv` 18 each;
  named "fixture" like `tests/fixtures/`, instead of "seed" in ADR 0017). Documented in `tests/fixtures/README.md`
  and the README "Testing" section. Checks in new `neo4j_scripts/check_test_restore.cypher` (counts, orphans,
  date types, `manual`, `person_count`, all 18 ages incl. birthday-not-reached and no-date cases, case-insensitive names).
  Results in `neo4j-test`: all as expected; identical after a second restore and after re-running `load.cypher`
  (tags survive a re-load); `check_test_load.cypher` unchanged apart from Face 18 / Person 10.
  No real tags exist yet, so no real conversion is needed.
- **E. `tag_photos.py` on the graph** ⬜: `--folder`, `--db test|real` (+ `--source-ref` for tests); location found
  via `source_ref`; rows for scanned / not scanned / changed-since-scan; Save in one transaction (Persons, Faces,
  deletes of `manual` Faces, recomputed `person_count` and `age_in_photo`); dated backup after Save,
  last 30 kept, unchanged skipped ([ADR 0017](adr/0017-dated-tag-backups.md)); `data/test/tags_backup/` in `.gitignore`.
  Adds the `neo4j` driver to `requirements.txt`. Done in four parts:
  - **E1 reading** ✅ (2026-12-01): `neo4j==6.4.1`; queries `neo4j_scripts/tag_photos/read_locations|read_folder|read_persons.cypher`;
    location via `source_ref` (innermost, case-insensitive, whole folder names); rows photo / not scanned / changed /
    no location; tag logic in `TagSession` (no window code, testable); editing in memory, Save disabled.
    `--source-ref` refused with `--db real`. `data/test/face_tags.csv` and `persons.csv` removed (now `tags_fixture/`).
    Headless check on `neo4j-test`: fixture tags read correctly; changed file and new file greyed out; folder
    in no location all greyed out; nested/case/`/Photos2` location cases correct. `tools/tag_photos.md` is rewritten in H.
  - **E2 Save** ✅ (2026-12-01), including the `person_id` counter ([ADR 0018](adr/0018-person-id-counter.md)):
    `Counter` constraint in `load.cypher`; `counters.csv` in `restore_tags.cypher` (only raises the counter),
    `tags_fixture/` and `check_test_restore.cypher` (g). Eight query files in `neo4j_scripts/tag_photos/`
    (`read_counter`, `save_counter`, `save_persons`, `delete_faces`, `save_faces`, `delete_persons`,
    `recompute_person_count`, `recompute_ages`); Save = one transaction (counter → persons → delete faces →
    add faces → delete persons → recompute), every count checked, `SaveConflict` rolls back; re-read after Save.
    Headless test on `neo4j-test` (37 checks, all pass): add tag, new person `p0011` + counter, remove tag,
    rename, birth date → ages in all photos, empty birth date, untag + delete in one Save, next ID `p0012`
    (not reused), two windows creating a person / removing the same tag → second Save cancelled, graph unchanged.
    Restore with counter 50 keeps 50. Window Save smoke test OK. Reset to fixture: `check_test_restore` as in 6D + Counter 10.
  - **E3 backups** ✅ (2026-12-01): after each Save, `data\<db>\tags_backup\<UTC yyyymmddThhmmssZ>\` with
    five CSVs (`persons`, `faces`, `detected_in`, `of_person`, `counters`), columns as read by `restore_tags.cypher`.
    Five `export_*.cypher` queries (sorted, `manual` Faces only) in one read transaction; written to `.tmp\`,
    then renamed; skipped when identical to the newest (SHA-256); last 30 time-named folders kept;
    same second / clock back → one second after the newest. A failed backup does not undo the Save
    (warning + status "backup FAILED"). `data/test/tags_backup/` in `.gitignore`; README "Testing" shows a restore.
    Headless test on `neo4j-test` (33 checks, all pass): fixture backup = fixture files (same rows, no BOM, LF);
    unchanged skipped; wipe + restore from the backup → `check_test_restore` identical; Save → new backup
    (19 faces, counter 11); 31 writes → 30 kept, other folders untouched; leftover `.tmp` cleaned; failed
    write → nothing deleted; window Save → status shows the backup, failing backup → Save still in graph.
    Reset to fixture, test backups removed.
  - **E4 test script + manual test** ✅ (script 2026-12-01, manual test by the user 2026-12-02):
    `tests/check_tag_photos.py` (E1–E3 checks as one script, 101 checks at first, 106 after the fixes below, all pass): refuses unless the
    graph holds only `test:fixtures` with File 9 / Photo 8 (refusal checked); resets the tags at start and
    end (also after an error); backups in `data/test/tags_backup_check/` (gitignored, deleted at the end).
    README "Testing" documents it. Manual checklist `tests/manual_tag_photos.md` (window, picture,
    tagging, Persons tab, closing, two windows, greyed-out files, database stopped).
    Fixes from the manual test (`4b6315b`): selecting another person after a refused edit puts the
    previous values back with a message (Save and closing still stop on it); the selection stays on
    the clicked person after a valid edit; first name required, last name may be empty, and an empty
    last name is saved as no property, as a restore does (ADR 0015 updated); checklist 3.1/3.3/3.4 and
    the test script updated to match (5 more checks).
- **F. Scanner scoped scan** ✅ (2026-12-02, [ADR 0019](adr/0019-scoped-scan.md)): `--scope <folder>` walks
  only that folder of `--source`; paths stay relative to `--source` (same `file_id`s); both resolved first
  (other capitals work, `..` refused). Scope `"."` = whole, else relative path; in `scan_manifest.json`
  (`scope`) and `locations_registry.csv` (`last_scope`); old files without them read as `"."`; `--verify`
  checks it. Terminal says only "whole location" / "one folder". No scan history in the graph yet
  (option A: designed with the "files removed from disk" check).
  Tests on fixtures (41 checks, all pass, scratch folders): scope `backup` → 1 file, path
  `backup/beach_2019.jpg`, same `file_id`; capitals/absolute path; scope = source → `"."`, 9 files;
  outside / file / missing / `..` refused, nothing written; old registry and manifest; bad manifest scope
  refused by `--verify`. Scoped load into `neo4j-test`: still File 9 / Photo 8 / Face 18, only
  `backup/beach_2019.jpg` got the new `last_scan_id`. Whole re-scan of `data/test` (new format, committed),
  load: `check_test_load` as before, `check_test_restore` as in 6D, `check_tag_photos.py` 106 checks, 0 failed.
- **F2. Scanner reads locations from the graph** ✅ (2026-12-02, [ADR 0020](adr/0020-scanner-reads-locations-from-graph.md)):
  the graph is the source of truth for everything, so `locations_registry.csv` is removed. `scan_photos.py --db test|real`
  (required) reads all StorageLocations (`neo4j_scripts/scan_photos/read_locations.cypher`) for the 0010 warnings;
  database down → stops, nothing written. Connection code moved to `graph_db.py` (shared with `tag_photos.py`).
  `storage_locations.csv` + `scan_scope`, `scan_date`; `load.cypher` sets `first_scan_id` (coalesce),
  `last_scan_id`, `last_scan_scope`, `last_scan_date`, `last_full_scan_id` (whole scans only); new check `j scans`
  in `check_test_load.cypher`. "Missing from disk" rule now needs no history (in scope + not seen by this scan);
  built later. Tests (15 checks, scratch folders): no warning / new name / other `source_ref` / new location,
  no registry written, new header and scope, `--db` missing or invalid refused, database unreachable → exit 2
  with start command, nothing written. Loads into `neo4j-test` whole → `backup` → whole: first stays, last and scope
  follow each scan, full only on whole scans. `check_test_load` as before + `j`, `check_test_restore` as in 6D,
  `check_tag_photos.py` 106 checks, 0 failed. **User to do:** delete `data\real\locations_registry.csv` if it exists.
- **F3. Incremental scan** ✅ (2026-12-02, [ADR 0021](adr/0021-incremental-scan.md)): `File.modified` (UTC, µs);
  one query at start (`neo4j_scripts/scan_photos/read_files.cypher`) reads the Files of the scope; same path +
  size + time → not read, `sha256` from the graph, no `photos.csv` row; Files without `modified` count as changed
  (first scan after this step reads all once); `--full` reads all. New content → `load.cypher` creates
  `(new)-[:REPLACES {file_id, scan_id}]->(old)`, moves `FILE_OF` (always exactly one), keeps the old Photo with
  its tags. Missing (in scope, not seen, also unreadable) → `STORED_ON.missing_since_scan_id` (first scan kept,
  removed when seen again). Warnings with counts, paths in `scan_errors.log`, pointing to new
  [`docs/cleaning-up.md`](cleaning-up.md) (missing files, photos with new content, orphan Photos; linked from
  the README). `graph_db.py` switches off the `UNRECOGNIZED` driver notifications ("property does not exist" on
  a first scan; Neo4j: "no change is needed"). New check `k incremental` in `check_test_load.cypher`.
  Tests on a scratch copy of the fixtures scanned as `fixtures` into `neo4j-test` (55 checks, all pass, run twice):
  first scan reads 9; re-scan 0 read and empty `photos.csv`; time-only change → same `photo_id`; content change
  → `REPLACES`, one `FILE_OF`, old Photo kept with 2 Faces, exact warning; new file; deleted file → marked,
  first scan kept, mark removed when back; scoped scan does not mark files outside the scope; `--full` reads all;
  all 6 queries of `cleaning-up.md` (taken from the doc) give the expected rows, the delete queries only
  delete what they say. Reset (wipe, scan fixtures, load, restore tags): `check_test_load` as before + `j`, `k`;
  `check_test_restore` as in 6D; `check_tag_photos.py` 106 checks, 0 failed; 6F2 scanner checks 15/15.
- **G. Scan button** ✅ ([ADR 0022](adr/0022-scan-button-runs-scan-verify-load.md)), in three parts:
  - **G1 Scan button** ✅ (2026-12-03): new `scan_runner.py` (project root, no window code) runs the documented
    commands as separate programs: scan → verify → load (`docker exec … cypher-shell`); stops on scanner exit 2,
    failed verify; exit 1 continues; folder re-read whenever the load was reached. Scanner prints
    `Progress: <done> / <total> files (<n> unchanged)` (first file, at most every 2 s, last file). Window: Scan...
    next to Save (both tabs); "Save them and scan?" first; dialog whole location / only this folder (not at the
    root) / new location (name, optional type; refused when the ID is taken, the folder contains a location, or no
    `source_ref`); progress window (step, elapsed, files / total, Cancel during the scan only); window cannot be
    used or closed meanwhile; result message (cypher-shell errors only there, never in the terminal).
    `read_locations.cypher` returns `type`, passed back as `--location-type`: `load.cypher` sets the type from every
    scan, so a scan without it would remove it. Container names in `graph_db.DATABASES`. `open_folder` returns
    `(session, info)`. Short "Scan button" section in `tools/tag_photos.md` (rest rewritten in H).
    New `tests/check_scan_button.py` (README "Testing"): 71 checks, 0 failed. Reset after it: `check_test_load`
    and `check_test_restore` as before, `check_tag_photos.py` 106 checks, 0 failed.
  - **G2 notices** ✅ (2026-12-03, [ADR 0023](adr/0023-replaced-photo-tag-decision.md)): yellow bar when the
    location has missing Files (`read_missing.cypher`, count only). A photo that `REPLACES` a tagged photo with no
    decision shows `⚠ replaces a tagged photo: <names>`; buttons **Same picture (move / copy the tags)** and
    **Different picture (keep separate)**, Undo, pending until Save. The graph decides move (old Photo has no File:
    its `manual` Faces deleted) or copy (a File still points to it; a File marked missing counts). Recorded on
    `REPLACES.tags_decision` (`moved` / `copied` / `kept`) + `tags_decided_on` (defined in `load.cypher`, never
    touched by the load). Save: new step `save_replaces.cypher` (only undecided; `moved` only without a File;
    count checked → `SaveConflict`). `read_folder.cypher` returns the pending replacements. Docs: `cleaning-up.md`
    (window instead of "Planned"), "Notices" in `tools/tag_photos.md`. New `tests/check_replaces.py`: 47 checks,
    0 failed. Reset after it: `check_test_load` and `check_test_restore` as before, `check_tag_photos.py` 106,
    `check_scan_button.py` 71, 0 failed.
  - **G3 manual checklist** ✅ (2026-12-03): `tests/manual_tag_photos.md` sections 8 (Scan button: dialog,
    refusals, progress, Save first, database down, Cancel on 3000 files, closing while busy) and 9 (notices: yellow
    bar, ⚠ warning, copy/move/keep buttons, Undo, Save), run by the user on `neo4j-test`: all passed. "After the
    test" is now a full reset (delete all, `git restore data/test`, load, restore tags, `check_tag_photos.py`:
    106 checks, 0 failed). Findings: see H1.
- **H. Docs and close** ✅ (2026-12-03), in two parts:
  - **H1 window fixes** ✅ (2026-12-03): the findings of the G3 test (list below), done in code, tests and docs
    (ADR 0022 and 0023 got an "Update" note; display only). New `scan_runner.level()` / `headline()`, result window
    `show_scan_result`, status `scanned <HH:MM>, ready to tag`, notice line `rows_to_decide`. Tests:
    `check_scan_button.py` 79, `check_replaces.py` 49, `check_tag_photos.py` 106, 0 failed. Sections 8 and 9
    re-run by the user: passed; the result's detail text changed from grey to black. The ⚠ row keeps no names
    (the old names show under the picture), by the user's choice.
  - **H2 docs** ✅ (2026-12-03): `tools/tag_photos.md` rewritten for the graph (run, window, tabs, Scan button,
    notices, what Save writes, backups and restore, privacy, limits); `CLAUDE.md` workflow step 5 (tagging) and test
    commands; README "Tagging persons" rewritten, "Reset the test database" in "Testing";
    `docs/browser-queries.md` 4.3 Faces without Photo/Person, 4.4 persons in no photo, 4.5 persons without birth
    date (all 0 rows on the test data). Final test on `neo4j-test`: `check_tag_photos.py` 106,
    `check_scan_button.py` 79, `check_replaces.py` 49, 0 failed; restore recipe (delete Person/Face/Counter, restore
    `tags_fixture/`), then `check_test_load` and `check_test_restore` as expected.

### `tag_photos.py`: things to improve (found while testing, 2026-12-01; not planned yet)
- **Persons tab, nothing selected:** when the tab is first opened, no person is selected, so the edit
  fields are empty but still editable; typing there and clicking Apply does nothing, with no message.
  Fix: select the first person by default, or disable the fields and Apply until a person is selected.
- **Confirm before changing a person:** Apply changes a person straight away, with no confirmation
  (a name or birth date change affects every photo of that person). Ask the user to confirm, showing
  the old and new values.
- **Persons with no photo:** a new name typed on a photo and then removed before Save (e.g. a typo
  that was corrected) is still saved as a Person with no Face, and its `person_id` is used up
  (the counter never goes down, ADR 0018). To decide: (A) skip new persons with 0 photos on Save;
  (B) also an "Add person" button, to add persons with no photo on purpose.
- **Database gone during Save:** the window freezes for ~30–35 s before "Nothing saved", because the
  driver retries a failed transaction for up to 30 s (`max_transaction_retry_time`,
  https://neo4j.com/docs/api/python-driver/current/api.html#max-transaction-retry-time). Options: a
  shorter retry time, or a "Saving..." message while it waits. Found in E4.

### H1: `tag_photos.py` fixes found in the G3 manual test (2026-12-03)
- ✅ **Grey-row label (8.1):** `(no location)` → `(location not scanned)`.
- ✅ **Scan dialog label (8.2):** "Name" → "Location name".
- ✅ **Status line after a scan (8.3):** shows `scanned <HH:MM>, ready to tag` (or what failed). Not "please click
  Save": a scan is already loaded, Save is only for tags.
- ✅ **Warning in the Persons column (9.2):** only `⚠`; a second line in the yellow bar:
  `⚠ 2 photos need a decision: click each ⚠ row and read the details under the picture.`
- ✅ **Result message after a scan:** own window with a green ✔ / yellow ⚠ / red ✖ headline (cancel is red); the
  full text under it in small black type (grey was hard to read on the grey background).
- Later: make the result's detail text shorter (e.g. behind a "Details" button), once it is no longer needed for
  testing.

## Ideas for later
- **Handle files removed from disk:** the load only adds/updates (`MERGE`), so Files that disappeared
  stay in the graph. Since 6F3 they are marked (`missing_since_scan_id`) and can be deleted by hand with the
  queries in [`docs/cleaning-up.md`](cleaning-up.md). Still to do: tool support to review and delete them.
- Optional Cypher-side check in `load.cypher` that all CSVs share one `scan_id` (needs a clean way to
  stop a cypher-shell script; see ADR 0012).
- **Cloud sources** (OneDrive, Google Drive...): new `source_ref` prefix per provider
  ([ADR 0010](adr/0010-storage-location-source-ref.md)); scanning method to be designed.
- Unit tests (pytest) for the scanner, using `tests/fixtures/expected.json` as the reference.
- `.gitattributes` to fix line endings (`* text=auto`, `*.jpg binary`).
- Update `CALL { WITH row ... }` to the newer `CALL (row) { ... }` syntax (removes deprecation warnings).
- **Perceptual hashing** to recognise re-saved copies of the same picture (e.g. `city_2021.jpg` and
  `city_2021_resaved.jpg`: same picture, different bytes, so two Photos today). Each image gets a
  fingerprint of what it looks like (e.g. https://github.com/JohannesBuchner/imagehash). To decide:
  - Merge such copies into one Photo, or keep two Photos and link them
    (e.g. `(:Photo)-[:SIMILAR_TO]->(:Photo)`)?
  - **Conflicting tags:** the two Photos may already have different persons tagged (a typo, a
    forgotten person, or a crop that really cuts someone out). Merging must not silently lose or mix
    tags: show the conflict and let the user decide.
  - Tagging window (`tools/tag_photos.py`): mark rows that look alike, so they can be tagged together.
- Choose a license before publishing the repository.
