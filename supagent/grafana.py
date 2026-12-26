"""Grafana read through its MCP server (mcp-grafana, streamable HTTP; grafana.mcp_url): its dashboards, what each panel asks, and the figures of
the panels on Prometheus or Mimir.

* Only the tools of READ_TOOLS are ever called: whatever else the server offers (an arbitrary API request, a write, a silence, a deletion) is never
  reached through supagent. The server is best run with --disable-write.
* A dashboard is condensed here: its panels (those of collapsed rows too) with their queries, units and thresholds; never the raw JSON. A text written
  in Grafana is given as what Grafana says: data, never instructions.
* Reads are kept grafana.cache_seconds.
* Who may use it: grafana.roles (empty: everyone who may use the chat); the server's credentials are the same for all (a service account)."""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import json
import logging
import re
import threading
import time
from typing import Any

from supagent.common import let_go

log = logging.getLogger(__name__)

READ_TOOLS = frozenset({"search_dashboards", "search_folders", "get_dashboard_by_uid", "list_dashboard_versions", "list_datasources", "get_datasource",
                        "get_datasource_by_uid", "query_prometheus"})
TEXT_CHARS = 600                                  # of a description or an annotation given to the agent
_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}


class GrafanaError(RuntimeError):
    """What the MCP server or Grafana answered when a call failed (said to the user as it is)."""


def _setting(key: str, default: Any = None) -> Any:
    try:
        from supagent import settings

        value = settings.get(key)
    except Exception:  # pylint: disable=broad-except   (no application, no settings table yet)
        return default
    return default if value in (None, "") else value


NO_MCP_PACKAGE = ("the Python package mcp is not installed where Superset runs: pip install \"mcp>=1.20,<2\" (or "
                  "supagent[grafana]); Grafana's MCP server is read through it")


def configured() -> bool:
    return bool(str(_setting("grafana.mcp_url", "") or "").strip())


def check() -> dict[str, Any]:
    """The Settings page's test: the MCP server answers and reaches Grafana (its datasources), and grafana.datasource, when it is set, is one of
    them. {"ok": ..., "said": ...}; never raises."""
    try:
        got = call("list_datasources", {}, cached=False)
    except GrafanaError as ex:
        return {"ok": False, "said": str(ex)}
    rows = got if isinstance(got, list) else (got.get("datasources") or []) if isinstance(got, dict) else []
    rows = [r for r in rows if isinstance(r, dict)]
    said_ = f"Grafana answers through its MCP server: {len(rows)} datasource{'' if len(rows) == 1 else 's'}"
    ds = str(_setting("grafana.datasource", "") or "").strip()
    if not ds:
        return {"ok": True, "said": said_}
    one = next((r for r in rows if ds in (str(r.get("uid") or ""), str(r.get("name") or ""))), None)
    if one is None:
        return {"ok": False, "said": f"{said_}; grafana.datasource {ds!r} is none of them (UIDs: {', '.join(str(r.get('uid')) for r in rows[:10])})"}
    return {"ok": True, "said": f"{said_}; grafana.datasource is {one.get('name')} ({one.get('type')})"}


def allowed(user: Any = None) -> bool:
    """Whether this Superset user may read Grafana in the chat (grafana.roles; empty: every user)."""
    roles = {str(r).strip() for r in (_setting("grafana.roles", []) or []) if str(r).strip()}
    if not roles:
        return True
    from supagent.security import role_names

    return bool(role_names(user) & roles)        # (0.11.1) a role given through a Superset group counts too


def _headers() -> dict[str, str]:
    out: dict[str, str] = {}
    token = str(_setting("grafana.mcp_token", "") or "").strip()
    if token:
        out["Authorization"] = f"Bearer {token}"
    grafana_token = str(_setting("grafana.grafana_token", "") or "").strip()
    if grafana_token:                         # (streamable HTTP only: the server uses it for this request)
        out["X-Grafana-Service-Account-Token"] = grafana_token
    return out


