# The two commands a reviewer needs; both run offline (no chain, no stake).
PYTHON ?= python

.PHONY: help test lint compare demo capture

help:
	@echo "make test     - the test suite (needs pip install -e .[dev] for pytest)"
	@echo "make lint     - check the example mechanism against the seven consensus properties"
	@echo "make compare  - run the sybil scenario under four mechanisms (prints the table in the README)"
	@echo "make capture  - read subnet 1's live metagraph and write scenarios/live_netuid1.yaml"
	@echo "make demo     - the commands the 3-minute demo video runs"

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m minersim.cli lint examples/median_of_answers.py

compare:
	$(PYTHON) -m minersim.cli compare sybil --out reports

capture:
	$(PYTHON) -m minersim.cli capture 1 --out scenarios/live_netuid1.yaml --force

demo:
	@echo "pip install -e ."
	@echo "$(PYTHON) -m minersim.cli run sybil --out reports"
	@echo "open reports/sybil.html"
