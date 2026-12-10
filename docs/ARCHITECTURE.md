# Architecture

```
scenario.yaml
     │  scenarios.parse_scenario  (schema, unknown keys rejected, copy cycles)
     ▼
  Scenario ──────────────┬───────────────────────────┐
     │                   │                           │
     │            AnswerEngine                 Validator
     │        (pure, deterministic)         (rounds, scoring, weights)
     │                   │                           │
     │        ┌──────────┴─────────┐                 │
     │   InprocTransport     AxonFarm (HTTP) ◄───────┘
     │   direct calls        1 server / miner
     ▼
  runner.run_scenario ──► summarise ──► report.build_report
                                              │
                                   JSON · HTML · Markdown
```

## Why the model is separate from the transport

`AnswerEngine.answer(uid, round, qid, truth)` is a pure function: it has no clock, no
sockets, no shared RNG. Its seed is `sha256(scenario.seed, uid, round, qid)`. Two
consequences that make MinerSim trustworthy as a test tool:

1. **Reproducibility** — the same scenario file produces the same scores on any machine,
   in any thread order, over either transport.
2. **Transport equivalence** — `inproc` and `http` differ only in where the function runs.
   The one deliberate difference is that HTTP enforces the deadline at the socket
   (504, connection error), while inproc applies the same rule in code.

## The validator

One round:

1. Draw `questions_per_round` truths from `sha256(seed, "truth", round, qid)`.
2. Query every active miner for every query (in parallel over HTTP).
3. Consensus = protocol function over answered values and effective stake.
4. Score each miner: `mean(max(0, 1 − |answer − truth| / tolerance))`, missing = 0.
5. Bond = `decay × bond + (1 − decay) × score`.
6. Weight = `stake_share × bond^alpha`, normalised.

Because scoring uses the labeller's truth while *weights* use the mechanism's own history,
the two can disagree — and that disagreement is the product. A sybil ring scores badly and
still captures consensus; a copier scores like its source and is paid like it. Both are
visible only when you report consensus error and copier fingerprints next to weight.

## Metrics

| metric | definition | why it matters |
|---|---|---|
| `honest_weight_share` | weight of miners not flagged adversarial | the headline health number |
| `dishonest_weight_share` | the complement | how much emission leaks |
| `consensus_error` | mean \|consensus − truth\| | whether *labels* were captured, even when weights look fine |
| `top_weight_share`, `weight_gini` | concentration | one miner or one ring taking the subnet |
| `failure_rate` | failed / all queries | dead, slow or churning axons |
| `p95_latency_ms` | modelled latency | deadline pressure |
| `throughput_qps` | queries / wall time | simulation speed, not network capacity |
| `copier.score_gap` | copier score − source score | ~0 means copying is free |
| `copier.answer_corr` | Pearson of copier vs source answers | the answer-level fingerprint |
| `sybil_group.weight_share` vs `stake_share` | group weight vs group stake | whether the ring is over- or under-paid |

## Reports

`report.build_report` writes three artefacts per run:

- `<name>.json` — verdict, checks, every metric, per-round series, per-miner rows.
- `<name>.html` — one file, inline CSS and inline SVG, no JavaScript, no CDN. Opens from a
  USB stick and prints to A4.
- `<name>.md` — a short table for CI logs and pull-request comments.

## Extension points

| you want | change |
|---|---|
| a new miner behaviour | add to `BEHAVIORS` and `AnswerEngine.answer` |
| a new consensus rule | add to `PROTOCOLS` and `Validator._consensus` |
| a new metric | add to `summarise`, then reference it in `report` |
| a new bound | add to `Expectations` and `check_expectations` |
| your real mechanism | subclass `Validator`, override `_consensus`/`_weights` |
| your real miner | point it at `minersim serve` and use `transport: http` |

## Non-goals

- Reproducing `btcli`/`subtensor` emission math exactly.
- Network-level realism (bandwidth, packet loss, chain finality).
- Security testing of a live subnet. MinerSim never touches a chain or a wallet.
