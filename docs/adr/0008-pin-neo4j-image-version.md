# 0008 — Pin the Neo4j Docker image version

- **Status:** Accepted (2026-11-28)

## Context
`image: neo4j` means `neo4j:latest`. A `docker compose pull` (or `up --pull always`) could then
upgrade Neo4j silently, and the database files in `neo4j_db/` might not be compatible.

## Decision
Pin the exact version in `compose.yaml`: `image: neo4j:2026.10.2` (https://hub.docker.com/_/neo4j).
Start normally with `docker compose up -d`; the default pull policy only downloads a missing image
(https://docs.docker.com/reference/cli/docker/compose/up/).

## Consequences
Upgrades are deliberate: back up `neo4j_db/`, change the tag, run `docker compose up -d`.
The test container (0005) uses the same tag.
