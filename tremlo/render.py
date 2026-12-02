"""Pretty terminal output."""
from __future__ import annotations

from rich.console import Console
from rich.table import Table


def print_stats(console: Console, nodes: dict[str, int], edges: dict[str, int]) -> None:
    """Two small tables: nodes per label, edges per relationship type."""
    for heading, rows in (("Nodes", nodes), ("Edges", edges)):
        table = Table(title=heading, title_justify="left")
        table.add_column(heading[:-1] + " type")
        table.add_column("count", justify="right")
        for name, count in rows.items():
            table.add_row(name, str(count))
        table.add_section()
        table.add_row("total", str(sum(rows.values())), style="bold")
        console.print(table)


def print_warnings(console: Console, warnings: list[str]) -> None:
    for warning in warnings:
        console.print(f"[yellow]warning:[/yellow] {warning}")


# --- query results -------------------------------------------------------------

from rich.panel import Panel  # noqa: E402
from rich.text import Text  # noqa: E402
from rich.tree import Tree  # noqa: E402

# One colour per node label; the web view reuses this palette.
LABEL_STYLES = {
    "Resource": "yellow",
    "Service": "cyan",
    "DataStore": "magenta",
    "Pipeline": "green",
    "Change": "red",
    "Control": "blue",
}
MAX_PATHS_SHOWN = 12


def _style(nodes: dict, node_id: str) -> str:
    return LABEL_STYLES.get(nodes.get(node_id, {}).get("label", ""), "")


def format_path(hops) -> str:
    """Plain text: `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412`.

    A hop that runs against the walking direction is drawn as `←REL─`.
    """
    return path_text(hops, {}).plain


def path_text(hops, nodes: dict) -> Text:
    """Like `format_path`, with node ids coloured by label."""
    text = Text()
    if not hops:
        return text
    current = hops[0].src
    text.append(current, style=_style(nodes, current))
    for hop in hops:
        if hop.src == current:
            text.append(f" ─{hop.rel}→ ", style="dim")
            current = hop.dst
        else:
            text.append(f" ←{hop.rel}─ ", style="dim")
            current = hop.src
        text.append(current, style=_style(nodes, current))
    return text


def print_cypher(console: Console, cypher: str) -> None:
    console.print(Panel(Text(cypher), title="Cypher", title_align="left", style="dim", expand=False))


def _name(nodes: dict, node_id: str) -> Text:
    return Text(node_id, style=_style(nodes, node_id))


def _print_paths(console: Console, result, indices: list[int], heading: str) -> None:
    console.print(f"\n[bold]{heading}[/bold]")
    for i in indices[:MAX_PATHS_SHOWN]:
        console.print(Text("  ").append_text(path_text(result.paths[i], result.nodes)))
    if len(indices) > MAX_PATHS_SHOWN:
        console.print(f"  [dim]... {len(indices) - MAX_PATHS_SHOWN} more (use --json for all)[/dim]")


def print_blast(console: Console, result) -> None:
    target = result.extra["target"]
    console.print(
        Text.assemble(
            ("Tremor check: ", "bold"),
            (target["id"], f"bold {LABEL_STYLES.get(target['label'], '')}"),
            (f"  ({target['label']}: {target['kind']})", "dim"),
        )
    )
    if not result.answer_nodes:
        console.print("Nothing depends on it, so changing it affects no other node.")
    else:
        table = Table(title=f"{len(result.answer_nodes)} could be affected (they depend on it)", title_justify="left")
        for col in ("Node", "Type", "Kind", "Hops", "PCI"):
            table.add_column(col, justify="right" if col == "Hops" else "left")
        for a in result.answer_nodes:
            table.add_row(
                _name(result.nodes, a["id"]), a["label"], a["kind"] or "", str(a["hops"]),
                Text("PCI", style="bold red") if a["pci"] else "",
            )
        console.print(table)
    pci = result.extra["pci"]
    if pci["datastores"] or pci["touching"]:
        parts = [f"{t['node']} → {', '.join(t['datastores'])}" for t in pci["touching"]]
        parts += [f"{s} is itself a PCI data store" for s in pci["datastores"]]
        console.print(Panel("\n".join(parts), title="PCI warning", title_align="left", style="red", expand=False))
    if result.extra["pipelines"]:
        console.print("[bold]Pipelines that deploy it or the nodes that could be affected[/bold]")
        for p in result.extra["pipelines"]:
            console.print(f"  [green]{p['pipeline']}[/green] → {', '.join(p['deploys'])}")
    if result.paths:
        _print_paths(console, result, list(range(len(result.paths))), "Paths (dependent → target)")
    print_cypher(console, result.cypher)


