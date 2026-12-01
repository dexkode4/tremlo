"""Relate connection, schema and upsert helpers.

Every node carries a shared `:Node` label (so one uniqueness constraint and one
full-text index cover all kinds) plus its specific label. `Meta` nodes are the
exception: they hold ingest metadata and are not part of the infrastructure graph.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import relate

BASE_LABEL = "Node"
META_LABEL = "Meta"
LABELS = ("Resource", "Service", "DataStore", "Pipeline", "Change", "Control")
REL_TYPES = (
    "DEPENDS_ON",
    "READS_FROM",
    "WRITES_TO",
    "DEPLOYS",
    "MODIFIES",
    "PRODUCED_BY",
    "IN_SCOPE_OF",
)
DEPENDENCY_RELS = ("DEPENDS_ON", "READS_FROM", "WRITES_TO")
FULLTEXT_INDEX = "node_text"


def run(conn: relate.Connection, cypher: str, params: dict[str, Any] | None = None) -> list[dict]:
    """Run one statement and return its rows as plain dicts."""
    return [row.data() for row in conn.execute(cypher, params or {}).fetchall()]


def run_read(conn: relate.Connection, cypher: str, params: dict[str, Any] | None = None) -> list[dict]:
    """Alias of `run` for read-only call sites."""
    return run(conn, cypher, params)


def open_db(path: str | Path, reset: bool = False, read_only: bool = False) -> relate.Connection:
    """Open (or create) the single-file store. `reset` deletes any existing file first."""
    path = Path(path)
    if read_only:
        return relate.connect(str(path), read_only=True)
    if reset and path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = relate.connect(str(path))
    ensure_schema(conn)
    return conn


@contextmanager
def database(path: str | Path, reset: bool = False, read_only: bool = False) -> Iterator[relate.Connection]:
    """Open the store and always close it, so the file is flushed."""
    conn = open_db(path, reset=reset, read_only=read_only)
    try:
        yield conn
    finally:
        conn.close()


def ensure_schema(conn: relate.Connection) -> None:
    """Unique `id` across all nodes and a full-text index for search. Safe to repeat."""
    run(conn, f"CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:{BASE_LABEL}) REQUIRE n.id IS UNIQUE")
    run(
        conn,
        f"CREATE FULLTEXT INDEX {FULLTEXT_INDEX} IF NOT EXISTS "
        f"FOR (n:{BASE_LABEL}) ON EACH [n.name, n.description]",
    )


@contextmanager
def transaction(conn: relate.Connection) -> Iterator[relate.Connection]:
    """Commit on success, roll back on any error."""
    conn.autocommit = False
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True


def upsert_node(conn: relate.Connection, label: str, id: str, props: dict[str, Any]) -> None:
    """MERGE a node on `id`. Labels are whitelisted because they are formatted into Cypher."""
    if label != META_LABEL and label not in LABELS:
        raise ValueError(f"unknown node label: {label!r}")
    labels = META_LABEL if label == META_LABEL else f"{label}:{BASE_LABEL}"
    clean = {k: v for k, v in props.items() if v is not None}
    run(conn, f"MERGE (n:{labels} {{id: $id}}) SET n += $props", {"id": id, "props": clean})


def upsert_edge(
    conn: relate.Connection, src: str, rel: str, dst: str, props: dict[str, Any] | None = None
) -> None:
    """MERGE a relationship between two existing nodes. Types are whitelisted."""
    if rel not in REL_TYPES:
        raise ValueError(f"unknown relationship type: {rel!r}")
    cypher = (
        f"MATCH (a:{BASE_LABEL} {{id: $src}}), (b:{BASE_LABEL} {{id: $dst}}) "
        f"MERGE (a)-[r:{rel}]->(b)"
    )
    clean = {k: v for k, v in (props or {}).items() if v is not None}
    if clean:
        cypher += " SET r += $props"
    run(conn, cypher, {"src": src, "dst": dst, "props": clean})


def stats(conn: relate.Connection) -> dict[str, dict[str, int]]:
    """Node counts per label and edge counts per relationship type."""
    nodes: dict[str, int] = {}
    for label in LABELS:
        count = run(conn, f"MATCH (n:{label}) RETURN count(n) AS c")[0]["c"]
        if count:
            nodes[label] = count
    edges = {
        row["t"]: row["c"]
        for row in run(conn, "MATCH ()-[r]->() RETURN type(r) AS t, count(r) AS c ORDER BY t")
    }
    return {"nodes": nodes, "edges": edges}
