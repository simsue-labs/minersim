# Use MinerSim as a GitHub Action

The repository ships a composite action, so a subnet team can put a mechanism
regression check next to its tests.

```yaml
# .github/workflows/subnet-sim.yml
name: subnet-sim
on: [push, pull_request]

jobs:
  mechanism:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: simsue-labs/minersim@main
        with:
          scenario: scenarios/sybil.yaml
          strict: "true"          # fail the job when a bound is missed
          out: minersim-reports
```

Inputs:

| input | default | meaning |
|---|---|---|
| `scenario` | – (required) | path in your repo, or a builtin name |
| `rounds` | scenario's | override rounds |
| `strict` | `true` | `false` reports without failing the job |
| `out` | `minersim-reports` | where JSON/HTML/Markdown land |
| `python-version` | `3.12` | interpreter used to run the tool |

The action always uploads `out/` as the `minersim-report` artifact, so a failed
run still leaves the HTML report to read.

## Start a scenario from the template

```bash
minersim init scenarios/my_subnet     # writes a commented starter file
minersim run scenarios/my_subnet.yaml
```

`init` refuses to overwrite an existing file unless `--force` is passed.

## What a useful gate looks like

1. Put the mechanism's *current* behaviour in the scenario (real stake distribution,
   the attack you care about, the bounds you promise).
2. Run once and read which bound fails — that is the bug or the missing mitigation.
3. Fix the mechanism (or add a bound you actually meet), then commit both.
4. `strict: "true"` keeps it fixed: a later change that reintroduces the failure
   turns the pull request red.

The repository's own CI does exactly this: `weight_copying` must **fail** its
`max_dishonest_weight_share` bound under plain yuma, and `lazy_miner` must pass.
