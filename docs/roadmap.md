# Roadmap and current status

**Last updated:** 2026-11-28 · **Resume at:** Step 5 — answer the open questions, then build.

## Steps

| # | Step | Status |
|---|---|---|
| 1 | `CLAUDE.md` with context, privacy rules, structure, IDs, workflow | ✅ Done |
| 2 | Verify `compose.yaml` mounts, `.gitignore`; pin Neo4j version | ✅ Done |
| 3 | Commit importer script unchanged, then edit it (File sha256/size/name + indexes, relationship dates, recomputed aggregates) | ✅ Done (`ea2d263`, `d66e8f4`) |
| 4 | Python venv + synthetic fixtures with expected values | ✅ Done (`0022c56`, `d560246`) |
| 5 | `scan_photos.py`, test container, test load + checks | ⏸ Planned — see below |
| 6 | `persons.csv`, face-tagging template, tags → faces/detected_in/of_person script | ⬜ To do |
| 7 | Three test Cypher queries (person at an age, two people together, Photos with > 1 File) | ⬜ To do |

## Open questions (answer before Step 5 starts)

1. **`file_id` formula** — keep the full-path hash, or switch to `storage_id + relative path`?
   See [ADR 0006](adr/0006-file-id-from-storage-and-relative-path.md). Recommended: switch.
2. **`file_path_root` at run time** — OK to take it out of the `:param` block?
   See [ADR 0007](adr/0007-file-path-root-set-at-run-time.md).
3. **Test container** — OK as in [ADR 0005](adr/0005-separate-test-database.md)? And also mount
   `./neo4j_scripts:/scripts:ro` into the real container, so the same script can run there?

## Step 5 plan (agreed in outline, not yet built)

### A. `scan_photos.py` (project root)

```powershell
.venv\Scripts\python scan_photos.py --source tests\fixtures --out data\test --location-name "fixtures" [--location-type "local disk"]
```

- Walks `--source` recursively; extensions `.jpg .jpeg .png .tif .tiff .heic .heif` (any case).
- IDs: `photo_id` = `sha256` = SHA-256 of content (read in 1 MB chunks); `file_id` per open question 1;
  `storage_id` = slug of `--location-name` ([ADR 0004](adr/0004-storage-location-is-one-scan-source.md)).
- EXIF via Pillow:
  - `datetime_taken` = `DateTimeOriginal`, else `DateTimeDigitized`, else empty; ISO 8601;
    `OffsetTimeOriginal` appended when present (otherwise Neo4j treats the time as UTC).
  - GPS → decimal degrees, negative for S/W.
  - Unreadable files (e.g. HEIC without a plugin) still get File + Photo rows, with empty EXIF fields.
- `File.date_time_created` = file system creation time (ISO 8601 with local offset).
  `STORED_ON.last_date_verified` = scan time.
- `photos.csv` contains each `photo_id` once.
- **Overwrite rules:** files, photos, storage_locations, file_of, stored_on are rewritten every scan.
  All other CSVs the load script reads (persons, faces, detected_in, of_person, events, alerts,
  suggestions, shared_with, part_of, capacity_alert, triggered_by, suggestion_for, referenced_in)
  are created **header-only if missing** and **never overwritten**, so hand-made data survives re-scans.
- **Privacy:** terminal shows counts only; details (with paths) go to `<out>/scan_errors.log`.

CSV columns (must match `schema.cypher`):

| File | Columns |
|---|---|
| files.csv | file_id, path, file_name, sha256, size_bytes, date_time_created |
| photos.csv | photo_id, datetime_taken, latitude, longitude |
| storage_locations.csv | storage_id, storage_location_name, storage_location_type |
| file_of.csv | file_id, photo_id |
| stored_on.csv | file_id, storage_id, last_date_verified |
| persons.csv | person_id, first_name, last_name, birth_date |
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

### B. Test container
As in [ADR 0005](adr/0005-separate-test-database.md); add `neo4j_db_test/` to `.gitignore`
and mention the test container in `CLAUDE.md`.

### C. `schema.cypher`
`file_path_root` change as in [ADR 0007](adr/0007-file-path-root-set-at-run-time.md).

### D. Test run and checks
1. Scan `tests/fixtures` → `data/test/`.
2. `docker compose --profile test up -d`.
3. Load inside the container with `cypher-shell -f /scripts/schema.cypher` and
   `file_path_root = 'file:///test/'`; password taken from the container's `NEO4J_AUTH`, never printed.
4. Show node/relationship counts and recomputed aggregates; compare with
   `tests/fixtures/expected.json` (8 Files, 7 Photos).
5. Verify that empty CSV cells arrive as `null`, not `''` (`datetime('')` would fail).

## Ideas for later
- Unit tests (pytest) for the scanner, using `tests/fixtures/expected.json` as the reference.
- `.gitattributes` to fix line endings (`* text=auto`, `*.jpg binary`).
- Update `CALL { WITH row ... }` to the newer `CALL (row) { ... }` syntax (removes deprecation warnings).
- Perceptual hashing to link re-saved copies of the same picture.
- Choose a license before publishing the repository.
