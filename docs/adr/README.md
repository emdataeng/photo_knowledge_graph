# Architecture Decision Records

Each file records one decision: the context, what was decided, and the consequences.
Format: Michael Nygard's ADR template (https://adr.github.io/).

Status values: **Proposed** (open, waiting for a decision) · **Accepted** · **Superseded by NNNN**.
ADRs are not edited after acceptance; a change of mind gets a new ADR that supersedes the old one.

| # | Decision | Status |
|---|---|---|
| [0001](0001-photo-vs-file-and-ids.md) | Photo vs File, and how IDs are built | Accepted (file_id detail: see 0006) |
| [0002](0002-cypher-schema-is-source-of-truth.md) | The `.cypher` file is the source of truth; aggregates are recomputed | Accepted |
| [0003](0003-privacy-boundary.md) | Real photo metadata never leaves the machine | Accepted |
| [0004](0004-storage-location-is-one-scan-source.md) | A StorageLocation = one scanned source folder | Accepted |
| [0005](0005-separate-test-database.md) | Test data goes into a separate Neo4j container | Accepted |
| [0006](0006-file-id-from-storage-and-relative-path.md) | `file_id` from storage_id + relative path | **Proposed** |
| [0007](0007-file-path-root-set-at-run-time.md) | `file_path_root` is set at run time, not in the script | **Proposed** |
| [0008](0008-pin-neo4j-image-version.md) | Pin the Neo4j Docker image version | Accepted |
