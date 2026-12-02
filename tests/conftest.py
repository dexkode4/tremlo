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


@pytest.fixture(scope="session")
def store_path(tmp_path_factory):
    """A freshly ingested store whose writer is already closed (so it can be opened read-only)."""
    path = tmp_path_factory.mktemp("queries") / "queries.rl"
    writer = graph.open_db(path, reset=True)
    run_all(config.SAMPLE_DIR, writer)
    writer.close()
    return path


@pytest.fixture(scope="session")
def ro(store_path):
    """Read-only connection, the way the CLI and agent open the store."""
    conn = graph.open_db(store_path, read_only=True)
    yield conn
    conn.close()


@pytest.fixture(scope="session")
def fresh_store(tmp_path_factory):
    """A separate ingested store with no connection left open, for tests that spawn other processes."""
    path = tmp_path_factory.mktemp("fresh") / "fresh.rl"
    writer = graph.open_db(path, reset=True)
    run_all(config.SAMPLE_DIR, writer)
    writer.close()
    return path
