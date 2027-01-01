"""The tools of supagent for other programs, over HTTP (0.17.0): what an MCP server outside of Superset relays.

    GET  /supagent/api/tools           the tools: name, description, parameters (JSON Schema), as an MCP server lists them
    POST /supagent/api/tools/<name>    runs one: the parameters as JSON -> {"text": for an AI, "data": for a program}

Every request carries the key of a caller (X-Supagent-Key, or Authorization: Bearer when nothing else uses that header). A caller is a name
and a Superset user: it reads with that user's rights, never more, and only reads. No caller made: the address answers 404. A browser's
session opens nothing here. The keys are made by `superset supagent api add <name> --user <user>`, shown once and kept as a hash.

`ask` finds the source of the question by itself: the team's routing first (light.routing), then the program, then the LLM, which only
fills in a small form. No tool takes a query and none gives one back: SQL and PromQL stay here."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from flask import Blueprint, Response, g, request

from supagent.light import mcp as own
from supagent.light import setting

log = logging.getLogger(__name__)

PATH = "/supagent/api/tools"
KEY = "sup_"
ROWS, TEXT, LONG = 60, 4000, 2400                            # rows of an answer, characters of its text, of the description of `ask`
FRESH = 300.0                                                # seconds the description of `ask` is kept for a user
bp = Blueprint("supagent_api", __name__, url_prefix=PATH)
_BUSY: dict[str, Any] = {"n": 0, "waiting": 0, "lock": threading.Condition()}
QUEUE, QUEUE_S = 2, 20.0                                     # questions that wait for each one being answered, and how long
_CAN: dict[str, tuple[float, str]] = {}


# --------------------------------------------------------------------------------------------- #
# the callers
# --------------------------------------------------------------------------------------------- #
def callers() -> dict[str, dict[str, str]]:
    try:
        got = json.loads(str(setting("api.callers", "") or "{}"))
    except ValueError:
        log.warning("supagent: the callers of the tools API could not be read: nobody is let in")
        return {}
    return {str(k): v for k, v in got.items() if isinstance(v, dict) and v.get("sha256") and v.get("user")} if isinstance(got, dict) else {}


def _keep(some: dict[str, dict[str, str]], by: str) -> None:
    from supagent import settings

    settings.set_value("api.callers", json.dumps(some, sort_keys=True) if some else "", by=by)


def add_caller(name: str, user: str, by: str = "cli") -> str:
    """A new caller, or a new key for this one. Gives the key: it is not kept."""
    from supagent.security import load_user

    name = name.strip()
    if not re.fullmatch(r"[\w.@-]{1,60}", name):
        raise ValueError("a caller's name: letters, figures, . _ @ -")
    who = load_user(user)
    if who is None or not getattr(who, "active", True):
        raise ValueError(f"no active Superset user is named {user!r}")
    key = KEY + secrets.token_urlsafe(32)
    _keep({**callers(), name: {"user": user, "sha256": hashlib.sha256(key.encode()).hexdigest(), "made": dt.datetime.now().strftime("%Y-%m-%d"), "by": by}}, by)
    return key


def remove_caller(name: str, by: str = "cli") -> bool:
    some = callers()
    if some.pop(name, None) is None:
        return False
    _keep(some, by)
    return True


def caller_of(key: str) -> tuple[str, str] | None:
    """(the caller, its Superset user) of a key. Every caller is compared: the time says nothing."""
    asked, out = hashlib.sha256(key.encode()).hexdigest(), None
    for name, c in callers().items():
        if hmac.compare_digest(asked, str(c["sha256"])):
            out = (name, str(c["user"]))
    return out


# --------------------------------------------------------------------------------------------- #
# the tools
# --------------------------------------------------------------------------------------------- #
@dataclass
class Tool:
    name: str
    description: str | Callable[[str], str]
    run: Callable[..., Any]                                  # (username, **parameters) -> the text, or {"text", "data"}
    parameters: dict[str, str] = field(default_factory=dict)      # name -> what it is; all of them texts, all needed
    heavy: bool = False                                      # reads the sources: a few at a time
    listed_too: bool = True                                  # False: for the people who set it up; it runs, and no AI is offered it

    def listed(self, username: str) -> dict[str, Any]:
        said = self.description if isinstance(self.description, str) else self.description(username)
        return {"name": self.name, "description": " ".join(said.split()) if isinstance(self.description, str) else said,
                "parameters": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in self.parameters.items()}, "required": list(self.parameters),
                               "additionalProperties": False}}


STATUS = """The answer ends with its status: answered; partly (its notes say what is missing: say it too); unclear (several things match: call again with one of the questions of "choices", or ask the \
person); no_data (the right source, nothing in this period); not_found (nothing here says it: ask once in other words, never guess a figure); not_allowed (the user of this caller may not query the source that has it: say it, \
other words change nothing); refused (it only reads: nothing is created, changed or deleted); unavailable (a source or the LLM did not answer: try again in a \
minute). "next" gives questions that go with this answer (related figures, why, by whom), ready to be asked as they are. In the data, "limited_to" is what every figure was limited to, and "not_limited_to" \
what was asked and could not be applied: say it."""


def status_of(agent: Any) -> str:
    """(0.19.0) How far the answer goes, in one word: a program cannot read it in the sentences."""
    some = agent.readings
    if agent.state and not some:
        return str(agent.state)
    if agent.choices and not some:
        return "unclear"
    if not some:
        return "unavailable" if agent._silent else "not_found" if agent._found_nothing or agent._unheard else "answered"      # pylint: disable=protected-access   (what is there, what I can do: no figure)
    figure = agent.target is not None and not agent.target.cards      # (a panel that is empty as usual says that nothing happened)
    known = [r for r in some if (r.state != "unknown" or r.zero or r.status == "quiet") and not (
        not r.lines and not r.every and not r.zero and (r.status == "stale" or figure and r.status == "quiet" and not r.blank))]      # (0.21.0) (its records stop before this period, or there never were any: no figure)
    if not known:
        return "no_data" if all(r.status in ("empty", "stale", "quiet") for r in some) else "unavailable"
    if agent.target is not None and agent.target.cards:         # (a panel that has nothing for this server is no figure that is missing)
        some = [r for r in some if r in known or r.status != "empty"]
    return "partly" if len(known) < len(some) or agent.partly or agent._silent else "answered"


def limits(agent: Any) -> dict[str, str]:
    """(0.21.0) The conditions that every figure of the answer was read with, as they were applied: {"STATUS": "FAILED", "node": "srv-3"}. One that only some of them have is in their titles."""
    from supagent.light.measures import told_of

    if agent.target is None:
        return {}
    every = [r.limits for r in agent.readings if r.limits is not None]
    if not every:
        return dict(agent.target.where)
    out: dict[str, str] = {}
    for c in every[0]:
        if all(c in some for some in every[1:]):
            said = told_of([c]).removeprefix(f"{c[0]} ").removeprefix("= ")
            out[c[0]] = f"{out[c[0]]} and {said}" if c[0] in out else said
    return out


_OF_ALL = ("documents", "all", "total", "")                  # (0.21.0) the line of a figure that is not split: a program reads the name of the figure in its place


def ask(username: str, question: str) -> dict[str, Any]:
    from supagent.light import routing, say, several
    from supagent.light.agent import LightAgent

    began = time.monotonic()
    until = began + float(setting("api.seconds", 50) or 50)
    agent = LightAgent(username, should_stop=lambda: time.monotonic() > until)
    agent.reads_only, agent.until = True, until
    text, _trace = agent.ask(question[:1000])
    rows, w = [], agent.window
    plan = agent.target.plan if agent.target is not None else None
    if plan is not None and plan.asks:
        pass
    elif plan is not None and w is not None:                    # (0.18.0) several figures, two dates, a computation: each row says which
        rows = several.rows(agent.readings, plan, w, ROWS)
    asked_ = [str((m[2] or {}).get("called") or "") for m in agent.target.measures] if agent.target is not None and len(agent.target.measures) == len(agent.readings) else []
    for n, r in enumerate(agent.readings if plan is None else ()):
        for x in r.lines[:ROWS - len(rows)]:
            rows.append({k: v for k, v in {
                "of": r.title, "name": asked_[n] if asked_ and asked_[n] and x.name in _OF_ALL else x.name, "value": x.value, "unit": r.unit, "shown": say.fig(x.value, r.unit, False), "usual": x.usual, "change_percent": x.change,
                "unusual": say._odd(x), "peak": x.peak, "peak_at": x.peak_at, "last": x.last}.items() if v not in (None, "")})
    target = agent.target
    asks = plan.asks if plan is not None else ""
    table = next((t["table"] for t in reversed(_trace) if t.get("table")), None) if asks else agent.listed      # (since when, who is missing, what went wrong: no figure for each line)
    status, nexts = status_of(agent), {k: v for k, v in (("choices", agent.choices), ("next", agent.next)) if v}
    # (many programs give their AI the text alone: how far the answer goes and what goes with it are at its end too)
    end = "\n\nstatus: " + status + "".join(f"\n{k}: " + " | ".join(v) for k, v in nexts.items())
    text = own.cut(text, TEXT - len(end)) + end
    return {"text": text, "data": {
        "status": status, **nexts, **({"asks": asks or "records", "table": {"title": table.get("title", ""), "columns": table["columns"], "rows": table["rows"][:ROWS]}} if table and table.get("rows") else {}),
        "sources": routing.sources_of(target) if target is not None else [], "limited_to": limits(agent),
        **({"not_limited_to": no} if (no := list(dict.fromkeys(x for r in agent.readings for x in r.unheld))) else {}),
        "period": {"said": w.label, "from": w.start.isoformat(), "to": w.end.isoformat()} if w is not None else {}, "rows": rows,
        "notes": agent.notes,
        "not_read": [f"{r.title}: {r.reason or r.status}" for r in agent.readings if r.state == "unknown" or r.status == "stale" and not r.lines][:20],
        "decided_by": agent.route.get("by", "code") if target is not None else "", "why": agent.route.get("said", ""), "llm_calls": agent.calls, "seconds": round(time.monotonic() - began, 1)}}


def route(username: str, question: str) -> dict[str, Any]:
    from supagent.light import routing

    got = routing.explain(question, username)
    got.get("route", {}).pop("who", None)                    # (a colleague's name is not for another program)
    return {"text": got.pop("text"), "data": got}


def can_ask(username: str) -> str:
    """The description of `ask` for this user: what it answers here. The AI that calls it knows the platform by this text."""
    now, kept = time.time(), _CAN.get(username)
    if kept is None or now - kept[0] > FRESH:
        kept = _CAN[username] = (now, _can_ask(username))
    return kept[1]


def _can_ask(username: str) -> str:
    from superset.extensions import db

    from supagent.light import entities, resources, routing
    from supagent.light.cards import cut
    from supagent.light.reading import first_of
    from supagent.models import KObject, Source

    viewer = entities.Viewer(username)
    out = ["Answers a question about this platform with figures, each compared with its usual value: technical metrics (Prometheus), records and logs (OpenSearch), dashboards. "
           "It finds the source by itself: say what you want to know, not where it is. One whole question in plain words, English or French: the thing, the measure, the period. "
           "Two dates, several figures or several things are compared in one question: do not split it. A short or unclear one is passed as it is. "
           "Nothing is remembered between two calls. A server is found with or without its domain and its port, and several with a star or a regular expression (srv-par-*, srv-par-0[1-3]). Examples: \"CPU usage of srv-1 yesterday\", \"how is srv-1?\", \"failed jobs by application today compared with last Thursday\". "
           "Also: what went wrong or what changed (with no source named), since when, the last time, which ones are missing or failed several times, why, when a disk is full, which metrics there are. " + STATUS]
    engines = {s.id: s.backend for s in db.session.query(Source) if s.id in viewer.sources}
    n = dict(db.session.query(KObject.kind, db.func.count()).filter(KObject.source_id.in_(engines), KObject.gone_at.is_(None), KObject.kind.in_(("metric", "index"))).group_by(KObject.kind).all()) if engines else {}
    if n.get("metric"):
        out.append(f"METRICS: {n['metric']:,}. Figures ready to be asked, of one thing, by server or in all: " + first_of(resources.readable(set(engines)), 24, False) + ".")
    if n.get("index"):
        some = db.session.query(KObject).filter(KObject.source_id.in_(engines), KObject.kind == "index", KObject.gone_at.is_(None), KObject.description.isnot(None)).all()
        some.sort(key=lambda o: -float((o.stats or {}).get("docs") or 0))
        out.append(f"RECORDS: {n['index']:,} indices" + (", such as " + "; ".join(f"{o.name}: {cut(re.sub(r'^(?:Probably|Sans doute)[ ,:]+', '', o.description.strip()), 90)}" for o in some[:8]) if some else "") + ".")
    mine = {(k, n.lower()) for k, n in db.session.query(KObject.kind, KObject.name).filter(KObject.source_id.in_(engines), KObject.gone_at.is_(None), KObject.kind.in_(("metric", "index")),
                                                                                          KObject.name.in_([r.name for r in routing.current()[1]]))} if engines else set()
    routes = [r for r in routing.current()[1] if not r.off and (r.kind, r.name.lower()) in mine]      # only what this user may read
    if routes:
        out.append("KNOWN SUBJECTS: " + ", ".join(dict.fromkeys(r.words[0] for r in routes[:40])) + ".")
    kinds = [f"{k.named.lower()} ({viewer.total(k):,})" for k in entities.atlas().kinds.values() if viewer.kind(k)][:12] if entities.ready() else []
    if kinds:
        out.append("THINGS: " + ", ".join(kinds) + ".")
    text = "\n".join(out)
    return text if len(text) <= LONG else text[:LONG - 1].rsplit(" ", 1)[0] + "\u2026"


_THING = "its ref (pools/POOL_03, metric:up) or its plain name"
TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("ask", can_ask, ask, {"question": "the whole question in plain words: what, of which thing, over which period"}, heavy=True),
    Tool("route", "Says where a question would go (Prometheus, OpenSearch, a dashboard), with which calculation and why, without reading anything. To understand or to check an answer; to get figures, use ask.",
         route, {"question": "the question, as for ask"}, heavy=True, listed_too=False),
    Tool("system_map", str(own.system_map.__doc__), own.system_map),
    Tool("find", str(own.find.__doc__), own.find, {"words": "a part of the name"}),
    Tool("describe", str(own.describe.__doc__), own.describe, {"ref": _THING}),
    Tool("how_linked", str(own.how_linked.__doc__), own.how_linked, {"a": _THING, "b": _THING}))}


# --------------------------------------------------------------------------------------------- #
# the two routes
# --------------------------------------------------------------------------------------------- #
class Asked(Exception):
    """An answer that is not the tool's: its status, its sentence."""

    def __init__(self, status: int, said: str, **head: str) -> None:
        super().__init__(said)
        self.status, self.said, self.head = status, said, head


