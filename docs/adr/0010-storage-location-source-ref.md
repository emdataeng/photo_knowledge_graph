# 0010 — `StorageLocation.source_ref` as a safety check on the location name

- **Status:** Accepted (2026-11-29). Extends [0004](0004-storage-location-is-one-scan-source.md).

## Context
`storage_id` is a slug of the user-chosen `--location-name` ([0004](0004-storage-location-is-one-scan-source.md)),
and `file_id` depends on it ([0006](0006-file-id-from-storage-and-relative-path.md)).
A typo or a different name for the same drive silently creates a second set of Files.

Device identifiers considered as an alternative ID:
- **Volume serial number**: set at format time; readable from Python without extra libraries
  (https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getvolumeinformationw).
  Changes on reformat; a sector clone duplicates it; network/cloud folders have no reliable one.
- **Volume GUID**: assigned per computer, so the same drive differs between PCs
  (https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-volume).
- **Disk hardware serial**: often hidden or faked by USB enclosures; needs WMI.

All of them identify a **drive**, not a scanned **folder** (`D:\Photos` and `D:\Backup` share one).

## Decision
- The location name stays the ID. A new property `StorageLocation.source_ref` records where the
  source physically is, as `<kind>:<device id>:<folder>` (folder relative to the device root,
  forward slashes, no drive letter):
  - local / external drive (now): `vol:<volume serial>:<folder>`, e.g. `vol:1A2B-3C4D:/Photos`
  - cloud sources (later): their own stable ID, e.g. `onedrive:<drive id>:/Pictures` — only a new
    prefix, no model change.
- `scan_photos.py` compares it with the previous scan's `storage_locations.csv` in the same `--out`
  folder and **warns** (does not stop) when:
  - the same location name has a different `source_ref` ("is this really the same drive?"), or
  - a known `source_ref` appears under a new name ("scanned before as '<name>'").
- `--source-ref` can override the detected value. Test scans use `--source-ref test:fixtures` so the
  developer's own drive serial is not written to the committed `data/test/` CSVs.

## Consequences
- `storage_locations.csv` gets a `source_ref` column and `load.cypher` sets the property.
- Reformatting a drive triggers a warning on the next scan; it is harmless and can be ignored.
- Two folders on the same drive (`D:\Photos`, `D:\Backup`) get different `source_ref` values, so
  they don't trigger the "new name" warning.
