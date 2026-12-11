# Submission — 2026 Bittensor Global Hackathon, Track 2

Submitted 2026-12-11 (KST) on HackQuest. This file records exactly what was entered, so a
reviewer can check the project page against the repository without guessing.

| Field | Value |
|---|---|
| Hackathon | 2026 Bittensor Global Hackathon (Federation × HackQuest), closes 2027-01-12 15:59 UTC+8 |
| Track | **Developer Tools & Infrastructure** (Track 2, $3,000: 1st $1,500 · 2nd $1,000 · community $100 × 5) |
| Project page | https://www.hackquest.io/ko/projects/MinerSim |
| Repository | https://github.com/simsue-labs/minersim (MIT) |
| Demo video (3 min) | https://youtu.be/Nc5eCQmniBc |
| Reproduction clip (48 s) | https://simsue-labs.github.io/minersim/demo/minersim-60s.mp4 |
| Pitch (2 pages) | [`docs/MinerSim-pitch.pdf`](MinerSim-pitch.pdf) |
| Payout address | `0x58413C1546d3dac727B8f8BFE4B7BB260ae7aB65` (EVM, BNB Chain) |
| Team | Solo — Hyeokjun Jeong (Busan, KR), simsue1234@gmail.com |
| Testnet NetUID | empty — Track 2 is a tool, not a subnet. Nothing was deployed on chain, and the project does not claim otherwise. |

## One paragraph

MinerSim is a local simulator for a Bittensor subnet's incentive mechanism. A subnet team
deploys a mechanism change and finds out on testnet whether weight copying, a sybil ring, a
lazy miner, a slow axon or early churn breaks it — one bad round costs days and the failure is
hard to reproduce. MinerSim runs the same loop on a laptop in under a second against a
deterministic mock metagraph and mock axons that speak real HTTP, and turns the result into a
report a person can read and CI can fail on. It is for the subnet developer before a deploy and
for the reviewer of a proposed mechanism change.

## What a reviewer can run (no chain, no stake, no key)

```bash
git clone https://github.com/simsue-labs/minersim && cd minersim
python3 -m pip install -e .          # PyYAML is the only dependency
minersim compare sybil               # four mechanisms, identical miners
make demo                            # all six scenarios
python -m pytest -q                  # 51 passed (34 at submission)
```

Every number quoted in the README has its command and expected output in
[`docs/JUDGE_CHECKLIST.md`](JUDGE_CHECKLIST.md).

## Evidence the tool works, not just runs

- A three-UID ring holding 51% of stake captures consensus under Yuma: **0.425** mean error
  against the labeller, while honest miners still hold **95.9%** of emissions. A weight
  dashboard is green here; the report is not.
- A per-UID stake cap cuts the same error to **0.055** — the comparison is run on the same
  seed, same miners, same answers, so the mechanism is the only variable.
- A 380-stake copier scores **+0.001** against the 420-stake miner it copies and keeps
  **25.9%** of emissions.

## Limits, stated in the project and in the repository

- It simulates Yuma-style consensus; it is not the chain and does not predict emission amounts.
- A ring spread over many UIDs still defeats a per-UID cap — the report measures that limit.
- The mock axon is an HTTP shape, not a signed Bittensor `dendrite` call. A SDK adapter behind
  the same `Validator` interface is the next step, not a claim of this submission.
- The seed feeds one random stream in the order miners are listed, so reordering a scenario
  changes the draws (measured `0.4247 → 0.4263` on `consensus_error`).

## Timeline after submission

- 2026-12-11 06:38 KST — submitted on HackQuest (project page shows "submitted to
  2026 Bittensor Global Hackathon").
- Repository HEAD at submission: `4ae6238` (34 tests, CI green on Python 3.10 and 3.12).
- Since submission (2026-12-11): a plugin protocol for a team's own consensus rule
  (`docs/PLUGINS.md`), `minersim lint` (seven property checks on that rule), `compare --json`,
  loader refusals that name the file and the key, and `tests/test_docs_claims.py`, which re-runs
  the README's numbers so this file cannot drift from them again.
- The suite went from 34 tests at submission to **51**; the README states the count and CI runs it
  on every push, and the docs-claims test fails when the two disagree.
- Work continues on the same public repository while judging is open; `docs/JUDGE_CHECKLIST.md`
  kept in step with it.
