// recompute_ages.cypher — used by tools/tag_photos.py at the end of a Save (ADR 0015)
// Same statement as in load.cypher and restore_tags.cypher: keep all three in sync.
// Face.age_in_photo = whole years between the person's birth date and the day the photo was taken;
// null when either date is missing. All Faces: a changed birth date affects every photo of that person.
// https://neo4j.com/docs/cypher-manual/current/functions/temporal/duration/#functions-duration-between
// Parameters: none
MATCH (f:Face)
OPTIONAL MATCH (f)-[:DETECTED_IN]->(ph:Photo)
OPTIONAL MATCH (f)-[:OF_PERSON]->(pe:Person)
SET f.age_in_photo = duration.between(pe.birth_date, date(ph.datetime_taken)).years
