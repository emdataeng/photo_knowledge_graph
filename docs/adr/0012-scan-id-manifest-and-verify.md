# 0012 — Every scan has a `scan_id`; manifest, verify and registry

- **Status:** Accepted (2026-11-29)

## Context
A scan writes 5 separate CSVs (files, photos, storage_locations, file_of, stored_on). Nothing proved
they came from the same run: a crash halfway could leave a new `files.csv` next to an old
`file_of.csv`, and the load would mix them silently. Also, each scan rewrites these CSVs, so with
several locations in one `--out` folder only the last scan is in them, and the `source_ref` check
([0010](0010-storage-location-source-ref.md)) needs to know about all locations ever scanned.

## Decision
1. **`scan_id`** per run: UTC time + 4 random hex characters, e.g. `20261129T143000Z-3f9a`.
   It is a column in **every row** of the 5 scan-owned CSVs. The 13 hand-made CSVs don't have it.
2. **Safe write order:** all files are written to `<out>/.tmp/` first, then moved into place with
   `os.replace` (https://docs.python.org/3/library/os.html#os.replace). `scan_manifest.json` is
   written **last** and marks the run as complete. It holds the scan_id, storage_id, times, and
   row count + SHA-256 of each scan-owned CSV.
3. **Verify before loading:** `scan_photos.py --verify --out <folder>` checks that the manifest
   exists, that each CSV's row count, SHA-256 and `scan_id` match it, and that all 18 CSVs the
   load reads exist. It prints only file names and counts. A Cypher-side check in `load.cypher`
   may be added later if a clean way to stop a cypher-shell script is found.
4. **Graph:** `STORED_ON.last_scan_id` = the scan that last saw this File on this location.
   After a new scan of a location, Files whose `last_scan_id` is older were not found on disk
   (basis for "handle files removed from disk", see roadmap).
5. **Registry:** `<out>/locations_registry.csv` (storage_id, storage_location_name, source_ref,
   first_scan_id, last_scan_id) keeps every location ever scanned into that folder. It is updated,
   never wiped, and is what the `source_ref` check compares against.
6. **Routine:** scan → verify → load, **once per location**. The load only adds (MERGE), so
   loading after each location's scan builds up the full graph.

## Consequences
- **Re-scanning changes the committed test CSVs even when nothing changed.** `last_date_verified`,
  `scan_id` and the manifest get new values on every run, and `date_time_created` differs after a
  fresh git checkout (the fixtures get a new creation date). This is expected, not a bug. Rule:
  only re-scan and commit `data/test/` when the scanner itself changed; undo a scan made only
  for testing with `git restore data/test`.
- A crashed scan leaves the previous complete run in place (plus a `.tmp/` folder that the next
  scan removes).
