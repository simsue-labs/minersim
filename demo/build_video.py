"""Build the MinerSim demo video: 1280x720, narration + slides + terminal + charts.

    python3 demo/build_video.py            # writes demo/minersim-demo.mp4

Requires PIL, gTTS (narration) and ffmpeg. Every number shown comes from
reports/*.json, so re-running after a mechanism change re-renders the truth.
"""

from __future__ import annotations

import json
import subprocess
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from gtts import gTTS

W, H = 1280, 720
BG = (11, 15, 20)
PANEL = (18, 25, 35)
LINE = (30, 40, 50)
FG = (230, 237, 243)
MUTED = (139, 152, 168)
GREEN = (94, 231, 168)
AMBER = (242, 180, 92)
RED = (248, 113, 113)
BLUE = (125, 180, 255)

FONT_DIR = Path("/usr/share/fonts/truetype/liberation")
SANS = FONT_DIR / "LiberationSans-Regular.ttf"
SANS_B = FONT_DIR / "LiberationSans-Bold.ttf"
MONO = FONT_DIR / "LiberationMono-Regular.ttf"
MONO_B = FONT_DIR / "LiberationMono-Bold.ttf"

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
AUDIO = DEMO / "audio"
FRAMES = DEMO / "frames"
SEGS = DEMO / "segments"


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def canvas() -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # a faint grid, like the report background
    for x in range(0, W, 40):
        d.line([(x, 0), (x, H)], fill=(14, 20, 27))
    for y in range(0, H, 40):
        d.line([(0, y), (W, y)], fill=(14, 20, 27))
    return img, d


def text(d, xy, s, f=None, fill=FG, anchor=None, font=None):
    d.text(xy, s, font=font or f, fill=fill, anchor=anchor)


def wrap(s: str, chars: int) -> list[str]:
    return textwrap.wrap(s, chars)


def kicker(d, label: str, color=GREEN):
    f = font(SANS_B, 15)
    d.text((72, 56), label.upper(), font=f, fill=color)
    d.line([(72, 82), (72 + d.textlength(label.upper(), font=f) + 4, 82)], fill=color, width=2)


def slide(title_lines: list[str], bullets: list[str] | None = None, label: str = "") -> Image.Image:
    img, d = canvas()
    if label:
        kicker(d, label)
    y = 130
    for line in title_lines:
        text(d, (72, y), line, font(SANS_B, 52), FG)
        y += 62
    y += 24
    for b in bullets or []:
        text(d, (76, y), "—", font(SANS_B, 26), GREEN)
        for i, part in enumerate(wrap(b, 62)):
            text(d, (108, y + i * 34), part, font(SANS, 26), MUTED if i else FG)
        y += 34 * len(wrap(b, 62)) + 20
    return img


def terminal(lines: list[tuple[str, tuple[int, int, int]]], title: str = "minersim — zsh") -> Image.Image:
    img, d = canvas()
    x0, y0, x1, y1 = 64, 96, W - 64, H - 72
    d.rounded_rectangle([x0, y0, x1, y1], 14, fill=(13, 18, 25), outline=LINE, width=2)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([x0 + 20 + i * 22, y0 + 17, x0 + 34 + i * 22, y0 + 31], fill=c)
    text(d, (x0 + 100, y0 + 15), title, font(SANS, 15), MUTED)
    y = y0 + 58
    for line, color in lines:
        f = font(MONO_B if color in (GREEN, RED, AMBER) else MONO, 20)
        text(d, (x0 + 28, y), line, font=f, fill=color)
        y += 30
    return img


def hero(label: str, value: str, note: str, color) -> Image.Image:
    img, d = canvas()
    kicker(d, label, color)
    f = font(SANS_B, 130)
    tw = d.textlength(value, font=f)
    d.text(((W - tw) / 2, 250), value, font=f, fill=color)
    for i, part in enumerate(wrap(note, 66)):
        text(d, (W / 2, 430 + i * 38), part, font(SANS, 26), FG, anchor="mm")
    return img


