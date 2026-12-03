# Cypher queries for exploring the graph in Neo4j Browser

All queries here are **read-only** (`MATCH ... RETURN`): they change nothing.

## Where to run them

| Database | Start the container | Browser URL |
|---|---|---|
| Test (`neo4j-test`) | `docker compose --profile test up -d neo4j-test` | http://localhost:7475 |
| Real (`neo4j-real`) | `docker compose up -d neo4j-real` | http://localhost:7474 |

Log in with the user name and password from `NEO4J_AUTH` in `.env` (format `user/password`).
Paste a query into the editor at the top and press **Ctrl+Enter** (or the ▶ button).
Browser manual: https://neo4j.com/docs/browser/

**Graph or table?** The Browser draws a graph when the query returns nodes, relationships or
paths (`RETURN p` where `p = (...)-[...]->(...)`). When it returns plain values
(`RETURN f.path, count(*)`) it shows a table. Click a node to see its properties; double-click
it to expand its neighbours.

The examples use values from the test fixtures (`fixtures`, `beach_2019.jpg`, 2019). On the real
database, replace them with your own.

---

## 1. Overview

### 1.1 Any 25 relationships with their nodes
```cypher
MATCH p = ()-[]->()
RETURN p
LIMIT 25;
```
`p = ...` names the whole path (start node, relationship, end node) so it can be returned and drawn.
`LIMIT` keeps the picture small. https://neo4j.com/docs/cypher-manual/current/patterns/

### 1.2 The model itself (labels and relationship types)
```cypher
CALL db.schema.visualization();
```
Draws one node per label and one arrow per relationship type that exists in the data:
a map of the model, not of the data.
https://neo4j.com/docs/operations-manual/current/procedures/#procedure_db_schema_visualization

### 1.3 How many of each (table)
```cypher
MATCH (n)
RETURN labels(n)[0] AS label, count(*) AS n
ORDER BY label;
```

---

## 2. Storage locations, Files and Photos

### 2.1 Everything stored in one location
```cypher
MATCH p = (:Photo)<-[:FILE_OF]-(:File)-[:STORED_ON]->(:StorageLocation {storage_id: 'fixtures'})
RETURN p;
```
Each path is Photo ← File → StorageLocation. `{storage_id: 'fixtures'}` is a shortcut for
`WHERE s.storage_id = 'fixtures'`. List your location IDs with
`MATCH (s:StorageLocation) RETURN s.storage_id, s.name;`.

### 2.2 Duplicates: Photos with more than one File
```cypher
MATCH (ph:Photo)
WHERE COUNT { (ph)<-[:FILE_OF]-(:File) } > 1
MATCH p = (ph)<-[:FILE_OF]-(:File)-[:STORED_ON]->(:StorageLocation)
RETURN p;
```
`COUNT { pattern }` counts how often the pattern matches for this Photo.
https://neo4j.com/docs/cypher-manual/current/subqueries/count/

### 2.3 Photos stored in more than one location
```cypher
MATCH (ph:Photo)<-[:FILE_OF]-(:File)-[:STORED_ON]->(s:StorageLocation)
WITH ph, count(DISTINCT s) AS locations
WHERE locations > 1
MATCH p = (ph)<-[:FILE_OF]-(:File)-[:STORED_ON]->(:StorageLocation)
RETURN p;
```
Empty until at least two locations are loaded. `WITH` groups the rows per Photo before filtering.
https://neo4j.com/docs/cypher-manual/current/clauses/with/

### 2.4 One file and everything around it
```cypher
MATCH (:File {file_name: 'beach_2019.jpg'})-[:FILE_OF]->(ph:Photo)
WITH DISTINCT ph
MATCH p = (ph)-[*1..2]-()
RETURN p;
```
`file_name` is not unique (copies in other folders have the same name), so `WITH DISTINCT ph`
keeps each Photo once; without it every path would be returned twice. `[*1..2]` follows 1 or 2 relationships in any direction (no arrow), so this shows the Photo, all
its Files, and their locations. https://neo4j.com/docs/cypher-manual/current/patterns/variable-length-patterns/

