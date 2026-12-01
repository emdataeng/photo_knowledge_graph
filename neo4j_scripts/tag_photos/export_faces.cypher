// export_faces.cypher — used by tools/tag_photos.py for the backup after Save (ADR 0017)
// The Faces tagged by hand (DETECTED_IN identified_by_model 'manual'): the ones this tool owns (ADR 0016).
// Columns exactly as read by restore_tags.cypher (faces.csv). Sorted: an unchanged graph gives an identical file.
// toString(false) gives 'false'; restore_tags.cypher reads 'true'/'false'.
// accessories is read as a map key of properties(f): while no Face has it yet, f.accessories would make
// Neo4j warn "property key does not exist" on every backup.
// https://neo4j.com/docs/cypher-manual/current/functions/scalar/#functions-properties
// Parameters: none
MATCH (f:Face)-[:DETECTED_IN {identified_by_model: 'manual'}]->(:Photo)
RETURN DISTINCT f.face_id AS face_id,
       properties(f).accessories AS accessories,
       toString(f.person_of_interest) AS person_of_interest
ORDER BY face_id
