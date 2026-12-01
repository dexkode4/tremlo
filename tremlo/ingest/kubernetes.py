"""Parse Kubernetes Deployments/Services into Service nodes and dependency edges."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from tremlo.ingest.model import EdgeSpec, NodeSpec, node

ACCESS_ANNOTATION = "tremlo.io/access"
ACCESS_MODES = {"read": ("READS_FROM",), "write": ("WRITES_TO",), "rw": ("READS_FROM", "WRITES_TO")}
# Annotation -> relationship to the resource it names (documented simplification).
RESOURCE_ANNOTATIONS = ("tremlo.io/security-group", "tremlo.io/iam-role")


def _host_pattern(host: str) -> re.Pattern:
    return re.compile(r"(?<![\w.-])" + re.escape(host) + r"(?![\w-])")


def _parse_access(raw: str) -> dict[str, str]:
    access = {}
    for item in filter(None, (part.strip() for part in raw.split(","))):
        target, _, mode = item.partition("=")
        if mode not in ACCESS_MODES:
            raise ValueError(f"{ACCESS_ANNOTATION}: bad mode {mode!r} in {item!r} (use read, write or rw)")
        access[target.strip()] = mode
    return access


def _load_docs(directory: Path) -> list[tuple[Path, dict]]:
    docs = []
    for file in sorted([*directory.glob("*.yaml"), *directory.glob("*.yml")]):
        for doc in yaml.safe_load_all(file.read_text()):
            if doc:
                docs.append((file, doc))
    return docs


def parse_kubernetes(
    directory: Path, root: Path, endpoints: dict[str, tuple[str, str]]
) -> tuple[list[NodeSpec], list[EdgeSpec]]:
    docs = _load_docs(directory)
    deployments = [(f, d) for f, d in docs if d.get("kind") == "Deployment"]
    k8s_services = [d for _, d in docs if d.get("kind") == "Service"]

    # Cluster hostnames: a k8s Service resolves to the Deployments its selector matches.
    cluster_hosts: dict[str, list[str]] = {}
    for svc in k8s_services:
        meta, selector = svc["metadata"], svc.get("spec", {}).get("selector", {})
        ns = meta.get("namespace", "default")
        matches = [
            d["metadata"]["name"]
            for _, d in deployments
            if d["metadata"].get("namespace", "default") == ns
            and selector.items() <= d["spec"]["template"]["metadata"]["labels"].items()
        ]
        cluster_hosts[f"{meta['name']}.{ns}.svc"] = matches

    nodes: list[NodeSpec] = []
    edges: set[EdgeSpec] = set()
    for file, dep in deployments:
        meta = dep["metadata"]
        name = meta["name"]
        annotations = meta.get("annotations", {})
        container = dep["spec"]["template"]["spec"]["containers"][0]
        replicas, team = dep["spec"].get("replicas"), meta.get("labels", {}).get("team")
        nodes.append(
            node(
                "Service",
                id=name,
                name=name,
                kind="service",
                description=(
                    f"{name} service owned by team {team}, {replicas} replicas, "
                    f"image {container['image']}."
                ),
                source=file.relative_to(root).as_posix(),
                namespace=meta.get("namespace", "default"),
                replicas=replicas,
                image=container["image"],
                owner_team=team,
            )
        )
        for key in RESOURCE_ANNOTATIONS:
            if annotations.get(key):
                edges.add(EdgeSpec(name, "DEPENDS_ON", annotations[key]))
        access = _parse_access(annotations.get(ACCESS_ANNOTATION, ""))
        for env in container.get("env", []):
            value = env.get("value", "")
            for host, targets in cluster_hosts.items():
                if _host_pattern(host).search(value):
                    edges.update(EdgeSpec(name, "DEPENDS_ON", t) for t in targets if t != name)
            for host, (target, label) in endpoints.items():
                if not _host_pattern(host).search(value):
                    continue
                if label == "DataStore":
                    for rel in ACCESS_MODES[access.get(target, "rw")]:
                        edges.add(EdgeSpec(name, rel, target))
                else:
                    edges.add(EdgeSpec(name, "DEPENDS_ON", target))
    return nodes, sorted(edges, key=lambda e: (e.src, e.rel, e.dst))
