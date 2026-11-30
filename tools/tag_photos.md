# tag_photos.py — tag the persons in each photo

A small local window to record **who appears in each photo**. You see the photo, you type the names.
Decision and reasons: [ADR 0014](../docs/adr/0014-tag-persons-in-a-local-window.md).

## Run

From the project root:

```powershell
.venv\Scripts\python tools\tag_photos.py --source <folder with photos> --out <folder for face_tags.csv>
```

| Argument | Required | Meaning |
|---|---|---|
| `--source` | yes | Folder with the photos. Searched recursively (subfolders too). |
| `--out` | yes | Folder where `face_tags.csv` is read from and saved to. |

Examples:

```powershell
# Test photos (synthetic, safe):
.venv\Scripts\python tools\tag_photos.py --source tests\fixtures --out data\test

# Real photos (run by you only; the tags stay in data\real, never committed):
.venv\Scripts\python tools\tag_photos.py --source <a folder under PHOTO_ROOT> --out data\real
```

Both arguments are required on purpose: the tool never opens a photo folder by default.

## The window

```
Source: D:\Code\photo_project\tests\fixtures          ← full source path, always visible
┌───────────────────────┬────────────────────────┬─────────────────────────────┐
│ Photo                 │ Persons                │                             │
│ beach_2019.jpg (2)    │ Dady finger; Momy ...  │      [ selected photo ]     │
│ city_2021.jpg         │ Dady finger; Brother...│                             │
│ ...                   │                        │                             │
├───────────────────────┴────────────────────────┤  full path(s) of the photo  │
│ Persons (separate with ;): [              ] Save│                             │
└────────────────────────────────────────────────┴─────────────────────────────┘
 8 photos, 7 tagged | data\test\face_tags.csv | saved          ← status line
```

- **One row per unique photo.** Two files with exactly the same content (bytes) are one photo:
  `beach_2019.jpg (2)` = the first file name found, plus the number of copies.
  A re-saved or edited copy has different bytes, so it is a **different photo** and gets its own row
  (e.g. `city_2021.jpg` and `city_2021_resaved.jpg`).
- **Click a row:** the photo appears on the right, with the full path of every copy below it.
- **Type the names** in the field below the table, separated by `;`, e.g. `Ana Test; Bruno Test`.
  **Enter** applies them and moves to the next row. Clicking another row also keeps what you typed.
- **Save** (button or **Ctrl+S**) writes `face_tags.csv`. Closing with unsaved changes asks first.

Name rule: spaces at the start and end are removed, and several spaces in a row become one
(`"  Ana   Test "` → `"Ana Test"`). The same name twice in one photo, ignoring upper/lower case,
is kept once. Names are saved as you typed them.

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

**You only edit `face_tags.csv`** (through this window). The other three are generated; never edit them.

## Privacy

Everything runs on your computer. The terminal shows counts only, never paths or names.
Real tags (`data/real/face_tags.csv`) are never committed and never shared with an AI assistant.

## Limits (for now)

- Every start reads and hashes all files under `--source`: instant for a few files, slow for a large
  library. A cache can be added later.
- Removing a name here removes it from `face_tags.csv`, but faces already loaded stay in the graph
  (the load only adds).
- No autocomplete of known persons yet.
- Look-alike photos (re-saved copies) are not marked; see "Perceptual hashing" in
  [docs/roadmap.md](../docs/roadmap.md).
