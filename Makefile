# The two commands a reviewer needs; both run offline (no chain, no stake).
PYTHON ?= python

.PHONY: help test compare demo

help:
	@echo "make test     - the test suite (needs pip install -e .[dev] for pytest)"
	@echo "make compare  - run the sybil scenario under four mechanisms (prints the table in the README)"
	@echo "make demo     - the commands the 3-minute demo video runs"

test:
	$(PYTHON) -m pytest -q

compare:
	$(PYTHON) -m minersim.cli compare sybil --out reports

demo:
	@echo "pip install -e ."
	@echo "$(PYTHON) -m minersim.cli run sybil --out reports"
	@echo "open reports/sybil.html"
