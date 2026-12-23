"""The Grafana client over the real MCP protocol, with a server of the test's own (streamable HTTP): the answers decoded, the errors in words,
the sign-in sent, a lot of calls on one session, what is not answered in time; then what is read from odd answers."""
import json
import socket
import threading
import time

import pytest

from test_light_mode import _set


@pytest.fixture(scope="module")
def mcp_server():
    import uvicorn
    from mcp.server.fastmcp import Context, FastMCP

    held: dict = {"headers": [], "calls": []}
    srv = FastMCP("grafana", stateless_http=True)

    @srv.tool()
    def list_datasources(ctx: Context) -> str:
        held["headers"].append(dict(ctx.request_context.request.headers))
        return json.dumps({"datasources": [{"uid": "prom", "name": "Prometheus", "type": "prometheus"}, {"uid": "loki", "name": "Logs", "type": "loki"}]})

    @srv.tool()
    def search_dashboards(query: str = "") -> str:
        held["calls"].append(query)
        if query == "refused":
            raise ValueError("403 no permission")
        if query == "slow":
            time.sleep(3)
        return {"text": "no dashboard", "broken": "{not json"}.get(query) or json.dumps([{"uid": f"u-{query}", "title": query or "all"}])

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    u = uvicorn.Server(uvicorn.Config(srv.streamable_http_app(), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=u.run, daemon=True).start()
    for _ in range(100):
        if u.started:
            break
        time.sleep(0.05)
    held["url"] = f"http://127.0.0.1:{port}/mcp"
    yield held
    u.should_exit = True


@pytest.fixture()
def G(ctx, mcp_server):
    from supagent import grafana

    grafana._CACHE.clear()
    _set(grafana__mcp_url=mcp_server["url"], grafana__mcp_token="tok", grafana__grafana_token="graf", grafana__datasource="prom")
    yield grafana
    grafana._CACHE.clear()
    _set(**dict.fromkeys(("grafana__mcp_url", "grafana__mcp_token", "grafana__grafana_token", "grafana__datasource", "grafana__timeout", "grafana__cache_seconds")))


def test_one_call(G, mcp_server):
    assert G.configured() and G.check() == {"ok": True, "said": "Grafana answers through its MCP server: 2 datasources; grafana.datasource is Prometheus (prometheus)"}
    h = mcp_server["headers"][-1]
    assert h["authorization"] == "Bearer tok" and h["x-grafana-service-account-token"] == "graf"
    _set(grafana__datasource="gone")
    assert not G.check()["ok"] and "none of them (UIDs: prom, loki)" in G.check()["said"]
    _set(grafana__datasource=None)
    assert "set grafana.datasource" in G.check()["said"]
    assert G.call("search_dashboards", {"query": "shop"}) == [{"uid": "u-shop", "title": "shop"}] and G.call("search_dashboards", {"query": "text"}) == "no dashboard" and G.call("search_dashboards", {"query": "broken"}) == "{not json"
    with pytest.raises(G.GrafanaError, match="403 no permission"):
        G.call("search_dashboards", {"query": "refused"})
    n = len(mcp_server["calls"])
    G.call("search_dashboards", {"query": "shop"})
    assert len(mcp_server["calls"]) == n                                       # kept a minute


def test_a_lot_of_calls_on_one_session(G):
    q = lambda *names: [("search_dashboards", {"query": n}) for n in names]  # noqa: E731
    out = G.call_many(q("a", "refused", "b", "text"), concurrency=2)
    assert [r[0]["uid"] if isinstance(r, list) else type(r).__name__ for r in out] == ["u-a", "GrafanaError", "u-b", "str"]
    out = G.call_many(q("c", "slow", "d"), concurrency=1, until=time.time() + 1.5)                          # what is not answered by then fails, the others are kept
    assert out[0][0]["uid"] == "u-c" and isinstance(out[1], G.GrafanaError) and isinstance(out[2], G.GrafanaError)
    with pytest.raises(G.GrafanaError, match="not a tool supagent reads with"):
        G.call_many([("update_dashboard", {})])


def test_no_server_and_a_server_that_does_not_answer(G):
    _set(grafana__mcp_url="http://127.0.0.1:9/mcp", grafana__timeout=2)
    with pytest.raises(G.GrafanaError, match="did not answer"):
        G.call("search_dashboards", {"query": "x"})
    assert all(isinstance(x, G.GrafanaError) for x in G.call_many([("search_dashboards", {"query": "x"})] * 2)) and not G.check()["ok"]
    _set(grafana__mcp_url="")
    for f in (lambda: G.call("search_dashboards", {}), lambda: G.call_many([("search_dashboards", {})])):
        with pytest.raises(G.GrafanaError, match="no Grafana MCP server is set"):
            f()


def test_the_notification_policies(G, monkeypatch):
    tree = {"receiver": "default", "routes": [{"object_matchers": [["team", "=", "shop"]], "receiver": "shop", "continue": True, "routes": [{"matchers": ['severity=~"crit.*"'], "receiver": "pager"}]}, "odd"]}
    points = {"contact_points": [{"name": "shop", "type": "email", "settings": {"addresses": "x"}}, {"name": "pager", "type": "webhook"}]}
    monkeypatch.setattr(G, "call", lambda tool, args=None, **k: tree if args["operation"] == "get_notification_policies" else points)
    said = json.dumps(G.contact_points() if hasattr(G, "contact_points") else G.notifications() if hasattr(G, "notifications") else G._routes(tree))
    assert "pager" in said and "team" in said
    r = G._routes(tree)
    assert r[0] == {"when": ["(everything else)"], "to": "default"} and [x["to"] for x in r] == ["default", "shop", "pager"]
    assert "pager" in json.dumps(G.notified({"team": "shop", "severity": "critical"})) and "default" in json.dumps(G.notified({"team": "x"}))


def test_the_cause_not_its_wrapping():
    """(0.14.2) "ExceptionGroup: unhandled errors in a TaskGroup (2 sub-exceptions)" was the reason shown for a slow server."""
    from supagent.grafana import _cause
    from supagent.light.reading import _short

    slow = ExceptionGroup("unhandled errors in a TaskGroup", [ValueError("x"), ExceptionGroup("again", [TimeoutError()])])
    assert _cause(slow) == "TimeoutError: " and _cause(ExceptionGroup("a", [ValueError("x"), ExceptionGroup("b", [KeyError("y")])])) == "ValueError: x"
    assert _short(RuntimeError(f"the Grafana MCP server did not answer: {_cause(slow.exceptions[1])}")) == "its server did not answer in time"
    assert _short(RuntimeError(_cause(OSError("All connection attempts failed")))) == "its server cannot be reached"
