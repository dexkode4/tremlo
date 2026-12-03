"""Core graph queries: blast radius, root cause, PCI scope, plus node helpers.

Every query returns a `QueryResult` with the answer, the evidence paths and the
Cypher that produced them. `paths[i]` is the evidence for `answer_nodes[i]`.
Direction convention: DEPENDS_ON / READS_FROM / WRITES_TO point dependent -> dependency.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import relate

from tremlo import graph

DEP = "|".join(graph.DEPENDENCY_RELS)  # DEPENDS_ON|READS_FROM|WRITES_TO
MAX_HOPS = 6
# Turns a matched path into [[from_id, type, to_id], ...] in the real edge direction.
HOPS_EXPR = "[r IN relationships(p) | [startNode(r).id, type(r), endNode(r).id]]"

# Root-cause ranking (see root_cause). Security and network changes weigh most.
TYPE_WEIGHTS = {
    "aws_security_group": 3.0,
    "aws_vpc": 3.0,
    "aws_subnet": 3.0,
    "aws_lb": 3.0,
    "aws_iam_role": 2.0,
}
LABEL_WEIGHTS = {"DataStore": 1.5, "Service": 1.0, "Resource": 1.0, "Pipeline": 0.5}
W_PROXIMITY, W_RECENCY = 0.6, 0.4
RECENCY_HALF_LIFE_HOURS = 12.0


@dataclass(frozen=True)
class Hop:
    """One relationship in its real direction: src -[rel]-> dst."""

    src: str
    rel: str
    dst: str


@dataclass
class QueryResult:
    kind: str
    subject: str | None
    answer_nodes: list[dict]
    paths: list[list[Hop]]
    cypher: str
    params: dict[str, Any]
    nodes: dict[str, dict]  # info for every node id mentioned in answer_nodes / paths
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


class NodeNotFound(LookupError):
    def __init__(self, node_id: str, suggestions: list[str]):
        self.node_id, self.suggestions = node_id, suggestions
        super().__init__(f"no node with id {node_id!r}")


# --- helpers -----------------------------------------------------------------


def node_index(conn: relate.Connection) -> dict[str, dict]:
    """id -> {id, name, label, kind, type, classification} for every graph node."""
    rows = graph.run(
        conn,
        "MATCH (n:Node) RETURN n.id AS id, labels(n) AS labels, n.name AS name, n.kind AS kind, "
        "n.type AS type, n.classification AS classification",
    )
    index = {}
    for row in rows:
        label = next((l for l in row["labels"] if l != graph.BASE_LABEL), graph.BASE_LABEL)
        index[row["id"]] = {
            "id": row["id"],
            "name": row["name"],
            "label": label,
            "kind": row["kind"],
            "type": row["type"],
            "classification": row["classification"],
        }
    return index


def _require(index: dict[str, dict], node_id: str) -> dict:
    if node_id not in index:
        raise NodeNotFound(node_id, difflib.get_close_matches(node_id, list(index), n=3, cutoff=0.5))
    return index[node_id]


def _public(info: dict) -> dict:
    """The node fields shown to users (drops the internal `type`)."""
    return {k: info[k] for k in ("id", "name", "label", "kind", "classification")}


def _hops(raw: list[list[str]]) -> list[Hop]:
    return [Hop(*h) for h in raw]


def _nodes_for(index: dict[str, dict], paths: list[list[Hop]], extra_ids: list[str] = ()) -> dict[str, dict]:
    ids = {i for path in paths for hop in path for i in (hop.src, hop.dst)} | set(extra_ids)
    return {i: _public(index[i]) for i in sorted(ids) if i in index}


def get_node(conn: relate.Connection, node_id: str) -> dict:
    """Exact lookup: {id, labels, properties}. Raises NodeNotFound with suggestions."""
    rows = graph.run(
        conn,
        "MATCH (n:Node {id: $id}) RETURN n.id AS id, labels(n) AS labels, properties(n) AS properties",
        {"id": node_id},
    )
    if not rows:
        raise NodeNotFound(node_id, difflib.get_close_matches(node_id, list(node_index(conn)), n=3, cutoff=0.5))
    return rows[0]


def parse_time(text: str) -> datetime:
    """ISO-8601 to an aware UTC datetime. A missing zone means UTC; a trailing Z is accepted."""
    value = text.strip()
    if value[-1:] in "zZ":
        value = value[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"cannot read time {text!r}: use ISO-8601, e.g. 2026-11-30T16:00:00Z") from None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_window(text: str) -> timedelta:
    """'30m', '24h' or '3d' -> timedelta."""
    match = re.fullmatch(r"(\d+)\s*([mhd])", text.strip().lower())
    if not match or int(match.group(1)) == 0:
        raise ValueError(f"cannot read window {text!r}: use a positive number plus m, h or d, e.g. 24h")
    return timedelta(**{{"m": "minutes", "h": "hours", "d": "days"}[match.group(2)]: int(match.group(1))})


def incident(conn: relate.Connection) -> dict | None:
    """The recorded incident: {at, summary, node}. `node` is None if unknown or not in the graph."""
    rows = graph.run(
        conn,
        "MATCH (m:Meta {id: 'incident'}) OPTIONAL MATCH (n:Node {id: m.node}) "
        "RETURN m.at AS at, m.description AS summary, n.id AS node",
    )
    if not rows or not rows[0]["at"]:
        return None
    row = rows[0]
    return {"at": iso(parse_time(row["at"])), "summary": row["summary"], "node": row["node"]}


def incident_time(conn: relate.Connection) -> datetime | None:
    """The planted incident's time, stored at ingest; None if the store has none."""
    rows = graph.run(conn, "MATCH (m:Meta {id: 'incident'}) RETURN m.at AS at")
    return parse_time(rows[0]["at"]) if rows and rows[0]["at"] else None


