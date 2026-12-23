"""An OpenSearch Dashboards (Kibana) visualization as an OpenSearch query: what its panel shows, over any period.

OpenSearch Dashboards keeps how a panel is computed (its index pattern, its query, its filters, its aggregations), not
its values. compile_object() turns that into a small description kept with the panel (cards.py); body() makes one
request of it that reads the period asked and the usual ones together; rows() reads the answer.

Computed: the classic visualizations (line, area, bar, pie, metric, gauge, goal, table, tag cloud, heat map), VisBuilder,
the simple series of TSVB, and saved searches (their number of documents). Said as not computed: Vega, Timeline, maps,
controls, Markdown, and the aggregations of aggregations. The buckets over time are left out (the period is one value,
compared with the usual), the others are kept: two levels, the biggest values first."""

from __future__ import annotations

import json
import re
from typing import Any

SIMPLE = {"count", "avg", "sum", "min", "max", "cardinality", "median", "percentiles", "value_count"}
SIZE = 8                               # values of a first bucket read at most (4 of a second one)
SHARD = 3000                           # names each shard compares when they are ordered by a measure, or from the least
SKIPPED = {"markdown": "a text", "input_control_vis": "controls", "vega": "a Vega specification", "timelion": "a Timeline "
           "expression", "region_map": "a map", "tile_map": "a map"}


def _json(v: Any) -> Any:
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v) if v else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------------------------- #
# the query language (DQL / KQL) and the filters
# --------------------------------------------------------------------------------------------- #
class QueryError(ValueError):
    pass


_TOKEN = re.compile(r'\s*(?:(?P<par>[()])|(?P<op><=|>=|:|<|>)|(?P<str>"(?:[^"\\]|\\.)*")|(?P<word>(?:\\.|[^\s()":<>])+))')


def dql(text: str) -> dict[str, Any]:
    """A DQL (KQL) query as OpenSearch reads it: field:value, field:"a phrase", field:(a or b), field > 3, a*, and, or,
    not, parentheses, and words alone (every field)."""
    toks: list[tuple[str, str]] = []
    i = 0
    while i < len(text):
        m = _TOKEN.match(text, i)
        if not m or m.end() == i:
            if text[i:].strip():
                raise QueryError(f"not read: {text[i:i + 30]!r}")
            break
        toks.append((m.lastgroup or "", m.group(m.lastgroup or 0)))
        i = m.end()
    pos = 0

    def peek() -> tuple[str, str]:
        return toks[pos] if pos < len(toks) else ("", "")

    def take() -> tuple[str, str]:
        nonlocal pos
        t = peek()
        pos += 1
        return t

    def any_of() -> dict[str, Any]:
        parts = [all_of()]
        while peek()[0] == "word" and peek()[1].lower() == "or":
            take()
            parts.append(all_of())
        return parts[0] if len(parts) == 1 else {"bool": {"should": parts, "minimum_should_match": 1}}

    def all_of() -> dict[str, Any]:
        parts = [one()]
        while True:
            kind, v = peek()
            if kind == "word" and v.lower() == "and":
                take()
                parts.append(one())
            elif kind in ("word", "str") and v.lower() != "or" or (kind == "par" and v == "("):
                parts.append(one())                          # two terms side by side: both
            else:
                break
        return parts[0] if len(parts) == 1 else {"bool": {"filter": parts}}

    def one() -> dict[str, Any]:
        kind, v = peek()
        if kind == "word" and v.lower() == "not":
            take()
            return {"bool": {"must_not": [one()]}}
        if kind == "par" and v == "(":
            take()
            got = any_of()
            if take()[1] != ")":
                raise QueryError("a parenthesis is not closed")
            return got
        if kind not in ("word", "str") or (kind == "word" and v.lower() in ("and", "or")):
            raise QueryError(f"unexpected {v!r}")
        take()
        op = peek()
        if op[0] != "op":
            return _free(v, kind)
        take()
        field = _plain(v)
        if op[1] != ":":
            word = take()
            if word[0] not in ("word", "str"):
                raise QueryError("a comparison without a value")
            return {"range": {field: {{"<": "lt", ">": "gt", "<=": "lte", ">=": "gte"}[op[1]]: _plain(word[1])}}}
        if peek() == ("par", "("):
            take()
            got = values(field)
            if take()[1] != ")":
                raise QueryError("a parenthesis is not closed")
            return got
        word = take()
        if word[0] not in ("word", "str"):
            raise QueryError(f"{field}: no value")
        return _match(field, word[1], word[0])

    def values(field: str) -> dict[str, Any]:
        parts, how = [], "should"
        while True:
            kind, v = peek()
            if kind == "word" and v.lower() in ("or", "and"):
                how = "filter" if v.lower() == "and" else how
                take()
                continue
            if kind == "word" and v.lower() == "not":
                take()
                k2, v2 = take()
                parts.append({"bool": {"must_not": [_match(field, v2, k2)]}})
                continue
            if kind not in ("word", "str"):
                break
            take()
            parts.append(_match(field, v, kind))
        if not parts:
            raise QueryError(f"{field}: no value")
        return {"bool": {how: parts, **({"minimum_should_match": 1} if how == "should" else {})}}

    if not toks:
        return {"match_all": {}}
    got = any_of()
    if pos < len(toks):
        raise QueryError(f"not read: {toks[pos][1]!r}")
    return got


