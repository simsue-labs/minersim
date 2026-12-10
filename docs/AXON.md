# The mock axon wire protocol

`transport: http` gives every miner its own HTTP server on `127.0.0.1`, starting at
`base_port` in scenario order. The model behind it is the same `AnswerEngine` used by
`inproc`, so answers and scores are identical across transports (asserted in
`tests/test_minersim.py::test_http_values_match_inproc`).

## Endpoints

### `POST /query`

Request body (JSON):

```json
{"round": 3, "qid": 7, "truth": 0.42}
```

Responses:

| status | body | meaning |
|---|---|---|
| 200 | `{"uid": 1, "value": 0.44, "latency_ms": 5.0}` | a scored answer |
| 500 | `{"error": "error", "latency_ms": 5.0}` | the miner failed this query |
| 503 | `{"error": "inactive", "latency_ms": 250.0}` | churned / not serving |
| 504 | `{"error": "timeout", "latency_ms": 600.0}` | answer latency exceeds the deadline |
| 400 | `{"error": "bad request"}` | malformed body |

A 504 is returned immediately with the *modelled* latency rather than making the caller wait
600 ms for a failure it would get anyway. The validator observes exactly what a real deadline
produces: no answer, counted as a failure.

### `GET /health`

```json
{"uid": 1, "status": "ok"}
```

## Driving it from your own validator

```bash
minersim serve sybil --port 18300
```

```
mock axons for sybil: 10 miners
  uid   0 honest         http://127.0.0.1:18300/query
  uid   7 sybil:ring     http://127.0.0.1:18307/query
  ...
```

Any code that can POST JSON can now act as the validator — a `btcli`-shaped loop, a
notebook, a CI job. Replace the real `dendrite` call with:

```python
requests.post(f"http://127.0.0.1:{port}/query",
              json={"round": r, "qid": q, "truth": t}, timeout=0.25)
```

When the mock is not enough, the integration seam is `Validator` in
`minersim/validator.py`: subclass it and override `_consensus` / `_weights` to run your
subnet's real mechanism against the same scenarios.

## Timeouts and the deadline

| modelled latency | HTTP transport | inproc transport |
|---|---|---|
| ≤ `timeout_ms` | sleeps, then 200 | returns the value |
| > `timeout_ms` | immediate 504 `timeout` | returns `timeout` |

Both count as a failed query. This is why `latency_spike` reports a 50% failure rate: five of
ten miners answer in 600 ms against a 250 ms deadline.