# --- blast radius --------------------------------------------------------------

BLAST_CYPHER = (
    f"MATCH p = (x:Node {{id: $id}})<-[:{DEP}*1..{MAX_HOPS}]-(d:Node)\n"
    f"RETURN d.id AS id, length(p) AS dist, {HOPS_EXPR} AS path\n"
    "ORDER BY dist, id"
)
BLAST_PIPELINES_CYPHER = (
    "MATCH (pl:Pipeline)-[:DEPLOYS]->(a:Node)\n"
    "WHERE a.id IN $ids\n"
    "RETURN pl.id AS pipeline, collect(a.id) AS deploys\n"
    "ORDER BY pipeline"
)
BLAST_PCI_CYPHER = (
    "MATCH (s:Node)-[:READS_FROM|WRITES_TO]->(db:DataStore {classification: 'pci'})\n"
    "WHERE s.id IN $ids\n"
    "RETURN s.id AS node, collect(DISTINCT db.id) AS datastores\n"
    "ORDER BY node"
)


def blast_radius(conn: relate.Connection, node_id: str) -> QueryResult:
    """What could be affected if `node_id` changes: everything that depends on it, up to 6 hops away.

    This is the potential impact (the "tremor"), from the graph's shape alone: it does not know what the
    change is, so it cannot say which of these will actually break.
    """
    index = node_index(conn)
    target = _require(index, node_id)

    rows = graph.run(conn, BLAST_CYPHER, {"id": node_id})
    best: dict[str, dict] = {}
    for row in rows:  # ordered by distance, so the first row per node is its shortest path
        best.setdefault(row["id"], row)
    ids = [node_id, *best]

    pipelines = graph.run(conn, BLAST_PIPELINES_CYPHER, {"ids": ids})
    touching = graph.run(conn, BLAST_PCI_CYPHER, {"ids": ids})
    pci_stores = [i for i in ids if index[i]["label"] == "DataStore" and index[i]["classification"] == "pci"]
    pci_nodes = set(pci_stores) | {t["node"] for t in touching}

    answer, paths = [], []
    for nid, row in best.items():
        answer.append({**_public(index[nid]), "hops": row["dist"], "pci": nid in pci_nodes})
        # The query walks outward from the target; reverse it so it reads dependent -> ... -> target.
        paths.append(list(reversed(_hops(row["path"]))))

    return QueryResult(
        kind="blast_radius",
        subject=node_id,
        answer_nodes=answer,
        paths=paths,
        cypher="\n\n".join([BLAST_CYPHER, BLAST_PIPELINES_CYPHER, BLAST_PCI_CYPHER]),
        params={"id": node_id, "ids": ids},
        nodes=_nodes_for(index, paths, [node_id]),
        extra={
            "target": _public(target),
            "pipelines": pipelines,
            "pci": {"datastores": pci_stores, "touching": touching},
        },
    )


