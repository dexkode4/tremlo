"""Plain data the ingesters produce and the loader writes."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class NodeSpec:
    """A node to upsert. `props` always holds name, kind, description and source."""

    label: str
    id: str
    props: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EdgeSpec:
    src: str
    rel: str
    dst: str


def node(label: str, id: str, name: str, kind: str, description: str, source: str, **extra: Any) -> NodeSpec:
    """Build a NodeSpec with the five properties every node must carry."""
    props = {"name": name, "kind": kind, "description": description, "source": source, **extra}
    return NodeSpec(label, id, props)