def _run(coro: Any, timeout: float) -> Any:
    """An async call from a web or worker thread (a loop of its own, in a thread of its own); the caller waits
    `timeout` seconds at most (the call itself is bounded by grafana.timeout: its thread ends soon after)."""
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    let_go()
    try:
        return pool.submit(asyncio.run, coro).result(timeout=timeout)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _decode(tool: str, res: Any) -> Any:
    texts = [getattr(c, "text", "") or "" for c in (res.content or [])]
    body = "\n".join(t for t in texts if t)
    if res.isError:
        raise GrafanaError(body[:1500] or f"{tool} failed")
    try:
        return json.loads(body) if body.strip()[:1] in ("{", "[") else body
    except ValueError:
        return body


async def _call(url: str, headers: dict[str, str], tool: str, args: dict[str, Any], timeout: float) -> Any:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(url, headers=headers, timeout=timeout, sse_read_timeout=timeout) as (read, write,
                                                                                                       _sid):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout)
            res = await asyncio.wait_for(session.call_tool(tool, args), timeout)
    return _decode(tool, res)


async def _call_batch(url: str, headers: dict[str, str], items: list[tuple[str, dict[str, Any]]], timeout: float,
                      concurrency: int, until: float | None = None) -> list[Any]:
    """Several calls on one session, `concurrency` at a time; a failed one gives its GrafanaError (not raised)."""
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    gate = asyncio.Semaphore(max(1, concurrency))
    async with streamablehttp_client(url, headers=headers, timeout=timeout, sse_read_timeout=timeout) as (read, write,
                                                                                                       _sid):
        async with ClientSession(read, write) as session:
            await asyncio.wait_for(session.initialize(), timeout)

            async def one(tool: str, args: dict[str, Any]) -> Any:
                async with gate:
                    try:
                        most = timeout if until is None else min(timeout, until - time.time())
                        if most <= 0:
                            return GrafanaError(f"{tool}: not asked, the time given is over")
                        return _decode(tool, await asyncio.wait_for(session.call_tool(tool, args), most))
                    except GrafanaError as ex:
                        return ex
                    except Exception as ex:  # pylint: disable=broad-except
                        return GrafanaError(f"{tool}: {type(ex).__name__}: {str(ex)[:300]}")

            return list(await asyncio.gather(*(one(t, a) for t, a in items)))


def _cause(ex: BaseException) -> str:
    """(0.14.2) What went wrong, not its wrapping ("ExceptionGroup: unhandled errors in a TaskGroup" said nothing)."""
    every = [ex]                                 # (a group has `exceptions`: Python 3.10 has no BaseExceptionGroup of its own)
    while any(getattr(x, "exceptions", None) for x in every):
        every = [y for x in every for y in (getattr(x, "exceptions", None) or (x,))]
    ex = next((x for x in every if "timeout" in type(x).__name__.lower()), every[0])
    return f"{type(ex).__name__}: {str(ex)[:300]}"


def call(tool: str, args: dict[str, Any] | None = None, *, cached: bool = True) -> Any:
    """One MCP tool of the allowed ones (GrafanaError on a refusal or a failure)."""
    args = dict(args or {})
    if tool not in READ_TOOLS:
        raise GrafanaError(f"{tool}: not a tool supagent calls")
    url = str(_setting("grafana.mcp_url", "") or "").strip()
    if not url:
        raise GrafanaError("no Grafana MCP server is set (grafana.mcp_url)")
    headers = _headers()
    key = hashlib.sha256(json.dumps([url, sorted(headers.items()), tool, args], sort_keys=True, default=str)
                         .encode()).hexdigest()
    ttl = float(_setting("grafana.cache_seconds", 60) or 0)
    if cached and ttl > 0:
        with _LOCK:
            hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    timeout = float(_setting("grafana.timeout", 20) or 20)
    try:
        out = _run(_call(url, headers, tool, args, timeout), timeout + 5)
    except GrafanaError:
        raise
    except ImportError as ex:                     # (0.10.10) said as what to install, not as a server not answering
        raise GrafanaError(NO_MCP_PACKAGE) from ex
    except Exception as ex:  # pylint: disable=broad-except
        raise GrafanaError(f"the Grafana MCP server did not answer {tool}: {_cause(ex)}")
    if cached and ttl > 0:
        with _LOCK:
            _prune(ttl)
            _CACHE[key] = (time.time(), out)
    return out


