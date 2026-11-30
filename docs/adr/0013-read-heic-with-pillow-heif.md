# 0013 — Read HEIC/HEIF files with the pillow-heif plugin

- **Status:** Accepted (2026-11-30)

## Context
`scan_photos.py` reads EXIF (date taken, GPS) with Pillow. Pillow cannot open HEIC/HEIF, the
default iPhone photo format (https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html).
These files still got File and Photo rows, but with empty EXIF fields, so they had no date or location
in the graph.

## Decision
Add the `pillow-heif` plugin (https://pypi.org/project/pillow-heif/), pinned in `requirements.txt`
(`pillow-heif==1.9.0`). `scan_photos.py` calls `register_heif_opener()` at import, so `Image.open()`
reads HEIC/HEIF like any other format (https://pillow-heif.readthedocs.io/en/latest/).

The fallback stays: a file that still cannot be decoded keeps its File and Photo rows, gets empty
EXIF fields, and a `NOTE` line in `scan_errors.log`.

## Consequences
- HEIC photos get their date and GPS on the next scan. Existing locations must be re-scanned and
  re-loaded to fill them in; the load uses MERGE, so this is safe.
- The `pillow-heif` wheel bundles libheif (LGPL). Fine for this personal project.
- Upgrades are deliberate: change the pinned version, run `pip install -r requirements.txt`, re-test.
