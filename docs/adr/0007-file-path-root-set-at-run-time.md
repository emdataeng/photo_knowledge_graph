# 0007 — `file_path_root` is set at run time, not in the script

- **Status:** **Proposed**

## Context
`schema.cypher` starts with a `:param { file_path_root: 'file:///', ... }` block. Switching between
`'file:///test/'` and `'file:///real/'` would mean editing the committed file before each load.

## Decision (proposed)
- Remove `file_path_root` from the `:param` block (the parameter itself is kept).
- Set it when running the script:
  - cypher-shell: `--param "file_path_root => 'file:///test/'"`
    (https://neo4j.com/docs/operations-manual/current/cypher-shell/)
  - Neo4j Browser: run `:param file_path_root => 'file:///real/'` first.
- If it is missing, Neo4j stops with an "expected parameter" error, so test and real can't be
  mixed up silently.

## To verify before accepting
Whether the script's `:param { ... }` map **replaces** previously set parameters or **adds** to them.
If it replaces them, move the remaining file names into separate `:param name => value` lines or
otherwise keep `file_path_root` from being wiped.