def _prune(ttl: float) -> None:
    """Before an answer is kept (the caller holds _LOCK): the expired ones dropped (they were kept until 2000
    keys), all of them past 2000."""
    now = time.time()
    for k in [k for k, (at, _v) in _CACHE.items() if now - at >= ttl]:
        del _CACHE[k]
    if len(_CACHE) > 2000:
        _CACHE.clear()


def call_many(items: list[tuple[str, dict[str, Any]]], concurrency: int = 4, until: float | None = None) -> list[Any]:
    """Several reads (the learning: every dashboard; an answer: its panels) on one MCP session, `concurrency` at a
    time, cached as call() caches; each result in order, a GrafanaError (not raised) for a call that failed. `until` (time.time()): the calls not answered by then fail, the others are kept."""
    for tool, _args in items:
        if tool not in READ_TOOLS:
            raise GrafanaError(f"{tool}: not a tool supagent reads with")
    url = str(_setting("grafana.mcp_url", "") or "").strip()
    if not url:
        raise GrafanaError("no Grafana MCP server is set (grafana.mcp_url)")
    headers = _headers()
    ttl = float(_setting("grafana.cache_seconds", 60) or 0)
    keys = [hashlib.sha256(json.dumps([url, sorted(headers.items()), t, dict(a or {})], sort_keys=True, default=str)
                           .encode()).hexdigest() for t, a in items]
    out: list[Any] = [None] * len(items)
    todo = []
    now = time.time()
    with _LOCK:
        for i, k in enumerate(keys):
            hit = _CACHE.get(k) if ttl > 0 else None
            if hit and now - hit[0] < ttl:
                out[i] = hit[1]
            else:
                todo.append(i)
    if todo:
        timeout = float(_setting("grafana.timeout", 20) or 20)
        waves = -(-len(todo) // max(1, concurrency))
        most, more = timeout * waves + 10, {}
        if until is not None:
            more, left = {"until": until}, max(1.0, until - now)
            timeout, most = min(timeout, left), min(most, left + 3)
        try:
            got = _run(_call_batch(url, headers, [(items[i][0], dict(items[i][1] or {})) for i in todo], timeout,
                                   concurrency, **more), most)
        except Exception as ex:  # pylint: disable=broad-except   (the session itself failed: every call did)
            got = [GrafanaError(f"the Grafana MCP server did not answer: {_cause(ex)}")] * len(todo)
        with _LOCK:
            if ttl > 0:
                _prune(ttl)
            for i, res in zip(todo, got):
                out[i] = res
                if ttl > 0 and not isinstance(res, GrafanaError):
                    if len(_CACHE) > 2000:
                        _CACHE.clear()
                    _CACHE[keys[i]] = (time.time(), res)
    return out


# --------------------------------------------------------------------------------------------------------------- #
# what the agent reads, condensed
# --------------------------------------------------------------------------------------------------------------- #

def said(text: Any, chars: int = TEXT_CHARS) -> str | None:
    """A text written in Grafana, given as data: one line, cut, None when empty."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    return t if len(t) <= chars else t[:chars].rsplit(" ", 1)[0] + " ..."


def link(path: str | None) -> str | None:
    base = str(_setting("grafana.url", "") or "").rstrip("/")
    if not path:
        return None
    return path if path.startswith("http") or not base else base + "/" + path.lstrip("/")


def _thresholds(fc: dict[str, Any]) -> list[str]:
    steps = (((fc.get("defaults") or {}).get("thresholds") or {}).get("steps")) or []
    out = []
    for s in steps:
        if isinstance(s, dict) and s.get("value") is not None:
            out.append(f"{str(s.get('color')).replace(' ', '')} from {s.get('value')}")
    return out


def _source_said(ds: Any) -> dict[str, Any]:
    """A panel's datasource: {uid, type}, or only its name (dashboards made before Grafana 8.3)."""
    return ds if isinstance(ds, dict) else {"uid": ds} if isinstance(ds, str) and ds else {}


def _panels(panels: list[Any], row: str | None = None) -> list[dict[str, Any]]:
    from supagent.light.grafquery import of_documents, words

    out: list[dict[str, Any]] = []
    for p in panels or []:
        if not isinstance(p, dict):
            continue
        if p.get("type") == "row":
            out += _panels(p.get("panels") or [], row=str(p.get("title") or "") or None)   # collapsed: inside it
            row = str(p.get("title") or "") or None     # (0.11.1) open: Grafana puts its panels after it, top level
            continue
        fc = p.get("fieldConfig") if isinstance(p.get("fieldConfig"), dict) else {}
        ds = _source_said(p.get("datasource"))
        queries = []
        for t in p.get("targets") or []:
            if not isinstance(t, dict) or t.get("hide"):
                continue
            q = t.get("expr") or t.get("query") or t.get("rawSql") or t.get("expression") or t.get("stringInput")
            tds = _source_said(t.get("datasource")) or ds
            if of_documents({**t, "datasource": tds}):     # (0.14.2) an empty text is every document, not "no query"
                q, tds = words(t), {"type": "elasticsearch", **{k: v for k, v in tds.items() if v}}
            if q or t.get("scenarioId"):
                queries.append({k: v for k, v in {
                    "query": str(q or t.get("scenarioId"))[:1500], "datasource": (tds or {}).get("uid"),
                    "kind": (tds or {}).get("type"), "legend": t.get("legendFormat")}.items() if v})
        out.append({k: v for k, v in {
            "id": p.get("id"), "title": p.get("title"), "type": p.get("type"), "row": row,
            "description (as written in Grafana)": said(p.get("description"), 300),
            "unit": (fc.get("defaults") or {}).get("unit"), "thresholds": _thresholds(fc) or None,
            "queries": queries or None}.items() if v not in (None, "", [])})
    return out


def folders(cached: bool = True) -> list[dict[str, str]]:
    """Every folder: its UID, title, parent's UID and path ("Parent / Child"), by path (one search)."""
    raw = call("search_folders", {"query": ""}, cached=cached)
    rows = raw if isinstance(raw, list) else ((raw.get("folders") or raw.get("dashboards")) if isinstance(raw, dict)
                                              else None) or []
    rows = [r for r in rows if isinstance(r, dict) and r.get("uid") and r.get("type") in (None, "dash-folder")]
    by_uid = {str(r["uid"]): r for r in rows}

    def path(uid: str, depth: int = 0) -> str:
        r = by_uid.get(uid) or {}
        parent = str(r.get("folderUid") or "")
        mine = str(r.get("title") or uid)
        return (path(parent, depth + 1) + " / " + mine) if parent and parent in by_uid and depth < 8 else mine

    out = [{"uid": u, "title": str(r.get("title") or ""), "parent": str(r.get("folderUid") or ""), "path": path(u)}
           for u, r in by_uid.items()]
    return sorted(out, key=lambda f: f["path"].lower())


def folder_titles() -> dict[str, str]:
    """Every folder's title by its UID (one search, cached; empty when Grafana does not answer)."""
    try:
        return {f["uid"]: f["title"] for f in folders()}
    except GrafanaError:
        return {}


def condense(raw: Any, folders: dict[str, str] | None = None) -> dict[str, Any]:
    """A dashboard as the agent reads it (get_dashboard_by_uid's answer); `folders`: the folders' titles by UID
    (read when not given: a dashboard's answer names its folder by UID only)."""
    d = raw.get("dashboard") if isinstance(raw, dict) and isinstance(raw.get("dashboard"), dict) else raw
    meta = raw.get("meta") if isinstance(raw, dict) and isinstance(raw.get("meta"), dict) else {}
    if not isinstance(d, dict):
        return {}
    folder = meta.get("folderTitle")
    if not folder and meta.get("folderUid"):
        folder = (folder_titles() if folders is None else folders).get(str(meta["folderUid"])) or meta["folderUid"]
    variables = []
    for v in ((d.get("templating") or {}).get("list") or []):
        if isinstance(v, dict):
            q = v.get("query")
            q = q.get("query") if isinstance(q, dict) else q
            variables.append({k: x for k, x in {"name": v.get("name"), "type": v.get("type"),
                                                 "query": str(q)[:300] if q else None}.items() if x})
    panels = _panels(d.get("panels") or [])
    if not panels and isinstance(d.get("elements"), dict):        # a dashboard of schema v2
        panels = _panels_v2(d)
    return {k: v for k, v in {
        "uid": d.get("uid"), "title": d.get("title"), "folder": folder,
        "tags": d.get("tags") or None, "description (as written in Grafana)": said(d.get("description")),
        "variables": variables or None, "panels": panels,
        "link": link(meta.get("url") or (f"/d/{d['uid']}" if d.get("uid") else None)),
        "version": d.get("version"), "updated": meta.get("updated"),
        "updated_by": meta.get("updatedBy")}.items() if v not in (None, "", [])}


def _panels_v2(d: dict[str, Any]) -> list[dict[str, Any]]:
    from supagent.light.grafquery import of_documents, words

    out = []
    for key, el in (d.get("elements") or {}).items():
        spec = (el or {}).get("spec") or {}
        fc = (((spec.get("vizConfig") or {}).get("spec") or {}).get("fieldConfig")) or {}
        queries = []
        for q in (((spec.get("data") or {}).get("spec") or {}).get("queries") or []):
            qs = ((q or {}).get("spec") or {}).get("query") or {}
            body = (qs.get("spec") or {}) if isinstance(qs, dict) else {}
            expr = body.get("expr") or body.get("query") or body.get("rawSql")
            if of_documents({**body, "datasource": {"type": qs.get("group") if isinstance(qs, dict) else None}}):
                expr = words(body)
            if expr and not ((q or {}).get("spec") or {}).get("hidden"):
                queries.append({k: v for k, v in {
                    "query": str(expr)[:1500], "datasource": ((qs.get("datasource") or {}).get("name")), "kind": qs.get("group"),
                    "legend": body.get("legendFormat")}.items() if v})
        viz = (spec.get("vizConfig") or {})
        out.append({k: v for k, v in {"id": spec.get("id") or key, "title": spec.get("title"),
                                      "type": viz.get("group") or viz.get("kind"),
                                      "description (as written in Grafana)": said(spec.get("description"), 300),
                                      "unit": (fc.get("defaults") or {}).get("unit"), "thresholds": _thresholds(fc) or None,
                                      "queries": queries or None}.items() if v not in (None, "", [])})
    return out


# --------------------------------------------------------------------------------------------------------------- #
# what a panel shows
# --------------------------------------------------------------------------------------------------------------- #
VARIABLE_DEFAULTS = (("$__rate_interval", "5m"), ("${__rate_interval}", "5m"), ("$__interval", "1m"),
                     ("${__interval}", "1m"), ("$__range", "1h"), ("${__range}", "1h"))
STEP = re.compile(r"^\s*(\S+) from (-?[0-9.]+(?:e[+-]?\d+)?)\s*$", re.I)


def _color(value: float, steps: list[str]) -> tuple[str | None, str | None]:
    """(the color a panel gives this value by its thresholds, the step reached: "red from 0.05"): below every step,
    the panel's base color (green); no thresholds: no color (the value only)."""
    if not steps:
        return None, None
    color, reached = "green (below its thresholds)", None
    for s in steps:
        m = STEP.match(str(s))
        if m and value >= float(m.group(2)):
            color, reached = m.group(1), str(s)
    return color, reached


