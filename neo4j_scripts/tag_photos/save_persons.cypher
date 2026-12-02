// save_persons.cypher — used by tools/tag_photos.py on Save (ADR 0015, 0016)
// Creates or updates Persons. birth_date is a day: date('1985-03-02').
// A null last_name or birth_date removes the property (same result as restore_tags.cypher with an empty cell).
// https://neo4j.com/docs/cypher-manual/current/functions/temporal/#functions-date
// https://neo4j.com/docs/cypher-manual/current/clauses/set/#set-remove-a-property
// Parameters: $persons = list of {person_id, fullname, first_name, last_name (or null),
//                                 birth_date ('YYYY-MM-DD' or null)}
UNWIND $persons AS p
MERGE (pe:Person {person_id: p.person_id})
SET pe.fullname = p.fullname,
    pe.first_name = p.first_name,
    pe.last_name = p.last_name,
    pe.birth_date = date(p.birth_date)
