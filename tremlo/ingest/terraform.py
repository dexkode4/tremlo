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
# Attributes whose values are the names of other resources (see sample-infra/CONVENTIONS.md).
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


def _describe(kind: str, name: str, values: dict, classification: str | None) -> str:
    text = f"{kind[0].upper()}{kind[1:]} {name}"
    if values.get("description"):
        text += f": {values['description'].rstrip('.')}"
    for rule in values.get("ingress", []):
        cidrs = ", ".join(rule.get("cidr_blocks", []))
        text += f". Allows {rule.get('protocol', 'tcp')} {rule.get('from_port')} from {cidrs}"
    if classification:
        text += f". Data classification: {classification}"
    return text + "."


def parse_terraform(
    path: Path, root: Path
) -> tuple[list[NodeSpec], list[EdgeSpec], dict[str, tuple[str, str]]]:
    """Return (nodes, edges, endpoints). `endpoints` maps a hostname to (node id, label)."""
    resources = json.loads(path.read_text())["values"]["root_module"]["resources"]
    source = path.relative_to(root).as_posix()
    nodes: list[NodeSpec] = []
    edges: set[EdgeSpec] = set()
    endpoints: dict[str, tuple[str, str]] = {}

    for res in resources:
        name, rtype, values = res["name"], res["type"], res.get("values", {})
        tags = values.get("tags", {})
        is_store = rtype in DATASTORE_TYPES
        label = "DataStore" if is_store else "Resource"
        kind = KINDS.get(rtype, rtype)
        classification = tags.get("classification")
        common = dict(
            id=name,
            name=name,
            kind=kind,
            description=_describe(kind, name, values, classification),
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
                endpoints[values[host_key]] = (name, label)
        for key in REF_KEYS:
            for target in _as_list(values.get(key)):
                edges.add(EdgeSpec(name, "DEPENDS_ON", target))
        for target in res.get("depends_on", []):
            edges.add(EdgeSpec(name, "DEPENDS_ON", target))

    return nodes, sorted(edges, key=lambda e: (e.src, e.rel, e.dst)), endpoints
