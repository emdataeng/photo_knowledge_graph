// read_persons.cypher — used by tools/tag_photos.py (ADR 0016)
// Every Person, with how many Faces point to it (the "Photos" column) and how many relationships it has
// in total (a person can only be deleted when nothing points to it).
// toString(date) gives 'YYYY-MM-DD'; a missing birth_date stays null.
// COUNT { pattern } counts the matches: https://neo4j.com/docs/cypher-manual/current/subqueries/count/
// Parameters: none
MATCH (pe:Person)
RETURN pe.person_id AS person_id,
       pe.fullname AS fullname,
       pe.first_name AS first_name,
       pe.last_name AS last_name,
       toString(pe.birth_date) AS birth_date,
       COUNT { (pe)<-[:OF_PERSON]-(:Face) } AS faces,
       COUNT { (pe)--() } AS links
ORDER BY person_id
