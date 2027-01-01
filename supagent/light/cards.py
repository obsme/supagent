"""The dashboards and panels of Superset, Grafana and OpenSearch Dashboards, one row each (supagent_board_card): their
titles, what they read (`uses`: the metrics, the indices, the fields) and what reads their values (`spec`).

A question reads this table, never the systems' lists: listing 300 Grafana dashboards takes seconds, this takes none.
sync() writes it: with the learning, every light.refresh_minutes (beat), with "Refresh the dashboards" on the Settings
page, and at the first question when it is empty. No LLM.

Nothing read is lost, and nothing is lost for one fault: a system that does not answer keeps its rows and says why; a
dashboard that does not answer keeps its own; a panel written in a way nobody expected is a panel "not computed". A
large Grafana that is not read whole in the time given goes on at the next reading, a few minutes later, with the
dashboards never read first; how many are read, of how many, is said."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import sqlalchemy as sa
from superset import db

from supagent.light import SYSTEMS, configured, setting, switched_on
from supagent.models import BoardCard, Meta

log = logging.getLogger(__name__)
STATE = "light_cards"                 # supagent_meta: what the last sync did, per system
CLAIM_S = 60                          # a reading that has not ended this long after its time limit is taken as dead
BOARDS_MAX = 2000                     # Grafana dashboards read at most
AGAIN_S, RETRY_S = 60, 300            # read again after: a reading cut by its time limit, a system that did not answer
RANGE, RANGE_S = "__RANGE__", "__RANGE_S__"      # $__range in a query: replaced by the period read (reading.py)
USES_MAX = 60                         # names kept per panel
NOT_METRICS = set("""sum avg min max count rate irate increase delta idelta by without on ignoring group_left group_right
histogram_quantile topk bottomk quantile stddev stdvar count_values avg_over_time max_over_time min_over_time sum_over_time
count_over_time quantile_over_time last_over_time present_over_time stddev_over_time absent absent_over_time abs ceil floor
round clamp clamp_max clamp_min label_replace label_join vector scalar time timestamp hour minute day_of_week day_of_month
month year days_in_month sort sort_desc exp ln log2 log10 sqrt resets changes deriv predict_linear holt_winters bool and or
unless offset inf nan group le start end sgn histogram_count histogram_sum histogram_avg""".split())


@dataclass
class Found:
    """What one reading of a system gave: its rows, and what it could not read (their rows of before stay)."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    listed: int = 0                                                      # the dashboards the system has (those asked for)
    failed: dict[str, str] = field(default_factory=dict)                 # dashboard -> why it was not read
    past: set[str] = field(default_factory=set)                          # past the most read
    done: set[str] = field(default_factory=set)                          # read already by the part before of the same round
    waiting: list[str] = field(default_factory=list)                     # not read in the time given: the first ones next time
    broken: int = 0                                                      # panels whose description was not understood
    items: list[dict[str, Any]] = field(default_factory=list)            # (0.16.1) for the list where one chooses what is read

    def facts(self) -> dict[str, Any]:
        why = next(iter(self.failed.values()), None)
        return {k: v for k, v in {"listed": self.listed, "failed": len(self.failed), "why": why and why[:300],
                                  "left": len(self.waiting), "over": len(self.past), "broken": self.broken}.items() if v}


def _why(ex: BaseException) -> str:
    return f"{type(ex).__name__}: {' '.join(str(ex).split())[:300]}"


def _broken(row: dict[str, Any], ex: BaseException, found: Found) -> dict[str, Any]:
    """A panel whose description raised: still on its dashboard, its value said as not computed."""
    log.warning("supagent: %s, dashboard %s, panel %s not understood: %s", row["system"], row["board"], row["panel"], _why(ex),
                exc_info=True)
    found.broken += 1
    return {**row, "uses": row.get("uses") or [], "spec": {"why": "the way it is made is not one this version reads"}}


