"""Paths and environment settings. Reads an optional .env at the project root."""
import os
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _is_project(folder: Path) -> bool:
    return (folder / "data" / "tremlo.rl").is_file() or (folder / "sample-infra").is_dir()


def find_root(package_root: Path, cwd: Path, override: str | None = None) -> Path:
    """The Tremlo project folder (the one holding data/ and sample-infra/).

    TREMLO_HOME wins. An editable install (`pip install -e .`) runs from the repo, so the package's
    parent is the project. A plain `pip install .` puts the code in site-packages, so look in the
    current folder and its parents instead. Falls back to the current folder.
    """
    if override:
        return Path(override).expanduser().resolve()
    if _is_project(package_root):
        return package_root
    for folder in (cwd, *cwd.parents):
        if _is_project(folder):
            return folder
    return cwd


ROOT = find_root(PACKAGE_ROOT, Path.cwd(), os.environ.get("TREMLO_HOME"))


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
