# 0009 — Scripts folder mounted read-only; `schema.cypher` renamed to `load.cypher`

- **Status:** Accepted (2026-11-29)

## Context
`LOAD CSV` is executed by the Neo4j **server**, which reads CSVs only from its `/import` folder
(https://neo4j.com/docs/operations-manual/current/configuration/file-locations/). That is why
`./data` is mounted to `/import`.

The `.cypher` script itself is read by a **client** (cypher-shell or Neo4j Browser), which sends its
statements to the server. cypher-shell ships inside the Neo4j image, so to run a script with
`cypher-shell -f` the file must be visible inside the container. Options considered:
(a) paste the script into Neo4j Browser; (b) pipe it from the host with `docker exec -i`;
(c) mount `./neo4j_scripts` into the containers.

The file name `schema.cypher` suggested it only defines the model, but every run also loads the
CSVs, and running it is the load step.

## Decision
- Option (c): mount `./neo4j_scripts:/scripts:ro` into **both** the real and the test container
  (Docker bind mounts: https://docs.docker.com/engine/storage/bind-mounts/). `:ro` = read-only.
- Rename `neo4j_scripts/schema.cypher` → `neo4j_scripts/load.cypher`.
- Load command (same for both containers, only the container and root differ):
  `docker exec <container> cypher-shell -f /scripts/load.cypher --param "file_path_root => 'file:///test/'"`

## Consequences
- Future scripts (e.g. for maintenance or CRUD operations) go into `neo4j_scripts/` and can be run
  the same way without changing `compose.yaml`.
- `load.cypher` remains the source of truth for the model ([0002](0002-cypher-schema-is-source-of-truth.md)).
- The script never deletes anything (`MERGE` only creates or updates). Removing Files that
  disappeared from disk is a separate, not-yet-designed task (see roadmap).