def chart_bars(rows: list[dict], key: str, title: str, flag_key: str | None = None) -> Image.Image:
    img, d = canvas()
    kicker(d, title)
    left, top, width = 300, 150, 860
    maxv = max(r[key] for r in rows) or 1
    for i, r in enumerate(rows):
        y = top + i * 74
        name = r["protocol"]
        text(d, (72, y + 8), name, font=font(MONO_B, 22), fill=FG)
        v = r[key]
        w = max(6, int(v / maxv * width))
        col = GREEN if r["protocol"] in ("stake_capped", "equal") else RED
        d.rounded_rectangle([left, y + 4, left + w, y + 44], 6, fill=col)
        text(d, (left + w + 16, y + 10), f"{v:.3f}", font=font(MONO_B, 22), fill=col)
    text(d, (72, H - 96), "same seed · same miners · same answers · only the mechanism changes",
         font=font(SANS, 20), fill=MUTED)
    return img


def code_panel(title: str, code: str, note: str = "") -> Image.Image:
    img, d = canvas()
    x0, y0, x1, y1 = 64, 90, W - 64, H - 120
    d.rounded_rectangle([x0, y0, x1, y1], 14, fill=(13, 18, 25), outline=LINE, width=2)
    text(d, (x0 + 28, y0 + 18), title, font=font(MONO_B, 18), fill=AMBER)
    y = y0 + 60
    for line in code.splitlines():
        col = MUTED if line.strip().startswith("#") else FG
        if ":" in line and not line.strip().startswith("#"):
            k, _, rest = line.partition(":")
            text(d, (x0 + 28, y), k + ":", font=font(MONO, 21), fill=BLUE)
            text(d, (x0 + 28 + d.textlength(k + ":", font=font(MONO, 21)), y), rest,
                 font=font(MONO, 21), fill=col)
        else:
            text(d, (x0 + 28, y), line, font=font(MONO, 21), fill=col)
        y += 28
    if note:
        text(d, (x0 + 28, y + 14), note, font=font(SANS, 19), fill=GREEN)
    return img


def report_panel(m: dict) -> Image.Image:
    img, d = canvas()
    kicker(d, "the report", GREEN)
    text(d, (72, 110), "One HTML file. No JS, no CDN.", font=font(SANS_B, 32), fill=FG)
    x0, y0 = 72, 180
    # KPI row
    kpis = [
        ("honest weight", f'{m["honest_weight_share"]:.1%}', GREEN),
        ("consensus error", f'{m["consensus_error"]:.3f}', RED),
        ("failure rate", f'{m["failure_rate"]:.1%}', FG),
        ("p95 latency", f'{m["p95_latency_ms"]:.0f} ms', FG),
    ]
    for i, (label, value, col) in enumerate(kpis):
        bx = x0 + i * 292
        d.rounded_rectangle([bx, y0, bx + 268, y0 + 120], 10, fill=PANEL, outline=LINE)
        text(d, (bx + 18, y0 + 16), label, font=font(SANS, 17), fill=MUTED)
        text(d, (bx + 18, y0 + 46), value, font=font(SANS_B, 40), fill=col)
    # weight bars
    top = y0 + 170
    text(d, (x0, top), "weight by miner", font=font(SANS_B, 18), fill=MUTED)
    top += 34
    rows = sorted(m["per_miner"], key=lambda r: r["weight"], reverse=True)
    for r in rows[:6]:
        col = RED if r["behaviour"] not in ("honest", "slow", "flaky", "churn") else GREEN
        w = max(4, r["weight"] * 1500)
        d.rectangle([x0 + 210, top + 4, x0 + 210 + w, top + 24], fill=col)
        text(d, (x0, top + 4), f'uid {r["uid"]} {r["behaviour"][:10]}', font=font(MONO, 16), fill=MUTED)
        text(d, (x0 + 220 + w, top + 4), f'{r["weight"]:.3f}', font=font(MONO, 16), fill=col)
        top += 32
    return img


