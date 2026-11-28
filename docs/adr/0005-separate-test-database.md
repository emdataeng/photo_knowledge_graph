# 0005 — Test data goes into a separate Neo4j container

- **Status:** Accepted (2026-11-28). The compose configuration below is planned, not yet written.

## Context
Loading test data into the real database would mix test and real nodes and corrupt the aggregates.
Wiping the database before/after tests only works while it holds no real data.

## Decision
A second service in `compose.yaml`, started only on request through a Compose **profile**
(https://docs.docker.com/compose/how-tos/profiles/):

```yaml
  neo4j-test:
    image: neo4j:2026.10.2
    container_name: photo_project_graph_test
    profiles: ["test"]
    ports:
      - "7475:7474"
      - "7688:7687"
    volumes:
      - "./neo4j_db_test:/data"
      - "./data/test:/import/test:ro"
      - "./neo4j_scripts:/scripts:ro"
    env_file:
      - .env
```

- `docker compose up -d` → real database only. `docker compose --profile test up -d` → also the test one.
- The test container mounts **only** `data/test` (read-only) as `/import/test`, so `file:///test/`
  works and `data/real` is unreachable from it.
- Test browser: http://localhost:7475 · Bolt: `localhost:7688`.
- `neo4j_db_test/` is added to `.gitignore`.

## Consequences
- Two Neo4j instances can run at once (more RAM).
- The test database can be deleted at any time (`docker compose --profile test down`, then delete `neo4j_db_test/`).
