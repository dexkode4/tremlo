"""Ingest sample infrastructure into the Relate graph."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import relate

from tremlo import graph
from tremlo.ingest.changes import parse_changes
from tremlo.ingest.github_actions import parse_github_actions
from tremlo.ingest.kubernetes import parse_kubernetes
from tremlo.ingest.model import EdgeSpec, NodeSpec
from tremlo.ingest.terraform import parse_terraform

TERRAFORM_FILE = "terraform/terraform.tfstate.json"
K8S_DIR = "k8s"
WORKFLOWS_DIR = ".github/workflows"
CHANGES_FILE = "changes.json"


@dataclass
class IngestResult:
    """Graph totals after ingest plus anything skipped along the way."""

    nodes: dict[str, int] = field(default_factory=dict)
    edges: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def load_specs(conn: relate.Connection, source: str, nodes: list[NodeSpec], edges: list[EdgeSpec]) -> list[str]:
    """Write one source's nodes and edges in a single transaction; return warnings.

    An edge whose endpoint does not exist is skipped with a warning, never created half-way.
    """
    warnings: list[str] = []
    known = {row["id"] for row in graph.run(conn, f"MATCH (n:{graph.BASE_LABEL}) RETURN n.id AS id")}
    known |= {n.id for n in nodes if n.label != graph.META_LABEL}
    with graph.transaction(conn):
        for n in nodes:
            graph.upsert_node(conn, n.label, n.id, n.props)
        for e in edges:
            missing = [x for x in (e.src, e.dst) if x not in known]
            if missing:
                warnings.append(f"{source}: skipped {e.src} -{e.rel}-> {e.dst} (unknown node: {', '.join(missing)})")
                continue
            graph.upsert_edge(conn, e.src, e.rel, e.dst)
    return warnings


def _require(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"missing sample input: {path}")
    return path


def run_all(sample_dir: str | Path, conn: relate.Connection) -> IngestResult:
    """Ingest Terraform, then Kubernetes, GitHub Actions and changes (later ones reference earlier nodes)."""
    root = Path(sample_dir)
    warnings: list[str] = []

    tf_nodes, tf_edges, endpoints = parse_terraform(_require(root / TERRAFORM_FILE), root)
    warnings += load_specs(conn, "terraform", tf_nodes, tf_edges)

    k_nodes, k_edges = parse_kubernetes(_require(root / K8S_DIR), root, endpoints)
    warnings += load_specs(conn, "kubernetes", k_nodes, k_edges)

    g_nodes, g_edges = parse_github_actions(_require(root / WORKFLOWS_DIR), root, [n.id for n in tf_nodes])
    warnings += load_specs(conn, "github_actions", g_nodes, g_edges)

    c_nodes, c_edges = parse_changes(_require(root / CHANGES_FILE), root)
    warnings += load_specs(conn, "changes", c_nodes, c_edges)

    totals = graph.stats(conn)
    return IngestResult(nodes=totals["nodes"], edges=totals["edges"], warnings=warnings)
