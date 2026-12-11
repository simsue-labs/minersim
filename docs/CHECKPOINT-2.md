# Checkpoint 2 — working prototype (window 2026-12-14 to 12-22, UTC+8)

This is the text to paste into the HackQuest project update for checkpoint 2. Every number below is
reproducible from a clean clone; nothing here is a projection.

**Track 2 — Developer Tools & Infrastructure · MinerSim**

Since the first submission (2026-12-11), the repository moved:

- **70 tests**, CI green on Python 3.10 and 3.12 (34 at submission, 51 on 12-11).
- **A live-subnet reader**: `minersim capture <netuid>` reads one subnet's current metagraph from a
  public subtensor node and writes the neurons — real UIDs, real stake — into a scenario. This was
  the project's weakest point: everything was mock up to here. The new path is read-only (no wallet,
  no key, no testnet deployment), uses no Bittensor SDK, and refuses a payload whose layout changed
  instead of silently misreading stakes. `docs/CHAIN.md` states what is read, the exact numbers
  verified against finney, and the limits.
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
minersim capture 1          # live metagraph -> scenarios/live_netuid1.yaml (needs network, nothing else)
minersim run scenarios/live_netuid1.yaml
python -m pytest -q         # 70 passed
```

The capture, measured on 2026-12-12 against finney (subnet 1): 256 hotkeys, tempo 99, 10 validator
permits, 23 active, 2,457,128 alpha total stake, largest single hotkey holding 76.6% of it — and the
`block` inside the metagraph equal to the head the chain reported. Running that scenario replays
those 256 real stakes through all four mechanisms in 0.5 s.

Checkpoint demo (1 min 25 s, recorded 2026-12-12): https://youtu.be/akth6awMlSk
Working demo (3 min): https://youtu.be/Nc5eCQmniBc · 48-second clip:
https://simsue-labs.github.io/minersim/demo/minersim-60s.mp4

Honest gaps, restated: the mock axon is an HTTP shape rather than a signed `dendrite` call; the
capture is one block's snapshot and the chain does not record behaviour, so the attacker is still
named by hand; and the simulator does not predict emission amounts. A real SDK adapter behind the
`Validator` interface is the next step.
