"""OpenAI backend tests. No network and no API key: a scripted fake stands in for the client."""
import itertools
import json
from types import SimpleNamespace

import pytest
from rich.console import Console
from typer.testing import CliRunner

from tremlo import agent
from tremlo.__main__ import app

_ids = itertools.count(1)


def message(text=None, refusal=None):
    parts = []
    if text:
        parts.append(SimpleNamespace(type="output_text", text=text))
    if refusal:
        parts.append(SimpleNamespace(type="refusal", refusal=refusal))
    return SimpleNamespace(type="message", content=parts)


def function_call(call_id, name, raw_arguments=None, **arguments):
    return SimpleNamespace(
        type="function_call", id=f"fc_{call_id}", call_id=call_id, name=name,
        arguments=raw_arguments if raw_arguments is not None else json.dumps(arguments),
    )


def response(*items, status="completed", reason=None, error=None):
    output_text = "".join(
        p.text for i in items if i.type == "message" for p in i.content if p.type == "output_text"
    )
    return SimpleNamespace(
        id=f"resp_{next(_ids)}", status=status, output=list(items), output_text=output_text,
        incomplete_details=SimpleNamespace(reason=reason) if reason else None, error=error,
    )


class FakeOpenAI:
    def __init__(self, *responses):
        self.responses_queue = list(responses)
        self.requests = []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **kwargs):
        self.requests.append({**kwargs, "input": list(kwargs["input"])})
        return self.responses_queue.pop(0)


def run(ro, client, question="q", **kwargs):
    console = Console(record=True, width=120, force_terminal=False)
    max_calls = kwargs.pop("max_tool_calls", agent.MAX_TOOL_CALLS)
    backend = agent.OpenAIBackend(client, **kwargs)
    result = agent.Agent(ro, backend, console=console, max_tool_calls=max_calls).ask(question)
    return result, console.export_text()


def test_tool_call_then_answer(ro):
    first = response(message("Checking."), function_call("c1", "root_cause", node="checkout 502s"))
    client = FakeOpenAI(first, response(message("Most likely chg-0412 via sg-payments.")))
    result, shown = run(ro, client, "checkout is throwing 502s, what changed?")

    assert result.answer == "Most likely chg-0412 via sg-payments."
    assert result.stop_reason == "end" and not result.refused
    assert [c["name"] for c in result.tool_calls] == ["root_cause"]
    assert 'tool 1  root_cause(node="checkout 502s")' in shown

    # Turn 2 sends only the tool output, chained to turn 1 by id.
    second = client.requests[1]
    assert second["previous_response_id"] == first.id
    (output,) = second["input"]
    assert output["type"] == "function_call_output" and output["call_id"] == "c1"
    assert isinstance(output["output"], str) and "chg-0412" in output["output"]


def test_request_shape(ro):
    client = FakeOpenAI(response(message("hi")))
    run(ro, client, "hello")
    req = client.requests[0]
    assert req["model"] == agent.DEFAULT_MODELS["openai"]
    assert req["instructions"] == agent.SYSTEM_PROMPT
    assert req["input"] == [{"role": "user", "content": "hello"}]
    assert "previous_response_id" not in req
    assert req["max_output_tokens"] == agent.MAX_TOKENS
    for unsupported in ("tool_choice", "temperature", "reasoning", "store"):
        assert unsupported not in req  # left to the model's defaults


def test_tools_use_the_flat_responses_shape(ro):
    client = FakeOpenAI(response(message("hi")))
    run(ro, client)
    tools = client.requests[0]["tools"]
    assert [t["name"] for t in tools] == [t["name"] for t in agent.TOOLS]
    for tool, source in zip(tools, agent.TOOLS):
        assert tool["type"] == "function" and "function" not in tool  # not the nested Chat Completions shape
        assert tool["parameters"] == source["input_schema"] and tool["description"] == source["description"]
        assert tool["strict"] is False  # the field is required; our schemas have optional properties


def test_model_override(ro):
    client = FakeOpenAI(response(message("hi")))
    run(ro, client, model="gpt-custom")
    assert client.requests[0]["model"] == "gpt-custom"


def test_parallel_calls_return_every_output_in_one_request(ro):
    client = FakeOpenAI(
        response(function_call("a", "pci_scope"), function_call("b", "blast_radius", node="sg-payments")),
        response(message("done")),
    )
    result, _ = run(ro, client)
    outputs = client.requests[1]["input"]
    assert [o["call_id"] for o in outputs] == ["a", "b"]
    assert len(result.tool_calls) == 2 and not any(c["is_error"] for c in result.tool_calls)


def test_multi_step_chain_follows_response_ids(ro):
    r1 = response(function_call("1", "find_node", text="payments firewall"))
    r2 = response(function_call("2", "blast_radius", node="sg-payments"))
    client = FakeOpenAI(r1, r2, response(message("Affects payments, checkout and storefront.")))
    result, _ = run(ro, client)
    assert [c["name"] for c in result.tool_calls] == ["find_node", "blast_radius"]
    assert client.requests[1]["previous_response_id"] == r1.id
    assert client.requests[2]["previous_response_id"] == r2.id


