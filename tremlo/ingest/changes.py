"""Parse changes.json into Change nodes, MODIFIES / PRODUCED_BY edges and incident metadata."""
from __future__ import annotations

import json
from pathlib import Path

from tremlo.ingest.model import EdgeSpec, NodeSpec, node

INCIDENT_ID = "incident"


def parse_changes(path: Path, root: Path) -> tuple[list[NodeSpec], list[EdgeSpec]]:
    data = json.loads(path.read_text())
    source = path.relative_to(root).as_posix()
    nodes: list[NodeSpec] = []
    edges: list[EdgeSpec] = []
    # Stored in the graph so the committed .rl alone knows the default incident time.
    if data.get("incident_at"):
        nodes.append(
            node(
                "Meta",
                id=INCIDENT_ID,
                name=INCIDENT_ID,
                kind="meta",
                description=data.get("incident", "Planted incident."),
                source=source,
                at=data["incident_at"],
                node=data.get("incident_node"),  # the failing service, if known
            )
        )
    for change in data["changes"]:
        cid = change["id"]
        nodes.append(
            node(
                "Change",
                id=cid,
                name=cid,
                kind="change",
                description=change["summary"],
                source=source,
                ts=change["ts"],
                author=change.get("author"),
                summary=change["summary"],
                pr=change.get("pr"),
            )
        )
        edges += [EdgeSpec(cid, "MODIFIES", target) for target in change.get("modifies", [])]
        if change.get("pipeline"):
            edges.append(EdgeSpec(cid, "PRODUCED_BY", change["pipeline"]))
    return nodes, edges
