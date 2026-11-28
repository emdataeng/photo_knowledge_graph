# 0003 — Real photo metadata never leaves the machine

- **Status:** Accepted (2026-11-28)

## Context
The photo library is personal (people, places, dates). The repository is public, and development
is done with help from a hosted AI assistant.

## Decision
- Real photos live **outside** the project, at the path in the `PHOTO_ROOT` environment variable.
- The real scan writes to `data/real/`. Nothing in `data/real/` or `PHOTO_ROOT` is ever opened,
  listed or shown to a hosted AI model. The owner runs the real scan and load and shares only
  error messages, never data rows.
- All development and testing uses **synthetic** data: `tests/fixtures/` → `data/test/`.
- `.gitignore` excludes `.env`, `neo4j_db/`, and everything in `data/` except `data/test/`
  (default-deny: `data/*` then `!data/test/`).
- Credentials stay in `.env`; only variable names are ever mentioned.
- Scripts print only counts to the terminal; details that could contain paths go to a log file
  inside the output folder (see the scanner design in the [roadmap](../roadmap.md)).

## Consequences
- Bugs that only appear with real data must be reproduced with new synthetic fixtures.
- Error messages must be written so they don't contain personal data.
