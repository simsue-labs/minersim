# Scenario reference

A scenario is one YAML (or JSON) file. Everything about a run — miners, mechanism,
transport, seed and the bounds it must meet — lives in that file.

```bash
minersim run scenarios/sybil.yaml
minersim run sybil                 # builtin by name
minersim validate sybil            # print the normalised scenario
```

## Top-level keys

| key | default | meaning |
|---|---|---|
| `name` | file stem | report name and CLI handle |
| `description` | `""` | shown in `minersim list` and the report |
| `seed` | `7` | seeds truth values and every miner's noise |
| `rounds` | `6` | validator rounds |
| `questions_per_round` | `16` | queries per round |
| `transport` | `inproc` | `inproc` (direct calls) or `http` (real sockets) |
| `timeout_ms` | `250` | deadline; a slower answer is a timeout |
| `base_port` | `18100` | first port for `http`, one per miner |
| `validator` | see below | consensus and scoring knobs |
| `miners` | required | list of miner entries (or `{"0": {...}}` shorthand) |
| `expect` | `{}` | bounds checked at the end; `--strict` turns a failure into exit 1 |

Unknown keys anywhere are rejected with the offending path (`scenarios/x.yaml.miners[2]: unknown key(s) ['stkae']`).

## `validator`

| key | default | meaning |
|---|---|---|
| `protocol` | `yuma` | `yuma`, `trimmed`, `stake_capped`, `equal` |
| `alpha` | `1.0` | exponent on bond in the weight: `stake_share × bond^alpha` |
| `bond_decay` | `0.7` | EMA factor; higher = slower to punish a bad round |
| `tolerance` | `0.2` | `|answer − truth|` at which a query scores 0; within it, score = `1 − err/tol` |
| `stake_cap_factor` | `1.0` | for `stake_capped`: per-UID cap = `factor × total_stake / n` |

Protocols:

- **yuma** — consensus is the stake-weighted median; weight is `stake_share × bond`.
  Closest to what a subnet actually deploys.
- **trimmed** — consensus is a 10% trimmed stake-weighted mean. It blunts extreme answers
  but does not fix a majority ring.
- **stake_capped** — per-UID stake is capped before both consensus and weights. Defeats a
  ring concentrated in a few UIDs; a ring spread over many UIDs still gets through.
- **equal** — plain median consensus, weights from bond only. Shows what a mechanism
  without stake looks like: very sybil-resistant, very cheap to join.

## `miners[]`

| key | default | meaning |
|---|---|---|
| `uid` | required | unique integer |
| `stake` | `100` | stake weight |
| `behavior` | `honest` | see below |
| `quality` | `1.0` | answer precision; σ = 0.06 / quality |
| `latency_ms` | `5` | modelled answer latency; above `timeout_ms` = timeout |
| `error_rate` | `0.0` | chance per query of an outright failure |
| `copy_of` | – | uid whose answer this miner re-serves (requires `behavior: copier`) |
| `sybil_group` | – | group name; members answer like their lowest-uid member |
| `bias` | `0.0` | constant offset added to the truth (poisoned answers) |
| `fixed_value` | – | ignore truth and answer this value |
| `leave_after` | – | inactive from round `leave_after + 1` |
| `honest` | derived | override the honest/adversarial flag used in metrics |

Behaviours:

| behaviour | what it does | default flagged |
|---|---|---|
| `honest` | truth + Gaussian noise from `quality` | no |
| `copier` | returns its source's answer + tiny noise | yes |
| `sybil` | group members echo the leader; with `fixed_value`, the ring claims one fabricated value | yes |
| `lazy` | always ~0.5 — no information | yes |
| `slow` | honest answers, high `latency_ms` | no |
| `flaky` | honest answers, fails `error_rate` of queries | no |
| `poisoned` | truth + `bias` | yes |
| `churn` | honest until `leave_after` | no |

Copy cycles and self-copies are rejected at load time, as is a `sybil` miner without a group.

## `expect`

Each key is a bound; only the ones present are checked.

| key | passes when |
|---|---|
| `min_honest_weight_share` | honest weight share ≥ bound |
| `max_dishonest_weight_share` | flagged weight share ≤ bound |
| `max_copier_advantage` | every copier's score − its source's score ≤ bound |
| `max_failure_rate` | failed queries / all queries ≤ bound |
| `max_consensus_error` | mean \|consensus − truth\| over the run ≤ bound |
| `max_top_share` | largest single weight ≤ bound |
| `max_latency_p95_ms` | p95 modelled latency ≤ bound |

A scenario with no `expect` block reports `NO EXPECTATIONS` and always exits 0.

## Determinism

Every value derives from `sha256(seed | uid | round | query)`. Changing thread count,
transport, request order or machine does not change an answer. `http` and `inproc` produce
identical scores for identical miners — the test suite asserts it.

## Writing your own

1. Copy a builtin scenario and change the miners.
2. Run it and read the report; the failing bound is the finding.
3. Try `minersim compare <scenario>` before changing code.
4. When the mechanism passes, promote `--strict` into CI so a later change cannot silently
   re-break it.
