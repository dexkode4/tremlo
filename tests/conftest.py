"""Shared fixtures. Tests build a temporary .rl and never touch data/tremlo.rl."""
import pytest

from tremlo import config, graph
from tremlo.ingest import run_all


@pytest.fixture(scope="session")
def built(tmp_path_factory):
    """(connection, IngestResult, path) for a store ingested once from sample-infra/."""
    path = tmp_path_factory.mktemp("graph") / "test.rl"
    conn = graph.open_db(path, reset=True)
    result = run_all(config.SAMPLE_DIR, conn)
    yield conn, result, path
    conn.close()


@pytest.fixture(scope="session")
def conn(built):
    return built[0]


@pytest.fixture(scope="session")
def result(built):
    return built[1]
