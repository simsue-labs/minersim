"""MinerSim test suite: model, transports, validator, scenarios, reports, CLI.

Run with `python3 -m pytest -q` from the repository root.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minersim.axon import HttpTransport, InprocTransport
from minersim.cli import main as cli_main
from minersim.model import AnswerEngine, gini
from minersim.report import check_expectations, verdict
from minersim.runner import compare, run_scenario
from minersim.scenarios import (
    ScenarioError,
    builtin_paths,
    load_scenario,
    parse_scenario,
    resolve,
)
from minersim.validator import PROTOCOLS, Validator

ROOT = Path(__file__).resolve().parents[1]


def builtin(name: str):
    return load_scenario(ROOT / "scenarios" / f"{name}.yaml")


def spec(**over):
    base = {
        "name": "test",
        "seed": 1,
        "rounds": 3,
        "questions_per_round": 8,
        "transport": "inproc",
        "validator": {"protocol": "yuma", "bond_decay": 0.7, "tolerance": 0.2},
        "miners": [
            {"uid": 0, "stake": 400, "quality": 1.0},
            {"uid": 1, "stake": 300, "quality": 1.0},
            {"uid": 2, "stake": 200, "quality": 1.0},
            {"uid": 3, "stake": 100, "quality": 1.0},
        ],
    }
    base.update(over)
    return parse_scenario(base)


# -- metagraph / model -----------------------------------------------------


def test_weights_sum_to_one():
    results, _ = run_scenario(builtin("weight_copying"), 3)
    for r in results:
        assert abs(sum(r.weights.values()) - 1.0) < 1e-9


def test_same_seed_same_scores():
    a, _ = run_scenario(builtin("lazy_miner"), 4)
    b, _ = run_scenario(builtin("lazy_miner"), 4)
    assert a[-1].scores == b[-1].scores


def test_different_seed_changes_scores():
    a, _ = run_scenario(builtin("lazy_miner"), 3)
    b, _ = run_scenario(builtin("lazy_miner").__class__(**{**builtin("lazy_miner").__dict__, "seed": 99}), 3)
    assert a[-1].scores != b[-1].scores


def test_answers_do_not_depend_on_call_order():
    sc = builtin("weight_copying")
    e1, e2 = AnswerEngine(sc), AnswerEngine(sc)
    forward = [e1.answer(uid, 1, 0, 0.53).value for uid in range(8)]
    backward = [e2.answer(uid, 1, 0, 0.53).value for uid in range(7, -1, -1)][::-1]
    assert forward == backward


def test_gini_bounds():
    assert gini([1, 1, 1, 1]) == pytest.approx(0.0, abs=1e-9)
    assert gini([1, 0, 0, 0]) > 0.7


# -- behaviours ------------------------------------------------------------


def test_copier_matches_its_source():
    results, m = run_scenario(builtin("weight_copying"), 6)
    copier = next(c for c in m["copiers"] if c["uid"] == 5)
    assert copier["score_gap"] < 0.02
    assert copier["answer_corr"] > 0.95


def test_copying_is_paid_by_plain_yuma():
    _, m = run_scenario(builtin("weight_copying"), 6)
    assert m["dishonest_weight_share"] > 0.15, "the finding: yuma pays the copier"


def test_error_miner_scores_below_median():
    sc = spec(miners=[
        {"uid": 0, "stake": 300},
        {"uid": 1, "stake": 300},
        {"uid": 2, "stake": 300},
        {"uid": 3, "stake": 300, "error_rate": 1.0},
    ])
    results, _ = run_scenario(sc, 3)
    scores = results[-1].scores
    assert scores[3] == 0.0
    assert scores[0] > 0.5


def test_late_miner_gets_nothing():
    sc = spec(miners=[
        {"uid": 0, "stake": 300},
        {"uid": 1, "stake": 300},
        {"uid": 2, "stake": 300, "latency_ms": 900},
        {"uid": 3, "stake": 300},
    ])
    sc.timeout_ms = 250
    results, _ = run_scenario(sc, 2)
    assert results[-1].scores[2] == 0.0
    assert results[-1].failures == 8


def test_lazy_miner_scores_below_honest():
    results, _ = run_scenario(builtin("lazy_miner"), 4)
    last = results[-1].scores
    assert last[2] < last[0]
    assert last[7] < last[5]


def test_churned_miner_leaves():
    results, _ = run_scenario(builtin("churn"), 5)
    assert results[2].scores[3] > 0
    assert results[4].scores[3] == 0.0


def test_sybil_group_captures_yuma_consensus():
    _, m = run_scenario(builtin("sybil"), 6)
    assert m["consensus_error"] > 0.3
    assert m["honest_weight_share"] > 0.8  # weights look healthy: that is the trap


# -- transports ------------------------------------------------------------


def test_http_values_match_inproc():
    sc = spec(transport="inproc")
    with Validator(sc) as v:
        a = v.run_round(1)
    http_sc = spec(transport="http", base_port=18811, timeout_ms=800)
    with Validator(http_sc) as v:
        b = v.run_round(1)
    assert a.scores == pytest.approx(b.scores, abs=1e-9)


def test_http_transport_sees_dead_axon():
    sc = spec(
        transport="http",
        base_port=18821,
        timeout_ms=200,
        miners=[
            {"uid": 0, "stake": 300, "latency_ms": 10},
            {"uid": 1, "stake": 300, "latency_ms": 900},
        ],
    )
    with HttpTransport(sc) as t:
        ok = t.query(0, 1, 0, 0.5)
        late = t.query(1, 1, 0, 0.5)
    assert ok.ok and ok.value is not None
    assert not late.ok and late.error == "timeout"


def test_inproc_and_http_agree_on_timeouts():
    sc = spec(
        transport="inproc",
        timeout_ms=200,
        miners=[
            {"uid": 0, "stake": 300, "latency_ms": 10},
            {"uid": 1, "stake": 300, "latency_ms": 900},
        ],
    )
    with InprocTransport(sc) as t:
        assert t.query(1, 1, 0, 0.5).error == "timeout"


# -- scenarios / schema ----------------------------------------------------


def test_all_builtin_scenarios_parse():
    paths = builtin_paths()
    assert len(paths) >= 6
    for p in paths:
        sc = load_scenario(p)
        assert sc.miners and sc.name


def test_resolve_by_name():
    assert resolve("sybil").name == "sybil.yaml"


def test_unknown_behavior_rejected():
    with pytest.raises(ScenarioError):
        parse_scenario({"name": "x", "miners": [{"uid": 0, "behavior": "wizard"}]})


def test_unknown_key_rejected():
    with pytest.raises(ScenarioError):
        parse_scenario({"name": "x", "nonsense": 1, "miners": [{"uid": 0}]})


def test_copy_cycle_rejected():
    with pytest.raises(ScenarioError):
        parse_scenario({
            "name": "x",
            "miners": [
                {"uid": 0, "behavior": "copier", "copy_of": 1},
                {"uid": 1, "behavior": "copier", "copy_of": 0},
            ],
        })


def test_sybil_needs_group():
    with pytest.raises(ScenarioError):
        parse_scenario({"name": "x", "miners": [{"uid": 0, "behavior": "sybil"}]})


def test_duplicate_uid_rejected():
    with pytest.raises(ScenarioError):
        parse_scenario({"name": "x", "miners": [{"uid": 0}, {"uid": 0}]})


# -- reports / expectations ------------------------------------------------


def test_report_files_written(tmp_path):
    assert cli_main(["run", str(ROOT / "scenarios" / "weight_copying.yaml"),
                     "--rounds", "2", "--out", str(tmp_path), "--quiet"]) == 0
    data = json.loads((tmp_path / "weight_copying.json").read_text())
    assert data["metrics"]["scenario"] == "weight_copying"
    assert data["checks"] and data["checks"][0]["ok"] is False
    html = (tmp_path / "weight_copying.html").read_text()
    assert "MinerSim report" in html and "<svg" in html
    assert (tmp_path / "weight_copying.md").exists()


def test_expectations_fail_and_strict_exit(tmp_path):
    code = cli_main(["run", "sybil", "--rounds", "2", "--out", str(tmp_path),
                     "--strict", "--quiet"])
    assert code == 1


def test_expectations_pass_when_met():
    _, m = run_scenario(builtin("lazy_miner"), 4)
    checks = check_expectations(m, builtin("lazy_miner").expect)
    assert verdict(checks) == "PASS"


def test_consensus_error_check_flags_sybil():
    _, m = run_scenario(builtin("sybil"), 4)
    checks = check_expectations(m, builtin("sybil").expect)
    assert verdict(checks) == "FAIL"


# -- compare ---------------------------------------------------------------


def test_compare_covers_every_protocol():
    result = compare(builtin("sybil"))
    assert [r["protocol"] for r in result["rows"]] == list(PROTOCOLS)


def test_stake_cap_recovers_consensus_under_sybil():
    result = compare(builtin("sybil"), ["yuma", "stake_capped"])
    yuma, capped = result["rows"]
    assert yuma["consensus_error"] > 0.3
    assert capped["consensus_error"] < 0.1


def test_cli_list_json(capsys):
    assert cli_main(["list", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert any(r.get("name") == "sybil" for r in rows)


# -- init / packaging ------------------------------------------------------


def test_init_writes_a_loadable_scenario(tmp_path):
    from minersim.scenarios import write_template

    path = write_template(tmp_path / "mine", force=False)
    assert path.name == "mine.yaml"
    sc = load_scenario(path)
    assert sc.name == "my_subnet"
    assert sc.expect.min_honest_weight_share == 0.7
    results, _ = run_scenario(sc, 2)
    assert results[-1].weights


def test_init_refuses_to_overwrite(tmp_path):
    from minersim.scenarios import write_template

    write_template(tmp_path / "mine")
    with pytest.raises(ScenarioError):
        write_template(tmp_path / "mine")
    assert write_template(tmp_path / "mine", force=True).exists()


def test_cli_init(tmp_path, capsys):
    assert cli_main(["init", "fresh", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "fresh.yaml").exists()
    assert "minersim run" in capsys.readouterr().out


def test_action_manifest_points_at_the_cli():
    import yaml

    manifest = yaml.safe_load((ROOT / "action.yml").read_text())
    assert manifest["runs"]["using"] == "composite"
    # either a scenario or a mechanism is required, and the guard step enforces it
    assert manifest["inputs"]["scenario"]["required"] is False
    assert manifest["inputs"]["mechanism"]["required"] is False
    steps = json.dumps(manifest["runs"]["steps"])
    assert "set either 'scenario' or 'mechanism'" in steps
    assert "lint" in steps
    text = json.dumps(manifest)
    assert "minersim" in text and "@main" in text


def test_zero_total_stake_is_a_load_error():
    """A scenario where every miner holds no stake is unusable, not a crash."""
    from minersim.scenarios import ScenarioError, parse_scenario

    data = {
        "name": "zero",
        "seed": 1,
        "miners": [{"uid": 0, "stake": 0}, {"uid": 1, "stake": 0}],
    }
    try:
        parse_scenario(data, source="zero.yaml")
    except ScenarioError as exc:
        assert "total stake" in str(exc)
    else:  # pragma: no cover - the assertion below is the test
        raise AssertionError("zero total stake was accepted")


def test_plugin_protocol_runs_the_teams_own_rule():
    """A scenario can name its own consensus function in a file and run it."""
    from pathlib import Path

    from minersim.runner import run_scenario
    from minersim.scenarios import parse_scenario

    plugin = str(Path(__file__).parent / "data" / "plugin_median.py")
    data = {
        "name": "plugin-case",
        "seed": 3,
        "rounds": 2,
        "questions_per_round": 4,
        "validator": {"protocol": "plugin", "plugin": plugin, "tolerance": 0.2},
        "miners": [
            {"uid": 0, "stake": 300, "quality": 1.0},
            {"uid": 1, "stake": 200, "quality": 0.9},
            {"uid": 2, "stake": 100, "quality": 0.8},
        ],
    }
    sc = parse_scenario(data, source="plugin.yaml")
    assert sc.protocol == "plugin" and sc.plugin == plugin
    results, summary = run_scenario(sc)
    assert len(results) == 2
    assert summary["protocol"] == "plugin"
    assert all(0.0 <= c <= 1.0 for c in results[0].consensus)


def test_plugin_protocol_needs_a_path():
    from minersim.scenarios import ScenarioError, parse_scenario

    data = {
        "name": "no-plugin",
        "validator": {"protocol": "plugin"},
        "miners": [{"uid": 0, "stake": 100}],
    }
    try:
        parse_scenario(data, source="no-plugin.yaml")
    except ScenarioError as exc:
        assert "plugin" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a plugin protocol without a path was accepted")


def test_plugin_loader_reports_missing_file_and_missing_function():
    from pathlib import Path

    from minersim.plugins import PluginError, load_consensus

    for path, want in [
        (str(Path(__file__).parent / "data" / "nope.py"), "not found"),
        (str(Path(__file__).parent / "data" / "plugin_without_consensus.py"), "must define consensus"),
    ]:
        try:
            load_consensus(path)
        except PluginError as exc:
            assert want in str(exc)
        else:  # pragma: no cover
            raise AssertionError(f"{path} was accepted")


def test_plugin_consensus_must_return_a_number():
    from minersim.plugins import PluginError, call_consensus

    try:
        call_consensus(lambda stakes, answers: "0.5", {0: 1.0}, {0: 0.5})
    except PluginError as exc:
        assert "must return a number" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a string consensus was accepted")


def test_example_plugin_and_scenario_stay_in_step():
    """The shipped example scenario must keep resolving its own plugin file."""
    from pathlib import Path

    from minersim.scenarios import parse_scenario

    root = Path(__file__).resolve().parent.parent
    sc = parse_scenario({"name": "x", "miners": [{"uid": 0}], "validator": {
        "protocol": "plugin", "plugin": "./examples/median_of_answers.py"}},
        source=str(root / "scenarios" / "own_mechanism.yaml"))
    assert sc.plugin is not None and Path(sc.plugin).name == "median_of_answers.py"
    assert Path(sc.plugin).is_file()


def test_empty_run_is_a_load_error():
    """Zero rounds or zero questions used to be accepted and produced an empty report."""
    from minersim.scenarios import ScenarioError, parse_scenario

    for bad, want in [({"rounds": 0}, "at least one round"),
                      ({"questions_per_round": 0}, "at least one question")]:
        data = {"name": "empty", "miners": [{"uid": 0, "stake": 10}], **bad}
        try:
            parse_scenario(data, source="empty.yaml")
        except ScenarioError as exc:
            assert want in str(exc)
        else:  # pragma: no cover
            raise AssertionError(f"{bad} was accepted")


def test_expectations_are_validated():
    """A typo in expect: used to raise a raw TypeError, and impossible bounds were accepted."""
    from minersim.scenarios import ScenarioError, parse_scenario

    base = {"name": "e", "miners": [{"uid": 0, "stake": 10}]}
    for bad, want in [
        ({"expect": {"max_failure_rte": 0.1}}, "expect"),
        ({"expect": {"max_consensus_error": -1}}, "must not be negative"),
        ({"expect": {"min_honest_weight_share": 1.5}}, "at most 1"),
    ]:
        try:
            parse_scenario({**base, **bad}, source="e.yaml")
        except ScenarioError as exc:
            assert want in str(exc), (want, str(exc))
        else:  # pragma: no cover
            raise AssertionError(f"{bad} was accepted")


def test_transport_and_timing_are_validated():
    """An unknown transport, a non-positive timeout or an impossible port are load errors."""
    from minersim.scenarios import ScenarioError, parse_scenario

    base = {"name": "t", "miners": [{"uid": 0, "stake": 10}]}
    for bad, want in [
        ({"transport": "carrier-pigeon"}, "transport must be"),
        ({"timeout_ms": 0}, "timeout_ms must be greater"),
        ({"timeout_ms": -5}, "timeout_ms must be greater"),
        ({"base_port": 70000}, "base_port must be between"),
        ({"base_port": 80}, "base_port must be between"),
    ]:
        try:
            parse_scenario({**base, **bad}, source="t.yaml")
        except ScenarioError as exc:
            assert want in str(exc), (want, str(exc))
        else:  # pragma: no cover
            raise AssertionError(f"{bad} was accepted")


# --- lint: property checks for a team's own consensus function -------------------

LINT_MEDIAN = """
def consensus(stakes, answers):
    xs = sorted(answers.values())
    if not xs:
        return 0.5
    mid = len(xs) // 2
    return xs[mid] if len(xs) % 2 else (xs[mid - 1] + xs[mid]) / 2
