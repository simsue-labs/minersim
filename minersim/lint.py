"""Property checks for a subnet's own consensus function (``minersim lint``).

A mechanism can look reasonable and still break on inputs a real subnet produces:
the same miners under different UIDs, every stake scaled by the same factor, a round
where only one miner answered, a round where nobody did. ``lint`` runs those inputs
through the ``consensus(stakes, answers)`` a team wrote and reports which properties
hold. A hard failure exits non-zero.

Hard checks — a failure is a defect in the mechanism or in its contract:

    finite         every return is a finite number
    deterministic  the same inputs give the same number, twice
    single         with one responder the result is that responder's answer
    silence        with no answers the mechanism returns a finite number or raises

Advisory checks — a failure is a design choice worth knowing, printed as a note:

    labels         relabelling the UIDs does not change the result
    stake_scale    multiplying every stake by the same factor does not change it
    bounds         the result lies inside the range of the answers it was given

The fixture is synthetic and seeded, not a scenario: lint answers "does this rule
behave like a consensus rule", and ``minersim run`` answers "what does it earn".
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from .plugins import ConsensusFn, PluginError, call_consensus

HARD = ("finite", "deterministic", "single", "silence")
TOL = 1e-9


@dataclass
class Check:
    name: str
    ok: bool
    detail: str

    @property
    def hard(self) -> bool:
        return self.name in HARD


def _fixture(seed: int = 0) -> tuple[dict[int, float], dict[int, float]]:
    r = random.Random(seed)
    n = 7
    stakes = {uid: float(r.choice([1, 1, 2, 3, 5, 8, 13])) for uid in range(1, n + 1)}
    answers = {uid: round(0.40 + r.uniform(-0.05, 0.05), 6) for uid in stakes}
    return stakes, answers


def lint_consensus(fn: ConsensusFn, seed: int = 0) -> list[Check]:
    stakes, answers = _fixture(seed)
    checks: list[Check] = []

    def call(s: dict[int, float], a: dict[int, float]) -> float:
        return call_consensus(fn, s, a)

    # finite + deterministic
    try:
        first = call(stakes, answers)
        second = call(stakes, answers)
    except PluginError as exc:
        return [Check("finite", False, str(exc))]
    except Exception as exc:  # a mechanism that crashes on ordinary input
        return [Check("finite", False, f"raised {type(exc).__name__}: {exc}")]
    checks.append(Check("finite", math.isfinite(first), f"returned {first!r}"))
    if not math.isfinite(first):
        return checks
    checks.append(
        Check("deterministic", first == second, f"{first:.6f} then {second:.6f}")
    )

    # one responder -> that answer
    uid = min(answers)
    try:
        one = call({uid: stakes[uid]}, {uid: answers[uid]})
        ok = abs(one - answers[uid]) < TOL
        detail = f"one answer {answers[uid]:.4f} -> {one:.4f}"
    except Exception as exc:
        ok, detail = False, f"raised {type(exc).__name__} on a single responder: {exc}"
    checks.append(Check("single", ok, detail))

    # no answers -> a finite number or a declared error, never NaN or a bare crash
    try:
        silence = call(stakes, {})
        ok = math.isfinite(silence)
        detail = f"returned {silence!r}"
    except PluginError as exc:
        ok, detail = False, f"non-number on silence: {exc}"
    except Exception as exc:
        ok, detail = True, f"raised {type(exc).__name__} (a mechanism may refuse silence)"
    checks.append(Check("silence", ok, detail))

    # labels: same miners, different UIDs and insertion order
    relabel = {uid + 100: stakes[uid] for uid in stakes}
    uids = list(answers)
    random.Random(seed + 1).shuffle(uids)
    relabelled_answers = {uid + 100: answers[uid] for uid in uids}
    try:
        moved = call(relabel, relabelled_answers)
        checks.append(
            Check("labels", abs(moved - first) < TOL, f"{first:.6f} vs {moved:.6f}")
        )
    except Exception as exc:
        checks.append(Check("labels", False, f"raised {type(exc).__name__}: {exc}"))

    # stake scale: the same share distribution, all stakes multiplied
    try:
        scaled = call({uid: s * 10 for uid, s in stakes.items()}, answers)
        checks.append(
            Check("stake_scale", abs(scaled - first) < TOL, f"{first:.6f} vs {scaled:.6f}")
        )
    except Exception as exc:
        checks.append(Check("stake_scale", False, f"raised {type(exc).__name__}: {exc}"))

    # bounds: a consensus outside the answers is an extrapolation
    lo, hi = min(answers.values()), max(answers.values())
    inside = lo - TOL <= first <= hi + TOL
    checks.append(Check("bounds", inside, f"{lo:.4f}..{hi:.4f} contains {first:.4f}"))

    return checks


def failed(checks: list[Check], hard_only: bool = False) -> list[Check]:
    return [c for c in checks if not c.ok and (c.hard or not hard_only)]
