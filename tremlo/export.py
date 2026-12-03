"""Export the graph and the preset answers for the browser view (web/graph.json + web/graph.js).

The browser never queries Relate. Every preset is computed here, with the same queries the CLI
uses, so what the page animates is exactly what `tremlo blast|why|pci` print. The JSON is
deterministic (no timestamps), so re-exporting an unchanged store gives an unchanged file.
"""
from __future__ import annotations

import json
from pathlib import Path

import relate

from tremlo import graph, queries, render
from tremlo.queries import Hop, NodeNotFound, QueryResult

# The three demo questions from DESIGN.md section 14.
DEFAULT_BLAST = "sg-payments"
DEFAULT_WHY = "checkout"
# Properties worth showing in the side panel (everything else is already a node field).
SKIP_PROPS = {"id", "name", "kind", "description"}


def edge_id(hop: Hop) -> str:
    return f"{hop.src}|{hop.rel}|{hop.dst}"


def walk(hops: list[Hop]) -> tuple[list[str], list[str]]:
    """Follow a path in reading order, like `render.format_path`.

    Returns the node ids in order and, for each step after the first node, the id of the edge
    crossed (a hop may be walked against its direction, e.g. a change MODIFIES a node).
    """
    if not hops:
        return [], []
    nodes, edges = [hops[0].src], []
    for hop in hops:
        edges.append(edge_id(hop))
        nodes.append(hop.dst if hop.src == nodes[-1] else hop.src)
    return nodes, edges


def _trail(path: list[Hop], fallback: str) -> dict:
    """The nodes and edges of one evidence path, for highlighting it alone."""
    nodes, edges = walk(path)
    return {"nodes": nodes or [fallback], "edges": edges}


def _layers_from_sequence(nodes: list[str], edges: list[str]) -> list[dict]:
    """One animation step per node along a path; each step also lights the edge that led to it."""
    return [{"nodes": [n], "edges": [edges[i - 1]] if i else []} for i, n in enumerate(nodes)]


def _preset(pid: str, title: str, question: str, result: QueryResult, layers, answers, focus, empty=None) -> dict:
    return {
        "id": pid,
        "title": title,
        "question": question,
        "kind": result.kind,
        "subject": result.subject,
        "layers": layers,
        "answers": answers,
        "focus": focus,
        "empty": empty,  # shown when there is nothing to list
        "cypher": result.cypher,
        "params": result.params,
    }


def preset_blast(conn: relate.Connection, node_id: str) -> dict:
    """Tremor spreading outward from the changed node: one layer per hop distance."""
    return blast_preset_from(queries.blast_radius(conn, node_id))


def blast_preset_from(result: QueryResult) -> dict:
    node_id = result.subject
    by_hop: dict[int, dict] = {}
    answers = []
    for node, path in zip(result.answer_nodes, result.paths):
        layer = by_hop.setdefault(node["hops"], {"nodes": [], "edges": []})
        layer["nodes"].append(node["id"])
        layer["edges"].append(edge_id(path[0]))  # the edge from this node toward the target
        detail = "touches PCI data" if node["pci"] else f"{node['label']}, {node['kind']}"
        answers.append(
            {"id": node["id"], "title": f"{node['id']}  ·  {node['hops']} hop(s)", "detail": detail,
             "path": render.format_path(path), "flag": "pci" if node["pci"] else None, **_trail(path, node["id"])}
        )
    layers = [{"nodes": [node_id], "edges": []}] + [by_hop[h] for h in sorted(by_hop)]
    empty = f"Nothing depends on {node_id}, so changing it affects no other node." if not answers else None
    return _preset(
        f"blast:{node_id}", f"Tremor check: {node_id}", f"What could be affected if {node_id} changes?",
        result, layers, answers, [node_id], empty,
    )


def preset_why(conn: relate.Connection, node_id: str) -> dict:
    """Tremor spreading from the top suspect (the change) out to the failing service."""
    return why_preset_from(queries.root_cause(conn, node_id))


