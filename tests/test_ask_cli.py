import pytest
from typer.testing import CliRunner

from tremlo import agent
from tremlo.__main__ import app
from tests.test_agent import FakeClient, reply, text, tool_use

runner = CliRunner()


@pytest.fixture
def db(store_path):
    return ["--db", str(store_path)]


@pytest.fixture
def no_key(monkeypatch):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")


def test_no_key_prints_a_clear_message_and_the_deterministic_command(no_key, db):
    result = runner.invoke(app, ["ask", "checkout is throwing 502s, what changed?", *db])
    assert result.exit_code == 1
    assert "needs an API key for anthropic" in result.output and "ANTHROPIC_API_KEY" in result.output
    assert ".env.example" in result.output
    assert 'tremlo why "checkout is throwing 502s, what changed?"' in result.output
    assert "Traceback" not in result.output


def test_no_key_never_touches_the_network_or_sdk(no_key, db, monkeypatch):
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: pytest.fail("client must not be created without a key"))
    assert runner.invoke(app, ["ask", "what's in PCI scope?", *db]).exit_code == 1


def test_unsupported_provider(no_key, db, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    result = runner.invoke(app, ["ask", "hi", *db])
    assert result.exit_code == 1 and "not supported" in result.output


def test_missing_store_is_a_friendly_error(no_key, monkeypatch, tmp_path):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: agent.AnthropicBackend(FakeClient()))
    result = runner.invoke(app, ["ask", "hi", "--db", str(tmp_path / "none.rl")])
    assert result.exit_code == 1 and "tremlo ingest" in " ".join(result.output.split())  # may wrap


def test_ask_end_to_end_with_a_scripted_model(no_key, db, monkeypatch):
    pytest.importorskip("anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    client = FakeClient(
        reply("tool_use", tool_use("t1", "root_cause", node="checkout 502s")),
        reply("end_turn", text("Most likely **chg-0412**: `checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments`.")),
    )
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: agent.AnthropicBackend(client))
    result = runner.invoke(app, ["ask", "checkout is throwing 502s, what changed?", *db])
    assert result.exit_code == 0, result.output
    assert 'tool 1  root_cause(node="checkout 502s")' in result.output
    assert "anthropic · claude-opus-5-5" in result.output
    assert "chg-0412" in result.output and "Answer" in result.output
    assert "1 tool call(s)" in result.output


def _api_error(cls, status):
    import httpx2

    request = httpx2.Request("POST", "https://api.example.com/v1/messages")
    return cls("boom", response=httpx2.Response(status, request=request), body=None)


@pytest.mark.parametrize("provider, module, key", [("anthropic", "anthropic", "ANTHROPIC_API_KEY"), ("openai", "openai", "OPENAI_API_KEY")])
@pytest.mark.parametrize(
    "error_name, status, expected",
    [
        ("AuthenticationError", 401, "key was rejected"),
        ("RateLimitError", 429, "rate limited"),
        ("InternalServerError", 500, "API returned 500"),
    ],
)
def test_api_errors_are_friendly(no_key, db, monkeypatch, provider, module, key, error_name, status, expected):
    sdk = pytest.importorskip(module)
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv(key, "test-key-not-real")
    backend = agent.AnthropicBackend(object()) if provider == "anthropic" else agent.OpenAIBackend(object())
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: backend)

    def boom(self, question):
        raise _api_error(getattr(sdk, error_name), status)

    monkeypatch.setattr(agent.Agent, "ask", boom)
    result = runner.invoke(app, ["ask", "hi", *db])
    assert result.exit_code == 1 and expected in result.output
    assert "Traceback" not in result.output
    if error_name == "AuthenticationError":
        assert key in result.output  # tells the user which variable to check


def test_unexpected_errors_are_not_swallowed(no_key, db, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(agent, "make_backend", lambda *a, **k: agent.AnthropicBackend(object()))

    def boom(self, question):
        raise ZeroDivisionError("a real bug")

    monkeypatch.setattr(agent.Agent, "ask", boom)
    result = runner.invoke(app, ["ask", "hi", *db])
    assert isinstance(result.exception, ZeroDivisionError)
