// read_files.cypher — used by scan_photos.py (ADR 0021)
// The Files of one storage location inside the scan's scope, so the scanner only reads files that are
// new or changed (size or modification time differ) and can tell which ones are no longer on disk.
// Parameters: $storage_id = the location's storage_id; $scope = '.' (whole location) or a folder
//             relative to the location root, e.g. 'backup' (ADR 0019)
// modified_us = File.modified as whole microseconds since 1970-01-01 UTC, null if not set yet
// (Files loaded before ADR 0021). Temporal components:
// https://neo4j.com/docs/cypher-manual/current/values-and-types/temporal/#cypher-temporal-accessing-components-temporal-instants
MATCH (s:StorageLocation {storage_id: $storage_id})<-[:STORED_ON]-(f:File)
WHERE $scope = '.' OR f.path STARTS WITH $scope + '/'
RETURN f.path AS path, f.size_bytes AS size_bytes, f.sha256 AS sha256,
       CASE WHEN f.modified IS NULL THEN null
            ELSE f.modified.epochSeconds * 1000000 + f.modified.microsecond END AS modified_us
ORDER BY path
