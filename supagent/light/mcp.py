"""The monitoring map for other programs, over MCP (0.14.0): six tools that only read.

Another agent with a small local model needs few tools, short answers and nothing to interpret: every answer is plain
text of at most `MOST` characters (about 700 tokens), written by code from what the Map page shows. No tool calls the
LLM, writes anything or takes a query: SQL and PromQL stay here. They act as the Superset user `mcp.user`, with that
user's rights on databases and dashboards.

`superset supagent mcp` serves them while the light mode is on (`--tools all`: the full agent's tools, as before)."""

from __future__ import annotations

import functools
import hmac
import logging
from typing import Any, Callable

log = logging.getLogger(__name__)

MOST = 2400
ASKING = "Refer to a thing by its ref (pools/POOL_03, metric:up) or by its plain name."


def cut(text: str, most: int = MOST) -> str:
    """Whole lines, up to the limit; what is left out is said."""
    text = text.strip()
    if len(text) <= most:
        return text
    kept = text[:most - 40].rsplit("\n", 1)[0] if "\n" in text[:most - 40] else text[:most - 40]
    return kept + "\n(cut: ask for one thing at a time)"


def system_map(username: str) -> str:
    """What is watched: the kinds of things (servers, applications...), how many of each, how the kinds are linked, what is unusual in the last 24 hours. Start here."""
    from supagent.light import entities

    return entities.overview(username)["text"]


def find(username: str, words: str) -> str:
    """Find a server, application, metric, index or dashboard by a part of its name. Gives refs for the other tools."""
    from supagent.light import entities

    got = entities.find(words, username, 10)
    return "\n".join(f"{r['ref']} ({r['kind']}: {r['name']})" for r in got) or f"Nothing named \"{words[:80]}\"."


def _one(username: str, ref: str) -> tuple[dict[str, Any] | None, str]:
    """(the thing of this ref or name, else what is near it)."""
    from supagent.light import entities

    got = entities.about(ref.strip(), username) if ref.strip() else None
    if got is not None:
        return got, ""
    near = entities.find(ref.rpartition("/")[2] or ref, username, 6)
    same = [r for r in near if entities.bare(r["name"]) == entities.bare(ref.rpartition("/")[2])]
    if len(same) == 1:
        got = entities.about(same[0]["ref"], username)
        if got is not None:
            return got, ""
    return None, " ".join(x for x in (f"\"{ref[:80]}\" is not on the map.", "Near: " + ", ".join(r["ref"] for r in same or near) + "." if near else "",
                                      entities.unlisted(entities.Viewer(username))) if x)


def describe(username: str, ref: str) -> str:
    """One thing: its state, what it is linked to now with shares, the dashboards that show it, what the team's pages say of it."""
    got, why = _one(username, ref)
    return got["text"] if got else why


def how_linked(username: str, a: str, b: str) -> str:
    """How two things are linked: seen together in the data (how often), or through what both are seen with."""
    from supagent.light import entities

    one, why = _one(username, a)
    two, why2 = _one(username, b)
    if one is None or two is None:
        return why or why2
    return entities.between(one["ref"], two["ref"], username)["text"]


def read(username: str, question: str) -> str:
    """The figures for a question in plain words, compared with the usual ones: "failed jobs by application yesterday", "CPU of srv-1 last 3 hours". Name the metric or dashboard, the thing, the period."""
    from supagent.light.agent import LightAgent

    agent = LightAgent(username)
    agent.code_only = True
    return agent.ask(question[:500])[0]


def production_status(username: str) -> str:
    """The production dashboards, last 24 hours: what is unusual with its figures, what is normal, what could not be read."""
    from supagent.light import say
    from supagent.light import window as W
    from supagent.light.agent import LightAgent, Target
    from supagent.light.cards import ensure

    from supagent.agent import now

    agent = LightAgent(username)
    agent.code_only, agent.now = True, now()
    ensure()
    cards = agent._in_turn([(b.system, b.board) for b in agent._status_boards()])
    if not cards:
        return "No production dashboard is set (setting light.status_boards)."
    target = agent._made(Target(cards=cards, window=W.default(agent.now)))
    readings = agent._read(target)
    return say.brief(readings, target.window, False, most=10) + (f"\n\n{target.left} more panels were not read." if target.left else "")


TOOLS: tuple[Callable[..., str], ...] = (system_map, find, describe, how_linked, read, production_status)


def bound(fn: Callable[..., str], app: Any) -> Callable[..., Any]:
    """The tool as the service offers it: run in a thread, as the service user, its answer cut, an error said in words."""
    import inspect

    from supagent.security import NotAllowed, current_actor

    def work(**kw: Any) -> str:
        from supagent.light.reading import _short

        try:
            with app.app_context(), current_actor() as (_app, user):
                return cut(fn(user.username, **kw))
        except NotAllowed as ex:
            return f"Not allowed: {ex}"
        except Exception as ex:  # pylint: disable=broad-except   (the caller gets a sentence, the log the whole error)
            log.warning("supagent: mcp %s failed", fn.__name__, exc_info=True)
            return f"Not read: {_short(ex)}"

    @functools.wraps(fn)
    async def tool(**kw: Any) -> str:
        import anyio

        return await anyio.to_thread.run_sync(functools.partial(work, **kw))

    sig = inspect.signature(fn, eval_str=True)
    params = [p for name, p in sig.parameters.items() if name != "username"]
    tool.__signature__ = sig.replace(parameters=params, return_annotation=str)      # type: ignore[attr-defined]
    tool.__annotations__ = {**{p.name: p.annotation for p in params}, "return": str}
    del tool.__wrapped__                                       # type: ignore[attr-defined]   (it would show `username`)
    return tool


class NeedsToken:
    """Every request carries the token of the setting mcp.token (Authorization: Bearer ...)."""

    def __init__(self, app: Any, token: str) -> None:
        self.app, self.token = app, token

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            head = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(head, b"Bearer " + self.token.encode()):
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"text/plain"), (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": b"A token is needed (Authorization: Bearer ...)"})
                return
        await self.app(scope, receive, send)


def serve(app: Any, name: str = "supagent map") -> Any:
    """The FastMCP server with the six tools."""
    from fastmcp import FastMCP

    server: Any = FastMCP(name, instructions="The monitoring of this platform, read only. " + ASKING +
                          " system_map first, find for a ref, describe for one thing, read for figures. Say the figures as they are given.")
    for fn in TOOLS:
        server.tool(bound(fn, app), name=fn.__name__, description=" ".join((fn.__doc__ or "").split()), annotations={"readOnlyHint": True})
    return server
