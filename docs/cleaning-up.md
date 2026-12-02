# Cleaning up the graph

Some things that happen to photo files on disk cannot be decided automatically: a file is gone, or a
file now has different content. The scanner and `load.cypher` **record** these situations in the graph
(the graph is the source of truth, so nothing is lost when `scan_errors.log` is overwritten by the next
scan), give a warning, and **never delete anything**. This document explains each situation, how to find
it, and what you can do.

Each section has:
- **What happened**, with an example.
- **How to find it:** a read-only query.
- **What you can do:** options, with what each one changes.
- **Planned:** tool support that will come later.

## How to run the queries

Open Neo4j Browser: real database http://localhost:7474, test database http://localhost:7475.
Paste a query and run it.

- Queries marked **read-only** only show data. Run them any time.
- Queries marked **⚠ CHANGES DATA** change the graph and cannot be undone. Before running one on the
  real database, make a full backup: stop the database and dump it
  (https://neo4j.com/docs/operations-manual/current/backup-restore/offline-backup/). Try it on the test
  database first if you are unsure.
- Some queries need a value, e.g. a `file_id`. Set it first with a `:param` line, then run the query:
  `:param file_id => 'paste the file_id here'`
  (https://neo4j.com/docs/browser-manual/current/operations/query-parameters/).
- After a change, the counts on StorageLocation (`file_count`, `photo_count`, ...) are out of date until
  the next load, which recomputes them.

---

## Missing files

### What happened
A scan did not find a file that the graph has for that location, inside the part that was scanned
(the scope). Typical reasons:
- the file was **moved or renamed** (the new place is scanned as a new File of the same Photo);
- the file was **deleted**;
- the **drive or folder was not connected**, or a different folder was given as `--source`;
- the file **could not be read** (locked, no permission): the scanner counts it as not found, and
  `scan_errors.log` has an `ERROR` line for it.

The scanner warns:
```
WARNING: 1 file was not found; it will be marked missing in the graph when loaded.
         A clean-up is recommended: see docs/cleaning-up.md, section "Missing files".
```
`load.cypher` then sets `missing_since_scan_id` on the File's `STORED_ON` relationship: the **first**
scan that did not find it. If the file is found again by a later scan, the mark is removed
([ADR 0021](adr/0021-incremental-scan.md)).

Example: you move `beach_2019.jpg` into a `2019/` folder and scan the whole location. `2019/beach_2019.jpg`
becomes a new File of the same Photo (same content), so its tags are safe; the old File
`beach_2019.jpg` is marked missing.

### How to find it (read-only)
```cypher
// Missing Files, with how many other copies of the same Photo are still found somewhere.
// other_copies = 0 means: if you delete this File, the Photo has no File left (see "Orphan Photos").
MATCH (f:File)-[r:STORED_ON]->(s:StorageLocation)
WHERE r.missing_since_scan_id IS NOT NULL
OPTIONAL MATCH (f)-[:FILE_OF]->(p:Photo)
RETURN s.name AS location, f.path AS path, f.file_id AS file_id,
       r.missing_since_scan_id AS missing_since, r.last_scan_id AS last_seen,
       COUNT { (p)<-[:FILE_OF]-(o:File)-[r2:STORED_ON]->()
               WHERE o <> f AND r2.missing_since_scan_id IS NULL } AS other_copies
ORDER BY location, path;
```
`COUNT { ... }` counts matches of a pattern
(https://neo4j.com/docs/cypher-manual/current/subqueries/count/).

### What you can do
1. **Leave it.** Right if the drive was just not connected, or the file will come back: the next scan
   that finds it removes the mark.
2. **Delete the File** when it is really gone (moved, renamed or deleted on purpose). Only the File node
   and its relationships go; the Photo and its tags stay.
   ```cypher
   // ⚠ CHANGES DATA: deletes one missing File. Set :param file_id first (from the query above).
   MATCH (f:File {file_id: $file_id})-[r:STORED_ON]->()
   WHERE r.missing_since_scan_id IS NOT NULL
   DETACH DELETE f;
   ```
   `DETACH DELETE` removes the node and all its relationships
   (https://neo4j.com/docs/cypher-manual/current/clauses/delete/). The `WHERE` makes sure only a File
   marked missing can be deleted.
3. **Delete all missing Files whose Photo still has another copy** (the safe bulk case, e.g. after
   moving many files): no Photo loses its last File.
   ```cypher
   // ⚠ CHANGES DATA: deletes every missing File whose Photo still has a File that is not missing.
   MATCH (f:File)-[r:STORED_ON]->()
   WHERE r.missing_since_scan_id IS NOT NULL
     AND EXISTS { (f)-[:FILE_OF]->(:Photo)<-[:FILE_OF]-(o:File)-[r2:STORED_ON]->()
                  WHERE o <> f AND r2.missing_since_scan_id IS NULL }
   DETACH DELETE f;
   ```
   `EXISTS { ... }` is true when the pattern has at least one match
   (https://neo4j.com/docs/cypher-manual/current/subqueries/existential/).

After deleting a File whose Photo had no other copy, the Photo has no File: see "Orphan Photos".

### Planned
- Step 6G: the tagging window shows a notice when the opened location has missing Files.

---

## Photos with new content

### What happened
A file kept its place (same location and path, so the same File) but its bytes changed, so its content
hash, and with it its `photo_id`, is new. Typical reasons:
- the picture was **rotated or edited** and saved under the same name (even changing only the EXIF
  orientation flag changes the bytes): **same picture**, the tags should follow;
- a **different picture was saved under the same name**, e.g. a camera that restarts its numbering
  (`IMG_0001.jpg`) after the memory card is formatted: the tags should **not** follow.

The graph cannot tell these apart, so it records the fact and leaves the decision to you. The scanner warns:
```
WARNING: 1 file has new content; its old photo is kept and linked with REPLACES.
         A clean-up is recommended: see docs/cleaning-up.md, section "Photos with new content".
```
`load.cypher` then:
- creates `(new:Photo)-[:REPLACES {file_id, scan_id}]->(old:Photo)`;
- moves the File's `FILE_OF` from the old Photo to the new one (a File always has exactly one `FILE_OF`);
- **keeps the old Photo with its tags**. If no other File had the old content, the old Photo now has no
  File (see "Orphan Photos").

([ADR 0021](adr/0021-incremental-scan.md))

### How to find it (read-only)
```cypher
// Every REPLACES, with the file it happened to and the tags on the old and new Photo.
MATCH (new:Photo)-[r:REPLACES]->(old:Photo)
OPTIONAL MATCH (f:File {file_id: r.file_id})
RETURN f.path AS path, r.scan_id AS scan_id,
       new.photo_id AS new_photo, old.photo_id AS old_photo,
       [(fc:Face)-[:DETECTED_IN]->(old) | [(fc)-[:OF_PERSON]->(pe:Person) | pe.fullname][0]] AS old_tags,
       [(fc:Face)-[:DETECTED_IN]->(new) | [(fc)-[:OF_PERSON]->(pe:Person) | pe.fullname][0]] AS new_tags,
       COUNT { (old)<-[:FILE_OF]-(:File) } AS old_photo_files
ORDER BY path;
```
`[pattern | value]` collects one value per match of the pattern
(https://neo4j.com/docs/cypher-manual/current/values-and-types/lists/#pattern-comprehension).

### What you can do
1. **Same picture (rotated, edited): give the new Photo the same tags.** For now, open the folder in the
   tagging window (`tools/tag_photos.py`), type the names listed in `old_tags` on the new photo, and
   Save. Then the old Photo can go (see "Orphan Photos"; remove its tags first only if you want to delete
   it). Tags cannot simply be moved with a query: a Face's `face_id` is computed from the `photo_id`
   ([ADR 0015](adr/0015-persons-and-faces-from-manual-tags.md)), so it must be created anew.
2. **Different picture: keep both.** The old Photo keeps its tags as a record of a picture that is no
   longer on disk; tag the new one normally.
3. The `REPLACES` relationship can stay: it is the history of that file.

### Planned
- Step 6G: the tagging window warns on a photo that `REPLACES` a tagged photo and offers "move the tags?".
- Later (roadmap, perceptual hashing): compare what the two pictures look like, to tell an edit from a
  different picture.

---

## Orphan Photos

### What happened
A Photo with no File: no copy of it is known on any location any more. It happens after
"Photos with new content" (the old Photo), or after deleting the last File of a Photo
(see "Missing files"). Its tags (Faces) and EXIF date and place are still in the graph.

### How to find it (read-only)
```cypher
// Photos with no File, with their tags and the Photo that replaced them (if any).
MATCH (p:Photo)
WHERE NOT EXISTS { (p)<-[:FILE_OF]-(:File) }
RETURN p.photo_id AS photo_id, p.datetime_taken AS taken,
       COUNT { (:Face)-[:DETECTED_IN]->(p) } AS tags,
       [(n:Photo)-[:REPLACES]->(p) | n.photo_id] AS replaced_by
ORDER BY taken;
```

### What you can do
1. **Keep it.** Right while it still has tags you want to keep (who was in that picture).
2. **Delete orphan Photos without tags.** Nothing of yours is lost: no file, no tags.
   ```cypher
   // ⚠ CHANGES DATA: deletes every Photo that has no File and no tag (Face).
   MATCH (p:Photo)
   WHERE NOT EXISTS { (p)<-[:FILE_OF]-(:File) }
     AND NOT EXISTS { (:Face)-[:DETECTED_IN]->(p) }
   DETACH DELETE p;
   ```
   Its `REPLACES` relationships are deleted with it.
3. **Tagged orphan Photos:** keep them for now. Tags are only changed through the tagging tool (it keeps
   persons, counts, ages and backups consistent, [ADR 0016](adr/0016-graph-is-source-of-truth-for-tags.md)),
   and the tool cannot open a Photo that has no file yet. This will get tool support rather than a query.

### Planned
- Tool support to review orphan Photos and their tags.

---

## Future sections
New features that leave something to decide add a section here, e.g. duplicates (Photos with several
Files), perceptual hashing (similar pictures), and faces from automatic detection (Immich).
