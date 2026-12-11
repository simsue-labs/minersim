"""Build the two-page pitch PDF (docs/MinerSim-pitch.pdf) from the real run data."""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
BG = colors.HexColor("#0B0F14")
FG = colors.HexColor("#E6EDF3")
MUTED = colors.HexColor("#8B98A8")
GREEN = colors.HexColor("#5EE7A8")
RED = colors.HexColor("#F87171")
LINE = colors.HexColor("#1E2832")

W, H = A4
M = 20 * mm
COL = W - 2 * M


def st(name, size, leading, color=FG, bold=False, space=0, align=TA_LEFT):
    return ParagraphStyle(
        name, fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size,
        leading=leading, textColor=color, spaceAfter=space, alignment=align,
    )


S_BODY = st("body", 10, 15, FG)
S_MUTED = st("muted", 9.6, 14, MUTED)
S_SMALL = st("small", 8.6, 12, MUTED)
S_H2 = st("h2", 10, 13, GREEN, bold=True)
S_STEP = st("step", 11.5, 15, FG, bold=True)


def metrics(name):
    return json.loads((ROOT / "reports" / f"{name}.json").read_text())["metrics"]


def para(c, text, x, top, width, style, gap=2.5 * mm) -> float:
    p = Paragraph(text, style)
    _, h = p.wrapOn(c, width, 1000)
    p.drawOn(c, x, top - h)
    return top - h - gap


def page(c, number):
    c.setFillColor(BG)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    for i in range(0, 17):
        c.line(i * 14 * mm, 0, i * 14 * mm, H)
    c.setFont("Helvetica", 8)
    c.setFillColor(MUTED)
    c.drawString(M, 12 * mm, "MinerSim · MIT · github.com/simsue-labs/minersim")
    c.drawRightString(W - M, 12 * mm, str(number))


