# tag_photos.py — tag the persons in each photo, and enter their details

A small local window with two tabs:
- **Photos:** record **who appears in each photo**. You see the photo, you type the names.
- **Persons:** every person in the graph; enter first/last name and birth date.

Tags and persons live **in the Neo4j graph**: the tool reads and writes the graph directly, there are no tag CSV files
to edit ([ADR 0016](../docs/adr/0016-graph-is-source-of-truth-for-tags.md)). One **Save** writes all changes in one
transaction. A **Scan...** button scans the open folder and loads it, so new photos can be tagged right away.

Decisions: [ADR 0014](../docs/adr/0014-tag-persons-in-a-local-window.md) (the window),
[ADR 0015](../docs/adr/0015-persons-and-faces-from-manual-tags.md) (persons and faces),
[ADR 0016](../docs/adr/0016-graph-is-source-of-truth-for-tags.md) (the graph holds the tags),
[ADR 0017](../docs/adr/0017-dated-tag-backups.md) (backups), [ADR 0018](../docs/adr/0018-person-id-counter.md)
(`person_id` counter), [ADR 0022](../docs/adr/0022-scan-button-runs-scan-verify-load.md) (Scan button),
[ADR 0023](../docs/adr/0023-replaced-photo-tag-decision.md) (notices).

## Run

The database must be running first. From the project root:

```powershell
# Real photos (run by you only):
docker compose up -d neo4j-real
.venv\Scripts\python tools\tag_photos.py --folder <a folder under PHOTO_ROOT> --db real

# Test photos (synthetic, safe):
docker compose --profile test up -d neo4j-test
.venv\Scripts\python tools\tag_photos.py --folder tests\fixtures --db test --source-ref test:fixtures
```

| Argument | Required | Meaning |
|---|---|---|
| `--folder` | yes | Folder with the photos. Searched recursively (subfolders too). Any folder inside a storage location, or a folder that is in no location yet (then use the Scan button first). |
| `--db` | yes | `test` or `real`: which database to read and write (`neo4j-test` or `neo4j-real`). |
| `--source-ref` | test only | Treat `--folder` as the root of the location with this `source_ref`. The fixtures are scanned with `test:fixtures` instead of a drive serial. Refused with `--db real`. |

All required arguments are required on purpose: the tool never opens a photo folder or a database by default.

On start the terminal shows counts only, e.g. `test database: 8 photos; greyed out: 0; 10 persons.` It stops with an
`ERROR:` line when the database cannot be reached (with the command to start it), when `--folder` is not a folder,
or when `--source-ref` is used with `--db real`.

How the folder is found in the graph: the tool detects the folder's drive (`source_ref`,
[ADR 0010](../docs/adr/0010-storage-location-source-ref.md)) and looks for the storage location on that drive whose
root contains the folder. Files are matched to the graph by `file_id` (location + relative path,
[ADR 0006](../docs/adr/0006-file-id-from-storage-and-relative-path.md)), with the scanner's own functions: the tool
reads no photo bytes to identify them, so it opens quickly also on a large folder.

## The window

```
Folder: D:\Code\photo_project\tests\fixtures   Location: fixtures                  ← always visible
⚠ 1 file of this location was not found by a scan. See docs/cleaning-up.md, ...   ← yellow bar, only when needed
[ Photos ] [ Persons ]
┌───────────────────────┬────────────────────────┬─────────────────────────────┐
│ Photo                 │ Persons                │                             │
│ beach_2019.jpg (2)    │ Dady finger; Momy ...  │      [ selected photo ]     │
│ city_2021.jpg         │ Dady finger; Brother...│                             │
│ new_photo.jpg  (not scanned)                   │  full path(s) of the photo  │
├───────────────────────┴────────────────────────┤                             │
│ Persons (separate with ;): [          ] Save  Scan...                        │
└────────────────────────────────────────────────┴─────────────────────────────┘
 8 photos, 7 tagged, 1 greyed out | 10 persons, 0 without birth date | test database | no changes
```

- **Top line:** the full folder path and the storage location it belongs to (`none (not scanned)` when it is in
  no location).
- **Yellow bar:** missing files and photos that need a decision; see "Notices" below.
- **Status line:** counts, the database, and the state: `no changes`, `unsaved changes`,
  `saved, backup <UTC time>` (or `saved, backup unchanged`, `saved, backup FAILED`), or after a scan
  `scanned <HH:MM>, ready to tag`.

