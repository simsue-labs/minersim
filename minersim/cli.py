"""Command line: run · list · compare · serve · validate."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import time
from pathlib import Path

from .axon import AxonFarm
from .chain import (
    DEFAULT_RPC,
    ChainClient,
    ChainError,
    capture_to_scenario,
    write_scenario,
)
from .lint import failed, lint_consensus
from .plugins import PluginError, load_consensus
from .report import build_report, check_expectations, verdict
from .runner import compare, run_and_report
from .scenarios import (
    ScenarioError,
    builtin_paths,
    builtin_scenarios,
    load_scenario,
    resolve,
    write_template,
)
from .validator import PROTOCOLS


def _add_run_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("scenario", help="path or builtin name (e.g. sybil)")
    p.add_argument("--rounds", type=int, default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--transport", choices=["inproc", "http"], default=None)
    p.add_argument("--protocol", choices=PROTOCOLS, default=None)
    p.add_argument("--out", default="reports")
    p.add_argument("--strict", action="store_true", help="exit 1 when an expectation fails")
    p.add_argument("--quiet", action="store_true")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="minersim",
        description="Reproducible local stress tests for Bittensor-style subnets.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="run one scenario and write a report")
    _add_run_args(p_run)
    p_run.add_argument("--json", action="store_true", help="print the summary JSON only")

    p_list = sub.add_parser("list", help="list builtin scenarios")
    p_list.add_argument("--json", action="store_true")

    p_cmp = sub.add_parser("compare", help="run one scenario under several mechanisms")
    p_cmp.add_argument("scenario")
    p_cmp.add_argument("--protocols", default=None, help="comma separated, default: all")
    p_cmp.add_argument("--out", default="reports")
    p_cmp.add_argument("--json", action="store_true", help="print the comparison as JSON")

    p_serve = sub.add_parser("serve", help="serve the scenario's mock axons over HTTP")
    p_serve.add_argument("scenario")
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--seconds", type=float, default=None, help="stop after N seconds")

    p_val = sub.add_parser("validate", help="parse a scenario and print its normalised form")
    p_val.add_argument("scenario")

    p_init = sub.add_parser("init", help="write a starter scenario you can edit")
    p_init.add_argument("name", nargs="?", default="my_subnet")
    p_init.add_argument("--out", default="scenarios")
    p_init.add_argument("--force", action="store_true")

    p_cap = sub.add_parser(
        "capture", help="read a live subnet's metagraph and write a scenario from it"
    )
    p_cap.add_argument("netuid", type=int, help="subnet id, e.g. 1")
    p_cap.add_argument("--rpc", default=DEFAULT_RPC, help=f"subtensor RPC (default {DEFAULT_RPC})")
    p_cap.add_argument("--out", default=None, help="scenario path (default scenarios/live_netuid<N>.yaml)")
    p_cap.add_argument("--top", type=int, default=None, help="keep only the N largest stakes")
    p_cap.add_argument("--active-only", action="store_true", help="keep only neurons active this epoch")
    p_cap.add_argument("--validators-only", action="store_true", help="keep only validator permits")
    p_cap.add_argument("--protocol", choices=PROTOCOLS, default="yuma")
    p_cap.add_argument("--seed", type=int, default=7)
    p_cap.add_argument("--rounds", type=int, default=6)
    p_cap.add_argument("--force", action="store_true", help="overwrite an existing scenario")
    p_cap.add_argument("--json", action="store_true", help="print the capture summary as JSON only")

    p_lint = sub.add_parser(
        "lint", help="check a mechanism file against consensus properties"
    )
    p_lint.add_argument("plugin", help="file that defines consensus(stakes, answers)")
    p_lint.add_argument("--seed", type=int, default=0)
    p_lint.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    try:
        if args.command == "list":
            return _cmd_list(args)
        if args.command == "validate":
            sc = load_scenario(resolve(args.scenario))
            print(json.dumps(dataclasses.asdict(sc), indent=2, default=str))
            return 0
        if args.command == "compare":
            return _cmd_compare(args)
        if args.command == "serve":
            return _cmd_serve(args)
        if args.command == "init":
            path = write_template(Path(args.out) / args.name, force=args.force)
            print(f"wrote {path}")
            print(f"next: minersim run {path}")
            return 0
        if args.command == "lint":
            return _cmd_lint(args)
        if args.command == "capture":
            return _cmd_capture(args)
        return _cmd_run(args)
    except ChainError as exc:
        print(f"minersim: cannot read the chain: {exc}", file=sys.stderr)
        return 3
    except ScenarioError as exc:
        print(f"minersim: {exc}", file=sys.stderr)
        return 2


def _cmd_lint(args) -> int:
    try:
        fn = load_consensus(args.plugin)
    except PluginError as exc:
        print(f"minersim: {exc}", file=sys.stderr)
        return 2
    checks = lint_consensus(fn, seed=args.seed)
    bad = failed(checks)
    if args.json:
        print(json.dumps([dataclasses.asdict(c) | {"hard": c.hard} for c in checks], indent=2))
        return 1 if bad else 0
    width = max(len(c.name) for c in checks)
    for c in checks:
        mark = "PASS" if c.ok else ("FAIL" if c.hard else "note")
        print(f"{c.name:{width}}  {mark:4}  {c.detail}")
    hard_bad = [c for c in bad if c.hard]
    if hard_bad:
        print(
            f"minersim: {len(hard_bad)} hard check(s) failed: "
            + ", ".join(c.name for c in hard_bad)
        )
    elif bad:
        print(f"minersim: {len(bad)} advisory note(s); no hard failure")
    return 1 if hard_bad else 0


def _cmd_capture(args) -> int:
    client = ChainClient(args.rpc)
    capture = client.capture(args.netuid)
    scenario = capture_to_scenario(
        capture,
        top=args.top,
        active_only=args.active_only,
        validators_only=args.validators_only,
        protocol=args.protocol,
        seed=args.seed,
        rounds=args.rounds,
    )
    out = args.out or str(Path("scenarios") / f"live_netuid{args.netuid}.yaml")
    path = write_scenario(scenario, out, force=args.force)
    summary = capture.summary() | {"scenario": str(path), "miners": len(scenario["miners"])}
    if args.json:
        print(json.dumps(summary, indent=2))
        return 0
    print(f"MinerSim · live capture · subnet {summary['netuid']} · {summary['chain'] or '?'}")
    print(f"  block {summary['block']} · tempo {summary['tempo']} · "
          f"{summary['neurons']} hotkeys · {summary['validators']} validator permits · "
          f"{summary['active']} active")
    print(f"  total stake {summary['total_stake_alpha']:,.0f} alpha · "
          f"largest share {summary['top_stake_share']:.1%}")
    print(f"  scenario {path} ({summary['miners']} miners)")
    print(f"next: minersim run {path}")
    return 0


def _cmd_list(args) -> int:
    rows = []
    for path in builtin_paths():
        try:
            sc = load_scenario(path)
        except Exception as exc:  # keep listing even with one broken file
            rows.append({"file": path.name, "error": str(exc)})
            continue
        rows.append(
            {
                "file": path.name,
                "name": sc.name,
                "miners": len(sc.miners),
                "protocol": sc.protocol,
                "transport": sc.transport,
                "description": sc.description,
            }
        )
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{'scenario':22} {'miners':>6} {'protocol':14} {'transport':9} description")
    for r in rows:
        if "error" in r:
            print(f"{r['file']:22} ERROR {r['error']}")
        else:
            print(
                f"{r['name']:22} {r['miners']:>6} {r['protocol']:14} {r['transport']:9} "
                f"{r['description'][:60]}"
            )
    return 0


def _prepare(args):
    sc = load_scenario(resolve(args.scenario))
    overrides = {}
    if args.rounds:
        overrides["rounds"] = args.rounds
    if args.seed is not None:
        overrides["seed"] = args.seed
    if args.transport:
        overrides["transport"] = args.transport
    if args.protocol:
        overrides["protocol"] = args.protocol
    return dataclasses.replace(sc, **overrides) if overrides else sc


def _cmd_run(args) -> int:
    sc = _prepare(args)
    out = Path(args.out)
    report = run_and_report(sc, None, out)
    m = report["metrics"]
    checks = report["checks"]
    v = verdict(checks)

    if args.json:
        print(json.dumps({"verdict": v, "checks": checks, "metrics": m}, indent=2))
    elif not args.quiet:
        print(f"MinerSim · {m['scenario']} · {m['protocol']} · {m['transport']}")
        print(f"  rounds {m['rounds']} × {m['questions_per_round']} queries × {m['miners']} miners")
        print(f"  honest weight {m['honest_weight_share']:.1%} | dishonest {m['dishonest_weight_share']:.1%} "
              f"| consensus err {m['consensus_error']:.3f} | fail {m['failure_rate']:.1%} | "
              f"p95 {m['p95_latency_ms']:.0f} ms | {m['throughput_qps']:.0f} q/s")
        for c in checks:
            print(f"  [{'PASS' if c['ok'] else 'FAIL'}] {c['check']} {c['actual']} (bound {c['bound']})")
        print(f"  verdict {v}")
        print(f"  report {out / (m['scenario'] + '.html')}")

    if args.strict and v == "FAIL":
        return 1
    return 0


def _cmd_compare(args) -> int:
    sc = load_scenario(resolve(args.scenario))
    protocols = [p.strip() for p in args.protocols.split(",")] if args.protocols else None
    result = compare(sc, protocols, Path(args.out))
    if getattr(args, "json", False):
        print(json.dumps(result, indent=2))
        return 0
    header = f"{'protocol':14} {'honest':>7} {'dishonest':>10} {'cons.err':>9} {'top':>7} {'gini':>6} {'copier gap':>11}"
    print(f"MinerSim compare · {result['scenario']} · seed {result['seed']}")
    print(header)
    print("-" * len(header))
    for r in result["rows"]:
        gap = "–" if r["copier_gap"] is None else f"{r['copier_gap']:+.4f}"
        print(
            f"{r['protocol']:14} {r['honest_weight_share']:>7.1%} {r['dishonest_weight_share']:>10.1%} "
            f"{r['consensus_error']:>9.3f} {r['top_weight_share']:>7.1%} {r['weight_gini']:>6.3f} {gap:>11}"
        )
    print(f"report {Path(args.out) / (result['scenario'] + '-compare.html')}")
    return 0


def _cmd_serve(args) -> int:
    sc = load_scenario(resolve(args.scenario))
    if args.port:
        sc = dataclasses.replace(sc, base_port=args.port)
    farm = AxonFarm(sc).start()
    print(f"mock axons for {sc.name}: {len(sc.miners)} miners")
    for m in sc.miners:
        print(f"  uid {m.uid:>3} {m.label:<14} http://127.0.0.1:{farm.ports[m.uid]}/query")
    print("Ctrl-C to stop.")
    started = time.time()
    try:
        while True:
            time.sleep(0.2)
            if args.seconds and time.time() - started >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        farm.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
