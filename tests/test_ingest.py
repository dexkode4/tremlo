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



# Real `terraform show -json` output, shaped like a small AWS test deployment: references hold
# cloud ids, `depends_on` holds addresses, tags can be null, and names repeat across types.
def _res(address, values, depends_on=None, mode="managed"):
    rtype, name = address.split(".")[-2:]
    res = {"address": address, "mode": mode, "type": rtype, "name": name,
           "provider_name": "registry.terraform.io/hashicorp/aws", "values": values}
    if depends_on is not None:
        res["depends_on"] = depends_on
    return res


REAL_STATE = {"values": {"root_module": {
    "resources": [
        _res("aws_vpc.main", {"id": "vpc-0a9f", "arn": "arn:aws:ec2:eu-west-1:1:vpc/vpc-0a9f",
                              "tags": {"Name": "test"}}),
        _res("aws_subnet.private_a", {"id": "subnet-01", "vpc_id": "vpc-0a9f", "tags": None},
             ["aws_vpc.main"]),
        _res("aws_security_group.app", {"id": "sg-0914", "vpc_id": "vpc-0a9f", "tags": None,
                                        "ingress": []}, ["aws_vpc.main"]),
        _res("aws_security_group.db", {"id": "sg-0c7c", "vpc_id": "vpc-0a9f", "tags": None, "ingress": [
            {"from_port": 5432, "protocol": "tcp", "cidr_blocks": [], "security_groups": ["sg-0914"]}]},
             ["aws_security_group.app", "aws_vpc.main"]),
        _res("aws_iam_role.app", {"id": "test-app", "arn": "arn:aws:iam::1:role/test-app", "tags": None}),
        _res("data.aws_caller_identity.me", {"account_id": "1"}, mode="data"),
    ],
    "child_modules": [{"address": "module.cache", "resources": [
        _res("module.cache.aws_elasticache_cluster.redis",
             {"id": "redis-1", "security_group_ids": ["sg-0914"], "tags": None},
             ["aws_security_group.app"]),
    ]}],
}}}


@pytest.fixture
def real_state(tmp_path):
    import json
    from pathlib import Path

    from tremlo.ingest.terraform import parse_terraform

    path = Path(tmp_path) / "terraform.tfstate.json"
    path.write_text(json.dumps(REAL_STATE))
    nodes, edges, _ = parse_terraform(path, Path(tmp_path))
    return {n.id: n for n in nodes}, {(e.src, e.dst) for e in edges}


def test_real_state_names_that_repeat_use_the_address(real_state):
    nodes, _ = real_state
    assert set(nodes) == {"main", "private_a", "aws_security_group.app", "db", "aws_iam_role.app", "redis"}


def test_real_state_skips_data_sources(real_state):
    nodes, _ = real_state
    assert not any("caller_identity" in node_id for node_id in nodes)


def test_real_state_cloud_ids_and_addresses_become_edges(real_state):
    _, edges = real_state
    assert edges == {
        ("private_a", "main"),
        ("aws_security_group.app", "main"),
        ("db", "main"),
        ("db", "aws_security_group.app"),
        ("redis", "aws_security_group.app"),
    }


def test_real_state_ingress_names_the_source_firewall(real_state):
    nodes, _ = real_state
    assert "Allows tcp 5432 from aws_security_group.app." in nodes["db"].props["description"]


def test_ambiguous_reference_is_left_unresolved(tmp_path):
    import json
    from pathlib import Path

    from tremlo.ingest.terraform import parse_terraform

    state = {"values": {"root_module": {"resources": [
        _res("aws_vpc.a", {"id": "shared"}),
        _res("aws_vpc.b", {"id": "shared"}),
        _res("aws_subnet.s", {"id": "subnet-1", "vpc_id": "shared"}),
    ]}}}
    path = Path(tmp_path) / "terraform.tfstate.json"
    path.write_text(json.dumps(state))
    _, edges, _ = parse_terraform(path, Path(tmp_path))
    assert [(e.src, e.dst) for e in edges] == [("s", "shared")]
