from rich.console import Console

from tremlo import queries, render
from tremlo.queries import Hop


def test_forward_path():
    hops = [Hop("checkout", "DEPENDS_ON", "payments"), Hop("payments", "DEPENDS_ON", "sg-payments")]
    assert render.format_path(hops) == "checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments"


def test_path_with_change_hop_points_back():
    hops = [
        Hop("checkout", "DEPENDS_ON", "payments"),
        Hop("payments", "DEPENDS_ON", "sg-payments"),
        Hop("chg-0412", "MODIFIES", "sg-payments"),
    ]
    assert render.format_path(hops) == (
        "checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412"
    )


def test_empty_path():
    assert render.format_path([]) == ""


def capture(printer, result):
    console = Console(record=True, width=120, force_terminal=False)
    printer(console, result)
    return console.export_text()


def test_blast_output_has_paths_and_cypher(ro):
    out = capture(render.print_blast, queries.blast_radius(ro, "sg-payments"))
    assert "storefront ─DEPENDS_ON→ checkout" in out
    assert "PCI warning" in out and "payments → payments-db" in out
    assert "MATCH p" in out


def test_why_output_names_the_culprit_and_path(ro):
    out = capture(render.print_why, queries.root_cause(ro, "checkout"))
    assert "chg-0412" in out and "Tighten sg-payments ingress" in out
    assert "checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412" in out
    assert "MATCH p" in out


def test_why_output_when_nothing_found(ro):
    out = capture(render.print_why, queries.root_cause(ro, "checkout", window="30m"))
    assert "No changes" in out


def test_pci_output_groups_by_reason(ro):
    out = capture(render.print_pci, queries.pci_scope(ro))
    for text in ("PCI data stores", "Consumers", "Infrastructure", "sg-db", "payments-db"):
        assert text in out