def why_preset_from(result: QueryResult) -> dict:
    node_id = result.subject
    answers = [
        {"id": a["id"], "title": f"#{a['rank']}  {a['id']}  ·  score {a['score']:.2f}",
         "detail": f"{a['summary']}  ({a['ts'].replace('T', ' ').rstrip('Z')} UTC, {a['hops']} hop(s) from {node_id})",
         "path": render.format_path(path), "flag": "culprit" if a["rank"] == 1 else None,
         **_trail(path, a["id"])}
        for a, path in zip(result.answer_nodes, result.paths)
    ]
    layers: list[dict] = [{"nodes": [node_id], "edges": []}]  # at least light the failing node
    focus = [node_id]
    if result.paths:
        change = result.answer_nodes[0]["id"]
        nodes, edges = walk(result.paths[0])
        # The tremor starts at the change and ends at the failing node. A path from a distant node
        # starts at the failing node (reverse it); a change on the failing node itself already starts at the change.
        if nodes[0] != change:
            nodes, edges = nodes[::-1], edges[::-1]
        layers = _layers_from_sequence(nodes, edges)
        focus = [change, node_id]
    extra = result.extra
    empty = (
        f"No changes to {node_id}, or to anything it depends on, between {extra['since']} and {extra['at']}. "
        f"On the command line, try a longer window: tremlo why {node_id} --window 72h."
        if not answers else None
    )
    return _preset(
        f"why:{node_id}", f"Root cause: {node_id}", f"Why is {node_id} failing?",
        result, layers, answers, focus, empty,
    )


def preset_pci(conn: relate.Connection) -> dict:
    """Tremor spreading from the PCI data store through everything its scope pulls in."""
    return pci_preset_from(queries.pci_scope(conn))


def pci_preset_from(result: QueryResult) -> dict:
    by_hop: dict[int, dict] = {}
    answers = []
    for node, path in zip(result.answer_nodes, result.paths):
        layer = by_hop.setdefault(node["hops"], {"nodes": [], "edges": []})
        layer["nodes"].append(node["id"])
        if path:
            # Consumers' paths end at the store; infrastructure paths start there.
            layer["edges"].append(edge_id(path[0] if node["reason"] == "consumer" else path[-1]))
        label = queries.PCI_REASONS[node["reason"]]
        answers.append(
            {"id": node["id"], "title": f"{node['id']}  ·  {node['reason'].replace('_', ' ')}", "detail": label,
             "path": render.format_path(path), "flag": "pci" if node["reason"] == "pci_store" else None,
             **_trail(path, node["id"])}
        )
    return _preset("pci", "PCI scope", "What is in PCI scope, and why?", result,
                   [by_hop[h] for h in sorted(by_hop)], answers, result.extra["stores"])


def neighbors_preset_from(result: QueryResult) -> dict:
    """The node, then everything around it, with the edges between them."""
    subject = result.subject
    edges = [f"{e['src']}|{e['rel']}|{e['dst']}" for e in result.extra["edges"]]
    by_hop: dict[int, list[str]] = {}
    for node in result.answer_nodes:
        by_hop.setdefault(node["hops"], []).append(node["id"])
    layers = [{"nodes": [subject], "edges": []}] + [
        {"nodes": by_hop[h], "edges": edges if h == max(by_hop) else []} for h in sorted(by_hop)
    ]
    answers = [
        {"id": n["id"], "title": f"{n['id']}  ·  {n['hops']} hop(s)", "detail": f"{n['label']}, {n['kind']}",
         "path": "", "flag": None, "nodes": [subject, n["id"]], "edges": []}
        for n in result.answer_nodes
    ]
    return _preset(f"neighbors:{subject}", f"Around {subject}", f"What is connected to {subject}?",
                   result, layers, answers, [subject])


PRESET_BUILDERS = {
    "blast_radius": blast_preset_from,
    "root_cause": why_preset_from,
    "pci_scope": pci_preset_from,
    "neighbors": neighbors_preset_from,
}


def preset_from_result(result: QueryResult) -> dict | None:
    """The animation for any graph query result, or None for kinds that have no paths (search)."""
    builder = PRESET_BUILDERS.get(result.kind)
    return builder(result) if builder else None


def build_presets(conn: relate.Connection, extra_blast: list[str] | None = None) -> tuple[list[dict], list[str]]:
    """The preset answers, plus warnings for any that this store cannot produce."""
    wanted = [
        ("blast", lambda: preset_blast(conn, DEFAULT_BLAST)),
        ("why", lambda: preset_why(conn, DEFAULT_WHY)),
        ("pci", lambda: preset_pci(conn)),
    ]
    for text in extra_blast or []:
        wanted.append((f"blast {text!r}", lambda text=text: preset_blast(conn, _resolve(conn, text))))
    presets, warnings = [], []
    seen: set[str] = set()
    for name, build in wanted:
        try:
            preset = build()
        except NodeNotFound as exc:
            warnings.append(f"skipped the {name} preset: nothing matches {exc.node_id!r}")
            continue
        if preset["id"] not in seen:  # --path-from for a node that is already a preset
            seen.add(preset["id"])
            presets.append(preset)
    return presets, warnings