def print_why(console: Console, result) -> None:
    subject, extra = result.extra["subject"], result.extra
    source = " (stored incident time)" if extra["at_is_incident_default"] else ""
    console.print(
        Text.assemble(
            ("Why is ", "bold"),
            (subject["id"], f"bold {LABEL_STYLES.get(subject['label'], '')}"),
            (" failing?", "bold"),
        )
    )
    console.print(f"[dim]Changes from {extra['since']} to {extra['at']}{source}, window {extra['window']}[/dim]")
    if not result.answer_nodes:
        console.print("No changes to this node or anything it depends on in that window. Try a longer --window.")
    else:
        table = Table(title="Suspects, most likely first", title_justify="left")
        for col in ("#", "Change", "Summary", "When (UTC)", "Changed node", "Hops", "Score"):
            table.add_column(col, justify="right" if col in {"#", "Hops", "Score"} else "left")
        for a in result.answer_nodes:
            table.add_row(
                str(a["rank"]), Text(a["id"], style="red"), a["summary"], a["ts"].replace("T", " ").rstrip("Z"),
                _name(result.nodes, a["target"]), str(a["hops"]), f"{a['score']:.2f}",
            )
        console.print(table)
        _print_paths(console, result, list(range(min(3, len(result.paths)))), "Evidence (top suspects)")
        top = result.answer_nodes[0]
        console.print(
            f"\n[dim]Score = type weight {top['type_weight']:g} × (0.6 × proximity + 0.4 × recency) "
            f"for the top suspect: proximity {top['proximity']:.2f}, recency {top['recency']:.2f}.[/dim]"
        )
    print_cypher(console, result.cypher)


def print_pci(console: Console, result) -> None:
    reasons = result.extra["reasons"]
    groups = {"pci_store": "PCI data stores", "consumer": "Consumers", "infrastructure": "Infrastructure"}
    tree = Tree(f"[bold]PCI scope: {len(result.answer_nodes)} nodes[/bold]")
    for key, title in groups.items():
        members = [(a, p) for a, p in zip(result.answer_nodes, result.paths) if a["reason"] == key]
        if not members:
            continue
        branch = tree.add(f"[bold]{title}[/bold] [dim]({reasons[key]})[/dim]")
        for a, path in members:
            line = Text.assemble(_name(result.nodes, a["id"]), (f"  {a['label']}", "dim"))
            if path:
                line.append("   ")
                line.append_text(path_text(path, result.nodes))
            branch.add(line)
    console.print(tree)
    print_cypher(console, result.cypher)


# --- search --------------------------------------------------------------------


def print_resolution(console: Console, resolution) -> None:
    """Say how free text became a node (nothing is printed for an exact id)."""
    if resolution.via == "id":
        return
    how = "fuzzy match" if resolution.fuzzy else "text match"
    line = Text.assemble(
        ("Resolved ", "dim"),
        (f"'{resolution.text}'", "dim italic"),
        (" → ", "dim"),
        (resolution.id, f"bold {LABEL_STYLES.get(resolution.label, '')}"),
        (f" ({resolution.label}, {how})", "dim"),
    )
    console.print(line)
    if resolution.alternatives:
        console.print(f"[dim]Also close: {', '.join(resolution.alternatives)}. Use the exact id to be sure.[/dim]")
    console.print()


def print_find(console: Console, result) -> None:
    extra = result.extra
    console.print(Text.assemble(("Matches for ", "bold"), (f"'{extra['query']}'", "bold italic")))
    note = f"searched: {extra['terms']}" + ("  (fuzzy: no exact matches)" if extra["fuzzy"] else "")
    console.print(f"[dim]{note}[/dim]")
    if not result.answer_nodes:
        console.print("No matches. Try a node name (checkout, payments-db) or a word like 'database' or 'firewall'.")
    else:
        table = Table()
        for col in ("#", "Node", "Type", "Kind", "Score"):
            table.add_column(col, justify="right" if col in {"#", "Score"} else "left")
        for hit in result.answer_nodes:
            table.add_row(
                str(hit["rank"]), _name(result.nodes, hit["id"]), hit["label"], hit["kind"] or "", f"{hit['score']:.2f}"
            )
        console.print(table)
    print_cypher(console, result.cypher)
