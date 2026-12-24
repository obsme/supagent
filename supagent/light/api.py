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
ROWS, TEXT, LONG = 60, 4000, 1500                            # rows of an answer, characters of its text, of the description of `ask`
FRESH = 300.0                                                # seconds the description of `ask` is kept for a user
bp = Blueprint("supagent_api", __name__, url_prefix=PATH)
_BUSY: dict[str, Any] = {"n": 0, "lock": threading.Lock()}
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

    def listed(self, username: str) -> dict[str, Any]:
        said = self.description if isinstance(self.description, str) else self.description(username)
        return {"name": self.name, "description": " ".join(said.split()) if isinstance(self.description, str) else said,
                "parameters": {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in self.parameters.items()}, "required": list(self.parameters),
                               "additionalProperties": False}}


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
    if plan is not None and w is not None:                    # (0.18.0) several figures, two dates, a computation: each row says which
        rows = several.rows(agent.readings, plan, w, ROWS)
    for r in agent.readings if plan is None else ():
        for x in r.lines[:ROWS - len(rows)]:
            rows.append({k: v for k, v in {
                "of": r.title, "name": x.name, "value": x.value, "unit": r.unit, "shown": say.fig(x.value, r.unit, False), "usual": x.usual, "change_percent": x.change,
                "unusual": say._odd(x), "peak": x.peak, "peak_at": x.peak_at, "last": x.last}.items() if v not in (None, "")})
    target = agent.target
    return {"text": text, "data": {
        "sources": routing.sources_of(target) if target is not None else [], "limited_to": dict(target.where) if target is not None else {},
        "period": {"said": w.label, "from": w.start.isoformat(), "to": w.end.isoformat()} if w is not None else {}, "rows": rows,
        "notes": agent.notes,
        "not_read": [f"{r.title}: {r.reason or r.status}" for r in agent.readings if r.state == "unknown"][:20],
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

    from supagent.light import entities, routing
    from supagent.models import KObject, Source

    viewer = entities.Viewer(username)
    out = ["Answers a question about this platform with figures, each compared with its usual value: technical metrics (Prometheus), records and logs (OpenSearch), dashboards. "
           "It finds the source by itself: say what you want to know, not where it is. One whole question in plain words, English or French: the thing, the measure, the period. "
           "Nothing is remembered between two calls. Examples: \"CPU usage of srv-1 yesterday\", \"how many failed jobs by application in the last 24 hours\"."]
    engines = {s.id: s.backend for s in db.session.query(Source) if s.id in viewer.sources}
    n = dict(db.session.query(KObject.kind, db.func.count()).filter(KObject.source_id.in_(engines), KObject.gone_at.is_(None), KObject.kind.in_(("metric", "index"))).group_by(KObject.kind).all()) if engines else {}
    if n.get("metric"):
        out.append(f"METRICS: {n['metric']:,}; for a server its CPU, memory, disk, network and load.")
    if n.get("index"):
        some = db.session.query(KObject).filter(KObject.source_id.in_(engines), KObject.kind == "index", KObject.gone_at.is_(None), KObject.description.isnot(None)).all()
        some.sort(key=lambda o: -float((o.stats or {}).get("docs") or 0))
        out.append(f"RECORDS: {n['index']:,} indices" + (", such as " + "; ".join(f"{o.name}: {own.cut(' '.join(o.description.split()), 90).splitlines()[0]}" for o in some[:8]) if some else "") + ".")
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
         route, {"question": "the question, as for ask"}, heavy=True),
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
                    raise Asked(403, "The Superset user of this caller may not use the agent (role AI Agent)")
                return work(user)
            finally:
                db.session.remove()
    except NotAllowed as ex:
        raise Asked(403, str(ex)) from ex


@bp.get("")
def tools() -> Response:
    from supagent import __version__

    return _json({"name": "supagent", "version": __version__, "tools": _as_user(lambda user: [t.listed(user) for t in TOOLS.values()])})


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
        from supagent.light.reading import _short
        from supagent.runner import Cancelled

        status = 504 if isinstance(ex, Cancelled) else 500
        if status == 500:
            log.warning("supagent: the tool %s failed", name, exc_info=True)
        raise Asked(status, f"No answer within {setting('api.seconds', 50)} s: ask for a shorter period or one thing" if status == 504 else f"Not read: {_short(ex)}") from ex
    finally:
        log.info("supagent: tools API: %s ran %s: %s in %.1f s, LLM calls: %s", g.supagent_caller[0], name, status, time.monotonic() - began, calls)


def _in_turn(tool: Tool, work: Callable[[], Any]) -> Any:
    """At most `api.at_once` questions at a time in this web process: the others are told to come back, the pages of Superset stay served."""
    if not tool.heavy:
        return work()
    with _BUSY["lock"]:
        if _BUSY["n"] >= max(1, int(setting("api.at_once", 2) or 2)):
            raise Asked(429, "Other questions are being answered: ask again in a few seconds", Retry_After="5")
        _BUSY["n"] += 1
    try:
        return work()
    finally:
        with _BUSY["lock"]:
            _BUSY["n"] -= 1
