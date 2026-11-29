// Parameters
// ----------
// file_path_root is NOT set here. Pass it when running the script (ADR 0007):
//   cypher-shell: --param "file_path_root => 'file:///test/'"   (or 'file:///real/')
//   Neo4j Browser: run  :param file_path_root => 'file:///test/'  first.
// One ':param name => value' line per parameter: this form only sets that one parameter,
// so it cannot wipe a file_path_root set beforehand.
// https://neo4j.com/docs/operations-manual/current/cypher-shell/
// https://neo4j.com/docs/operations-manual/current/configuration/file-locations/
:param file_0 => 'files.csv';
:param file_1 => 'persons.csv';
:param file_2 => 'photos.csv';
:param file_3 => 'storage_locations.csv';
:param file_4 => 'events.csv';
:param file_5 => 'faces.csv';
:param file_6 => 'alerts.csv';
:param file_7 => 'suggestions.csv';
:param file_8 => 'detected_in.csv';
:param file_9 => 'of_person.csv';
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
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_1) AS row
WITH row
WHERE NOT row.`person_id` IN $idsToSkip AND NOT row.`person_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Person` { `person_id`: row.`person_id` })
  SET n.`person_id` = row.`person_id`
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET n.`birth_date` = datetime(row.`birth_date`)
  SET n.`last_name` = row.`last_name`
  SET n.`first_name` = row.`first_name`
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

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_5) AS row
WITH row
WHERE NOT row.`face_id` IN $idsToSkip AND NOT row.`face_id` IS NULL
CALL {
  WITH row
  MERGE (n: `Face` { `face_id`: row.`face_id` })
  SET n.`face_id` = row.`face_id`
  SET n.`accessories` = row.`accessories`
  SET n.`age_in_photo` = toInteger(trim(row.`age_in_photo`))
  SET n.`person_of_interest` = toLower(trim(row.`person_of_interest`)) IN ['1','true','yes']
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
LOAD CSV WITH HEADERS FROM ($file_path_root + $file_8) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Face` { `face_id`: row.`face_id` })
  MATCH (target: `Photo` { `photo_id`: row.`photo_id` })
  MERGE (source)-[r: `DETECTED_IN`]->(target)
  SET r.`identified_by_model` = row.`identified_by_model`
} IN TRANSACTIONS OF 10000 ROWS;

LOAD CSV WITH HEADERS FROM ($file_path_root + $file_9) AS row
WITH row 
CALL {
  WITH row
  MATCH (source: `Face` { `face_id`: row.`face_id` })
  MATCH (target: `Person` { `person_id`: row.`person_id` })
  MERGE (source)-[r: `OF_PERSON`]->(target)
  // Your script contains the datetime datatype. Our app attempts to convert dates to ISO 8601 date format before passing them to the Cypher function.
  // This conversion cannot be done in a Cypher script load. Please ensure that your CSV file columns are in ISO 8601 date format to ensure equivalent loads.
  SET r.`matching_date` = datetime(row.`matching_date`)
} IN TRANSACTIONS OF 10000 ROWS;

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
} IN TRANSACTIONS OF 10000 ROWS;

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
MATCH (p: `Photo`)
SET p.`person_count` = COUNT { (: `Face`)-[: `DETECTED_IN`]->(p) };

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