## Photos tab

- **One row per unique photo** (a Photo in the graph). Files with exactly the same content (bytes) are one photo:
  `beach_2019.jpg (2)` = the first file name, plus the number of copies in this folder. A re-saved or edited copy
  has different bytes, so it is a **different photo** with its own row (e.g. `city_2021.jpg` and
  `city_2021_resaved.jpg`).
- **Click a row:** the photo appears on the right, with the full path of every copy below it.
- **Type the names** in the field below the table, separated by `;`, e.g. `Ana Test; Bruno Test`.
  **Enter** applies them and moves to the next row. Clicking another row also keeps what you typed.
- **Greyed-out rows** cannot be tagged. The label after the file name says why, and the reason is shown above the
  path when you click the row:

  | Label | Meaning | What to do |
  |---|---|---|
  | `(location not scanned)` | the folder is in no storage location | **Scan...**: add it as a new location |
  | `(not scanned)` | the file is not in the graph yet | **Scan...** |
  | `(changed)` | the file's size differs from the last scan | **Scan...** |
  | `(unreadable)` | the file cannot be read | check the file |

- **Save** (button or **Ctrl+S**, on either tab) writes all changes to the graph. Closing with unsaved changes asks
  first.

Name rule: spaces at the start and end are removed, and several spaces in a row become one
(`"  Ana   Test "` → `"Ana Test"`). Names that differ only in upper/lower case are **one person**
(`brother finger` = `Brother finger`); the same name twice in one photo is kept once.

## Persons tab

```
[ Photos ] [ Persons ]
┌──────┬────────────────┬────────────┬───────────┬────────────┬────────┐
│ ID   │ Full name      │ First name │ Last name │ Birth date │ Photos │
│ p0001│ Dady finger    │ Dady       │ finger    │ 1960-05-01 │ 2      │
│ p0004│ Brother finger │ Brother    │ finger    │            │ 3      │
│ p0011│ New Tester     │ New        │ Tester    │            │ 0 ⚠    │ ← in no photo
├──────┴────────────────┴────────────┴───────────┴────────────┴────────┤
│ Full name [      ] First name [    ] Last name [    ] Birth date [    ]│
│ [Apply]  [Delete person]  [Save]  [Scan...]                            │
└────────────────────────────────────────────────────────────────────────┘
```

- **Persons appear automatically.** A new name typed in the Photos tab gets a person as soon as it is applied; the
  spelling seen first is the full name.
- **`person_id`** = `p0001`, `p0002`, … An ID never changes and is never reused, even after a person is deleted: new
  IDs come from a counter in the graph ([ADR 0018](../docs/adr/0018-person-id-counter.md)).
- **Photos** column: in how many photos the person is tagged, in the whole graph (also photos of other folders and
  locations), including the changes not saved yet.
- **Edit:** click a row, change the fields, press **Enter** or **Apply**. Changes are saved with **Save**.
  - *First name* / *Last name* start as the first word / the rest of the full name. Correct them when that split is
    wrong (e.g. "Maria del Carmen López"). *First name* cannot be empty; *Last name* can (one-word names like "Momy").
  - *Birth date*: `YYYY-MM-DD` (e.g. `1985-03-02`) or empty if unknown. A wrong format, a date that does not exist
    (`1985-02-30`) or a future date is refused with a message. The age in each photo (`Face.age_in_photo`) is
    computed from it on Save.
  - *Full name*: renaming a person **renames them in every photo**, so a typo is fixed in one place. If first/last
    name were still the automatic split, they follow the new name; if you corrected them by hand, they are kept.
    A rename to a name another person already has (ignoring case) is refused: merging two persons is not supported.
  - *Selecting another person* applies a pending edit first. If that edit is refused, a message says so, the
    previous values are put back, and the clicked person is selected.
- **Delete person:** only possible when the person is in no photo (`0 ⚠`), e.g. after fixing a name in the Photos
  tab. Never automatic, because the birth date may be the only copy.

## Scan button

Decisions: [ADR 0016](../docs/adr/0016-graph-is-source-of-truth-for-tags.md) §4,
[ADR 0022](../docs/adr/0022-scan-button-runs-scan-verify-load.md).

**Scan...** (next to Save, on both tabs) scans the open folder, checks the scan and loads it into the database
the window was started with (`--db`). Then it reads the folder again, so new and changed files become taggable.

