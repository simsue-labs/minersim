# Bring your own mechanism

MinerSim ships four protocols (`yuma`, `trimmed`, `stake_capped`, `equal`). A subnet team's
mechanism is usually not one of them, and the point of the tool is to test *your* rule against the
same adversaries the built-ins face. The plugin protocol is that door: one function in a file, no
fork of this repository.

## Write the function

```python
# my_mechanism.py
def consensus(stakes: dict[int, float], answers: dict[int, float]) -> float:
    """Return the value the validator accepts for one question."""
    xs = sorted(answers.values())
    if not xs:
        return 0.5
    return xs[len(xs) // 2]
```

- `answers` holds only the miners that answered this question; a silent miner is absent, not `None`.
- `stakes` holds every miner's stake, including the silent ones, so a rule can weigh silence.
- The return value must be a finite number in the same units as the answers (the mock labeller uses
  0..1 by default). Anything else is a scenario error, not a crash.

## Point a scenario at it

```yaml
name: my-mechanism
seed: 11
rounds: 4
validator:
  protocol: plugin
  plugin: ./my_mechanism.py
miners:
  - {uid: 0, stake: 300, quality: 1.0}
  - {uid: 1, stake: 200, quality: 0.9}
  - {uid: 2, stake: 100, quality: 0.3, behavior: lazy}
```

```console
$ minersim run my-mechanism.yaml
```

The report records `protocol: plugin` and the note "consensus() from the file the scenario names
in `plugin:`", so a report never claims a built-in rule produced a number it did not.

## What the loader refuses

| Case | Message |
| --- | --- |
| file missing | `plugin file not found: …` |
| import raises | `plugin … failed to import: …` |
| no `consensus` | `plugin … must define consensus(stakes, answers)` |
| returns a string or bool | `consensus() must return a number, got str` |
| returns NaN/inf | `consensus() returned a non-finite value: …` |
| `protocol: plugin` without a path | `protocol 'plugin' needs a 'plugin:' path` |

Each is covered by a test in `tests/test_minersim.py`.

## Limits

- Only the consensus rule is pluggable. Scoring, bonds and weight assignment stay as they are, so
  a comparison between two scenarios still differs in exactly one place.
- A plugin runs in the same process as the simulator. It is a test tool for a team's own code, not
  a sandbox for untrusted code.

## `minersim lint` — does the rule behave like a consensus rule?

A mechanism can look right and still break on inputs a real subnet produces: the same
miners under different UIDs, every stake scaled, a round with one responder, a round
with none. `lint` runs those inputs through `consensus(stakes, answers)` and prints what
holds:

```bash
python -m minersim lint examples/median_of_answers.py
```

```
finite         PASS  returned 0.432985
deterministic  PASS  0.432985 then 0.432985
single         PASS  one answer 0.3986 -> 0.3986
silence        PASS  returned 0.5
labels         PASS  0.432985 vs 0.432985
stake_scale    PASS  0.432985 vs 0.432985
bounds         PASS  0.3718..0.4468 contains 0.4330
```

| Check | Kind | Holds when |
| --- | --- | --- |
| `finite` | hard | every return is a finite number |
| `deterministic` | hard | the same inputs give the same number, twice |
| `single` | hard | with one responder the result is that responder's answer |
| `silence` | hard | with no answers it returns a finite number or raises |
| `labels` | note | relabelling the UIDs does not change the result |
| `stake_scale` | note | multiplying every stake by the same factor does not change it |
| `bounds` | note | the result lies inside the range of the answers it was given |

Exit codes: `0` all hard checks pass (notes may be printed), `1` a hard check failed,
`2` the file could not be loaded. `--json` prints the same rows for a CI step.

**Notes are not defects.** `stake_scale` fails for a mechanism that uses an absolute
stake threshold on purpose; `labels` fails for one that reads the first responder. The
hard checks are the ones whose failure means the rule is undefined, so only they change
the exit code. `lint` answers "does this behave like a consensus rule"; `minersim run`
answers "what does it earn under this scenario" — a rule can pass lint and still perform
badly, which is the point of the scenarios.
