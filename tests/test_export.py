import json
import re

import pytest
from typer.testing import CliRunner

from tremlo import config, export, graph
from tremlo.__main__ import app
from tremlo.queries import Hop

runner = CliRunner()


@pytest.fixture(scope="module")
def built(ro):
    data, warnings = export.build_graph(ro)
    assert warnings == []
    return data


def presets(built):
    return {p["id"]: p for p in built["presets"]}


# --- walking a path ----------------------------------------------------------------------


def test_walk_follows_hops_in_reading_order():
    hops = [Hop("checkout", "DEPENDS_ON", "payments"), Hop("payments", "DEPENDS_ON", "sg-payments"),
            Hop("chg-0412", "MODIFIES", "sg-payments")]
    nodes, edges = export.walk(hops)
    assert nodes == ["checkout", "payments", "sg-payments", "chg-0412"]  # the last hop is crossed backwards
    assert edges == ["checkout|DEPENDS_ON|payments", "payments|DEPENDS_ON|sg-payments", "chg-0412|MODIFIES|sg-payments"]


def test_walk_of_nothing():
    assert export.walk([]) == ([], [])


# --- the graph -----------------------------------------------------------------------------


def test_every_node_and_edge_is_exported(built):
    assert len(built["nodes"]) == 35 and len(built["edges"]) == 80
    assert {n["data"]["group"] for n in built["nodes"]} == {"Resource", "Service", "DataStore", "Pipeline", "Change"}
    assert built["meta"]["incident_at"] == "2026-11-30T16:00:00Z"
    assert built["meta"]["incident"]["node"] == "checkout"
    assert sum(built["meta"]["node_counts"].values()) == 35


def test_nodes_carry_what_the_page_shows(built):
    nodes = {n["data"]["id"]: n["data"] for n in built["nodes"]}
    assert nodes["payments-db"]["classification"] == "pci"
    assert nodes["payments"]["props"]["owner_team"] == "payments-eng"
    assert nodes["chg-0412"]["props"]["author"] == "mchen"
    for data in nodes.values():
        assert data["name"] and data["group"] and data["kind"] and data["description"]
    assert "id" not in nodes["payments"]["props"]  # not repeated inside props


def test_edges_are_consistent(built):
    ids = {n["data"]["id"] for n in built["nodes"]}
    edge_ids = [e["data"]["id"] for e in built["edges"]]
    assert len(edge_ids) == len(set(edge_ids))
    for e in built["edges"]:
        d = e["data"]
        assert d["source"] in ids and d["target"] in ids
        assert d["id"] == f"{d['source']}|{d['rel']}|{d['target']}"


def test_export_is_deterministic(ro):
    first, _ = export.build_graph(ro)
    second, _ = export.build_graph(ro)
    assert json.dumps(first) == json.dumps(second)


# --- presets ---------------------------------------------------------------------------------


def test_three_default_presets(built):
    assert [p["id"] for p in built["presets"]] == ["blast:sg-payments", "why:checkout", "pci"]
    for p in built["presets"]:
        assert p["title"] and p["question"] and p["cypher"].startswith("MATCH") and p["layers"] and p["answers"]


def test_blast_tremor_spreads_outward_one_hop_at_a_time(built):
    p = presets(built)["blast:sg-payments"]
    assert [l["nodes"] for l in p["layers"]] == [["sg-payments"], ["payments"], ["checkout"], ["storefront"]]
    assert [l["edges"] for l in p["layers"]] == [
        [],
        ["payments|DEPENDS_ON|sg-payments"],
        ["checkout|DEPENDS_ON|payments"],
        ["storefront|DEPENDS_ON|checkout"],
    ]


def test_blast_answers_flag_pci_and_list_paths(built):
    answers = {a["id"]: a for a in presets(built)["blast:sg-payments"]["answers"]}
    assert answers["payments"]["flag"] == "pci" and answers["checkout"]["flag"] is None
    assert answers["storefront"]["path"].startswith("storefront ─DEPENDS_ON→ checkout")
    assert answers["storefront"]["nodes"] == ["storefront", "checkout", "payments", "sg-payments"]


