# MinerSim

**Reproducible local stress tests for Bittensor-style subnets — no chain, no stake, no testnet.**

[60-second clip](https://simsue-labs.github.io/minersim/demo/minersim-60s.mp4) · [Live-capture demo (84 s)](https://simsue-labs.github.io/minersim/demo/minersim-chain.mp4) · [Demo video (3 min)](https://youtu.be/Nc5eCQmniBc) · [A report in your browser](https://simsue-labs.github.io/minersim/reports/sybil.html) · [Two-page pitch](docs/MinerSim-pitch.pdf) · [Scenario reference](docs/SCENARIOS.md) · [Live subnet capture](docs/CHAIN.md) · [HTTP axon protocol](docs/AXON.md) · [Submission record](docs/SUBMISSION.md) · CI green on Python 3.10 and 3.12

A subnet's incentive mechanism is code that decides who gets paid. Today the only way to learn
whether it survives weight copying, a sybil ring, lazy miners or flaky axons is to deploy to
testnet and watch. MinerSim runs that loop on your laptop in under a second: a mock metagraph,
mock axons that speak real HTTP, a Yuma-style validator, a scenario file and a report you can
read — or fail a pull request with.

## Two scenarios, measured (from a clean clone)

```console
$ minersim run weight_copying
  honest weight 74.1% | dishonest 25.9% | consensus err 0.049 | fail 1.2%
  [PASS] copier score gap <= 0.001 (bound 0.02)   # a copier gains nothing over its source
  verdict FAIL                                     # and keeps 25.9% of emissions anyway
```

```console
$ minersim run sybil
  honest weight 95.9% | dishonest 4.1% | consensus err 0.425 | fail 0.0%
  [PASS] honest weight share >= 0.9588 (bound 0.5) # the weight dashboard looks healthy
  [FAIL] consensus error <= 0.4247 (bound 0.08)    # consensus itself is captured
  verdict FAIL
```

Same miners, same seed: `minersim compare sybil` shows a per-UID stake cap taking that 0.425 to **0.055**.

Measured cost of that comparison on a laptop (2026-12-11): **0.26–0.27 s** warm, **1.15 s** including the
interpreter start — four mechanisms over 6 rounds × 16 questions × 10 miners.

```console
$ minersim run sybil
MinerSim · sybil · yuma · inproc
  rounds 6 × 16 queries × 10 miners
  honest weight 95.9% | dishonest 4.1% | consensus err 0.425 | fail 0.0% | p95 5 ms | 114240 q/s
  [PASS] honest weight share >= 0.9588 (bound 0.5)
  [FAIL] consensus error <= 0.4247 (bound 0.08)
  verdict FAIL
  report reports/sybil.html
```

That `FAIL` is the point. The sybil ring's *weights* look healthy — their answers score badly
against the labeller so they hold 4% of emissions — but they hold 51% of stake and answer the
same fabricated value, so **consensus itself is captured**: 0.425 mean error against truth.
A weight dashboard shows green. MinerSim shows the number that matters, then lets you try
another mechanism on the same miners:

```console
$ minersim compare sybil
protocol        honest  dishonest  cons.err     top   gini  copier gap
----------------------------------------------------------------------
yuma             95.9%       4.1%     0.425   25.1%  0.449           –
trimmed          95.9%       4.1%     0.195   25.1%  0.449           –
stake_capped     97.3%       2.7%     0.055   21.6%  0.440           –
equal            98.2%       1.8%     0.035   14.8%  0.297           –
```

Same seed, same miners, same answers — only the mechanism changes. That is the comparison a
subnet team cannot currently make before deploying.

## Verify the claims

[`docs/JUDGE_CHECKLIST.md`](docs/JUDGE_CHECKLIST.md) lists the commands behind every number in this
README, with the expected output from a clean clone.

## 60-second quickstart

```bash
git clone https://github.com/simsue-labs/minersim && cd minersim
python3 -m pip install -e .
minersim compare sybil        # the table below, no chain, no stake, no key
minersim compare sybil --json # the same rows as JSON, for a CI job
```

## Install

```bash
python3 -m pip install -e .          # PyYAML is the only dependency
minersim list
minersim run weight_copying
```

Or without installing: `python3 -m minersim run weight_copying`.

## What it catches

| scenario | what breaks | measured |
|---|---|---|
| `weight_copying` | a 380-stake miner re-serves a 420-stake miner's answers | copier scores **+0.001 vs its source** and keeps **25.9%** of emissions |
| `sybil` | three UIDs, one operator, 51% of stake, one fabricated value | weights stay healthy (95.9% honest) while consensus error hits **0.425** |
| `lazy_miner` | lazy, dead and low-quality miners mixed with honest ones | honest weight **91.5%**, failure rate 3.5% |
| `latency_spike` | half the axons answer in 600 ms against a 250 ms deadline | **50%** of queries time out; the slow miners earn nothing |
| `churn` | two miners leave after round 3 | bonds decay, honest weight holds at **95.1%**, inactive miners go to zero |
| `poisoned_data` | 33% of stake reports answers biased 0.35 below truth | their weight collapses to **0.3%** in two rounds — a minority cannot move the median |

Run all six: `make demo` (or `for s in $(ls scenarios | sed 's/.yaml//'); do minersim run $s; done`).

## Bring your own mechanism

The four built-in protocols are not the point — a team's own rule is. Point a scenario at a Python
file and MinerSim runs it against the same scenarios, the same adversaries and the same report:

```yaml
validator:
  protocol: plugin
  plugin: ./my_mechanism.py     # def consensus(stakes, answers) -> float
```

[`docs/PLUGINS.md`](docs/PLUGINS.md) is the contract, including what the loader refuses.

## A scenario is a file

```yaml
name: weight_copying
seed: 11                  # same seed -> same scores, round for round
rounds: 6
questions_per_round: 16
transport: inproc         # or http: real sockets, real timeouts
validator:
  protocol: yuma
  bond_decay: 0.7
  tolerance: 0.2          # |error| at which an answer scores 0
expect:                   # CI gate
  max_copier_advantage: 0.02
  max_dishonest_weight_share: 0.15
miners:
  - {uid: 0, stake: 420}
  - {uid: 5, stake: 380, behavior: copier, copy_of: 0}
```

Behaviours: `honest`, `copier`, `sybil`, `lazy`, `slow`, `flaky`, `poisoned`, `churn`.
Fields: `stake`, `quality`, `latency_ms`, `error_rate`, `copy_of`, `sybil_group`, `bias`,
`fixed_value`, `leave_after`. Unknown keys are rejected — a typo in a scenario is an error,
not a silently ignored knob. See [docs/SCENARIOS.md](docs/SCENARIOS.md).

## Replay a real subnet, not a guess

A scenario built from invented stakes only tells you what the mechanism does to your guess. One
read-only call to a public subtensor node replaces the guess with the subnet's current metagraph:

```console
$ minersim capture 1
MinerSim · live capture · subnet 1 · Bittensor
  block 9701208 · tempo 99 · 256 hotkeys · 10 validator permits · 23 active
  total stake 2,457,128 alpha · largest share 76.6%
  scenario scenarios/live_netuid1.yaml (256 miners)
$ minersim run scenarios/live_netuid1.yaml
  honest weight 100.0% | consensus err 0.051 | 79,370 q/s
```

The generated file is an ordinary scenario — mark a few high-stake UIDs as `behavior: sybil` and
the run shows what the *real* stake layout does to them. No wallet, no key, no SDK: the SCALE
decoder is 80 lines of stdlib, it consumes the payload exactly, and it refuses a payload whose
layout changed instead of shifting every stake by one field. See [docs/CHAIN.md](docs/CHAIN.md).

## The mock axon speaks HTTP

`transport: http` starts one real HTTP server per miner on `127.0.0.1` and queries them in
parallel with the scenario's deadline, exactly like a validator chaining `dendrite` calls.
Latency, errors, dead processes and timeouts all arrive as transport failures:

```console
$ minersim serve latency_spike --port 18300
mock axons for latency_spike: 10 miners
  uid   0 honest         http://127.0.0.1:18300/query
  uid   5 honest         http://127.0.0.1:18305/query
  ...
$ curl -s -X POST localhost:18305/query -d '{"round":1,"qid":0,"truth":0.5}'
{"uid": 5, "error": "timeout", "latency_ms": 600.0}
```

Wire protocol and how to point your own validator at it: [docs/AXON.md](docs/AXON.md).

## Use it as a gate

```bash
minersim init scenarios/my_subnet    # starter scenario you can edit
minersim run sybil --strict          # exits 1 when an expectation fails
minersim lint my_mechanism.py        # does our consensus rule hold together at all?
```

```yaml
# .github/workflows/subnet-sim.yml
- uses: simsue-labs/minersim@main
  with:
    mechanism: my_mechanism.py     # optional: lint the rule first (fails on a hard check)
    scenario: scenarios/sybil.yaml
    strict: "true"
```

A composite action, its inputs and a worked gate example: [docs/GITHUB_ACTION.md](docs/GITHUB_ACTION.md).

`reports/<scenario>.html` is a single self-contained file (no JS, no CDN) with the verdict,
weight distribution, per-round honest/adversarial share, consensus error, copier fingerprints
and the per-miner table. `reports/<scenario>.json` is the same data for dashboards.

## Limits, stated plainly

- The validator is a **simulation** of Yuma-style consensus (stake-weighted median, bonds,
  stake × bond weights), not the chain and not `btcli`. It is for comparing mechanisms, not
  for predicting emission amounts.
- Scoring compares each answer with a labeller's truth inside a tolerance. Real subnets
  approximate truth; that difference is why `consensus_error` is reported separately.
- No Bittensor SDK dependency, no wallet, no testnet deployment. The two integration points
  are (`minersim capture`) reading a live metagraph into a scenario, and the HTTP adapter a
  real validator can call instead of the mock axons.
- A capture is a snapshot of one block, and the chain does not record behaviour: it says how
  much stake sits behind each UID, not who copies whose answers.
- A sybil ring spread over many UIDs defeats a per-UID stake cap (`stake_capped` fixes the
  three-UID case above, not 30 UIDs at 2% each). That limit is measured, not hidden.
- **The seed feeds one random stream in the order miners are listed**, so reordering the same
  miners in a scenario changes which draws each one gets (measured 2026-12-11: same ten miners,
  shuffled, moved `consensus_error` from 0.4247 to 0.4263). Keep the miner order stable when you
  compare two runs; a per-miner seed is the fix if order-invariance is needed.

## Layout

```
minersim/
  model.py       scenario model, deterministic behaviours, answer engine
  axon.py        in-process and HTTP transports, mock axon server
  validator.py   consensus protocols, scoring, bonds, weights, metrics
  scenarios.py   YAML/JSON schema, validation, builtin resolution
  report.py      JSON, single-file HTML (inline SVG), Markdown
  runner.py      run + compare
  plugins.py     load a subnet's own consensus() from a file
  lint.py        property checks for that rule (finite, deterministic, silence, ...)
  chain.py       read a live subnet's metagraph and write a scenario from it
  cli.py         run · list · compare · serve · validate · init · lint · capture
scenarios/       7 ready scenarios (one captured from subnet 1 on 2026-12-12)
tests/           70 tests (model, transports, schema, reports, CLI, compare, template, action, plugin, lint, chain capture, docs claims)
```

MIT · built for the 2026 Bittensor Global Hackathon, Track 2 (Tools and Infrastructure).
