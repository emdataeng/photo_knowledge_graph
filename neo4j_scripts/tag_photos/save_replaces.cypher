// save_replaces.cypher — used by tools/tag_photos.py on Save (ADR 0023 §4, §5)
// Records the user's answer for each replaced photo on its REPLACES relationship:
//   tags_decision = 'moved' | 'copied' | 'kept', tags_decided_on = date() of the Save.
// Only a REPLACES with no decision yet is changed, and 'moved' only while the old Photo still has no File
// (otherwise its tags must be copied, not moved). The tool cancels the Save (nothing saved) when fewer
// REPLACES match than decisions were sent: another window decided first, or a scan gave the old Photo a File.
// The moved/copied tags themselves are written by save_faces.cypher and delete_faces.cypher in the same Save.
// Parameters: $decisions = list of {new_photo_id, old_photo_id, file_id, decision}
UNWIND $decisions AS d
MATCH (:Photo {photo_id: d.new_photo_id})-[r:REPLACES {file_id: d.file_id}]->(old:Photo {photo_id: d.old_photo_id})
WHERE r.tags_decision IS NULL
  AND (d.decision <> 'moved' OR NOT EXISTS { (old)<-[:FILE_OF]-(:File) })
SET r.tags_decision = d.decision,
    r.tags_decided_on = date()
RETURN count(*) AS saved
