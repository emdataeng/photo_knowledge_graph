// export_persons.cypher — used by tools/tag_photos.py for the backup after Save (ADR 0017)
// Every Person, columns exactly as read by restore_tags.cypher (persons.csv).
// Sorted, so an unchanged graph gives an identical file (unchanged backups are skipped).
// toString(date) gives 'YYYY-MM-DD'; a missing value is null and becomes an empty cell.
// https://neo4j.com/docs/cypher-manual/current/functions/string/#functions-tostring
// Parameters: none
MATCH (pe:Person)
RETURN pe.person_id AS person_id,
       pe.fullname AS fullname,
       pe.first_name AS first_name,
       pe.last_name AS last_name,
       toString(pe.birth_date) AS birth_date
ORDER BY person_id
