### MinerSim — latency_spike [PASS]

protocol `yuma` · transport `http` · seed 5 · 5 rounds × 12 queries

| metric | value |
|---|---|
| honest weight share | 100.0% |
| dishonest weight share | 0.0% |
| consensus error | 0.027 |
| failure rate | 50.0% |
| p95 latency | 600 ms |
| throughput | 89 q/s |

| expectation | measured | bound | result |
|---|---|---|---|
| failure rate <= | 0.5 | 0.55 | PASS |
| p95 latency (ms) <= | 600.0 | 600 | PASS |
