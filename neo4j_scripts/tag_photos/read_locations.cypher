// read_locations.cypher — used by tools/tag_photos.py (ADR 0016)
// All storage locations, so the tool can find which one contains the opened folder (via source_ref, ADR 0010).
// type: passed back to the scanner by the Scan button, so a re-scan keeps the location's type (ADR 0022).
// Parameters: none
MATCH (s:StorageLocation)
RETURN s.storage_id AS storage_id, s.name AS name, s.source_ref AS source_ref, s.type AS type
ORDER BY storage_id
