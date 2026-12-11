"""Read a live Bittensor subnet's metagraph and turn it into a scenario.

The simulator runs offline by design, but a scenario built from invented stakes
can only tell you what the mechanism does to *your guess* of a subnet. This
module reads the real thing: one read-only JSON-RPC call to a public subtensor
node (no wallet, no key, no stake) returns the subnet's current metagraph, and
the neurons become a scenario you can run, compare and gate in CI.

What the node returns
---------------------
`subnetInfo_getSelectiveMetagraph` is a custom subtensor RPC. Its result is
SCALE-encoded (`Vec<u8>`); the field order and types below come from
`pallets/subtensor/src/rpc_info/metagraph.rs` (`SelectiveMetagraph` and
`SelectiveMetagraphIndex`). Only the fields we ask for are populated; every
other field is a `None` tag, and the decoder refuses a payload it cannot
consume exactly, so a runtime upgrade that changes the layout fails loudly
instead of producing plausible nonsense.

Verified against finney, block 9,701,203 (2026-12-12): 256 hotkeys, tempo 99,
10 validator permits, 23 active, and `block` in the metagraph equal to the
head reported by `chain_getHeader`.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_RPC = "https://entrypoint-finney.opentensor.ai:443"

# SelectiveMetagraphIndex -> the type we decode when the field is present.
# Only the indices we request appear here; anything else is a payload we do not
# understand and we say so.
NETUID = 0
BLOCK = 7
TEMPO = 8
NUM_UIDS = 30
HOTKEYS = 52
COLDKEYS = 53
ACTIVE = 56
VALIDATOR_PERMIT = 57
TOTAL_STAKE = 69

REQUESTED = (NETUID, BLOCK, TEMPO, NUM_UIDS, HOTKEYS, COLDKEYS, ACTIVE, VALIDATOR_PERMIT, TOTAL_STAKE)

RAO = 1_000_000_000  # AlphaBalance/TaoBalance are fixed-point with 9 decimals


class ChainError(RuntimeError):
    """The node answered, but not with something we can read."""


@dataclass
class Neuron:
    uid: int
    hotkey: str
    coldkey: str | None
    stake: int  # rao (1e-9 alpha)
    validator: bool
    active: bool

    @property
    def stake_alpha(self) -> float:
        return self.stake / RAO


@dataclass
class Capture:
    netuid: int
    block: int
    tempo: int
    num_uids: int
    neurons: list[Neuron]
    rpc: str
    captured_at: str
    chain: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def total_stake_alpha(self) -> float:
        return sum(n.stake for n in self.neurons) / RAO

    @property
    def validators(self) -> list[Neuron]:
        return [n for n in self.neurons if n.validator]

    @property
    def active(self) -> list[Neuron]:
        return [n for n in self.neurons if n.active]

    def summary(self) -> dict[str, Any]:
        stakes = sorted((n.stake for n in self.neurons), reverse=True)
        top = stakes[0] if stakes else 0
        return {
            "netuid": self.netuid,
            "chain": self.chain,
            "block": self.block,
            "tempo": self.tempo,
            "neurons": len(self.neurons),
            "num_uids": self.num_uids,
            "validators": len(self.validators),
            "active": len(self.active),
            "total_stake_alpha": round(self.total_stake_alpha, 3),
            "top_stake_share": round(top / sum(stakes), 4) if stakes and sum(stakes) else None,
            "captured_at": self.captured_at,
            "rpc": self.rpc,
        }


# --------------------------------------------------------------------------- scale


def _compact(buf: bytes, i: int) -> tuple[int, int]:
    """SCALE compact integer at `buf[i]` -> (value, next index)."""
    if i >= len(buf):
        raise ChainError("truncated compact integer")
    mode = buf[i] & 0b11
    if mode == 0:
        return buf[i] >> 2, i + 1
    if mode == 1:
        if i + 1 >= len(buf):
            raise ChainError("truncated two-byte compact integer")
        return (buf[i] >> 2) | (buf[i + 1] << 6), i + 2
    if mode == 2:
        if i + 4 > len(buf):
            raise ChainError("truncated four-byte compact integer")
        return int.from_bytes(buf[i : i + 4], "little") >> 2, i + 4
    n = (buf[i] >> 2) + 4
    if i + 1 + n > len(buf):
        raise ChainError("truncated big-integer compact")
    return int.from_bytes(buf[i + 1 : i + 1 + n], "little"), i + 1 + n


def _vec_compact(buf: bytes, i: int) -> tuple[list[int], int]:
    n, i = _compact(buf, i)
    out = []
    for _ in range(n):
        value, i = _compact(buf, i)
        out.append(value)
    return out, i


def _vec_bytes(buf: bytes, i: int, width: int) -> tuple[list[bytes], int]:
    n, i = _compact(buf, i)
    end = i + n * width
    if end > len(buf):
        raise ChainError(f"truncated vec of {n} x {width} bytes")
    return [buf[i + k * width : i + (k + 1) * width] for k in range(n)], end


def _vec_bools(buf: bytes, i: int) -> tuple[list[bool], int]:
    n, i = _compact(buf, i)
    end = i + n
    if end > len(buf):
        raise ChainError(f"truncated vec of {n} bools")
    return [bool(x) for x in buf[i:end]], end


def decode_selective_metagraph(payload: bytes) -> dict[str, Any]:
    """Decode the fields we ask for, and prove we consumed the payload exactly.

    Layout (subtensor `SelectiveMetagraph`): a leading discriminant byte, the
    subnet id as a compact integer, then one `Option<T>` per field index from 1
    to 76 — a `0x00` tag when the field was not requested.
    """
    if len(payload) < 3:
        if payload == b"\x00":
            raise ChainError(
                "the node answered None: this subnet is not reportable on this node"
            )
        raise ChainError(f"payload too short ({len(payload)} bytes)")
    if payload[0] != 1:
        raise ChainError(f"unexpected metagraph discriminant {payload[0]} (expected 1)")
    i = 1
    netuid, i = _compact(payload, i)
    out: dict[str, Any] = {"netuid": netuid}

    for index in range(1, 77):
        if i >= len(payload):
            raise ChainError(f"payload ended before field {index}")
        tag = payload[i]
        i += 1
        if tag == 0:
            continue
        if tag != 1:
            raise ChainError(f"field {index}: option tag {tag} is not 0 or 1")
        if index == BLOCK:
            out["block"], i = _compact(payload, i)
        elif index == TEMPO:
            out["tempo"], i = _compact(payload, i)
        elif index == NUM_UIDS:
            out["num_uids"], i = _compact(payload, i)
        elif index in (HOTKEYS, COLDKEYS):
            keys, i = _vec_bytes(payload, i, 32)
            out["hotkeys" if index == HOTKEYS else "coldkeys"] = [k.hex() for k in keys]
        elif index == ACTIVE:
            out["active"], i = _vec_bools(payload, i)
        elif index == VALIDATOR_PERMIT:
            out["validator_permit"], i = _vec_bools(payload, i)
        elif index == TOTAL_STAKE:
            out["total_stake"], i = _vec_compact(payload, i)
        else:  # pragma: no cover - we never request these
            raise ChainError(f"field {index} was returned but this decoder does not know its type")

    if i != len(payload):
        raise ChainError(
            f"payload has {len(payload) - i} trailing byte(s): the layout changed, "
            "refusing to guess"
        )
    if "hotkeys" not in out:
        raise ChainError("payload is missing the hotkey list")
    return out


# --------------------------------------------------------------------------- rpc


class ChainClient:
    """Minimal read-only subtensor client. Stdlib only, one connection per call."""

    def __init__(self, url: str = DEFAULT_RPC, timeout: float = 20.0):
        self.url = url
        self.timeout = timeout
        self._id = 0

    def call(self, method: str, params: list[Any] | None = None) -> Any:
        self._id += 1
        body = json.dumps(
            {"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or []}
        ).encode()
        request = urllib.request.Request(
            self.url, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read())
        except urllib.error.URLError as exc:
            raise ChainError(f"{self.url}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ChainError(f"{self.url}: response was not JSON: {exc}") from exc
        if "error" in data:
            raise ChainError(f"{method}: {data['error'].get('message', data['error'])}")
        return data.get("result")

    def chain(self) -> str | None:
        try:
            return self.call("system_chain")
        except ChainError:
            return None

    def head_block(self) -> int | None:
        try:
            header = self.call("chain_getHeader")
        except ChainError:
            return None
        if not header or "number" not in header:
            return None
        return int(header["number"], 16)

    def selective_metagraph(self, netuid: int) -> bytes:
        result = self.call("subnetInfo_getSelectiveMetagraph", [netuid, list(REQUESTED)])
        if result is None:
            raise ChainError(f"subnet {netuid} is not reportable on this node")
        try:
            raw = bytes(result)
        except (TypeError, ValueError) as exc:
            raise ChainError(f"metagraph payload was not bytes: {exc}") from exc
        # The RPC returns Option<SelectiveMetagraph> as bytes: a lone 0x00 is
        # None, which is how a node says "this netuid is not reportable here".
        if raw == b"\x00":
            raise ChainError(f"subnet {netuid} is not reportable on this node (answered None)")
        return raw

    def capture(self, netuid: int) -> Capture:
        payload = self.selective_metagraph(netuid)
        fields = decode_selective_metagraph(payload)
        hotkeys = fields["hotkeys"]
        stakes = fields.get("total_stake") or []
        if len(stakes) != len(hotkeys):
            raise ChainError(
                f"stake vector has {len(stakes)} entries for {len(hotkeys)} hotkeys"
            )
        coldkeys = fields.get("coldkeys") or []
        active = fields.get("active") or []
        permits = fields.get("validator_permit") or []
        neurons = [
            Neuron(
                uid=uid,
                hotkey=hotkey,
                coldkey=coldkeys[uid] if uid < len(coldkeys) else None,
                stake=stakes[uid],
                validator=bool(permits[uid]) if uid < len(permits) else False,
                active=bool(active[uid]) if uid < len(active) else False,
            )
            for uid, hotkey in enumerate(hotkeys)
        ]
        return Capture(
            netuid=fields["netuid"],
            block=fields.get("block", 0),
            tempo=fields.get("tempo", 0),
            num_uids=fields.get("num_uids", len(neurons)),
            neurons=neurons,
            rpc=self.url,
            captured_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            chain=self.chain(),
            extra={"head_block": self.head_block()},
        )


# --------------------------------------------------------------------- scenario


def capture_to_scenario(
    capture: Capture,
    name: str | None = None,
    top: int | None = None,
    active_only: bool = False,
    validators_only: bool = False,
    protocol: str = "yuma",
    seed: int = 7,
    rounds: int = 6,
    questions_per_round: int = 16,
) -> dict[str, Any]:
    """Turn a capture into a scenario dict that `parse_scenario` accepts.

    Stake is kept exactly as the chain reports it (in alpha, not rounded), so a
    mechanism that reacts to stake concentration sees the real concentration.
    Behaviour is left at `honest` on purpose: the point is to replay the subnet's
    *shape*, then edit the miners you want to turn into an attacker.
    """
    neurons = capture.neurons
    if validators_only:
        neurons = [n for n in neurons if n.validator]
    if active_only:
        neurons = [n for n in neurons if n.active]
    if top is not None:
        neurons = sorted(neurons, key=lambda n: n.stake, reverse=True)[:top]
    if not neurons:
        raise ChainError("no neurons left after filtering")
    if sum(n.stake for n in neurons) <= 0:
        raise ChainError("every selected neuron has zero stake; the simulation would divide by zero")

    miners = [
        {"uid": n.uid, "stake": n.stake_alpha, "quality": 1.0}
        for n in sorted(neurons, key=lambda n: n.uid)
    ]
    description = (
        f"Live capture of subnet {capture.netuid} ({capture.chain or 'subtensor'}) at block "
        f"{capture.block}, {capture.captured_at}. {len(miners)} neurons, "
        f"{sum(1 for n in neurons if n.validator)} with a validator permit, "
        f"{sum(1 for n in neurons if n.active)} active, total stake "
        f"{capture.total_stake_alpha:,.0f} alpha. Stake is exactly what the chain reported; "
        f"behaviour is left honest so you can pick the attacker."
    )
    return {
        "name": name or f"live_netuid{capture.netuid}",
        "description": description,
        "seed": seed,
        "rounds": rounds,
        "questions_per_round": questions_per_round,
        "transport": "inproc",
        "timeout_ms": 250,
        "validator": {"protocol": protocol, "bond_decay": 0.7, "tolerance": 0.2},
        "expect": {
            "min_honest_weight_share": 0.5,
            "max_consensus_error": 0.2,
        },
        "miners": miners,
    }


def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value) if isinstance(value, float) else str(value)
    text = str(value)
    if text == "" or any(c in text for c in ":#{}[],&*?|-<>=!%@`\"'\\\n"):
        return json.dumps(text)
    return text


def scenario_yaml(scenario: dict[str, Any]) -> str:
    """Write the scenario as YAML without needing PyYAML installed."""
    lines: list[str] = ["# Captured from a live Bittensor subnet — edit the behaviours, keep the stakes."]
    for key, value in scenario.items():
        if key == "miners":
            lines.append("miners:")
            for miner in value:
                body = ", ".join(f"{k}: {_yaml_scalar(v)}" for k, v in miner.items())
                lines.append(f"  - {{{body}}}")
        elif key == "validator":
            lines.append("validator:")
            for k, v in value.items():
                lines.append(f"  {k}: {_yaml_scalar(v)}")
        elif key == "expect":
            lines.append("expect:")
            for k, v in value.items():
                lines.append(f"  {k}: {_yaml_scalar(v)}")
        elif key == "description":
            lines.append("description: >")
            lines.append(f"  {value}")
        else:
            lines.append(f"{key}: {_yaml_scalar(value)}")
    return "\n".join(lines) + "\n"


def write_scenario(scenario: dict[str, Any], path: str | Path, force: bool = False) -> Path:
    target = Path(path)
    if target.suffix not in {".yaml", ".yml", ".json"}:
        target = target.with_suffix(".yaml")
    if target.exists() and not force:
        raise ChainError(f"{target} already exists (pass --force to overwrite)")
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix == ".json":
        target.write_text(json.dumps(scenario, indent=2) + "\n")
    else:
        target.write_text(scenario_yaml(scenario))
    return target
