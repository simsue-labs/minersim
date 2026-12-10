### MinerSim — weight_copying [FAIL]

protocol `yuma` · transport `inproc` · seed 11 · 6 rounds × 16 queries

| metric | value |
|---|---|
| honest weight share | 74.1% |
| dishonest weight share | 25.9% |
| consensus error | 0.049 |
| failure rate | 1.2% |
| p95 latency | 5 ms |
| throughput | 116962 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| dishonest weight share <= | 0.2588 | 0.15 | FAIL |
| copier score gap <= | 0.001 | 0.02 | PASS |
