# 0021 — Incremental scan; missing Files marked; new content linked with `REPLACES`

- **Status:** Accepted (2026-12-02). Builds on [0020](0020-scanner-reads-locations-from-graph.md) §6.

## Context
Every scan read every byte of every photo to compute its SHA-256 (`photo_id`). That is the slow part of
a scan; listing a folder (names, sizes, times) is fast. Also, two situations were not recorded anywhere
but in `scan_errors.log`, which the next scan overwrites:
- a File of the location is **no longer on disk** (moved, renamed, deleted, drive not connected);
- a file kept its path but got **new content** (rotated, edited, or a different picture with the same
  name). The File (same place, same `file_id`) then belongs to a new Photo (new bytes, new `photo_id`),
  and the load added a second `FILE_OF` without removing the first.

The graph is the source of truth for everything, so both must be recorded in the graph, and decided by
the user, never automatically (whether the tags should follow cannot be known from the bytes).

## Decision
1. **`File.modified`**: the file's last modification time (`os.stat().st_mtime_ns`,
   https://docs.python.org/3/library/os.html#os.stat_result.st_mtime_ns), stored as a UTC `datetime`
   to the microsecond. New column `modified` in `files.csv`.
2. **Incremental scan:** at start, the scanner reads the Files of the location inside the scope
   (`neo4j_scripts/scan_photos/read_files.cypher`, one query). A file with the same path, size and
   `modified` as in the graph is **unchanged**: not read; its `sha256` comes from the graph; it still gets
   rows in `files.csv`, `file_of.csv`, `stored_on.csv` (so `last_scan_id` is updated) but none in
   `photos.csv`. All other files are read as before. Files without `modified` (loaded before this ADR) count
   as changed, so the first scan after it reads everything once.
3. **`--full`** reads every file, for an edit that kept size and time.
4. **New content:** a file that was read and whose hash differs from its File's `sha256` in the graph.
   `load.cypher` (from the graph itself, not from the scanner's log), before loading `FILE_OF`:
   creates `(new:Photo)-[:REPLACES {file_id, scan_id}]->(old:Photo)` and deletes the File's old `FILE_OF`.
   A File always has exactly one `FILE_OF`. The **old Photo is kept** with its tags, even with no File left.
5. **Missing:** a File of the location inside the scan's scope that the scan did not see (also a file that
   could not be read). `load.cypher` sets `STORED_ON.missing_since_scan_id` = the scan's id, keeps an
   existing value (it names the **first** scan that missed it), and removes it when a later scan sees the
   file again. Nothing is deleted.
6. **Warnings** (terminal: counts only; paths in `scan_errors.log`) point to the clean-up doc:
   ```
   WARNING: 1 file has new content; its old photo is kept and linked with REPLACES.
            A clean-up is recommended: see docs/cleaning-up.md, section "Photos with new content".
   WARNING: 1 file was not found; it will be marked missing in the graph when loaded.
            A clean-up is recommended: see docs/cleaning-up.md, section "Missing files".
   ```
7. **`docs/cleaning-up.md`** explains each situation, how to find it (read-only queries) and the options
   (queries that change data are marked and tested on `neo4j-test`). Later features add their sections.
8. **Driver notifications:** `graph_db.py` switches off the `UNRECOGNIZED` notifications ("property key /
   relationship type does not exist"). They appear when a query names e.g. `modified` or `REPLACES` before
   any node has one, and Neo4j says of them "If you plan to create that property key in the future, no change
   is needed" (https://neo4j.com/docs/status-codes/current/notifications/all-notifications/). Filter option:
   https://neo4j.com/docs/python-manual/current/result-summary/ ("Filter notifications"). Other notifications
   still come through; Neo4j Browser and cypher-shell are not affected.

## Consequences
- A re-scan of an unchanged library only lists folders and reads the graph.
- An edit that keeps both size and modification time is only found with `--full`.
- `photos.csv` only holds Photos of files that were read; the summary line counts all Photos found.
- Moving tags from an old to a new Photo cannot be a plain query: `face_id` is computed from `photo_id`
  ([0015](0015-persons-and-faces-from-manual-tags.md)). For now: re-tag in the tagging window; step 6G
  adds a warning and "move the tags?" there.
- `StorageLocation.file_count` still counts missing Files until they are deleted (clean-up).
