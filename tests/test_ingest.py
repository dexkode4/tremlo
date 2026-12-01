import pytest

from tremlo import config, graph
from tremlo.ingest import run_all


def count_edges(conn, src, rel, dst):
    rows = graph.run(
        conn,
        f"MATCH (a:Node {{id: $a}})-[r:{rel}]->(b:Node {{id: $b}}) RETURN count(r) AS c",
        {"a": src, "b": dst},
    )
    return rows[0]["c"]


def test_node_counts_per_label(result):
    assert result.nodes == {"Resource": 13, "Service": 6, "DataStore": 4, "Pipeline": 4, "Change": 8}
    assert sum(result.nodes.values()) == 35


def test_edge_counts_per_type(result):
    assert result.edges == {
        "DEPENDS_ON": 38,
        "DEPLOYS": 20,
        "MODIFIES": 7,
        "PRODUCED_BY": 6,
        "READS_FROM": 5,
        "WRITES_TO": 4,
    }


def test_no_warnings(result):
    assert result.warnings == []


def test_every_node_has_required_properties(conn):
    rows = graph.run(
        conn,
        "MATCH (n:Node) WHERE n.name IS NULL OR n.kind IS NULL OR n.description IS NULL "
        "OR n.source IS NULL RETURN n.id AS id",
    )
    assert rows == []


def test_sources_are_relative(conn):
    rows = graph.run(conn, "MATCH (n:Node) WHERE n.source STARTS WITH '/' RETURN n.id AS id")
    assert rows == []


def test_ids_are_unique(conn):
    rows = graph.run(conn, "MATCH (n:Node) RETURN n.id AS id, count(*) AS c")
    assert all(r["c"] == 1 for r in rows)


def test_ingest_is_idempotent(tmp_path):
    conn = graph.open_db(tmp_path / "idem.rl", reset=True)
    try:
        first = run_all(config.SAMPLE_DIR, conn)
        second = run_all(config.SAMPLE_DIR, conn)
    finally:
        conn.close()
    assert (first.nodes, first.edges) == (second.nodes, second.edges)


def test_reset_recreates_store(tmp_path):
    path = tmp_path / "reset.rl"
    for _ in range(2):
        conn = graph.open_db(path, reset=True)
        run_all(config.SAMPLE_DIR, conn)
        conn.close()
    conn = graph.open_db(path, read_only=True)
    try:
        assert sum(graph.stats(conn)["nodes"].values()) == 35
    finally:
        conn.close()


@pytest.mark.parametrize(
    "src, rel, dst",
    [
        ("checkout", "DEPENDS_ON", "payments"),
        ("payments", "DEPENDS_ON", "sg-payments"),
        ("payments", "WRITES_TO", "payments-db"),
        ("payments", "READS_FROM", "payments-db"),
        ("storefront", "DEPENDS_ON", "checkout"),
        ("checkout", "DEPENDS_ON", "auth"),
        ("checkout", "READS_FROM", "orders-db"),
        ("checkout", "WRITES_TO", "redis-cache"),
        ("notifications", "READS_FROM", "orders-db"),
        ("catalog", "DEPENDS_ON", "s3-assets"),
        ("payments-db", "DEPENDS_ON", "sg-db"),
        ("sg-payments", "DEPENDS_ON", "vpc-main"),
        ("deploy-checkout", "DEPLOYS", "checkout"),
        ("terraform-apply", "DEPLOYS", "sg-payments"),
        ("chg-0412", "MODIFIES", "sg-payments"),
        ("chg-0412", "PRODUCED_BY", "terraform-apply"),
    ],
)
def test_key_edges_exist(conn, src, rel, dst):
    assert count_edges(conn, src, rel, dst) == 1


def test_notifications_never_writes_orders_db(conn):
    assert count_edges(conn, "notifications", "WRITES_TO", "orders-db") == 0


def test_readme_change_modifies_nothing(conn):
    rows = graph.run(conn, "MATCH (:Change {id: 'chg-0414'})-[r:MODIFIES]->() RETURN count(r) AS c")
    assert rows[0]["c"] == 0


def test_classifications(conn):
    rows = graph.run(conn, "MATCH (d:DataStore) RETURN d.id AS id, d.classification AS c")
    assert {r["id"]: r["c"] for r in rows} == {
        "payments-db": "pci",
        "orders-db": "pii",
        "catalog-db": "internal",
        "redis-cache": "internal",
    }


def test_incident_metadata_is_stored(conn):
    rows = graph.run(conn, "MATCH (m:Meta {id: 'incident'}) RETURN m.at AS at")
    assert rows == [{"at": "2026-11-30T16:00:00Z"}]


def test_meta_is_not_part_of_the_graph(conn):
    assert graph.run(conn, "MATCH (m:Meta:Node) RETURN count(m) AS c")[0]["c"] == 0


def test_fulltext_index_finds_nodes(conn):
    rows = graph.run(
        conn,
        "MATCH (n) SEARCH n IN (FULLTEXT INDEX node_text FOR 'payments firewall' LIMIT 1) "
        "SCORE AS s RETURN n.id AS id",
    )
    assert rows == [{"id": "sg-payments"}]


def test_unknown_edge_endpoint_is_skipped_with_warning(tmp_path):
    from tremlo.ingest import load_specs
    from tremlo.ingest.model import EdgeSpec

    conn = graph.open_db(tmp_path / "warn.rl", reset=True)
    try:
        warnings = load_specs(conn, "test", [], [EdgeSpec("nope", "DEPENDS_ON", "also-nope")])
        assert len(warnings) == 1 and "nope" in warnings[0]
        assert graph.stats(conn)["edges"] == {}
    finally:
        conn.close()


def test_labels_and_rel_types_are_whitelisted(tmp_path):
    conn = graph.open_db(tmp_path / "wl.rl", reset=True)
    try:
        with pytest.raises(ValueError):
            graph.upsert_node(conn, "Service) DETACH DELETE (x", "a", {})
        with pytest.raises(ValueError):
            graph.upsert_edge(conn, "a", "DEPENDS_ON]->() DELETE (a", "b")
    finally:
        conn.close()


def test_failed_transaction_rolls_back(tmp_path):
    conn = graph.open_db(tmp_path / "rb.rl", reset=True)
    try:
        with pytest.raises(RuntimeError):
            with graph.transaction(conn):
                graph.upsert_node(conn, "Service", "x", {"name": "x"})
                raise RuntimeError("boom")
        assert graph.stats(conn)["nodes"] == {}
    finally:
        conn.close()
