"""Mock axons: the same deterministic miner model behind two transports.

``InprocTransport`` calls the answer engine directly. ``HttpTransport`` starts one
real HTTP server per miner on localhost and queries it over TCP, so a subnet's
validator code can be pointed at MinerSim without changing a line.

Wire protocol (deliberately tiny, documented in docs/AXON.md)::

    POST /query   {"round": 3, "qid": 7, "truth": 0.42}
               -> 200 {"uid": 1, "value": 0.44, "latency_ms": 5.0}
               -> 500 {"error": "error", "latency_ms": 5.0}
               -> 503 {"error": "inactive"}
               -> 504 {"error": "timeout", "latency_ms": 900.0}
    GET  /health -> {"uid": 1, "status": "ok"}
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .model import AnswerEngine, Response, Scenario


class _Handler(BaseHTTPRequestHandler):
    scenario: Scenario
    engine: AnswerEngine
    uid: int
    quiet = True

    def log_message(self, *args):  # noqa: D401 - silence the default stderr log
        if not self.quiet:
            super().log_message(*args)

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802 - stdlib naming
        if self.path == "/health":
            self._send(200, {"uid": self.uid, "status": "ok"})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802 - stdlib naming
        if self.path != "/query":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            round_id = int(req["round"])
            qid = int(req["qid"])
            truth = float(req["truth"])
        except Exception:
            self._send(400, {"error": "bad request"})
            return

        r = self.engine.answer(self.uid, round_id, qid, truth)
        if r.error == "inactive":
            self._send(503, {"error": "inactive", "latency_ms": r.latency_ms})
            return
        if r.error == "error" or r.value is None:
            self._send(500, {"error": r.error or "empty", "latency_ms": r.latency_ms})
            return
        if r.latency_ms > self.scenario.timeout_ms:
            # A real axon this slow would blow the caller's deadline. Answering
            # 504 right away keeps a scenario fast without changing what the
            # validator observes.
            self._send(504, {"error": "timeout", "latency_ms": r.latency_ms})
            return
        if r.latency_ms > 0:
            time.sleep(min(r.latency_ms / 1000.0, 2.0))
        self._send(200, {"uid": self.uid, "value": r.value, "latency_ms": r.latency_ms})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class AxonFarm:
    """One HTTP server per miner, started on a contiguous port range."""

    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.engine = AnswerEngine(scenario)
        self.servers: list[_Server] = []
        self.ports: dict[int, int] = {}
        self._threads: list[threading.Thread] = []

    def start(self) -> "AxonFarm":
        for i, m in enumerate(self.scenario.miners):
            port = self.scenario.base_port + i
            handler = type(
                f"Handler_{m.uid}",
                (_Handler,),
                {"scenario": self.scenario, "engine": self.engine, "uid": m.uid},
            )
            server = _Server(("127.0.0.1", port), handler)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            self.servers.append(server)
            self._threads.append(t)
            self.ports[m.uid] = port
        return self

    def stop(self) -> None:
        for s in self.servers:
            s.shutdown()
            s.server_close()
        self.servers.clear()

    def __enter__(self) -> "AxonFarm":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()


class HttpTransport:
    """Calls each mock axon over TCP, in parallel, with the scenario deadline."""

    name = "http"

    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.farm = AxonFarm(scenario)
        self._pool = ThreadPoolExecutor(max_workers=max(4, len(scenario.miners)))

    def start(self) -> "HttpTransport":
        self.farm.start()
        return self

    def stop(self) -> None:
        self.farm.stop()
        self._pool.shutdown(wait=False)

    def query(self, uid: int, round_id: int, qid: int, truth: float) -> Response:
        port = self.farm.ports[uid]
        timeout_s = self.scenario.timeout_ms / 1000.0
        body = json.dumps({"round": round_id, "qid": qid, "truth": truth})
        conn = HTTPConnection("127.0.0.1", port, timeout=timeout_s)
        started = time.perf_counter()
        try:
            conn.request("POST", "/query", body, {"Content-Type": "application/json"})
            resp = conn.getresponse()
            payload = json.loads(resp.read() or b"{}")
            wall = (time.perf_counter() - started) * 1000.0
            if resp.status == 200:
                return Response(float(payload["value"]), float(payload.get("latency_ms", wall)))
            err = payload.get("error", f"http {resp.status}")
            return Response(None, float(payload.get("latency_ms", wall)), err)
        except TimeoutError:
            return Response(None, self.scenario.timeout_ms, "timeout")
        except OSError:
            return Response(None, self.scenario.timeout_ms, "unreachable")
        finally:
            conn.close()

    def query_many(self, round_id: int, queries: list[tuple[int, float]]) -> dict[int, Response]:
        """queries: [(qid, truth)] -> {uid: Response} for every miner, in parallel."""
        futures = {}
        for uid in self.farm.ports:
            for qid, truth in queries:
                futures[(uid, qid)] = self._pool.submit(self.query, uid, round_id, qid, truth)
        return {(uid, qid): f.result() for (uid, qid), f in futures.items()}  # type: ignore[return-value]


class InprocTransport:
    """Direct calls into the answer engine: fast, no sockets."""

    name = "inproc"

    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.engine = AnswerEngine(scenario)

    def start(self) -> "InprocTransport":
        return self

    def stop(self) -> None:
        return None

    def query(self, uid: int, round_id: int, qid: int, truth: float) -> Response:
        r = self.engine.answer(uid, round_id, qid, truth)
        if r.value is not None and r.latency_ms > self.scenario.timeout_ms:
            # same deadline rule as the HTTP transport: late == absent
            return Response(None, r.latency_ms, "timeout")
        return r


def make_transport(scenario: Scenario):
    if scenario.transport == "http":
        return HttpTransport(scenario).start()
    return InprocTransport(scenario).start()


def _enter(self):
    return self.start()


def _exit(self, *exc):
    self.stop()


HttpTransport.__enter__ = _enter
HttpTransport.__exit__ = _exit
InprocTransport.__enter__ = _enter
InprocTransport.__exit__ = _exit
