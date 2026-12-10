"""Reports: machine JSON, human HTML (single file, no JS) and a Markdown summary."""

from __future__ import annotations

import html
import json
from datetime import datetime, timezone
from pathlib import Path

from .model import Expectations

GREEN = "#5ee7a8"
AMBER = "#f2b45c"
RED = "#f87171"
MUTED = "#8b98a8"


def check_expectations(m: dict, expect: Expectations) -> list[dict]:
    """Compare measured metrics with the bounds the scenario declares."""
    checks: list[dict] = []

    def add(name: str, actual: float, bound: float, ok: bool) -> None:
        checks.append({"check": name, "actual": round(actual, 4), "bound": bound, "ok": bool(ok)})

    if expect.min_honest_weight_share is not None:
        a = m["honest_weight_share"]
        add("honest weight share >=", a, expect.min_honest_weight_share, a >= expect.min_honest_weight_share)
    if expect.max_dishonest_weight_share is not None:
        a = m["dishonest_weight_share"]
        add("dishonest weight share <=", a, expect.max_dishonest_weight_share, a <= expect.max_dishonest_weight_share)
    if expect.max_copier_advantage is not None:
        a = max((c["score_gap"] for c in m["copiers"]), default=0.0)
        add("copier score gap <=", a, expect.max_copier_advantage, a <= expect.max_copier_advantage)
    if expect.max_failure_rate is not None:
        a = m["failure_rate"]
        add("failure rate <=", a, expect.max_failure_rate, a <= expect.max_failure_rate)
    if expect.max_consensus_error is not None:
        a = m["consensus_error"]
        add("consensus error <=", a, expect.max_consensus_error, a <= expect.max_consensus_error)
    if expect.max_top_share is not None:
        a = m["top_weight_share"]
        add("top weight share <=", a, expect.max_top_share, a <= expect.max_top_share)
    if expect.max_latency_p95_ms is not None:
        a = m["p95_latency_ms"]
        add("p95 latency (ms) <=", a, expect.max_latency_p95_ms, a <= expect.max_latency_p95_ms)
    return checks


def verdict(checks: list[dict]) -> str:
    if not checks:
        return "NO EXPECTATIONS"
    return "PASS" if all(c["ok"] for c in checks) else "FAIL"


def write_json(report: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2) + "\n")
    return path


def _svg_width_share(share: float, width: int = 520) -> float:
    return max(1.0, min(1.0, share) * width)


def weight_bars(m: dict, width: int = 520) -> str:
    """One horizontal bar per miner, coloured by whether it is honest."""
    rows = sorted(m["per_miner"], key=lambda r: r["weight"], reverse=True)
    out = []
    top = max((r["weight"] for r in rows), default=1.0) or 1.0
    for r in rows:
        dishonest = r["behaviour"] not in {
            "honest",
            "slow",
            "flaky",
            "churn",
        }
        color = RED if dishonest else GREEN
        w = max(2.0, r["weight"] / top * (width - 90))
        label = f"uid {r['uid']} · {r['behaviour']}"
        out.append(
            f'<g transform="translate(0,{len(out) * 26})">'
            f'<text x="0" y="14" fill="{MUTED}" font-size="12" font-family="ui-monospace,monospace">{html.escape(label)}</text>'
            f'<rect x="170" y="2" width="{w:.1f}" height="16" rx="3" fill="{color}" opacity="0.9"/>'
            f'<text x="{176 + w:.1f}" y="15" fill="#e6edf3" font-size="12" font-family="ui-monospace,monospace">{r["weight"]:.3f}</text>'
            f"</g>"
        )
    return f'<svg viewBox="0 0 640 {len(out) * 26 + 6}" width="100%" role="img">{"".join(out)}</svg>'


def line_chart(series: list[dict], keys: list[tuple[str, str]], width: int = 640, height: int = 180) -> str:
    """Small multi-line chart. keys: [(series_key, colour)]."""
    if not series:
        return ""
    n = max(len(series) - 1, 1)
    pad_l, pad_b, pad_t = 34, 24, 10
    plot_w, plot_h = width - pad_l - 10, height - pad_b - pad_t
    parts = [
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#263243"/>',
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" stroke="#263243"/>',
        f'<text x="2" y="{pad_t + 10}" fill="{MUTED}" font-size="10">1.0</text>',
        f'<text x="2" y="{pad_t + plot_h}" fill="{MUTED}" font-size="10">0</text>',
    ]
    for key, color in keys:
        pts = []
        for i, row in enumerate(series):
            x = pad_l + (i / n) * plot_w
            y = pad_t + plot_h - min(1.0, max(0.0, float(row.get(key, 0)))) * plot_h
            pts.append(f"{x:.1f},{y:.1f}")
        parts.append(
            f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>'
        )
        for i, row in enumerate(series):
            x = pad_l + (i / n) * plot_w
            y = pad_t + plot_h - min(1.0, max(0.0, float(row.get(key, 0)))) * plot_h
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{color}"/>')
    for i, row in enumerate(series):
        x = pad_l + (i / n) * plot_w
        parts.append(
            f'<text x="{x:.1f}" y="{height - 6}" fill="{MUTED}" font-size="10" text-anchor="middle">{row["round"]}</text>'
        )
    return f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">{"".join(parts)}</svg>'


