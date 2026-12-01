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
