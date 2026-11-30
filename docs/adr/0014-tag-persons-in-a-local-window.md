# 0014 — Tag persons in photos with a local window; tags keyed by photo_id

- **Status:** Accepted (2026-11-30)

## Context
Step 6 needs a way to record who appears in each photo, so that Faces (`DETECTED_IN` a Photo,
`OF_PERSON` a Person) can be loaded. Tagging means *looking* at each picture. Editing a CSV by hand
does not work well: a `photo_id` (SHA-256) says nothing about which picture it is, and finding the file
from a path in a spreadsheet is slow.

## Decision
A small local window, `tools/tag_photos.py` (Tkinter, part of the Python standard library:
https://docs.python.org/3/library/tkinter.html; images via Pillow
https://pillow.readthedocs.io/en/stable/reference/ImageTk.html):

```powershell
.venv\Scripts\python tools\tag_photos.py --source <folder with photos> --out <folder for face_tags.csv>
```

- `--source` and `--out` are **required**, so the real photo folder is never opened by default.
  The full source path is visible at the top of the window at all times.
- **One row per unique photo** = unique content: SHA-256 computed with the scanner's own function,
  so it equals `photo_id` in the graph (ADR 0001). Exact duplicates are one row, shown as the first
  file name found plus the number of copies, e.g. `beach_2019.jpg (2)`.
- Clicking a row shows the photo (rotated per EXIF) and the full paths of its copies.
- Persons are typed as **names**, separated by `;`. Name rule: leading/trailing spaces removed, runs of
  spaces become one space (`"Ana   Test"` → `"Ana Test"`); within one photo, names equal ignoring case
  are kept once. Names are stored as typed.
- **Save** writes `<out>/face_tags.csv` with columns `photo_id,file_name,person_names`
  (e.g. `71b6a6…,beach_2019.jpg,Ana Test; Bruno Test`), via a temporary file and a replace.
  - Rows for photos not in `--source` (tagged from another folder) are kept, so one file collects
    the tags of all storage locations.
  - A photo whose names are cleared is removed from the file.
  - `face_tags.csv` is hand-made data: the scanner never touches it.
- The tag is attached to the **Photo** (content), not to a File, so it applies to every copy in every
  location, and stays valid when a file is moved or renamed.
- Privacy (ADR 0003): everything runs locally; the terminal shows counts only. The real
  `face_tags.csv` lives in `data/real/` and is never committed or read by the AI assistant.

## Consequences
- Still to build (Step 6): turn names into `person_id`s, check them against `persons.csv`, and write
  `faces.csv`, `detected_in.csv` and `of_person.csv`. Until then the names are not in the graph.
- Names are the identity for now: `"ana test"` in one photo and `"Ana Test"` in another are only
  matched (ignoring case) at that later step. An autocomplete list of known persons is a later idea.
- Every start hashes all files under `--source`: instant for the fixtures, slow for a large library
  (it reads every byte). A cache can be added later.
- Re-saved copies (different bytes) are different Photos and are tagged separately; see "Perceptual
  hashing" in `docs/roadmap.md`.
- Removing a name from a photo removes it from `face_tags.csv`, but the load only adds (MERGE), so a
  Face already loaded stays in the graph; same open problem as files removed from disk.
- The window is a first, rudimentary base for a future interface to add or change persons in photos.