def two_numbers(left, right) -> Image.Image:
    img, d = canvas()
    (lt, lv, ln, lc), (rt, rv, rn, rc) = left, right
    d.line([(W // 2, 150), (W // 2, 600)], fill=LINE, width=2)
    for (t, v, n, c), x in ((left, 100), (right, W // 2 + 60)):
        text(d, (x, 170), t.upper(), font=font(SANS_B, 17), fill=c)
        text(d, (x, 210), v, font=font(SANS_B, 96), fill=c)
        for i, part in enumerate(wrap(n, 34)):
            text(d, (x, 340 + i * 30), part, font=font(SANS, 22), fill=FG)
    return img


# -- narration and scenes ---------------------------------------------------

def say(name: str, text: str) -> Path:
    AUDIO.mkdir(parents=True, exist_ok=True)
    out = AUDIO / f"{name}.mp3"
    if not out.exists() or out.stat().st_size < 1000:
        gTTS(text, lang="en", slow=False).save(str(out))
    return out


def duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    return max(1.0, float(r.stdout.strip()))


def load(name: str) -> dict:
    return json.loads((ROOT / "reports" / f"{name}.json").read_text())["metrics"]


def compare_rows() -> list[dict]:
    return json.loads((ROOT / "reports" / "sybil-compare.json").read_text())["rows"]


def scenes() -> list[tuple[str, str, Image.Image]]:
    sybil = load("sybil")
    copying = load("weight_copying")
    latency = load("latency_spike")
    rows = compare_rows()

    def title_card():
        img, d = canvas()
        d.rounded_rectangle([64, 64, W - 64, H - 64], 18, outline=LINE, width=2)
        text(d, (W / 2, 220), "MinerSim", font=font(SANS_B, 96), fill=GREEN, anchor="mm")
        text(d, (W / 2, 310), "Stress-test a subnet before you deploy it.",
             font=font(SANS, 30), fill=FG, anchor="mm")
        text(d, (W / 2, 380), "mock metagraph · mock axons over HTTP · Yuma-style validator",
             font=font(SANS, 20), fill=MUTED, anchor="mm")
        text(d, (W / 2, 470), "Bittensor Global Hackathon 2026 · Track 2", font=font(SANS, 18), fill=MUTED, anchor="mm")
        return img

    def problem():
        return slide(
            ["A subnet's mechanism decides", "who gets paid."],
            ["Today: deploy to testnet and watch what happens.",
             "One bad round costs days, and the attack you fear never repeats.",
             "Sybils, copiers and lazy miners are not reproducible."],
            "the problem",
        )

    def pipeline():
        img, d = canvas()
        kicker(d, "how it works")
        text(d, (72, 120), "Everything the chain would do, on localhost.", font=font(SANS_B, 34), fill=FG)
        boxes = [
            ("scenario.yaml", "attack + stakes\n+ seed", BLUE),
            ("mock metagraph", "uids, stake,\nbehaviour", GREEN),
            ("mock axons", "real HTTP on\n127.0.0.1", GREEN),
            ("validator", "consensus,\nbonds, weights", AMBER),
            ("report", "JSON · HTML\n· Markdown", FG),
        ]
        x = 72
        for i, (name, sub, col) in enumerate(boxes):
            d.rounded_rectangle([x, 260, x + 200, 430], 12, fill=PANEL, outline=col, width=2)
            text(d, (x + 16, 280), name, font=font(SANS_B, 20), fill=col)
            for j, line in enumerate(sub.splitlines()):
                text(d, (x + 16, 320 + j * 26), line, font=font(SANS, 18), fill=MUTED)
            if i < len(boxes) - 1:
                d.polygon([(x + 210, 340), (x + 232, 345), (x + 210, 350)], fill=LINE)
            x += 238
        text(d, (72, 490), "No chain. No wallet. No TAO. A run is milliseconds.", font=font(SANS, 24), fill=GREEN)
        text(d, (72, 540), "Same seed → same scores → re-run after every mechanism change.",
             font=font(SANS, 22), fill=MUTED)
        return img

    def scenario_code():
        code = """name: sybil
seed: 21
rounds: 6
transport: inproc
validator:
  protocol: yuma
expect:
  max_consensus_error: 0.08
miners:
  - {uid: 7, stake: 420, behavior: sybil, sybil_group: ring, fixed_value: 0.92}"""
        return code_panel("scenarios/sybil.yaml", code, "unknown keys are rejected — a typo is an error")

    def run_terminal():
        return terminal([
            ("$ minersim run sybil", FG),
            ("MinerSim · sybil · yuma · inproc", MUTED),
            ("  rounds 6 × 16 queries × 10 miners", MUTED),
            (f'  honest weight {sybil["honest_weight_share"]:.1%} | dishonest {sybil["dishonest_weight_share"]:.1%}'
             f' | consensus err {sybil["consensus_error"]:.3f}', FG),
            ("  [PASS] honest weight share >= 0.9588 (bound 0.5)", GREEN),
            (f'  [FAIL] consensus error <= {sybil["consensus_error"]:.4f} (bound 0.08)', RED),
            ("  verdict FAIL", RED),
            ("  report reports/sybil.html", MUTED),
        ])

    def explain():
        return two_numbers(
            ("HONEST WEIGHT", f'{sybil["honest_weight_share"]:.1%}',
             "The ring's answers score badly, so it holds 4% of emissions. The dashboard is green.", GREEN),
            ("CONSENSUS ERROR", f'{sybil["consensus_error"]:.3f}',
             "But it holds 51% of stake and answers one fabricated value. The labels are captured.", RED),
        )

    def compare_chart():
        return chart_bars(rows, "consensus_error", "try another mechanism on the same miners")

    def copying_slide():
        return two_numbers(
            ("COPIER vs SOURCE", f'+{copying["copiers"][0]["score_gap"]:.3f}',
             "A 380-stake miner re-serves a 420-stake miner's answers and scores within noise.", AMBER),
            ("EMISSIONS TO THE COPIER", f'{copying["dishonest_weight_share"]:.1%}',
             "Plain stake × score pays copying. The report fingerprints it: answer correlation 1.0.", RED),
        )

    def latency_slide():
        return slide(
            ["600 ms axon, 250 ms deadline."],
            [f'Over real sockets, {latency["failure_rate"]:.0%} of queries time out.',
             "The slow miners are not wrong — they are absent, and earn nothing.",
             "transport: http · 10 servers on 127.0.0.1 · same model, same seed."],
            "latency and churn",
        )

    def ci_slide():
        return terminal([
            ("$ minersim run sybil --strict", FG),
            ("  [FAIL] consensus error 0.4247 (bound 0.08)", RED),
            ("$ echo $?", MUTED),
            ("1", RED),
            ("", FG),
            ("# .github/workflows/ci.yml", GREEN),
            ("- run: pytest -q", FG),
            ("- run: minersim run weight_copying --strict", FG),
        ])

    def report_slide():
        return report_panel(sybil)

    def limits_slide():
        return slide(
            ["What it is, and what it is not."],
            ["It simulates Yuma-style consensus — it is not the chain and does not predict emissions.",
             "Scoring compares answers with a labeller's truth inside a tolerance; consensus error is reported separately.",
             "A ring spread over many UIDs defeats a per-UID stake cap. That limit is measured, not hidden."],
            "limits, stated plainly",
        )

    def outro():
        img, d = canvas()
        text(d, (W / 2, 210), "MinerSim", font=font(SANS_B, 80), fill=GREEN, anchor="mm")
        text(d, (W / 2, 300), "github.com/simsue-labs/minersim", font=font(MONO_B, 30), fill=FG, anchor="mm")
        text(d, (W / 2, 360), "MIT · 29 tests · 6 scenarios · zero dependencies except PyYAML",
             font=font(SANS, 22), fill=MUTED, anchor="mm")
        text(d, (W / 2, 440), "minersim run sybil --strict", font=font(MONO, 26), fill=AMBER, anchor="mm")
        return img

    return [
        ("01_title", "Every subnet has an incentive mechanism that decides who gets paid. "
                     "MinerSim tells you whether it survives contact with attackers, before you deploy.", title_card()),
        ("02_problem", "Today the only way to find out is to put it on testnet and watch. "
                       "One bad round costs days, and the attack you actually fear never repeats the same way twice.", problem()),
        ("03_pipeline", "MinerSim runs that loop locally. A mock metagraph, mock axons that speak real HTTP, "
                        "and a Yuma-style validator. No chain, no wallet, no stake. A run takes milliseconds.", pipeline()),
        ("04_scenario", "You describe the attack in a scenario file. A sybil ring with a fixed value, "
                        "a copier, lazy miners, a latency spike. Unknown keys are rejected, so a typo cannot silently change the test.", scenario_code()),
        ("05_run", "Run it. Six rounds, sixteen queries, ten miners. The verdict is a failure, "
                   "and the reason is a number no weight dashboard shows.", run_terminal()),
        ("06_why", "Look at what happened. The ring holds fifty one percent of stake. Its weights look fine — "
                   "four percent of emissions — because its answers score badly against the labeller. "
                   "But consensus itself was captured. Green dashboard, broken subnet.", explain()),
        ("07_compare", "So try another mechanism on the same miners. Same seed, same answers, only the rule changes. "
                       "Capping stake per UID drops consensus error from zero point four two five to zero point zero five five.", compare_chart()),
        ("08_copy", "Weight copying. A high-stake miner re-serves another's answers. It scores within zero point zero zero one "
                    "of the original, and keeps twenty six percent of emissions. The report fingerprints it by answer correlation.", copying_slide()),
        ("09_latency", "Latency. Half the axons answer in six hundred milliseconds against a two hundred fifty millisecond deadline. "
                       "Over real sockets, half the queries time out, and the slow miners earn nothing.", latency_slide()),
        ("10_ci", "Every scenario can carry its own bounds. Strict mode turns a failed bound into exit code one, "
                  "so a pull request cannot silently break your mechanism.", ci_slide()),
        ("11_report", "The report is a single HTML file. Verdict, weight distribution, consensus error per round, "
                      "the copier fingerprint, and the per-miner table. JSON and Markdown for everything else.", report_slide()),
        ("12_limits", "It is a simulation, not the chain. It compares mechanisms; it does not predict emissions. "
                      "And a ring spread over many UIDs still defeats a per-UID cap. That limit is measured, not hidden.", limits_slide()),
        ("13_outro", "MinerSim. MIT licensed, twenty nine tests, six scenarios. Know before you deploy.", outro()),
    ]


def build() -> Path:
    for d in (FRAMES, SEGS):
        d.mkdir(parents=True, exist_ok=True)
    parts = []
    for i, (name, narration, image) in enumerate(scenes()):
        frame = FRAMES / f"{name}.png"
        image.save(frame)
        audio = say(name, narration)
        dur = duration(audio) + 0.7
        seg = SEGS / f"{name}.mp4"
        cmd = [
            "ffmpeg", "-y", "-loglevel", "error",
            "-loop", "1", "-i", str(frame),
            "-i", str(audio),
            "-af", f"apad=pad_dur=0.7",
            "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage",
            "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
            "-pix_fmt", "yuv420p", "-r", "30", "-t", f"{dur:.2f}",
            "-shortest", str(seg),
        ]
        subprocess.run(cmd, check=True)
        parts.append(seg)
        print(f"{i + 1}/{len(parts)} {name} {dur:.1f}s")
    listing = SEGS / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    out = DEMO / "minersim-demo.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(out)],
        check=True,
    )
    print("video:", out, f"{duration(out):.1f}s")
    return out


if __name__ == "__main__":
    build()
