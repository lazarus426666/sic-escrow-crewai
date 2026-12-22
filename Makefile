.PHONY: demo dry-run test lint tools

PYTHON ?= python3
export PYTHONPATH := $(CURDIR)/src

demo:            ## offline, deterministic two-agent round trip
	./run.sh

dry-run:         ## validate args only, no transactions
	$(PYTHON) -m sic_escrow_crewai.cli demo --offline --dry-run

test:
	$(PYTHON) -m pytest tests -q

lint:
	$(PYTHON) -m py_compile $$(find src tests -name '*.py')

tools:
	$(PYTHON) -m sic_escrow_crewai.cli tools
