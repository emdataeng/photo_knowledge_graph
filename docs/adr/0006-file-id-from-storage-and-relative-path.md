# 0006 — `file_id` from storage_id + relative path

- **Status:** **Proposed** (open question, to decide before writing `scan_photos.py`)

## Context
[0001](0001-photo-vs-file-and-ids.md) defines `file_id` = hash of the file's full path.
Windows can give an external drive a different letter each time it is plugged in (E: today, F: tomorrow).
With the full path, every file on that drive would get a new `file_id` and appear twice in the graph.
Also, full paths of the test fixtures (e.g. `D:\Code\photo_project\tests\fixtures\...`) would end up
in the committed test CSVs.

## Options
- **(a)** Keep `file_id` = SHA-256 of the full absolute path.
- **(b)** `file_id` = SHA-256 of `storage_id + "/" + path relative to --source` (forward slashes).
  `File.path` still stores the full path for display.

## Recommendation
(b): IDs stay stable when a drive letter or mount point changes, as long as the same
`--location-name` is used.

## Consequences (if b)
- Scanning the same folder under two different location names creates two sets of Files.
- Moving files *within* a location changes their `file_id` (same as with option a).
