# 0016 — The graph is the source of truth for tags and persons; the tool works on scanned folders

- **Status:** Accepted (2026-12-01). Replaces the storage parts of [0014](0014-tag-persons-in-a-local-window.md)
  and [0015](0015-persons-and-faces-from-manual-tags.md); their other decisions stay.

## Context
With 0014/0015, tags and persons live in CSVs (`face_tags.csv`, `persons.csv`) that a conversion
script turns into `faces.csv`, `detected_in.csv`, `of_person.csv` for `load.cypher`. That gives two
sources of truth (the CSVs and the graph), and:
- `face_tags.csv` collects the tags of every folder ever tagged, not only the folder on screen.
- Removing a tag never reaches the graph: the load only adds (`MERGE`).
- The tool computes `photo_id` itself, by hashing every file under `--source` at each start (slow
  for a large library, and a second place that computes IDs).

The user wants the Neo4j graph to be the **only** source of truth for tags and persons, and the
scanner to be the **only** program that computes `photo_id`.

## Decision

### 1. Tags and persons live in the graph
- `tools/tag_photos.py` reads and writes Neo4j directly, with the official Python driver
  (https://neo4j.com/docs/python-manual/current/). Credentials come from `NEO4J_AUTH` in `.env`.
- `face_tags.csv` and hand-edited `persons.csv` are dropped. The conversion script
  (`build_faces.py`, Step 6C as first planned) is not built.
- The **model** is still defined by `neo4j_scripts/load.cypher` (ADR 0002): the tool only uses labels,
  properties and relationships defined there. A new property is added to `load.cypher` first.
- **Who writes what to the graph:**

  | Script | Run by / when | Writes |
  |---|---|---|
  | `load.cypher` | after every scan | what the scanner found: Files, Photos, StorageLocations and their links |
  | `tag_photos.py` (Save) | the user, while tagging | Persons and Faces, directly (driver + Cypher, no CSV) |
  | `restore_tags.cypher` | only to restore | Persons and Faces from the backup CSVs (empty database, test seed) |

- **The tool's Cypher lives in `.cypher` files, not in Python strings:** `neo4j_scripts/tag_photos/`,
  **one query per file** (the driver runs one query per call:
  https://neo4j.com/docs/python-manual/current/query-simple/), e.g. `read_folder.cypher`,
  `save_persons.cypher`, `save_faces.cypher`, `delete_faces.cypher`, `recompute_photos.cypher`.
  - Reason: all Cypher that touches the model stays in one folder, so a model change cannot silently
    miss a query hidden in Python (ADR 0002); and each query can be tried alone in Neo4j Browser
    with `:param`.
  - Each file starts with a comment listing its parameters (e.g.
    `// Parameters: $tags = list of {face_id, photo_id, person_id}`); names must match the Python call.
  - The tool reads all its files at start, so a missing file stops it at once, never halfway through a Save.
  - Data is always passed as parameters, never pasted into the query text
    (https://neo4j.com/docs/cypher-manual/current/syntax/parameters/).

### 2. The tool opens a folder and finds its storage location
```powershell
.venv\Scripts\python tools\tag_photos.py --folder <folder> --db test|real
```
- `--folder` and `--db` are required (no default database, no default folder).
  `--db real` → `bolt://localhost:7687` (`neo4j-real`); `--db test` → `bolt://localhost:7688` (`neo4j-test`).
- The tool reads the folder's volume serial and its path relative to the drive root, and finds the
  StorageLocation whose `source_ref` (ADR 0010, `vol:<serial>:<folder>`) contains it. That gives the
  location's root folder, so no location name has to be typed and a changed drive letter does not matter.
- Test only: `--source-ref test:fixtures` says "`--folder` is the root of the location with this
  `source_ref`", because the fixtures are scanned with that value instead of a drive serial.
- Each image file under `--folder` (recursive, scanner's extensions) is looked up as a File by
  `storage_id` + path relative to the location root (ADR 0006, 0011), then `FILE_OF` → Photo → Faces → Persons.
  **No hashing in the tool.**

### 3. What the window shows
- **Scanned:** one row per Photo (copies with the same content are one row, as in 0014), with its persons.
- **Not scanned** (no File in the graph): one row per file, greyed out, *not taggable*.
- **Changed since scan** (file size ≠ `File.size_bytes`): greyed out, *not taggable*, until re-scanned.
  An edit that keeps the same size is only noticed at the next scan.

### 4. Scan button
- Asks: **whole storage location** or **only this folder** (with subfolders). Then runs, in order,
  `scan_photos.py` → `scan_photos.py --verify` → `load.cypher` (via `docker exec` on the container of
  `--db`), into `data\real` for `--db real` and `data\test` for `--db test`. The window shows counts
  only, then reloads the folder.
- Folder in **no known location**: Scan registers a new location; the user types its name
  (= `--location-name`). The tool **refuses** a new location that is inside, or contains, an existing
  one: nested locations give every file two File nodes (false duplicates).
- **Scanner change — scoped scan:** a new option limits the walk to a subfolder of `--source`, while
  paths stay relative to `--source`, so `file_id`s are the same as in a whole scan. The scope is
  recorded in `scan_manifest.json` and `locations_registry.csv`. The later "files removed from disk"
  check (ADR 0012) must only compare Files inside the scope of a scan.

### 5. Save
One transaction, so it is all or nothing
(https://neo4j.com/docs/python-manual/current/transactions/):
- Persons: `MERGE` by `person_id`; new persons get the next `p0001`-style ID, computed from the graph.
  Rules from 0015 kept: `fullname` matched ignoring case, IDs never reused, `birth_date` as `date()`.
  A person can only be deleted when nothing points to it.
- Faces: `face_id` = SHA-256 of `photo_id + "/" + person_id` (0015); `DETECTED_IN.identified_by_model` =
  `manual`; `OF_PERSON.matching_date` = Save date as `date()`, kept when the Face already exists.
- Removed tags: the Face is deleted (`DETACH DELETE`, https://neo4j.com/docs/cypher-manual/current/clauses/delete/).
  **Only `manual` Faces** are ever deleted by the tool; Faces from automatic detection are left alone.
- Recomputed for the photos saved: `Photo.person_count`, `Face.age_in_photo`.

### 6. Backup and restore
The tag data now exists only in the database, so:
- After each Save the tool exports all Persons and Faces to `data\<db>\tags_backup\` as
  `persons.csv`, `faces.csv`, `detected_in.csv`, `of_person.csv` (overwritten each time).
  These files are a **backup, never an input** of the normal workflow.
- `neo4j_scripts/restore_tags.cypher` loads them back (empty database, or test seed).
- Full backups: Neo4j dump with the database stopped
  (https://neo4j.com/docs/operations-manual/current/backup-restore/offline-backup/).

### 7. `load.cypher` and the scanner
- The Person, Face, `DETECTED_IN` and `OF_PERSON` loads move from `load.cypher` to `restore_tags.cypher`.
  Reason: `load.cypher` runs after every scan; if it still read those CSVs, an old file could overwrite
  what the tool saved. Constraints stay in `load.cypher`.
- `load.cypher` AGGREGATE also recomputes `Face.age_in_photo`
  (`duration.between(birth_date, date(datetime_taken)).years`, 0015), because a scan can add the
  date taken of an already tagged photo.
- The scanner no longer creates `persons.csv`, `faces.csv`, `detected_in.csv`, `of_person.csv`.

## Consequences
- Tagging needs the database running, and photos need a scan before they can be tagged (the Scan button
  makes that one click).
- The tool starts fast: no hashing. The "slow start" limit of 0014 goes away.
- Removing a tag or a person now really removes it from the graph.
- Test data: `data/test/face_tags.csv` and `data/test/persons.csv` are converted once into the backup
  format (`data/test/tags_backup/`) and used as a seed, restored into `neo4j-test` for the checks.
- No real tags exist yet (confirmed 2026-12-01), so no conversion of real data is needed.
- **Open — Immich (later, own ADR):** the September plan has Immich detect and cluster faces, with
  people named in Immich's interface (https://docs.immich.app/features/facial-recognition/). Suggested
  split: Immich for finding and naming faces in bulk; this tool for persons' details kept in the graph
  (birth date, later family relations) and for persons Immich cannot find (`manual` Faces). Rule to set:
  a person is named in one place only, or a clear winner when both name the same person in a photo.
