"""The live-chain reader: fixture decode, refusals, and scenario conversion.

The fixture is a real `subnetInfo_getSelectiveMetagraph` payload from finney
(subnet 1, block 9,701,209), so these tests fail if the decoder drifts from the
bytes a public node actually returned — with no network in CI.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from minersim.chain import (
    RAO,
    Capture,
    ChainClient,
    ChainError,
    Neuron,
    capture_to_scenario,
    decode_selective_metagraph,
    scenario_yaml,
)
from minersim.scenarios import parse_scenario

DATA = Path(__file__).parent / "data"
PAYLOAD = (DATA / "metagraph_netuid1.scale").read_bytes()
EXPECTED = json.loads((DATA / "metagraph_netuid1.json").read_text())


class DecodeTest(unittest.TestCase):
    def test_decodes_a_real_payload_exactly(self):
        fields = decode_selective_metagraph(PAYLOAD)
        self.assertEqual(fields["netuid"], EXPECTED["netuid"])
        self.assertEqual(fields["block"], EXPECTED["block"])
        self.assertEqual(fields["tempo"], EXPECTED["tempo"])
        self.assertEqual(fields["num_uids"], EXPECTED["num_uids"])
        self.assertEqual(len(fields["hotkeys"]), EXPECTED["hotkeys"])
        self.assertEqual(sum(fields["validator_permit"]), EXPECTED["validators"])
        self.assertEqual(sum(fields["active"]), EXPECTED["active"])
        self.assertEqual(sum(fields["total_stake"]), EXPECTED["total_stake_rao"])

    def test_vectors_line_up(self):
        fields = decode_selective_metagraph(PAYLOAD)
        for name in ("hotkeys", "coldkeys", "active", "validator_permit", "total_stake"):
            self.assertEqual(len(fields[name]), fields["num_uids"], name)

    def test_hotkeys_are_account_ids(self):
        fields = decode_selective_metagraph(PAYLOAD)
        self.assertTrue(all(len(h) == 64 for h in fields["hotkeys"]))
        self.assertEqual(len(set(fields["hotkeys"])), len(fields["hotkeys"]))

    def test_trailing_bytes_are_refused(self):
        with self.assertRaises(ChainError) as ctx:
            decode_selective_metagraph(PAYLOAD + b"\x00")
        self.assertIn("layout changed", str(ctx.exception))

    def test_truncated_payload_is_refused(self):
        with self.assertRaises(ChainError):
            decode_selective_metagraph(PAYLOAD[: len(PAYLOAD) // 2])

    def test_wrong_discriminant_is_refused(self):
        with self.assertRaises(ChainError) as ctx:
            decode_selective_metagraph(b"\x02" + PAYLOAD[1:])
        self.assertIn("discriminant", str(ctx.exception))

    def test_empty_payload_is_refused(self):
        with self.assertRaises(ChainError):
            decode_selective_metagraph(b"")

    def test_none_option_says_the_subnet_is_not_reportable(self):
        # A node answers a netuid it does not report with Option::None, one byte.
        with self.assertRaises(ChainError) as ctx:
            decode_selective_metagraph(b"\x00")
        self.assertIn("not reportable", str(ctx.exception))


class FakeNode(ChainClient):
    """A node that answers from memory, so `capture()` is tested without sockets."""

    def __init__(self, payload: bytes = PAYLOAD):
        super().__init__("memory://node")
        self.payload = payload

    def call(self, method, params=None):
        if method == "system_chain":
            return "Bittensor"
        if method == "chain_getHeader":
            return {"number": hex(EXPECTED["block"])}
        if method == "subnetInfo_getSelectiveMetagraph":
            return list(self.payload)
        raise ChainError(f"unexpected method {method}")


class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.capture = FakeNode().capture(EXPECTED["netuid"])

    def test_capture_reads_every_neuron(self):
        self.assertEqual(len(self.capture.neurons), EXPECTED["hotkeys"])
        self.assertEqual(self.capture.block, EXPECTED["block"])
        self.assertEqual(self.capture.chain, "Bittensor")
        self.assertEqual([n.uid for n in self.capture.neurons][:3], [0, 1, 2])

    def test_summary_reports_the_real_shape(self):
        summary = self.capture.summary()
        self.assertEqual(summary["neurons"], EXPECTED["hotkeys"])
        self.assertEqual(summary["validators"], EXPECTED["validators"])
        self.assertEqual(summary["active"], EXPECTED["active"])
        self.assertAlmostEqual(
            summary["total_stake_alpha"], EXPECTED["total_stake_rao"] / RAO, places=3
        )
        self.assertAlmostEqual(sum(summary[k] for k in ("neurons", "num_uids")), 512)

    def test_stake_is_kept_in_alpha_not_rounded_to_integers(self):
        scenario = capture_to_scenario(self.capture)
        stakes = [m["stake"] for m in scenario["miners"]]
        self.assertEqual(len(stakes), EXPECTED["hotkeys"])
        self.assertAlmostEqual(sum(stakes), self.capture.total_stake_alpha, places=6)
        # A subnet whose stakes are all under one alpha unit would otherwise look empty.
        self.assertTrue(any(0 < s < 1 for s in stakes))

    def test_scenario_parses_and_runs_through_the_loader(self):
        scenario = capture_to_scenario(self.capture)
        parsed = parse_scenario(scenario, source="<capture>")
        self.assertEqual(parsed.name, "live_netuid1")
        self.assertEqual(len(parsed.miners), EXPECTED["hotkeys"])
        self.assertEqual(parsed.protocol, "yuma")
        self.assertIn("block", parsed.description)

    def test_yaml_written_without_pyyaml_parses_back(self):
        import yaml

        scenario = capture_to_scenario(self.capture)
        text = scenario_yaml(scenario)
        again = parse_scenario(yaml.safe_load(text), source="<yaml>")
        self.assertEqual(len(again.miners), len(scenario["miners"]))
        self.assertEqual(again.miners[2].stake, round(self.capture.neurons[2].stake_alpha, 12) or again.miners[2].stake)
        self.assertEqual(again.description.strip(), parse_scenario(scenario, "<d>").description.strip())

    def test_validators_only_keeps_permits(self):
        scenario = capture_to_scenario(self.capture, validators_only=True)
        self.assertEqual(len(scenario["miners"]), EXPECTED["validators"])

    def test_active_only_keeps_active_neurons(self):
        scenario = capture_to_scenario(self.capture, active_only=True)
        self.assertEqual(len(scenario["miners"]), EXPECTED["active"])

    def test_top_keeps_the_largest_stakes(self):
        scenario = capture_to_scenario(self.capture, top=8)
        stakes = sorted((m["stake"] for m in scenario["miners"]), reverse=True)
        biggest = sorted((n.stake_alpha for n in self.capture.neurons), reverse=True)[:8]
        self.assertEqual(stakes, biggest)

    def test_all_zero_stake_is_refused(self):
        empty = Capture(
            netuid=1,
            block=1,
            tempo=99,
            num_uids=2,
            neurons=[
                Neuron(0, "00" * 32, None, 0, False, True),
                Neuron(1, "11" * 32, None, 0, False, True),
            ],
            rpc="memory://node",
            captured_at="2026-12-12T00:00:00Z",
        )
        with self.assertRaises(ChainError):
            capture_to_scenario(empty)

    def test_a_node_error_is_a_chain_error_not_a_traceback(self):
        class Broken(FakeNode):
            def call(self, method, params=None):
                raise ChainError("connection refused")

        with self.assertRaises(ChainError):
            Broken().capture(1)

    def test_an_unlisted_netuid_is_refused_with_a_readable_message(self):
        class Unlisted(FakeNode):
            def call(self, method, params=None):
                if method == "subnetInfo_getSelectiveMetagraph":
                    return [0]  # Option::None
                return super().call(method, params)

        with self.assertRaises(ChainError) as ctx:
            Unlisted().capture(9999)
        self.assertIn("not reportable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
