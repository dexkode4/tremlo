"""Paths and environment settings. Reads an optional .env at the repo root."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal KEY=VALUE loader; real environment variables win."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_dotenv(ROOT / ".env")

DB_PATH = Path(os.environ.get("TREMLO_DB", ROOT / "data" / "tremlo.rl"))
SAMPLE_DIR = Path(os.environ.get("TREMLO_SAMPLE_DIR", ROOT / "sample-infra"))
WEB_DIR = ROOT / "web"

# Default model per LLM provider. LLM_MODEL in .env overrides the one for the active provider.
# The OpenAI id comes from OpenAI's published model list and has not been run against a live key here.
DEFAULT_MODELS = {"anthropic": "claude-opus-5-5", "openai": "gpt-6.2-sol"}
