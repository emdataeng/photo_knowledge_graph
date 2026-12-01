// export_detected_in.cypher — used by tools/tag_photos.py for the backup after Save (ADR 0017)
// (Face)-[:DETECTED_IN]->(Photo) for the Faces tagged by hand ('manual', ADR 0016).
// Columns exactly as read by restore_tags.cypher (detected_in.csv). Sorted: an unchanged graph gives an identical file.
// Parameters: none
MATCH (f:Face)-[d:DETECTED_IN {identified_by_model: 'manual'}]->(p:Photo)
RETURN f.face_id AS face_id,
       p.photo_id AS photo_id,
       d.identified_by_model AS identified_by_model
ORDER BY face_id, photo_id
