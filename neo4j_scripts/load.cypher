// Parameters
// ----------
// file_path_root is NOT set here. Pass it when running the script (ADR 0007):
//   cypher-shell: --param "file_path_root => 'file:///test/'"   (or 'file:///real/')
//   Neo4j Browser: run  :param file_path_root => 'file:///test/'  first.
// One ':param name => value' line per parameter: this form only sets that one parameter,
// so it cannot wipe a file_path_root set beforehand.
// https://neo4j.com/docs/operations-manual/current/cypher-shell/
// https://neo4j.com/docs/operations-manual/current/configuration/file-locations/
//
// No file_1 (persons), file_5 (faces), file_8 (detected_in), file_9 (of_person): Persons and Faces
// live in the graph, written by tools/tag_photos.py, and are only loaded from CSV by
// restore_tags.cypher (ADR 0016). This script runs after every scan and must not overwrite them.
// Their constraints stay below: this file still defines the model (ADR 0002).
:param file_0 => 'files.csv';
:param file_2 => 'photos.csv';
:param file_3 => 'storage_locations.csv';
:param file_4 => 'events.csv';
:param file_6 => 'alerts.csv';
:param file_7 => 'suggestions.csv';
:param file_10 => 'shared_with.csv';
:param file_11 => 'part_of.csv';
:param file_12 => 'file_of.csv';
:param file_13 => 'stored_on.csv';
:param file_14 => 'capacity_alert.csv';
:param file_15 => 'triggered_by.csv';
:param file_16 => 'suggestion_for.csv';
:param file_17 => 'referenced_in.csv';

// CONSTRAINT creation
// -------------------
//
// Create node uniqueness constraints, ensuring no duplicates for the given node label and ID property exist in the database. This also ensures no duplicates are introduced in future.
//
// NOTE: The following constraint creation syntax is generated based on the current connected database version 2026.10.2.
CREATE CONSTRAINT `file_id_File_uniq` IF NOT EXISTS
FOR (n: `File`)
REQUIRE (n.`file_id`) IS UNIQUE;
CREATE CONSTRAINT `person_id_Person_uniq` IF NOT EXISTS
FOR (n: `Person`)
REQUIRE (n.`person_id`) IS UNIQUE;
CREATE CONSTRAINT `photo_id_Photo_uniq` IF NOT EXISTS
FOR (n: `Photo`)
REQUIRE (n.`photo_id`) IS UNIQUE;
CREATE CONSTRAINT `storage_id_StorageLocation_uniq` IF NOT EXISTS
FOR (n: `StorageLocation`)
REQUIRE (n.`storage_id`) IS UNIQUE;
CREATE CONSTRAINT `event_id_Event_uniq` IF NOT EXISTS
FOR (n: `Event`)
REQUIRE (n.`event_id`) IS UNIQUE;
CREATE CONSTRAINT `face_id_Face_uniq` IF NOT EXISTS
FOR (n: `Face`)
REQUIRE (n.`face_id`) IS UNIQUE;
CREATE CONSTRAINT `alert_id_Alert_uniq` IF NOT EXISTS
FOR (n: `Alert`)
REQUIRE (n.`alert_id`) IS UNIQUE;
CREATE CONSTRAINT `suggestion_id_Suggestion_uniq` IF NOT EXISTS
FOR (n: `Suggestion`)
REQUIRE (n.`suggestion_id`) IS UNIQUE;
// Counter: one node per ID sequence, e.g. (:Counter {name: 'person_id', last: 10}).
// last = highest number ever handed out; only goes up, so a deleted person_id is never reused (ADR 0018).
// Written by tools/tag_photos.py and restore_tags.cypher, not by this script.
CREATE CONSTRAINT `name_Counter_uniq` IF NOT EXISTS
FOR (n: `Counter`)
REQUIRE (n.`name`) IS UNIQUE;

// INDEX creation
// --------------
//
// Normal (NON-unique) indexes: identical copies share a sha256, and file names repeat across folders.
CREATE INDEX `file_sha256_idx` IF NOT EXISTS
FOR (n: `File`)
ON (n.`sha256`);
CREATE INDEX `file_name_idx` IF NOT EXISTS
FOR (n: `File`)
ON (n.`file_name`);

