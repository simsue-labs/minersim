# Checkpoint 2 — working prototype (window 2026-12-14 to 12-22, UTC+8)

This is the text to paste into the HackQuest project update for checkpoint 2. Every number below is
reproducible from a clean clone; nothing here is a projection.

**Track 2 — Developer Tools & Infrastructure · MinerSim**

Since the first submission (2026-12-11), the repository moved:

- **42 tests**, CI green on Python 3.10 and 3.12 (34 at submission).
- **A plugin protocol**: a subnet team points a scenario at its own `consensus(stakes, answers)`
  function (`docs/PLUGINS.md`), so MinerSim tests *their* mechanism, not only our four built-ins.
  The loader refuses six kinds of broken plugin with a message that names the file and the reason.
- **A worked example**: `scenarios/own_mechanism.yaml` + `examples/median_of_answers.py` runs the
  same miners and seed as `sybil` with the team's own rule — 0.021 consensus error against Yuma's
  0.425 — which is the tool's core claim in one command.
- **Six adversarial scenarios** reproduce their numbers from a clean clone: a 51%-stake sybil ring
  captures consensus (0.425 error) while honest weight stays 95.9%; a per-UID cap cuts it to 0.055.

Reproduce (about a minute):

```bash
git clone https://github.com/simsue-labs/minersim && cd minersim
python3 -m pip install -e ".[dev]"
minersim compare sybil      # the four-mechanism table
python -m pytest -q         # 42 passed
```

Working demo (3 min): https://youtu.be/Nc5eCQmniBc · 48-second clip:
https://simsue-labs.github.io/minersim/demo/minersim-60s.mp4

Honest gaps, unchanged: the mock axon is an HTTP shape rather than a signed `dendrite` call, and
the simulator does not predict emission amounts. The plugin protocol is the first half of the
interop answer; a real SDK adapter behind the same interface is the next.
