// =====================================================================================
// check_test_restore.cypher — checks after restoring the TEST tags fixture with restore_tags.cypher
// =====================================================================================
//
// Read-only: these queries only read the graph (MATCH ... RETURN), they change nothing.
// What is tested (roadmap Step 6D):
//   1. restore_tags.cypher puts Persons and Faces from a backup folder into the graph correctly;
//   2. Face.age_in_photo is computed correctly (load.cypher and restore_tags.cypher, ADR 0015);
//   3. tags survive a normal re-load with load.cypher (ADR 0016).
// Input: data/test/tags_fixture/ (10 persons, 18 faces, person_id counter 10), made from the test tags of
// tools/tag_photos.py; photo dates from tests/fixtures/expected.json.
//
// Order (inside the test container, password never printed; $auth = the export line below):
//   1. load.cypher           --param "file_path_root => 'file:///test/'"
//   2. restore_tags.cypher   --param "file_path_root => 'file:///test/tags_fixture/'"
//   3. this file:
//   docker exec photo_project_graph_test sh -c 'export NEO4J_USERNAME="${NEO4J_AUTH%%/*}" NEO4J_PASSWORD="${NEO4J_AUTH#*/}"; cypher-shell --format plain -f /scripts/check_test_restore.cypher'
// Same results expected after running restore_tags.cypher a second time, and after load.cypher again.
//
// Cypher basics: see the header of check_test_load.cypher.


// a) Persons, Faces and their relationships
// -----------------------------------------
// WHERE n:Person OR n:Face keeps only these two labels.
// Expected: Face 18, Person 10; then DETECTED_IN 18, OF_PERSON 18.
MATCH (n)
WHERE n:Person OR n:Face
RETURN 'a nodes' AS chk, labels(n)[0] AS label, count(*) AS n
ORDER BY label;

MATCH ()-[r:DETECTED_IN|OF_PERSON]->()
RETURN 'a rels' AS chk, type(r) AS type, count(*) AS n
ORDER BY type;


// b) Every Face is in a Photo and belongs to a Person
// ---------------------------------------------------
// EXISTS { pattern } is true when the pattern is found at least once.
// https://neo4j.com/docs/cypher-manual/current/subqueries/existential/
// A Face without DETECTED_IN means its photo_id has no Photo node (location not scanned + loaded).
// Expected: 0 and 0.
MATCH (f:Face)
RETURN 'b orphans' AS chk,
       sum(CASE WHEN NOT EXISTS { (f)-[:DETECTED_IN]->(:Photo) } THEN 1 ELSE 0 END) AS no_photo,
       sum(CASE WHEN NOT EXISTS { (f)-[:OF_PERSON]->(:Person) } THEN 1 ELSE 0 END) AS no_person;


// c) Types and fixed values
// -------------------------
// Birth dates and matching dates are days, loaded with date() (ADR 0015, 0016).
// https://neo4j.com/docs/cypher-manual/current/functions/scalar/#functions-valueType
// Expected: DATE NOT NULL 10; DATE NOT NULL 18; manual 18.
MATCH (pe:Person)
RETURN 'c birth_date' AS chk, valueType(pe.birth_date) AS type, count(*) AS n;

MATCH ()-[r:OF_PERSON]->()
RETURN 'c matching_date' AS chk, valueType(r.matching_date) AS type, count(*) AS n;

MATCH ()-[r:DETECTED_IN]->()
RETURN 'c model' AS chk, r.identified_by_model AS model, count(*) AS n;


// d) Photo.person_count (recomputed, ADR 0002)
// --------------------------------------------
// A Photo has no name; min(f.file_name) shows the first name of its Files (beach has two copies).
// Expected: beach_2019.jpg 3, city_2021.jpg 2, city_2021_resaved.jpg 0 (never tagged),
// family_2023.jpg 3, mountain_2020.jpg 2, no_exif.jpg 3, party_2022.jpg 3, phone_2024.heic 2.
MATCH (f:File)-[:FILE_OF]->(p:Photo)
WITH p, min(f.file_name) AS photo
RETURN 'd person_count' AS chk, photo, p.person_count AS person_count
ORDER BY photo;


// e) Face.age_in_photo = whole years between birth date and the day the photo was taken
// -------------------------------------------------------------------------------------
// CALL (p) { ... } runs a small subquery once per Photo p, here to get one file name for it.
// https://neo4j.com/docs/cypher-manual/current/subqueries/call-subquery/
// Expected (18 rows; ages worked out by hand from expected.json and persons.csv):
//   beach_2019.jpg (2019-07-14):    Dady finger 50, Momy finger 51, baby finger 39
//   city_2021.jpg (2021-05-20):     Brother finger 46, Dady finger 52
//   family_2023.jpg (2023-08-10):   Grama finger 72 (birthday in October not reached),
//                                   Grandpa Finger 77, Momy finger 55
//   mountain_2020.jpg (2020-02-01): Brother finger 44 (birthday in March not reached), sister finger 41
//   no_exif.jpg (no date):          Brother finger, baby finger, sister finger: null
//   party_2022.jpg (2022-12-31):    Kompis 1 42, Kompis 2 41, baby finger 42
//   phone_2024.heic (2024-04-05):   Grama finger 73, Grama2 finger 72
MATCH (pe:Person)<-[:OF_PERSON]-(f:Face)-[:DETECTED_IN]->(p:Photo)
CALL (p) {
  MATCH (fi:File)-[:FILE_OF]->(p)
  RETURN min(fi.file_name) AS photo
}
RETURN 'e age' AS chk, photo, pe.fullname AS person, f.age_in_photo AS age
ORDER BY photo, person;


// f) Names matched ignoring upper/lower case (ADR 0015)
// -----------------------------------------------------
// The tags say "Brother finger" and "brother finger", "baby finger" and "Baby finger":
// each pair must be ONE Person.
// Expected: Brother finger 3 [city_2021.jpg, mountain_2020.jpg, no_exif.jpg];
//           baby finger 3 [beach_2019.jpg, no_exif.jpg, party_2022.jpg].
MATCH (pe:Person)<-[:OF_PERSON]-(:Face)-[:DETECTED_IN]->(p:Photo)
WHERE pe.fullname IN ['Brother finger', 'baby finger']
CALL (p) {
  MATCH (fi:File)-[:FILE_OF]->(p)
  RETURN min(fi.file_name) AS photo
}
WITH pe, photo ORDER BY photo
RETURN 'f same person' AS chk, pe.fullname AS person, count(*) AS n, collect(photo) AS photos
ORDER BY person;


// g) The person_id counter (ADR 0018)
// -----------------------------------
// One Counter node per ID sequence; last = highest number ever handed out (never lowered).
// Expected: one row: person_id, 10.
MATCH (c:Counter)
RETURN 'g counter' AS chk, c.name AS name, c.last AS last;
