"""MCP tests. The live ones start `relate serve --mcp stdio` exactly as the generated config says."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from tremlo import config
from tremlo.__main__ import app

runner = CliRunner()
RELATE = shutil.which("relate") or str(Path.home() / ".local" / "bin" / "relate")
needs_relate = pytest.mark.skipif(not Path(RELATE).exists(), reason="the relate command-line tool is not installed")


def generated_config(store):
    result = runner.invoke(app, ["mcp-config", "--db", str(store)])
    assert result.exit_code == 0, result.output
    return json.loads(result.output)["mcpServers"]["tremlo"]


@needs_relate
def test_mcp_config_is_valid_json_with_absolute_paths(fresh_store):
    server = generated_config(fresh_store)
    assert Path(server["command"]).is_absolute() and Path(server["command"]).exists()
    assert server["args"][:4] == ["serve", "--mcp", "stdio", "--database"]
    assert Path(server["args"][4]).is_absolute() and server["args"][4] == str(fresh_store.resolve())
    assert server["args"][-1] == "--read-only"


def test_mcp_config_without_relate_is_a_friendly_error(monkeypatch, tmp_path, fresh_store):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setenv("HOME", str(tmp_path))
    result = runner.invoke(app, ["mcp-config", "--db", str(fresh_store)])
    assert result.exit_code == 1 and "not installed" in result.output and "relatedb.ai" in result.output


def test_example_config_matches_the_design():
    example = json.loads((config.ROOT / "mcp" / "claude_desktop_config.example.json").read_text())
    server = example["mcpServers"]["tremlo"]
    assert server["args"] == ["serve", "--mcp", "stdio", "--database", "/ABSOLUTE/PATH/TO/tremlo/data/tremlo.rl", "--read-only"]


def rpc(i, method, params=None):
    return {"jsonrpc": "2.0", "id": i, "method": method, "params": params or {}}


def call(i, tool, **arguments):
    return rpc(i, "tools/call", {"name": tool, "arguments": arguments})


@needs_relate
def test_server_started_from_the_generated_config_answers_and_refuses_writes(fresh_store):
    server = generated_config(fresh_store)
    before = hashlib.sha256(fresh_store.read_bytes()).hexdigest()
    messages = [
        rpc(1, "initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc(2, "tools/list"),
        call(3, "read_cypher", statement=(
            "MATCH p = (:Node {id: 'checkout'})-[:DEPENDS_ON*1..3]->(:Node {id: 'sg-payments'}) "
            "MATCH (c:Change)-[:MODIFIES]->(:Node {id: 'sg-payments'}) RETURN length(p) AS hops, c.id AS change")),
        call(4, "read_cypher", statement="CREATE (:Hacked {id: 'x'})"),
        call(5, "write_cypher", statement="CREATE (:Hacked {id: 'x'})"),
        call(6, "get_schema"),
    ]
    run = subprocess.run([server["command"], *server["args"]], input="".join(json.dumps(m) + "\n" for m in messages),
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    replies = {r["id"]: r["result"] for r in map(json.loads, run.stdout.splitlines())}

    assert replies[1]["serverInfo"]["name"] == "relate-mcp"
    assert sorted(t["name"] for t in replies[2]["tools"]) == ["get_schema", "read_cypher"]  # no write_cypher
    answer = json.loads(replies[3]["content"][0]["text"])
    assert answer["rows"] == [{"hops": 2, "change": "chg-0412"}]
    assert replies[4]["isError"] is True  # a write through the read tool is refused
    assert replies[5]["isError"] is True and "unknown tool" in replies[5]["content"][0]["text"]
    assert "Service" in json.loads(replies[6]["content"][0]["text"])
    assert hashlib.sha256(fresh_store.read_bytes()).hexdigest() == before  # the store was not touched
