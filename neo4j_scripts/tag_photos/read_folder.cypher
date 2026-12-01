// read_folder.cypher — used by tools/tag_photos.py (ADR 0016)
// For the image files of the opened folder: their File, its Photo, and the Photo's Faces with their Person.
// A file_id with no File node is simply not returned: the tool shows that file as "not scanned".
// Parameters: $file_ids = list of file_id (SHA-256 of storage_id/relative path, ADR 0006)
//
// [ pattern | value ] is a pattern comprehension: one list entry per match of the pattern.
// https://neo4j.com/docs/cypher-manual/current/values-and-types/lists/#cypher-pattern-comprehension
UNWIND $file_ids AS fid
MATCH (f:File {file_id: fid})-[:FILE_OF]->(p:Photo)
RETURN f.file_id AS file_id,
       f.size_bytes AS size_bytes,
       p.photo_id AS photo_id,
       [ (fa:Face)-[d:DETECTED_IN]->(p) |
         { face_id: fa.face_id,
           model: d.identified_by_model,
           person_ids: [ (fa)-[:OF_PERSON]->(pe:Person) | pe.person_id ] } ] AS faces
