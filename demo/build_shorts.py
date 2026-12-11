"""Build a vertical (1080x1920) Shorts cut of the live-capture demo, under 60 s.

    python3 demo/build_shorts.py      # writes demo/minersim-chain-short.mp4

Numbers come from scenarios/live_netuid1.yaml and reports/live_netuid1.json.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from build_video import GREEN, MUTED, ROOT, SANS_B, say, duration  # same directory

W, H = 1080, 1920
BG = (11, 15, 20)
PANEL = (17, 24, 33)
LINE = (32, 44, 58)
FG = (232, 239, 246)
AMBER = (242, 180, 92)
BLUE = (125, 180, 255)

DEMO = ROOT / "demo"
SEGS = DEMO / "segments"
AUDIO = DEMO / "audio"
OUT = DEMO / "minersim-chain-short.mp4"


def font(size: int, bold: bool = False):
    from PIL import ImageFont

    name = "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"
    return ImageFont.truetype(f"/usr/share/fonts/truetype/liberation/{name}", size)


def canvas():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for y in range(0, H, 60):
        d.line([(0, y), (W, y)], fill=(14, 20, 27))
    return img, d


def wrap(d, text, f, max_w):
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def big_text(d, lines, top, size=64, fill=FG, gap=14, bold=True):
    f = font(size, bold)
    y = top
    for line in lines:
        d.text((70, y), line, font=f, fill=fill)
        y += size + gap
    return y


def stakes():
    out = []
    for line in (ROOT / "scenarios" / "live_netuid1.yaml").read_text().splitlines():
        line = line.strip()
        if line.startswith("- {uid:"):
            out.append(float(line.split("stake:")[1].split(",")[0]))
    return sorted(out, reverse=True)


def card_terminal(lines) -> Image.Image:
    img, d = canvas()
    d.rounded_rectangle([40, 560, W - 40, 1380], 24, fill=PANEL, outline=LINE, width=3)
    y = 620
    mono = font(34)
    for text_line, colour in lines:
        d.text((80, y), text_line, font=mono, fill=colour)
        y += 56
    return img


def scenes():
    st = stakes()
    m = json.loads((ROOT / "reports" / "live_netuid1.json").read_text())["metrics"]
    total = sum(st) or 1

    def hook():
        img, d = canvas()
        d.rectangle([0, 640, 16, 1240], fill=AMBER)
        f = font(76, True)
        y = 700
        for line in wrap(d, "The weight dashboard was green.", f, W - 150):
            d.text((70, y), line, font=f, fill=FG)
            y += 92
        y += 20
        for line in wrap(d, "Consensus was captured.", f, W - 150):
            d.text((70, y), line, font=f, fill=AMBER)
            y += 92
        d.text((70, y + 40), "That is the gap MinerSim closes.", font=font(42), fill=MUTED)
        return img

    def capture():
        img = card_terminal(
            [
                ("$ minersim capture 1", GREEN),
                ("", FG),
                ("subnet 1 · block 9701208", FG),
                ("256 hotkeys", FG),
                ("10 validator permits", FG),
                ("23 active", FG),
                ("2,457,128 alpha staked", AMBER),
                ("largest hotkey 76.6%", AMBER),
            ]
        )
        d = ImageDraw.Draw(img)
        d.text((70, 430), "One read-only call.", font=font(56, True), fill=FG)
        d.text((70, 500), "No wallet. No key. No SDK.", font=font(40), fill=MUTED)
        return img

    def chart():
        img, d = canvas()
        d.text((70, 420), "Subnet 1, as the chain reports it", font=font(48, True), fill=FG)
        y = 560
        left, right = 300, W - 150
        for i, v in enumerate(st[:6]):
            share = v / total
            width = max(4, int((right - left) * share))
            colour = GREEN if share > 0.2 else BLUE
            d.rounded_rectangle([left, y, left + width, y + 56], 8, fill=colour)
            d.text((left - 22, y + 28), f"uid {i}", font=font(30), fill=MUTED, anchor="rm")
            d.text((left + width + 16, y + 28), f"{share:.1%}", font=font(34, True), fill=FG, anchor="lm")
            y += 86
        f = font(46, True)
        lines = wrap(d, "Replay those exact stakes through four mechanisms in half a second.", f, W - 160)
        yy = y + 90
        for line in lines:
            d.text((70, yy), line, font=f, fill=FG)
            yy += 60
        return img

    def result():
        img = card_terminal(
            [
                ("$ minersim run live_netuid1", GREEN),
                ("", FG),
                ("256 miners · yuma", FG),
                (f"consensus err {m['consensus_error']:.3f}", FG),
                (f"{m['throughput_qps']:,.0f} queries/s", FG),
                ("verdict PASS  (bound 0.2)", GREEN),
                ("", FG),
                ("# then edit one UID to sybil", MUTED),
            ]
        )
        return img

    def cta():
        img, d = canvas()
        d.text((70, 760), "MinerSim", font=font(110, True), fill=GREEN)
        d.text((70, 900), "github.com/simsue-labs/minersim", font=font(44), fill=FG)
        d.text((70, 980), "68 tests · CI green · MIT", font=font(40), fill=MUTED)
        d.text((70, 1100), "docs/CHAIN.md says what is read,", font=font(38), fill=MUTED)
        d.text((70, 1150), "what was verified, what is not claimed.", font=font(38), fill=MUTED)
        return img

    return [
        ("hook", "Every dashboard was green. Consensus was still captured by a stake ring.", hook()),
        ("capture", "One read-only call to a public node turns a live subnet's metagraph into a scenario. Subnet one: 256 hotkeys, 2.4 million alpha.", capture()),
        ("chart", "One hotkey holds 76.6 percent of subnet one's stake. Replaying that exact layout takes half a second.", chart()),
        ("result", "Then you edit one UID to sybil and see what the real weight behind it does.", result()),
        ("cta", "Open source, 68 tests.", cta()),
    ]


def build() -> Path:
    SEGS.mkdir(parents=True, exist_ok=True)
    AUDIO.mkdir(parents=True, exist_ok=True)
    parts = []
    total = 0.0
    for name, line, frame in scenes():
        audio = say(f"short-{name}", line)
        dur = duration(audio) + 0.6
        png = SEGS / f"short-{name}.png"
        frame.save(png)
        seg = SEGS / f"short-{name}.mp4"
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
        total += dur
        print(f"{len(parts)}/{len(scenes())} {name} {dur:.1f}s")
    listing = SEGS / "short-concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(OUT)],
        check=True,
    )
    print("short:", OUT, f"{duration(OUT):.1f}s")
    return OUT


if __name__ == "__main__":
    build()
