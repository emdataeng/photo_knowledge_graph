// read_folder.cypher — used by tools/tag_photos.py (ADR 0016)
// For the image files of the opened folder: their File, its Photo, and the Photo's Faces with their Person.
// A file_id with no File node is simply not returned: the tool shows that file as "not scanned".
// Parameters: $file_ids = list of file_id (SHA-256 of storage_id/relative path, ADR 0006)
//
// [ pattern | value ] is a pattern comprehension: one list entry per match of the pattern.
// https://neo4j.com/docs/cypher-manual/current/values-and-types/lists/#cypher-pattern-comprehension
//
// replaces (ADR 0023 §2): the Photo's REPLACES with no tags_decision yet whose old Photo has manual tags, i.e.
// the replacements the user still has to decide. old_has_file decides "move" (false) or "copy" (true) the tags.
// EXISTS { pattern } is true when the pattern has a match:
// https://neo4j.com/docs/cypher-manual/current/subqueries/existential/
UNWIND $file_ids AS fid
MATCH (f:File {file_id: fid})-[:FILE_OF]->(p:Photo)
RETURN f.file_id AS file_id,
       f.size_bytes AS size_bytes,
       p.photo_id AS photo_id,
       [ (fa:Face)-[d:DETECTED_IN]->(p) |
         { face_id: fa.face_id,
           model: d.identified_by_model,
           person_ids: [ (fa)-[:OF_PERSON]->(pe:Person) | pe.person_id ] } ] AS faces,
       [ (p)-[r:REPLACES]->(old:Photo)
           WHERE r.tags_decision IS NULL
             AND EXISTS { (:Face)-[:DETECTED_IN {identified_by_model: 'manual'}]->(old) } |
         { file_id: r.file_id,
           old_photo_id: old.photo_id,
           old_has_file: EXISTS { (old)<-[:FILE_OF]-(:File) },
           old_person_ids: [ (fa:Face)-[:DETECTED_IN {identified_by_model: 'manual'}]->(old) |
                             [ (fa)-[:OF_PERSON]->(pe:Person) | pe.person_id ][0] ] } ] AS replaces
