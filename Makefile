.PHONY: install test demo compare serve clean

install:
	python3 -m pip install -e ".[dev]"

test:
	python3 -m pytest -q

demo:
	@mkdir -p reports
	@for s in sybil weight_copying lazy_miner latency_spike churn poisoned_data; do \
		python3 -m minersim run $$s --out reports; echo; \
	done

compare:
	python3 -m minersim compare sybil --out reports
	python3 -m minersim compare weight_copying --out reports

serve:
	python3 -m minersim serve latency_spike

clean:
	rm -rf reports .pytest_cache **/__pycache__
