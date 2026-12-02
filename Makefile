# If `python3` is older than 3.10 (macOS's built-in one is 3.9), pick another: make install PYTHON=python3.12
PYTHON ?= python3
VENV := .venv
PY := $(VENV)/bin/python
TREMLO := $(VENV)/bin/tremlo
DB := data/tremlo.rl

.PHONY: install check-python ingest demo test export web web-build clean

install: check-python
	$(PYTHON) -m venv $(VENV)
	$(VENV)/bin/pip install --quiet --upgrade pip
	$(VENV)/bin/pip install -e ".[dev]"

check-python:
	@$(PYTHON) -c "import sys; v = sys.version_info; ok = v >= (3, 10); ok or print(f'Tremlo needs Python 3.10 or newer, but $(PYTHON) is {v.major}.{v.minor}. Install a newer Python (python.org, or: brew install python), then run: make install PYTHON=python3.12'); sys.exit(0 if ok else 1)"

# Always rebuilds the store from sample-infra/.
ingest:
	$(TREMLO) ingest sample-infra/ --reset

# Built only if missing; the committed store is used as-is.
$(DB):
	$(TREMLO) ingest sample-infra/ --reset

demo: $(DB)
	$(TREMLO) why "checkout 502s"
	$(TREMLO) blast sg-payments
	$(TREMLO) pci

test:
	$(VENV)/bin/pytest

export:
	$(TREMLO) export

web: export
	@echo "Open http://localhost:8000  (Ctrl+C to stop)"
	cd web && ../$(PY) -m http.server 8000

# Only needed after editing web-src/ (needs Node.js 20.19+ or 22.12+). Rewrites web/index.html.
web-build:
	cd web-src && npm ci && npm run build

clean:
	rm -rf .pytest_cache build dist *.egg-info
	find . -name __pycache__ -not -path "./.venv/*" -prune -exec rm -rf {} +