1. **Unsaved changes** must be saved first: the button asks "Save them and scan?" (OK = save, then scan).
2. **What to scan:**
   - Folder inside a location: **Whole location '\<name\>'** or **Only this folder (with its subfolders)**. The second
     choice is not shown when the folder is the location's root.
   - Folder in no location (its rows show `(location not scanned)`): it becomes a **new location**. Type a
     **Location name** (required) and a **type** (optional, e.g. `external drive`). Refused, with the reason shown in
     red, when:
     - the name gives an ID (`storage_id`) that another location already uses;
     - the folder **contains** an existing location (nested locations would give its files two File nodes);
     - the folder's drive cannot be identified (no `source_ref`), so the tool could never find the location again.
3. **Progress window:** the step (`1/3 Scanning`, `2/3 Verifying`, `3/3 Loading`), the elapsed time and, while
   scanning, files done / total with a bar. **Cancel scan** works only during step 1; then nothing is loaded.
   While the steps run, the tagging window cannot be used or closed.
4. **Result:** a window with a coloured headline:
   - green **✔ Scan done, all OK**: loaded, no warning;
   - yellow **⚠ Scan done, needs attention: see below**: loaded, but some files could not be read or the scanner
     warned (missing files, new content);
   - red **✖ \<what went wrong\>**: cancelled, stopped or the load failed (e.g. `✖ Scan cancelled, nothing loaded.`).

   Under it, in small black text: the scanner's summary and warnings (counts only), the verify line, and if the load
   failed cypher-shell's error lines (only there, never in the terminal). OK, Enter or Esc closes it. The terminal
   shows the same lines without cypher-shell's text.
5. **Status line:** its last part then shows `scanned <HH:MM>, ready to tag` (or `scan cancelled, nothing loaded`,
   `scan failed, nothing loaded`, `load failed`) until the next edit or Save. Nothing needs saving after a scan: the
   load already wrote it to the graph; Save is only for tags.

The button runs exactly these commands (`<db>` = `test` or `real`; `<container>` = `photo_project_graph_test` or
`photo_project_graph_real`), from the project root:

