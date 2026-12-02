# 0020 — The scanner reads locations from the graph; scan facts on the StorageLocation; registry removed

- **Status:** Accepted (2026-12-02). Replaces the registry of [0012](0012-scan-id-manifest-and-verify.md) §5,
  the comparison source of [0010](0010-storage-location-source-ref.md), the registry column of
  [0019](0019-scoped-scan.md) §4, and the "missing" rule of 0012 §4 / 0019.

## Context
The graph is the source of truth for **everything**, not only tags (the user's vision, extending
[0016](0016-graph-is-source-of-truth-for-tags.md)). `locations_registry.csv` duplicated what the
StorageLocation nodes already hold (`storage_id`, name, `source_ref`) and could disagree with them:
after wiping a database, after deleting the file, or when a scan was never loaded.

## Decision
1. **`scan_photos.py --db test|real`** (required for a scan, not for `--verify`): before writing
   anything, the scanner reads all StorageLocation nodes of that database
   (`neo4j_scripts/scan_photos/read_locations.cypher`) and gives the two warnings of 0010 against them.
   If the database cannot be reached, it stops and writes nothing. The database must be running to scan;
   it is needed for the load right after anyway.
2. **Connection code shared:** `graph_db.py` (project root) with `connect`, `run_read` and the database
   ports, used by the scanner and `tools/tag_photos.py`.
3. **`locations_registry.csv` removed.** The scanner no longer reads or writes it.
4. **Scan facts on the StorageLocation**, from two new columns of `storage_locations.csv`
   (`scan_scope`, `scan_date`), set by `load.cypher`:

   | Property | Type | Set |
   |---|---|---|
   | `first_scan_id` | string | once (`coalesce`, so also on locations loaded before this ADR) |
   | `last_scan_id` | string | every load |
   | `last_scan_scope` | string, `.` = whole location | every load |
   | `last_scan_date` | datetime | every load |
   | `last_full_scan_id` | string | only by a scan of the whole location (scope `.`) |

   A `scan_id` starts with its UTC time, so scan ids also sort in time order.
5. **No scan history.** A list of scans per location is not kept: node properties cannot hold maps
   (https://neo4j.com/docs/cypher-manual/current/values-and-types/property-structural-constructed/),
   and it is not needed, because of 6.
6. **"Missing from disk" rule (to be built later):** a scan knows its scope and the files it found.
   A File of the location whose `path` is inside the scope (scope `.`, or `path STARTS WITH scope + '/'`)
   and whose `STORED_ON.last_scan_id` is not this scan's id was not found: it is missing. Decided by
   one scan alone, no history. What to do with missing Files (mark, review, delete) is designed later.

## Consequences
- Scanning needs Neo4j running and the `neo4j` driver (already in `requirements.txt`).
- `first_scan_id` of a location loaded before this ADR is the first scan loaded after it.
- An old `locations_registry.csv` in an output folder is no longer used and can be deleted.
- Scans made with an older scanner fail `--verify` (`storage_locations.csv: unexpected columns`):
  re-scan.
- Next (roadmap): an incremental scan that only hashes new or changed files, comparing with the
  Files of the scope read from the graph.