"""

LINT_RANDOM = """
import random

def consensus(stakes, answers):
    return 0.4 + random.random() * 0.01
"""

LINT_ORDER = """
def consensus(stakes, answers):
    first = list(answers)[0]
    return answers[first]
"""

LINT_NAN_ON_SILENCE = """
def consensus(stakes, answers):
    if not answers:
        return float("nan")
    return sum(answers.values()) / len(answers)
"""


def _write_plugin(tmp_path, source, name="mech.py"):
    p = tmp_path / name
    p.write_text(source)
    return p


def test_lint_passes_a_sane_mechanism(tmp_path):
    from minersim.lint import failed, lint_consensus
    from minersim.plugins import load_consensus

    checks = lint_consensus(load_consensus(_write_plugin(tmp_path, LINT_MEDIAN)))
    assert all(c.ok for c in checks), [(c.name, c.detail) for c in checks]
    assert failed(checks) == []


def test_lint_flags_a_nondeterministic_mechanism(tmp_path):
    from minersim.lint import lint_consensus
    from minersim.plugins import load_consensus

    checks = {c.name: c for c in lint_consensus(load_consensus(_write_plugin(tmp_path, LINT_RANDOM)))}
    assert checks["deterministic"].hard and not checks["deterministic"].ok
    assert "then" in checks["deterministic"].detail


def test_lint_flags_uid_order_dependence_as_a_note(tmp_path):
    from minersim.lint import lint_consensus
    from minersim.plugins import load_consensus

    checks = {c.name: c for c in lint_consensus(load_consensus(_write_plugin(tmp_path, LINT_ORDER)))}
    assert not checks["labels"].ok
    # a mechanism that reads only the first responder is odd, not undefined: no hard failure
    assert all(c.ok for c in checks.values() if c.hard)


def test_lint_fails_a_mechanism_that_returns_nan_on_silence(tmp_path):
    from minersim.lint import lint_consensus
    from minersim.plugins import load_consensus

    checks = {c.name: c for c in lint_consensus(load_consensus(_write_plugin(tmp_path, LINT_NAN_ON_SILENCE)))}
    assert not checks["silence"].ok and checks["silence"].hard


def test_lint_cli_exit_codes_and_json(tmp_path, capsys):
    import json

    from minersim.cli import main

    good = _write_plugin(tmp_path, LINT_MEDIAN, "good.py")
    bad = _write_plugin(tmp_path, LINT_RANDOM, "bad.py")
    assert main(["lint", str(good)]) == 0
    good_out = capsys.readouterr().out
    assert "PASS" in good_out and "FAIL" not in good_out
    assert main(["lint", str(bad)]) == 1
    assert "FAIL" in capsys.readouterr().out
    assert main(["lint", str(bad), "--json"]) == 1
    rows = json.loads(capsys.readouterr().out)
    assert any(r["name"] == "deterministic" and not r["ok"] for r in rows)
    assert main(["lint", str(tmp_path / "missing.py")]) == 2


def test_compare_json_is_machine_readable(tmp_path, capsys):
    """`compare --json` is what a CI job reads: one object, one row per mechanism."""
    import json

    from minersim.cli import main

    assert main(["compare", "sybil", "--protocols", "yuma,stake_capped", "--out", str(tmp_path)]) == 0
    table = capsys.readouterr().out
    assert "stake_capped" in table
    assert main([
        "compare", "sybil", "--protocols", "yuma,stake_capped", "--out", str(tmp_path), "--json",
    ]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["scenario"] == "sybil"
    assert [row["protocol"] for row in data["rows"]] == ["yuma", "stake_capped"]
    assert 0.0 <= data["rows"][0]["consensus_error"] <= 1.0
