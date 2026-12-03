// read_missing.cypher — used by tools/tag_photos.py (ADR 0023 §1)
// How many Files of the opened folder's storage location a scan did not find (marked by load.cypher,
// ADR 0021). The window shows the count only and points to docs/cleaning-up.md, "Missing files".
// Parameters: $storage_id = the location's storage_id
MATCH (:StorageLocation {storage_id: $storage_id})<-[r:STORED_ON]-(:File)
WHERE r.missing_since_scan_id IS NOT NULL
RETURN count(r) AS missing