def _kpi(label: str, value: str, hint: str = "", color: str = "#e6edf3") -> str:
    return (
        f'<div class="kpi"><div class="kpi-v" style="color:{color}">{value}</div>'
        f'<div class="kpi-l">{html.escape(label)}</div>'
        f'<div class="kpi-h">{html.escape(hint)}</div></div>'
    )


def to_html(report: dict) -> str:
    m = report["metrics"]
    checks = report["checks"]
    v = verdict(checks)
    vcolor = GREEN if v == "PASS" else (AMBER if v == "NO EXPECTATIONS" else RED)

    check_rows = "".join(
        f'<tr><td>{html.escape(c["check"])}</td><td class="mono">{c["actual"]}</td>'
        f'<td class="mono">{c["bound"]}</td>'
        f'<td style="color:{GREEN if c["ok"] else RED}">{"PASS" if c["ok"] else "FAIL"}</td></tr>'
        for c in checks
    ) or '<tr><td colspan="4" class="muted">this scenario declares no expectations</td></tr>'

    miner_rows = "".join(
        f'<tr><td class="mono">{r["uid"]}</td><td>{html.escape(r["behaviour"])}</td>'
        f'<td class="mono">{r["stake"]}</td><td class="mono">{r["score"]}</td>'
        f'<td class="mono">{r["bond"]}</td><td class="mono">{r["weight"]}</td>'
        f'<td class="mono">{r["answer_corr"] if r["answer_corr"] is not None else "–"}</td></tr>'
        for r in sorted(m["per_miner"], key=lambda x: x["weight"], reverse=True)
    )

    copier_rows = "".join(
        f'<tr><td class="mono">{c["uid"]}</td><td class="mono">{c["copies"]}</td>'
        f'<td class="mono">{c["score"]}</td><td class="mono">{c["source_score"]}</td>'
        f'<td class="mono" style="color:{AMBER if c["score_gap"] > -0.02 else MUTED}">{c["score_gap"]:+.4f}</td>'
        f'<td class="mono">{c["weight"]:.4f}</td><td class="mono">{c["source_weight"]:.4f}</td>'
        f'<td class="mono">{c["answer_corr"] if c["answer_corr"] is not None else "–"}</td></tr>'
        for c in m["copiers"]
    ) or '<tr><td colspan="7" class="muted">no copiers in this scenario</td></tr>'

    group_rows = "".join(
        f'<tr><td>{html.escape(name)}</td><td class="mono">{len(g["uids"])}</td>'
        f'<td class="mono">{g["stake_share"]}</td><td class="mono">{g["weight_share"]}</td></tr>'
        for name, g in m["sybil_groups"].items()
    ) or '<tr><td colspan="4" class="muted">no sybil group in this scenario</td></tr>'

    series = m["series"]
    chart_share = line_chart(
        series, [("honest_weight_share", GREEN), ("dishonest_weight_share", RED)]
    )
    chart_error = line_chart(series, [("consensus_error", AMBER)])

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MinerSim — {html.escape(m["scenario"])}</title>
<style>
:root{{--bg:#0b0f14;--panel:#121923;--line:#1e2832;--fg:#e6edf3;--muted:{MUTED}}}
*{{box-sizing:border-box}}
body{{margin:0;padding:40px 28px 64px;background:var(--bg);color:var(--fg);
 font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}}
.wrap{{max-width:980px;margin:0 auto}}
h1{{font-size:28px;margin:0 0 2px;letter-spacing:-.02em}}
h2{{font-size:16px;margin:34px 0 10px;color:{GREEN};font-weight:600;letter-spacing:.02em;text-transform:uppercase}}
.sub{{color:var(--muted);font-size:13px}}
.sub code{{color:#cbd5e1}}
.pill{{display:inline-block;padding:4px 12px;border-radius:999px;font-weight:700;font-size:13px;
 letter-spacing:.06em;border:1px solid {vcolor};color:{vcolor};margin-top:14px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:12px;margin-top:16px}}
.kpi{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi-v{{font-size:24px;font-weight:650;font-variant-numeric:tabular-nums}}
.kpi-l{{font-size:12px;margin-top:2px}}
.kpi-h{{font-size:11px;color:var(--muted);margin-top:3px}}
table{{border-collapse:collapse;width:100%;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden}}
th,td{{text-align:left;padding:8px 12px;border-bottom:1px solid var(--line);font-size:14px}}
th{{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}}
tr:last-child td{{border-bottom:none}}
.mono{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-variant-numeric:tabular-nums}}
.muted{{color:var(--muted)}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.legend{{font-size:12px;color:var(--muted);margin-top:6px}}
.legend span{{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 5px 0 12px;vertical-align:middle}}
details{{margin-top:28px;color:var(--muted);font-size:12px}}
pre{{background:#0e141c;border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;font-size:12px}}
footer{{margin-top:36px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:14px}}
@media(max-width:720px){{.two{{grid-template-columns:1fr}}}}
</style></head><body><div class="wrap">

<h1>MinerSim report</h1>
<div class="sub"><code>{html.escape(m["scenario"])}</code> · {m["rounds"]} rounds × {m["questions_per_round"]} queries · {m["miners"]} miners ·
 protocol <code>{html.escape(m["protocol"])}</code> · transport <code>{html.escape(m["transport"])}</code> · seed <code>{m["seed"]}</code><br>
 {html.escape(m["protocol_note"] or "")}</div>
<div class="pill">{v}</div>

<div class="grid">
 {_kpi("honest weight", f'{m["honest_weight_share"]:.1%}', "weight held by miners not flagged adversarial", GREEN)}
 {_kpi("dishonest weight", f'{m["dishonest_weight_share"]:.1%}', "copiers · sybils · lazy · poisoned", RED if m["dishonest_weight_share"] > 0.25 else "#e6edf3")}
 {_kpi("consensus error", f'{m["consensus_error"]:.3f}', "mean |consensus − truth| per query", AMBER if m["consensus_error"] > 0.1 else "#e6edf3")}
 {_kpi("p95 latency", f'{m["p95_latency_ms"]:.0f} ms', f'timeout {report["scenario"]["timeout_ms"]:.0f} ms')}
 {_kpi("failure rate", f'{m["failure_rate"]:.1%}', f'{m["total_queries"]} queries issued')}
 {_kpi("throughput", f'{m["throughput_qps"]:.0f} q/s', "measured across the run")}
</div>

<h2>Expectations</h2>
<table><tr><th>bound</th><th>measured</th><th>threshold</th><th>result</th></tr>{check_rows}</table>

<h2>Weight distribution</h2>
<div class="card">{weight_bars(m)}
<div class="legend"><span style="background:{GREEN}"></span>honest<span style="background:{RED}"></span>adversarial</div></div>

<div class="two" style="margin-top:16px">
 <div class="card"><div class="kpi-l">honest vs adversarial weight, per round</div>{chart_share}
  <div class="legend"><span style="background:{GREEN}"></span>honest<span style="background:{RED}"></span>adversarial</div></div>
 <div class="card"><div class="kpi-l">consensus error, per round</div>{chart_error}
  <div class="legend"><span style="background:{AMBER}"></span>|consensus − truth|</div></div>
</div>

<h2>Copier vs source</h2>
<table><tr><th>copier</th><th>copies</th><th>score</th><th>source score</th><th>score gap</th><th>weight</th><th>source weight</th><th>answer corr</th></tr>{copier_rows}</table>
<div class="legend">A score gap near zero means the mechanism pays a copier like the miner it copies. Correlation near 1.0 is the answer-level fingerprint.</div>

<h2>Sybil groups</h2>
<table><tr><th>group</th><th>uids</th><th>stake share</th><th>weight share</th></tr>{group_rows}</table>

<h2>Per-miner (last round)</h2>
<table><tr><th>uid</th><th>behaviour</th><th>stake</th><th>score</th><th>bond</th><th>weight</th><th>answer corr</th></tr>{miner_rows}</table>

<details><summary>Reproduce</summary><pre>minersim run {html.escape(m["scenario"])} --rounds {m["rounds"]} --transport {html.escape(m["transport"])} --seed {m["seed"]}</pre></details>

<footer>MinerSim simulates Yuma-style consensus; it is not the chain. Scoring compares each answer with the labeller's truth within a tolerance
({report["scenario"]["tolerance"]}). Generated {html.escape(report["generated_at"])} · MIT · simsue-labs/minersim</footer>
</div></body></html>
"""


def to_markdown(report: dict) -> str:
    m = report["metrics"]
    v = verdict(report["checks"])
    lines = [
        f"### MinerSim — {m['scenario']} [{v}]",
        "",
        f"protocol `{m['protocol']}` · transport `{m['transport']}` · seed {m['seed']} · "
        f"{m['rounds']} rounds × {m['questions_per_round']} queries",
        "",
        "| metric | value |",
        "|---|---|",
        f"| honest weight share | {m['honest_weight_share']:.1%} |",
        f"| dishonest weight share | {m['dishonest_weight_share']:.1%} |",
        f"| consensus error | {m['consensus_error']:.3f} |",
        f"| failure rate | {m['failure_rate']:.1%} |",
        f"| p95 latency | {m['p95_latency_ms']:.0f} ms |",
        f"| throughput | {m['throughput_qps']:.0f} q/s |",
    ]
    if report["checks"]:
        lines += ["", "| expectation | measured | bound | result |", "|---|---|---|---|"]
        for c in report["checks"]:
            lines.append(
                f"| {c['check']} | {c['actual']} | {c['bound']} | {'PASS' if c['ok'] else 'FAIL'} |"
            )
    return "\n".join(lines) + "\n"


def build_report(
    scenario,
    summary: dict,
    checks: list[dict],
    output_dir: Path,
) -> dict:
    report = {
        "tool": "minersim",
        "version": "0.2.0",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "scenario": {
            "name": scenario.name,
            "description": scenario.description,
            "seed": scenario.seed,
            "rounds": scenario.rounds,
            "questions_per_round": scenario.questions_per_round,
            "timeout_ms": scenario.timeout_ms,
            "tolerance": scenario.tolerance,
            "alpha": scenario.alpha,
            "bond_decay": scenario.bond_decay,
        },
        "verdict": verdict(checks),
        "checks": checks,
        "metrics": summary,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = scenario.name.replace("/", "-")
    write_json(report, output_dir / f"{slug}.json")
    (output_dir / f"{slug}.html").write_text(to_html(report))
    (output_dir / f"{slug}.md").write_text(to_markdown(report))
    return report


COMPARE_CSS = """
body{background:#0b0f14;color:#e6edf3;font:15px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;margin:40px}
h1{font-size:24px;margin:0 0 4px} .mono{font-family:ui-monospace,Menlo,monospace;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;max-width:920px;background:#121923;border:1px solid #1e2832;border-radius:10px}
th,td{padding:9px 12px;border-bottom:1px solid #1e2832;text-align:left}
th{color:#8b98a8;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
tr:last-child td{border-bottom:none} .muted{color:#8b98a8;font-size:13px}
"""


def compare_html(result: dict) -> str:
    """One page that puts the same scenario under every mechanism."""
    rows = result["rows"]
    cells = []
    for r in rows:
        gap = "–" if r["copier_gap"] is None else f'{r["copier_gap"]:+.4f}'
        cells.append(
            "<tr><td><code>{}</code></td><td class='mono'>{:.1%}</td><td class='mono'>{:.1%}</td>"
            "<td class='mono'>{:.3f}</td><td class='mono'>{:.1%}</td><td class='mono'>{:.3f}</td>"
            "<td class='mono'>{}</td></tr>".format(
                html.escape(r["protocol"]),
                r["honest_weight_share"],
                r["dishonest_weight_share"],
                r["consensus_error"],
                r["top_weight_share"],
                r["weight_gini"],
                gap,
            )
        )
    best = max(rows, key=lambda r: r["honest_weight_share"])["protocol"] if rows else "–"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f"<title>MinerSim compare — {html.escape(result['scenario'])}</title>"
        f"<style>{COMPARE_CSS}</style></head><body>"
        "<h1>Same scenario, four mechanisms</h1>"
        f"<div class='muted'>{html.escape(result['scenario'])} · seed {result['seed']} · "
        "every row runs the identical miner behaviour</div>"
        "<h2></h2><table><tr><th>protocol</th><th>honest weight</th><th>dishonest weight</th>"
        f"<th>consensus error</th><th>top share</th><th>gini</th><th>copier gap</th></tr>{''.join(cells)}</table>"
        f"<p class='muted'>Best honest weight share: <b>{html.escape(best)}</b>. Consensus error is "
        "measured against the labeller, so a mechanism that scores well but moves consensus is still failing.</p>"
        "</body></html>"
    )
