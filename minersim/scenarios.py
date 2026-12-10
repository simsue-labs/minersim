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
        {"protocol", "alpha", "bond_decay", "tolerance", "stake_cap_factor"},
        f"{source}.validator",
    )
    protocol = validator.get("protocol", data.get("protocol", "yuma"))
    if protocol not in PROTOCOLS:
        raise ScenarioError(f"{source}: protocol {protocol!r} not in {PROTOCOLS}")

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

    expect = Expectations(**(data.get("expect") or {}))

    try:
        return Scenario(
            name=str(data.get("name") or Path(source).stem),
            description=str(data.get("description", "")),
            seed=int(data.get("seed", 7)),
            rounds=int(data.get("rounds", 6)),
            questions_per_round=int(data.get("questions_per_round", 16)),
            miners=miners,
            protocol=protocol,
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
