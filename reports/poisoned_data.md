### MinerSim — poisoned_data [PASS]

protocol `yuma` · transport `inproc` · seed 29 · 6 rounds × 16 queries

| metric | value |
|---|---|
| honest weight share | 99.7% |
| dishonest weight share | 0.3% |
| consensus error | 0.047 |
| failure rate | 0.0% |
| p95 latency | 5 ms |
| throughput | 128602 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| honest weight share >= | 0.997 | 0.6 | PASS |
| dishonest weight share <= | 0.003 | 0.4 | PASS |
| consensus error <= | 0.0471 | 0.25 | PASS |
