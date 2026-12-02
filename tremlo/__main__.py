"""CLI entry point: `tremlo ...` or `python -m tremlo ...`."""
from pathlib import Path

import json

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


JSON_OPTION = typer.Option(False, "--json", help="Print machine-readable JSON instead of tables.")


def _open_store(db: Path):
    """Open the store read-only, or exit with a helpful message."""
    from tremlo import graph

    if not db.exists():
        console.print(f"[red]error:[/red] no store at {db}. Run: tremlo ingest sample-infra/ --reset")
        raise typer.Exit(1)
    return graph.database(db, read_only=True)


def _run_query(db: Path, as_json: bool, run, printer, text: str | None = None) -> None:
    """Open the store, optionally resolve `text` to a node id, call `run(conn, node_id)`, then print.

    `text` may be an exact node id or free text such as "checkout 502s".
    """
    from tremlo import search
    from tremlo.queries import NodeNotFound

    resolution = None
    try:
        with _open_store(db) as conn:
            node_id = None
            if text is not None:
                resolution = search.resolve(conn, text)
                node_id = resolution.id
            result = run(conn, node_id)
    except NodeNotFound as exc:
        console.print(f"[red]error:[/red] nothing matches '{exc.node_id}' (not a node id, and no text match).")
        if exc.suggestions:
            console.print(f"Did you mean: {', '.join(exc.suggestions)}?")
        raise typer.Exit(1)
    except ValueError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(2)
    if as_json:
        data = result.to_dict()
        if resolution is not None:
            data["extra"]["resolved"] = resolution.to_dict()
        typer.echo(json.dumps(data, indent=2))
    else:
        if resolution is not None:
            from tremlo import render

            render.print_resolution(console, resolution)
        printer(console, result)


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


@app.command()
def find(
    text: str = typer.Argument(..., help='What to look for, e.g. "checkout 502s" or "payments firewall".'),
    top: int = typer.Option(5, "--top", "-k", min=1, max=25, help="How many matches to show."),
    db: Path = DB_OPTION,
    as_json: bool = JSON_OPTION,
) -> None:
    """Find nodes by plain text (names and descriptions)."""
    from tremlo import render, search

    _run_query(db, as_json, lambda c, _: search.find_node(c, text, k=top), render.print_find)


@app.command()
def blast(
    node: str = typer.Argument(..., help='Node id (sg-payments) or text ("the payments firewall").'),
    db: Path = DB_OPTION,
    as_json: bool = JSON_OPTION,
) -> None:
    """Check the tremor: what could be affected if this changes (everything that depends on it)."""
    from tremlo import queries, render

    _run_query(db, as_json, lambda c, nid: queries.blast_radius(c, nid), render.print_blast, text=node)


@app.command()
def why(
    node: str = typer.Argument(..., help='Failing node id (checkout) or text ("checkout 502s").'),
    at: str = typer.Option(None, "--at", help="Time of the failure, ISO-8601 (default: the stored incident time)."),
    window: str = typer.Option("24h", "--window", help="How far back to look: 30m, 24h, 3d."),
    db: Path = DB_OPTION,
    as_json: bool = JSON_OPTION,
) -> None:
    """Why is this failing? Recent changes to it or its dependencies, most suspect first."""
    from tremlo import queries, render

    _run_query(
        db, as_json, lambda c, nid: queries.root_cause(c, nid, at=at, window=window), render.print_why, text=node
    )


@app.command()
def pci(db: Path = DB_OPTION, as_json: bool = JSON_OPTION) -> None:
    """What is in PCI scope, and why?"""
    from tremlo import queries, render

    _run_query(db, as_json, lambda c, _: queries.pci_scope(c), render.print_pci)


@app.command()
def export(
    out: Path = typer.Option(config.WEB_DIR, "--out", help="Folder to write graph.json and graph.js into."),
    path_from: list[str] = typer.Option(
        None, "--path-from", help='Also add a blast-radius animation from this node (id or text). Repeatable.'
    ),
    db: Path = DB_OPTION,
) -> None:
    """Export the graph and demo answers for the browser view (web/index.html)."""
    from tremlo import export as exporter

    with _open_store(db) as conn:
        data, files, warnings = exporter.write_graph(conn, out, extra_blast=path_from)
    for warning in warnings:
        console.print(f"[yellow]warning:[/yellow] {warning}")
    console.print(
        f"Exported {len(data['nodes'])} nodes, {len(data['edges'])} edges and {len(data['presets'])} animations:"
    )
    for file in files:
        console.print(f"  {file}")
    console.print("View it: [bold]make web[/bold]  (or open web/index.html directly)")


