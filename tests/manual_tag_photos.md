# Manual test: `tools/tag_photos.py` window

What [`check_tag_photos.py`](check_tag_photos.py) cannot judge: what you see and click in the window.
Test database only (`neo4j-test`), synthetic fixtures only. Report PASS/FAIL per step; the
fixture names are fake, so sharing what you see is fine.

## Before you start
Run from the project root in PowerShell. The test database must be running, with the test data and
the test tags loaded (README "Testing"):

```powershell
docker compose --profile test up -d neo4j-test
.venv\Scripts\python tests\check_tag_photos.py
```

The script must end with `0 failed`. It also resets the tags to `data/test/tags_fixture/`.

## 1. Open the fixtures

```powershell
.venv\Scripts\python tools\tag_photos.py --folder tests\fixtures --db test --source-ref test:fixtures
```

| # | Do | Expect |
|---|---|---|
| 1.1 | Look at the terminal | `test database: 8 photos; greyed out: 0; 10 persons.` |
| 1.2 | Look at the top and the bottom of the window | Top: full folder path, `Location: fixtures`. Bottom: `8 photos, 7 tagged, 0 greyed out  \|  10 persons, 0 without birth date  \|  test database  \|  no changes` |
| 1.3 | Click each row | The picture shows on the right (also `phone_2024.heic`); the full path(s) under it. `beach_2019.jpg (2)` shows two paths (the copy in `backup\`) |
| 1.4 | Click `city_2021_resaved.jpg` | Persons field empty |

## 2. Tag photos

| # | Do | Expect |
|---|---|---|
| 2.1 | On `city_2021_resaved.jpg`, type `momy FINGER; New Tester` and press Enter | Row shows `Momy finger; New Tester`; the next row is selected; status `unsaved changes` |
| 2.2 | Persons tab | `p0011 New Tester`, Photos `1`; Momy finger Photos `3` |
| 2.3 | Press Ctrl+S | Status `saved, backup <UTC time>`; terminal: `Backup <time>: persons 11, faces 20, ...`; folder `data\test\tags_backup\<time>\` with five CSVs |
| 2.4 | Click Save again without changes | Nothing new in `data\test\tags_backup\` |

## 3. Persons tab

| # | Do | Expect |
|---|---|---|
| 3.1 | Select `p0011 New Tester`; set Birth date `1990-02-30`; Apply. Then clear the date and First name; Apply | First: error "This date does not exist.". Then: error "The first name cannot be empty.". Nothing changed |
| 3.2 | Birth date `1990-01-01`; Apply; Save | Row shows the date; status `saved, backup ...` |
| 3.3 | Full name `dady finger`; Apply | Error: p0001 already has this name; the field keeps `dady finger` |
| 3.4 | Without fixing the name, select `p0001 Dady finger` | Message "Change to p0011 not applied: ... The previous values were put back."; `p0011` still shows `New Tester`; `p0001` is selected; Delete person is greyed out (this person is in photos) |
| 3.5 | Photos tab: remove `New Tester` from `city_2021_resaved.jpg`, press Enter; back to the Persons tab | `p0011` shows Photos `0 ⚠`; selecting it enables Delete person |
| 3.6 | Delete person → Yes; Save | `p0011` gone; status `saved, backup ...` |
| 3.7 | Photos tab: type a new name `Next Tester` on any photo | Persons tab shows `p0012` (not `p0011`: IDs are never reused) |

## 4. Closing

| # | Do | Expect |
|---|---|---|
| 4.1 | With `Next Tester` unsaved, close the window | Asks "Save changes before closing?" |
| 4.2 | Cancel | Window stays open, change still there |
| 4.3 | Close again → No | Window closes; nothing saved (reopen: no `Next Tester`) |

## 5. Two windows at once (conflict)
Open the tool twice with the command of step 1.

| # | Do | Expect |
|---|---|---|
| 5.1 | Window A: type `Person A` on `no_exif.jpg`, Enter. Window B: type `Person B` on `no_exif.jpg`, Enter. Both show the same new ID | |
| 5.2 | Save in A, then Save in B | A: saved. B: "Nothing saved: the graph changed since this folder was opened ..." |
| 5.3 | Close B → No; close A | Both close |

## 6. Greyed-out files
A copy of the fixtures with one changed and one new file, in your temp folder (outside the project):

```powershell
Copy-Item -Recurse tests\fixtures $env:TEMP\fixtures_copy
Add-Content -Path $env:TEMP\fixtures_copy\party_2022.jpg -Value "x"
Copy-Item $env:TEMP\fixtures_copy\no_exif.jpg $env:TEMP\fixtures_copy\new_unscanned.jpg
.venv\Scripts\python tools\tag_photos.py --folder $env:TEMP\fixtures_copy --db test --source-ref test:fixtures
```

| # | Do | Expect |
|---|---|---|
| 6.1 | Look at the rows | `new_unscanned.jpg  (not scanned)` and `party_2022.jpg  (changed)` in grey; status `2 greyed out` |
| 6.2 | Click each grey row | The reason above the path; the Persons field cannot be typed in |
| 6.3 | Close; delete the copy | `Remove-Item -Recurse -Force $env:TEMP\fixtures_copy` |

## 7. Database not running

| # | Do | Expect |
|---|---|---|
| 7.1 | `docker compose --profile test down neo4j-test`, then the command of step 1 | `ERROR: cannot reach the test database. Is it running? Start it with: docker compose --profile test up -d neo4j-test` |
| 7.2 | `docker compose --profile test up -d neo4j-test`, wait ~20 s, open the tool; then run `docker compose --profile test down neo4j-test`; type a name and Save | The window freezes for about 30–35 s (the driver retries), then "Nothing saved ... Saving to the test database failed"; the change stays in the window |
| 7.3 | `docker compose --profile test up -d neo4j-test`, wait ~20 s, Save again | Saved |

## 8. Scan button
A copy of the fixtures in your temp folder, opened as a folder that is in no location yet:

```powershell
Copy-Item -Recurse tests\fixtures $env:TEMP\scan_copy
.venv\Scripts\python tools\tag_photos.py --folder $env:TEMP\scan_copy --db test --source-ref test:scan-manual
```

| # | Do | Expect |
|---|---|---|
| 8.1 | Look at the window | `Location: none (not scanned)`; all 9 rows grey `(location not scanned)`; the reason under the picture points to the Scan button |
| 8.2 | **Scan...** → Location name `fixtures` → Scan; then an empty Location name → Scan | The first field is labelled `Location name (required):`. Red text: the ID `fixtures` is already used; then "Type a name…". The dialog stays open |
| 8.3 | Location name `Manual scan`, type `test copy` → Scan | Progress window: `1/3 Scanning` with files 9 / 9, then `2/3`, `3/3`, elapsed time; the window behind cannot be clicked. Then the result window with a green headline `✔ Scan done, all OK` and the scanner's summary in small black text under it; OK, Enter or Esc closes it. `Location: Manual scan`; 8 taggable rows; status ends with `scanned <HH:MM>, ready to tag`. The terminal shows the same lines, without photo paths |
| 8.4 | **Scan...** again | The dialog only offers "Whole location 'Manual scan'" (the folder is the location's root). Result: green, `9 files (0 read, 9 unchanged)` |
| 8.5 | Type a name on a row (don't save) → **Scan...** | "Save them and scan?": Cancel does nothing; OK saves (status shows a backup), then the dialog opens |
| 8.6 | `docker compose --profile test down neo4j-test` → **Scan...** → Scan; then `docker compose --profile test up -d neo4j-test` | Result window with a red headline `✖ Scan stopped (exit code 2), nothing loaded.` and the start command under it; status ends with `scan failed, nothing loaded` |

Cancel needs a folder large enough to click it in time (3000 files):

```powershell
New-Item -ItemType Directory $env:TEMP\scan_many
1..3000 | ForEach-Object { Copy-Item tests\fixtures\no_exif.jpg "$env:TEMP\scan_many\img_$_.jpg" }
.venv\Scripts\python tools\tag_photos.py --folder $env:TEMP\scan_many --db test --source-ref test:scan-many
```

| # | Do | Expect |
|---|---|---|
| 8.7 | **Scan...** → name `Many` → Scan; watch | The counter and the bar move; the elapsed time counts up |
| 8.8 | While it scans, try to close the tagging window | "Wait until the scan has finished…"; the window stays open |
| 8.9 | **Cancel scan** | Red headline `✖ Scan cancelled, nothing loaded.`; Location still `none (not scanned)`; status ends with `scan cancelled, nothing loaded` |

## 9. Notices (missing files, replaced photos)
In `scan_copy` from section 8, add a photo with unique content:

```powershell
Copy-Item tests\fixtures\beach_2019.jpg $env:TEMP\scan_copy\unique.jpg
Add-Content -Path $env:TEMP\scan_copy\unique.jpg -Value "u"
.venv\Scripts\python tools\tag_photos.py --folder $env:TEMP\scan_copy --db test --source-ref test:scan-manual
```

**Scan...** (whole location) → tag `unique.jpg` with `Dady finger` → Save → close. Then change two photos,
delete one, open again and **Scan...** (whole location):

```powershell
Add-Content -Path $env:TEMP\scan_copy\party_2022.jpg -Value "edited"
Add-Content -Path $env:TEMP\scan_copy\unique.jpg -Value "edited"
Remove-Item $env:TEMP\scan_copy\no_exif.jpg
.venv\Scripts\python tools\tag_photos.py --folder $env:TEMP\scan_copy --db test --source-ref test:scan-manual
```

| # | Do | Expect |
|---|---|---|
| 9.1 | Look at the result window, then the main window | Result: yellow headline `⚠ Scan done, needs attention: see below`, with the scanner's WARNING lines. Yellow bar, two lines: `⚠ 1 file of this location was not found by a scan…` and `⚠ 2 photos need a decision: click each ⚠ row and read the details under the picture.` |
| 9.2 | Look at `party_2022.jpg` and `unique.jpg` | Persons column: only `⚠` (the new content has no names yet; the old photo's names are shown under the picture when you click the row) |
| 9.3 | Click `party_2022.jpg` | Under the picture: the explanation, **Same picture (copy the tags)** (the old content is still in `fixtures`) and **Different picture (keep separate)** |
| 9.4 | **Same picture** → then **Undo** | Names in the row and the entry field, `(same picture, tags copied: not saved yet)` and an Undo button; the bar says `1 photo needs a decision`. After Undo the `⚠` is back, the bar says `2 photos` again and the status ends with `scanned <HH:MM>, ready to tag` (no unsaved changes) |
| 9.5 | `unique.jpg`: the button says **move**; click it; Persons tab | Dady finger's Photos count is unchanged (+1 new photo, −1 old) |
| 9.6 | `party_2022.jpg` → **Different picture** → Save | Both `⚠`, the panel and the bar's decision line are gone; status `saved, backup …` |
| 9.7 | Close and open again | No `⚠` in the rows; the yellow bar is still there, with the missing-files line only |
| 9.8 | `Copy-Item tests\fixtures\no_exif.jpg $env:TEMP\scan_copy\` → **Scan...** (whole location) | Green result; the yellow bar is gone |

## After the test
Sections 8 and 9 add locations to `neo4j-test` and change `data/test/`. Reset the test database to the
committed state (delete everything, restore `data/test`, load, restore the test tags; the password is taken
from the container's `NEO4J_AUTH` and never printed), check it, and remove the copies and the test backups:

```powershell
$auth = 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"'
docker exec photo_project_graph_test sh -c "$auth; echo 'MATCH (n) DETACH DELETE n;' | cypher-shell"
git restore data/test
docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/load.cypher --param `"file_path_root => 'file:///test/'`""
docker exec photo_project_graph_test sh -c "$auth; cypher-shell -f /scripts/restore_tags.cypher --param `"file_path_root => 'file:///test/tags_fixture/'`""
.venv\Scripts\python tests\check_tag_photos.py
Remove-Item -Recurse -Force data\test\tags_backup, $env:TEMP\scan_copy, $env:TEMP\scan_many
```

`check_tag_photos.py` must end with `0 failed`. If you only ran sections 1–7, the last two commands are enough
(`scan_copy` and `scan_many` then don't exist: remove only `data\test\tags_backup`).