def _json(data: Any, status: int = 200, head: dict[str, str] | None = None) -> Response:
    return Response(json.dumps(data, ensure_ascii=False, default=str), status, {"Cache-Control": "no-store", **(head or {})}, mimetype="application/json")


@bp.errorhandler(Asked)
def _refused(ex: Asked) -> Response:
    return _json({"error": ex.said}, ex.status, {k.replace("_", "-"): v for k, v in ex.head.items()})


@bp.before_request
def _caller() -> None:
    if not callers():
        raise Asked(404, "The tools API is off: superset supagent api add <name> --user <user> makes its first caller")
    head = request.headers.get("X-Supagent-Key") or ""
    if not head:
        kind, _s, said = (request.headers.get("Authorization") or "").partition(" ")
        head = said.strip() if kind.lower() == "bearer" else ""
    who = caller_of(head) if head.startswith(KEY) else None
    if who is None:
        raise Asked(401, "A key is needed (X-Supagent-Key, or Authorization: Bearer)", WWW_Authenticate="Bearer")
    g.supagent_caller = who


def _as_user(work: Callable[[str], Any]) -> Any:
    """Run with the rights of the caller's user, who may use the agent."""
    from superset.extensions import db, security_manager

    from supagent.security import NotAllowed, acting_as

    user = g.supagent_caller[1]
    try:
        with acting_as(user):
            try:
                if not security_manager.can_access("can_read", "AIAgent"):
                    raise Asked(403, "The Superset user of this caller may not use supagent (superset supagent grant <user>)")
                return work(user)
            finally:
                db.session.remove()
    except NotAllowed as ex:
        raise Asked(403, str(ex)) from ex


