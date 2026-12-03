# tag_photos.py — tag the persons in each photo, and enter their details

A small local window with two tabs:
- **Photos:** record **who appears in each photo**. You see the photo, you type the names.
- **Persons:** one row per person found in the tags; enter first/last name and birth date.

One **Save** writes both `face_tags.csv` and `persons.csv`.
Decisions and reasons: [ADR 0014](../docs/adr/0014-tag-persons-in-a-local-window.md) (tagging),
[ADR 0015](../docs/adr/0015-persons-and-faces-from-manual-tags.md) (persons and faces).

> **Out of date (2026-12-03):** since [ADR 0016](../docs/adr/0016-graph-is-source-of-truth-for-tags.md) the tool
> reads and writes the Neo4j graph, not CSVs, and is started with
> `.venv\Scripts\python tools\tag_photos.py --folder <folder> --db test|real`.
> Only the sections "Scan button" and "Notices" below are current; the rest of this page is rewritten in roadmap
> step 6H.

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
     **Location name** (required) and a **type** (optional,
     e.g. `external drive`). Refused, with the reason shown in red, when:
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

## Run

From the project root:

```powershell
.venv\Scripts\python tools\tag_photos.py --source <folder with photos> --out <folder for face_tags.csv>
```

| Argument | Required | Meaning |
|---|---|---|
| `--source` | yes | Folder with the photos. Searched recursively (subfolders too). |
| `--out` | yes | Folder where `face_tags.csv` and `persons.csv` are read from and saved to. |

Examples:

```powershell
# Test photos (synthetic, safe):
.venv\Scripts\python tools\tag_photos.py --source tests\fixtures --out data\test

# Real photos (run by you only; the tags stay in data\real, never committed):
.venv\Scripts\python tools\tag_photos.py --source <a folder under PHOTO_ROOT> --out data\real
```

Both arguments are required on purpose: the tool never opens a photo folder by default.

## Photos tab

```
Source: D:\Code\photo_project\tests\fixtures          ← full source path, always visible
[ Photos ] [ Persons ]
┌───────────────────────┬────────────────────────┬─────────────────────────────┐
│ Photo                 │ Persons                │                             │
│ beach_2019.jpg (2)    │ Dady finger; Momy ...  │      [ selected photo ]     │
│ city_2021.jpg         │ Dady finger; Brother...│                             │
│ ...                   │                        │                             │
├───────────────────────┴────────────────────────┤  full path(s) of the photo  │
│ Persons (separate with ;): [              ] Save│                             │
└────────────────────────────────────────────────┴─────────────────────────────┘
 8 photos, 7 tagged | 10 persons, 9 without birth date | data\test | saved   ← status line
```

- **One row per unique photo.** Two files with exactly the same content (bytes) are one photo:
  `beach_2019.jpg (2)` = the first file name found, plus the number of copies.
  A re-saved or edited copy has different bytes, so it is a **different photo** and gets its own row
  (e.g. `city_2021.jpg` and `city_2021_resaved.jpg`).
- **Click a row:** the photo appears on the right, with the full path of every copy below it.
- **Type the names** in the field below the table, separated by `;`, e.g. `Ana Test; Bruno Test`.
  **Enter** applies them and moves to the next row. Clicking another row also keeps what you typed.
- **Save** (button or **Ctrl+S**, on either tab) writes `face_tags.csv` and `persons.csv`.
  Closing with unsaved changes asks first.

Name rule: spaces at the start and end are removed, and several spaces in a row become one
(`"  Ana   Test "` → `"Ana Test"`). The same name twice in one photo, ignoring upper/lower case,
is kept once. Names are saved as you typed them.

## Persons tab

```
[ Photos ] [ Persons ]
┌──────┬────────────────┬────────────┬───────────┬────────────┬────────┐
│ ID   │ Full name      │ First name │ Last name │ Birth date │ Photos │
│ p0001│ Dady finger    │ Dady       │ finger    │ 1960-05-01 │ 2      │
│ p0004│ Brother finger │ Brother    │ finger    │            │ 3      │
│ p0006│ Grandpa Finger │ Grandpa    │ Finger    │            │ 0 ⚠    │ ← no longer in any tag
├──────┴────────────────┴────────────┴───────────┴────────────┴────────┤
│ Full name [      ] First name [    ] Last name [    ] Birth date [    ]│
│ [Apply]  [Delete person]  [Save]                                       │
└────────────────────────────────────────────────────────────────────────┘
```

- **Persons appear automatically.** Every name typed in the Photos tab gets a person as soon as it
  is applied; no separate step. Names that differ only in upper/lower case are **one person**
  (`brother finger` = `Brother finger`); the spelling seen first is the full name.
- **`person_id`** = `p0001`, `p0002`, … in the order names are first seen. An ID never changes and is
  never reused, even when the name is edited.
- **Photos** column: in how many photos the person is tagged, counting all of `face_tags.csv`
  (also photos tagged from other folders).
