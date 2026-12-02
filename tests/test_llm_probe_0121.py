"""(0.12.1) The LLM is probed (one GET /models, no retries, llm.probe_seconds) before a draft of the overview or a sort
of To review: an unreachable server asks nothing and costs seconds."""
from __future__ import annotations

import http.server
import socket
import threading
import time

import pytest

from tests.test_overview_0120 import world  # noqa: F401  pylint: disable=unused-import
from tests.test_triage_0120 import groups, parked  # noqa: F401  pylint: disable=unused-import


class _Stub(http.server.BaseHTTPRequestHandler):
    seen: list = []

    def do_GET(self):  # noqa: N802
        _Stub.seen.append((self.path, self.headers.get("Authorization")))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


@pytest.fixture()
def stub():
    _Stub.seen = []
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/v1"
    srv.shutdown()
    srv.server_close()


@pytest.fixture(autouse=True)
def fresh_cache():
    from supagent import llm as L

    L._PROBES.clear()
    yield
    L._PROBES.clear()


def _refused() -> str:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}/v1"


def _configure(monkeypatch, base):
    from supagent import settings

    real = settings.get
    mine = {"llm.base_url": base, "llm.auth": "token", "llm.token": "tok", "llm.probe_seconds": 2}
    monkeypatch.setattr(settings, "get", lambda key, *a, **k: mine[key] if key in mine else real(key, *a, **k))


def test_probe_ok(ctx, stub, monkeypatch):
    from supagent import llm as L

    _configure(monkeypatch, stub)
    assert L.reachable() == (True, "")
    assert _Stub.seen == [("/v1/models", "Bearer tok")]


def test_probe_cached(ctx, stub, monkeypatch):
    from supagent import llm as L

    _configure(monkeypatch, stub)
    assert L.reachable()[0] and L.reachable()[0]
    assert len(_Stub.seen) == 1


def test_probe_down_is_false_with_why(ctx, monkeypatch):
    from supagent import llm as L

    base = _refused()
    _configure(monkeypatch, base)
    t = time.monotonic()
    ok, why = L.reachable()
    assert ok is False and why and time.monotonic() - t < 5


def test_probe_down_no_call(world, groups, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent import llm as L
    from supagent.knowledge import overview, triage
    from supagent.models import Triage

    asked = []
    monkeypatch.setattr(L.LLM, "chat", lambda self, *a, **k: asked.append(1) or {"content": "{}"})
    _configure(monkeypatch, _refused())
    t = time.monotonic()
    out = overview.draft()
    assert time.monotonic() - t < 10 and asked == [] and out["projects"]
    L._PROBES.clear()
    t = time.monotonic()
    got = triage.sort()
    assert time.monotonic() - t < 10 and asked == []
    assert got["llm_calls"] == 0 and got["unknown"] == 30
    rows = db.session.query(Triage).all()
    assert len(rows) == 30 and all("not reachable (probe)" in r.reason for r in rows)


def test_a_given_llm_is_not_probed(groups, monkeypatch):  # noqa: F811
    from supagent.knowledge import triage
    from tests.test_triage_0120 import FakeLLM

    _configure(monkeypatch, _refused())
    llm = FakeLLM("fits")
    assert triage.sort(llm=llm)["fits"] == 30 and len(llm.asked) == 3


def test_a_hanging_middleware_is_bounded_too(ctx, stub, monkeypatch):
    """(0.12.1) llm.auth middleware: the token call of the probe is bounded by llm.probe_seconds as well (a token
    server that never answers made the probe wait 60 s): not reachable, in time, the middleware said."""
    from supagent import llm as L
    from supagent import settings

    hung = socket.socket()                     # listens, never accepts: the connection is made, no answer ever comes
    hung.bind(("127.0.0.1", 0))
    hung.listen(8)
    real = settings.get
    mine = {"llm.base_url": stub, "llm.auth": "middleware", "llm.probe_seconds": 1,
            "llm.middleware.token_url": f"http://127.0.0.1:{hung.getsockname()[1]}/token",
            "llm.middleware.consumer_key": "k", "llm.middleware.consumer_secret": "s"}
    monkeypatch.setattr(settings, "get", lambda key, *a, **k: mine[key] if key in mine else real(key, *a, **k))
    L._TOKENS.clear()
    try:
        t = time.monotonic()
        ok, why = L.reachable()
        took = time.monotonic() - t
    finally:
        hung.close()
        L._TOKENS.clear()
    assert ok is False and "middleware" in why and took < 4
    assert _Stub.seen == []                    # no GET without its token