def _plain(v: str) -> str:
    v = v[1:-1] if len(v) > 1 and v[0] == v[-1] == '"' else v
    return re.sub(r"\\(.)", r"\1", v)


def _match(field: str, v: str, kind: str) -> dict[str, Any]:
    if kind == "str":
        return {"match_phrase": {field: _plain(v)}}
    if v == "*":
        return {"exists": {"field": field}}
    if "*" in v.replace("\\*", ""):
        return {"query_string": {"fields": [field], "query": re.sub(r'([+\-=&|!(){}\[\]^"~?:/ ])', r"\\\1", _plain(v))}}
    return {"match": {field: {"query": _plain(v), "operator": "and"}}}


def _free(v: str, kind: str) -> dict[str, Any]:
    if kind == "str":
        return {"multi_match": {"query": _plain(v), "type": "phrase", "lenient": True}}
    if "*" in v:
        return {"query_string": {"query": re.sub(r'([+\-=&|!(){}\[\]^"~?:/ ])', r"\\\1", _plain(v)), "lenient": True}}
    return {"multi_match": {"query": _plain(v), "type": "best_fields", "lenient": True}}


def query_of(q: Any) -> dict[str, Any] | None:
    """A saved query ({query, language}, or a text of an old version) as OpenSearch reads it; None when empty."""
    if isinstance(q, dict) and "query" in q:
        text, lang = q.get("query"), str(q.get("language") or "lucene").lower()
    else:
        text, lang = q, "lucene"
    if isinstance(text, dict):
        return text or None
    text = str(text or "").strip()
    if not text or text == "*":
        return None
    if lang in ("kuery", "dql", "kql"):
        return dql(text)
    if lang == "lucene":
        return {"query_string": {"query": text, "analyze_wildcard": True}}
    raise QueryError(f"a query in {lang}")


def filters_of(items: Any) -> list[dict[str, Any]]:
    """The filter pills of a dashboard or a visualization, as OpenSearch reads them (the disabled ones left out)."""
    out = []
    for f in items or []:
        if not isinstance(f, dict):
            continue
        m = f.get("meta") or {}
        if m.get("disabled"):
            continue
        body = {k: v for k, v in f.items() if k not in ("meta", "$state")}
        if isinstance(body.get("query"), dict):
            got = body["query"]
        elif "exists" in body or "range" in body or "bool" in body or "match_phrase" in body or "script" in body:
            got = {k: v for k, v in body.items() if k in ("exists", "range", "bool", "match_phrase", "script")}
        elif m.get("type") == "phrase" and m.get("key"):
            p = m.get("params")
            got = {"match_phrase": {m["key"]: p.get("query") if isinstance(p, dict) else p}}
        elif m.get("type") == "phrases" and m.get("key"):
            got = {"bool": {"should": [{"match_phrase": {m["key"]: x}} for x in m.get("params") or []],
                            "minimum_should_match": 1}}
        elif m.get("type") == "exists" and m.get("key"):
            got = {"exists": {"field": m["key"]}}
        else:
            raise QueryError("a filter of an unknown form")
        out.append({"bool": {"must_not": [got]}} if m.get("negate") else got)
    return out