def test_errors_travel_in_the_output_text(ro):
    client = FakeOpenAI(response(function_call("x", "blast_radius", node="zzzzqq")), response(message("Not found.")))
    result, shown = run(ro, client)
    (output,) = client.requests[1]["input"]
    assert "error" in json.loads(output["output"]) and "is_error" not in output  # no error flag in this API
    assert result.tool_calls[0]["is_error"] and "no match" in shown


def test_unreadable_arguments_are_reported_not_executed(ro):
    client = FakeOpenAI(response(function_call("x", "pci_scope", raw_arguments="{not json")), response(message("ok")))
    result, shown = run(ro, client)
    (output,) = client.requests[1]["input"]
    assert "not valid JSON" in json.loads(output["output"])["error"]
    assert result.tool_calls[0]["is_error"] and "bad arguments" in shown


def test_non_object_arguments_are_reported(ro):
    client = FakeOpenAI(response(function_call("x", "pci_scope", raw_arguments="[1, 2]")), response(message("ok")))
    result, _ = run(ro, client)
    assert result.tool_calls[0]["is_error"]


def test_empty_arguments_mean_no_arguments(ro):
    client = FakeOpenAI(response(function_call("x", "pci_scope", raw_arguments="")), response(message("ok")))
    result, _ = run(ro, client)
    assert not result.tool_calls[0]["is_error"]


def test_budget_is_enforced(ro):
    calls = [response(function_call(f"c{i}", "pci_scope")) for i in range(1, 8)]
    client = FakeOpenAI(*calls, response(message("Answering with what I have.")))
    result, shown = run(ro, client)
    assert result.budget_exhausted and len(result.tool_calls) == 7
    assert sum(not c["is_error"] for c in result.tool_calls) == 6
    assert "tool 6" in shown and "tool 7" not in shown
    (last,) = client.requests[7]["input"]
    assert "budget" in last["output"]


def test_refusal_is_reported(ro):
    result, _ = run(ro, FakeOpenAI(response(message(refusal="I can't help with that."))))
    assert result.refused and "declined" in result.answer and result.stop_reason == "refusal"


def test_content_filter_stop_counts_as_refusal(ro):
    result, _ = run(ro, FakeOpenAI(response(status="incomplete", reason="content_filter")))
    assert result.refused


def test_truncation_is_flagged(ro):
    result, _ = run(ro, FakeOpenAI(response(message("Partial"), status="incomplete", reason="max_output_tokens")))
    assert result.answer.startswith("Partial") and "cut off" in result.answer and not result.refused


def test_failed_run_raises_llm_error(ro):
    failed = response(status="failed", error=SimpleNamespace(message="server exploded", code="server_error"))
    with pytest.raises(agent.LLMError, match="server exploded"):
        run(ro, FakeOpenAI(failed))


def test_unexpected_status_raises_llm_error(ro):
    with pytest.raises(agent.LLMError, match="cancelled"):
        run(ro, FakeOpenAI(response(status="cancelled")))


def test_text_from_several_parts_is_joined_by_the_sdk_property(ro):
    result, _ = run(ro, FakeOpenAI(response(message("One. "), message("Two."))))
    assert result.answer == "One. Two."


# --- CLI -------------------------------------------------------------------------------


runner = CliRunner()


@pytest.fixture
def openai_env(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "openai")


def test_no_openai_key_names_the_right_variable(openai_env, store_path):
    result = runner.invoke(app, ["ask", "checkout is throwing 502s, what changed?", "--db", str(store_path)])
    assert result.exit_code == 1
    assert "OPENAI_API_KEY" in result.output and "ANTHROPIC_API_KEY" not in result.output
    assert 'tremlo why "checkout is throwing 502s, what changed?"' in result.output


def test_ask_end_to_end_with_openai(openai_env, store_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    client = FakeOpenAI(
        response(function_call("t1", "root_cause", node="checkout 502s")),
        response(message("Most likely **chg-0412**: `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments`.")),
    )
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: agent.OpenAIBackend(client))
    result = runner.invoke(app, ["ask", "checkout is throwing 502s, what changed?", "--db", str(store_path)])
    assert result.exit_code == 0, result.output
    assert f"openai · {agent.DEFAULT_MODELS['openai']}" in result.output
    assert "chg-0412" in result.output and "Answer" in result.output


def test_llm_errors_are_friendly(openai_env, store_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-real")
    failed = response(status="failed", error=SimpleNamespace(message="boom", code="x"))
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: agent.OpenAIBackend(FakeOpenAI(failed)))
    result = runner.invoke(app, ["ask", "hi", "--db", str(store_path)])
    assert result.exit_code == 1 and "the model run failed: boom" in result.output
    assert "Traceback" not in result.output
