"""Parse `terraform show -json`-style state into Resource and DataStore nodes."""
from __future__ import annotations

import json
from pathlib import Path

from tremlo.ingest.model import EdgeSpec, NodeSpec, node

KINDS = {
    "aws_vpc": "VPC",
    "aws_subnet": "subnet",
    "aws_security_group": "security group (firewall)",
    "aws_lb": "load balancer (ALB)",
    "aws_iam_role": "IAM role",
    "aws_s3_bucket": "S3 bucket",
    "aws_eks_cluster": "EKS cluster (Kubernetes)",
    "aws_db_instance": "database (DB)",
    "aws_elasticache_cluster": "cache (Redis)",
}
DATASTORE_TYPES = {"aws_db_instance", "aws_elasticache_cluster"}
# Attributes that refer to other resources, by name (the sample) or cloud id (real state). See CONVENTIONS.md.
REF_KEYS = (
    "vpc_id",
    "subnet_id",
    "subnet_ids",
    "subnets",
    "security_groups",
    "vpc_security_group_ids",
    "security_group_ids",
)


def _as_list(value) -> list[str]:
    if value is None:
        return []
    return [value] if isinstance(value, str) else list(value)


def _module_resources(module: dict) -> list[dict]:
    """Managed resources of a module and, recursively, its child modules (data sources are skipped)."""
    found = [r for r in module.get("resources") or [] if r.get("mode", "managed") == "managed"]
    for child in module.get("child_modules") or []:
        found += _module_resources(child)
    return found


def _node_ids(resources: list[dict]) -> list[str]:
    """A node's id is the resource name. Where two resources share a name (an IAM role and a
    security group both called `app`), each of those uses its full Terraform address instead."""
    counts: dict[str, int] = {}
    for res in resources:
        counts[res["name"]] = counts.get(res["name"], 0) + 1
    return [res["name"] if counts[res["name"]] == 1 else res.get("address", res["name"]) for res in resources]


def _resolver(resources: list[dict], ids: list[str]):
    """Map every way a state file refers to a resource onto its node id.

    The sample refers to resources by name. Real state refers to them by cloud id (`vpc-0a9f…`),
    ARN, or Terraform address (`aws_vpc.main`, in `depends_on`). An alias claimed by two different
    resources is ambiguous and is not resolved. An unresolved reference is returned unchanged, so the
    loader reports it as an unknown node.
    """
    claims: dict[str, set[str]] = {}
    for res, node_id in zip(resources, ids):
        values = res.get("values") or {}
        for alias in (node_id, res["name"], res.get("address"), values.get("id"), values.get("arn")):
            if isinstance(alias, str) and alias:
                claims.setdefault(alias, set()).add(node_id)

    def resolve(ref: str) -> str:
        owners = claims.get(ref, set())
        return next(iter(owners)) if len(owners) == 1 else ref

    return resolve


def _describe(kind: str, name: str, values: dict, classification: str | None, resolve) -> str:
    text = f"{kind[0].upper()}{kind[1:]} {name}"
    if values.get("description"):
        text += f": {values['description'].rstrip('.')}"
    for rule in values.get("ingress") or []:
        sources = list(rule.get("cidr_blocks") or [])
        sources += [resolve(g) for g in rule.get("security_groups") or []]
        text += f". Allows {rule.get('protocol', 'tcp')} {rule.get('from_port')}"
        if sources:
            text += f" from {', '.join(sources)}"
    if classification:
        text += f". Data classification: {classification}"
    return text + "."


def parse_terraform(
    path: Path, root: Path
) -> tuple[list[NodeSpec], list[EdgeSpec], dict[str, tuple[str, str]]]:
    """Return (nodes, edges, endpoints). `endpoints` maps a hostname to (node id, label)."""
    resources = _module_resources(json.loads(path.read_text())["values"]["root_module"])
    ids = _node_ids(resources)
    resolve = _resolver(resources, ids)
    source = path.relative_to(root).as_posix()
    nodes: list[NodeSpec] = []
    edges: set[EdgeSpec] = set()
    endpoints: dict[str, tuple[str, str]] = {}

    for res, node_id in zip(resources, ids):
        rtype = res["type"]
        values = res.get("values") or {}
        tags = values.get("tags") or {}  # real state writes "tags": null when a resource has none
        is_store = rtype in DATASTORE_TYPES
        label = "DataStore" if is_store else "Resource"
        kind = KINDS.get(rtype, rtype)
        classification = tags.get("classification")
        common = dict(
            id=node_id,
            name=node_id,
            kind=kind,
            description=_describe(kind, node_id, values, classification, resolve),
            source=source,
        )
        if is_store:
            nodes.append(
                node(label, **common, engine=values.get("engine"), classification=classification)
            )
        else:
            nodes.append(
                node(
                    label,
                    **common,
                    provider=res.get("provider_name", "").rsplit("/", 1)[-1] or None,
                    type=rtype,
                    env=tags.get("env"),
                )
            )
        for host_key in ("address", "bucket_domain_name"):
            if values.get(host_key):
                endpoints[values[host_key]] = (node_id, label)
        targets = [t for key in REF_KEYS for t in _as_list(values.get(key))]
        targets += res.get("depends_on") or []
        for target in targets:
            dst = resolve(target)
            if dst != node_id:
                edges.add(EdgeSpec(node_id, "DEPENDS_ON", dst))

    return nodes, sorted(edges, key=lambda e: (e.src, e.rel, e.dst)), endpoints