def source_of(ssj: Any) -> dict[str, Any]:
    """A searchSourceJSON's query and filters: {"filter": [...]} or {"why": ...}."""
    s = _json(ssj) or {}
    try:
        q = query_of(s.get("query"))
        return {"filter": ([q] if q else []) + filters_of(s.get("filter"))}
    except QueryError as ex:
        return {"why": f"its query is not one this version reads ({ex})"}


# --------------------------------------------------------------------------------------------- #
# the aggregations
# --------------------------------------------------------------------------------------------- #
def _name(a: dict[str, Any], others: dict[str, dict[str, Any]]) -> str:
    from supagent.osd import _metric_words

    label = str((a.get("params") or {}).get("customLabel") or "").strip()
    return label or re.sub(r"^the ", "", _metric_words(a, others) or str(a.get("type")))


def _metrics(aggs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    others = {str(a.get("id")): a for a in aggs}
    out, why = [], None
    for a in aggs:
        if a.get("schema") in ("segment", "group", "split", "bucket", "radius"):
            continue
        kind, p = str(a.get("type") or ""), a.get("params") or {}
        if isinstance(p.get("json"), str) and p["json"].strip() not in ("", "{}"):
            why = "its measure has a JSON input of its own"          # (a script, a missing value: another number)
            continue
        if kind not in SIMPLE:
            why = f"its measure ({kind.replace('_', ' ')}) is not one this version computes"
            continue
        out.append({k: v for k, v in {"type": kind, "field": p.get("field"), "name": _name(a, others),
                                      "percents": (p.get("percents") or [])[:3] or None}.items() if v})
    return out[:4], why


def _order(p: dict[str, Any], aggs: list[dict[str, Any]]) -> dict[str, Any]:
    """What a top list is ordered by when it is not its number of documents: "key", or a measure ({type, field}). "The 10
    slowest" are not the 10 busiest."""
    by = str(p.get("orderBy") or "")
    if by in ("", "_count", "1.count"):
        return {}
    if by in ("_key", "_term"):
        return {"by": "key"}
    main, _s, percent = by.partition(".")
    agg = p.get("orderAgg") if by == "custom" else next((a for a in aggs if str(a.get("id")) == main), None)
    kind, field = str((agg or {}).get("type") or ""), ((agg or {}).get("params") or {}).get("field")
    if kind not in SIMPLE - {"count"} or not field:
        return {}
    return {"by": {k: v for k, v in {"type": kind, "field": field, "percent": percent}.items() if v}}


def _buckets(aggs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for a in aggs:
        kind, p = str(a.get("type") or ""), a.get("params") or {}
        if a.get("schema") not in ("segment", "group", "split", "bucket") or kind == "date_histogram":
            continue
        if kind in ("terms", "significant_terms") and p.get("field"):
            out.append({"type": "terms", "field": p["field"], "size": int(p.get("size") or 5),
                        "asc": str(p.get("order") or "").lower() == "asc", **_order(p, aggs)})
        elif kind == "filters":
            named = []
            for f in p.get("filters") or []:
                q = query_of((f or {}).get("input"))
                named.append([str((f or {}).get("label") or ((f or {}).get("input") or {}).get("query") or "all")[:60],
                              q or {"match_all": {}}])
            if named:
                out.append({"type": "filters", "filters": named[:12]})
        elif kind == "range" and p.get("field"):
            out.append({"type": "range", "field": p["field"], "ranges": [
                {k: v for k, v in (r or {}).items() if k in ("from", "to") and v is not None} for r in p.get("ranges") or []]})
        # a histogram, a grid of places: the measure without them
    return out[:2]


def _tsvb(p: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None]:
    out, why = [], None
    for s in p.get("series") or []:
        ms = [m for m in s.get("metrics") or [] if isinstance(m, dict)]
        if not ms or s.get("hidden"):
            continue
        kind = str(ms[-1].get("type") or "")
        if len(ms) > 1 or kind not in SIMPLE - {"percentiles", "median"}:
            why = "a TSVB series computed from other series"
            continue
        q = query_of(s.get("filter")) if s.get("filter") else None
        out.append({"filter": [q] if q else [], "metrics": [{k: v for k, v in {
            "type": kind, "field": ms[0].get("field"), "name": str(s.get("label") or "").strip() or
            (f"{kind} of {ms[0]['field']}" if ms[0].get("field") else "number of documents")}.items() if v}],
            "buckets": [{"type": "terms", "field": s["terms_field"], "size": int(s.get("terms_size") or 10)}]
            if s.get("split_mode") == "terms" and s.get("terms_field") else []})
    return out[:6], why


def compile_object(obj: dict[str, Any], patterns: dict[str, dict[str, Any]], searches: dict[str, dict[str, Any]],
                   shared: dict[str, Any] | None = None) -> dict[str, Any]:
    """What computes a visualization or a saved search: {index, time, parts: [{filter, metrics, buckets}], levels} or
    {"why": what this version does not compute}. `shared`: the dashboard's own query and filters."""
    from supagent import osd as O

    a = obj.get("attributes") or {}
    kind = str(obj.get("type") or "visualization")
    own = source_of((a.get("kibanaSavedObjectMeta") or {}).get("searchSourceJSON"))
    named = (_json((a.get("kibanaSavedObjectMeta") or {}).get("searchSourceJSON")) or {}).get("index")
    pat = O._pattern(obj, patterns, named)
    why = own.get("why") or (shared or {}).get("why")
    filters = list(own.get("filter") or [])
    levels: list[Any] = []
    parts: list[dict[str, Any]] = []
    try:
        if kind == "search":
            parts = [{"filter": [], "metrics": [{"type": "count", "name": "number of documents"}], "buckets": []}]
        else:
            vis = _json(a.get("visState")) or {}
            vtype, p = str(vis.get("type") or ""), vis.get("params") or {}
            if kind == "visualization-visbuilder":
                aggs = (((_json(a.get("visualizationState")) or {}).get("activeVisualization") or {})
                        .get("aggConfigParams") or [])
            else:
                aggs = vis.get("aggs") or []
            if vtype in SKIPPED:
                return {"why": f"{SKIPPED[vtype]}: no value computed"}
            if vtype == "metrics":
                ip = p.get("index_pattern")
                ip = ip.get("title") or (patterns.get(str(ip.get("id"))) or {}).get("title") if isinstance(ip, dict) else ip
                pat = {"title": str(ip), "time": p.get("time_field")} if ip else pat
                q = query_of(p.get("filter")) if p.get("filter") else None
                filters += [q] if q else []
                parts, w = _tsvb(p)
                why = why or (w if not parts else None)
            else:
                aggs = [x for x in aggs if isinstance(x, dict) and x.get("enabled", True) is not False]
                metrics, w = _metrics(aggs)
                if not metrics and not w:
                    metrics = [{"type": "count", "name": "number of documents"}]
                why = why or (w if not metrics else None)
                parts = [{"filter": [], "metrics": metrics, "buckets": _buckets(aggs)}] if metrics else []
                for key in ("gauge", "metric"):
                    for r in ((p.get(key) or {}).get("colorsRange") or []) if isinstance(p.get(key), dict) else []:
                        if isinstance(r, dict) and r.get("from") is not None:
                            levels.append([r.get("from"), r.get("to")])
            line = p.get("thresholdLine") or {}
            if isinstance(line, dict) and line.get("show") and line.get("value") is not None:
                levels = [[line["value"], None]]
        search = O._search_of(obj, searches) if kind != "search" else None
        if search is not None:
            sa_ = search.get("attributes") or {}
            text = (sa_.get("kibanaSavedObjectMeta") or {}).get("searchSourceJSON")
            more = source_of(text)
            why = why or more.get("why")
            filters += more.get("filter") or []
            pat = pat or O._pattern(search, patterns, (_json(text) or {}).get("index"))
    except QueryError as ex:
        why = why or f"its query is not one this version reads ({ex})"
    if not why and not (pat or {}).get("title"):
        why = "its index pattern is gone"
    if not why and not (pat or {}).get("time"):
        why = "its index pattern has no time field: no period to read"
    if why:
        return {"why": why}
    return {k: v for k, v in {"index": pat["title"], "time": pat["time"], "filter": filters + list(
        (shared or {}).get("filter") or []), "parts": parts, "levels": levels}.items() if v}


def body(spec: dict[str, Any], windows: list[tuple[str, str, str]]) -> dict[str, Any]:
    """One request for every period: `windows` are (key, from, to), ISO times with their zone."""
    ranges = [{"range": {spec["time"]: {"gte": a, "lt": b}}} for _k, a, b in windows]
    aggs: dict[str, Any] = {}
    for i, part in enumerate(spec.get("parts") or []):
        inner = _nested(part, 0)
        if part.get("filter"):
            inner = {"f": {"filter": {"bool": {"filter": part["filter"]}}, "aggs": inner}}
        aggs[f"p{i}"] = {"filters": {"filters": {k: r for (k, _a, _b), r in zip(windows, ranges)}}, "aggs": inner}
    return {"size": 0, "track_total_hits": False, "query": {"bool": {
        "filter": list(spec.get("filter") or []) + [{"bool": {"should": ranges, "minimum_should_match": 1}}]}}, "aggs": aggs}


def _nested(part: dict[str, Any], depth: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for n, m in enumerate(part["metrics"]):
        kind, f = m["type"], m.get("field")
        if kind == "count":
            continue
        of = {"field": f, **({"missing": m["missing"]} if m.get("missing") is not None else {})}
        if kind in ("percentiles", "median"):
            out[f"m{n}"] = {"percentiles": {**of, "percents": [50] if kind == "median" else
                                            [float(x) for x in m.get("percents") or [50, 95, 99]]}}
        else:
            out[f"m{n}"] = {kind: of}
    buckets = part.get("buckets") or []
    if depth < len(buckets):
        b = buckets[depth]
        inner = _nested(part, depth + 1)
        if b["type"] == "terms":
            size = _shown(b, depth)                        # more than shown: a name of today's top 10 was perhaps 15th
            size = min(max(20 * size, 100), 300) if len(buckets) == 1 else min(3 * size, 60)       # the week before
            agg: dict[str, Any] = {"terms": {"field": b["field"], "size": size, **({"missing": b["missing"]} if b.get("missing") else {})}}
            way, by = "asc" if b.get("asc") else "desc", b.get("by")
            if by != "key" and (by or b.get("asc")):       # (0.14.2) each shard sends its own first ones: with few of them the "10
                agg["terms"]["shard_size"] = SHARD         # slowest" had the average of one shard (1,823 s for a server at 512)
            if by == "key":
                agg["terms"]["order"] = {"_key": way}
            elif by:
                kind, percent = by["type"], "50" if by["type"] == "median" else str(by.get("percent") or 95)
                many = kind in ("percentiles", "median")
                inner = {**inner, "o": {"percentiles": {"field": by["field"], "percents": [float(percent)]}} if many else
                         {kind: {"field": by["field"]}}}
                agg["terms"]["order"] = {f"o[{float(percent)}]" if many else "o": way}
            elif b.get("asc"):
                agg["terms"]["order"] = {"_count": "asc"}
        elif b["type"] == "filters":
            agg = {"filters": {"filters": {k: q for k, q in b["filters"]}}}
        else:
            agg = {"range": {"field": b["field"], "ranges": b["ranges"]}}
        out["b"] = {**agg, **({"aggs": inner} if inner else {})}
    return out


def _shown(bucket: dict[str, Any], depth: int) -> int:
    """The names of a top list its visualization shows."""
    return min(int(bucket.get("size") or 5), SIZE if depth == 0 else 4)


def lowest(spec: dict[str, Any]) -> bool:
    """It shows the names with the least of something: the 5 disks with the least room."""
    first = [(p.get("buckets") or [{}])[0] for p in spec.get("parts") or []]
    return len(first) == 1 and bool(first[0].get("asc")) and first[0].get("by") != "key"


def shown_first(spec: dict[str, Any]) -> int:
    """The values such a panel shows: its names times what is under each."""
    n = 1
    for i, b in enumerate(spec["parts"][0].get("buckets") or []):
        n *= _shown(b, i) if b["type"] == "terms" else len(b.get("filters") or b.get("ranges") or [1])
    part = spec["parts"][0]
    return max(1, n * len([m for m in part.get("metrics") or [] if not m.get("hidden")] + (part.get("formulas") or [])))


def cut(answer: dict[str, Any], key: str) -> bool:
    """A period has more names than were read: one that is missing there is not known to be 0."""
    def look(x: Any) -> bool:
        if isinstance(x, dict):
            return bool(x.get("sum_other_doc_count")) or any(look(v) for v in x.values())
        return any(look(v) for v in x) if isinstance(x, list) else False

    return any(look((p.get("buckets") or {}).get(key)) for p in (answer.get("aggregations") or {}).values()
               if isinstance(p, dict))


def rows(spec: dict[str, Any], answer: dict[str, Any], seconds: float = 0.0) -> dict[str, dict[tuple[str, ...], tuple[str, float]]]:
    """The values of each period: {window key: {(measure, value, value): (measure's name, number)}}. `seconds`: how long a
    period is, for the measures that are per second (0.14.2)."""
    out: dict[str, dict[tuple[str, ...], tuple[str, float]]] = {}
    aggs = answer.get("aggregations") or {}
    for i, part in enumerate(spec.get("parts") or []):
        for key, b in ((aggs.get(f"p{i}") or {}).get("buckets") or {}).items():
            into = out.setdefault(key, {})
            b = b.get("f") if part.get("filter") else b
            _leaves(part, b or {}, (), 0, into, seconds)
    return out


def _leaves(part: dict[str, Any], b: dict[str, Any], path: tuple[str, ...], depth: int, into: dict, seconds: float = 0.0) -> None:
    buckets = part.get("buckets") or []
    if depth < len(buckets):
        got = (b.get("b") or {}).get("buckets") or []
        items = got.items() if isinstance(got, dict) else ((str(x.get("key_as_string") or x.get("key")), x) for x in got)
        for k, x in items:
            _leaves(part, x, path + (str(k),), depth + 1, into, seconds)
        return
    each: dict[int, float] = {}                            # the measures by their number: what a formula is made of
    for n, m in enumerate(part["metrics"]):
        got = {"value": float(b.get("doc_count") or 0)} if m["type"] == "count" else b.get(f"m{n}") or {}
        for p, v in ((got["values"] or {}) if "values" in got else {"": got.get("value")}).items():
            if v is None or v != v:
                continue
            each[n] = float(v) / (seconds / m["per"]) if m.get("per") and seconds else float(v)
            name = m["name"] if not p or m["type"] == "median" or m.get("named") else f"p{float(p):g} {m.get('field')}"
            if not m.get("hidden"):
                into[(name, *path)] = (name, each[n])
    for f in part.get("formulas") or []:
        from supagent.light.grafquery import calculated

        try:
            into[(f["name"], *path)] = (f["name"], calculated(f["expr"], {k: each[n] for k, n in f["vars"].items()}))
        except (KeyError, ValueError, ZeroDivisionError):  # one of its measures has no value here
            continue
