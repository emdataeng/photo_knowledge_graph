# Test fixtures

Synthetic JPGs (and one HEIC) with **fake** EXIF data, drawn by [`../make_fixtures.py`](../make_fixtures.py).
No real photos. Safe to commit.

Regenerate (from the project root):

```powershell
.venv\Scripts\python tests\make_fixtures.py
```

Expected values per file (dates, GPS, sha256, sizes, expected Photo/File counts) are in
[`expected.json`](expected.json), written by the generator. Use it as the reference in unit tests.
Note: `sha256` and `size_bytes` describe the committed images; regenerating with another Pillow
version may change them.

## Test cases

| File | Case | Expected result |
|---|---|---|
| `beach_2019.jpg` | Normal: EXIF date + GPS (N/E, Barcelona) | `datetime_taken` 2019-07-14T10:30:00, lat 41.384, lon 2.174 |
| `mountain_2020.jpg` | Normal: EXIF date + GPS (N/E, Swiss Alps) | Date and GPS filled |
| `city_2021.jpg` | Original of the re-saved copy (Paris) | Date and GPS filled |
| `city_2021_resaved.jpg` | **Re-saved copy**: same picture and EXIF, re-encoded at JPEG quality 70 | Different bytes → different `sha256` → **separate Photo**, same date/GPS as `city_2021.jpg` |
| `party_2022.jpg` | EXIF date present, **no GPS** | `latitude` / `longitude` empty |
| `family_2023.jpg` | GPS **south/west** (Buenos Aires) | `latitude` and `longitude` **negative** (-34.603611, -58.381667) |
| `phone_2024.heic` | **HEIC** (iPhone format), EXIF date + GPS (N/W, London) | Date 2024-04-05T16:20:00, lat 51.500556, lon -0.127778; needs `pillow-heif` ([ADR 0013](../../docs/adr/0013-read-heic-with-pillow-heif.md)) |
| `no_exif.jpg` | **No EXIF** at all | `datetime_taken`, `latitude`, `longitude` empty |
| `backup/beach_2019.jpg` | **Exact duplicate** of `beach_2019.jpg` in a subfolder | Same `sha256` → **same Photo, two Files**; same `file_name`, different `path` / `file_id` |

**Expected totals:** 9 Files, 8 Photos.

## Test tags: `data/test/tags_fixture/`

Persons and Faces for these photos, in the backup format read by `neo4j_scripts/restore_tags.cypher`
([ADR 0016](../../docs/adr/0016-graph-is-source-of-truth-for-tags.md),
[ADR 0017](../../docs/adr/0017-dated-tag-backups.md)). Synthetic names, fake birth dates.

| File | Rows | Content |
|---|---|---|
| `persons.csv` | 10 | `p0001`–`p0010`, all with a birth date |
| `faces.csv` | 18 | `face_id` = SHA-256 of `photo_id/person_id`; `accessories` empty, `person_of_interest` false |
| `detected_in.csv` | 18 | `identified_by_model` = `manual` |
| `of_person.csv` | 18 | `matching_date` = 2026-11-30 (fixed) |
| `counters.csv` | 1 | `person_id,10`: highest `person_id` number ever handed out ([ADR 0018](../../docs/adr/0018-person-id-counter.md)) |

Cases covered: one person in several photos; names typed with different upper/lower case
(`Brother finger` / `brother finger`) that must be one person; a tagged photo without a date
(`no_exif.jpg`: ages must be null); birthdays not yet reached in the photo's year; the re-saved copy
`city_2021_resaved.jpg` is not tagged (person_count 0). Expected values per check, including every
age: [`neo4j_scripts/check_test_restore.cypher`](../../neo4j_scripts/check_test_restore.cypher).

Made once (Step 6D) from the CSVs of the first version of `tools/tag_photos.py`; since then these
files are the test data themselves. Edit them by hand if a test case is added, and update the
expected values in `check_test_restore.cypher`.

## EXIF details

- Date: `DateTimeOriginal` (EXIF format `YYYY:MM:DD HH:MM:SS`, no timezone) → ISO 8601 `YYYY-MM-DDTHH:MM:SS`.
- GPS: degrees/minutes/seconds + `N`/`S`, `E`/`W` reference → decimal degrees (6 decimals), negative for S and W.
- Camera: fake `Make` "FixtureCam", `Model` "FC-1 (synthetic)".
