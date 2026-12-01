// delete_faces.cypher — used by tools/tag_photos.py on Save, for removed tags (ADR 0016)
// Deletes Faces and their relationships, but ONLY Faces tagged by hand (identified_by_model 'manual'):
// faces from automatic detection (Immich, later) are never deleted here.
// DETACH DELETE removes the node and its relationships: https://neo4j.com/docs/cypher-manual/current/clauses/delete/
// Returns how many were deleted; the tool cancels the Save if that is not all of them.
// Parameters: $face_ids = list of face_id
UNWIND $face_ids AS id
MATCH (f:Face {face_id: id})-[:DETECTED_IN {identified_by_model: 'manual'}]->(:Photo)
DETACH DELETE f
RETURN count(*) AS deleted