def cut(text: Any, n: int) -> str | None:
    """One line, cut between two words."""
    t = " ".join(str(text or "").split())
    if len(t) <= n:
        return t or None
    kept = t[:n - 1]
    if not t[n - 1].isspace() and " " in kept[n // 2:]:
        kept = kept.rsplit(" ", 1)[0]
    return kept.rstrip(" ,;:(") + "…"


def when(value: Any) -> dt.datetime | None:
    """A system's "last modified" as a UTC datetime without zone (None: not said)."""
    if isinstance(value, dt.datetime):
        d = value
    else:
        try:
            d = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if d.tzinfo is not None:
        d = d.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return d if d.year > 1 else None


def metric_names(expr: str) -> list[str]:
    """The metrics a PromQL expression reads (its functions, labels and strings left out)."""
    q = re.sub(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'', '""', str(expr or ""))
    names = re.findall(r'__name__\s*=~?\s*"([\w:|]+)"', str(expr or ""))
    out = [n for part in names for n in part.split("|")]
    q = re.sub(r"\{[^}]*\}", " ", q)                                  # the matchers
    q = re.sub(r"\[[^\]]*\]", " ", q)                                 # the ranges
    q = re.sub(r"\b(by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)", " ", q)      # the label lists
    for m in re.finditer(r"(?<![\w:$.])([a-zA-Z_:][a-zA-Z0-9_:]*)(?![a-zA-Z0-9_:]|\s*\()", q):
        w = m.group(1)
        if w.lower() not in NOT_METRICS and not re.fullmatch(r"\d.*", w):
            out.append(w)
    return list(dict.fromkeys(out))


# --------------------------------------------------------------------------------------------- #
# Superset
# --------------------------------------------------------------------------------------------- #
def _dataset_tables(ds: Any) -> list[str]:
    """The tables a dataset reads: its own, or those of its SQL."""
    if ds is None:
        return []
    if not getattr(ds, "sql", None):
        return [ds.table_name] if getattr(ds, "table_name", None) else []
    try:
        from supagent.sources import _tables_read

        return [t for _s, t in sorted(_tables_read(ds.sql))]
    except Exception:  # pylint: disable=broad-except   (a template, another dialect)
        return []


def _dataset_uses(ds: Any, tables: list[str], columns: list[str]) -> list[str]:
    """What a dataset's columns are: metrics (promagg), indices and fields (the others)."""
    if (getattr(getattr(ds, "database", None), "backend", "") or "") == "promagg":
        return [f"metric:{t}" for t in tables]
    return [f"index:{t}" for t in tables] + [f"field:{t}/{c}" for t in tables for c in columns]


def _slice_columns(params: dict[str, Any]) -> list[str]:
    from supagent.knowledge import charts as K

    out: list[str] = []
    for m in K.metrics_of(params):
        if isinstance(m, dict):
            col = m.get("column")
            if isinstance(col, dict) and col.get("column_name"):
                out.append(str(col["column_name"]))
            if m.get("sqlExpression"):
                out += re.findall(r"\b[A-Za-z_][\w.]{2,}\b", re.sub(r"'[^']*'", "", str(m["sqlExpression"])))[:8]
    out += [d for d in K.dims_of(params, None) if isinstance(d, str)]
    out += [str(f["subject"]) for f in params.get("adhoc_filters") or []
            if isinstance(f, dict) and isinstance(f.get("subject"), str)]
    words = {"count", "sum", "avg", "min", "max", "distinct", "case", "when", "then", "else", "end", "and", "not", "null",
             "round", "filter", "where", "nullif", "coalesce", "cast", "float", "double"}
    return [c for c in dict.fromkeys(out) if c.lower() not in words]


def superset_rows(found: Found | None = None) -> Found:
    """The dashboards of Superset the agent reads and their charts (who may see one is checked when it is found and read)."""
    from sqlalchemy.orm import selectinload
    from superset.models.dashboard import Dashboard

    from supagent import dashlist

    found, r = found or Found(), dashlist.reading("superset")
    uses_of: dict[Any, tuple[Any, list[str]]] = {}              # a dataset is behind many charts: looked at once
    boards = db.session.query(Dashboard).options(selectinload(Dashboard.slices)).order_by(Dashboard.id)
    for d in boards:
        if not r.dashboard(d.id):                                  # (0.16.1) switched off in Documents and sites
            continue
        found.listed += 1
        title = d.dashboard_title or f"Dashboard {d.id}"
        try:
            rows = [x for x in _superset_board(d, title, uses_of, found) if not x["panel"] or r.panel(d.id, {"id": x["panel"]})]
        except Exception as ex:  # pylint: disable=broad-except   (the other dashboards are read; its rows stay)
            log.warning("supagent: Superset dashboard %s not read: %s", d.id, _why(ex), exc_info=True)
            found.failed[str(d.id)] = f"{title}: {_why(ex)}"
            continue
        found.rows += rows
    return found


def _superset_board(d: Any, title: str, uses_of: dict[Any, tuple[Any, list[str]]], found: Found) -> list[dict[str, Any]]:
    base = {"system": "superset", "board": str(d.id), "board_title": cut(title, 250), "link": f"/superset/dashboard/{d.id}/"}
    out = [{**base, "panel": "", "title": cut(title, 250), "about": cut(getattr(d, "description", None), 400),
            "updated_at": when(d.changed_on), "place": 0, "type": "dashboard"}]
    order = _chart_order(d)
    for s in sorted(d.slices or [], key=lambda s: (order.get(s.id, 9999), s.id)):
        row = {**base, "panel": str(s.id), "title": cut(s.slice_name, 250) or f"Chart {s.id}", "type": cut(s.viz_type, 60),
               "updated_at": when(s.changed_on), "place": order.get(s.id, 9999)}
        try:
            out.append({**row, **_chart_facts(s, uses_of)})
        except Exception as ex:  # pylint: disable=broad-except
            out.append(_broken(row, ex, found))
    return out


def _chart_facts(s: Any, uses_of: dict[Any, tuple[Any, list[str]]]) -> dict[str, Any]:
    from supagent.knowledge import charts as K

    params = K._params(s)
    key = (s.datasource_type, s.datasource_id)
    if key not in uses_of:
        ds = getattr(s, "datasource", None)
        uses_of[key] = (ds, _dataset_tables(ds))
    ds, tables = uses_of[key]
    measure = ", ".join(K.label_of(m) for m in K.metrics_of(params)[:4])
    per = ", ".join(K.label_of(x) for x in K.dims_of(params, None)[:4])
    return {"about": cut(". ".join(x for x in (s.description, measure and f"measures {measure}", per and f"per {per}") if x), 400),
            "uses": _dataset_uses(ds, tables, _slice_columns(params))[:USES_MAX], "spec": {"chart": s.id, **({"time": t} if (t := K.time_said(params)) else {})}}


def _chart_order(d: Any) -> dict[int, int]:
    """The charts of a dashboard in the order they are drawn (its layout, read from the top)."""
    try:
        pos = json.loads(d.position_json or "{}")
    except (TypeError, ValueError):
        return {}
    out: dict[int, int] = {}

    def walk(key: str, depth: int = 0) -> None:
        node = pos.get(key)
        if not isinstance(node, dict) or depth > 30:
            return
        cid = (node.get("meta") or {}).get("chartId") if isinstance(node.get("meta"), dict) else None
        if isinstance(cid, int):
            out.setdefault(cid, len(out) + 1)
        for k in node.get("children") or []:
            walk(str(k), depth + 1)

    if isinstance(pos, dict):
        walk("ROOT_ID")
        for k, v in pos.items():                          # a chart the layout does not reach
            cid = (v.get("meta") or {}).get("chartId") if isinstance(v, dict) and isinstance(v.get("meta"), dict) else None
            if isinstance(cid, int):
                out.setdefault(cid, len(out) + 1)
    return out


# --------------------------------------------------------------------------------------------- #
# Grafana
# --------------------------------------------------------------------------------------------- #
def variables_of(d: dict[str, Any]) -> dict[str, str]:
    """A dashboard's variables at the values it opens with: "All" is any value (.*), several are (a|b)."""
    out: dict[str, str] = {}
    listed = d.get("templating") if isinstance(d.get("templating"), dict) else {}
    every = [v for v in listed.get("list") or [] if isinstance(v, dict)]
    for v in d.get("variables") or []:                               # a dashboard of the new form (schema v2)
        if isinstance(v, dict) and isinstance(v.get("spec"), dict):
            kind = str(v.get("kind") or "").replace("Variable", "").lower()
            every.append({"type": {"text": "textbox"}.get(kind, kind), **v["spec"]})
    for v in every:
        if not v.get("name"):
            continue
        cur = (v.get("current") or {}).get("value") if isinstance(v.get("current"), dict) else None
        if v.get("type") in ("constant", "textbox") and cur in (None, ""):
            cur = v.get("query")
        if v.get("type") == "interval" and (not cur or str(cur).startswith("$__auto")):
            cur = "5m"
        if isinstance(cur, list):
            cur = "$__all" if not cur or "$__all" in cur else "|".join(str(x) for x in cur)
        if cur in (None, "", "$__all"):
            cur = "default" if v.get("type") == "datasource" else v.get("allValue") or ".*"
        out[str(v["name"])] = str(cur)
    return out


def with_values(expr: str, values: dict[str, str]) -> str | None:
    """A panel's query with the variables at their values; None when one is left (repeated panels, a variable of
    another panel). A matcher `=` on several values becomes `=~`."""
    from supagent.grafana import VARIABLE_DEFAULTS

    q = re.sub(r"\$\{?__range_s\}?(?!\w)", RANGE_S, str(expr or ""))
    q = re.sub(r"\$\{?__interval_ms\}?(?!\w)", "60000", q)
    q = re.sub(r"\$\{?__range\}?(?!\w)", RANGE, q)               # the period asked, known when it is read
    for var, value in VARIABLE_DEFAULTS:
        q = re.sub(re.escape(var) + r"(?!\w)", lambda _m, v=value: v, q)
    for name, value in sorted(values.items(), key=lambda kv: -len(kv[0])):
        ref = rf"(?:\$\{{{re.escape(name)}(?::\w+)?\}}|\${re.escape(name)}(?!\w)|\[\[{re.escape(name)}(?::\w+)?\]\])"
        many = bool(re.search(r"[|*+]", value))
        if many:
            q = re.sub(rf'(?<![=!~])=\s*"({ref})"', lambda m, v=value: f'=~"{v}"', q)
            q = re.sub(rf'!=\s*"({ref})"', lambda m, v=value: f'!~"{v}"', q)
        q = re.sub(ref, lambda _m, v=value: v, q)
    # ($1 of a label_replace and [[:digit:]] of a pattern are the query's own, not variables)
    return None if re.search(r"\$\{?[A-Za-z_]|\[\[\w", q) else " ".join(q.split())


class Datasources:
    """Grafana's datasources: a panel names one by its UID, its name (old dashboards), a variable, or not at all (the
    default one); a query is sent to a UID."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._documents: dict[str, Any] = {}
        self.rows = [r for r in rows if isinstance(r, dict) and r.get("uid")]
        self.of = {str(r["uid"]): r for r in self.rows}
        for r in self.rows:
            self.of.setdefault(str(r.get("name") or "").lower(), r)

    def default(self, kind: str) -> dict[str, Any] | None:
        fit = [r for r in self.rows if not kind or kind in str(r.get("type") or "")]
        return next((r for r in fit if r.get("isDefault")), fit[0] if fit and kind else None)

    def find(self, ref: Any, kind: Any, values: dict[str, str]) -> tuple[str | None, str]:
        """(its UID, its type), as far as they are known."""
        text, kind = str(ref or ""), str(kind or "")
        if "$" in text or "[[" in text:
            text = with_values(text, values) or ""
        kind = "" if "$" in kind else kind
        if not self.rows:                                            # not listed: as the panel says
            return (None if text in ("", "default") else text), kind
        row = self.of.get(text) or self.of.get(text.lower())
        if row is None and text in ("", "default", ".*"):
            row = self.default(kind)
        return (str(row["uid"]), str(row.get("type") or kind)) if row else (text or None, kind)


    def documents(self, uid: str | None) -> tuple[str, str]:
        """(0.14.2) The indices and the time field of an OpenSearch or Elasticsearch datasource, asked once in a reading."""
        from supagent import grafana as G
        from supagent.light.grafquery import Unread, pattern

        if not uid:
            raise Unread("its datasource is not known")
        if uid not in self._documents:
            said: Any = None
            for tool in ("get_datasource", "get_datasource_by_uid"):               # (the name it had before)
                try:
                    said = G.call(tool, {"uid": uid})
                    break
                except G.GrafanaError as ex:
                    said = ex
                    if not re.search(r"unknown tool|tool .*not found|not found: tool", str(ex), re.I):
                        break
            more = said.get("jsonData") if isinstance(said, dict) and isinstance(said.get("jsonData"), dict) else {}
            index = pattern(more.get("index") or more.get("database") or (said.get("database") if isinstance(said, dict) else ""))
            if index:
                self._documents[uid] = (index, str(more.get("timeField") or "@timestamp"))
            else:
                log.info("supagent: the index of Grafana's datasource %s is not known: %s", uid, str(said)[:200])
                self._documents[uid] = Unread("Grafana does not say which index its datasource reads: give supagent's Grafana token the right to read "
                                              "datasources")
        got = self._documents[uid]
        if isinstance(got, Exception):
            raise got
        return got


def datasources() -> Datasources:
    from supagent import grafana as G

    rows: list[dict[str, Any]] = []
    try:
        for _page in range(20):
            raw = G.call("list_datasources", {"limit": 100, "offset": len(rows)} if rows else {})
            part = (raw.get("datasources") if isinstance(raw, dict) else raw) or []
            rows += part
            if not part or not isinstance(raw, dict) or not raw.get("hasMore"):
                break
    except G.GrafanaError as ex:                                     # (a token without the right to list them)
        log.info("supagent: Grafana's datasources are not listed: %s", str(ex)[:200])
    return Datasources(rows)


OTHER = {"-- dashboard --": "it shows the values of another panel", "-- grafana --": "its values are Grafana's own",
         "grafana": "its values are Grafana's own", "__expr__": "a calculation Grafana makes itself"}


def _grafana_panels(d: dict[str, Any], sources: Datasources | None = None, found: Found | None = None) -> list[dict[str, Any]]:
    """The panels with their queries ready to run (variables at their values) and their thresholds."""
    from supagent import grafana as G

    values, sources = variables_of(d), sources or Datasources([])
    raw = {str(p.get("id")): p for p in _flat(d.get("panels") or [])}
    for key, el in (d["elements"] if isinstance(d.get("elements"), dict) else {}).items():      # (schema v2)
        spec = (el or {}).get("spec") or {}
        raw.setdefault(str(spec.get("id") or key), ((spec.get("vizConfig") or {}).get("spec")) or {})
    from supagent.light import grafquery

    asked = {k: grafquery.targets(p) for k, p in raw.items()}
    for key, el in (d["elements"] if isinstance(d.get("elements"), dict) else {}).items():
        spec = (el or {}).get("spec") or {}
        asked[str(spec.get("id") or key)] = grafquery.targets(spec)
    added = grafquery.ad_hoc(d)
    out = []
    condensed = G._panels(d.get("panels") or []) or (G._panels_v2(d) if isinstance(d.get("elements"), dict) else [])
    for p in condensed:
        try:
            out.append(_grafana_panel(p, raw.get(str(p.get("id"))) or {}, values, sources, asked.get(str(p.get("id"))) or [], added))
        except Exception as ex:  # pylint: disable=broad-except   (this panel alone)
            row = _broken({"system": "grafana", "board": str(d.get("uid")), "panel": str(p.get("id"))}, ex, found or Found())
            out.append({**p, "ready": [], "names": [], "documents": [], "why": row["spec"]["why"], "percent": False, "base": None})
    return out


def _grafana_panel(p: dict[str, Any], src: dict[str, Any], values: dict[str, str], sources: Datasources,
                   asked: list[dict[str, Any]] = (), added: list[tuple[str, str]] = ()) -> dict[str, Any]:  # type: ignore[assignment]
    from supagent.light import grafquery

    queries, names, why = [], [], None
    documents, unread = grafquery.compile_panel(list(asked), sources, values, list(added))
    for q in p.get("queries") or []:
        ref = str(q.get("datasource") or "")
        if ref.lower() in OTHER or str(q.get("kind") or "") == "__expr__":
            why = why or OTHER.get(ref.lower(), OTHER["__expr__"])
            continue
        source, kind = sources.find("" if ref.startswith("-- ") else ref, q.get("kind"), values)
        if grafquery.KIND.search(kind or ""):                        # (0.14.2) read as documents
            continue
        if kind and "prometheus" not in kind and "mimir" not in kind:
            why = f"its datasource is {kind}: only Prometheus, Mimir, OpenSearch and Elasticsearch panels are computed"
            continue
        expr = with_values(q.get("query") or "", values)
        if expr is None:
            why = "it needs a variable chosen on the dashboard"
            continue
        queries.append({k: v for k, v in {"expr": expr, "datasource": source, "legend": q.get("legend")}.items() if v})
        names += metric_names(expr)
    steps = (((src.get("fieldConfig") or {}).get("defaults") or {}).get("thresholds") or {})
    base = next((str(x.get("color")) for x in steps.get("steps") or [] if isinstance(x, dict) and x.get("value") is None), None)
    return {**p, "ready": queries, "base": base, "names": list(dict.fromkeys(names)), "documents": documents,
            "computes": "; ".join(grafquery.words(t) for t in asked if grafquery.of_documents(t)) if documents else "",
            "why": None if queries or documents else unread or why, "percent": steps.get("mode") == "percentage"}


def _flat(panels: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in panels or []:
        if isinstance(p, dict):
            out.append(p)
            out += _flat(p.get("panels") or [])
    return out


def grafana_rows(deadline: float, waiting: list[str] | None = None, known: set[str] | None = None) -> Found:
    """The dashboards of Grafana the agent reads (Documents and sites), with their panels, through its MCP server, until the
    deadline. A round reads each of them once, in as many parts as it takes: a part begins with the ones never read, then
    those that `waiting` names, and leaves the others for the next round."""
    from supagent import dashlist, grafana as G
    from supagent.knowledge.grafana_pages import _all_dashboards, _list_items

    r, found = dashlist.reading("grafana"), Found()
    every, folders = _all_dashboards(10 * BOARDS_MAX)
    found.items = [x for b in every for x in _list_items(b, None)]
    boards = [b for b in every if r.dashboard(b.get("uid"))]
    found.listed = len(boards)
    first = {u: n for n, u in enumerate(waiting or [])}
    turn = {str(b["uid"]): (known is not None and str(b["uid"]) in known, first.get(str(b["uid"]), len(first)))
            for b in boards}
    if first:
        found.done = {u for u, (was, _n) in turn.items() if was and u not in first}
        boards = [b for b in boards if str(b["uid"]) not in found.done]
    boards = sorted(boards, key=lambda b: turn[str(b["uid"])])                    # (stable: by folder and title within)
    found.past, boards = {str(b["uid"]) for b in boards[BOARDS_MAX:]}, boards[:BOARDS_MAX]
    sources = datasources() if boards else None
    refused = 0
    for i in range(0, len(boards), 20):                    # by 20: the time limit is checked in between
        part = boards[i:i + 20]
        if time.time() > deadline:
            found.waiting += [str(b["uid"]) for b in boards[i:]]
            break
        for b, raw in zip(part, G.call_many([("get_dashboard_by_uid", {"uid": str(b["uid"])}) for b in part], until=deadline)):
            uid = str(b["uid"])
            if isinstance(raw, G.GrafanaError) or not isinstance(raw, dict):
                if time.time() > deadline:                 # cut by the time, not by a fault
                    found.waiting.append(uid)
                    continue
                refused += 1
                found.failed[uid] = f"{b.get('title') or uid}: {' '.join(str(raw).split())[:200]}"
                log.warning("supagent: Grafana dashboard %s not read: %s", uid, str(raw)[:200])
                continue
            try:
                found.items += _list_items(b, G.condense(raw, folders))
            except Exception:  # pylint: disable=broad-except   (its line in the list stays as it was)
                log.info("supagent: Grafana dashboard %s: its panels were not listed", uid, exc_info=True)
            try:
                found.rows += _grafana_board(b, raw, r, sources, found)
            except Exception as ex:  # pylint: disable=broad-except   (the others are read; its rows stay)
                log.warning("supagent: Grafana dashboard %s not understood: %s", uid, _why(ex), exc_info=True)
                found.failed[uid] = f"{b.get('title') or uid}: {_why(ex)}"
        if refused >= 20 and not found.rows:               # none answers: the rest would not either
            raise G.GrafanaError(f"none of the first {refused} dashboards could be read: {next(iter(found.failed.values()))}")
    if refused and not found.rows and not found.waiting:
        raise G.GrafanaError(next(iter(found.failed.values())))
    return found


def _grafana_board(b: dict[str, Any], raw: dict[str, Any], r: Any, sources: Datasources | None, found: Found) -> list[dict[str, Any]]:
    from supagent import grafana as G

    d = raw.get("dashboard") if isinstance(raw.get("dashboard"), dict) else raw
    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    uid, title = str(b["uid"]), cut(d.get("title") or b.get("title"), 250) or str(b["uid"])
    base = {"system": "grafana", "board": uid, "board_title": title, "folder": cut(b.get("folderTitle") or meta.get("folderTitle"), 250),
            "link": G.link(meta.get("url") or b.get("url") or f"/d/{uid}"), "updated_at": when(meta.get("updated"))}
    tags = d.get("tags") if isinstance(d.get("tags"), list) else []
    out = [{**base, "panel": "", "title": title, "type": "dashboard", "place": 0,
            "about": cut(". ".join(str(x) for x in (d.get("description"), " ".join(map(str, tags))) if x), 400)}]
    seen: set[str] = set()
    for n, p in enumerate(_grafana_panels(d, sources, found), 1):
        pid = str(p.get("id") or f"t:{p.get('title') or n}")[:180]
        if pid in seen or not r.panel(uid, p) or p.get("type") in ("text", "news", "dashlist", "row"):
            continue
        seen.add(pid)
        out.append({**base, "panel": pid, "title": cut(p.get("title") or f"Panel {pid}", 250), "type": cut(p.get("type"), 60), "place": n,
                    "about": cut(". ".join(str(x) for x in (p.get("row"), p.get("description (as written in Grafana)"), p.get("computes")) if x), 400),
                    "uses": ([f"metric:{m}" for m in p["names"]] + [u for x in p["documents"] for u in (
                        f"index:{x['index']}", *(f"field:{x['index']}/{plain_field(f)}" for f in x["fields"]))])[:USES_MAX],
                    "spec": {k: v for k, v in {
                        "queries": p["ready"], "documents": p["documents"], "why": p["why"], "unit": p.get("unit"),
                        "thresholds": p.get("thresholds") if not p["percent"] else None, "base": p.get("base")}.items() if v}})
    return out


# --------------------------------------------------------------------------------------------- #
# OpenSearch Dashboards (Kibana)
# --------------------------------------------------------------------------------------------- #
def osd_rows() -> Found:
    """The dashboards of OpenSearch Dashboards the agent reads, with what computes their visualizations."""
    from supagent import dashlist, osd as O

    every, found = O.everything(cached=False), Found()
    try:
        found.items = O.items(every)
    except Exception:  # pylint: disable=broad-except   (the list stays as it was)
        log.info("supagent: Kibana: its dashboards were not listed", exc_info=True)
    r = dashlist.reading("osd")
    boards_of = O._boards_of(every)
    for b in every["dashboards"]:
        if not r.dashboard(b["id"]):
            continue
        found.listed += 1
        try:
            found.rows += _osd_board(b, every, r, boards_of, found)
        except Exception as ex:  # pylint: disable=broad-except   (the others are read; its rows stay)
            title = (b.get("attributes") or {}).get("title") or b["id"]
            log.warning("supagent: Kibana dashboard %s not understood: %s", b["id"], _why(ex), exc_info=True)
            found.failed[str(b["id"])[:190]] = f"{title}: {_why(ex)}"
    return found


def _osd_board(b: dict[str, Any], every: dict[str, Any], r: Any, boards_of: dict[str, list[str]], found: Found) -> list[dict[str, Any]]:
    from supagent import osd as O
    from supagent.light import osdquery

    a = b.get("attributes") or {}
    title = cut(a.get("title"), 250) or str(b["id"])
    base = {"system": "osd", "board": str(b["id"])[:190], "board_title": title, "link": O.link("dashboard", b["id"]),
            "updated_at": when(b.get("updated_at"))}
    out = [{**base, "panel": "", "title": title, "type": "dashboard", "about": cut(a.get("description"), 400), "place": 0}]
    shared = osdquery.source_of((a.get("kibanaSavedObjectMeta") or {}).get("searchSourceJSON"))
    seen: set[str] = set()
    for n, (kind, oid, own) in enumerate(O.panels_of(b), 1):
        obj = (every["searches"] if kind == "search" else every["visualizations"]).get(oid)
        if obj is None or oid in seen or not r.visualization(oid, boards_of.get(oid, ())):
            continue
        seen.add(oid)
        row = {**base, "panel": oid[:190], "title": cut(own or (obj.get("attributes") or {}).get("title"), 250) or f"Panel {n}", "place": n}
        try:
            said = O.describe(obj, every["patterns"], every["searches"])
            index = said.get("index pattern")
            row.update(type=cut(said.get("type"), 60), folder=cut(index, 250), title=cut(own or said.get("title"), 250) or row["title"],
                       about=cut(". ".join(str(x) for x in (said.get(f"description, {O.QUOTED}"), "; ".join(said.get("computes") or []))
                                           if x), 400),
                       uses=([f"index:{index}"] if index else []) + [
                           f"field:{index}/{plain_field(f)}" for f in said.get("fields") or [] if index][:USES_MAX])
            row["spec"] = osdquery.compile_object(obj, every["patterns"], every["searches"], shared)
        except Exception as ex:  # pylint: disable=broad-except   (this panel alone)
            row = _broken(row, ex, found)
        out.append(row)
    return out


def plain_field(name: Any) -> str:
    """application.keyword is how a visualization names the field the dictionary calls application."""
    return re.sub(r"\.(?:keyword|raw)$", "", str(name))


# --------------------------------------------------------------------------------------------- #
# writing the table
# --------------------------------------------------------------------------------------------- #
COLUMNS = ("board_title", "folder", "title", "type", "about", "uses", "spec", "link", "place", "updated_at")


def _write(system: str, found: Found) -> dict[str, int]:
    """The table's rows of a system made the ones just read: only what changed is written, and the rows of a dashboard that
    was not read this time stay. Another reading that wrote the same rows at the same moment: done again on top of it."""
    try:
        return _write_once(system, found)
    except sa.exc.IntegrityError:
        db.session.rollback()
        return _write_once(system, found)


def _write_once(system: str, found: Found) -> dict[str, int]:
    now, stay = dt.datetime.utcnow(), set(found.failed) | set(found.waiting) | found.past | found.done
    have = {(c.board, c.panel): c for c in db.session.query(BoardCard).filter(BoardCard.system == system)}
    new = changed = 0
    keep: set[tuple[str, str]] = {k for k in have if k[0] in stay}
    fresh: set[tuple[str, str]] = set()
    for row in found.rows:
        key = (row["board"], row["panel"])
        if key in fresh:
            continue
        fresh.add(key)
        card = have.get(key)
        if card is None:
            db.session.add(BoardCard(system=system, board=key[0], panel=key[1], seen_at=now,
                                     **{c: row.get(c) for c in COLUMNS}))
            new += 1
            continue
        diff = {c: row.get(c) for c in COLUMNS if getattr(card, c) != row.get(c)}
        if diff:
            for c, v in diff.items():
                setattr(card, c, v)
            card.seen_at = now
            changed += 1
    keep |= fresh
    gone = [c.id for k, c in have.items() if k not in keep]
    for i in range(0, len(gone), 500):
        db.session.query(BoardCard).filter(BoardCard.id.in_(gone[i:i + 500])).delete(synchronize_session=False)
    db.session.commit()
    boards = sum(1 for _b, p in keep if not p)
    return {"dashboards": boards, "panels": len(keep) - boards, "new": new, "changed": changed, "gone": len(gone)}


def state() -> dict[str, Any]:
    """What the last sync did: {system: {dashboards, panels, at, seconds, listed, failed, why, left, over, error}}."""
    row = db.session.query(Meta).filter(Meta.key == STATE).populate_existing().first()
    try:
        value = json.loads(row.value) if row is not None else {}
    except (TypeError, ValueError):
        value = {}
    return value if isinstance(value, dict) else {}


def _note(change: Callable[[dict[str, Any]], Any]) -> None:
    """The state as it is now, changed (another process writes it too: never a whole one read minutes ago)."""
    value = state()
    change(value)
    row = db.session.query(Meta).filter(Meta.key == STATE).first()
    if row is None:
        db.session.add(Meta(key=STATE, value=json.dumps(value)))
    else:
        row.value = json.dumps(value)
    db.session.commit()


def _claims(st: dict[str, Any]) -> dict[str, float]:
    """{system: until when a reading of it goes on somewhere}."""
    got = st.get("running")
    return {k: float(v) for k, v in got.items() if float(v) > time.time()} if isinstance(got, dict) else {}


def busy(system: str) -> bool:
    """Whether a reading of it goes on somewhere."""
    return system in _claims(state())


def _listed(system: str, found: Found) -> None:
    """(0.16.1) The list where one chooses what the chat looks at (Documents and sites), from what was just read."""
    from supagent import dashlist

    try:
        if system == "superset":
            dashlist.listing(system)
        elif found.items:
            best = {(x["kind"], x["ref"]): x for x in found.items}    # (a dashboard read whole comes after its line in the search)
            dashlist.record(system, list(best.values()), listed=len(best) < 10 * BOARDS_MAX, read={x["ref"] for x in best.values() if x["kind"] == "dashboard" and "children" in x})
    except Exception:  # pylint: disable=broad-except   (the chat has its dashboards: the list alone is late)
        db.session.rollback()
        log.warning("supagent: the list of the dashboards of %s was not written", system, exc_info=True)


def due() -> list[str]:
    """The systems in use whose reading is older than light.refresh_minutes, was cut by its time limit, or failed a few
    minutes ago; none that is being read now."""
    st, limit, now = state(), 60 * max(5, int(setting("light.refresh_minutes", 60) or 60)), time.time()
    busy = _claims(st)

    def late(s: str) -> bool:
        x = st.get(s) or {}
        if float(x.get("error_at") or 0) > float(x.get("at") or 0):
            return now - float(x["error_at"]) >= RETRY_S
        return now - float(x.get("at") or 0) >= (AGAIN_S if x.get("left") else limit)

    return [s for s in SYSTEMS if s not in busy and switched_on(s) and configured(s) and late(s)]


def ensure(progress: Any = None) -> None:
    """The dashboards known and recent, before a question is answered: read now when there is none yet (the very first
    question), else in the background when they are older than light.refresh_minutes. Never fails a question."""
    from flask import current_app

    from supagent.light import finder

    try:
        late = due()
        if not late:
            return
        if db.session.query(BoardCard.id).first() is None:
            if progress is not None:
                progress()
            sync(late, seconds=45)
            finder.index(fresh=True)
            return
        app = current_app._get_current_object()

        def work() -> None:
            with app.app_context():
                try:
                    sync(late)
                except Exception:  # pylint: disable=broad-except
                    log.warning("supagent: the dashboards were not read again", exc_info=True)
                finally:
                    db.session.remove()

        threading.Thread(target=work, daemon=True, name="supagent-light-sync").start()
    except Exception:  # pylint: disable=broad-except
        db.session.rollback()
        log.warning("supagent: the dashboards could not be looked at", exc_info=True)


def sync(systems: list[str] | tuple[str, ...] | None = None, seconds: float = 120.0, progress: Any = None) -> dict[str, Any]:
    """Read the dashboards of the systems in use and write what changed. {system: {dashboards, panels, new, changed,
    gone, seconds} or {"error": why}}; one system's error never stops the others; a system switched off loses its rows."""
    out: dict[str, Any] = {}
    deadline = time.time() + seconds
    for system in systems or SYSTEMS:
        t0 = time.time()
        if not switched_on(system) or not configured(system):
            n = db.session.query(BoardCard).filter(BoardCard.system == system).delete(synchronize_session=False)
            _note(lambda st, s=system: st.pop(s, None))
            if n:
                log.info("supagent: %s is off: its %d dashboards and panels left the chat", system, n)
            continue
        st = state()
        if system in _claims(st):
            out[system] = {"note": "being read already by another task"}
            continue
        until = max(deadline, t0 + 20.0)                         # (a slow system before it never leaves it without time)
        _note(lambda st, s=system, u=until + CLAIM_S: st.update(running={**_claims(st), s: u}))
        if progress is not None:
            progress(system)
        was = st.get(system) or {}
        try:
            if system == "superset":
                found = superset_rows()
            elif system == "grafana":
                known = {b for (b,) in db.session.query(BoardCard.board).filter(BoardCard.system == system, BoardCard.panel == "")}
                db.session.commit()
                found = grafana_rows(until, was.get("waiting") or [], known)
            else:
                found = osd_rows()
            res: dict[str, Any] = {**_write(system, found), **found.facts()}
            _listed(system, found)
            now = {**res, "at": time.time(), "seconds": round(time.time() - t0, 1), "waiting": found.waiting}
        except Exception as ex:  # pylint: disable=broad-except   (the others are read; its rows stay)
            db.session.rollback()
            res = {"error": _why(ex)}
            now = {**was, "error": res["error"], "error_at": time.time()}
            log.warning("supagent: the dashboards of %s were not read: %s", system, res["error"])
        try:
            _note(lambda st, s=system, x=now: st.update({s: x, "running": {k: v for k, v in _claims(st).items() if k != s}}))
        except Exception:  # pylint: disable=broad-except
            db.session.rollback()
            log.warning("supagent: the state of the dashboards was not written", exc_info=True)
        if res.get("left"):
            log.info("supagent: %s: %d dashboards read, %d wait for the next reading", system, res["dashboards"], res["left"])
        out[system] = {**res, "seconds": round(time.time() - t0, 1)}
    return out
