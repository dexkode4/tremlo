import pytest

from tremlo import queries
from tremlo.queries import Hop, NodeNotFound


def ids(result):
    return [a["id"] for a in result.answer_nodes]


# --- blast radius --------------------------------------------------------------


def test_blast_radius_of_sg_payments(ro):
    result = queries.blast_radius(ro, "sg-payments")
    assert ids(result) == ["payments", "checkout", "storefront"]
    assert [a["hops"] for a in result.answer_nodes] == [1, 2, 3]


def test_blast_paths_read_dependent_to_target(ro):
    result = queries.blast_radius(ro, "sg-payments")
    storefront_path = result.paths[ids(result).index("storefront")]
    assert storefront_path == [
        Hop("storefront", "DEPENDS_ON", "checkout"),
        Hop("checkout", "DEPENDS_ON", "payments"),
        Hop("payments", "DEPENDS_ON", "sg-payments"),
    ]


def test_blast_flags_services_touching_pci_data(ro):
    result = queries.blast_radius(ro, "sg-payments")
    flagged = {a["id"] for a in result.answer_nodes if a["pci"]}
    assert flagged == {"payments"}
    assert result.extra["pci"]["touching"] == [{"node": "payments", "datastores": ["payments-db"]}]


def test_blast_lists_pipelines_that_deploy_affected_nodes(ro):
    result = queries.blast_radius(ro, "sg-payments")
    deploys = {p["pipeline"]: p["deploys"] for p in result.extra["pipelines"]}
    assert deploys["deploy-payments"] == ["payments"]
    assert deploys["deploy-checkout"] == ["checkout"]
    assert deploys["terraform-apply"] == ["sg-payments"]


def test_blast_of_pci_datastore_flags_itself(ro):
    result = queries.blast_radius(ro, "payments-db")
    assert ids(result) == ["payments", "checkout", "storefront"]
    assert result.extra["pci"]["datastores"] == ["payments-db"]


def test_blast_follows_reads_from(ro):
    assert set(ids(queries.blast_radius(ro, "orders-db"))) == {"checkout", "storefront", "notifications"}


def test_blast_of_leaf_is_empty(ro):
    assert queries.blast_radius(ro, "storefront").answer_nodes == []


def test_blast_unknown_node_suggests_ids(ro):
    with pytest.raises(NodeNotFound) as err:
        queries.blast_radius(ro, "paymnts")
    assert "payments" in err.value.suggestions


# --- root cause ----------------------------------------------------------------


def test_root_cause_of_checkout_ranks_planted_change_first(ro):
    result = queries.root_cause(ro, "checkout")
    assert ids(result)[0] == "chg-0412"
    assert result.answer_nodes[0]["target"] == "sg-payments"
    assert result.answer_nodes[0]["hops"] == 2


def test_root_cause_beats_the_closer_auth_decoy(ro):
    result = queries.root_cause(ro, "checkout")
    assert ids(result) == ["chg-0412", "chg-0410"]
    decoy = result.answer_nodes[1]
    assert decoy["hops"] == 1  # closer, yet ranked lower
    assert result.answer_nodes[0]["score"] > decoy["score"]


def test_root_cause_evidence_path(ro):
    result = queries.root_cause(ro, "checkout")
    assert result.paths[0] == [
        Hop("checkout", "DEPENDS_ON", "payments"),
        Hop("payments", "DEPENDS_ON", "sg-payments"),
        Hop("chg-0412", "MODIFIES", "sg-payments"),
    ]


def test_incident_names_the_failing_service(ro):
    assert queries.incident(ro) == {
        "at": "2026-11-30T16:00:00Z",
        "summary": "checkout returns 502s: it can no longer reach payments",
        "node": "checkout",
    }


def test_incident_drops_a_node_that_is_not_in_the_graph(tmp_path):
    import json, shutil
    from tremlo import config, graph
    from tremlo.ingest import run_all

    infra = tmp_path / "infra"
    shutil.copytree(config.SAMPLE_DIR, infra)
    changes = json.loads((infra / "changes.json").read_text())
    changes["incident_node"] = "no-such-service"
    (infra / "changes.json").write_text(json.dumps(changes))
    conn = graph.open_db(tmp_path / "t.rl", reset=True)
    try:
        run_all(infra, conn)
        assert queries.incident(conn)["node"] is None
    finally:
        conn.close()


def test_root_cause_defaults_to_the_stored_incident_time(ro):
    extra = queries.root_cause(ro, "checkout").extra
    assert extra["at"] == "2026-11-30T16:00:00Z"
    assert extra["since"] == "2026-11-29T16:00:00Z"
    assert extra["at_is_incident_default"] is True


@pytest.mark.parametrize(
    "window, expected",
    [
        ("30m", []),
        ("3h", ["chg-0412"]),
        ("24h", ["chg-0412", "chg-0410"]),
    ],
)
def test_root_cause_respects_the_window(ro, window, expected):
    assert ids(queries.root_cause(ro, "checkout", window=window)) == expected


