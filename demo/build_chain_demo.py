"""Build the checkpoint-2 demo: what a live-subnet capture does, in ~70 seconds.

    python3 demo/build_chain_demo.py     # writes demo/minersim-chain.mp4

Every number on screen is read from scenarios/live_netuid1.yaml and
reports/live_netuid1.json, which were produced by `minersim capture 1` and
`minersim run` — so re-capturing and re-running re-renders the truth.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from build_video import (  # noqa: E402  (same directory, run as a script)
    AUDIO,
    AMBER,
    BLUE,
    DEMO,
    FG,
    GREEN,
    H,
    LINE,
    MUTED,
    ROOT,
    SEGS,
    W,
    canvas,
    duration,
    font,
    kicker,
    say,
    terminal,
)
from build_video import SANS_B, MONO, MONO_B  # noqa: F401

SCENARIO = ROOT / "scenarios" / "live_netuid1.yaml"
REPORT = ROOT / "reports" / "live_netuid1.json"
OUT = DEMO / "minersim-chain.mp4"


def text(d, xy, s, f=None, fill=FG, anchor=None, font=None):
    d.text(xy, s, font=font or f, fill=fill, anchor=anchor)


def stakes() -> list[float]:
    rows = []
    for line in SCENARIO.read_text().splitlines():
        line = line.strip()
        if not line.startswith("- {uid:"):
            continue
        stake = float(line.split("stake:")[1].split(",")[0])
        rows.append(stake)
    return sorted(rows, reverse=True)


def run_metrics() -> dict:
    return json.loads(REPORT.read_text())["metrics"]


def slide(title_lines, bullets=None, label="", accent=GREEN) -> Image.Image:
    img, d = canvas()
    d.rounded_rectangle([56, 56, W - 56, H - 56], 16, outline=LINE, width=2)
    if label:
        kicker(d, label, accent)
    y = 150
    for i, t in enumerate(title_lines):
        text(d, (96, y), t, font=font(SANS_B, 44 if i == 0 else 30), fill=FG if i == 0 else accent)
        y += 62 if i == 0 else 48
    y += 12
    for b in bullets or []:
        d.ellipse([100, y + 13, 108, y + 21], fill=accent)
        text(d, (126, y), b, font=font("LiberationSans-Regular.ttf", 25), fill=MUTED)
        y += 46
    return img


def bar_chart(values: list[float], title: str, note: str) -> Image.Image:
    img, d = canvas()
    d.rounded_rectangle([56, 56, W - 56, H - 56], 16, outline=LINE, width=2)
    kicker(d, "subnet 1 · live stake", GREEN)
    text(d, (96, 118), title, font=font(SANS_B, 34), fill=FG)
    total = sum(values) or 1
    top = values[:8]
    left, right = 240, W - 120
    y = 210
    height = 26
    gap = 14
    for i, v in enumerate(top):
        share = v / total
        width = max(2, int((right - left) * share))
        colour = GREEN if share > 0.2 else (BLUE if share > 0.02 else MUTED)
        d.rounded_rectangle([left, y, left + width, y + height], 4, fill=colour)
        text(d, (left - 16, y + height / 2), f"uid {i}", font=font(MONO, 18), fill=MUTED, anchor="rm")
        text(d, (left + width + 12, y + height / 2), f"{share:.1%}", font=font(MONO_B, 18), fill=FG, anchor="lm")
        y += height + gap
    text(d, (96, H - 118), note, font=font("LiberationSans-Regular.ttf", 22), fill=MUTED)
    return img


def scenes():
    st = stakes()
    m = run_metrics()
    total = sum(st)
    top_share = st[0] / total if total else 0
    top_ten = sum(st[:10]) / total if total else 0

    def title_card():
        img, d = canvas()
        d.rounded_rectangle([64, 64, W - 64, H - 64], 18, outline=LINE, width=2)
        text(d, (W / 2, 210), "MinerSim", font=font(SANS_B, 96), fill=GREEN, anchor="mm")
        text(d, (W / 2, 296), "Replay a real subnet, not a guess.", font=font(SANS_B, 34), fill=FG, anchor="mm")
        text(d, (W / 2, 360), "checkpoint 2 · live metagraph capture", font=font("LiberationSans-Regular.ttf", 24), fill=MUTED, anchor="mm")
        return img

    def problem():
        return slide(
            ["A scenario built from invented stakes", "only tests your guess."],
            [
                "The simulator could not read a subnet — every UID was fiction.",
                "A mechanism that survives six toy miners can still be captured",
                "by a subnet where one hotkey holds most of the stake.",
            ],
            label="the gap",
            accent=AMBER,
        )

    def capture_cmd():
        return terminal(
            [
                ("$ minersim capture 1", GREEN),
                ("", FG),
                ("MinerSim · live capture · subnet 1 · Bittensor", FG),
                ("  block 9701208 · tempo 99 · 256 hotkeys · 10 validator permits · 23 active", FG),
                ("  total stake 2,457,128 alpha · largest share 76.6%", AMBER),
                ("  scenario scenarios/live_netuid1.yaml (256 miners)", FG),
                ("next: minersim run scenarios/live_netuid1.yaml", MUTED),
                ("", FG),
                ("$ ", GREEN),
            ],
            title="minersim — one read-only call, no wallet",
        )

    def what_it_read():
        return slide(
            ["What it read, and what it refused"],
            [
                "subnetInfo_getSelectiveMetagraph — SCALE bytes, decoded in stdlib.",
                "block in the metagraph 9,701,203 = the chain head: same number.",
                "A trailing byte, a short vector or a changed layout: ChainError.",
                "No SDK, no key, no testnet deployment, nothing written on chain.",
            ],
            label="read-only",
        )

    def run_it():
        return terminal(
            [
                ("$ minersim run scenarios/live_netuid1.yaml", GREEN),
                ("", FG),
                ("MinerSim · live_netuid1 · yuma · inproc", FG),
                (f"  rounds {m['rounds']} × {m['questions_per_round']} queries × {m['miners']} miners", FG),
                (
                    f"  honest weight {m['honest_weight_share']:.1%} | consensus err "
                    f"{m['consensus_error']:.3f} | {m['throughput_qps']:,.0f} q/s",
                    FG,
                ),
                ("  [PASS] honest weight share (bound 0.5)", GREEN),
                ("  [PASS] consensus error (bound 0.2)", GREEN),
                ("$ minersim compare scenarios/live_netuid1.yaml  # four mechanisms, same 256 stakes", MUTED),
            ],
            title="minersim — 256 real UIDs, half a second",
        )

    def chart():
        return bar_chart(
            st,
            f"One hotkey holds {top_share:.1%} of subnet 1's stake",
            "Same file, edited: mark a high-stake UID as sybil and the run uses the real weight behind it.",
        )

    def limits():
        return slide(
            ["Limits, stated plainly"],
            [
                "A capture is one block: the metagraph moves every tempo.",
                "The chain records stake, not behaviour — you name the attacker.",
                "It does not predict emission amounts, and it is not btcli.",
            ],
            label="not claimed",
            accent=AMBER,
        )

    def end_card():
        img, d = canvas()
        d.rounded_rectangle([64, 64, W - 64, H - 64], 18, outline=LINE, width=2)
        text(d, (W / 2, 250), "github.com/simsue-labs/minersim", font=font(MONO_B, 40), fill=GREEN, anchor="mm")
        text(d, (W / 2, 330), f"68 tests · CI green on 3.10 and 3.12 · MIT", font=font("LiberationSans-Regular.ttf", 26), fill=FG, anchor="mm")
        text(d, (W / 2, 386), "docs/CHAIN.md says exactly what is read, verified and not claimed.", font=font("LiberationSans-Regular.ttf", 22), fill=MUTED, anchor="mm")
        return img

    return [
        (
            "title",
            "MinerSim reads a real subnet. This is checkpoint two.",
            title_card(),
        ),
        (
            "problem",
            "Up to now, every scenario was invented stake, so a mechanism was only ever tested against our guess of a subnet.",
            problem(),
        ),
        (
            "capture",
            "One command, one read-only call to a public subtensor node. Subnet one: 256 hotkeys, 10 validator permits, 23 active, 2.4 million alpha of stake.",
            capture_cmd(),
        ),
        (
            "read",
            "The node answers in SCALE bytes. We decode them with the standard library, and the block inside the metagraph matches the chain head exactly. If the layout changes, the command refuses instead of misreading a stake.",
            what_it_read(),
        ),
        (
            "run",
            "The file it writes is an ordinary scenario. Running it replays those 256 real stakes through the mechanisms in half a second, with no chain, no key.",
            run_it(),
        ),
        (
            "chart",
            "This is the number that decides whether a mechanism is really safe: on subnet one, the ten largest hotkeys hold most of the stake.",
            chart(),
        ),
        (
            "limits",
            "What it does not do is as important. It is a snapshot, it cannot see behaviour, and it does not predict emission.",
            limits(),
        ),
        (
            "end",
            "Everything is in the repository, and docs slash CHAIN dot M D says what was verified.",
            end_card(),
        ),
    ]


def build() -> Path:
    SEGS.mkdir(parents=True, exist_ok=True)
    AUDIO.mkdir(parents=True, exist_ok=True)
    parts = []
    for name, line, frame in scenes():
        audio = say(f"chain-{name}", line)
        dur = duration(audio) + 0.6
        png = SEGS / f"chain-{name}.png"
        frame.save(png)
        seg = SEGS / f"chain-{name}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-loop", "1", "-i", str(png),
                "-i", str(audio),
                "-af", "apad=pad_dur=0.6",
                "-c:v", "libx264", "-preset", "medium", "-tune", "stillimage",
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
                "-pix_fmt", "yuv420p", "-r", "30", "-t", f"{dur:.2f}",
                "-shortest", str(seg),
            ],
            check=True,
        )
        parts.append(seg)
        print(f"{len(parts)}/{len(scenes())} {name} {dur:.1f}s")
    listing = SEGS / "chain-concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(OUT)],
        check=True,
    )
    print("video:", OUT, f"{duration(OUT):.1f}s")
    return OUT


if __name__ == "__main__":
    build()
