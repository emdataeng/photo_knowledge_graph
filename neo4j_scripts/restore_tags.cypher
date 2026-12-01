// restore_tags.cypher — load Persons and Faces back from a tag backup (ADR 0016, 0017)
// ====================================================================================
//
// Persons and Faces live only in the graph (written by tools/tag_photos.py). This script is NOT part
// of the normal workflow: use it only to
//   - rebuild after losing the database: empty database -> scan + load.cypher for every location
//     -> this script with the chosen backup folder;
//   - load the committed test tags fixture (data/test/tags_fixture/) into neo4j-test;
//     then check with check_test_restore.cypher.
//
// Run it AFTER load.cypher: DETECTED_IN needs the Photo nodes to exist.
// Restoring into a database that already has Persons/Faces only adds and updates (MERGE);
// it never removes what was added after the backup.
//
// file_path_root = the backup folder, passed at run time (ADR 0007), e.g.
//   cypher-shell: --param "file_path_root => 'file:///test/tags_fixture/'"
//                 --param "file_path_root => 'file:///real/tags_backup/20261201T143000Z/'"
//   Neo4j Browser: run  :param file_path_root => 'file:///test/tags_fixture/'  first.
//
// Model (labels, properties, constraints) is defined in load.cypher (ADR 0002); this script uses
// only what is defined there.

:param restore_persons => 'persons.csv';
:param restore_faces => 'faces.csv';
:param restore_detected_in => 'detected_in.csv';
:param restore_of_person => 'of_person.csv';
:param restore_counters => 'counters.csv';

// Person: person_id, fullname, first_name, last_name, birth_date (ADR 0015)
// birth_date is a day, not a moment: date(), not datetime(). Empty cell -> null -> no property.
// https://neo4j.com/docs/cypher-manual/current/functions/temporal/#functions-date
LOAD CSV WITH HEADERS FROM ($file_path_root + $restore_persons) AS row
WITH row
WHERE row.`person_id` IS NOT NULL
CALL {
  WITH row
  MERGE (n: `Person` { `person_id`: row.`person_id` })
  SET n.`fullname` = row.`fullname`
  SET n.`first_name` = row.`first_name`
  SET n.`last_name` = row.`last_name`
  SET n.`birth_date` = date(row.`birth_date`)
} IN TRANSACTIONS OF 10000 ROWS;

// Counter: name, last (ADR 0018). last only goes UP: it becomes the highest of the current value,
// the value in the backup, and the highest restored person_id number ('p0010' -> 10).
// substring('p0010', 1) = '0010'; toInteger('0010') = 10.
// reduce(...) walks the list and keeps the largest value; coalesce() turns a missing value into 0.
// https://neo4j.com/docs/cypher-manual/current/functions/list/#functions-reduce
OPTIONAL MATCH (pe: `Person`)
WITH max(toInteger(substring(pe.`person_id`, 1))) AS highest
LOAD CSV WITH HEADERS FROM ($file_path_root + $restore_counters) AS row
WITH highest, row
WHERE row.`name` IS NOT NULL
MERGE (c: `Counter` { `name`: row.`name` })
SET c.`last` = reduce(m = 0, x IN [coalesce(c.`last`, 0), toInteger(row.`last`),
                                   CASE row.`name` WHEN 'person_id' THEN coalesce(highest, 0) ELSE 0 END] |
                      CASE WHEN x > m THEN x ELSE m END);

// Face: face_id, accessories, person_of_interest
// age_in_photo is not in the CSV: it is recomputed at the end (ADR 0015).
LOAD CSV WITH HEADERS FROM ($file_path_root + $restore_faces) AS row
WITH row
WHERE row.`face_id` IS NOT NULL
CALL {
  WITH row
  MERGE (n: `Face` { `face_id`: row.`face_id` })
  SET n.`accessories` = row.`accessories`
  SET n.`person_of_interest` = toLower(trim(row.`person_of_interest`)) IN ['1','true','yes']
} IN TRANSACTIONS OF 10000 ROWS;

// (Face)-[:DETECTED_IN {identified_by_model}]->(Photo)
// A photo_id with no Photo node (location not scanned + loaded yet) is skipped by MATCH.
LOAD CSV WITH HEADERS FROM ($file_path_root + $restore_detected_in) AS row
WITH row
CALL {
  WITH row
  MATCH (source: `Face` { `face_id`: row.`face_id` })
  MATCH (target: `Photo` { `photo_id`: row.`photo_id` })
  MERGE (source)-[r: `DETECTED_IN`]->(target)
  SET r.`identified_by_model` = row.`identified_by_model`
} IN TRANSACTIONS OF 10000 ROWS;

// (Face)-[:OF_PERSON {matching_date}]->(Person); matching_date is a day: date()
LOAD CSV WITH HEADERS FROM ($file_path_root + $restore_of_person) AS row
WITH row
CALL {
  WITH row
  MATCH (source: `Face` { `face_id`: row.`face_id` })
  MATCH (target: `Person` { `person_id`: row.`person_id` })
  MERGE (source)-[r: `OF_PERSON`]->(target)
  SET r.`matching_date` = date(row.`matching_date`)
} IN TRANSACTIONS OF 10000 ROWS;

// AGGREGATE recompute — same statements as in load.cypher and neo4j_scripts/tag_photos/recompute_*.cypher:
// keep all three in sync.
// (cypher-shell runs one file per call and cannot include another file.)

// Photo.person_count = number of Faces DETECTED_IN the Photo
MATCH (p: `Photo`)
SET p.`person_count` = COUNT { (: `Face`)-[: `DETECTED_IN`]->(p) };

// Face.age_in_photo = whole years between birth date and the day the photo was taken (ADR 0015)
// https://neo4j.com/docs/cypher-manual/current/functions/temporal/duration/#functions-duration-between
MATCH (f: `Face`)
OPTIONAL MATCH (f)-[: `DETECTED_IN`]->(ph: `Photo`)
OPTIONAL MATCH (f)-[: `OF_PERSON`]->(pe: `Person`)
SET f.`age_in_photo` = duration.between(pe.`birth_date`, date(ph.`datetime_taken`)).years;