def test_why_tremor_starts_at_the_change_and_ends_at_the_failing_service(built):
    p = presets(built)["why:checkout"]
    assert [l["nodes"][0] for l in p["layers"]] == ["chg-0412", "sg-payments", "payments", "checkout"]
    assert [l["edges"] for l in p["layers"]] == [
        [],
        ["chg-0412|MODIFIES|sg-payments"],
        ["payments|DEPENDS_ON|sg-payments"],
        ["checkout|DEPENDS_ON|payments"],
    ]
    assert p["focus"] == ["chg-0412", "checkout"]


def test_why_answers_rank_the_culprit_first(built):
    a = presets(built)["why:checkout"]["answers"]
    assert a[0]["flag"] == "culprit" and "chg-0412" in a[0]["title"] and "Tighten sg-payments" in a[0]["detail"]
    assert a[1]["flag"] is None and "chg-0410" in a[1]["title"]
    assert a[0]["path"].endswith("←MODIFIES─ chg-0412")


def test_pci_tremor_layers(built):
    layers = presets(built)["pci"]["layers"]
    assert layers[0]["nodes"] == ["payments-db"]
    assert set(layers[1]["nodes"]) == {"payments", "sg-db", "subnet-private-a", "subnet-private-b"}
    assert set(layers[2]["nodes"]) == {"checkout", "vpc-main"}
    assert layers[3]["nodes"] == ["storefront"]


def test_every_preset_refers_only_to_real_nodes_and_edges(built):
    nodes = {n["data"]["id"] for n in built["nodes"]}
    edges = {e["data"]["id"] for e in built["edges"]}
    for p in built["presets"]:
        for layer in p["layers"]:
            assert set(layer["nodes"]) <= nodes and set(layer["edges"]) <= edges
        for a in p["answers"]:
            assert set(a["nodes"]) <= nodes and set(a["edges"]) <= edges
        assert set(p["focus"]) <= nodes


def test_every_layer_edge_joins_nodes_already_lit(built):
    for p in built["presets"]:
        lit = set()
        for layer in p["layers"]:
            lit |= set(layer["nodes"])
            for edge in layer["edges"]:
                src, _, dst = edge.split("|")
                assert {src, dst} <= lit, f"{p['id']}: {edge} appears before its nodes"


def test_extra_blast_presets(ro):
    data, warnings = export.build_graph(ro, extra_blast=["payments database", "the payments firewall", "zzzzqq"])
    ids = [p["id"] for p in data["presets"]]
    assert ids == ["blast:sg-payments", "why:checkout", "pci", "blast:payments-db"]  # firewall = duplicate, junk skipped
    assert len(warnings) == 1 and "zzzzqq" in warnings[0]


# --- files ------------------------------------------------------------------------------------


def test_write_graph_writes_json_and_js(ro, tmp_path):
    data, files, warnings = export.write_graph(ro, tmp_path / "out")
    names = sorted(f.name for f in files)
    assert names == ["graph.js", "graph.json"] and warnings == []
    assert json.loads((tmp_path / "out" / "graph.json").read_text()) == data
    js = (tmp_path / "out" / "graph.js").read_text()
    assert js.startswith("// Generated by `tremlo export`")
    body = js.split("window.TREMLO_GRAPH = ", 1)[1].rstrip().rstrip(";")
    assert json.loads(body) == data


def test_export_command(store_path, tmp_path):
    out = tmp_path / "web"
    result = runner.invoke(app, ["export", "--out", str(out), "--db", str(store_path), "--path-from", "redis"])
    assert result.exit_code == 0, result.output
    assert "Exported 35 nodes, 80 edges and 4 animations" in result.output
    assert "blast:redis-cache" in (out / "graph.json").read_text()
    # Exporting somewhere other than web/ copies the page too, so the folder opens on its own.
    assert (out / "index.html").read_bytes() == (config.WEB_DIR / "index.html").read_bytes()


