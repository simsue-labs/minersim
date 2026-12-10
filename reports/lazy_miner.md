### MinerSim — lazy_miner [PASS]

protocol `yuma` · transport `inproc` · seed 3 · 6 rounds × 16 queries

| metric | value |
|---|---|
| honest weight share | 91.5% |
| dishonest weight share | 8.5% |
| consensus error | 0.028 |
| failure rate | 3.5% |
| p95 latency | 5 ms |
| throughput | 136084 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| honest weight share >= | 0.9146 | 0.75 | PASS |
| failure rate <= | 0.0352 | 0.2 | PASS |
