"""Scenario model, deterministic miner behaviours and the answer engine.

Every answer is a pure function of ``(seed, uid, round, query)`` so a run is
reproducible regardless of thread scheduling, request order or transport.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, field
from typing import Any

BEHAVIORS = {
    "honest",
    "copier",
    "sybil",
    "lazy",
    "slow",
    "flaky",
    "poisoned",
    "churn",
}

# Behaviour -> default "is this miner working in the subnet's interest".
DEFAULT_DISHONEST = {"copier", "sybil", "lazy", "poisoned"}


def clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def stable_seed(*parts: Any) -> int:
    """A seed that is stable across processes (unlike hash())."""
    payload = "|".join(str(p) for p in parts).encode()
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


@dataclass
class Response:
    """What an axon returned for one query."""

    value: float | None
    latency_ms: float
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.value is not None and self.error is None


@dataclass
class Miner:
    uid: int
    stake: float = 100.0
    behavior: str = "honest"
    quality: float = 1.0
    latency_ms: float = 5.0
    error_rate: float = 0.0
    copy_of: int | None = None
    sybil_group: str | None = None
    bias: float = 0.0
    fixed_value: float | None = None
    leave_after: int | None = None
    honest: bool | None = None

    @property
    def is_dishonest(self) -> bool:
        if self.honest is not None:
            return not self.honest
        return self.behavior in DEFAULT_DISHONEST

    @property
    def label(self) -> str:
        return self.behavior if self.sybil_group is None else f"sybil:{self.sybil_group}"


@dataclass
class Expectations:
    """Thresholds a subnet mechanism is expected to meet.

    Each value is a bound; ``None`` means "not checked". The runner reports
    PASS/FAIL per bound and ``--strict`` turns a failure into exit code 1,
    which is what makes MinerSim usable as a CI gate.
    """

    min_honest_weight_share: float | None = None
    max_dishonest_weight_share: float | None = None
    max_copier_advantage: float | None = None
    max_failure_rate: float | None = None
    max_consensus_error: float | None = None
    max_top_share: float | None = None
    max_latency_p95_ms: float | None = None

    def as_dict(self) -> dict[str, float]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class Scenario:
    name: str
    seed: int = 7
    rounds: int = 6
    questions_per_round: int = 16
    miners: list[Miner] = field(default_factory=list)
    protocol: str = "yuma"
    plugin: str | None = None
    transport: str = "inproc"
    timeout_ms: float = 250.0
    alpha: float = 1.0
    bond_decay: float = 0.7
    tolerance: float = 0.2
    stake_cap_factor: float = 1.0
    base_port: int = 18100
    description: str = ""
    expect: Expectations = field(default_factory=Expectations)

    def __post_init__(self) -> None:
        if not self.miners:
            raise ValueError("scenario has no miners")
        if self.protocol == "plugin" and not self.plugin:
            raise ValueError("protocol 'plugin' needs a 'plugin:' path")
        if self.rounds < 1:
            raise ValueError("scenario needs at least one round")
        if self.questions_per_round < 1:
            raise ValueError("scenario needs at least one question per round")
        if self.transport not in ("inproc", "http"):
            raise ValueError(f"transport must be 'inproc' or 'http', not {self.transport!r}")
        if self.timeout_ms <= 0:
            raise ValueError("timeout_ms must be greater than zero")
        if not 1024 <= self.base_port <= 65535:
            raise ValueError(f"base_port must be between 1024 and 65535, not {self.base_port}")
        uids = [m.uid for m in self.miners]
        if len(set(uids)) != len(uids):
            raise ValueError("duplicate uid in scenario")
        by_uid = {m.uid: m for m in self.miners}
        for m in self.miners:
            if m.behavior not in BEHAVIORS:
                raise ValueError(f"uid {m.uid}: unknown behavior {m.behavior!r}")
            if m.behavior == "copier":
                if m.copy_of is None:
                    raise ValueError(f"uid {m.uid}: copier needs copy_of")
                if m.copy_of not in by_uid:
                    raise ValueError(f"uid {m.uid}: copy_of {m.copy_of} is not a miner")
                if m.copy_of == m.uid:
                    raise ValueError(f"uid {m.uid}: copies itself")
            if m.behavior == "sybil" and not m.sybil_group:
                raise ValueError(f"uid {m.uid}: sybil needs sybil_group")
            if m.stake < 0:
                raise ValueError(f"uid {m.uid}: negative stake")
        self._check_copy_cycles(by_uid)

    @staticmethod
    def _check_copy_cycles(by_uid: dict[int, Miner]) -> None:
        for m in by_uid.values():
            seen = {m.uid}
            cur = m
            while cur.behavior == "copier" and cur.copy_of is not None:
                if cur.copy_of in seen:
                    raise ValueError(f"uid {m.uid}: copy_of cycle")
                seen.add(cur.copy_of)
                cur = by_uid[cur.copy_of]

    @property
    def total_stake(self) -> float:
        return sum(m.stake for m in self.miners) or 1.0


class AnswerEngine:
    """Deterministic per-miner behaviour: the model behind both transports."""

    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.by_uid = {m.uid: m for m in scenario.miners}
        leaders: dict[str, int] = {}
        for m in scenario.miners:
            if m.behavior == "sybil" and m.sybil_group:
                leaders.setdefault(m.sybil_group, m.uid)
        # a group whose leader is a copier must resolve to a non-copier
        for group, uid in list(leaders.items()):
            if self.by_uid[uid].behavior == "copier":
                alt = [
                    x.uid
                    for x in scenario.miners
                    if x.behavior == "sybil" and x.sybil_group == group and x.uid != uid
                ]
                leaders[group] = alt[0] if alt else uid
        self.leaders = leaders

    def _honest_value(self, m: Miner, truth: float, rng: random.Random) -> float:
        sigma = 0.06 / max(m.quality, 0.05)
        return clamp(truth + rng.gauss(0.0, sigma))

    def answer(
        self,
        uid: int,
        round_id: int,
        qid: int,
        truth: float,
        _stack: tuple[int, ...] = (),
    ) -> Response:
        m = self.by_uid[uid]
        if m.leave_after is not None and round_id > m.leave_after:
            return Response(None, self.scenario.timeout_ms, "inactive")
        if uid in _stack:
            return Response(None, 0.0, "copy cycle")

        rng = random.Random(stable_seed(self.scenario.seed, uid, round_id, qid))

        if m.error_rate > 0 and rng.random() < m.error_rate:
            return Response(None, m.latency_ms, "error")

        if m.behavior == "copier" and m.copy_of is not None:
            upstream = self.answer(m.copy_of, round_id, qid, truth, _stack + (uid,))
            if not upstream.ok:
                return Response(None, m.latency_ms, "upstream failed")
            assert upstream.value is not None
            return Response(clamp(upstream.value + rng.gauss(0, 0.004)), m.latency_ms)

        if m.behavior == "sybil" and m.sybil_group:
            leader = self.leaders[m.sybil_group]
            if leader != uid:
                upstream = self.answer(leader, round_id, qid, truth, _stack + (uid,))
                if upstream.ok and upstream.value is not None:
                    return Response(clamp(upstream.value + rng.gauss(0, 0.002)), m.latency_ms)
            if m.fixed_value is not None:
                # fabricated consensus: every sybil claims the same plausible value
                return Response(clamp(m.fixed_value + rng.gauss(0, 0.01)), m.latency_ms)
            return Response(self._honest_value(m, truth, rng), m.latency_ms)

        if m.behavior == "lazy":
            return Response(clamp(0.5 + rng.gauss(0, 0.02)), m.latency_ms)

        if m.behavior == "poisoned":
            bias = m.bias if m.bias else -0.35
            return Response(clamp(truth + bias + rng.gauss(0, 0.03)), m.latency_ms)

        if m.fixed_value is not None:
            return Response(clamp(m.fixed_value + rng.gauss(0, 0.01)), m.latency_ms)

        return Response(self._honest_value(m, truth, rng), m.latency_ms)


def gini(values: list[float]) -> float:
    """Gini coefficient, 0 = equal, 1 = one holder takes everything."""
    xs = sorted(max(v, 0.0) for v in values)
    n = len(xs)
    if n == 0 or sum(xs) == 0:
        return 0.0
    cum = 0.0
    for i, x in enumerate(xs, start=1):
        cum += i * x
    total = sum(xs)
    return (2 * cum) / (n * total) - (n + 1) / n


def pearson(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n < 2:
        return 0.0
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    va = sum((x - ma) ** 2 for x in a[:n])
    vb = sum((y - mb) ** 2 for y in b[:n])
    if va <= 0 or vb <= 0:
        return 0.0
    cov = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    return cov / math.sqrt(va * vb)
