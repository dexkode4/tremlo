"""Run each backend through the REAL provider SDK, with a fake HTTP server instead of the network.

This proves the SDKs accept the requests Tremlo builds and parse replies shaped like the real
API's. It does not prove how the live models behave. No API key or network is used.
"""
import json

import pytest
from rich.console import Console

from tremlo import agent


def client_with(sdk, handler, seen):
    httpx2 = pytest.importorskip("httpx2")

    def wrapped(request):
        seen.append({"path": request.url.path, "body": json.loads(request.content),
                     "beta": request.headers.get("anthropic-beta")})
        return httpx2.Response(200, json=handler(len(seen)))

    return httpx2.Client(transport=httpx2.MockTransport(wrapped))


def ask(ro, backend):
    return agent.Agent(ro, backend, console=Console(width=100, force_terminal=False)).ask("q")


def test_openai_requests_are_accepted_by_the_real_sdk(ro):
    openai = pytest.importorskip("openai")
    seen = []

    def reply(n):
        base = {"object": "response", "created_at": 0, "status": "completed", "model": "m",
                "parallel_tool_calls": True, "tool_choice": "auto", "tools": []}
        if n == 1:
            call = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "root_cause",
                    "arguments": json.dumps({"node": "checkout 502s"}), "status": "completed"}
            return {**base, "id": "resp_1", "output": [call]}
        text = {"type": "output_text", "text": "chg-0412 is the likely cause.", "annotations": []}
        msg = {"type": "message", "id": "m1", "role": "assistant", "status": "completed", "content": [text]}
        return {**base, "id": "resp_2", "output": [msg]}

    http = client_with(openai, reply, seen)
    backend = agent.OpenAIBackend(openai.OpenAI(api_key="test-key-not-real", http_client=http))
    result = ask(ro, backend)

    assert result.answer == "chg-0412 is the likely cause."
    first, second = seen[0]["body"], seen[1]["body"]
    assert seen[0]["path"].endswith("/responses")
    assert first["tools"][0]["type"] == "function" and first["tools"][0]["strict"] is False
    assert first["instructions"] == agent.SYSTEM_PROMPT and first["max_output_tokens"] == agent.MAX_TOKENS
    assert second["previous_response_id"] == "resp_1"
    (output,) = second["input"]
    assert output["type"] == "function_call_output" and output["call_id"] == "call_1"
    assert "chg-0412" in output["output"]


def test_anthropic_requests_are_accepted_by_the_real_sdk(ro):
    anthropic = pytest.importorskip("anthropic")
    seen = []

    def reply(n):
        base = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                "usage": {"input_tokens": 1, "output_tokens": 1}}
        if n == 1:
            tool = {"type": "tool_use", "id": "tu_1", "name": "pci_scope", "input": {}}
            return {**base, "stop_reason": "tool_use", "content": [tool]}
        return {**base, "stop_reason": "end_turn", "content": [{"type": "text", "text": "8 nodes are in scope."}]}

    http = client_with(anthropic, reply, seen)
    backend = agent.AnthropicBackend(anthropic.Anthropic(api_key="test-key-not-real", http_client=http))
    result = ask(ro, backend)

    assert result.answer == "8 nodes are in scope."
    first = seen[0]
    assert first["path"].endswith("/messages") and first["beta"] == agent.FALLBACK_BETA
    assert first["body"]["fallbacks"] == "default" and first["body"]["output_config"] == {"effort": "medium"}
    assert first["body"]["model"] == "claude-opus-5-5"
    roles = [m["role"] for m in seen[1]["body"]["messages"]]
    assert roles == ["user", "assistant", "user"]
    assert seen[1]["body"]["messages"][-1]["content"][0]["type"] == "tool_result"


def test_anthropic_without_fallbacks_uses_the_plain_endpoint(ro):
    anthropic = pytest.importorskip("anthropic")
    seen = []
    ok = {"id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": "end_turn",
          "content": [{"type": "text", "text": "hi"}], "usage": {"input_tokens": 1, "output_tokens": 1}}
    http = client_with(anthropic, lambda n: ok, seen)
    ask(ro, agent.AnthropicBackend(anthropic.Anthropic(api_key="test-key-not-real", http_client=http), fallbacks=False))
    assert seen[0]["beta"] is None and "fallbacks" not in seen[0]["body"]
