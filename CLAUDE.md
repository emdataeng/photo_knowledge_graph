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
├── tools/            ← helper programs (e.g. tag_photos.py), each with its own .md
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
- `file_id` = SHA-256 of `storage_id + "/" + path relative to --source` (ADR 0006)
- `photo_id` = SHA-256 of the file content (identical copies collapse into one Photo)
- `File.path` is relative to the scanned folder; never write absolute paths to CSVs (ADR 0011)
- Every scan has a `scan_id`, in every row of the 5 scan-owned CSVs (ADR 0012)

## Workflow (each time there are new photos)
Python runs from the project venv: `.venv\Scripts\python` (dependencies in `requirements.txt`).
Once per storage location (the user runs steps 1–3 on real data, not Claude):

1. Start `neo4j-real`, then run `scan_photos.py --db real --source <folder> --out data\real --location-name "<name>"`
   (add `--scope <folder>` to scan only part of the location) → CSVs in `data/real/`. The scanner reads the
   graph's StorageLocations first and writes nothing if the database is down (ADR 0020). Unchanged files
   (same path, size, modification time) are not read again; `--full` reads all (ADR 0021).
   Missing files / new content give warnings pointing to `docs/cleaning-up.md`.
2. Run `scan_photos.py --verify --out data\real` → must print `OK`.
3. Run `load.cypher` with `file_path_root = 'file:///real/'`.
4. The load uses MERGE, so re-running is safe.
5. Tag persons: `.venv\Scripts\python tools\tag_photos.py --folder <folder> --db real` (the user only). It reads and
   writes the graph directly, one transaction per Save, with a dated backup in `data/real/tags_backup/` (ADR 0016,
   0017). Its **Scan...** button runs steps 1–3 for the open folder (ADR 0022). Details: `tools/tag_photos.md`.

The graph is the source of truth for everything (locations, scans, files, tags): no side files that
duplicate graph data. Situations the user must decide (missing files, new content, ...) are recorded in
the graph, never resolved automatically, and documented in `docs/cleaning-up.md`.

For testing: start `neo4j-test`, scan `tests/fixtures/` → `data/test/` with
`--db test --location-name "fixtures" --location-type "local disk" --source-ref "test:fixtures"`, verify, load with `file_path_root = 'file:///test/'`,
then restore the test tags with `restore_tags.cypher` and `file_path_root = 'file:///test/tags_fixture/'`.
The tagging window on test data: `.venv\Scripts\python tools\tag_photos.py --folder tests\fixtures --db test --source-ref test:fixtures`.
Automatic checks (README "Testing"): `tests\check_tag_photos.py`, `tests\check_scan_button.py`, `tests\check_replaces.py`;
the last two reset the test database at the end (delete all, `git restore data/test`, load, restore tags).
Manual checks: `tests/manual_tag_photos.md`. Re-scans change the committed test CSVs
(new scan_id/times); only commit them when the scanner changed, otherwise `git restore data/test`.
Test loads go into the test container only (service `neo4j-test`, container `photo_project_graph_test`,
browser on port 7475), never into `neo4j-real`.
- Start: `docker compose --profile test up -d neo4j-test` · Stop: `docker compose --profile test down neo4j-test`.
- Real database: `docker compose up -d neo4j-real` · `docker compose down neo4j-real`.
- Always name the service in Compose commands: `--profile test` without a service name also starts/stops `neo4j-real`.

## Documentation rule
Be explicit in all documentation: give the exact, complete command (service names, flags, paths),
never a shorter form that relies on defaults or happens to do more than intended.
Every tool in `tools/` has its own `.md` next to it (`tools/<name>.py` → `tools/<name>.md`) explaining
what it does, how to run it, what it reads and writes, and its limits.