def test_root_cause_wide_window_adds_older_changes(ro):
    found = set(ids(queries.root_cause(ro, "checkout", window="72h")))
    assert {"chg-0412", "chg-0410", "chg-0398", "chg-0405"} <= found
    assert "chg-0401" not in found  # 73h before the incident


def test_root_cause_excludes_changes_outside_the_dependency_subgraph(ro):
    found = set(ids(queries.root_cause(ro, "checkout", window="72h")))
    assert not {"chg-0411", "chg-0413", "chg-0414"} & found  # catalog, notifications, README


def test_root_cause_includes_the_failing_node_itself(ro):
    result = queries.root_cause(ro, "catalog")
    assert ids(result)[0] == "chg-0411"
    assert result.answer_nodes[0]["hops"] == 0
    assert result.paths[0] == [Hop("chg-0411", "MODIFIES", "catalog")]


def test_root_cause_ignores_changes_after_the_failure(ro):
    assert ids(queries.root_cause(ro, "checkout", at="2026-11-30T13:00:00Z")) == ["chg-0410"]


def test_root_cause_accepts_offset_timestamps(ro):
    a = queries.root_cause(ro, "checkout", at="2026-11-30T17:00:00+01:00")
    assert a.extra["at"] == "2026-11-30T16:00:00Z"


def test_root_cause_of_storefront_still_finds_the_culprit(ro):
    assert ids(queries.root_cause(ro, "storefront"))[0] == "chg-0412"


@pytest.mark.parametrize("window", ["banana", "0h", "-3h", "24", ""])
def test_bad_windows_are_rejected(ro, window):
    with pytest.raises(ValueError):
        queries.root_cause(ro, "checkout", window=window)


def test_bad_time_is_rejected(ro):
    with pytest.raises(ValueError):
        queries.root_cause(ro, "checkout", at="yesterday")


def test_parse_window():
    assert queries.parse_window("30m").total_seconds() == 1800
    assert queries.parse_window("2h").total_seconds() == 7200
    assert queries.parse_window("3d").total_seconds() == 3 * 86400


# --- PCI scope -----------------------------------------------------------------


def test_pci_scope_members(ro):
    result = queries.pci_scope(ro)
    found = set(ids(result))
    assert {"payments", "payments-db", "sg-db"} <= found
    assert {"checkout", "storefront"} <= found  # reach the PCI store through payments
    assert not {"catalog", "catalog-db", "orders-db", "notifications", "auth"} & found


def test_pci_scope_gives_each_node_a_reason_and_path(ro):
    result = queries.pci_scope(ro)
    by_id = dict(zip(ids(result), zip(result.answer_nodes, result.paths)))
    assert by_id["payments-db"][0]["reason"] == "pci_store"
    assert by_id["payments"][0]["reason"] == "consumer"
    assert by_id["sg-db"][0]["reason"] == "infrastructure"
    assert by_id["sg-db"][1] == [Hop("payments-db", "DEPENDS_ON", "sg-db")]
    assert by_id["payments"][1][-1].dst == "payments-db"


def test_pci_scope_lists_each_node_once(ro):
    found = ids(queries.pci_scope(ro))
    assert len(found) == len(set(found))


# --- results and helpers -------------------------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        lambda c: queries.blast_radius(c, "sg-payments"),
        lambda c: queries.root_cause(c, "checkout"),
        lambda c: queries.pci_scope(c),
    ],
)
def test_every_result_has_cypher_paths_and_json(ro, call):
    result = call(ro)
    assert result.cypher.strip().startswith("MATCH")
    assert result.answer_nodes and result.paths
    assert len(result.paths) == len(result.answer_nodes)  # paths[i] is evidence for answer_nodes[i]
    as_dict = result.to_dict()
    assert as_dict["cypher"] == result.cypher
    assert all(set(h) == {"src", "rel", "dst"} for p in as_dict["paths"] for h in p)


def test_result_nodes_cover_every_path_node(ro):
    result = queries.root_cause(ro, "checkout")
    for path in result.paths:
        for hop in path:
            assert hop.src in result.nodes and hop.dst in result.nodes


def test_get_node(ro):
    node = queries.get_node(ro, "payments-db")
    assert node["properties"]["classification"] == "pci"
    assert "DataStore" in node["labels"]


def test_get_node_unknown(ro):
    with pytest.raises(NodeNotFound):
        queries.get_node(ro, "nope")


def test_neighbors(ro):
    one = queries.neighbors(ro, "payments", depth=1)
    assert {"checkout", "sg-payments", "payments-db", "iam-role-payments", "deploy-payments"} <= set(ids(one))
    two = queries.neighbors(ro, "payments", depth=2)
    assert len(two.answer_nodes) > len(one.answer_nodes)
    assert {"src": "checkout", "rel": "DEPENDS_ON", "dst": "payments"} in one.extra["edges"]


@pytest.mark.parametrize("depth", [0, 5, -1])
def test_neighbors_depth_is_bounded(ro, depth):
    with pytest.raises(ValueError):
        queries.neighbors(ro, "payments", depth=depth)
