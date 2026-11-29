# 0007 — `file_path_root` is set at run time, not in the script

- **Status:** Accepted (2026-11-29)

## Context
The load script (now `neo4j_scripts/load.cypher`, see [0009](0009-scripts-folder-mounted-load-cypher.md))
starts with a `:param { file_path_root: 'file:///', ... }` block. Switching between `'file:///test/'`
and `'file:///real/'` would mean editing the committed file before each load, and forgetting to switch
back could load data into the wrong database.

It is not confirmed whether a `:param { ... }` map **replaces** all previously set parameters or
**adds** to them. If it replaces them, a `file_path_root` passed on the command line would be wiped.

## Decision
- Remove `file_path_root` from the script (the parameter itself is still used by `LOAD CSV`).
- Replace every `:param { ... }` map in the script with one `:param name => value` line per parameter.
  That form only sets the named parameter, so it cannot wipe `file_path_root`.
- Set `file_path_root` when running the script:
  - cypher-shell: `--param "file_path_root => 'file:///test/'"`
    (https://neo4j.com/docs/operations-manual/current/cypher-shell/)
  - Neo4j Browser: run `:param file_path_root => 'file:///real/'` first.

## Consequences
- The committed script is the same for test and real loads.
- If `file_path_root` is missing, Neo4j stops with an "expected parameter" error, so test and real
  can't be mixed up silently.
- To verify in the first test load: the `:param name => value` lines work when the script is run
  by cypher-shell.
