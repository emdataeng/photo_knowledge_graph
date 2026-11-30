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

## EXIF details

- Date: `DateTimeOriginal` (EXIF format `YYYY:MM:DD HH:MM:SS`, no timezone) → ISO 8601 `YYYY-MM-DDTHH:MM:SS`.
- GPS: degrees/minutes/seconds + `N`/`S`, `E`/`W` reference → decimal degrees (6 decimals), negative for S and W.
- Camera: fake `Make` "FixtureCam", `Model` "FC-1 (synthetic)".
