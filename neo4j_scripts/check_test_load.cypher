// =====================================================================================
// check_test_load.cypher — checks after loading the TEST fixtures (data/test) with load.cypher
// =====================================================================================
//
// Read-only: these queries only read the graph (MATCH ... RETURN), they change nothing.
// Expected values come from tests/fixtures/expected.json (9 Files, 8 Photos).
//
// Run (inside the test container, password never printed):
//   docker exec photo_project_graph_test sh -c 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"; cypher-shell --format plain -f /scripts/check_test_load.cypher'
//
// Cypher basics used below (Cypher manual: https://neo4j.com/docs/cypher-manual/current/):
//   (n)              a node; "n" is a variable name we choose
//   (n:Photo)        a node with the label Photo
//   ()-[r]->()       a relationship r between two nodes; the arrow gives its direction
//   [r:STORED_ON]    a relationship of type STORED_ON
//   n.latitude       the property "latitude" of node n (null if the node doesn't have it)
//   MATCH            find parts of the graph that fit the pattern
//                    https://neo4j.com/docs/cypher-manual/current/clauses/match/
//   RETURN           what to show; 'text' AS chk just labels each result so you know which check it is
//   count(*)         number of rows; any non-aggregated value next to it becomes a "group by"
//                    https://neo4j.com/docs/cypher-manual/current/functions/aggregating/
//   ;                ends one query; each query prints its own small table


// a) Nodes per label
// ------------------
// Finds every node, takes its first label, and counts nodes per label.
// labels(n) returns the list of labels of n; [0] takes the first one.
// https://neo4j.com/docs/cypher-manual/current/functions/list/#functions-labels
// Expected: File 9, Photo 8, StorageLocation 1. No other labels (the hand-made CSVs are empty).
// After restore_tags.cypher (Step 6D) also Face 18 and Person 10: checked in check_test_restore.cypher.
MATCH (n)
RETURN 'a nodes' AS chk, labels(n)[0] AS label, count(*) AS n
ORDER BY label;


// b) Relationships per type
// -------------------------
// Finds every relationship and counts them per type. type(r) returns the type name.
// https://neo4j.com/docs/cypher-manual/current/functions/scalar/#functions-type
// Expected: FILE_OF 9 (every File points to its Photo), STORED_ON 9 (every File to its location).
MATCH ()-[r]->()
RETURN 'b rels' AS chk, type(r) AS type, count(*) AS n
ORDER BY type;


// c) StorageLocation and its recomputed aggregates
// ------------------------------------------------
// Shows the one location and the values the AGGREGATE block at the end of load.cypher computed
// (ADR 0002). "IS NOT NULL" gives true/false, so we just check last_updated was set.
// Expected: fixtures, test:fixtures, file_count 9, photo_count 8, 100.0, 100.0, true.
MATCH (s:StorageLocation)
RETURN 'c location' AS chk, s.storage_id, s.source_ref, s.file_count, s.photo_count,
       s.photo_percentage, s.file_percentage, s.last_updated IS NOT NULL AS has_last_updated;


// d) Duplicates: Photos with more than one File
// ---------------------------------------------
// COUNT { pattern } counts how many times the pattern matches for this Photo; here: how many
// Files point FILE_OF to it. WHERE keeps only Photos with more than one.
// https://neo4j.com/docs/cypher-manual/current/subqueries/count/
// The [ (p)<-[:FILE_OF]-(f) | f.path ] part is a "pattern comprehension": it builds a list of the
// paths of those Files. https://neo4j.com/docs/cypher-manual/current/values-and-types/lists/#cypher-pattern-comprehension
// Expected: one Photo (beach_2019), with paths beach_2019.jpg and backup/beach_2019.jpg.
MATCH (p:Photo)
WHERE COUNT { (p)<-[:FILE_OF]-(:File) } > 1
RETURN 'd duplicates' AS chk, p.datetime_taken, [ (p)<-[:FILE_OF]-(f:File) | f.path ] AS paths;


// e) No empty strings (roadmap 5D.5)
// ----------------------------------
// An empty CSV cell must arrive as null (no property), not as '' (an empty text), otherwise
// e.g. datetime('') would fail and "IS NULL" checks would miss it.
// keys(n) is the list of property names of n; UNWIND turns that list into one row per name.
// https://neo4j.com/docs/cypher-manual/current/clauses/unwind/
// WITH passes rows on to the next part of the query, here with a filter (WHERE).
// https://neo4j.com/docs/cypher-manual/current/clauses/with/
// The count is taken first (WITH count(*) AS n) and the label added afterwards: if the label were
// next to count(*), Cypher would treat it as a "group by" value, and with zero matching rows there
// would be zero groups, so nothing would be printed at all.
// Expected: n = 0 for both.
MATCH (n)
UNWIND keys(n) AS k
WITH n, k WHERE n[k] = ''
WITH count(*) AS n
RETURN 'e empty node props' AS chk, n;

