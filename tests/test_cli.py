import json

import pytest
from typer.testing import CliRunner

from tremlo.__main__ import app

runner = CliRunner()


@pytest.fixture
def db(store_path):
    return ["--db", str(store_path)]


def test_blast_command(db):
    result = runner.invoke(app, ["blast", "sg-payments", *db])
    assert result.exit_code == 0
    assert "payments" in result.output and "storefront" in result.output


def test_why_command_names_the_culprit(db):
    result = runner.invoke(app, ["why", "checkout", *db])
    assert result.exit_code == 0
    assert "chg-0412" in result.output


def test_pci_command(db):
    result = runner.invoke(app, ["pci", *db])
    assert result.exit_code == 0
    assert "payments-db" in result.output and "catalog" not in result.output.split("Cypher")[0]


@pytest.mark.parametrize(
    "args, kind, first",
    [
        (["blast", "sg-payments"], "blast_radius", "payments"),
        (["why", "checkout"], "root_cause", "chg-0412"),
        (["pci"], "pci_scope", "payments-db"),
    ],
)
def test_json_output_is_valid(db, args, kind, first):
    result = runner.invoke(app, [*args, "--json", *db])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert data["kind"] == kind
    assert data["answer_nodes"][0]["id"] == first
    assert data["cypher"]


def test_why_accepts_at_and_window(db):
    result = runner.invoke(app, ["why", "checkout", "--at", "2026-11-30T16:00:00Z", "--window", "3h", "--json", *db])
    assert [a["id"] for a in json.loads(result.output)["answer_nodes"]] == ["chg-0412"]


def test_unmatched_text_is_a_friendly_error(db):
    result = runner.invoke(app, ["blast", "zzzzqq", *db])
    assert result.exit_code == 1
    assert "nothing matches 'zzzzqq'" in result.output


def test_find_with_nothing_searchable_exits_2(db):
    result = runner.invoke(app, ["find", "502s", *db])
    assert result.exit_code == 2
    assert "nothing searchable" in result.output


def test_why_with_nothing_searchable_is_not_found(db):
    result = runner.invoke(app, ["why", "502s", *db])
    assert result.exit_code == 1
    assert "nothing matches '502s'" in result.output


@pytest.mark.parametrize("flag, value", [("--window", "banana"), ("--at", "yesterday")])
def test_bad_options_exit_2(db, flag, value):
    result = runner.invoke(app, ["why", "checkout", flag, value, *db])
    assert result.exit_code == 2
    assert "error:" in result.output


def test_missing_store_is_a_friendly_error(tmp_path):
    result = runner.invoke(app, ["blast", "payments", "--db", str(tmp_path / "none.rl")])
    assert result.exit_code == 1
    assert "tremlo ingest" in " ".join(result.output.split())  # the message may wrap


def test_find_command(db):
    result = runner.invoke(app, ["find", "checkout 502s", *db])
    assert result.exit_code == 0
    assert "checkout" in result.output and "Cypher" in result.output


def test_find_json(db):
    data = json.loads(runner.invoke(app, ["find", "payments firewall", "--json", *db]).output)
    assert data["kind"] == "find"
    assert data["answer_nodes"][0]["id"] == "sg-payments"


def test_why_accepts_free_text(db):
    result = runner.invoke(app, ["why", "checkout 502s", *db])
    assert result.exit_code == 0
    assert "Resolved 'checkout 502s'" in result.output
    assert "chg-0412" in result.output


def test_blast_accepts_free_text(db):
    result = runner.invoke(app, ["blast", "the payments firewall", *db])
    assert result.exit_code == 0
    assert "Blast radius of sg-payments" in result.output


def test_json_reports_how_text_was_resolved(db):
    data = json.loads(runner.invoke(app, ["why", "checkout 502s", "--json", *db]).output)
    assert data["extra"]["resolved"]["id"] == "checkout"
    assert data["answer_nodes"][0]["id"] == "chg-0412"


def test_exact_id_is_not_announced_as_resolved(db):
    assert "Resolved" not in runner.invoke(app, ["why", "checkout", *db]).output