def test_export_command_needs_a_store(tmp_path):
    result = runner.invoke(app, ["export", "--out", str(tmp_path), "--db", str(tmp_path / "none.rl")])
    assert result.exit_code == 1 and "tremlo ingest" in " ".join(result.output.split())  # may wrap


# --- the committed web files ---------------------------------------------------------------


def test_committed_export_matches_the_committed_store():
    """If this fails, run `tremlo export` and commit web/graph.json and web/graph.js."""
    store = config.DB_PATH
    if not store.exists() or not (config.WEB_DIR / "graph.json").exists():
        pytest.skip("no committed store or export")
    conn = graph.open_db(store, read_only=True)
    try:
        fresh, _ = export.build_graph(conn)
    finally:
        conn.close()
    assert json.loads((config.WEB_DIR / "graph.json").read_text()) == fresh


WEB_SRC = config.ROOT / "web-src" / "src"


def test_page_is_one_self_contained_file():
    """web/index.html is built from web-src/ with everything inlined, so it works offline and from disk."""
    page = (config.WEB_DIR / "index.html").read_text()
    assert "<title>Tremlo</title>" in page
    assert re.findall(r"<script[^>]*\bsrc=\"([^\"]+)\"", page) == ["graph.js"]  # only the data file is external
    assert not re.findall(r'(?:src|href)="https?://', page)  # no CDN or other network dependency
    assert not re.findall(r'<link[^>]+rel="stylesheet"', page)  # styles and fonts are inlined
    assert len(page) < 2_000_000
    assert not (config.WEB_DIR / "vendor").exists()  # the old Cytoscape build is gone


def test_page_source_never_injects_html():
    """Graph data reaches the page only as React text, never as raw HTML."""
    for source in WEB_SRC.glob("*.js*"):
        text = source.read_text()
        assert "dangerouslySetInnerHTML" not in text and not re.search(r"\.(innerHTML|outerHTML)\s*=", text), source


# --- per-node questions ("Check tremor" / "Why is this failing?") ----------------------------


def test_explore_covers_every_infrastructure_node(built):
    infra = {n["data"]["id"] for n in built["nodes"] if n["data"]["group"] in ("Service", "DataStore", "Resource")}
    assert len(infra) == 23
    assert set(built["explore"]["blast"]) == infra == set(built["explore"]["why"])
    assert set(built["explore"]["cypher"]) == {"blast", "why"}  # stored once, not per node
    assert built["explore"]["why_params"] == {"since": "2026-11-29T16:00:00Z", "at": "2026-11-30T16:00:00Z"}


def test_explore_references_only_real_nodes_and_edges(built):
    nodes = {n["data"]["id"] for n in built["nodes"]}
    edges = {e["data"]["id"] for e in built["edges"]}
    for kind in ("blast", "why"):
        for node_id, p in built["explore"][kind].items():
            assert p["layers"], f"{kind}:{node_id} has nothing to light"
            for layer in p["layers"]:
                assert set(layer["nodes"]) <= nodes and set(layer["edges"]) <= edges
            for a in p["answers"]:
                assert set(a["nodes"]) <= nodes and set(a["edges"]) <= edges


def test_explore_matches_the_command_line_answers(built, ro):
    from tremlo import queries

    for node_id in ("payments-db", "orders-db", "vpc-main", "storefront", "sg-app"):
        expected = [a["id"] for a in queries.blast_radius(ro, node_id).answer_nodes]
        assert [a["id"] for a in built["explore"]["blast"][node_id]["answers"]] == expected
    for node_id in ("checkout", "catalog", "payments", "orders-db", "vpc-main"):
        expected = [a["id"] for a in queries.root_cause(ro, node_id).answer_nodes]
        assert [a["id"] for a in built["explore"]["why"][node_id]["answers"]] == expected