def _resolve(conn: relate.Connection, text: str) -> str:
    from tremlo import search

    return search.resolve(conn, text).id


# Groups that get the "Check tremor" / "Why is this failing?" buttons.
EXPLORE_GROUPS = ("Service", "DataStore", "Resource")


def build_explore(conn: relate.Connection, node_ids_by_group: dict[str, list[str]]) -> dict:
    """Blast radius and root cause for every infrastructure node, in a compact form.

    The Cypher is identical for all nodes (only $id changes), so it is stored once.
    """
    blast: dict[str, dict] = {}
    why: dict[str, dict] = {}
    cypher: dict[str, str] = {}
    why_params: dict[str, str] = {}
    for group in EXPLORE_GROUPS:
        for node_id in node_ids_by_group.get(group, []):
            b, w = preset_blast(conn, node_id), preset_why(conn, node_id)
            cypher.setdefault("blast", b["cypher"])
            cypher.setdefault("why", w["cypher"])
            why_params = {k: v for k, v in w["params"].items() if k != "id"}
            blast[node_id] = {k: b[k] for k in ("layers", "answers", "focus", "empty")}
            why[node_id] = {k: w[k] for k in ("layers", "answers", "focus", "empty")}
    return {"blast": blast, "why": why, "cypher": cypher, "why_params": why_params}


NODES_CYPHER = "MATCH (n:Node) RETURN n.id AS id, labels(n) AS labels, properties(n) AS props ORDER BY id"
EDGES_CYPHER = (
    "MATCH (a:Node)-[r]->(b:Node) RETURN a.id AS source, type(r) AS rel, b.id AS target "
    "ORDER BY source, rel, target"
)


def build_graph(conn: relate.Connection, extra_blast: list[str] | None = None) -> tuple[dict, list[str]]:
    """The whole export as a Cytoscape-style dict, plus warnings."""
    nodes = []
    for row in graph.run(conn, NODES_CYPHER):
        group = next(l for l in row["labels"] if l != graph.BASE_LABEL)
        props = row["props"]
        nodes.append(
            {"data": {
                "id": row["id"], "name": props.get("name", row["id"]), "group": group,
                "kind": props.get("kind"), "description": props.get("description"),
                "classification": props.get("classification"), "source": props.get("source"),
                "props": {k: v for k, v in sorted(props.items()) if k not in SKIP_PROPS | {"source", "classification"}},
            }}
        )
    edges = [
        {"data": {"id": f"{r['source']}|{r['rel']}|{r['target']}", "source": r["source"], "target": r["target"], "rel": r["rel"]}}
        for r in graph.run(conn, EDGES_CYPHER)
    ]
    presets, warnings = build_presets(conn, extra_blast)
    by_group: dict[str, list[str]] = {}
    for n in nodes:
        by_group.setdefault(n["data"]["group"], []).append(n["data"]["id"])
    incident = queries.incident_time(conn)
    data = {
        "meta": {
            "title": "Tremlo",
            "tagline": "See the tremor before you ship.",
            "incident_at": queries.iso(incident) if incident else None,
            "incident": queries.incident(conn),
            "node_counts": graph.stats(conn)["nodes"],
            "edge_counts": graph.stats(conn)["edges"],
            "nodes_cypher": NODES_CYPHER,
            "edges_cypher": EDGES_CYPHER,
        },
        "nodes": nodes,
        "edges": edges,
        "presets": presets,
        "explore": build_explore(conn, by_group),
    }
    return data, warnings


def write_graph(conn: relate.Connection, out_dir: str | Path, extra_blast: list[str] | None = None) -> tuple[dict, list[Path], list[str]]:
    """Write graph.json (for tools) and graph.js (so index.html also works when opened as a file)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    data, warnings = build_graph(conn, extra_blast)
    text = json.dumps(data, indent=1, ensure_ascii=False)
    json_path, js_path = out / "graph.json", out / "graph.js"
    json_path.write_text(text + "\n", encoding="utf-8")
    js_path.write_text(
        "// Generated by `tremlo export`. Do not edit.\nwindow.TREMLO_GRAPH = " + text + ";\n", encoding="utf-8"
    )
    return data, [json_path, js_path], warnings
