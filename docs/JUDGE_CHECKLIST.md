# Judge checklist — MinerSim

Every row is a command or a file in this repository; the quoted output is from a clean clone on
2026-12-11. Nothing here asks you to trust a screenshot.

## 1. Does it run, and does it reproduce the claimed numbers?

```bash
pip install -e ".[dev]"        # .[dev] adds pytest; plain . is enough to run scenarios
minersim compare sybil
```

```
protocol        honest  dishonest  cons.err     top   gini  copier gap
yuma             95.9%       4.1%     0.425   25.1%  0.449           –
trimmed          95.9%       4.1%     0.195   25.1%  0.449           –
stake_capped     97.3%       2.7%     0.055   21.6%  0.440           –
equal            98.2%       1.8%     0.035   14.8%  0.297           –
```

That table is the point: under Yuma a three-UID ring holding 51% of stake moves consensus away from
the truth (**0.425** mean error) while honest miners keep **95.9%** of emissions, and a per-UID cap
cuts the error to **0.055**. A weight dashboard shows none of this.

## 2. Is the report readable?

```bash
minersim run sybil --out reports
open reports/sybil.html
```

One self-contained HTML file: per-round consensus, honest/dishonest split, top share, Gini and the
expectation verdict, with inline SVG. JSON and Markdown sit next to it.

## 3. Does it catch a regression in CI?

```bash
minersim run sybil --strict     # exit 0 only when the mechanism stays inside its bounds
```

`.github/workflows/ci.yml` runs the tests; `action.yml` is the composite action that runs one
scenario on a pull request and fails when an expectation is missed; `docs/GITHUB_ACTION.md` has the
workflow snippet.

## 4. Is the subnet interface realistic enough to be useful?

- `docs/AXON.md` — the mock axon wire protocol (`POST /query`, `GET /health`), its status codes for
  a churned, slow or failing miner, and how to drive the farm from your own validator.
- `minersim/axon.py` — the HTTP farm; the same `AnswerEngine` backs `inproc`, and
  `tests/test_minersim.py::test_http_values_match_inproc` asserts they agree.
- `minersim/validator.py` — stake-weighted median consensus, bonds, stake x bond weights, plus
  `trimmed`, `stake_capped` and `equal` for comparison on identical miners.
- `minersim lint <file>` — a team's own `consensus()` is checked for the properties a rule needs
  (finite, deterministic, one-responder, silence) with three advisory notes (labels, stake scaling,
  bounds); `docs/PLUGINS.md` lists which failure is which.

## 5. Are the tests real?

```bash
pip install -e ".[dev]"   # pytest is the only extra; plain . installs just the runner
python -m pytest -q       # 50 passed
```

They cover validator maths, the scenario loader (including rejected inputs), the HTTP transport,
the expectations, the CLI and the mechanism linter. CI runs them on Python 3.10 and 3.12.

`tests/test_docs_claims.py` is the part a judge does not have to run by hand: it re-runs `sybil`
and `weight_copying`, reads the numbers the README quotes back out of the run, and fails when the
prose and the code disagree — including the test count in this repository's Layout section.

## 6. What does not work, stated plainly

- It simulates Yuma-style consensus; it is not the chain and does not predict emission amounts.
- A ring spread over many UIDs still defeats a per-UID cap — the report measures that limit.
- The mock axon is an HTTP shape, not a signed Bittensor `dendrite` call.
- The seed feeds one random stream in the order miners are listed: reordering a scenario changes the
  draws (measured 0.4247 -> 0.4263 on `consensus_error`). Keep the order stable when comparing runs.

## Who it is for

A subnet team before a deploy, and a reviewer of a proposed mechanism change: run the scenarios that
match your risk, compare mechanisms on the same miners, keep the HTML report as the record.
