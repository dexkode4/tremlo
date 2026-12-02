"""Agent tests. No network and no API key: a scripted fake stands in for the model."""
import json
from types import SimpleNamespace

import pytest
import relate
from rich.console import Console

from tremlo import agent, graph


# --- a scripted stand-in for the Anthropic client -------------------------------------


def text(t):
    return SimpleNamespace(type="text", text=t)


def tool_use(tool_id, name, **tool_input):
    return SimpleNamespace(type="tool_use", id=tool_id, name=name, input=tool_input)


def reply(stop_reason, *blocks):
    return SimpleNamespace(stop_reason=stop_reason, content=list(blocks))


class FakeClient:
    """Plays back `responses` in order and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []  # (endpoint, kwargs-with-a-snapshot-of-messages)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: self._next("beta", kw)))
        self.messages = SimpleNamespace(create=lambda **kw: self._next("plain", kw))

    def _next(self, endpoint, kwargs):
        self.requests.append((endpoint, {**kwargs, "messages": list(kwargs["messages"])}))
        return self.responses.pop(0)


def run(ro, client, question="q", **kwargs):
    """Run the agent on a fake Anthropic client. `model`/`fallbacks` go to the backend, the rest to Agent."""
    console = Console(record=True, width=120, force_terminal=False)
    max_calls = kwargs.pop("max_tool_calls", agent.MAX_TOOL_CALLS)
    backend = agent.AnthropicBackend(client, **kwargs)
    result = agent.Agent(ro, backend, console=console, max_tool_calls=max_calls).ask(question)
    return result, console.export_text()


def results_sent(client, request_index):
    """The tool_result blocks in the last user message of a recorded request."""
    return client.requests[request_index][1]["messages"][-1]["content"]


# --- read-only guard -------------------------------------------------------------------


@pytest.mark.parametrize(
    "query",
    [
        "MATCH (n:Service) RETURN n.id",
        "match (n) return count(n) as c",
        "MATCH p = (a)-[:DEPENDS_ON*1..3]->(b) RETURN length(p)",
        "OPTIONAL MATCH (n:Change) WITH n RETURN n.id ORDER BY n.id LIMIT 3",
        "MATCH (n) SEARCH n IN (FULLTEXT INDEX node_text FOR 'x' LIMIT 3) SCORE AS s RETURN n.id",
        "MATCH (n) RETURN n.id;",
        "MATCH (n {name: 'create set delete merge'}) RETURN n",  # keywords inside a string
        'MATCH (n {name: "drop; load"}) RETURN n',
        "MATCH (n:`Set`) RETURN n",  # quoted identifier
        "MATCH (n) RETURN n // delete everything later",  # comment
        "MATCH (n) /* create */ RETURN n",
    ],
)
def test_guard_accepts_read_queries(query):
    assert agent.guard_cypher(query)


@pytest.mark.parametrize(
    "query, word",
    [
        ("CREATE (:X)", "CREATE"),
        ("create (:X)", "CREATE"),
        ("MATCH (n) SET n.x = 1", "SET"),
        ("MATCH (n) DELETE n", "DELETE"),
        ("MATCH (n) DETACH DELETE n", "DETACH"),
        ("MATCH (n) REMOVE n.x", "REMOVE"),
        ("MERGE (:X {id: 1})", "MERGE"),
        ("DROP INDEX node_text", "DROP"),
        ("LOAD CSV FROM 'file:///x' AS r RETURN r", "LOAD"),
        ("MATCH (n) FOREACH (x IN [1] | SET n.a = x)", "FOREACH"),
        ("CALL db.index.fulltext.queryNodes('a','b')", "CALL"),
        ("MATCH (n)\nWITH n\nSeT n.x = 1\nRETURN n", "SET"),
        ("MATCH (n) RETURN n; MATCH (m) RETURN m", "one statement"),
        ("MATCH (n) RETURN 'a'; CREATE (:X)", "one statement|CREATE"),
        ("", "empty"),
        ("   ", "empty"),
        (None, "empty"),
    ],
)
def test_guard_rejects_writes_and_multiple_statements(query, word):
    with pytest.raises(agent.CypherRejected, match=word):
        agent.guard_cypher(query)


def test_connection_is_read_only_even_if_the_guard_were_bypassed(ro):
    with pytest.raises(relate.Error):
        graph.run(ro, "CREATE (:Hacked {id: 'x'})")


# --- tools -----------------------------------------------------------------------------


def payload(outcome):
    return json.loads(outcome.content)


def test_find_node_tool(ro):
    out = agent.run_tool(ro, "find_node", {"text": "payments firewall"})
    assert not out.is_error
    assert payload(out)["answer"][0]["id"] == "sg-payments"


def test_root_cause_tool_accepts_free_text_and_cites_paths(ro):
    out = agent.run_tool(ro, "root_cause", {"node": "checkout 502s"})
    data = payload(out)
    assert data["resolved_from"] == "checkout 502s"
    assert data["answer"][0]["id"] == "chg-0412"
    assert data["paths"][0] == "checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412"


def test_root_cause_tool_passes_window_and_at(ro):
    out = agent.run_tool(ro, "root_cause", {"node": "checkout", "window": "3h", "at": "2026-11-30T16:00:00Z"})
    assert [a["id"] for a in payload(out)["answer"]] == ["chg-0412"]


def test_blast_radius_tool(ro):
    data = payload(agent.run_tool(ro, "blast_radius", {"node": "sg-payments"}))
    assert [a["id"] for a in data["answer"]] == ["payments", "checkout", "storefront"]
    assert data["details"]["pci"]["touching"][0]["node"] == "payments"
    assert "resolved_from" not in data  # exact id


def test_pci_scope_tool(ro):
    data = payload(agent.run_tool(ro, "pci_scope", {}))
    assert {"payments-db", "payments", "sg-db"} <= {a["id"] for a in data["answer"]}


def test_neighbors_tool_and_depth_limit(ro):
    ok = agent.run_tool(ro, "neighbors", {"node": "payments"})
    assert "checkout" in {a["id"] for a in payload(ok)["answer"]}
    bad = agent.run_tool(ro, "neighbors", {"node": "payments", "depth": 3})
    assert bad.is_error and "depth" in payload(bad)["error"]


def test_run_cypher_tool_returns_rows(ro):
    out = agent.run_tool(ro, "run_cypher", {"query": "MATCH (n:Service) RETURN n.id AS id ORDER BY id"})
    assert payload(out)["rows"][0] == {"id": "auth"}


def test_run_cypher_tool_binds_params(ro):
    out = agent.run_tool(
        ro, "run_cypher", {"query": "MATCH (n:Node {id: $id}) RETURN n.kind AS kind", "params": {"id": "sg-payments"}}
    )
    assert payload(out)["rows"] == [{"kind": "security group (firewall)"}]


def test_run_cypher_tool_caps_rows(ro):
    out = agent.run_tool(ro, "run_cypher", {"query": "MATCH (a:Node), (b:Node) RETURN a.id AS a, b.id AS b"})
    data = payload(out)
    assert len(data["rows"]) == agent.MAX_CYPHER_ROWS
    assert data["row_count"] > agent.MAX_CYPHER_ROWS and data["truncated"] is True


def test_run_cypher_tool_refuses_writes_and_leaves_data_alone(ro):
    before = graph.stats(ro)
    out = agent.run_tool(ro, "run_cypher", {"query": "MATCH (n) DETACH DELETE n"})
    assert out.is_error and "read-only" in payload(out)["error"]
    assert graph.stats(ro) == before


def test_cypher_syntax_errors_come_back_as_errors_not_crashes(ro):
    out = agent.run_tool(ro, "run_cypher", {"query": "MATCH (n RETURN n"})
    assert out.is_error and "error" in payload(out)


@pytest.mark.parametrize(
    "name, args",
    [
        ("blast_radius", {"node": 5}),
        ("blast_radius", {}),
        ("blast_radius", {"node": "   "}),
        ("root_cause", {"node": "checkout", "at": "yesterday"}),
        ("root_cause", {"node": "checkout", "window": "banana"}),
        ("find_node", {"text": 5}),
        ("find_node", {"text": "payments", "k": 99}),
        ("run_cypher", {"query": "MATCH (n) RETURN n", "params": "x"}),
        ("run_cypher", {}),
        ("no_such_tool", {}),
    ],
)
def test_bad_tool_input_is_an_error_result_never_an_exception(ro, name, args):
    out = agent.run_tool(ro, name, args)
    assert out.is_error and "error" in payload(out)


def test_non_object_input_is_an_error(ro):
    assert agent.run_tool(ro, "pci_scope", "oops").is_error


def test_unknown_node_error_includes_suggestions(ro):
    out = agent.run_tool(ro, "blast_radius", {"node": "zzzzqq"})
    assert out.is_error and "zzzzqq" in payload(out)["error"]


def test_large_results_are_clipped(ro, monkeypatch):
    monkeypatch.setattr(agent, "MAX_RESULT_CHARS", 200)
    out = agent.run_tool(ro, "pci_scope", {})
    assert len(out.content) < 400 and "truncated" in out.content


def test_tool_definitions_are_well_formed():
    names = [t["name"] for t in agent.TOOLS]
    assert names == ["find_node", "blast_radius", "root_cause", "pci_scope", "neighbors", "run_cypher"]
    for tool in agent.TOOLS:
        assert tool["description"] and tool["input_schema"]["type"] == "object"
        assert set(tool["input_schema"].get("required", [])) <= set(tool["input_schema"]["properties"])


# --- the loop ----------------------------------------------------------------------------


def test_agent_calls_a_tool_then_answers(ro):
    client = FakeClient(
        reply("tool_use", text("Checking."), tool_use("t1", "root_cause", node="checkout 502s")),
        reply("end_turn", text("Most likely chg-0412, via checkout → payments → sg-payments.")),
    )
    result, shown = run(ro, client, "checkout is throwing 502s, what changed?")
    assert result.answer.startswith("Most likely chg-0412")
    assert [c["name"] for c in result.tool_calls] == ["root_cause"]
    assert result.stop_reason == "end" and not result.refused

    # The second request carries the question, the model's turn and the tool result.
    sent = client.requests[1][1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[0]["content"] == "checkout is throwing 502s, what changed?"
    (block,) = sent[2]["content"]
    assert block["type"] == "tool_result" and block["tool_use_id"] == "t1"
    assert "chg-0412" in block["content"] and "is_error" not in block

    # Each tool call is shown to the user.
    assert 'tool 1  root_cause(node="checkout 502s")' in shown
    assert "→ checkout: 2 result(s)" in shown


def test_request_shape(ro):
    client = FakeClient(reply("end_turn", text("hi")))
    run(ro, client, "hello")
    endpoint, kwargs = client.requests[0]
    assert endpoint == "beta"
    assert kwargs["betas"] == [agent.FALLBACK_BETA] and kwargs["fallbacks"] == "default"
    assert kwargs["model"] == "claude-opus-5-5"
    assert kwargs["tools"] == agent.TOOLS
    assert kwargs["output_config"] == {"effort": "medium"}
    assert kwargs["max_tokens"] == agent.MAX_TOKENS
    for removed in ("thinking", "tool_choice", "temperature", "top_p", "top_k"):
        assert removed not in kwargs  # unsupported or rejected on this model
    assert "only from tool results" in kwargs["system"] and "cite" in kwargs["system"].lower()


def test_fallbacks_can_be_turned_off(ro):
    client = FakeClient(reply("end_turn", text("hi")))
    run(ro, client, fallbacks=False)
    endpoint, kwargs = client.requests[0]
    assert endpoint == "plain" and "betas" not in kwargs and "fallbacks" not in kwargs


def test_model_is_configurable(ro):
    client = FakeClient(reply("end_turn", text("hi")))
    run(ro, client, model="claude-sonnet-5-5")
    assert client.requests[0][1]["model"] == "claude-sonnet-5-5"


def test_parallel_tool_calls_return_in_one_user_message(ro):
    client = FakeClient(
        reply("tool_use", tool_use("a", "pci_scope"), tool_use("b", "blast_radius", node="sg-payments")),
        reply("end_turn", text("done")),
    )
    result, _ = run(ro, client)
    sent = client.requests[1][1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert [b["tool_use_id"] for b in sent[2]["content"]] == ["a", "b"]
    assert len(result.tool_calls) == 2


def test_multi_step_investigation(ro):
    client = FakeClient(
        reply("tool_use", tool_use("1", "find_node", text="payments firewall")),
        reply("tool_use", tool_use("2", "blast_radius", node="sg-payments")),
        reply("end_turn", text("Changing sg-payments affects payments, checkout and storefront.")),
    )
    result, shown = run(ro, client)
    assert [c["name"] for c in result.tool_calls] == ["find_node", "blast_radius"]
    assert "tool 2  blast_radius" in shown


def test_tool_errors_are_reported_to_the_model_and_the_loop_continues(ro):
    client = FakeClient(
        reply("tool_use", tool_use("x", "blast_radius", node="zzzzqq")),
        reply("end_turn", text("I could not find that node.")),
    )
    result, shown = run(ro, client)
    (block,) = results_sent(client, 1)
    assert block["is_error"] is True and "zzzzqq" in block["content"]
    assert result.tool_calls[0]["is_error"] and result.answer == "I could not find that node."
    assert "no match" in shown


def test_unknown_tool_is_reported_not_raised(ro):
    client = FakeClient(reply("tool_use", tool_use("x", "delete_everything")), reply("end_turn", text("ok")))
    result, _ = run(ro, client)
    assert result.tool_calls[0]["is_error"]
    assert results_sent(client, 1)[0]["is_error"] is True


def test_tool_call_budget_is_enforced(ro):
    calls = [reply("tool_use", tool_use(f"t{i}", "pci_scope")) for i in range(1, 8)]
    client = FakeClient(*calls, reply("end_turn", text("Answering with what I have.")))
    result, shown = run(ro, client)
    assert agent.MAX_TOOL_CALLS == 6
    assert result.budget_exhausted and result.answer == "Answering with what I have."
    assert len(result.tool_calls) == 7
    assert sum(not c["is_error"] for c in result.tool_calls) == 6  # only six actually ran
    assert "tool 6" in shown and "tool 7" not in shown
    (last,) = results_sent(client, 7)
    assert last["is_error"] is True and "budget" in last["content"]


def test_budget_applies_across_parallel_calls(ro):
    client = FakeClient(
        reply("tool_use", *[tool_use(str(i), "pci_scope") for i in range(4)]),
        reply("tool_use", *[tool_use(str(i + 4), "pci_scope") for i in range(4)]),
        reply("end_turn", text("done")),
    )
    result, _ = run(ro, client)
    assert sum(not c["is_error"] for c in result.tool_calls) == 6
    assert len(result.tool_calls) == 8


def test_budget_is_configurable(ro):
    client = FakeClient(
        reply("tool_use", tool_use("1", "pci_scope")),
        reply("tool_use", tool_use("2", "pci_scope")),
        reply("end_turn", text("done")),
    )
    result, _ = run(ro, client, max_tool_calls=1)
    assert [c["is_error"] for c in result.tool_calls] == [False, True]


def test_refusal_is_reported(ro):
    result, _ = run(ro, FakeClient(reply("refusal")))
    assert result.refused and "declined" in result.answer


def test_truncated_answer_is_flagged(ro):
    result, _ = run(ro, FakeClient(reply("max_tokens", text("The answer is"))))
    assert "cut off" in result.answer


def test_answer_joins_text_blocks(ro):
    result, _ = run(ro, FakeClient(reply("end_turn", text("Part one. "), text("Part two."))))
    assert result.answer == "Part one. Part two."


def test_print_answer_shows_panel_and_footer():
    console = Console(record=True, width=100, force_terminal=False)
    agent.print_answer(console, agent.AgentResult("**Hello**", [{"name": "x"}], budget_exhausted=True))
    out = console.export_text()
    assert "Answer" in out and "Hello" in out and "1 tool call(s) (budget reached)" in out


# --- setup helpers -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "question, expected",
    [
        ("checkout is throwing 502s, what changed?", 'tremlo why "checkout is throwing 502s, what changed?"'),
        ("why is payments failing", 'tremlo why "why is payments failing"'),
        ("what breaks if I change sg-payments?", 'tremlo blast "what breaks if I change sg-payments?"'),
        ("what is in PCI scope?", "tremlo pci"),
        ("is anything out of compliance", "tremlo pci"),
        ("tell me about redis", 'tremlo find "tell me about redis"'),
    ],
)
def test_suggest_command(question, expected):
    assert agent.suggest_command(question) == expected


def test_suggested_commands_quote_safely():
    assert agent.suggest_command('why is "x"; rm -rf failing') == 'tremlo why "why is \\"x\\"; rm -rf failing"'


def test_has_api_key_is_per_provider(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    assert agent.has_api_key("anthropic") is False and agent.has_api_key("openai") is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert agent.has_api_key("anthropic") is True and agent.has_api_key("openai") is False
    monkeypatch.setenv("OPENAI_API_KEY", "y")
    assert agent.has_api_key("openai") is True


def test_blank_key_counts_as_missing(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")  # what an unfilled `OPENAI_API_KEY=` line in .env produces
    assert agent.has_api_key("openai") is False


def test_provider_selection(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert agent.provider_name() == "anthropic"
    monkeypatch.setenv("LLM_PROVIDER", " OpenAI ")
    assert agent.provider_name() == "openai"
    assert agent.provider_error() is None
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    assert "not supported" in agent.provider_error() and "anthropic, openai" in agent.provider_error()
    monkeypatch.setenv("LLM_PROVIDER", "")
    assert agent.provider_name() == "anthropic"


def test_model_defaults_per_provider_and_override(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    assert agent.model_name("anthropic") == "claude-opus-5-5"
    assert agent.model_name("openai") == agent.DEFAULT_MODELS["openai"]
    monkeypatch.setenv("LLM_MODEL", "")  # blank line in .env
    assert agent.model_name("openai") == agent.DEFAULT_MODELS["openai"]
    monkeypatch.setenv("LLM_MODEL", "my-model")
    assert agent.model_name("openai") == "my-model" and agent.model_name("anthropic") == "my-model"


@pytest.mark.parametrize("value, expected", [("on", True), ("", True), ("off", False), ("0", False), ("No", False)])
def test_fallbacks_setting(monkeypatch, value, expected):
    monkeypatch.setenv("LLM_FALLBACKS", value)
    assert agent.fallbacks_enabled() is (expected if value != "" else True)


def test_make_backend_builds_each_provider(monkeypatch):
    pytest.importorskip("anthropic")  # optional extras: `pip install -e ".[agent]"`
    pytest.importorskip("openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    a, o = agent.make_backend("anthropic"), agent.make_backend("openai")
    assert (a.provider, a.model) == ("anthropic", "claude-opus-5-5")
    assert (o.provider, o.model) == ("openai", agent.DEFAULT_MODELS["openai"])
    assert agent.make_backend("openai", model="custom").model == "custom"


def test_make_backend_without_the_sdk_explains_how_to_install(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def no_sdk(name, *args, **kwargs):
        if name in ("anthropic", "openai"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_sdk)
    with pytest.raises(RuntimeError, match=r"pip install 'tremlo\[openai\]'"):
        agent.make_backend("openai", model="m")