# --- root cause ----------------------------------------------------------------

ROOT_CAUSE_CYPHER = (
    f"MATCH p = (s:Node {{id: $id}})-[:{DEP}*0..{MAX_HOPS}]->(n:Node)\n"
    "MATCH (c:Change)-[:MODIFIES]->(n)\n"
    "WHERE c.ts >= $since AND c.ts <= $at\n"
    "RETURN c.id AS change, c.ts AS ts, c.summary AS summary, c.author AS author, c.pr AS pr,\n"
    f"       n.id AS target, length(p) AS dist, {HOPS_EXPR} AS path\n"
    "ORDER BY dist ASC, c.ts DESC"
)
ROOT_CAUSE_PIPELINES_CYPHER = (
    "MATCH (c:Change)-[:PRODUCED_BY]->(pl:Pipeline)\nWHERE c.id IN $ids\nRETURN c.id AS change, pl.id AS pipeline"
)


def _type_weight(info: dict) -> float:
    return TYPE_WEIGHTS.get(info["type"]) or LABEL_WEIGHTS.get(info["label"], 1.0)


def root_cause(
    conn: relate.Connection, node_id: str, at: str | datetime | None = None, window: str = "24h"
) -> QueryResult:
    """Why is `node_id` failing? Changes to anything it depends on, ranked most-suspect first.

    score = type_weight * (0.6 * proximity + 0.4 * recency)
      proximity = 1 / (1 + hops from the failing node to the changed node)
      recency   = 0.5 ** (hours before `at` / 12)
      type_weight: network/security 3.0, IAM 2.0, datastore 1.5, other 1.0, pipeline 0.5
    `at` defaults to the stored incident time, else now. Times in the store are UTC ISO-8601.
    """
    index = node_index(conn)
    subject = _require(index, node_id)
    span = parse_window(window)
    if at is None:
        at_dt, from_incident = incident_time(conn), True
        at_dt = at_dt or datetime.now(timezone.utc)
    else:
        at_dt, from_incident = (at if isinstance(at, datetime) else parse_time(at)), False
    since_dt = at_dt - span
    params = {"id": node_id, "since": iso(since_dt), "at": iso(at_dt)}

    rows = graph.run(conn, ROOT_CAUSE_CYPHER, params)
    best: dict[str, dict] = {}
    for row in rows:
        hours = max((at_dt - parse_time(row["ts"])).total_seconds() / 3600, 0.0)
        proximity = 1 / (1 + row["dist"])
        recency = 0.5 ** (hours / RECENCY_HALF_LIFE_HOURS)
        weight = _type_weight(index[row["target"]])
        score = weight * (W_PROXIMITY * proximity + W_RECENCY * recency)
        if row["change"] not in best or score > best[row["change"]]["score"]:
            best[row["change"]] = {
                **row,
                "score": score,
                "proximity": proximity,
                "recency": recency,
                "type_weight": weight,
            }
    ranked = sorted(best.values(), key=lambda s: (-s["score"], s["ts"]))

    pipelines = {
        r["change"]: r["pipeline"]
        for r in graph.run(conn, ROOT_CAUSE_PIPELINES_CYPHER, {"ids": [s["change"] for s in ranked]})
    }
    answer, paths = [], []
    for rank, s in enumerate(ranked, start=1):
        answer.append(
            {
                "rank": rank,
                "id": s["change"],
                "summary": s["summary"],
                "ts": s["ts"],
                "author": s["author"],
                "pr": s["pr"],
                "pipeline": pipelines.get(s["change"]),
                "target": s["target"],
                "target_label": index[s["target"]]["label"],
                "hops": s["dist"],
                "score": round(s["score"], 4),
                "proximity": round(s["proximity"], 4),
                "recency": round(s["recency"], 4),
                "type_weight": s["type_weight"],
            }
        )
        paths.append([*_hops(s["path"]), Hop(s["change"], "MODIFIES", s["target"])])

    return QueryResult(
        kind="root_cause",
        subject=node_id,
        answer_nodes=answer,
        paths=paths,
        cypher="\n\n".join([ROOT_CAUSE_CYPHER, ROOT_CAUSE_PIPELINES_CYPHER]),
        params=params,
        nodes=_nodes_for(index, paths, [node_id, *(s["change"] for s in ranked)]),
        extra={
            "subject": _public(subject),
            "at": iso(at_dt),
            "since": iso(since_dt),
            "window": window,
            "at_is_incident_default": from_incident and incident_time(conn) is not None,
        },
    )


