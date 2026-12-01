"""Parse GitHub Actions workflows into Pipeline nodes and DEPLOYS edges."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from tremlo.ingest.model import EdgeSpec, NodeSpec, node

KUBECTL_DEPLOY = re.compile(r"kubectl\s+set\s+image\s+deployment/([\w.-]+)")
TERRAFORM_APPLY = re.compile(r"\bterraform\s+apply\b")


def _events(on) -> tuple[list[str], list[str]]:
    """Return (event names, push path filters). PyYAML reads the key `on` as True."""
    if isinstance(on, str):
        return [on], []
    if isinstance(on, list):
        return [str(e) for e in on], []
    on = on or {}
    return list(on), list((on.get("push") or {}).get("paths", []))


def parse_github_actions(
    directory: Path, root: Path, terraform_ids: list[str]
) -> tuple[list[NodeSpec], list[EdgeSpec]]:
    """`terraform apply` is treated as deploying every Terraform-managed node."""
    nodes: list[NodeSpec] = []
    edges: set[EdgeSpec] = set()
    for file in sorted([*directory.glob("*.yml"), *directory.glob("*.yaml")]):
        workflow = yaml.safe_load(file.read_text())
        pid = file.stem
        on = workflow["on"] if "on" in workflow else workflow.get(True)
        events, paths = _events(on)
        targets: list[str] = []
        applies_terraform = False
        for job in workflow.get("jobs", {}).values():
            for step in job.get("steps", []):
                run = step.get("run", "")
                targets += KUBECTL_DEPLOY.findall(run)
                applies_terraform = applies_terraform or bool(TERRAFORM_APPLY.search(run))
        edges.update(EdgeSpec(pid, "DEPLOYS", t) for t in targets)
        if applies_terraform:
            edges.update(EdgeSpec(pid, "DEPLOYS", t) for t in terraform_ids)

        what = ", ".join(targets) if targets else ("Terraform-managed infrastructure" if applies_terraform else "nothing")
        nodes.append(
            node(
                "Pipeline",
                id=pid,
                name=pid,
                kind="pipeline",
                description=f"CI/CD pipeline {pid}, triggered on {', '.join(events) or 'manual run'}; deploys {what}.",
                source=file.relative_to(root).as_posix(),
                trigger=",".join(events) or None,
                repo=(workflow.get("env") or {}).get("REPO"),
                paths=",".join(paths) or None,
            )
        )
    return nodes, sorted(edges, key=lambda e: (e.src, e.rel, e.dst))
