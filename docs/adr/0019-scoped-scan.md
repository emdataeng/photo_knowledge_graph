# 0019 — Scoped scan: `--scope`, recorded in manifest and registry, no scan history in the graph yet

- **Status:** Accepted (2026-12-02). Details of the scoped scan decided in
  [0016](0016-graph-is-source-of-truth-for-tags.md) §4.

## Context
The Scan button of `tools/tag_photos.py` (0016) can scan **only the folder on screen** instead of the
whole storage location. The scanner needs an option for that. File IDs must not change: `file_id`
comes from `storage_id` + the path relative to the location root (0006, 0011), so a scoped scan must
still compute paths from the location root.

A scoped scan also affects the later "files removed from disk" check (0012 §4). Example, location with
8 files at the top and 1 in `backup/`:

| Scan | Scope | `STORED_ON.last_scan_id` afterwards |
|---|---|---|
| S1 | whole location | all 9: S1 |
| S2 | `backup` | `backup/...`: S2; the 8 at the top: still S1 |

The rule "older than the location's latest scan = not found" would wrongly call the 8 top files
missing after S2: S2 never looked at them. The correct rule is "a scan **whose scope covers the file**
ran after its `last_scan_id`", and that needs the list of past scans with their scopes. The manifest
holds only the latest scan, and the registry only the latest scope per location.

## Decision
1. **Option `--scope <folder>`** in `scan_photos.py`. `--source` stays the location root; `--scope`
   is a folder path (absolute or relative to the current folder) that must be `--source` or inside it.
   Only that folder (with subfolders) is walked. `File.path` stays relative to `--source`, so a file
   gets the same `file_id` in a scoped scan as in a whole scan.
2. Both paths are resolved before comparing (real upper/lower case, `..` removed, links followed:
   https://docs.python.org/3/library/pathlib.html#pathlib.Path.resolve), so a scope typed with
   other capitals works and `tests\fixtures\..` is refused. The scope is then the relative path
   (`PurePath.relative_to`: https://docs.python.org/3/library/pathlib.html#pathlib.PurePath.relative_to).
   A scope that is not a folder or not inside `--source` stops the scan before anything is written.
3. **Scope value:** `"."` = whole location (no `--scope`, or `--scope` = `--source`); otherwise the
   folder relative to `--source` with `/`, e.g. `backup` or `2021/summer`.
4. **Recorded** in `scan_manifest.json` (`"scope"`) and in `locations_registry.csv` (new column
   `last_scope`). Older manifests without `scope` and registry rows without `last_scope` are read as `"."`.
   `--verify` checks that the scope is `"."` or a clean relative path.
5. **Privacy:** the terminal shows only "whole location" or "one folder", never the scope path. The
   path is in the manifest, registry and `scan_errors.log`, which already hold relative paths.
6. **No scan history in the graph for now** (option A). The scan-owned CSVs and `load.cypher` are
   unchanged; a scoped scan's CSVs just hold fewer rows. When the "files removed from disk" check is
   designed, it also designs how past scans are stored (e.g. a `Scan` node with `scan_id`, `scope`,
   linked to its StorageLocation).

## Consequences
- A scoped scan updates `last_scan_id` only for files inside the scope. Until the removed-files check
  exists, nothing reads `last_scan_id` to decide anything, so this is harmless.
- Scope history before that check exists is lost. Little is lost: after a **whole** scan, any File of
  the location not seen by it is missing, without needing any history. So the check can start with one
  whole scan per location and record history from then on.
- The tool's Scan button (roadmap 6G) passes the location root as `--source` and the folder on screen
  as `--scope`.
