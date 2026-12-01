// recompute_person_count.cypher — used by tools/tag_photos.py at the end of a Save (ADR 0002)
// Same statement as in load.cypher and restore_tags.cypher: keep all three in sync.
// Photo.person_count = number of Faces DETECTED_IN the Photo.
// Parameters: none
MATCH (p:Photo)
SET p.person_count = COUNT { (:Face)-[:DETECTED_IN]->(p) }
