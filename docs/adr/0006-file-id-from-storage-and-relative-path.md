# 0006 — `file_id` from storage_id + relative path

- **Status:** Accepted (2026-11-29). Refines the `file_id` formula of [0001](0001-photo-vs-file-and-ids.md).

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

Device identifiers (volume serial, volume GUID, disk serial) were also considered as the base of the
ID and rejected: they identify a drive, not a scanned folder, and are missing or unstable for some
sources. They are used as a safety check instead, see [0010](0010-storage-location-source-ref.md).

## Decision
Option (b). Example: `--location-name "Backup Drive"`, file `E:\Photos\2019\beach.jpg`,
`--source E:\Photos` → `file_id` = SHA-256 of `backup-drive/2019/beach.jpg`.

## Consequences
- IDs stay stable when a drive letter or mount point changes, as long as the same
  `--location-name` is used.
- Scanning the same folder under two different location names creates two sets of Files
  ([0010](0010-storage-location-source-ref.md) warns about this).
- Moving files *within* a location changes their `file_id` (same as with option a).
