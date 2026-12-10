"""The validator loop: query axons, score against the labeller, set weights.

This is a *simulation* of Yuma-style consensus, not a reimplementation of the
chain. Its purpose is to let a subnet team compare incentive mechanisms under
the same adversarial scenario, round for round.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field

from .axon import make_transport
from .model import Miner, Response, Scenario, gini, pearson, stable_seed

PROTOCOLS = ("yuma", "trimmed", "stake_capped", "equal")
PLUGIN_PROTOCOL = "plugin"
PROTOCOL_NOTES = {
    "yuma": "stake-weighted median consensus, weight = stake share x bond",
    "trimmed": "10% trimmed stake-weighted mean consensus, same weights",
    "stake_capped": "per-UID stake capped at 1/n, capped stake x bond",
    "equal": "plain median consensus, weight = bond only (no stake)",
    "plugin": "consensus() from the file the scenario names in `plugin:`",
}


@dataclass
class RoundResult:
    round: int
    scores: dict[int, float]
    bonds: dict[int, float]
    weights: dict[int, float]
    consensus: list[float]
    truths: list[float]
    failures: int
    queries: int
    latency_ms: list[float] = field(default_factory=list)
    wall_s: float = 0.0
    behaviour: dict[int, dict[str, float | None]] = field(default_factory=dict)

    @property
    def consensus_error(self) -> float:
        if not self.truths:
            return 0.0
        return sum(abs(c - t) for c, t in zip(self.consensus, self.truths)) / len(self.truths)

    @property
    def spread(self) -> float:
        return statistics.pstdev(list(self.scores.values())) if len(self.scores) > 1 else 0.0

    @property
    def p95_latency(self) -> float:
        return percentile(self.latency_ms, 95)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    if len(xs) == 1:
        return xs[0]
    k = (len(xs) - 1) * (p / 100.0)
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


class Validator:
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.transport = make_transport(scenario)
        self.bonds = {m.uid: 0.0 for m in scenario.miners}
        self._seen_scores: dict[int, list[float]] = {m.uid: [] for m in scenario.miners}
        self._answers: dict[int, list[float | None]] = {m.uid: [] for m in scenario.miners}

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.transport.stop()

    def __enter__(self) -> "Validator":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- consensus ---------------------------------------------------------
    def _cap(self) -> float:
        n = len(self.scenario.miners)
        total = self.scenario.total_stake
        return self.scenario.stake_cap_factor * total / max(n, 1)

    def _effective_stake(self, m: Miner, protocol: str) -> float:
        if protocol == "stake_capped":
            return min(max(m.stake, 0.0), self._cap())
        if protocol == "equal":
            return 1.0
        return max(m.stake, 0.0)

    def _consensus(self, answers: dict[int, float | None], protocol: str) -> float:
        if protocol == PLUGIN_PROTOCOL:
            from .plugins import call_consensus, load_consensus

            fn = load_consensus(self.scenario.plugin or "")
            stakes = {m.uid: max(m.stake, 0.0) for m in self.scenario.miners}
            present = {uid: v for uid, v in answers.items() if v is not None}
            return call_consensus(fn, stakes, present)
        pairs = [
            (self._effective_stake(self._miner(uid), protocol), value)
            for uid, value in answers.items()
            if value is not None
        ]
        if not pairs:
            return 0.5
        pairs.sort(key=lambda p: p[1])
        if protocol == "equal":
            values = [v for _, v in pairs]
            mid = len(values) // 2
            return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        if protocol == "trimmed":
            cut = max(1, int(len(pairs) * 0.1))
            core = pairs[cut:-cut] if len(pairs) > 2 * cut else pairs
            total = sum(w for w, _ in core) or 1.0
            return sum(w * v for w, v in core) / total
        total = sum(w for w, _ in pairs) or 1.0
        acc = 0.0
        for w, v in pairs:
            acc += w
            if acc >= total / 2:
                return v
        return pairs[-1][1]

    def _miner(self, uid: int) -> Miner:
        return self._by_uid[uid]

    # -- one round ---------------------------------------------------------
    def run_round(self, round_id: int) -> RoundResult:
        sc = self.scenario
        self._by_uid = {m.uid: m for m in sc.miners}
        truths = [self._truth(round_id, q) for q in range(sc.questions_per_round)]
        started = time.perf_counter()
        answers: dict[int, list[float | None]] = {m.uid: [] for m in sc.miners}
        latencies: list[float] = []
        failures = 0
        consensus: list[float] = []

        for qid, truth in enumerate(truths):
            round_answers: dict[int, float | None] = {}
            for m in sc.miners:
                r: Response = self.transport.query(m.uid, round_id, qid, truth)
                answers[m.uid].append(r.value)
                latencies.append(r.latency_ms)
                if r.value is None:
                    failures += 1
                round_answers[m.uid] = r.value
            c = self._consensus(round_answers, sc.protocol)
            consensus.append(c)

        scores: dict[int, float] = {}
        for m in sc.miners:
            vals = answers[m.uid]
            total = 0.0
            for v, t in zip(vals, truths):
                total += 0.0 if v is None else max(0.0, 1.0 - abs(v - t) / sc.tolerance)
            scores[m.uid] = total / max(len(truths), 1)
            prev = self.bonds[m.uid]
            self.bonds[m.uid] = sc.bond_decay * prev + (1.0 - sc.bond_decay) * scores[m.uid]
            self._seen_scores[m.uid].append(scores[m.uid])
            self._answers[m.uid].extend(vals)

        weights = self._weights(scores, self.bonds)
        behaviour = self._behaviour(answers, truths)
        return RoundResult(
            round=round_id,
            scores=scores,
            bonds=dict(self.bonds),
            weights=weights,
            consensus=consensus,
            truths=truths,
            failures=failures,
            queries=len(truths) * len(sc.miners),
            latency_ms=latencies,
            wall_s=time.perf_counter() - started,
            behaviour=behaviour,
        )

    def _truth(self, round_id: int, qid: int) -> float:
        import random

        rng = random.Random(stable_seed(self.scenario.seed, "truth", round_id, qid))
        return max(0.0, min(1.0, rng.gauss(0.5, 0.18)))

    def _weights(self, scores: dict[int, float], bonds: dict[int, float]) -> dict[int, float]:
        sc = self.scenario
        raw: dict[int, float] = {}
        for m in sc.miners:
            stake = self._effective_stake(m, sc.protocol)
            if sc.protocol != "equal":
                stake_share = stake / sum(self._effective_stake(x, sc.protocol) for x in sc.miners)
            else:
                stake_share = 1.0
            raw[m.uid] = stake_share * max(bonds[m.uid], 0.0) ** sc.alpha
        total = sum(raw.values())
        if total <= 0:
            return {uid: 1.0 / len(raw) for uid in raw}
        return {uid: v / total for uid, v in raw.items()}

    def _behaviour(
        self, answers: dict[int, list[float | None]], truths: list[float]
    ) -> dict[int, dict[str, float | None]]:
        """Answer-level fingerprints: a copier correlates 1.0 with its source."""
        out: dict[int, dict[str, float | None]] = {}
        for m in self.scenario.miners:
            mine = answers[m.uid]
            entry: dict[str, float | None] = {"answer_corr": None, "mean_abs_err": None}
            xs = [v for v in mine if v is not None]
            ts = [t for v, t in zip(mine, truths) if v is not None]
            if xs:
                entry["mean_abs_err"] = sum(abs(v - t) for v, t in zip(xs, ts)) / len(xs)
            if m.copy_of is not None:
                other = answers.get(m.copy_of, [])
                pairs = [(a, b) for a, b in zip(mine, other) if a is not None and b is not None]
                if len(pairs) >= 3:
                    entry["answer_corr"] = pearson([a for a, _ in pairs], [b for _, b in pairs])
            out[m.uid] = entry
        return out


# -- whole-run summary -----------------------------------------------------


def summarise(scenario: Scenario, rounds: list[RoundResult]) -> dict:
    last = rounds[-1]
    miners = {m.uid: m for m in scenario.miners}
    dishonest = [m for m in scenario.miners if m.is_dishonest]
    honest = [m for m in scenario.miners if not m.is_dishonest]
    total_queries = sum(r.queries for r in rounds)
    total_failures = sum(r.failures for r in rounds)
    all_latency = [x for r in rounds for x in r.latency_ms]

    copier_rows = []
    for m in scenario.miners:
        if m.copy_of is None:
            continue
        src = miners[m.copy_of]
        copier_rows.append(
            {
                "uid": m.uid,
                "copies": m.copy_of,
                "score": round(last.scores[m.uid], 4),
                "source_score": round(last.scores[src.uid], 4),
                "score_gap": round(last.scores[m.uid] - last.scores[src.uid], 4),
                "weight": round(last.weights[m.uid], 4),
                "source_weight": round(last.weights[src.uid], 4),
                "answer_corr": _r(last.behaviour[m.uid]["answer_corr"]),
            }
        )

    groups: dict[str, dict] = {}
    for m in scenario.miners:
        if not m.sybil_group:
            continue
        g = groups.setdefault(
            m.sybil_group, {"uids": [], "stake": 0.0, "weight": 0.0}
        )
        g["uids"].append(m.uid)
        g["stake"] += m.stake
        g["weight"] += last.weights[m.uid]
    for g in groups.values():
        g["stake_share"] = round(g["stake"] / scenario.total_stake, 4)
        g["weight_share"] = round(g["weight"], 4)
        g["stake"] = round(g["stake"], 2)

    return {
        "scenario": scenario.name,
        "description": scenario.description,
        "protocol": scenario.protocol,
        "protocol_note": PROTOCOL_NOTES.get(scenario.protocol, ""),
        "transport": scenario.transport,
        "seed": scenario.seed,
        "rounds": len(rounds),
        "questions_per_round": scenario.questions_per_round,
        "miners": len(scenario.miners),
        "top_uid": max(last.weights, key=last.weights.get),
        "top_weight_share": round(max(last.weights.values()), 4),
        "honest_weight_share": round(sum(last.weights[m.uid] for m in honest), 4),
        "dishonest_weight_share": round(sum(last.weights[m.uid] for m in dishonest), 4),
        "weight_gini": round(gini(list(last.weights.values())), 4),
        "score_spread": round(last.spread, 4),
        "consensus_error": round(
            sum(r.consensus_error for r in rounds) / len(rounds), 4
        ),
        "consensus_error_last": round(last.consensus_error, 4),
        "failure_rate": round(total_failures / total_queries, 4) if total_queries else 0.0,
        "total_queries": total_queries,
        "p95_latency_ms": round(percentile(all_latency, 95), 1),
        "p50_latency_ms": round(percentile(all_latency, 50), 1),
        "throughput_qps": round(
            total_queries / max(sum(r.wall_s for r in rounds), 1e-9), 1
        ),
        "copiers": copier_rows,
        "sybil_groups": groups,
        "per_miner": [
            {
                "uid": m.uid,
                "behaviour": m.label,
                "stake": round(m.stake, 2),
                "score": round(last.scores[m.uid], 4),
                "bond": round(last.bonds[m.uid], 4),
                "weight": round(last.weights[m.uid], 4),
                "mean_abs_err": _r(last.behaviour[m.uid]["mean_abs_err"]),
                "answer_corr": _r(last.behaviour[m.uid]["answer_corr"]),
            }
            for m in scenario.miners
        ],
        "series": [
            {
                "round": r.round,
                "honest_weight_share": round(
                    sum(r.weights[m.uid] for m in honest), 4
                ),
                "dishonest_weight_share": round(
                    sum(r.weights[m.uid] for m in dishonest), 4
                ),
                "consensus_error": round(r.consensus_error, 4),
                "mean_score": round(sum(r.scores.values()) / len(r.scores), 4),
                "failures": r.failures,
                "p95_latency_ms": round(r.p95_latency, 1),
            }
            for r in rounds
        ],
    }


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 4)
