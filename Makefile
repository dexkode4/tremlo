VENV := .venv
PY := $(VENV)/bin/python
TREMLO := $(VENV)/bin/tremlo

.PHONY: install ingest demo test export clean

install:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -e ".[dev]"

ingest:
	$(TREMLO) ingest sample-infra/ --reset

demo: ingest
	$(TREMLO) why "checkout 502s"
	$(TREMLO) blast sg-payments
	$(TREMLO) pci

test:
	$(VENV)/bin/pytest

export:
	$(TREMLO) export

clean:
	rm -rf .pytest_cache build dist *.egg-info
	find . -name __pycache__ -not -path "./.venv/*" -prune -exec rm -rf {} +
