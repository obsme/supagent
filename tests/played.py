"""The systems the light mode reads, played with data: a small OpenSearch that computes the requests it is sent (its queries
and aggregations, on documents in memory), a Grafana whose MCP server answers PromQL from a function. What the code reads of
them is compared with figures counted by hand in the tests."""
from __future__ import annotations

import datetime as dt
import fnmatch
import re
import statistics
import time
from types import SimpleNamespace as NS


# --------------------------------------------------------------------------------------------- #
# OpenSearch
# --------------------------------------------------------------------------------------------- #
def _get(doc, field):
    return doc.get(re.sub(r"\.keyword$", "", field))


def _eq(have, want):
    if isinstance(have, bool) or isinstance(want, bool):
        return str(have).lower() == str(want).lower()
    try:
        return float(have) == float(want)
    except (TypeError, ValueError):
        return str(have).lower() == str(want).lower()


def _when(v):
    return dt.datetime.fromisoformat(v).timestamp() if isinstance(v, str) and re.match(r"\d{4}-\d\d-\d\dT", v) else float(v)


def _string(q, doc, fields):
    """The few forms of a query string the code writes or a team saves: field:value, words with *, AND / OR."""
    if q.startswith("NOT "):
        return not _string(q[4:], doc, fields)
    if re.fullmatch(r"\([^()]*\)", q):
        return _string(q[1:-1], doc, fields)
    if m := re.fullmatch(r"([\w.]+):\(([^()]*)\)", q):
        return any(_string(x.strip().strip('"'), doc, [m.group(1)]) for x in m.group(2).split(" OR "))
    for word, op in ((" AND ", all), (" OR ", any)):
        if word in q:
            return op(_string(x.strip(), doc, fields) for x in q.split(word))
    m = re.match(r"^([\w.]+):(.+)$", q)
    if m and not fields:
        return _string(m.group(2).strip('"'), doc, [m.group(1)])
    names = fields or list(doc)
    pattern = re.sub(r"\\(.)", r"\1", q).lower()
    return any(fnmatch.fnmatchcase(str(_get(doc, f)).lower(), pattern) for f in names if _get(doc, f) is not None)


def matches(q, doc):
    (kind, body), = q.items()
    if kind == "match_all":
        return True
    if kind == "bool":
        ok = all(matches(x, doc) for x in [*body.get("filter", []), *body.get("must", [])]) and not any(matches(x, doc) for x in body.get("must_not", []))
        should = body.get("should")
        return ok and (not should or sum(matches(x, doc) for x in should) >= body.get("minimum_should_match", 1))
    if kind == "exists":
        return _get(doc, body["field"]) is not None
    if kind == "query_string":
        return _string(body["query"], doc, body.get("fields"))
    if kind == "multi_match":
        return any(_eq(_get(doc, f), body["query"]) for f in body.get("fields") or doc if _get(doc, f) is not None)
    (field, want), = body.items()
    have = _get(doc, field)
    if have is None:
        return False
    if kind == "range":
        ops = {"gte": lambda a, b: a >= b, "gt": lambda a, b: a > b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b}
        unit = 1000 if want.get("format") == "epoch_millis" else 1
        return all(ops[k](_when(have), _when(v) / unit) for k, v in want.items() if k in ops)
    if kind in ("match", "match_phrase", "term"):
        return _eq(have, want.get("query", want.get("value")) if isinstance(want, dict) else want)
    if kind == "terms":
        return any(_eq(have, w) for w in want)
    if kind == "prefix":                                      # (0.21.0) `ILIKE 'srv-3.%'`
        w = want if isinstance(want, dict) else {"value": want}
        a, b = str(have), str(w["value"])
        return a.lower().startswith(b.lower()) if w.get("case_insensitive") else a.startswith(b)
    if kind == "wildcard":
        w = want if isinstance(want, dict) else {"value": want}
        a, b = str(have), str(w.get("value", w.get("wildcard")))
        return fnmatch.fnmatchcase(a.lower(), b.lower()) if w.get("case_insensitive") else fnmatch.fnmatchcase(a, b)
    raise AssertionError(f"a query the played OpenSearch does not know: {kind}")


