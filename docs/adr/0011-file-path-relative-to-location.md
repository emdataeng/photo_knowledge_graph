# 0011 — `File.path` is relative to the scanned folder

- **Status:** Accepted (2026-11-29)

## Context
`File.path` was planned as the file's full absolute path. Two problems:
- The committed test CSVs would contain the developer's local folder
  (e.g. `D:\Code\photo_project\tests\fixtures\...`) in a public repository.
- For external drives the drive letter can change (see [0006](0006-file-id-from-storage-and-relative-path.md)),
  so a stored absolute path goes stale.

## Decision
- `File.path` = path **relative to `--source`**, with forward slashes, e.g. `backup/beach_2019.jpg`.
- Where the scanned folder itself is comes from the File's StorageLocation:
  `StorageLocation.source_ref` (`vol:<serial>:<folder>`, [0010](0010-storage-location-source-ref.md)).
- `scan_photos.py` never writes absolute paths to the CSVs; its log (`scan_errors.log`) also uses
  relative paths.

## Consequences
- Full location of a File = the location's folder + `File.path`. On a different drive letter
  the user adds the current letter.
- `file_id` is the SHA-256 of `storage_id + "/" + File.path`, so the two always agree.
