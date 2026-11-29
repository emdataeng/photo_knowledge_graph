# 0002 — The `.cypher` file is the source of truth; aggregates are recomputed

- **Status:** Accepted (2026-11-28). The file was renamed to `load.cypher` by [0009](0009-scripts-folder-mounted-load-cypher.md).

## Context
The model was drafted in the Neo4j Data Importer, which generated `neo4j_scripts/schema.cypher`
(constraints, node loads, relationship loads). Some properties are aggregates
(`Photo.person_count`, `StorageLocation.file_count`, `photo_count`, `photo_percentage`,
`file_percentage`, `last_updated`). If they were loaded from CSV they could disagree with the graph.

## Decision
- `neo4j_scripts/schema.cypher` defines the model. Model changes are made **in the file and committed**,
  never directly in Neo4j. The importer's original output is the first commit (`ea2d263`), so every
  later change is visible in `git diff`.
- Aggregates are **not** in the CSVs. A final `AGGREGATE recompute` block derives them from the graph
  after every load:
  - `person_count` = Faces `DETECTED_IN` the Photo
  - `file_count` = Files `STORED_ON` the location
  - `photo_count` = distinct Photos with ≥ 1 File on the location
  - `photo_percentage` / `file_percentage` = share of all Photos / Files × 100, rounded to 2 decimals
  - `last_updated` = `datetime()` of the load
- Loads use `MERGE`, so re-running the script is safe.

## Consequences
- Aggregates are always consistent with the graph after a load.
- A Photo stored on two locations counts for both, so `photo_percentage` values can sum to more than 100 %.
- Anyone changing data directly in Neo4j must re-run the recompute block.
