# 0017 — Dated tag backups, keep the last 30

- **Status:** Accepted (2026-12-01). Changes the backup part of [0016](0016-graph-is-source-of-truth-for-tags.md) (section 6).

## Context
Since 0016, Persons and Faces exist only in the graph. 0016 has the tool export them after every
Save to one backup folder, **overwritten each time**. That protects against losing the database, but
not against a mistake: a person deleted by accident and saved is gone from the backup too.

## Decision
- **One folder per Save**, named by the UTC time of the Save (same format as `scan_id`, ADR 0012):
  `data\<db>\tags_backup\20261201T143000Z\` with `persons.csv`, `faces.csv`, `detected_in.csv`,
  `of_person.csv` (columns as read by `restore_tags.cypher`).
- **Complete or absent:** written first to a temporary folder (`tags_backup\.tmp\`), then renamed to its
  final name (https://docs.python.org/3/library/os.html#os.replace). A folder with a timestamp name is
  always a complete backup.
- **Skip unchanged:** if the four files are identical to the newest backup (same SHA-256), no new
  folder is written, so Saves without changes do not push older backups out.
- **Keep the last 30** backup folders; after a new backup is written, older ones are deleted, oldest
  first. Nothing is deleted when writing the new backup failed.
- **Restore** a chosen backup by pointing `file_path_root` at its folder, e.g. for the real database:
  `--param "file_path_root => 'file:///real/tags_backup/20261201T143000Z/'"`.
- **Test data:** backups written while testing (`data\test\tags_backup\`) change on every run, so they
  are **not committed** (`.gitignore`). The committed test seed gets its own fixed folder,
  `data/test/tags_seed/` (same four files), restored with `file_path_root => 'file:///test/tags_seed/'`.

## Consequences
- Size: a few MB per backup even at 100,000 Faces; 30 backups stay small.
- Undo is possible up to 30 Saves back, but restoring an old backup into a database that already has
  Persons and Faces only adds and updates (`MERGE`); it does not remove what was added later. A clean
  restore means: empty database → scan and load every location → restore the chosen backup.
- The number 30 is a constant in the tool; it can become an option later if needed.
- `.gitignore` gets `data/test/tags_backup/` (real backups under `data/real/` are already ignored).
