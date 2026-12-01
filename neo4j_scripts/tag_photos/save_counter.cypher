// save_counter.cypher — used by tools/tag_photos.py, first statement of a Save with new persons (ADR 0018)
// Creates the person_id counter if missing (starting at the highest existing person_id number), then
// raises it to $highest_new. Returns the value BEFORE the change: the tool cancels the Save when a new
// person_id is not above it (another Save handed out that number meanwhile).
// Writing the node also locks it until the transaction ends, so two Saves cannot interleave here.
// Parameters: $highest_new = highest new person_id number in this Save (e.g. 11 for 'p0011')
OPTIONAL MATCH (pe:Person)
WITH max(toInteger(substring(pe.person_id, 1))) AS highest
MERGE (c:Counter {name: 'person_id'})
  ON CREATE SET c.last = coalesce(highest, 0)
WITH c, c.last AS before
SET c.last = CASE WHEN $highest_new > before THEN $highest_new ELSE before END
RETURN before
