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

## After the test
Reset the test tags and remove the test backups:

```powershell
.venv\Scripts\python tests\check_tag_photos.py
Remove-Item -Recurse -Force data\test\tags_backup
```
