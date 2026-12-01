// export_of_person.cypher — used by tools/tag_photos.py for the backup after Save (ADR 0017)
// (Face)-[:OF_PERSON]->(Person) for the Faces tagged by hand ('manual', ADR 0016).
// Columns exactly as read by restore_tags.cypher (of_person.csv). Sorted: an unchanged graph gives an identical file.
// toString(date) gives 'YYYY-MM-DD'. EXISTS { pattern }: https://neo4j.com/docs/cypher-manual/current/subqueries/existential/
// Parameters: none
MATCH (f:Face)-[o:OF_PERSON]->(pe:Person)
WHERE EXISTS { (f)-[:DETECTED_IN {identified_by_model: 'manual'}]->(:Photo) }
RETURN f.face_id AS face_id,
       pe.person_id AS person_id,
       toString(o.matching_date) AS matching_date
ORDER BY face_id, person_id
