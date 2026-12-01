# Relate notes (Milestone 0 findings)

Checked on 2026-12-01 with `relate-db` 1.5.0, Python 3.14.3, macOS. Docs: https://relatedb.ai/docs

**Verdict: the design works as sketched.** Persistence, variable-length paths, full-text search and vector search all run in-process from Python.

The throwaway spike scripts have been deleted; the working snippets below are what they proved. CLI help is saved in [relate-cli-help.txt](relate-cli-help.txt).

Each item below is marked **[tested]** (run here) or **[docs]** (read, not run).

## Install

- [tested] `pip install relate-db`, then `import relate`. Docs say Python 3.9+.
- [tested] The wheel contains **no `relate` CLI binary**.
- [docs] The CLI is installed separately: `curl -sSfL https://relatedb.ai/install.sh | bash` (installs to `~/.local/bin`, verifies release signature and SHA-256).
- [tested] Installer reviewed, then run: relate v1.5.0 (darwin/arm64), signature and checksum passed. No `sudo`.
- [tested] `relate telemetry status` reports anonymous usage metrics **enabled by default**; `relate telemetry off` disables them.

## Python API

```python
with relate.connect("data/tremlo.rl") as conn:           # creates the file if missing
    conn.execute("MERGE (n:Service:Node {id:$id}) SET n += $props",
                 {"id": "checkout", "props": {"name": "checkout"}})

ro = relate.connect("data/tremlo.rl", read_only=True)    # missing store is not created
rows = [r.data() for r in ro.execute("MATCH (n) RETURN n.id AS id").fetchall()]
one  = ro.execute("MATCH (n {id:$id}) RETURN n", {"id": "checkout"}).single()

conn.autocommit = False   # transaction: execute(...), then commit() or rollback()
```

- [tested] Parameters, `commit`, `rollback`, reopen in a new process.
- [tested] Read-only writes raise `OperationalError` (`WriteOnReadOnlyAccessDatabase`).
- [docs] One writer per store (`OperationalError: storage locked`); a connection is bound to its thread.

### Paths

```python
p = row["p"]                    # relate.Path; len(p) == number of relationships
p.nodes                         # relate.Node: .id (int), .labels, node["id"] is OUR string id
p.relationships                 # relate.Relationship: .type, .start_node, .end_node
by_internal = {n.id: n["id"] for n in p.nodes}
src = by_internal[p.relationships[0].start_node]   # start_node/end_node are internal ints
```

- [tested] Node order follows the pattern as written, so a reverse (`<-`) match starts at the target. Use `start_node`/`end_node` for edge direction.
- [tested] Alternative inside Cypher: `[n IN nodes(p) | n.id]`, `[r IN relationships(p) | [startNode(r).id, type(r), endNode(r).id]]`.

## Cypher support

All [tested]: `MERGE` (idempotent for nodes and edges), `SET n += $map`, `*1..5`, `*0..6`, `*3`, `[:A|B|C*1..6]`, reverse direction, `length(p)`, `ORDER BY`, `OPTIONAL MATCH`, `collect(DISTINCT p)`, `CASE`, ISO-8601 string comparison (`c.ts >= $since`).

```cypher
CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:Node) REQUIRE n.id IS UNIQUE
```

- [tested] Violation raises `IntegrityError`.
- [docs] Traversals above 500 hops are refused by default. Irrelevant at our depth of 6.
- No BFS fallback is needed.

## Search

```cypher
CREATE FULLTEXT INDEX node_text IF NOT EXISTS FOR (n:Node) ON EACH [n.name, n.description]

MATCH (n) SEARCH n IN (FULLTEXT INDEX node_text FOR $q LIMIT 5) SCORE AS score
RETURN n.id AS id, score
```

- [tested] BM25 scores. Fuzzy `term~` works. The index survives a read-only reopen.
- [tested] Multi-label form `FOR (n:Service|Resource|DataStore)` also works.
- [tested] On a 4-node set: `checkout 502s` → `checkout`; `payments firewall` → `sg-payments` first. **Re-check on the full sample graph.**
- [docs] Query syntax treats `AND`/`OR`/`NOT`, `*`, `?`, `~`, `^`, `prop:` as operators, so user text should be sanitised.

### Vector

```cypher
CREATE VECTOR INDEX vec FOR (n:Node) ON (n.embedding)
OPTIONS {indexConfig: {`vector.dimensions`: 3, `vector.similarity_function`: 'cosine'}}

MATCH (n:Node) SEARCH n IN (VECTOR INDEX vec FOR $v LIMIT 2) SCORE AS score RETURN n.id, score
```

- [tested] Works with hand-written vectors.
- Relate was given the vectors; we found no built-in embedding step, so offline embeddings would need an extra model. **Decision: full-text only; vector stays a stretch.**

## MCP

```bash
relate serve --mcp stdio --database /abs/path/data/tremlo.rl --read-only
```

All [tested] by sending JSON-RPC over stdin:

- Server `relate-mcp` 1.5.0, protocol `2024-11-05`.
- Read-only mode lists `read_cypher` (argument: `statement`) and `get_schema`.
- `read_cypher` runs variable-length path queries.
- A `CREATE` through `read_cypher` is refused; `write_cypher` is an unknown tool. The `.rl` file hash was unchanged.
- `--read-only` goes after `serve`.
- Not yet tested inside Claude Desktop or Claude Code (Milestone 6).

## WASM

- [docs] `@relate/relate-wasm` supports only `:memory:` and `opfs://` stores. It **cannot open a `.rl` file**.

## Gotchas / deviations from DESIGN.md

| DESIGN.md | Finding | Adaptation |
|---|---|---|
| Unique `id` per label (§7.3) | A constraint is tied to one label | Give every node a shared `:Node` label; one global constraint and one full-text index on it |
| Full-text on Service/Resource/DataStore (§7.3) | `:Node` index also covers Pipeline/Change/Control | Filter by label in `find_node`, or use the multi-label index |
| `MATCH (x {id: $id})` (§10) | Works | Prefer `(x:Node {id: $id})` |
| `pip install` is enough for MCP (§11.3) | CLI is a separate install | README lists it as an optional step for MCP only |
| WASM web view (§5, §11.4) | Cannot open `.rl` | Drop the stretch; use exported `graph.json` |