:param idsToSkip => [];

// NODE load
// ---------
//
// Load nodes in batches, one node label at a time. Nodes will be created using a MERGE statement to ensure a node with the same label and ID property remains unique. Pre-existing nodes found by a MERGE statement will have their other properties set to the latest values encountered in a load file.
//
// NOTE: Any nodes with IDs in the 'idsToSkip' list parameter will not be loaded.
LOAD CSV WITH HEADERS FROM ($file_path_root + $file_0) AS row
WITH row
WHERE NOT row.`file_id` IN $idsToSkip AND NOT row.`file_id` IS NULL
CALL {
  WITH row
  MERGE (n: `File` { `file_id`: row.`file_id` })
  SET n.`file_id` = row.`file_id`
  SET n.`path` = row.`path` // relative to the location's scanned folder (ADR 0011)
  SET n.`file_name` = row.`file_name`
  SET n.`sha256` = row.`sha256`
  SET n.`size_bytes` = toInteger(trim(row.`size_bytes`))
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET n.`date_time_created` = datetime(row.`date_time_created`)
  // Last modification time (UTC, microseconds). With size_bytes it tells the scanner whether the file
  // must be read again (ADR 0021).
  SET n.`modified` = datetime(row.`modified`)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_2) AS row
WITH row
WHERE NOT row.`photo_id` IN $idsToSkip AND NOT row.`photo_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Photo` { `photo_id`: row.`photo_id` })
  SET n.`photo_id` = row.`photo_id`
  SET n.`latitude` = toFloat(trim(row.`latitude`))
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET n.`datetime_taken` = datetime(row.`datetime_taken`)
  SET n.`longitude` = toFloat(trim(row.`longitude`))
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_3) AS row
WITH row
WHERE NOT row.`storage_id` IN $idsToSkip AND NOT row.`storage_id` IS NULL
CALL {
  WITH row
  MERGE (n: `StorageLocation` { `storage_id`: row.`storage_id` })
  SET n.`storage_id` = row.`storage_id`
  SET n.`name` = row.`storage_location_name`
  SET n.`type` = row.`storage_location_type`
  SET n.`source_ref` = row.`source_ref` // ADR 0010: safety check on the location name
  // Scans of this location (ADR 0020). scan_scope: '.' = whole location, else the folder relative to
  // the location root (ADR 0019). A scan_id starts with its UTC time, so it also orders the scans.
  // first_scan_id: kept once set (coalesce returns the first non-null value; also fills it on
  // locations loaded before ADR 0020): https://neo4j.com/docs/cypher-manual/current/functions/scalar/#functions-coalesce
  SET n.`first_scan_id` = coalesce(n.`first_scan_id`, row.`scan_id`)
  SET n.`last_scan_id` = row.`scan_id`
  SET n.`last_scan_scope` = row.`scan_scope`
  SET n.`last_scan_date` = datetime(row.`scan_date`)
  // last_full_scan_id: only changed by a scan of the whole location; a scoped scan keeps the old value.
  // https://neo4j.com/docs/cypher-manual/current/queries/case/
  SET n.`last_full_scan_id` = CASE row.`scan_scope` WHEN '.' THEN row.`scan_id` ELSE n.`last_full_scan_id` END
  // Aggregates (file_count, photo_count, photo_percentage, file_percentage, last_updated)
  // are NOT loaded from CSV; they are recomputed in the AGGREGATE block at the end.
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_4) AS row
WITH row
WHERE NOT row.`event_id` IN $idsToSkip AND NOT row.`event_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Event` { `event_id`: row.`event_id` })
  SET n.`event_id` = row.`event_id`
  SET n.`name` = row.`event_name`
  SET n.`description` = row.`description`
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_6) AS row
WITH row
WHERE NOT row.`alert_id` IN $idsToSkip AND NOT row.`alert_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Alert` { `alert_id`: row.`alert_id` })
  SET n.`alert_id` = row.`alert_id`
  SET n.`severity` = row.`severity`
  SET n.`acknowledged` = toLower(trim(row.`acknowledged`)) IN ['1','true','yes']
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET n.`trigger_date` = datetime(row.`trigger_date`)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_7) AS row
WITH row
WHERE NOT row.`suggestion_id` IN $idsToSkip AND NOT row.`suggestion_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Suggestion` { `suggestion_id`: row.`suggestion_id` })
  SET n.`suggestion_id` = row.`suggestion_id`
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET n.`created_date` = datetime(row.`created_date`)
  SET n.`text` = row.`text`
  SET n.`type` = row.`suggestion_type`
  SET n.`status` = row.`status`
} IN TRANSACTIONS OF 10000 ROWS;