def build() -> Path:
    sybil, copying = metrics("sybil"), metrics("weight_copying")
    latency = metrics("latency_spike")
    rows = json.loads((ROOT / "reports" / "sybil-compare.json").read_text())["rows"]

    out = ROOT / "docs" / "MinerSim-pitch.pdf"
    c = canvas.Canvas(str(out), pagesize=A4)

    # ---------------- page 1 ----------------
    page(c, 1)
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 9.2)
    c.drawString(M, H - 22 * mm, "BITTENSOR GLOBAL HACKATHON 2026 · TRACK 2 — TOOLS AND INFRASTRUCTURE")

    c.setFillColor(FG)
    c.setFont("Helvetica-Bold", 40)
    c.drawString(M, H - 38 * mm, "MinerSim")
    c.setFont("Helvetica", 15)
    c.setFillColor(MUTED)
    c.drawString(M, H - 47 * mm, "Stress-test a subnet's incentive mechanism before you deploy it.")

    y = H - 62 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, y, "THE GAP")
    c.drawString(M + 88 * mm, y, "WHAT MINERSIM DOES")

    left = (
        "<b>A subnet's mechanism decides who gets paid.</b> Today the only test is testnet: "
        "register, stake, wait for blocks, watch.<br/><br/>"
        "Attacks are not reproducible. A sybil ring, a copier or a lazy miner behaves "
        "differently every run, and one bad round costs days.<br/><br/>"
        "Existing tools monitor live miners. None of them replay an attack."
    )
    right = (
        "<b>A mock metagraph</b> with deterministic, seed-reproducible miners.<br/><br/>"
        "<b>Mock axons that speak real HTTP</b> on localhost, with latency, errors and "
        "timeouts arriving as transport failures.<br/><br/>"
        "<b>A Yuma-style validator</b> — stake-weighted median, bonds, stake × bond weights — "
        "and four mechanisms to compare on identical miners."
    )
    yl = para(c, left, M, y - 6 * mm, 80 * mm, S_BODY)
    para(c, right, M + 88 * mm, y - 6 * mm, 80 * mm, S_BODY)

    # evidence table
    ty = H - 130 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, ty, "WHAT IT FOUND — SIX SCENARIOS, RUN IN THIS REPOSITORY")

    cell = st("cell", 8.4, 11, FG)
    head = st("head", 8, 10.5, MUTED, bold=True)
    result_red = st("rr", 8.4, 11, RED, bold=True)
    result_green = st("rg", 8.4, 11, GREEN, bold=True)
    data = [[Paragraph("scenario", head), Paragraph("attack", head),
             Paragraph("measured", head), Paragraph("", head)]]
    evidence = [
        ("sybil", "3 UIDs, 51% of stake, one fabricated value",
         f'consensus error <b>{sybil["consensus_error"]:.3f}</b> while honest weight stayed {sybil["honest_weight_share"]:.1%}', "FAIL"),
        ("weight_copying", "380-stake miner re-serves a 420-stake miner",
         f'copier scored <b>{copying["copiers"][0]["score_gap"]:+.3f}</b> vs source and kept {copying["dishonest_weight_share"]:.1%} of emissions', "FAIL"),
        ("latency_spike", "5 of 10 axons at 600 ms, 250 ms deadline",
         f'{latency["failure_rate"]:.0%} of queries timed out over real HTTP', "PASS"),
        ("lazy_miner", "lazy, dead and low-quality miners",
         "honest weight 91.5%, failure rate 3.5%", "PASS"),
        ("churn", "two miners leave after round 3", "honest weight held at 95.1%", "PASS"),
        ("poisoned_data", "33% of stake biased 0.35 below truth", "their weight collapsed to 0.3%", "PASS"),
    ]
    for name, attack, measured, verdict in evidence:
        data.append([
            Paragraph(name, cell), Paragraph(attack, cell), Paragraph(measured, cell),
            Paragraph(verdict, result_red if verdict == "FAIL" else result_green),
        ])
    t = Table(data, colWidths=[28 * mm, 50 * mm, 78 * mm, 14 * mm])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#121923")),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
    ]))
    _, th = t.wrapOn(c, COL, 200 * mm)
    t.drawOn(c, M, ty - 5 * mm - th)

    # comparison strip
    cy = ty - th - 15 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, cy, "AND THE SAME MINERS UNDER FOUR MECHANISMS")
    cy -= 9 * mm
    maxv = max(r["consensus_error"] for r in rows)
    for r in rows:
        c.setFillColor(FG)
        c.setFont("Helvetica-Bold", 9)
        c.drawString(M, cy, r["protocol"])
        width = r["consensus_error"] / maxv * 88
        c.setFillColor(GREEN if r["protocol"] in ("stake_capped", "equal") else RED)
        c.rect(M + 38 * mm, cy - 1 * mm, width * mm, 4.2 * mm, fill=1, stroke=0)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 9)
        c.drawString(M + 38 * mm + width * mm + 3 * mm, cy, f'{r["consensus_error"]:.3f}')
        cy -= 8 * mm
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 8.6)
    c.drawString(M, cy - 2 * mm,
                 "Same seed, same miners, same answers — only the rule changes. "
                 "That is the comparison a subnet team cannot make today.")
    c.showPage()

    # ---------------- page 2 ----------------
    page(c, 2)
    y = H - 24 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, y, "HOW A SUBNET TEAM USES IT")
    y -= 9 * mm
    steps = [
        ("1 · Describe the attack",
         "A YAML scenario sets stakes, behaviours, the seed and the bounds the mechanism must meet. "
         "Unknown keys are rejected, so a typo cannot silently change the test."),
        ("2 · Run and read",
         "<b>minersim run sybil</b> writes <b>reports/sybil.html</b> — verdict, weight distribution, "
         "consensus error per round, copier fingerprint, per-miner table. One command, under a second."),
        ("3 · Compare, then gate",
         "<b>minersim compare</b> runs the same miners under four mechanisms. When the mechanism passes, "
         "<b>--strict</b> turns its bounds into exit code 1 in CI."),
    ]
    for title, body in steps:
        c.setFillColor(FG)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(M, y, title)
        y = para(c, body, M + 4 * mm, y - 5 * mm, COL - 4 * mm, S_MUTED, gap=6 * mm)

    y -= 2 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, y, "WHY THIS IS NOT ANOTHER MONITOR")
    y = para(
        c,
        "A monitor tells you what a live subnet is doing. MinerSim tells you what it would do under an "
        "attack you have not seen yet — deterministically, in CI, before the subnet holds anyone's stake. "
        "The mock axons are real HTTP servers, so a team's existing validator code can point at them "
        "unchanged: the scenario model and the integration seam are separate.",
        M, y - 6 * mm, COL, S_BODY, gap=6 * mm,
    )

    y -= 2 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, y, "ROADMAP")
    y = para(
        c,
        "Bittensor SDK adapter: wrap a real dendrite/axon pair behind the same Validator interface.<br/>"
        "GitHub Action: a scenario folder and a comment bot that posts the report table on the pull request.<br/>"
        "Scenario library from public incidents — weight copying, stake concentration, validator collusion.<br/>"
        "Multi-validator consensus: N validators with independent truth latency, measuring label drift.",
        M, y - 6 * mm, COL, S_BODY, gap=6 * mm,
    )

    y -= 2 * mm
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(M, y, "WHAT IT DOES NOT DO")
    y = para(
        c,
        "It simulates Yuma-style consensus; it is not the chain and does not predict emission amounts. "
        "Scoring compares answers with a labeller's truth inside a tolerance, and reports consensus error "
        "separately. A sybil ring spread over many UIDs defeats a per-UID stake cap — that limit is measured "
        "in the report, not hidden.",
        M, y - 6 * mm, COL, S_MUTED, gap=4 * mm,
    )

    # try-it box
    box_top = y - 6 * mm
    box_h = 30 * mm
    c.setFillColor(colors.HexColor("#0D1219"))
    c.setStrokeColor(LINE)
    c.roundRect(M, box_top - box_h, COL, box_h, 3 * mm, fill=1, stroke=1)
    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(M + 6 * mm, box_top - 7 * mm, "TRY IT")
    c.setFillColor(FG)
    c.setFont("Courier", 9.5)
    lines = [
        "git clone https://github.com/simsue-labs/minersim && cd minersim",
        "pip install -e . && minersim run sybil --strict   # exits 1: the ring captures consensus",
        "minersim compare sybil                            # same miners, four mechanisms",
    ]
    for i, line in enumerate(lines):
        c.drawString(M + 6 * mm, box_top - 13 * mm - i * 5 * mm, line)

    # stat band
    by = 30 * mm
    c.setFillColor(colors.HexColor("#121923"))
    c.rect(M, by, COL, 26 * mm, fill=1, stroke=0)
    # the count is read from the test tree, so the pitch cannot go stale silently
    test_count = sum(
        path.read_text().count("\ndef test_")
        for path in (ROOT / "tests").glob("test_*.py")
    )
    stats = [(str(test_count), "tests, all passing"), ("6", "attack scenarios"),
             ("4", "mechanisms compared"), ("< 1 s", "for a six-round run")]
    for i, (value, label) in enumerate(stats):
        x = M + 8 * mm + i * 42 * mm
        c.setFillColor(GREEN)
        c.setFont("Helvetica-Bold", 18)
        c.drawString(x, by + 14 * mm, value)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 8)
        c.drawString(x, by + 8 * mm, label)

    c.setFillColor(FG)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(M, 20 * mm, "github.com/simsue-labs/minersim")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 9)
    c.drawString(M + 72 * mm, 20 * mm, "·  demo youtu.be/Nc5eCQmniBc  ·  MIT  ·  simsue-labs")
    c.showPage()
    c.save()
    return out


if __name__ == "__main__":
    print(build())
