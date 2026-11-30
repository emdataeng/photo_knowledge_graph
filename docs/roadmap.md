# Roadmap and current status

**Last updated:** 2026-11-30 · **Resume at:** Step 6C — `tools/build_faces.py` (proposal below, waiting for OK).

## Steps

| # | Step | Status |
|---|---|---|
| 1 | `CLAUDE.md` with context, privacy rules, structure, IDs, workflow | ✅ Done |
| 2 | Verify `compose.yaml` mounts, `.gitignore`; pin Neo4j version | ✅ Done |
| 3 | Commit importer script unchanged, then edit it (File sha256/size/name + indexes, relationship dates, recomputed aggregates) | ✅ Done (`ea2d263`, `d66e8f4`) |
| 4 | Python venv + synthetic fixtures with expected values | ✅ Done (`0022c56`, `d560246`) |
| 5 | `scan_photos.py`, test container, test load + checks | ✅ Done (2026-11-29) |
| 6 | Tagging window, `persons.csv`, tags → faces/detected_in/of_person script, load changes | 🔶 In progress |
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
  All other CSVs the load script reads (persons, faces, detected_in, of_person, events, alerts,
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
| persons.csv | person_id, fullname, first_name, last_name, birth_date (fullname added in Step 6, ADR 0015) |
| faces.csv | face_id, accessories, age_in_photo, person_of_interest |
| detected_in.csv | face_id, photo_id, identified_by_model |
| of_person.csv | face_id, person_id, matching_date |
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
`age_in_photo` computed, `birth_date` as `date()`). Face node kept: automatic detection will come
via Immich ([plan](idea_to_integrate_with_immich)).

- **A. Tagging window** `tools/tag_photos.py`, Photos tab → `face_tags.csv` ✅ (2026-11-30, `c69defc`)
- **B. Persons tab** → `persons.csv` (`person_id,fullname,first_name,last_name,birth_date`) ✅ (2026-11-30, `4bbef81`).
  Test data: `data/test/face_tags.csv` (7 photos tagged), `data/test/persons.csv` (10 persons, all with birth dates).
- **C. `tools/build_faces.py`** + `tools/build_faces.md` ⬜ — proposal, waiting for OK:
  `.venv\Scripts\python tools\build_faces.py --out data\test`; reads `face_tags.csv` + `persons.csv`
  (names matched ignoring case), rewrites `faces.csv` (`face_id,accessories,person_of_interest`),
  `detected_in.csv` (`identified_by_model` = `manual`), `of_person.csv` (`matching_date` = run date);
  `face_id` = SHA-256 of `photo_id/person_id`; unknown name → stop, write nothing, line number only;
  counts only in the terminal; scanner's `faces.csv` template updated.
- **D. `load.cypher`** ⬜: Person `fullname`; `birth_date` with `date()`; drop `age_in_photo` from the
  Face load; AGGREGATE: `age_in_photo = duration.between(birth_date, date(datetime_taken)).years`.
- **E. Test load + checks** ⬜ in `neo4j-test`; new checks in `check_test_load.cypher`; README.

## Ideas for later
- **Handle files removed from disk:** the load only adds/updates (`MERGE`), so Files that disappeared
  stay in the graph. Basis is in place: `STORED_ON.last_scan_id` older than the location's latest
  scan = not found on disk ([ADR 0012](adr/0012-scan-id-manifest-and-verify.md)). Still needs a
  review/delete design and its own script in `neo4j_scripts/`.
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