### 2.5 Files of a location as a table, largest first
```cypher
MATCH (f:File)-[:STORED_ON]->(:StorageLocation {storage_id: 'fixtures'})
RETURN f.path, f.size_bytes, f.date_time_created
ORDER BY f.size_bytes DESC;
```

---

## 3. Photos by date and place

### 3.1 Photos taken in one year
```cypher
MATCH p = (:File)-[:FILE_OF]->(ph:Photo)
WHERE ph.datetime_taken.year = 2019
RETURN p;
```
`.year` reads one component of a date/time value.
https://neo4j.com/docs/cypher-manual/current/values-and-types/temporal/#cypher-temporal-accessing-components-temporal-instants

### 3.2 Photos without a date taken
```cypher
MATCH p = (:File)-[:FILE_OF]->(ph:Photo)
WHERE ph.datetime_taken IS NULL
RETURN p;
```
A missing EXIF value is stored as no property at all, which reads as `null`.

### 3.3 Photos without GPS
```cypher
MATCH p = (:File)-[:FILE_OF]->(ph:Photo)
WHERE ph.latitude IS NULL OR ph.longitude IS NULL
RETURN p;
```

### 3.4 Photos in the southern or western hemisphere (table)
```cypher
MATCH (f:File)-[:FILE_OF]->(ph:Photo)
WHERE ph.latitude < 0 OR ph.longitude < 0
RETURN f.path, ph.latitude, ph.longitude, ph.datetime_taken;
```

---

## 4. People and faces

Persons and tags are written by the tagging window (`tools/tag_photos.py`) or restored from a backup with
`restore_tags.cypher` (test data: `data/test/tags_fixture/`, 10 persons, 18 faces). These return nothing before that.

### 4.1 People with the Photos they appear in
```cypher
MATCH p = (:Person)<-[:OF_PERSON]-(:Face)-[:DETECTED_IN]->(:Photo)
RETURN p
LIMIT 50;
```

### 4.2 Photos with two or more people
```cypher
MATCH (ph:Photo)
WHERE ph.person_count >= 2
MATCH p = (:Person)<-[:OF_PERSON]-(:Face)-[:DETECTED_IN]->(ph)
RETURN p;
```
`person_count` is recomputed at the end of every load (`load.cypher`, AGGREGATE block) and by every Save in
the tagging window.

### 4.3 Check: Faces not linked to a Photo or a Person (should be empty)
```cypher
MATCH (fa:Face)
WHERE NOT EXISTS { (fa)-[:DETECTED_IN]->(:Photo) }
   OR NOT EXISTS { (fa)-[:OF_PERSON]->(:Person) }
RETURN fa.face_id AS face_id,
       EXISTS { (fa)-[:DETECTED_IN]->(:Photo) } AS has_photo,
       EXISTS { (fa)-[:OF_PERSON]->(:Person) } AS has_person;
```
Every Face is in exactly one Photo and is exactly one Person
([ADR 0015](adr/0015-persons-and-faces-from-manual-tags.md)), so this must return no rows. A row means the graph
was changed outside the tagging window. `EXISTS { pattern }` is true when the pattern has at least one match.
https://neo4j.com/docs/cypher-manual/current/subqueries/existential/

### 4.4 Persons in no photo (table)
```cypher
MATCH (pe:Person)
WHERE NOT EXISTS { (pe)<-[:OF_PERSON]-(:Face) }
RETURN pe.person_id AS person_id, pe.fullname AS fullname, pe.birth_date AS birth_date
ORDER BY person_id;
```
The persons the Persons tab shows with `0 ⚠`. Delete them in the tagging window (Delete person), not with a query:
the birth date may be the only copy.

### 4.5 Persons without a birth date (table)
```cypher
MATCH (pe:Person)
WHERE pe.birth_date IS NULL
RETURN pe.person_id AS person_id, pe.fullname AS fullname,
       COUNT { (pe)<-[:OF_PERSON]-(:Face) } AS photos
ORDER BY photos DESC, person_id;
```
Their Faces have no `age_in_photo`. Most photos first: those are worth filling in first (Persons tab). Empty on the
test data (all 10 test persons have a birth date).