- **Edit:** click a row, change the fields, press **Enter** or **Apply**.
  - *First name* / *Last name* start as the first word / the rest of the full name. Correct them
    when that split is wrong (e.g. "Maria del Carmen López"). *First name* cannot be empty;
    *Last name* can (one-word names like "Momy").
  - *Birth date*: `YYYY-MM-DD` (e.g. `1985-03-02`) or empty if unknown. A wrong format, a date that
    does not exist (`1985-02-30`) or a future date is refused with a message.
  - *Full name*: renaming a person **renames them in every tag**, in all photos, so a typo is fixed
    in one place. If first/last name were still the automatic split, they follow the new name; if
    you corrected them by hand, they are kept. A rename to a name another person already has
    (ignoring case) is refused: merging two persons is not supported yet.
  - *Selecting another person* applies a pending edit first. If that edit is refused, a message says
    so, the previous values are put back, and the clicked person is selected. **Save** and closing
    the window do not drop a refused edit: they stop with the error so you can fix it.
- **Delete person:** only possible when the person is in no tag (`0 ⚠`), e.g. after fixing a name
  in the Photos tab. Never automatic, because the birth date may be the only copy.

## What it writes: `face_tags.csv`

```csv
photo_id,file_name,person_names
71b6a6…,beach_2019.jpg,Dady finger; Momy finger; baby finger
6dddc5…,city_2021.jpg,Dady finger; Brother finger
```

| Column | Meaning |
|---|---|
| `photo_id` | SHA-256 of the photo's content: the same ID the photo has in the graph. |
| `file_name` | First file name found, only to help you recognise the row. |
| `person_names` | The names you typed, separated by `; `. |

- Only photos with at least one name are saved. Clearing all names of a photo removes its row.
- Rows for photos that are **not** in `--source` (tagged earlier from another folder) are kept.
  So one `face_tags.csv` collects the tags of all your storage locations.
- The tag belongs to the photo's **content**, not to a file: it applies to every copy, in every
  folder, and stays valid if a file is moved or renamed.
- The scanner (`scan_photos.py`) never touches this file.

## What it writes: `persons.csv`

```csv
person_id,fullname,first_name,last_name,birth_date
p0001,Dady finger,Dady,finger,1960-05-01
p0002,Momy finger,Momy,finger,
```

| Column | Meaning |
|---|---|
| `person_id` | `p` + 4 digits, assigned once, never changed or reused. |
| `fullname` | The name as tagged: the link between `face_tags.csv` and this file (ignoring case). |
| `first_name`, `last_name` | Pre-filled from `fullname`, editable. |
| `birth_date` | `YYYY-MM-DD`, or empty when unknown. |

- The scanner only creates this file empty (header only) when it is missing, and never overwrites it.
  An empty file from an older scan (without the `fullname` column) is accepted and rewritten with
  the new columns on Save.
- On start the file is checked: repeated or malformed `person_id`, repeated `fullname` or a wrong
  date stops the tool with the line number.

## How the tags reach the graph: the form and the filing system

`face_tags.csv` is a **form, written for you**: one line per photo, people written as names.

```
beach_2019.jpg → Dady finger; Momy finger; baby finger
```

Neo4j does not store "a photo with a list of names". It stores separate things and the links between
them. One **Face** per person per photo, linked to the Photo and to the Person:

```
(Dady finger)  ←── Face 1 ──→ (beach photo)
(Momy finger)  ←── Face 2 ──→ (beach photo)
(baby finger)  ←── Face 3 ──→ (beach photo)
```

That **filing system, written for Neo4j**, is three CSVs that `neo4j_scripts/load.cypher` reads:

| File | One line per | Says |
|---|---|---|
| `faces.csv` | Face | this Face exists |
| `detected_in.csv` | Face | this Face is in this Photo |
| `of_person.csv` | Face | this Face is this Person (`person_id` from `persons.csv`) |

A conversion script (**not built yet**, roadmap Step 6) copies the form into the filing system.
While copying it **checks your work**: a name that matches no person in `persons.csv` (e.g. a typo,
`Grama fingr`) stops it with the row number, instead of loading a mistake into the graph.
Names are matched ignoring upper/lower case (`brother finger` = `Brother finger`).

Why two kinds of files instead of one:
- Shaped for Neo4j, you would type 3 lines with IDs just for the beach photo: slow and error-prone.
- Shaped for you, Neo4j would have to unpack it itself, and would silently skip mistakes.

**You only edit `face_tags.csv` and `persons.csv`** (through this window). The other three are
generated; never edit them.

## Privacy

Everything runs on your computer. The terminal shows counts only, never paths or names.
Real tags and persons (`data/real/face_tags.csv`, `data/real/persons.csv`) are never committed and
never shared with an AI assistant.

## Limits (for now)

- Every start reads and hashes all files under `--source`: instant for a few files, slow for a large
  library. A cache can be added later.
- Removing a name here removes it from `face_tags.csv`, but faces already loaded stay in the graph
  (the load only adds).
- No autocomplete of known persons yet.
- Two persons cannot be merged (e.g. a typo that became its own person while the right one already
  exists): fix the name in the Photos tab instead, then delete the unused person.
- The Persons tab needs `--source` too (the tool always starts from a photo folder).
- Look-alike photos (re-saved copies) are not marked; see "Perceptual hashing" in
  [docs/roadmap.md](../docs/roadmap.md).
