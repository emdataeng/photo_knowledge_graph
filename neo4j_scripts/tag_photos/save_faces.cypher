// save_faces.cypher — used by tools/tag_photos.py on Save, for added tags (ADR 0015, 0016)
// One Face per person per photo: (Face)-[:DETECTED_IN {identified_by_model: 'manual'}]->(Photo)
// and (Face)-[:OF_PERSON {matching_date}]->(Person). matching_date and person_of_interest are only set
// when the Face is created (ON CREATE): https://neo4j.com/docs/cypher-manual/current/clauses/merge/
// A Photo or Person that does not exist gives no row; the tool cancels the Save if the count is short.
// Parameters: $faces = list of {face_id, photo_id, person_id}
UNWIND $faces AS t
MATCH (p:Photo {photo_id: t.photo_id})
MATCH (pe:Person {person_id: t.person_id})
MERGE (f:Face {face_id: t.face_id})
  ON CREATE SET f.person_of_interest = false
MERGE (f)-[d:DETECTED_IN]->(p)
SET d.identified_by_model = 'manual'
MERGE (f)-[o:OF_PERSON]->(pe)
  ON CREATE SET o.matching_date = date()
RETURN count(*) AS saved