def test_explore_blast_of_a_pci_store(built):
    p = built["explore"]["blast"]["payments-db"]
    assert [l["nodes"] for l in p["layers"]] == [["payments-db"], ["payments"], ["checkout"], ["storefront"]]
    assert p["answers"][0]["flag"] == "pci"


def test_explore_nothing_depends_on_a_leaf(built):
    p = built["explore"]["blast"]["storefront"]
    assert p["answers"] == [] and p["layers"] == [{"nodes": ["storefront"], "edges": []}]
    assert "Nothing depends on storefront" in p["empty"]


def test_explore_why_with_no_changes_explains_itself(built):
    p = built["explore"]["why"]["vpc-main"]
    assert p["answers"] == [] and p["layers"] == [{"nodes": ["vpc-main"], "edges": []}]
    assert "No changes to vpc-main" in p["empty"] and "--window 72h" in p["empty"]


def test_explore_why_starts_at_the_change_even_when_it_hit_the_node_itself(built):
    p = built["explore"]["why"]["catalog"]  # chg-0411 modified catalog directly
    assert [l["nodes"] for l in p["layers"]] == [["chg-0411"], ["catalog"]]
    assert p["layers"][1]["edges"] == ["chg-0411|MODIFIES|catalog"]


def test_explore_why_matches_the_main_preset(built):
    main = presets(built)["why:checkout"]
    lite = built["explore"]["why"]["checkout"]
    assert lite["layers"] == main["layers"] and lite["answers"] == main["answers"]


def test_explore_blast_matches_the_main_preset(built):
    main = presets(built)["blast:sg-payments"]
    lite = built["explore"]["blast"]["sg-payments"]
    assert lite["layers"] == main["layers"] and lite["answers"] == main["answers"]


def test_export_stays_small_enough_to_ship(built):
    assert len(json.dumps(built)) < 250_000  # the Cypher is shared, not repeated per node


def test_page_offers_the_per_node_buttons():
    page = (config.WEB_DIR / "index.html").read_text()
    assert "Check tremor" in page and "Why is this failing?" in page
    source = (WEB_SRC / "data.js").read_text()
    assert "explorePreset" in source and "data.explore" in source


def test_page_reads_the_export_fields_it_needs(built):
    """The page relies on these export fields; renaming one in export.py must fail here first."""
    source = "\n".join(p.read_text() for p in WEB_SRC.glob("*.js*"))
    for preset in built["presets"]:
        for key in ("id", "title", "question", "kind", "layers", "answers", "cypher", "params", "empty"):
            assert key in preset and key in source, key
    node = built["nodes"][0]["data"]
    for key in ("id", "name", "group", "kind", "description", "classification", "source", "props"):
        assert key in node and key in source, key
    for key in ("source", "target", "rel"):
        assert key in built["edges"][0]["data"] and key in source, key
    for key in ("blast", "why", "cypher", "why_params"):
        assert key in built["explore"] and key in source, key
    for key in ("at", "summary", "node"):
        assert key in built["meta"]["incident"] and f"incident.{key}" in source, key


def test_graph_json_doc_lists_every_exported_field(built):
    """docs/graph-json.md must mention every field the export writes, so the documented format stays true."""
    doc = (config.ROOT / "docs" / "graph-json.md").read_text()
    preset = built["presets"][0]
    fields = {
        *built, *built["meta"], *built["nodes"][0]["data"], *built["edges"][0]["data"],
        *preset, *preset["answers"][0], *preset["layers"][0], *built["explore"],
        *next(iter(built["explore"]["blast"].values())),
    }
    missing = sorted(f for f in fields if f"`{f}`" not in doc and f'"{f}"' not in doc)
    assert not missing, f"document these fields in docs/graph-json.md: {missing}"