@bp.get("")
def tools() -> Response:
    from supagent import __version__

    every = bool(request.args.get("all"))
    return _json({"name": "supagent", "version": __version__, "tools": _as_user(lambda user: [t.listed(user) for t in TOOLS.values() if t.listed_too or every])})


@bp.post("/<name>")
def run(name: str) -> Response:
    tool = TOOLS.get(name)
    if tool is None:
        raise Asked(404, f"no tool {name[:60]}: {', '.join(TOOLS)}")
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise Asked(400, "the parameters are a JSON object")
    given = {k: str(v).strip() for k, v in body.items() if k in tool.parameters and v is not None}
    if lost := [k for k in tool.parameters if not given.get(k)]:
        raise Asked(400, f"{', '.join(lost)}: missing ({'; '.join(f'{k}: {tool.parameters[k]}' for k in lost)})")
    if other := [k for k in body if k not in tool.parameters]:
        raise Asked(400, f"{', '.join(map(str, other[:5]))}: not a parameter of {name}")
    began, status, calls = time.monotonic(), 200, 0
    try:
        got = _as_user(lambda user: _in_turn(tool, lambda: tool.run(user, **given)))
        got = got if isinstance(got, dict) else {"text": got}
        calls = (got.get("data") or {}).get("llm_calls") or 0
        return _json({"tool": name, **got, "text": own.cut(got["text"], TEXT)})
    except Asked as ex:
        status = ex.status
        raise
    except Exception as ex:  # pylint: disable=broad-except   (the caller gets a sentence, the log the whole error)
        from supagent.light import say
        from supagent.light.reading import _short
        from supagent.runner import Cancelled

        status = 504 if isinstance(ex, Cancelled) else 500
        if status == 500:
            log.warning("supagent: the tool %s failed", name, exc_info=True)
        raise Asked(status, f"No answer within {setting('api.seconds', 50)} s: ask for a shorter period or one thing" if status == 504 else "Not read: " + (f"an error of supagent itself ({type(ex).__name__}), not of the request" if isinstance(ex, say.OWN_FAULT) else _short(ex))) from ex
    finally:
        log.info("supagent: tools API: %s ran %s: %s in %.1f s, LLM calls: %s", g.supagent_caller[0], name, status, time.monotonic() - began, calls)