// RELATIONSHIP load
// -----------------
//
// Load relationships in batches, one relationship type at a time. Relationships are created using a MERGE statement, meaning only one relationship of a given type will ever be created between a pair of nodes.
LOAD CSV WITH HEADERS FROM ($file_path_root + $file_10) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Photo` { `photo_id`: row.`photo_id` })
  MATCH (target: `Person` { `person_id`: row.`person_id` })
  MERGE (source)-[r: `SHARED_WITH`]->(target)
  SET r.`read_only` = toLower(trim(row.`read_only`)) IN ['1','true','yes']
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET r.`sharing_date` = datetime(row.`sharing_date`)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_11) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Photo` { `photo_id`: row.`photo_id` })
  MATCH (target: `Event` { `event_id`: row.`event_id` })
  MERGE (source)-[r: `PART_OF`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;

// New content (ADR 0021): a File that already points to another Photo now has other bytes (rotated,
// edited, or overwritten by a different picture with the same name). The new Photo gets
// REPLACES -> the old one, and the old FILE_OF is deleted, so a File always has exactly one FILE_OF.
// The old Photo is kept with its tags (Faces), even when no File points to it any more.
// See docs/cleaning-up.md, "Photos with new content". Runs before the FILE_OF load below.
// REPLACES properties:
//   file_id, scan_id    set here: the File that changed, and the scan that found the change (only on create)
//   tags_decision       'moved' | 'copied' | 'kept': the user's answer in the tagging window (ADR 0023)
//   tags_decided_on     date() of that Save
// tags_decision and tags_decided_on are written ONLY by tools/tag_photos.py (save_replaces.cypher). This load
// never touches them: MERGE matches the existing REPLACES and ON CREATE SET only runs for a new one
// (https://neo4j.com/docs/cypher-manual/current/clauses/merge/), so a re-load keeps the decision.
LOAD CSV WITH HEADERS FROM ($file_path_root + $file_12) AS row
WITH row
CALL {
  WITH row
  MATCH (f: `File` { `file_id`: row.`file_id` })-[old: `FILE_OF`]->(prev: `Photo`)
  WHERE prev.`photo_id` <> row.`photo_id`
  MATCH (new: `Photo` { `photo_id`: row.`photo_id` })
  MERGE (new)-[r: `REPLACES` { `file_id`: row.`file_id` }]->(prev)
  ON CREATE SET r.`scan_id` = row.`scan_id`
  DELETE old
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_12) AS row
WITH row
CALL {
  WITH row
  MATCH (source: `File` { `file_id`: row.`file_id` })
  MATCH (target: `Photo` { `photo_id`: row.`photo_id` })
  MERGE (source)-[r: `FILE_OF`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_13) AS row
WITH row
CALL {
  WITH row
  MATCH (source: `File` { `file_id`: row.`file_id` })
  MATCH (target: `StorageLocation` { `storage_id`: row.`storage_id` })
  MERGE (source)-[r: `STORED_ON`]->(target)
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET r.`last_date_verified` = datetime(row.`last_date_verified`)
  SET r.`last_scan_id` = row.`scan_id` // ADR 0012: the scan that last saw this File here
  REMOVE r.`missing_since_scan_id` // seen again: no longer missing (ADR 0021)
} IN TRANSACTIONS OF 10000 ROWS;

// Missing files (ADR 0020 §6, ADR 0021): Files of the scanned location inside the scan's scope that this
// scan did not see get missing_since_scan_id = this scan. An existing value is kept, so it always names the
// first scan that missed the file. Nothing is deleted. See docs/cleaning-up.md, "Missing files".
// storage_locations.csv has one row: the scanned location, its scope and scan_id.
LOAD CSV WITH HEADERS FROM ($file_path_root + $file_3) AS row
MATCH (s: `StorageLocation` { `storage_id`: row.`storage_id` })<-[r: `STORED_ON`]-(f: `File`)
WHERE (row.`scan_scope` = '.' OR f.`path` STARTS WITH row.`scan_scope` + '/')
  AND coalesce(r.`last_scan_id`, '') <> row.`scan_id`
  AND r.`missing_since_scan_id` IS NULL
SET r.`missing_since_scan_id` = row.`scan_id`;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_14) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `StorageLocation` { `storage_id`: row.`storage_id` })
  MATCH (target: `Alert` { `alert_id`: row.`alert_id` })
  MERGE (source)-[r: `CAPACITY_ALERT`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_15) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Alert` { `alert_id`: row.`alert_id` })
  MATCH (target: `File` { `file_id`: row.`file_id` })
  MERGE (source)-[r: `TRIGGERED_BY`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_16) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Suggestion` { `suggestion_id`: row.`suggestion_id` })
  MATCH (target: `Photo` { `photo_id`: row.`photo_id` })
  MERGE (source)-[r: `SUGGESTION_FOR`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_17) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Suggestion` { `suggestion_id`: row.`suggestion_id` })
  MATCH (target: `File` { `file_id`: row.`file_id` })
  MERGE (source)-[r: `REFERENCED_IN`]->(target)
} IN TRANSACTIONS OF 10000 ROWS;


// AGGREGATE recompute
// -------------------
//
// Runs after every load. Aggregates are derived from the graph, never loaded from CSV.

// Photo.person_count = number of Faces DETECTED_IN the Photo
// (same statement in restore_tags.cypher and neo4j_scripts/tag_photos/: keep all three in sync)
MATCH (p: `Photo`)
SET p.`person_count` = COUNT { (: `Face`)-[: `DETECTED_IN`]->(p) };

// Face.age_in_photo = whole years between the person's birth date and the day the photo was taken
// (ADR 0015). null when either date is missing. Recomputed here because a scan can add the date
// taken of a photo that was tagged before.
// https://neo4j.com/docs/cypher-manual/current/functions/temporal/duration/#functions-duration-between
// (same statement in restore_tags.cypher and neo4j_scripts/tag_photos/: keep all three in sync)
MATCH (f: `Face`)
OPTIONAL MATCH (f)-[: `DETECTED_IN`]->(ph: `Photo`)
OPTIONAL MATCH (f)-[: `OF_PERSON`]->(pe: `Person`)
SET f.`age_in_photo` = duration.between(pe.`birth_date`, date(ph.`datetime_taken`)).years;

// StorageLocation: file_count, photo_count, percentages (2 decimals), last_updated
MATCH (ap: `Photo`)
WITH count(ap) AS total_photos
MATCH (af: `File`)
WITH total_photos, count(af) AS total_files
MATCH (s: `StorageLocation`)
CALL (s) {
  MATCH (s)<-[: `STORED_ON`]-(f: `File`)
  OPTIONAL MATCH (f)-[: `FILE_OF`]->(p: `Photo`)
  RETURN count(f) AS fc, count(DISTINCT p) AS pc
}
SET s.`file_count` = fc,
    s.`photo_count` = pc,
    s.`photo_percentage` = CASE total_photos WHEN 0 THEN 0.0 ELSE round(pc * 100.0 / total_photos, 2) END,
    s.`file_percentage` = CASE total_files WHEN 0 THEN 0.0 ELSE round(fc * 100.0 / total_files, 2) END,
    s.`last_updated` = datetime();
