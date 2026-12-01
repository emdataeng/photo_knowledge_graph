// read_locations.cypher — used by tools/tag_photos.py (ADR 0016)
// All storage locations, so the tool can find which one contains the opened folder (via source_ref, ADR 0010).
// Parameters: none
MATCH (s:StorageLocation)
RETURN s.storage_id AS storage_id, s.name AS name, s.source_ref AS source_ref
ORDER BY storage_id