@app.command()
def serve(
    port: int = typer.Option(8000, "--port", help="Port on 127.0.0.1."),
    db: Path = DB_OPTION,
    export_first: bool = typer.Option(True, "--export/--no-export", help="Refresh web/graph.js from the store first."),
) -> None:
    """Serve the browser view on localhost, with plain-English questions (needs an LLM key)."""
    from tremlo import export as exporter
    from tremlo import serve as server

    if export_first:
        with _open_store(db) as conn:
            exporter.write_graph(conn, config.WEB_DIR)
    elif not db.exists():
        console.print(f"[red]error:[/red] no store at {db}. Run: tremlo ingest sample-infra/ --reset")
        raise typer.Exit(1)
    status = server.ask_status()
    try:
        httpd = server.make_server(server.App(db.resolve(), config.WEB_DIR), port)
    except OSError as exc:
        console.print(f"[red]error:[/red] cannot listen on port {port}: {exc.strerror}. Try --port 8001.")
        raise typer.Exit(1)
    console.print(f"Tremlo is running at [bold]http://localhost:{port}[/bold]  (Ctrl+C to stop)")
    if status["available"]:
        console.print(f"Plain-English questions: on ({status['provider']} · {status['model']}). Each one uses API credit.")
    else:
        console.print(f"Plain-English questions: off. {status['reason']}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        console.print("\nStopped.")
    finally:
        httpd.server_close()


@app.command("mcp-config")
def mcp_config(db: Path = DB_OPTION) -> None:
    """Print a ready-to-paste MCP server config (read-only) for Claude Desktop, Claude Code or any MCP agent."""
    import shutil

    relate_bin = shutil.which("relate") or str(Path.home() / ".local" / "bin" / "relate")
    if not Path(relate_bin).exists():
        console.print("[red]error:[/red] the `relate` command-line tool is not installed.")
        console.print("It serves the MCP interface. Install it from https://relatedb.ai/docs/get-started/install/")
        raise typer.Exit(1)
    if not db.exists():
        console.print(f"[yellow]warning:[/yellow] no store at {db} yet. Run: tremlo ingest sample-infra/ --reset", style=None)
    config_json = {
        "mcpServers": {
            "tremlo": {
                "command": relate_bin,
                "args": ["serve", "--mcp", "stdio", "--database", str(db.resolve()), "--read-only"],
            }
        }
    }
    typer.echo(json.dumps(config_json, indent=2))


@app.command()
def ask(
    question: str = typer.Argument(..., help='A question in plain English, e.g. "checkout is throwing 502s, what changed?".'),
    db: Path = DB_OPTION,
) -> None:
    """Ask in plain English (needs an LLM API key; see .env.example)."""
    from tremlo import agent

    provider = agent.provider_name()
    problem = agent.provider_error(provider)
    if problem:
        console.print(f"[red]error:[/red] {problem}")
        raise typer.Exit(1)
    if not agent.has_api_key(provider):
        key = agent.KEY_VARS[provider][0]
        console.print(f"[yellow]`tremlo ask` needs an API key for {provider}, and {key} is not set.[/yellow]")
        console.print(f"Copy .env.example to .env and set {key} (or export it), then run this again.")
        console.print("Everything else works without a key. The closest command for your question:")
        console.print(f"  [bold]{agent.suggest_command(question)}[/bold]")
        raise typer.Exit(1)
    try:
        backend = agent.make_backend(provider)
    except RuntimeError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(1)

    console.print(f"[dim]{backend.provider} · {backend.model}[/dim]")
    try:
        with _open_store(db) as conn:
            result = agent.Agent(conn, backend, console=console).ask(question)
    except agent.LLMError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(1)
    except Exception as exc:
        message = backend.describe_error(exc)
        if message is None:
            raise
        console.print(f"[red]error:[/red] {message}")
        raise typer.Exit(1)
    agent.print_answer(console, result)


if __name__ == "__main__":
    app()