MATCH ()-[r]->()
UNWIND keys(r) AS k
WITH r, k WHERE r[k] = ''
WITH count(*) AS n
RETURN 'e empty rel props' AS chk, n;


// f) Missing EXIF values became null
// ----------------------------------
// CASE WHEN ... THEN 1 ELSE 0 END turns a true/false test into 1/0; sum() adds them up.
// https://neo4j.com/docs/cypher-manual/current/queries/case/
// Expected: no_date 1 (no_exif), no_lat 2 and no_lon 2 (no_exif, party_2022).
MATCH (p:Photo)
RETURN 'f nulls' AS chk,
       sum(CASE WHEN p.datetime_taken IS NULL THEN 1 ELSE 0 END) AS no_date,
       sum(CASE WHEN p.latitude IS NULL THEN 1 ELSE 0 END) AS no_lat,
       sum(CASE WHEN p.longitude IS NULL THEN 1 ELSE 0 END) AS no_lon;


// g) South/west coordinates are negative
// --------------------------------------
// {file_name: '...'} inside the node pattern is a shortcut for WHERE f.file_name = '...'.
// Then follow FILE_OF from that File to its Photo.
// Expected: latitude -34.603611, longitude -58.381667, datetime 2023-08-10T14:00:00Z
// (the Z = UTC: the fixture has no time-zone offset, so Neo4j stores it as UTC).
MATCH (f:File {file_name: 'family_2023.jpg'})-[:FILE_OF]->(p:Photo)
RETURN 'g south/west' AS chk, p.latitude, p.longitude, p.datetime_taken;


// h) Every STORED_ON has the scan_id of the loaded scan (roadmap 5D.7, ADR 0012)
// -----------------------------------------------------------------------------
// Groups the relationships by last_scan_id. Expected: one row, the scan_id from
// data/test/scan_manifest.json, with n = 9.
MATCH ()-[r:STORED_ON]->()
RETURN 'h scan id' AS chk, r.last_scan_id, count(*) AS n;


// i) Data types were converted
// ----------------------------
// CSV values are always text; load.cypher converts them (toInteger, datetime, toFloat).
// valueType() shows the type actually stored.
// https://neo4j.com/docs/cypher-manual/current/functions/scalar/#functions-valueType
// Expected: INTEGER NOT NULL, ZONED DATETIME NOT NULL, n = 9.
MATCH (f:File)
RETURN 'i types' AS chk, valueType(f.size_bytes) AS size_type,
       valueType(f.date_time_created) AS created_type, count(*) AS n;


// j) Scan properties of the StorageLocation (ADR 0020)
// ----------------------------------------------------
// After a whole scan of the fixtures and its load. last_scan_id and last_full_scan_id are the scan_id in
// data/test/scan_manifest.json; first_scan_id is the first scan ever loaded into this database
// (same as last_scan_id only if the database was empty). A scoped scan changes last_scan_id, last_scan_scope
// and last_scan_date, but keeps first_scan_id and last_full_scan_id.
// Expected: last_scan_scope '.', last_is_full true, has_first true, date type ZONED DATETIME NOT NULL.
MATCH (s:StorageLocation)
RETURN 'j scans' AS chk, s.last_scan_id, s.last_scan_scope,
       s.last_full_scan_id = s.last_scan_id AS last_is_full, s.first_scan_id IS NOT NULL AS has_first,
       valueType(s.last_scan_date) AS date_type;


// k) Incremental scan and clean-up marks (ADR 0021, docs/cleaning-up.md)
// ----------------------------------------------------------------------
// Every File has its modification time (the scanner compares it to skip unchanged files), and points to
// exactly one Photo. In the fixture state nothing is missing and nothing was replaced.
// COUNT { } counts pattern matches: https://neo4j.com/docs/cypher-manual/current/subqueries/count/
// Expected: no_modified 0, modified_type ZONED DATETIME NOT NULL, not_one_file_of 0, missing 0, replaces 0.
MATCH (f:File)
WITH sum(CASE WHEN f.modified IS NULL THEN 1 ELSE 0 END) AS no_modified,
     collect(DISTINCT valueType(f.modified)) AS modified_types,
     sum(CASE WHEN COUNT { (f)-[:FILE_OF]->() } <> 1 THEN 1 ELSE 0 END) AS not_one_file_of
RETURN 'k incremental' AS chk, no_modified, modified_types, not_one_file_of,
       COUNT { ()-[r:STORED_ON]->() WHERE r.missing_since_scan_id IS NOT NULL } AS missing,
       COUNT { ()-[:REPLACES]->() } AS replaces;
