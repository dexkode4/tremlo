"""CLI entry point: `tremlo ...` or `python -m tremlo ...`."""
from pathlib import Path

import typer
from rich.console import Console

from tremlo import __version__, config

app = typer.Typer(
    help="Tremlo: see the tremor before you ship.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()

DB_OPTION = typer.Option(config.DB_PATH, "--db", help="Path to the Relate .rl store.")


@app.callback()
def main() -> None:
    """Trace blast radius, root cause and PCI scope across your infrastructure graph."""


@app.command()
def version() -> None:
    """Print the Tremlo version."""
    typer.echo(f"tremlo {__version__}")


@app.command()
def ingest(
    directory: Path = typer.Argument(config.SAMPLE_DIR, help="Folder with terraform/, k8s/, .github/ and changes.json."),
    db: Path = DB_OPTION,
    reset: bool = typer.Option(False, "--reset", help="Delete and recreate the store first."),
) -> None:
    """Build the graph from infrastructure files (safe to re-run)."""
    from tremlo import graph, render
    from tremlo.ingest import run_all

    try:
        with graph.database(db, reset=reset) as conn:
            result = run_all(directory, conn)
    except FileNotFoundError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(1)
    render.print_warnings(console, result.warnings)
    render.print_stats(console, result.nodes, result.edges)
    console.print(f"Ingested {directory} into {db}")


@app.command()
def stats(db: Path = DB_OPTION) -> None:
    """Show node and edge counts in the store."""
    from tremlo import graph, render

    if not db.exists():
        console.print(f"[red]error:[/red] no store at {db}. Run: tremlo ingest sample-infra/ --reset")
        raise typer.Exit(1)
    with graph.database(db, read_only=True) as conn:
        totals = graph.stats(conn)
    render.print_stats(console, totals["nodes"], totals["edges"])
    console.print(f"Store: {db}")


if __name__ == "__main__":
    app()