```powershell
.venv\Scripts\python scan_photos.py --db <db> --source <location root> --out data\<db> --location-name "<name>" --location-type "<type>" [--scope <open folder>] [--source-ref <ref>]
.venv\Scripts\python scan_photos.py --verify --out data\<db>
$auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
docker exec <container> sh -c "$auth; cypher-shell -f /scripts/load.cypher --param `"file_path_root => 'file:///<db>/'`""
```

- `--location-type` is left out only when the location has no type. For an existing location the button passes
  the type stored in the graph: `load.cypher` sets the type from every scan, so a scan without it would remove it.
- `--source-ref` is passed only in test mode (the window was started with `--source-ref`).
- The scan step stops and nothing is loaded when the scanner exits with 2 (e.g. database not running) or verify
  fails. Exit code 1 (some files could not be read) continues; details are in `data\<db>\scan_errors.log`.
- Needs Docker Desktop running and `docker` on `PATH`, because the load runs cypher-shell inside the container.
- With `--db real` the button scans and loads your **real** photos into `neo4j-real`.

## Notices

Decision: [ADR 0023](../docs/adr/0023-replaced-photo-tag-decision.md). Background and the queries behind them:
[docs/cleaning-up.md](../docs/cleaning-up.md).

- **Missing files:** when files of the open folder's location were not found by a scan, a yellow bar under the
  Folder/Location line shows how many (count only) and points to "Missing files" in `docs/cleaning-up.md`. It is
  read again when the window opens and after every Scan and Save.
- **Replaced photos:** a file that kept its path but got new content (rotated, edited, or another picture saved
  under the same name) is a new photo. When the old photo has tags and no decision yet:
  - its row shows `⚠` in the Persons column (after its names, if any), and a second line in the yellow bar counts
    them: `⚠ 2 photos need a decision: click each ⚠ row and read the details under the picture.` That line
    counts only undecided rows, so it goes away as soon as all are decided (before Save);
  - selecting it shows, under the picture, the old names and two buttons:
    **Same picture (move the tags)** or **Same picture (copy the tags)**, and **Different picture (keep separate)**.
    *Move* when no File shows the old photo any more (its tags are then deleted), *copy* when a File on a scanned
    location still shows it (it keeps its tags). The graph decides; the button text tells which.
  - The names are added to the row at once and can be edited; the decision is written by the next **Save**, in the
    same transaction as the tags (`REPLACES.tags_decision`, `tags_decided_on`). **Undo** puts the names back.
  - Several replaced photos on one row are shown one after the other.
  - If another window decided first, or a scan gave the old photo a File in between, Save is cancelled with
    "Nothing saved" and nothing changes in the graph: close and open the folder again.

## What Save writes

Save writes everything changed since the folder was opened (or last saved) in **one transaction**: all or nothing
(https://neo4j.com/docs/python-manual/current/transactions/). In order:

1. new `person_id`s: the `Counter` node is raised first ([ADR 0018](../docs/adr/0018-person-id-counter.md));
2. new and changed **Person** nodes (`person_id`, `fullname`, `first_name`, `last_name`, `birth_date` as a date);
3. removed tags: their **Face** nodes are deleted (only Faces tagged by hand, `DETECTED_IN {identified_by_model:
   'manual'}`; faces from other sources are never touched);
4. added tags: one **Face** per person per photo, with `(Face)-[:DETECTED_IN {identified_by_model: 'manual'}]->(Photo)`
   and `(Face)-[:OF_PERSON]->(Person)` ([ADR 0015](../docs/adr/0015-persons-and-faces-from-manual-tags.md));
5. deleted persons;
6. replaced-photo decisions on `REPLACES` (see "Notices");
7. recomputed `Photo.person_count` and `Face.age_in_photo`.

If the graph changed since the window read it (e.g. another window saved, or the same new `person_id` was handed out
twice), the whole Save is cancelled with "Nothing saved": your changes stay in the window but cannot be saved from
it; note them, close the window and open the folder again. If the database cannot be reached, Save says so and keeps
the changes in the window; Save again once it runs.

The Cypher queries are in [`neo4j_scripts/tag_photos/`](../neo4j_scripts/tag_photos/), one query per file:
`read_*` when opening and after Save/Scan, `save_*`, `delete_*` and `recompute_*` in Save, `export_*` for the backup.

## Backups

After each Save all tags are written to a dated folder ([ADR 0017](../docs/adr/0017-dated-tag-backups.md)):
`data\<db>\tags_backup\<UTC time>\` with `persons.csv`, `faces.csv`, `detected_in.csv`, `of_person.csv`,
`counters.csv`. A backup identical to the previous one is not written (`backup unchanged`); the last 30 are kept.
These folders are not committed (`.gitignore`). If the backup fails, the Save still stands: a message says so, the status shows
`saved, backup FAILED`, and the next Save tries again.

Restore one with `restore_tags.cypher`, e.g. on the real database (the password is taken from the container's
`NEO4J_AUTH` and never printed):

```powershell
$auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
docker exec photo_project_graph_real sh -c "$auth; cypher-shell -f /scripts/restore_tags.cypher --param `"file_path_root => 'file:///real/tags_backup/20261201T143000Z/'`""
```

A restore only adds and updates; the Photos must already be loaded (the Faces link to them). To get exactly a
backup's state, first delete all Person, Face and Counter nodes (`MATCH (n) WHERE n:Person OR n:Face OR n:Counter
DETACH DELETE n` in Neo4j Browser).

## Privacy

Everything runs on your computer. The terminal shows counts and warnings only, never paths or names. The window
shows paths and names, locally only. Real tag backups (`data/real/tags_backup/`) are never committed and never shared
with an AI assistant.

## Limits (for now)

- Only photos of a **scanned** folder can be tagged; use the Scan button first.
- A Photo with no File (an "orphan", e.g. the old content of a replaced photo) cannot be opened, so its tags cannot
  be edited here ([docs/cleaning-up.md](../docs/cleaning-up.md), "Orphan Photos").
- No autocomplete of known persons yet.
- Two persons cannot be merged (e.g. a typo that became its own person while the right one already exists): fix the
  name in the Photos tab instead, then delete the unused person.
- Look-alike photos (re-saved copies) are not marked; see "Perceptual hashing" in
  [docs/roadmap.md](../docs/roadmap.md).
- Known issues, listed in the roadmap ("things to improve"):
  - Persons tab with no person selected: the fields can be typed in, but Apply does nothing.
  - A new name typed and removed again before Save is still saved as a person with no photo.
  - If the database goes away during Save, the window freezes for about 30 s (the driver retries) before
    "Nothing saved".
