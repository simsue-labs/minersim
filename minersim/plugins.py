"""Load a subnet team's own consensus rule from a Python file.

A team that wants to test *their* mechanism, not one of the four built in, writes
one function in a file and points a scenario at it:

    # my_mechanism.py
    def consensus(stakes: dict[int, float], answers: dict[int, float]) -> float:
        ...

The scenario names it with:

    validator:
      protocol: plugin
      plugin: ./my_mechanism.py

Only answers that arrived are passed in (`answers` has no `None`); `stakes` is every
miner's stake, including miners that did not answer, so a mechanism can reason about
silence. The return value must be a finite number in the same units as the answers.
"""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from typing import Callable

ConsensusFn = Callable[[dict[int, float], dict[int, float]], float]

_cache: dict[str, ConsensusFn] = {}


class PluginError(ValueError):
    """A plugin file is missing, cannot be imported, or does not expose consensus()."""


def load_consensus(path: str | Path) -> ConsensusFn:
    p = Path(path).expanduser()
    if not p.is_file():
        raise PluginError(f"plugin file not found: {p}")
    key = str(p.resolve())
    if key in _cache:
        return _cache[key]

    spec = importlib.util.spec_from_file_location(f"minersim_plugin_{p.stem}", p)
    if spec is None or spec.loader is None:
        raise PluginError(f"cannot load plugin: {p}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # a broken plugin is a scenario error, not a crash
        raise PluginError(f"plugin {p} failed to import: {exc}") from exc

    fn = getattr(module, "consensus", None)
    if not callable(fn):
        raise PluginError(f"plugin {p} must define consensus(stakes, answers)")
    _cache[key] = fn
    return fn


def call_consensus(fn: ConsensusFn, stakes: dict[int, float], answers: dict[int, float]) -> float:
    value = fn(stakes, answers)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PluginError(f"consensus() must return a number, got {type(value).__name__}")
    value = float(value)
    if not math.isfinite(value):
        raise PluginError(f"consensus() returned a non-finite value: {value}")
    return value
