### MinerSim — churn [PASS]

protocol `yuma` · transport `inproc` · seed 17 · 8 rounds × 12 queries

| metric | value |
|---|---|
| honest weight share | 95.1% |
| dishonest weight share | 4.9% |
| consensus error | 0.025 |
| failure rate | 13.9% |
| p95 latency | 250 ms |
| throughput | 143261 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| honest weight share >= | 0.9506 | 0.8 | PASS |
| failure rate <= | 0.1389 | 0.3 | PASS |
