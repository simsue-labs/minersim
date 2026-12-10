"""Scenario loading: YAML/JSON -> Scenario, with validation and expectations."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .model import Expectations, Miner, Scenario
from .validator import PROTOCOLS

SCENARIO_DIR = Path(__file__).resolve().parent.parent / "scenarios"

SCENARIO_KEYS = {
    "name",
    "description",
    "seed",
    "rounds",
    "questions_per_round",
    "transport",
    "timeout_ms",
    "base_port",
    "validator",
    "expect",
    "plugin",
    "miners",
}
MINER_KEYS = {
    "uid",
    "stake",
    "behavior",
    "quality",
    "latency_ms",
    "error_rate",
    "copy_of",
    "sybil_group",
    "bias",
    "fixed_value",
    "leave_after",
    "honest",
}


class ScenarioError(ValueError):
    pass


def _yaml_load(text: str) -> Any:
    try:
        import yaml  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise ScenarioError(
            "PyYAML is required for .yaml scenarios: pip install pyyaml "
            "(or use a .json scenario)"
        ) from exc
    return yaml.safe_load(text)


def _unknown(data: dict, allowed: set[str], where: str) -> None:
    extra = set(data) - allowed
    if extra:
        raise ScenarioError(f"{where}: unknown key(s) {sorted(extra)}")


def parse_scenario(data: dict, source: str = "<dict>") -> Scenario:
    if not isinstance(data, dict):
        raise ScenarioError(f"{source}: scenario must be a mapping")
    _unknown(data, SCENARIO_KEYS, source)

    validator = data.get("validator") or {}
    _unknown(
        validator,
        {"protocol", "alpha", "bond_decay", "tolerance", "stake_cap_factor", "plugin"},
        f"{source}.validator",
    )
    protocol = validator.get("protocol", data.get("protocol", "yuma"))
    if protocol != "plugin" and protocol not in PROTOCOLS:
        raise ScenarioError(f"{source}: protocol {protocol!r} not in {PROTOCOLS + ('plugin',)}")
    plugin = validator.get("plugin", data.get("plugin"))
    if protocol == "plugin" and not plugin:
        raise ScenarioError(f"{source}: protocol 'plugin' needs a 'plugin:' path")
    if plugin:
        # A relative plugin path is read next to the scenario file first, so a
        # scenario and its mechanism can live together; only then from the
        # working directory, which is what a reviewer typing the command has.
        p = Path(str(plugin)).expanduser()
        if not p.is_absolute():
            beside = Path(source).expanduser().parent / p
            if beside.is_file():
                plugin = str(beside)

    miners_raw = data.get("miners")
    if not miners_raw:
        raise ScenarioError(f"{source}: 'miners' is required")
    if isinstance(miners_raw, dict):  # allow {"0": {...}} shorthand
        miners_raw = [{"uid": int(k), **(v or {})} for k, v in miners_raw.items()]
    miners: list[Miner] = []
    for i, raw in enumerate(miners_raw):
        where = f"{source}.miners[{i}]"
        _unknown(raw, MINER_KEYS, where)
        if "uid" not in raw:
            raise ScenarioError(f"{where}: uid is required")
        miners.append(
            Miner(
                uid=int(raw["uid"]),
                stake=float(raw.get("stake", 100.0)),
                behavior=str(raw.get("behavior", "honest")),
                quality=float(raw.get("quality", 1.0)),
                latency_ms=float(raw.get("latency_ms", 5.0)),
                error_rate=float(raw.get("error_rate", 0.0)),
                copy_of=int(raw["copy_of"]) if raw.get("copy_of") is not None else None,
                sybil_group=raw.get("sybil_group"),
                bias=float(raw.get("bias", 0.0)),
                fixed_value=(
                    float(raw["fixed_value"]) if raw.get("fixed_value") is not None else None
                ),
                leave_after=(
                    int(raw["leave_after"]) if raw.get("leave_after") is not None else None
                ),
                honest=raw.get("honest"),
            )
        )

    # Every weighted protocol divides by the total stake, so a scenario whose
    # miners all hold zero stake used to reach the validator and die with a
    # ZeroDivisionError traceback instead of a load-time message.
    if sum(m.stake for m in miners) <= 0:
        raise ScenarioError(f"{source}: total stake must be greater than zero")

    try:
        expect = Expectations(**(data.get("expect") or {}))
    except TypeError as exc:
        raise ScenarioError(f"{source}.expect: {exc}") from exc
    for name, value in expect.as_dict().items():
        if value < 0:
            raise ScenarioError(f"{source}.expect: {name} must not be negative")
        if name != "max_latency_p95_ms" and value > 1:
            raise ScenarioError(f"{source}.expect: {name} must be at most 1")

    try:
        return Scenario(
            name=str(data.get("name") or Path(source).stem),
            description=str(data.get("description", "")),
            seed=int(data.get("seed", 7)),
            rounds=int(data.get("rounds", 6)),
            questions_per_round=int(data.get("questions_per_round", 16)),
            miners=miners,
            protocol=protocol,
            plugin=str(plugin) if plugin else None,
            transport=str(data.get("transport", "inproc")),
            timeout_ms=float(data.get("timeout_ms", 250.0)),
            alpha=float(validator.get("alpha", 1.0)),
            bond_decay=float(validator.get("bond_decay", 0.7)),
            tolerance=float(validator.get("tolerance", 0.2)),
            stake_cap_factor=float(validator.get("stake_cap_factor", 1.0)),
            base_port=int(data.get("base_port", 18100)),
            expect=expect,
        )
    except ScenarioError:
        raise
    except ValueError as exc:
        raise ScenarioError(f"{source}: {exc}") from exc


def load_scenario(path: str | Path) -> Scenario:
    p = Path(path)
    text = p.read_text()
    data = json.loads(text) if p.suffix == ".json" else _yaml_load(text)
    return parse_scenario(data, source=str(p))


def builtin_paths() -> list[Path]:
    if not SCENARIO_DIR.exists():
        return []
    return sorted(p for p in SCENARIO_DIR.iterdir() if p.suffix in {".yaml", ".yml", ".json"})


def builtin_scenarios() -> list[Scenario]:
    return [load_scenario(p) for p in builtin_paths()]


def resolve(name: str) -> Path:
    """Accept a path, a builtin name, or a name with any scenario suffix."""
    p = Path(name)
    if p.exists():
        return p
    for suffix in ("", ".yaml", ".yml", ".json"):
        candidate = SCENARIO_DIR / f"{name}{suffix}"
        if candidate.exists():
            return candidate
    available = ", ".join(x.stem for x in builtin_paths())
    raise ScenarioError(f"scenario {name!r} not found (builtin: {available})")


TEMPLATE = """# A MinerSim scenario. `minersim run <this file>` and read the report.
name: my_subnet
description: >
  Replace the miners below with your subnet's real stake distribution and the
  attack you want to survive. Run it, read the failing bound, then fix the
  mechanism or the scenario — the seed keeps both runs comparable.
seed: 7
rounds: 6
questions_per_round: 16
transport: inproc          # or http for real sockets and timeouts
timeout_ms: 250
validator:
  protocol: yuma           # yuma | trimmed | stake_capped | equal
  bond_decay: 0.7
  tolerance: 0.2           # |error| at which an answer scores 0
expect:
  min_honest_weight_share: 0.7
  max_dishonest_weight_share: 0.25
  max_failure_rate: 0.1
miners:
  - {uid: 0, stake: 400, quality: 1.0}
  - {uid: 1, stake: 300, quality: 1.0}
  - {uid: 2, stake: 200, quality: 0.9}
  - {uid: 3, stake: 120, behavior: lazy}
  - {uid: 4, stake: 100, behavior: copier, copy_of: 0}
"""


def write_template(path: str | Path, force: bool = False) -> Path:
    """Write a commented starter scenario; never overwrite silently."""
    target = Path(path)
    if target.suffix not in {".yaml", ".yml", ".json"}:
        target = target.with_suffix(".yaml")
    if target.exists() and not force:
        raise ScenarioError(f"{target} already exists (pass --force to overwrite)")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TEMPLATE)
    return target
