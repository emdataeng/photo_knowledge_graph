// export_counters.cypher — used by tools/tag_photos.py for the backup after Save (ADR 0017, ADR 0018)
// Every Counter (today only 'person_id'), columns exactly as read by restore_tags.cypher (counters.csv).
// Parameters: none
MATCH (c:Counter)
RETURN c.name AS name,
       c.last AS last
ORDER BY name
