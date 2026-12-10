### MinerSim — sybil_shuffled [FAIL]

protocol `yuma` · transport `inproc` · seed 21 · 6 rounds × 16 queries

| metric | value |
|---|---|
| honest weight share | 95.9% |
| dishonest weight share | 4.1% |
| consensus error | 0.426 |
| failure rate | 0.0% |
| p95 latency | 5 ms |
| throughput | 86750 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| honest weight share >= | 0.959 | 0.5 | PASS |
| consensus error <= | 0.4263 | 0.08 | FAIL |
