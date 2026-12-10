"""Orchestration: run a scenario, check expectations, write reports, compare protocols."""

from __future__ import annotations

import dataclasses
import time
from pathlib import Path

from .model import Scenario
from .report import build_report, check_expectations, verdict
from .validator import PROTOCOLS, Validator, summarise


def run_scenario(scenario: Scenario, rounds: int | None = None) -> tuple[list, dict]:
    rounds = rounds or scenario.rounds
    with Validator(scenario) as validator:
        results = [validator.run_round(i) for i in range(1, rounds + 1)]
    summary = summarise(scenario, results)
    return results, summary


def run_and_report(scenario: Scenario, rounds: int | None, out: Path) -> dict:
    results, summary = run_scenario(scenario, rounds)
    checks = check_expectations(summary, scenario.expect)
    report = build_report(scenario, summary, checks, out)
    report["results"] = results  # caller may need per-round detail
    return report


def compare(scenario: Scenario, protocols: list[str] | None = None, out: Path | None = None) -> dict:
    """Run the same scenario under several mechanisms and diff the outcomes."""
    protocols = protocols or [scenario.protocol] + [p for p in PROTOCOLS if p != scenario.protocol]
    rows = []
    for protocol in protocols:
        if protocol not in PROTOCOLS:
            raise ValueError(f"unknown protocol {protocol!r}")
        variant = dataclasses.replace(scenario, protocol=protocol, transport="inproc")
        started = time.perf_counter()
        _, summary = run_scenario(variant)
        rows.append(
            {
                "protocol": protocol,
                "honest_weight_share": summary["honest_weight_share"],
                "dishonest_weight_share": summary["dishonest_weight_share"],
                "consensus_error": summary["consensus_error"],
                "top_weight_share": summary["top_weight_share"],
                "weight_gini": summary["weight_gini"],
                "copier_gap": max((c["score_gap"] for c in summary["copiers"]), default=None),
                "wall_s": round(time.perf_counter() - started, 3),
            }
        )
    result = {"scenario": scenario.name, "seed": scenario.seed, "rows": rows}
    if out is not None:
        from .report import compare_html, write_json

        out.mkdir(parents=True, exist_ok=True)
        write_json(result, out / f"{scenario.name}-compare.json")
        (out / f"{scenario.name}-compare.html").write_text(compare_html(result))
    return result
