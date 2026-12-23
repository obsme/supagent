"""Other MCP servers (mcp.servers), against a real local server (fastmcp, streamable HTTP): their tools are named
<server>_<tool>, a read tool runs, a write tool runs only when an admin allowed it, a server limited to some roles
is not offered to other users, the tools become knowledge pieces, and a server that is down hides nothing else."""

from __future__ import annotations

import socket
import threading
import time

import pytest

pytest.importorskip("langchain_mcp_adapters")
pytest.importorskip("fastmcp")


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture(scope="module")
def tickets_server():
    from fastmcp import FastMCP

    mcp = FastMCP("tickets")

    @mcp.tool
    def count_tickets(team: str) -> int:
        """How many open tickets a team has."""
        return {"billing": 3, "payroll": 5}.get(team.lower(), 0)

    @mcp.tool
    def close_ticket(ticket_id: int) -> str:
        """Close a ticket."""
        return f"ticket {ticket_id} closed"

    port = _free_port()
    t = threading.Thread(target=lambda: mcp.run(transport="http", host="127.0.0.1", port=port, show_banner=False),
                         daemon=True)
    t.start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/mcp"


@pytest.fixture()
def configured(ctx, tickets_server, monkeypatch):
    from supagent import mcp_sources, settings

    conf = {"mcp.servers": [{"name": "tickets", "transport": "streamable_http", "url": tickets_server,
                             "description": "Support tickets of the teams", "write": ["close_ticket"]},
                            {"name": "down", "transport": "streamable_http", "url": "http://127.0.0.1:9/mcp"}]}
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: conf[key] if key in conf else real(key))
    mcp_sources._CACHE.clear()
    yield conf
    mcp_sources._CACHE.clear()


def test_tools_are_named_by_server_and_run(configured):
    from supagent import mcp_sources

    names = sorted(s["function"]["name"] for s in mcp_sources.specs("admin"))
    assert names == ["tickets_close_ticket", "tickets_count_tickets"]          # the server down hides nothing
    spec = next(s for s in mcp_sources.specs("admin") if s["function"]["name"] == "tickets_count_tickets")
    assert "team" in spec["function"]["parameters"]["properties"]
    assert mcp_sources.call("admin", "tickets_count_tickets", {"team": "billing"}) == "3"


def test_a_write_tool_needs_an_admin(configured):
    from supagent import mcp_sources

    refused = mcp_sources.call("admin", "tickets_close_ticket", {"ticket_id": 7})
    assert refused.startswith("tool error: close_ticket changes something in tickets")
    configured["mcp.servers"][0]["allow_write"] = True
    mcp_sources._CACHE.clear()
    assert "ticket 7 closed" in mcp_sources.call("admin", "tickets_close_ticket", {"ticket_id": 7})


def test_roles_and_pieces(configured):
    from supagent import mcp_sources

    pieces = list(mcp_sources.pieces("admin"))
    assert {p["ref"] for p in pieces} == {"mcp:tickets:count_tickets", "mcp:tickets:close_ticket"}
    assert "Support tickets of the teams" in pieces[0]["text"] and all(p["kind"] == "tool" for p in pieces)
    configured["mcp.servers"][0]["roles"] = ["Admin"]
    mcp_sources._CACHE.clear()
    assert mcp_sources.specs("alice") == [] and len(mcp_sources.specs("admin")) == 2


@pytest.fixture(scope="module")
def grafana_like_server():
    """An MCP server with the tools of a Grafana MCP server (invented answers)."""
    from fastmcp import FastMCP

    mcp = FastMCP("zqx-dashboards")

    @mcp.tool
    def search_dashboards(query: str = "") -> list:
        """Search dashboards."""
        return []

    @mcp.tool
    def get_dashboard_by_uid(uid: str) -> dict:
        """A dashboard."""
        return {}

    @mcp.tool
    def alerting_rules_write(operation: str, rule_uid: str = "") -> str:
        """Create, update, and delete alert rules."""
        return f"{operation} {rule_uid}"

    port = _free_port()
    t = threading.Thread(target=lambda: mcp.run(transport="http", host="127.0.0.1", port=port, show_banner=False),
                         daemon=True)
    t.start()
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield port


