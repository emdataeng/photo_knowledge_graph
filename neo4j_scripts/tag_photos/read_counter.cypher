// read_counter.cypher — used by tools/tag_photos.py when opening a folder (ADR 0018)
// The highest person_id number ever handed out. No row if the counter does not exist yet.
// Parameters: none
MATCH (c:Counter {name: 'person_id'})
RETURN c.last AS last
