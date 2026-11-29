# Photo Knowledge Graph — project guide for Claude

## Context
Personal photo knowledge graph in Neo4j, running locally in Docker via `compose.yaml`.
Credentials are in `.env`. Explain clearly and concisely.

**Current status and next step:** read `docs/roadmap.md` at the start of a session.
Decisions and their reasons: `docs/adr/`. Record new decisions there as new ADRs.

## Working rules
- Before writing or changing any code or config, explain the plan and wait for confirmation.
- Work one step at a time; stop after each step for the user's OK.
- When stating a fact about Neo4j, Docker, Cypher, or a Python library, include the documentation URL.

## Privacy rules (non-negotiable)
- Real photos live OUTSIDE this project, at the path in env var `PHOTO_ROOT` (in `.env`).
- Never open, read, list, or view the real photos, or anything in `data/real/`.
  That metadata must not reach any hosted AI model, including Claude.
- Only run scripts against TEST data (`tests/fixtures/` → `data/test/`).
  The user runs the real scan and load and shares only error messages, never data rows.
- Never print `.env` values; refer to variable names only.
- The repo will be public: `.gitignore` must exclude `.env`, `neo4j_db/`, `neo4j_db_test/`, and everything
  in `data/` except `data/test/` (synthetic data only). `data/real/` must never be committed.

## Project structure
```
photo_project/
├── tests/fixtures/   ← synthetic test images (safe to commit)
├── data/             ← mounted to /import in Neo4j (only test/ is committed)
│   ├── test/         ← CSVs from scanning tests/fixtures/
│   └── real/         ← CSVs from scanning PHOTO_ROOT (NEVER read)
├── neo4j_db/         ← real Neo4j database, mounted to /data (gitignored)
├── neo4j_db_test/    ← test Neo4j database (gitignored, can be wiped any time)
├── neo4j_scripts/    ← Cypher scripts (load.cypher defines the model), mounted to /scripts:ro
├── .env              ← credentials + PHOTO_ROOT (never print values)
└── compose.yaml
```

## Graph model
- The model is defined by the `.cypher` file(s) in `neo4j_scripts/`.
  **Read them before any model-related work.**
- The `.cypher` file is the **source of truth** for the model. Model changes are made
  in the file and committed, never directly in Neo4j.
- Key idea: **Photo** = the logical image; **File** = one physical copy at one location.
  Duplicates = several Files pointing to one Photo.

## ID decisions
- `file_id` = hash of the file's full path
- `photo_id` = SHA-256 of the file content (identical copies collapse into one Photo)

## Workflow (each time there are new photos)
Python runs from the project venv: `.venv\Scripts\python` (dependencies in `requirements.txt`).

1. Run `scan_photos.py` → CSVs in `data/real/` (user runs this, not Claude).
2. Run the load script with `file_path_root = 'file:///real/'`.
3. The load uses MERGE, so re-running is safe.

For testing: scan `tests/fixtures/` → `data/test/`, load with `file_path_root = 'file:///test/'`.
Test loads go into the test container only (service `neo4j-test`, container `photo_project_graph_test`,
`docker compose --profile test up -d`, browser on port 7475), never into `neo4j-real`.