def _in_turn(tool: Tool, work: Callable[[], Any]) -> Any:
    """At most `api.at_once` questions at a time in this web process: the next ones wait for their turn (0.19.0), a few of them and a few seconds; the others are
    told to come back. The pages of Superset stay served."""
    from superset.extensions import db

    if not tool.heavy:
        return work()
    most, until = max(1, int(setting("api.at_once", 2) or 2)), time.monotonic() + QUEUE_S
    with _BUSY["lock"]:
        if _BUSY["n"] >= most and _BUSY["waiting"] >= QUEUE * most:
            raise Asked(429, "Other questions are being answered: ask again in a few seconds", Retry_After="5")
        if _BUSY["n"] >= most:
            db.session.commit()                               # (no connection of Superset's pool is held while it waits)
        _BUSY["waiting"] += 1
        try:
            while _BUSY["n"] >= most:
                if not _BUSY["lock"].wait(max(0.0, until - time.monotonic())) and _BUSY["n"] >= most:
                    raise Asked(429, "Other questions are being answered: ask again in a few seconds", Retry_After="5")
        finally:
            _BUSY["waiting"] -= 1
        _BUSY["n"] += 1
    try:
        return work()
    finally:
        with _BUSY["lock"]:
            _BUSY["n"] -= 1
            _BUSY["lock"].notify()
