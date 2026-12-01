// delete_persons.cypher — used by tools/tag_photos.py on Save (ADR 0015, 0016)
// Deletes Persons only when nothing points to them. Plain DELETE (not DETACH DELETE) would also refuse
// to delete a node that still has relationships: a second safety net.
// EXISTS { pattern }: https://neo4j.com/docs/cypher-manual/current/subqueries/existential/
// Returns how many were deleted; the tool cancels the Save if that is not all of them.
// Parameters: $person_ids = list of person_id
UNWIND $person_ids AS id
MATCH (pe:Person {person_id: id})
WHERE NOT EXISTS { (pe)--() }
DELETE pe
RETURN count(*) AS deleted
