// read_locations.cypher — used by scan_photos.py (ADR 0020)
// All storage locations in the graph, for the location-name check before a scan (ADR 0010):
// warn when this name had another source_ref, or this source_ref had another name.
// Parameters: none
MATCH (s:StorageLocation)
RETURN s.storage_id AS storage_id, s.name AS name, s.source_ref AS source_ref
ORDER BY storage_id
