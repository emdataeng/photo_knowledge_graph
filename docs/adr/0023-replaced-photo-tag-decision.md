# 0023 — Tagging window: notices for missing Files and replaced photos; the tag decision is recorded on `REPLACES`

- **Status:** Accepted (2026-12-03). Builds on [0021](0021-incremental-scan.md) (missing Files, `REPLACES`) and
  [0016](0016-graph-is-source-of-truth-for-tags.md) (the tool writes tags to the graph in one Save).

## Context
Since [0021](0021-incremental-scan.md) the load records two situations in the graph and leaves the decision to the
user ([`docs/cleaning-up.md`](../cleaning-up.md)):
- **Missing Files:** `STORED_ON.missing_since_scan_id`.
- **New content:** a File kept its path but got new bytes, so its row in the tagging window is now a **new** Photo,
  and `(new:Photo)-[:REPLACES {file_id, scan_id}]->(old:Photo)` links it to the **old** Photo, which keeps its tags.

Until now the user has to run queries in Neo4j Browser to notice either, and re-type the old Photo's names by hand
(tags cannot be moved with a query, because `face_id` is computed from `photo_id`:
[0015](0015-persons-and-faces-from-manual-tags.md)). Two choices had to be made:
1. How a decision on a replaced photo is recorded, so its warning stops. Options considered: a property on
   `REPLACES` (chosen); nothing recorded (rejected: "different picture" could never be dismissed); deleting
   `REPLACES` (rejected: loses the history of the file, and a decision can no longer be told from a case never
   looked at).
2. What "same picture" does when the old content still exists elsewhere. Options: move or copy, depending on the
   graph (chosen); always copy (rejected: tagged orphans pile up and the Persons tab counts pictures no longer on
   disk); always move (rejected: can silently untag an old copy that still exists).

## Decision

### 1. Missing-Files notice
- New query `neo4j_scripts/tag_photos/read_missing.cypher`: the number of Files of the open folder's location whose
  `STORED_ON` has `missing_since_scan_id`. Read on open, and again after every Save and Scan.
- When it is above 0, a yellow bar under the Folder/Location line:
  `⚠ 3 files of this location were not found by a scan. See docs/cleaning-up.md, "Missing files".`
  Count only. Nothing to decide in the window: the clean-up options stay in `cleaning-up.md`.

### 2. When a photo row shows the replaced-photo warning
For a taggable row (a Photo), every `(this)-[r:REPLACES]->(old)` where
- `r.tags_decision` is not set, and
- `old` has at least one `manual` Face with a Person

is a **pending replacement**. Its row shows `⚠ replaces a tagged photo: Ana; Bruno` in the Persons column (the
old Photo's `manual` names). A replacement whose old Photo has no `manual` tags is not shown: there is nothing to
decide. Faces not tagged by hand (e.g. Immich, later) are never moved, copied or deleted by the tool
([0016](0016-graph-is-source-of-truth-for-tags.md) §5).

### 3. The decision (one per `REPLACES`)
Selecting the row shows, under the picture, the old Photo's names and two buttons:

| Button | When | What Save does |
|---|---|---|
| **Same picture (move the tags)** | the old Photo has **no File** (its bytes are on no scanned location) | the new Photo gets the old Photo's `manual` persons, added to the ones it already has; the old Photo's `manual` Faces are deleted. `tags_decision = 'moved'` |
| **Same picture (copy the tags)** | the old Photo still has a File (an old copy elsewhere) | the new Photo gets the old Photo's `manual` persons, added to the ones it already has; the old Photo keeps its tags. `tags_decision = 'copied'` |
| **Different picture (keep separate)** | always | no tags change. `tags_decision = 'kept'` |

- The graph decides between move and copy: the user only answers "same picture?". The button text shows which one
  will happen. The graph only knows scanned locations: an old copy on a drive never scanned is not seen, so the tags
  are moved; scanning that drive later shows that copy as an untagged old Photo.
- After a move the old Photo has no File and no tags: the existing "Orphan Photos" query in `cleaning-up.md` can
  delete it. The tool does not delete Photos.
- As with every other edit, the decision is **pending until Save**. The added names show in the row at once and can
  be edited like any typed names; an **Undo** button next to the pending decision puts the row's names back as they
  were before it. The Persons tab's "Photos" count already reflects a pending move.
- A photo can replace more than one old Photo (rare: two files with different old contents both got the same new
  content). Each `REPLACES` is decided on its own; the panel shows them one after the other.

### 4. Recorded on `REPLACES` (model change)
Two new properties on `REPLACES`, written only by the tagging tool's Save:

| Property | Value |
|---|---|
| `tags_decision` | `'moved'`, `'copied'` or `'kept'` |
| `tags_decided_on` | the Save date, `date()` |

- Defined in `neo4j_scripts/load.cypher` first (comment at the `REPLACES` load, [0002](0002-cypher-schema-is-source-of-truth.md)).
  The load only sets `scan_id` when it creates a `REPLACES` (`ON CREATE SET`), so a re-load never overwrites a decision.
- A decided `REPLACES` is never shown again, also if the old Photo gets new tags later.

### 5. Save
Still one transaction, all or nothing ([0016](0016-graph-is-source-of-truth-for-tags.md) §5). The decision adds to the
steps that already exist:
- the added Faces of the new Photo go with the other added Faces;
- for `moved`, the old Photo's `manual` Faces go with the other deleted Faces (`delete_faces.cypher`, count checked);
- new query `neo4j_scripts/tag_photos/save_replaces.cypher` sets `tags_decision` and `tags_decided_on`, matching each
  `REPLACES` by new `photo_id`, old `photo_id` and `file_id`, and only where `tags_decision` is still not set; for
  `moved` also only where the old Photo still has no File. Fewer matches than decisions → `SaveConflict`, nothing saved
  (someone decided in another window, or a scan in between gave the old Photo a File);
- `person_count` and `age_in_photo` are recomputed as before.

### 6. `docs/cleaning-up.md`
"Missing files" and "Photos with new content" describe the notice and the buttons instead of the "Planned" lines;
the "find it" queries also return `tags_decision`.

## Consequences
- A rotated or edited photo is re-tagged with one click and one Save, and the decision stays in the graph.
- `REPLACES` decisions are scan data, not tag data: they are not in the tag backups ([0017](0017-dated-tag-backups.md)).
  After a restore of tags into an empty database and a new scan, `REPLACES` cannot exist (there is no old Photo), so
  nothing is lost that matters to the tags. A full Neo4j dump keeps them.
- The old Photo's picture cannot be shown in the window (its bytes are gone, or on another location), only its names.
- The test fixtures have no `REPLACES`; tests build one on a copy of the fixtures, as in 6F3.

## Update (2026-12-03, roadmap 6H1)
Display only, after the manual test; the decision itself is unchanged. A pending replacement's row shows only `⚠` in
the Persons column (after its names, if any) instead of `⚠ replaces a tagged photo: <names>` (§2); the old names
stay in the panel under the picture. The yellow bar (§1) gets a second line while rows are undecided:
`⚠ 2 photos need a decision: click each ⚠ row and read the details under the picture.` It counts rows with a
replacement not yet decided in the window, so it goes away when all are decided, before Save.