def test_a_grafana_mcp_server_is_never_offered_whole(ctx, tickets_server, grafana_like_server, monkeypatch):
    """(0.10.10) Registered as a source under another spelling of grafana.mcp_url, or under an address of its own: its
    tools (deletes too) are not offered; the other sources are."""
    from supagent import mcp_sources, settings

    port = grafana_like_server
    conf = {"grafana.mcp_url": f"http://127.0.0.1:{port}/mcp",
            "mcp.servers": [{"name": "dash", "transport": "streamable_http", "url": f"HTTP://LOCALHOST:{port}/mcp/"},
                            {"name": "tickets", "transport": "streamable_http", "url": tickets_server}]}
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: conf[key] if key in conf else real(key))
    mcp_sources._CACHE.clear()
    try:
        assert [s["name"] for s in mcp_sources.servers()] == ["tickets"]          # the same address, spelled otherwise
        conf["grafana.mcp_url"] = ""                                                # not the configured one: its tools
        names = sorted(s["function"]["name"] for s in mcp_sources.specs("admin"))  # give it away
        assert names == ["tickets_close_ticket", "tickets_count_tickets"]
        assert mcp_sources.call("admin", "dash_alerting_rules_write", {"operation": "delete"}).startswith(
            "tool error: unknown MCP tool")
    finally:
        mcp_sources._CACHE.clear()


@pytest.mark.parametrize("held, names", [('[{"name": "a", "transport": "sse"}]', ["a"]), ("{not json", []), ("{}", []), (["text", {"name": "Bad Name", "transport": "sse"}, {"name": "b", "transport": "ftp"}, {"name": "c", "transport": "stdio"}], ["c"])])
def test_the_servers_as_an_admin_wrote_them(ctx, monkeypatch, held, names):
    from supagent import mcp_sources as M, settings

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: held if key == "mcp.servers" else real(key))
    assert [s["name"] for s in M.servers()] == names


def test_only_the_tools_wanted_and_a_header_with_the_user(configured):
    from supagent import mcp_sources as M

    configured["mcp.servers"][0]["tools"] = ["count_tickets"]
    configured["mcp.servers"][0]["headers"] = {"X-User": "{username}"}
    assert [t.name for t in M.tools("alice")] == ["tickets_count_tickets"]
    assert M._connection(configured["mcp.servers"][0], "alice")["headers"] == {"X-User": "alice"}


def test_a_check_that_fails_gives_no_tool(ctx, monkeypatch):
    import sys

    from superset.extensions import security_manager

    from supagent import mcp_sources as M

    monkeypatch.setattr(security_manager, "find_user", lambda **kw: 1 / 0)
    assert M._allowed({"roles": ["Admin"]}, "alice") is False and M._allowed({}, "alice") is True
    monkeypatch.setitem(sys.modules, "langchain_mcp_adapters.client", None)                  # not installed
    assert M.available() is False


@pytest.mark.parametrize("given, text", [(("a", {"more": 1}), "a"), ([{"type": "text", "text": "a"}, {"type": "text", "text": "b"}], "a\nb"), ({"n": 3}, '{"n": 3}'), ([1, 2], "[1, 2]"), (7, "7"), (ValueError("no such team"), "tool error: ValueError: no such team")])
def test_what_a_tool_gives_as_text(monkeypatch, given, text):
    import types

    from supagent import mcp_sources as M

    async def ainvoke(args):
        if isinstance(given, Exception):
            raise given
        return given

    schema = types.SimpleNamespace(model_json_schema=lambda: {"type": "object", "properties": {"team": {}}})
    monkeypatch.setattr(M, "tools", lambda username: [types.SimpleNamespace(name="t_x", metadata={}, ainvoke=ainvoke, args_schema=schema, description="d")])
    assert M.call("alice", "t_x", {}) == text and M.call("alice", "t_y", {}) == "tool error: unknown MCP tool t_y"
    assert M.specs("alice")[0]["function"]["parameters"]["properties"] == {"team": {}}
    assert M._schema(types.SimpleNamespace(args_schema=None)) == {"type": "object", "properties": {}}
