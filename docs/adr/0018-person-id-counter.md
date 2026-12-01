# 0018 — A counter node so a `person_id` is never reused

- **Status:** Accepted (2026-12-01). Implements the "never reused" rule of
  [0015](0015-persons-and-faces-from-manual-tags.md) now that persons live in the graph
  ([0016](0016-graph-is-source-of-truth-for-tags.md)).

## Context
ADR 0015: `person_id` = `p0001`, `p0002`, … assigned once, never changed and **never reused**.
With the CSVs gone, the obvious way to get the next ID is "highest `person_id` in the graph + 1".
That forgets deleted IDs: delete `p0010` (the highest) and the next new person gets `p0010` again.
A tag backup made before the delete still holds the old `p0010`; restoring it (`MERGE` on `person_id`)
would overwrite the new person's name and birth date with the old person's.

Speed is not the issue: `person_id` has a uniqueness constraint, which comes with an index.

## Decision
- **One counter node per ID sequence:** `(:Counter {name: 'person_id', last: 10})`. `last` = the highest
  number ever handed out (a high-water mark, like a SQL sequence). It only goes up.
- **Model** (`load.cypher`, ADR 0002): uniqueness constraint on `Counter.name`.
- **Tool** (`tools/tag_photos.py`):
  - On open, reads the counter; the next ID is `max(counter, highest person_id in the graph, IDs already
    created in the window) + 1`.
  - On Save, in the same transaction: creates the counter if missing (starting from the highest existing
    `person_id`), checks that every new `person_id` is higher than `last` (otherwise the Save is cancelled:
    another Save happened meanwhile, re-open the folder), then sets `last` to the highest new ID.
    Writing the counter node first also locks it until the transaction ends.
- **Backups** (ADR 0017): a fifth file, `counters.csv` (`name,last`), in every backup folder and in
  `data/test/tags_fixture/`.
- **Restore** (`restore_tags.cypher`): reads `counters.csv` and raises `last` to
  `max(current last, value in the file, highest restored person_id)`. Never lowers it.

## Consequences
- A deleted `person_id` is never handed out again, as long as the counter exists.
- After losing the database, the counter comes back from the restored backup. IDs created and deleted
  after that backup was made are unknown to it; the next Save's backup records the counter again.
- If more ID sequences are needed later (e.g. events), they get their own `Counter` node by `name`.
- New checks in `check_test_restore.cypher`: one Counter, `last` = 10 after restoring the fixture.