# --- PCI scope -----------------------------------------------------------------

PCI_STORES_CYPHER = "MATCH (db:DataStore {classification: 'pci'})\nRETURN db.id AS id\nORDER BY id"
PCI_CONSUMERS_CYPHER = (
    f"MATCH p = (s:Node)-[:{DEP}*1..3]->(db:DataStore {{classification: 'pci'}})\n"
    f"RETURN s.id AS id, db.id AS store, length(p) AS dist, {HOPS_EXPR} AS path\n"
    "ORDER BY dist, id"
)
PCI_INFRA_CYPHER = (
    "MATCH p = (db:DataStore {classification: 'pci'})-[:DEPENDS_ON*1..2]->(i:Resource)\n"
    f"RETURN i.id AS id, db.id AS store, length(p) AS dist, {HOPS_EXPR} AS path\n"
    "ORDER BY dist, id"
)
PCI_REASONS = {
    "pci_store": "holds PCI data (classification: pci)",
    "consumer": "reads, writes or depends on a PCI data store",
    "infrastructure": "network/security infrastructure a PCI data store depends on",
}


def pci_scope(conn: relate.Connection) -> QueryResult:
    """What is in PCI scope and why (simplified connected-systems rule).

    In scope: PCI data stores; anything within 3 hops that reads, writes or depends on one;
    and the infrastructure a PCI store depends on within 2 hops.
    """
    index = node_index(conn)
    stores = [r["id"] for r in graph.run(conn, PCI_STORES_CYPHER)]
    answer: list[dict] = [{**_public(index[s]), "reason": "pci_store", "hops": 0, "store": s} for s in stores]
    paths: list[list[Hop]] = [[] for _ in stores]

    for reason, cypher in (("consumer", PCI_CONSUMERS_CYPHER), ("infrastructure", PCI_INFRA_CYPHER)):
        seen: set[str] = set()
        for row in graph.run(conn, cypher):
            if row["id"] in seen or row["id"] in stores:
                continue
            seen.add(row["id"])
            answer.append(
                {**_public(index[row["id"]]), "reason": reason, "hops": row["dist"], "store": row["store"]}
            )
            paths.append(_hops(row["path"]))

    return QueryResult(
        kind="pci_scope",
        subject=None,
        answer_nodes=answer,
        paths=paths,
        cypher="\n\n".join([PCI_STORES_CYPHER, PCI_CONSUMERS_CYPHER, PCI_INFRA_CYPHER]),
        params={},
        nodes=_nodes_for(index, paths, stores),
        extra={"stores": stores, "reasons": PCI_REASONS},
    )


# --- neighbours ----------------------------------------------------------------


def neighbors(conn: relate.Connection, node_id: str, depth: int = 1) -> QueryResult:
    """Nodes within `depth` hops in either direction, with the edges between them."""
    if not isinstance(depth, int) or not 1 <= depth <= 4:
        raise ValueError("depth must be an integer from 1 to 4")
    index = node_index(conn)
    _require(index, node_id)
    cypher = (
        f"MATCH p = (x:Node {{id: $id}})-[*1..{depth}]-(n:Node)\n"
        f"RETURN n.id AS id, length(p) AS dist, {HOPS_EXPR} AS path\n"
        "ORDER BY dist, id"
    )
    rows = graph.run(conn, cypher, {"id": node_id})
    nearest: dict[str, int] = {}
    edges: set[Hop] = set()
    for row in rows:
        nearest.setdefault(row["id"], row["dist"])
        edges.update(_hops(row["path"]))
    answer = [{**_public(index[i]), "hops": d} for i, d in nearest.items() if i != node_id]
    ordered_edges = sorted(edges, key=lambda h: (h.src, h.rel, h.dst))
    return QueryResult(
        kind="neighbors",
        subject=node_id,
        answer_nodes=answer,
        paths=[],
        cypher=cypher,
        params={"id": node_id},
        nodes={i: _public(index[i]) for i in {node_id, *nearest} if i in index},
        extra={"depth": depth, "edges": [asdict(e) for e in ordered_edges]},
    )
