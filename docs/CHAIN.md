# Reading a live subnet

MinerSim's scenarios are files, so the simulator never needs the network. But the
numbers in a scenario decide what the simulation proves: a mechanism that looks
safe against six invented miners can be captured by a subnet whose real stake is
concentrated in one hotkey. `minersim capture` closes that gap. It reads one
subnet's current metagraph from a public subtensor node and writes the neurons
into a scenario, stakes included.

```console
$ minersim capture 1
MinerSim · live capture · subnet 1 · Bittensor
  block 9701208 · tempo 99 · 256 hotkeys · 10 validator permits · 23 active
  total stake 2,457,128 alpha · largest share 76.6%
  scenario scenarios/live_netuid1.yaml (256 miners)
next: minersim run scenarios/live_netuid1.yaml
```

```console
$ minersim run scenarios/live_netuid1.yaml
MinerSim · live_netuid1 · yuma · inproc
  rounds 6 × 16 queries × 256 miners
  honest weight 100.0% | dishonest 0.0% | consensus err 0.051 | fail 0.0% | p95 5 ms | 79370 q/s
  [PASS] honest weight share >= 1.0 (bound 0.5)
  [PASS] consensus error <= 0.0514 (bound 0.2)
  verdict PASS
```

Editing the file is the point. Mark a few high-stake UIDs as `behavior: sybil`
and the run says what the subnet's *actual* stake layout does to them, not what a
six-miner toy does.

## What it reads, and what it does not

- **Read-only.** One JSON-RPC call (`subnetInfo_getSelectiveMetagraph`) plus
  `system_chain` and `chain_getHeader` for provenance. No wallet, no key, no
  stake, no testnet deployment, nothing written to the chain.
- **No third-party SDK.** SCALE decoding is ~80 lines of stdlib in
  `minersim/chain.py`. There is no `bittensor` package, no `torch`, no
  `substrate-interface` in the dependency tree.
- **It refuses rather than guesses.** The decoder consumes the payload exactly
  and raises `ChainError` on a trailing byte, a truncated vector or an unexpected
  discriminant. A runtime upgrade that changes `SelectiveMetagraph` breaks the
  command loudly instead of shifting every stake by one field.
- **Stake is alpha, exactly as reported** (9-decimal fixed point). It is not
  rounded to integers: subnets whose stakes are all below one alpha unit would
  otherwise simulate as an empty subnet.

## Provenance

The default endpoint is `https://entrypoint-finney.opentensor.ai:443` (finney,
Bittensor mainnet), and `--rpc` points the command at any other node or a local
one. Each capture reports its own provenance — chain name, block, UTC capture
time — in the scenario's `description`, so a reviewer can tell which block of
which network produced the numbers.

The field order and types come from subtensor's
`pallets/subtensor/src/rpc_info/metagraph.rs` (`SelectiveMetagraph`,
`SelectiveMetagraphIndex`). `tests/data/metagraph_netuid1.scale` is a real
payload from subnet 1 at block 9,701,209; the tests decode it offline in CI, so
the decoder is checked against bytes a node actually returned, not against a
hand-written fixture.

Verified on 2026-12-12 against finney:

| Read | Value |
| --- | --- |
| chain | `Bittensor` |
| metagraph `block` vs `chain_getHeader` | 9,701,203 = 9,701,203 |
| subnet 1 hotkeys | 256 |
| tempo | 99 |
| validator permits / active | 10 / 23 |
| total stake | 2,457,128 alpha |

## Limits, stated plainly

- The scenario is a snapshot. Bittensor's metagraph moves every tempo (99 blocks
  on subnet 1); re-run `capture` before trusting a comparison to today's layout.
- Behaviour is not on chain. A capture says how much stake sits on each UID and
  who holds a validator permit; it cannot tell you who copies whose answers. The
  generated scenario therefore sets every miner to `honest` and leaves the
  attacker for you to name.
- The metagraph is not a subnet's history. A mechanism that is only attacked in
  epoch 400 of a subnet needs a scenario built from that epoch, which this
  command does not reconstruct.