def compute(aggs, docs):
    out = {}
    for name, a in (aggs or {}).items():
        inner = a.get("aggs")
        kind = next(k for k in a if k != "aggs")
        b = a[kind]
        bucket = lambda some, inner=inner: {"doc_count": len(some), **compute(inner, some)}  # noqa: E731
        if kind == "filters":
            out[name] = {"buckets": {k: bucket([d for d in docs if matches(q, d)]) for k, q in b["filters"].items()}}
        elif kind == "filter":
            out[name] = bucket([d for d in docs if matches(b, d)])
        elif kind == "range":
            out[name] = {"buckets": [{"key": f"{r.get('from', '*')}-{r.get('to', '*')}", **bucket([
                d for d in docs if _get(d, b["field"]) is not None and r.get("from", float("-inf")) <= _get(d, b["field"]) < r.get("to", float("inf"))])}
                for r in b["ranges"]]}
        elif kind == "match_all":
            out[name] = bucket(docs)
        elif kind == "composite":
            held, sources = {}, [next(iter(x.items())) for x in b["sources"]]
            for d in docs:
                key = []
                for _n, how in sources:
                    (what, c), = how.items()
                    v = _get(d, c["field"])
                    if what == "date_histogram" and v is not None:
                        step = {"d": 86400, "h": 3600, "m": 60, "s": 1}[re.sub(r"\d", "", c.get("fixed_interval") or "1d")] * int(re.sub(r"\D", "", c.get("fixed_interval") or "1d"))
                        v = int(_when(v) // step * step * 1000)
                    key.append(v)
                if None not in key:
                    held.setdefault(tuple(key), []).append(d)
            after = tuple(b["after"].values()) if b.get("after") else None
            rows = [(k, v) for k, v in sorted(held.items(), key=lambda x: [str(y) for y in x[0]]) if after is None or [str(y) for y in k] > [str(y) for y in after]][:b.get("size", 10)]
            out[name] = {"buckets": [{"key": dict(zip([n for n, _h in sources], k)), **bucket(v)} for k, v in rows],
                         **({"after_key": dict(zip([n for n, _h in sources], rows[-1][0]))} if rows else {})}
        elif kind == "terms":
            held = {}
            for d in docs:
                if _get(d, b["field"]) is not None:
                    held.setdefault(_get(d, b["field"]), []).append(d)
            rows = [{"key": k, **bucket(v)} for k, v in held.items()]
            order = b.get("order") or {"_count": "desc"}
            (by, way), = (order[0] if isinstance(order, list) else order).items()

            def rank(r, by=by):
                if by in ("_count", "_key"):
                    return r["doc_count" if by == "_count" else "key"]
                m = re.match(r"^(\w+)(?:\[(.+)\])?$", by)
                got = r[m.group(1)]
                return got["values"][str(float(m.group(2)))] if m.group(2) else got["value"]

            rows.sort(key=lambda r: str(r["key"]))
            rows.sort(key=rank, reverse=way == "desc")
            out[name] = {"buckets": rows[:b["size"]], "sum_other_doc_count": sum(r["doc_count"] for r in rows[b["size"]:])}
        else:
            vals = [_get(d, b["field"]) for d in docs if _get(d, b["field"]) is not None]
            if kind == "percentiles":
                got = sorted(vals)
                held = {str(float(p)): (got[min(len(got) - 1, int(p / 100 * len(got)))] if got else None) for p in b["percents"]}
                out[name] = {"values": held if b.get("keyed", True) else [{"key": float(k), "value": v} for k, v in held.items()]}
                continue
            if kind in ("min", "max") and vals and isinstance(vals[0], str):
                vals = [_when(v) * 1000 for v in vals]
            if kind == "stats":
                out[name] = {"count": len(vals), **{k: (f(vals) if vals else None) for k, f in (("min", min), ("max", max), ("avg", statistics.fmean), ("sum", sum))}} if not (
                    vals and isinstance(vals[0], str)) else {"count": len(vals), "min": min(map(_when, vals)) * 1000, "max": max(map(_when, vals)) * 1000, "avg": None}
                continue
            fn = {"avg": statistics.mean, "sum": sum, "min": min, "max": max, "cardinality": lambda v: len(set(v)), "value_count": len}[kind]
            out[name] = {"value": fn(vals) if vals else 0 if kind in ("sum", "cardinality", "value_count") else None}
    return out


class OpenSearch:
    """A connection of osagg: list_tables, transport.search and count, over {index: [documents]}."""

    def __init__(self, held):
        self.held, self.asked, self.transport, self.tz, self.closed = held, [], self, dt.timezone.utc, 0

    def list_tables(self):
        return list(self.held)

    def _docs(self, pattern):
        parts = [p.strip() for p in pattern.split(",")]
        return [d for n, docs in self.held.items() if any(fnmatch.fnmatchcase(n, p) for p in parts) for d in docs]

    def search(self, index, body):
        self.asked.append((index, body))
        docs = [d for d in self._docs(index) if matches(body.get("query") or {"match_all": {}}, d)]
        return {"hits": {"total": {"value": len(docs)}}, "aggregations": compute(body.get("aggs"), docs)}

    def count(self, index, query):
        self.asked.append((index, query))
        return sum(matches(query, d) for d in self._docs(index))

    def close(self):
        self.closed += 1


# --------------------------------------------------------------------------------------------- #
# Grafana behind its MCP server
# --------------------------------------------------------------------------------------------- #
class Grafana:
    """`boards`: {uid: the dashboard's JSON}; `values(expr, time)`: [(labels, value)] at a moment; `slow`: seconds a call
    takes; `broken`: {uid: the error it answers}. `subqueries`: False for a server that refuses avg_over_time((…)[…:…])."""

    def __init__(self, boards=None, values=None, sources=None, broken=None, slow=0.0, subqueries=True):
        self.boards, self.values, self.broken, self.slow, self.subqueries = boards or {}, values, broken or {}, slow, subqueries
        self.sources = sources if sources is not None else [{"uid": "prom", "name": "Prometheus", "type": "prometheus", "isDefault": True}]
        self.read, self.asked, self.tools = [], [], ("get_datasource",)

    def install(self, monkeypatch):
        from supagent import grafana as G

        monkeypatch.setattr(G, "call", self.call)
        monkeypatch.setattr(G, "call_many", self.call_many)
        monkeypatch.setattr(G, "link", lambda path: f"https://grafana.example{path}")
        return self

    def call(self, tool, args=None, cached=True):
        from supagent.grafana import GrafanaError

        args = args or {}
        if tool == "search_dashboards":
            rows = [{"uid": u, "title": b.get("title"), "type": "dash-db", "folderTitle": b.get("_folder", "")} for u, b in self.boards.items()]
            return rows[(args["page"] - 1) * args["limit"]:args["page"] * args["limit"]]
        if tool == "list_datasources":
            if isinstance(self.sources, Exception):
                raise self.sources
            return {"datasources": self.sources, "hasMore": False}
        if tool == "get_dashboard_by_uid":
            uid = args["uid"]
            self.read.append(uid)
            if uid in self.broken:
                raise GrafanaError(self.broken[uid])
            return {"dashboard": {"uid": uid, **self.boards[uid]}, "meta": {"url": f"/d/{uid}", "updated": "2026-09-01T10:00:00Z"}}
        if tool in ("get_datasource", "get_datasource_by_uid"):
            if tool not in self.tools:
                raise GrafanaError(f"unknown tool {tool!r}")
            one = next((x for x in self.sources if x["uid"] == args["uid"]), None) if isinstance(self.sources, list) else None
            if one is None or one.get("hidden"):
                raise GrafanaError("get_datasource: 403 Forbidden")
            return one
        assert tool == "query_prometheus", tool
        return self.prometheus(args)

    def prometheus(self, a):
        from supagent.grafana import GrafanaError

        self.asked.append(a)
        end = dt.datetime.fromisoformat(a["endTime"]).timestamp()
        m = re.fullmatch(r"(avg|max)_over_time\(\((.*)\)\[(\d+)s:(\d+)s\]\)", a["expr"], re.S)
        if m and not self.subqueries:
            raise GrafanaError("bad_data: parse error: subqueries are not supported")
        expr = m.group(2) if m else a["expr"]
        start = end - int(m.group(3)) if m else dt.datetime.fromisoformat(a["startTime"]).timestamp() if a["queryType"] == "range" else end
        step = int(m.group(4)) if m else a.get("stepSeconds", 60)
        series = {}
        t = start + step if start < end else end
        while t <= end:
            for labels, v in self.values(expr, dt.datetime.fromtimestamp(t)):
                series.setdefault(tuple(sorted(labels.items())), []).append([t, str(v)])
            t += step
        out = []
        for labels, pts in series.items():
            if m:
                vs = [float(v) for _t, v in pts]
                pts = [[end, str(max(vs) if m.group(1) == "max" else sum(vs) / len(vs))]]
            out.append({"metric": dict(labels), **({"values": pts} if a["queryType"] == "range" else {"value": pts[-1]})})
        return {"data": {"resultType": "matrix", "result": out}}

    def call_many(self, items, concurrency=4, until=None):
        from supagent.grafana import GrafanaError

        out = []
        for i, (tool, args) in enumerate(items):
            if self.slow and i % concurrency == 0:
                time.sleep(self.slow)
            if until is not None and time.time() > until:
                out.append(GrafanaError(f"{tool}: not asked, the time given is over"))
                continue
            try:
                out.append(self.call(tool, args))
            except GrafanaError as ex:
                out.append(ex)
        return out


def panel(ident, title, expr="up", source="prom", **more):
    ds = {"uid": source, "type": "prometheus"} if isinstance(source, str) else source
    return {"id": ident, "title": title, "type": "timeseries", "datasource": ds, "targets": [{"expr": expr, "refId": "A"}], **more}


def card(ident, system="grafana", title="Panel", spec=None, panel_id="1", board="b1", **more):
    return NS(id=ident, system=system, board=board, panel=panel_id, board_title="Shop", folder="", title=title, type="timeseries", about="",
              uses=[], spec=spec or {}, link=None, place=1, **more)
