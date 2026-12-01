import pytest

from tremlo import search
from tremlo.queries import NodeNotFound


def top(ro, text, k=3):
    return [h["id"] for h in search.find_node(ro, text, k=k).answer_nodes]


# --- normalisation -------------------------------------------------------------


def test_tokens_drop_noise_and_status_codes():
    assert search.tokens("checkout is throwing 502s") == ["checkout"]
    assert search.tokens("Why is the payments DB down?") == ["payments", "db"]


def test_tokens_keep_hyphenated_ids_as_parts():
    assert search.tokens("sg-payments") == ["sg", "payments"]


@pytest.mark.parametrize("text", ['a:b "c*', "((()))", "AND OR NOT", "502s", "   ", ""])
def test_unsearchable_text_is_rejected(text):
    with pytest.raises(ValueError):
        search.normalize(text)


def test_normalize_adds_plurals_and_synonyms():
    query = search.normalize("k8s payment")
    assert {"k8s", "kubernetes", "eks", "payment", "payments"} <= set(query.split())


def test_search_syntax_characters_cannot_reach_the_index(ro):
    assert top(ro, "checkout) OR (x") == top(ro, "checkout")
    assert top(ro, "checkout* AND payments~2") == top(ro, "checkout payments")


# --- find_node -----------------------------------------------------------------


def test_checkout_502s_finds_checkout_first(ro):
    assert top(ro, "checkout 502s", k=5)[0] == "checkout"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("checkout is throwing 502s", "checkout"),
        ("payments firewall", "sg-payments"),
        ("the payments firewall", "sg-payments"),
        ("the payments database", "payments-db"),
        ("payment db", "payments-db"),
        ("orders database", "orders-db"),
        ("redis", "redis-cache"),
        ("cache", "redis-cache"),
        ("load balancer", "alb-public"),
        ("k8s cluster", "eks-cluster"),
        ("s3 bucket", "s3-assets"),
        ("terraform", "terraform-apply"),
        ("iam role for payments", "iam-role-payments"),
        ("storefront is down", "storefront"),
        ("who deploys payments", "deploy-payments"),
        ("card data", "payments-db"),
    ],
)
def test_incident_phrases_find_the_right_node(ro, text, expected):
    assert top(ro, text)[0] == expected


def test_exact_id_always_ranks_first(ro):
    for node_id in ("sg-payments", "payments", "checkout", "vpc-main", "chg-0412"):
        assert top(ro, node_id, k=1) == [node_id]


def test_services_outrank_their_pipelines_and_changes(ro):
    ranked = top(ro, "checkout", k=5)
    assert ranked[0] == "checkout"
    assert ranked.index("deploy-checkout") < ranked.index("chg-0398")  # pipeline before change record


def test_more_matched_words_beat_a_stronger_single_match(ro):
    # payments-db alone scores higher on BM25, but sg-payments matches both words.
    assert top(ro, "payments firewall")[0] == "sg-payments"


def test_k_limits_results_and_ranks_are_numbered(ro):
    hits = search.find_node(ro, "payments", k=2).answer_nodes
    assert len(hits) == 2 and [h["rank"] for h in hits] == [1, 2]


def test_exclude_labels(ro):
    hits = search.find_node(ro, "checkout", k=10, exclude_labels=("Change", "Pipeline")).answer_nodes
    assert all(h["label"] not in ("Change", "Pipeline") for h in hits)


def test_find_returns_cypher_and_scores(ro):
    result = search.find_node(ro, "payments firewall")
    assert "SEARCH n IN (FULLTEXT INDEX" in result.cypher
    assert all(h["score"] > 0 for h in result.answer_nodes)
    assert result.extra["fuzzy"] is False
    assert result.to_dict()["kind"] == "find"


def test_typos_fall_back_to_fuzzy_matching(ro):
    result = search.find_node(ro, "chekout")
    assert result.extra["fuzzy"] is True
    assert result.answer_nodes[0]["id"] == "checkout"


def test_gibberish_matches_nothing(ro):
    assert search.find_node(ro, "zzzzqq").answer_nodes == []


# --- resolve -------------------------------------------------------------------


def test_resolve_exact_id(ro):
    r = search.resolve(ro, "sg-payments")
    assert (r.id, r.via, r.label) == ("sg-payments", "id", "Resource")


def test_resolve_exact_id_wins_even_for_a_change(ro):
    assert search.resolve(ro, "chg-0412").id == "chg-0412"


def test_resolve_free_text(ro):
    r = search.resolve(ro, "checkout 502s")
    assert (r.id, r.via, r.fuzzy) == ("checkout", "search", False)


def test_resolve_never_picks_a_change_from_text(ro):
    assert search.resolve(ro, "tighten ingress to 10.0.2.0/24").label != "Change"


def test_resolve_typo_is_marked_fuzzy(ro):
    r = search.resolve(ro, "paymnts")
    assert (r.id, r.fuzzy) == ("payments", True)


def test_resolve_reports_close_alternatives(ro):
    r = search.resolve(ro, "database")  # ambiguous on purpose: three databases
    assert r.id not in r.alternatives
    assert set(r.alternatives) <= {"catalog-db", "payments-db", "orders-db"} and r.alternatives


def test_resolve_has_no_alternatives_when_clear(ro):
    assert search.resolve(ro, "checkout 502s").alternatives == []


def test_resolve_unknown_raises_with_suggestions(ro):
    with pytest.raises(NodeNotFound):
        search.resolve(ro, "zzzzqq")


def test_resolve_unsearchable_raises_not_found(ro):
    with pytest.raises(NodeNotFound):
        search.resolve(ro, "502s")
