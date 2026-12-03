# Architecture Decision Records

Each file records one decision: the context, what was decided, and the consequences.
Format: Michael Nygard's ADR template (https://adr.github.io/).

Status values: **Proposed** (open, waiting for a decision) · **Accepted** · **Superseded by NNNN**.
ADRs are not edited after acceptance; a change of mind gets a new ADR that supersedes the old one.

| # | Decision | Status |
|---|---|---|
| [0001](0001-photo-vs-file-and-ids.md) | Photo vs File, and how IDs are built | Accepted (file_id refined by 0006) |
| [0002](0002-cypher-schema-is-source-of-truth.md) | The `.cypher` file is the source of truth; aggregates are recomputed | Accepted (file renamed: see 0009) |
| [0003](0003-privacy-boundary.md) | Real photo metadata never leaves the machine | Accepted |
| [0004](0004-storage-location-is-one-scan-source.md) | A StorageLocation = one scanned source folder | Accepted (extended by 0010) |
| [0005](0005-separate-test-database.md) | Test data goes into a separate Neo4j container | Accepted |
| [0006](0006-file-id-from-storage-and-relative-path.md) | `file_id` from storage_id + relative path | Accepted |
| [0007](0007-file-path-root-set-at-run-time.md) | `file_path_root` is set at run time, not in the script | Accepted |
| [0008](0008-pin-neo4j-image-version.md) | Pin the Neo4j Docker image version | Accepted |
| [0009](0009-scripts-folder-mounted-load-cypher.md) | Scripts folder mounted read-only; `schema.cypher` → `load.cypher` | Accepted |
| [0010](0010-storage-location-source-ref.md) | `StorageLocation.source_ref` as a safety check on the location name | Accepted (compared with the graph since 0020) |
| [0011](0011-file-path-relative-to-location.md) | `File.path` is relative to the scanned folder | Accepted |
| [0012](0012-scan-id-manifest-and-verify.md) | Every scan has a `scan_id`; manifest, verify and registry | Accepted (registry and "missing" rule replaced by 0020) |
| [0013](0013-read-heic-with-pillow-heif.md) | Read HEIC/HEIF files with the pillow-heif plugin | Accepted |
| [0014](0014-tag-persons-in-a-local-window.md) | Tag persons in a local window; tags keyed by `photo_id` | Accepted (storage of tags replaced by 0016) |
| [0015](0015-persons-and-faces-from-manual-tags.md) | Persons (`fullname`, sequential `person_id`) and Faces from manual tags | Accepted (CSV storage and conversion replaced by 0016) |
| [0016](0016-graph-is-source-of-truth-for-tags.md) | The graph is the source of truth for tags and persons; the tool works on scanned folders | Accepted (backups changed by 0017) |
| [0017](0017-dated-tag-backups.md) | Dated tag backups, keep the last 30 | Accepted (test folder `tags_seed/` named `tags_fixture/`, roadmap 6D; fifth file `counters.csv` added by 0018) |
| [0018](0018-person-id-counter.md) | A counter node so a `person_id` is never reused | Accepted |
| [0019](0019-scoped-scan.md) | Scoped scan: `--scope`, recorded in manifest and registry, no scan history in the graph yet | Accepted (registry column and "missing" rule replaced by 0020) |
| [0020](0020-scanner-reads-locations-from-graph.md) | The scanner reads locations from the graph; scan facts on the StorageLocation; registry removed | Accepted |
| [0021](0021-incremental-scan.md) | Incremental scan; missing Files marked; new content linked with `REPLACES` | Accepted |
| [0022](0022-scan-button-runs-scan-verify-load.md) | The Scan button runs scan, verify and load as separate programs | Accepted |
| [0023](0023-replaced-photo-tag-decision.md) | Tagging window: notices for missing Files and replaced photos; tag decision recorded on `REPLACES` | Accepted |
