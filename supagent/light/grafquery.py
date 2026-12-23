"""(0.14.2) A Grafana panel on an OpenSearch or Elasticsearch datasource, as the description osdquery.py reads for a Kibana
panel: the index and the time field its datasource says, its Lucene query, its measures, its groups.

It is then read like a Kibana panel: through Superset's own OpenSearch database, with the rights of the person who asks,
the period and the usual ones in one request. Grafana only says how the panel is computed.

Computed: count, average, sum, minimum, maximum, unique count, percentiles, extended statistics, rate, a moving average
(its measure), a cumulative sum (its total), a bucket script that is a ratio (an error rate), and logs or raw documents
(their number); by terms or by filters. Said as not computed, with the reason: PPL, ES|QL and DSL queries, traces, a value
script, a derivative. The steps over time are left out, as for Kibana: the period is one value, compared with the usual."""

from __future__ import annotations

import re
from typing import Any, Callable, Iterable

KIND = re.compile(r"elasticsearch|opensearch", re.I)
DOCUMENTS = "number of documents"
PLAIN = {"avg": "avg", "sum": "sum", "min": "min", "max": "max", "cardinality": "cardinality", "value_count": "value_count"}
WORDS = {"avg": "average of {f}", "sum": "sum of {f}", "min": "minimum of {f}", "max": "maximum of {f}",
         "cardinality": "unique count of {f}", "value_count": "number of values of {f}"}
AS_ITS_MEASURE = {"moving_avg", "moving_fn", "cumulative_sum"}
RAW = {"raw_document", "raw_data", "logs"}
UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}


class Unread(ValueError):
    """Why this panel is not computed, as it is said to the person."""


# --------------------------------------------------------------------------------------------- #
# what the panel asks
# --------------------------------------------------------------------------------------------- #
def _source(ds: Any) -> dict[str, Any]:
    return ds if isinstance(ds, dict) else {"uid": ds} if isinstance(ds, str) and ds else {}


def targets(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """The queries of a panel as Grafana keeps them (both forms of dashboard), the hidden ones left out."""
    data = ((panel.get("data") or {}).get("spec") or {}) if isinstance(panel.get("data"), dict) else {}
    out = []
    for q in data.get("queries") or []:                    # (schema v2)
        spec = (q or {}).get("spec") or {}
        body = spec.get("query") or {}
        if spec.get("hidden") or not isinstance(body, dict):
            continue
        out.append({**(body.get("spec") or {}), "refId": spec.get("refId"),
                    "datasource": {"uid": (body.get("datasource") or {}).get("name"), "type": body.get("group")}})
    own = _source(panel.get("datasource"))
    for t in panel.get("targets") or []:
        if isinstance(t, dict) and not t.get("hide"):
            out.append({**t, "datasource": _source(t.get("datasource")) or own})
    return out


def of_documents(t: dict[str, Any]) -> bool:
    """A query on documents: its datasource says it, or its form does (an old dashboard names no type)."""
    kind = str(_source(t.get("datasource")).get("type") or "")
    return bool(KIND.search(kind)) if kind and "$" not in kind else isinstance(t.get("bucketAggs"), list) or (
        isinstance(t.get("metrics"), list) and "expr" not in t)


def words(t: dict[str, Any]) -> str:
    """What such a query computes, in words: "number of documents by application where status:FAILED"."""
    what = [str(m.get("type") or "count") + (f" of {m['field']}" if m.get("field") and not m.get("pipelineAgg") else "")
            for m in t.get("metrics") or [] if isinstance(m, dict) and not m.get("hide")]
    by = [str(b.get("field") or b.get("type")) for b in t.get("bucketAggs") or []
          if isinstance(b, dict) and b.get("type") != "date_histogram"]
    text = " ".join(str(t.get("query") or "").split())
    return ", ".join(DOCUMENTS if x in ("count", *RAW) else x for x in what or ["count"]) + (
        " by " + ", ".join(by) if by else "") + (f" where {text}" if text and text != "*" else "")


# --------------------------------------------------------------------------------------------- #
# its query
# --------------------------------------------------------------------------------------------- #
def lucene(text: str, values: dict[str, str]) -> str | None:
    """A Lucene query with the dashboard's variables at their values: "All" is any value, several are ("a" OR "b"); None when
    a variable is left."""
    q = str(text or "")
    for name, value in sorted(values.items(), key=lambda kv: -len(kv[0])):
        n = re.escape(name)
        ref = re.compile(rf"\$\{{{n}(?::(?P<a>\w+))?\}}|\${n}(?!\w)|\[\[{n}(?::(?P<b>\w+))?\]\]")

        def put(m: re.Match[str], v: str = value) -> str:
            before, after = q[m.start() - 1:m.start()], q[m.end():m.end() + 1]
            if (m.group("a") or m.group("b")) == "regex" or (before == "/" and after == "/"):
                return f"({v})" if "|" in v else v
            if v in (".*", "*"):
                return "*"
            if before == after == '"':                     # NODE:"$node"
                return '" OR "'.join(v.split("|"))
            if "|" in v:
                return "(" + " OR ".join(f'"{x}"' for x in v.split("|")) + ")"
            return v if re.fullmatch(r"[\w.@*-]+", v) else '"' + v.replace('"', '\\"') + '"'

        q = ref.sub(put, q)
    q = re.sub(r'"\*"', "*", q)
    q = re.sub(r'(:\s*)("(?:[^"\\]|\\.)*"(?: OR "(?:[^"\\]|\\.)*")+)', r"\1(\2)", q)
    return None if re.search(r"\$\{?[A-Za-z_]|\[\[\w", q) else " ".join(q.split())


OPERATORS = {"=": '{k}:"{v}"', "!=": 'NOT {k}:"{v}"', "=~": "{k}:/{v}/", "!~": "NOT {k}:/{v}/", ">": "{k}:>{v}", "<": "{k}:<{v}"}


def ad_hoc(d: dict[str, Any]) -> list[tuple[str, str]]:
    """The filters a dashboard adds to every query of a datasource: [(the datasource it names, the filter)]."""
    out = []
    listed = (d.get("templating") or {}).get("list") if isinstance(d.get("templating"), dict) else None
    for v in listed or []:
        if isinstance(v, dict) and v.get("type") == "adhoc":
            for f in v.get("filters") or []:
                if isinstance(f, dict) and f.get("key") and str(f.get("operator") or "=") in OPERATORS:
                    out.append((str(_source(v.get("datasource")).get("uid") or ""), OPERATORS[str(f.get("operator") or "=")]
                                .format(k=f["key"], v=str(f.get("value") or "").replace('"', '\\"'))))
    return out


def fields_of(query: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r'(?<![\w"\\.@/])([A-Za-z_@][\w.@-]*):(?=\S)', re.sub(r'"(?:[^"\\]|\\.)*"', '""', query))))


# --------------------------------------------------------------------------------------------- #
# its measures
# --------------------------------------------------------------------------------------------- #
_TOKEN = re.compile(r"\s*(?:(?P<num>\d+\.?\d*|\.\d+)[dDfFL]?|(?P<name>params\.\w+|params\[['\"]\w+['\"]\]|\w+)|(?P<op><=|>=|==|!=|&&|\|\||[-+*/()<>?:]))")


def calculated(text: str, values: dict[str, float]) -> float:
    """The number a bucket script gives: + - * / ( ), comparisons and a condition (params.b > 0 ? params.a / params.b : 0);
    ValueError for anything else, ZeroDivisionError for a division by zero."""
    toks: list[tuple[str, str]] = []
    i, text = 0, re.sub(r"^\s*return\b|\(\s*(?:double|float|long|int)\s*\)|;\s*$", " ", str(text or "")).strip()
    while i < len(text):
        m = _TOKEN.match(text, i)
        if not m:
            raise ValueError(f"not read: {text[i:i + 20]!r}")
        toks.append((str(m.lastgroup), m.group(str(m.lastgroup))))
        i = m.end()
    pos = 0

    def peek() -> str:
        return toks[pos][1] if pos < len(toks) else ""

    def take(what: str = "") -> tuple[str, str]:
        nonlocal pos
        if pos >= len(toks) or (what and toks[pos][1] != what):
            raise ValueError(f"{what or 'a value'} is missing")
        pos += 1
        return toks[pos - 1]

    # each level gives a function: a condition computes only the side it takes (the other may divide by zero)
    def choice() -> Callable[[], float]:
        test = either()
        if peek() != "?":
            return test
        take()
        yes = choice()
        take(":")
        no = choice()
        return lambda: yes() if test() else no()

    def level(ops: dict[str, Callable[[float, float], float]], below: Callable[[], Callable[[], float]]) -> Callable[[], float]:
        left = below()
        while peek() in ops:
            op, right = ops[take()[1]], below()
            left = (lambda a=left, b=right, f=op: f(a(), b()))
        return left

    def either() -> Callable[[], float]:
        return level({"&&": lambda a, b: float(bool(a) and bool(b)), "||": lambda a, b: float(bool(a) or bool(b))}, compared)

    def compared() -> Callable[[], float]:
        return level({"<": lambda a, b: float(a < b), ">": lambda a, b: float(a > b), "<=": lambda a, b: float(a <= b),
                      ">=": lambda a, b: float(a >= b), "==": lambda a, b: float(a == b), "!=": lambda a, b: float(a != b)}, added)

    def added() -> Callable[[], float]:
        return level({"+": lambda a, b: a + b, "-": lambda a, b: a - b}, multiplied)

    def multiplied() -> Callable[[], float]:
        return level({"*": lambda a, b: a * b, "/": lambda a, b: a / b}, one)

    def one() -> Callable[[], float]:
        kind, v = take()
        if v == "-":
            inner = one()
            return lambda: -inner()
        if v == "(":
            inner = choice()
            take(")")
            return inner
        if kind == "num":
            return lambda: float(v)
        name = re.sub(r"^params(?:\.|\[['\"])|['\"]\]$", "", v)
        if kind != "name" or name not in values:
            raise ValueError(f"{v} is not known")
        return lambda: values[name]

    got = choice()
    if pos < len(toks):
        raise ValueError(f"not read: {toks[pos][1]!r}")
    return float(got())


def _script(m: dict[str, Any]) -> str:
    s = (m.get("settings") or {}).get("script") or m.get("inlineScript") or ""
    return str(s.get("inline") or s.get("source") or s.get("id") or "") if isinstance(s, dict) else str(s)


def _measure(kind: str, m: dict[str, Any], **more: Any) -> dict[str, Any]:
    field = str(m.get("field") or "")
    if not field:
        raise Unread("one of its measures names no field")
    if _script(m):
        raise Unread("its measure has a script of its own")
    missing = str((m.get("settings") or {}).get("missing") or "").strip()
    return {k: v for k, v in {"type": kind, "field": field, "name": WORDS[kind].format(f=field) if kind in WORDS else f"{kind} of {field}",
                              "missing": float(missing) if re.fullmatch(r"-?\d+(\.\d+)?", missing) else None, **more}.items() if v is not None}


def _of_one(m: dict[str, Any], by_id: dict[str, dict[str, Any]], timed: bool, depth: int = 0) -> list[dict[str, Any]]:
    """One measure of the panel as osdquery reads it (several for extended statistics)."""
    kind, st = str(m.get("type") or "count"), m.get("settings") or {}
    if kind == "count" or kind in RAW:
        return [{"type": "count", "name": DOCUMENTS}]
    if kind in PLAIN:
        return [_measure(kind, m)]
    if kind == "percentiles":
        percents = [float(x) for x in st.get("percents") or [] if re.fullmatch(r"\d+(\.\d+)?", str(x))]
        one = _measure(kind, m)
        return [{**one, "percents": [p], "name": f"p{p:g} of {one['field']}", "named": True} for p in percents[:4] or [25.0, 50.0, 75.0]]
    if kind == "extended_stats":
        wanted = [k for k, on in (m.get("meta") or {}).items() if on]
        got = [_measure("value_count" if k == "count" else k, m) for k in wanted if k in ("avg", "min", "max", "sum", "count")]
        if not got:
            raise Unread("its measure is a standard deviation")
        return got
    if kind == "rate":
        per = UNITS.get(str(st.get("unit") or "second"), 0)
        if not per:
            raise Unread(f"its rate is by {st.get('unit')}")
        what = _measure("value_count" if st.get("mode") == "value_count" else "sum", m) if m.get("field") else {
            "type": "count", "name": DOCUMENTS}
        return [{**what, "per": per, "name": f"{what['name']} per {st.get('unit') or 'second'}"}]
    if kind in AS_ITS_MEASURE:
        base = by_id.get(str(m.get("pipelineAgg") or m.get("field") or ""))
        if base is None or depth > 3:
            raise Unread("its measure is computed from another one that is gone")
        got = _of_one(base, by_id, timed, depth + 1)
        if kind == "cumulative_sum" and any(x["type"] not in ("count", "sum", "value_count") for x in got):
            raise Unread("its measure adds up averages")
        return got
    if kind in ("derivative", "serial_diff"):
        raise Unread("its measure is the change from one step to the next")
    raise Unread(f"its measure ({kind.replace('_', ' ')}) is not one this version computes")


def _ratio(m: dict[str, Any], by_id: dict[str, dict[str, Any]], timed: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """A bucket script: (the measures it is made of, {name, expr, vars}). Over a whole period only a ratio keeps its meaning:
    one that changes when every count doubles is a figure of each step."""
    used, names = [], []
    for v in m.get("pipelineVariables") or []:
        base = by_id.get(str((v or {}).get("pipelineAgg") or ""))
        if base is None:
            raise Unread("its measure is computed from another one that is gone")
        got = _of_one(base, by_id, timed)
        if len(got) > 1:
            raise Unread("its measure is computed from several values at once")
        used.append(got[0])
        names.append(str(v.get("name")))
    expr = _script(m)
    adds = {n for n, u in zip(names, used) if u["type"] in ("count", "sum", "value_count", "cardinality")}
    sample = {n: 3.0 + 2.0 * i for i, n in enumerate(names)}
    try:
        once, twice = (calculated(expr, {n: v * (k if n in adds else 1) for n, v in sample.items()}) for k in (1, 2))
    except (ValueError, ZeroDivisionError) as ex:
        raise Unread("its measure is a script this version does not read") from ex
    if timed and abs(once - twice) > 1e-9 * max(1.0, abs(once)):
        raise Unread("its measure is a calculation of each step, not of a period")
    return used, {"name": "ratio", "expr": expr, "vars": names}


# --------------------------------------------------------------------------------------------- #
# one query, then the panel
# --------------------------------------------------------------------------------------------- #
def _number(v: Any, values: dict[str, str], other: int) -> int:
    from supagent.light.cards import with_values

    text = with_values(str(v if v is not None else ""), values) or ""
    return int(text) if text.isdigit() else other


def _groups(t: dict[str, Any], by_id: dict[str, dict[str, Any]], values: dict[str, str]) -> list[dict[str, Any]]:
    out = []
    for b in t.get("bucketAggs") or []:
        kind, st = str((b or {}).get("type") or ""), (b or {}).get("settings") or {}
        if kind == "terms" and b.get("field"):
            by, order = str(st.get("orderBy") or ""), {}
            main = re.match(r"\w+", by)
            if by in ("_term", "_key"):
                order = {"by": "key"}
            elif main and main.group() in by_id:           # "1", "1[95.0]": the slowest are not the busiest
                m = by_id[main.group()]
                if m.get("field") and str(m.get("type")) in {*PLAIN, "percentiles"}:
                    percent = re.search(r"\[(\d+(?:\.\d+)?)\]", by)
                    order = {"by": {k: v for k, v in {"type": m["type"], "field": m["field"], "percent": percent and percent.group(1)}.items() if v}}
            out.append({"type": "terms", "field": b["field"], "size": _number(st.get("size"), values, 10) or 10,
                        "asc": str(st.get("order") or "").lower() == "asc", **order, **({"missing": st["missing"]} if st.get("missing") else {})})
        elif kind == "filters":
            named = []
            for f in st.get("filters") or []:
                text = lucene((f or {}).get("query") or "*", values)
                if text is None:
                    raise Unread("it needs a variable chosen on the dashboard")
                named.append([str((f or {}).get("label") or text)[:60], _query(text) or {"match_all": {}}])
            if named:
                out.append({"type": "filters", "filters": named[:12]})
        elif kind == "nested":
            raise Unread("it groups by nested documents")
        # a histogram, a grid of places: the measure without them, as for Kibana
    return out[:2]


def _query(text: str) -> dict[str, Any] | None:
    return {"query_string": {"query": text, "analyze_wildcard": True}} if text and text != "*" else None


def _refused(t: dict[str, Any]) -> str | None:
    language = str(t.get("queryType") or "").lower()
    if language == "ppl" or str(t.get("format") or "") == "ppl":
        return "its query is written in PPL"
    if language in ("esql", "es|ql") or str(t.get("queryLanguage") or "").lower() == "esql":
        return "its query is written in ES|QL"
    if language == "dsl" or (t.get("rawDSLQuery") and str(t.get("editorType") or "") == "code"):
        return "its query is written in the query DSL"
    return "it shows traces" if str(t.get("luceneQueryType") or "") == "Traces" else None


def part_of(t: dict[str, Any], values: dict[str, str], added: Iterable[str] = ()) -> dict[str, Any]:
    """{filter, metrics, buckets, formulas, steps, tops, fields} of one query of a panel (Unread: why it is not computed)."""
    why = _refused(t)
    if why:
        raise Unread(why)
    text = lucene(t.get("query") or "", values)
    if text is None:
        raise Unread("it needs a variable chosen on the dashboard")
    text = " AND ".join(f"({x})" for x in (text if text != "*" else "", *added) if x) if any(added) else text
    listed = [m for m in t.get("metrics") or [] if isinstance(m, dict)] or [{"id": "1", "type": "count"}]
    if str(t.get("luceneQueryType") or "") in ("Logs", "RawData", "Raw Data"):
        listed = [{"id": "1", "type": "logs"}]
    by_id = {str(m.get("id")): m for m in listed}
    raw = any(str(m.get("type")) in RAW for m in listed)
    timed = not raw and (t.get("bucketAggs") is None or any((b or {}).get("type") == "date_histogram" for b in t["bucketAggs"]))
    metrics: list[dict[str, Any]] = []
    formulas: list[dict[str, Any]] = []
    unread: Unread | None = None

    def place(m: dict[str, Any], shown: bool) -> int:
        """Its number among the measures asked (one asked for twice is read once)."""
        for i, x in enumerate(metrics):
            if {k: v for k, v in x.items() if k != "hidden"} == m:
                if shown:
                    x.pop("hidden", None)
                return i
        metrics.append(m if shown else {**m, "hidden": True})
        return len(metrics) - 1

    for m in listed:
        if m.get("hide"):
            continue
        try:
            if m.get("type") == "bucket_script":
                used, formula = _ratio(m, by_id, timed)
                formulas.append({**formula, "name": f"ratio {len(formulas) + 1}" if formulas else "ratio",
                                 "vars": {n: place(u, False) for n, u in zip(formula["vars"], used)}})
            else:
                for x in _of_one(m, by_id, timed):
                    place(x, True)
        except Unread as ex:
            unread = unread or ex
    if not formulas and all(x.get("hidden") for x in metrics):
        raise unread or Unread("all its measures are hidden")
    groups = [] if raw else _groups(t, by_id, values)
    label = " ".join(re.sub(r"\{\{[^}]*\}\}|\[\[[^\]]*\]\]", " ", str(t.get("alias") or "")).split()).strip(" -:,/")
    shown = [x for x in (*metrics, *formulas) if not x.get("hidden")]
    if re.search(r"[A-Za-z]{2}", label) and len(shown) == 1:  # the name the panel gives it ("errors")
        shown[0]["name"] = label
    # a threshold is said of each step's value: it holds for an average or a ratio, not for a day's count
    steps = [x["name"] for x in shown if not timed or x in formulas or x["type"] in ("avg", "min", "max", "percentiles") or x.get("per")]
    query = _query(text)
    return {k: v for k, v in {
        "filter": [query] if query else [], "metrics": metrics, "buckets": groups, "formulas": formulas,
        "steps": steps, "tops": [x["name"] for x in shown if timed and x.get("type") in ("min", "max")],
        "fields": list(dict.fromkeys([str(x["field"]) for x in (*metrics, *groups) if x.get("field")] + fields_of(text))),
        "text": text}.items() if v or k in ("filter", "metrics", "buckets")}


def pattern(text: Any) -> str:
    """A datasource's index as OpenSearch reads it: "[logs-]YYYY.MM.DD" is logs-*."""
    token = r"(?:Y{2,4}|G{4}|g{4}|M{2}|D{2,3}|H{2}|W{2}|w{2}|X)"
    parts = []
    for literal, dated in re.findall(r"\[([^\]]*)\]|([^\[]+)", str(text or "").strip()):
        parts.append(literal or re.sub(rf"{token}(?:[-._/]?{token})*", "*", dated))
    return re.sub(r"\*+", "*", "".join(parts))


def compile_panel(asked: list[dict[str, Any]], sources: Any, values: dict[str, str], added: list[tuple[str, str]] = ()) -> tuple[list[dict[str, Any]], str | None]:  # type: ignore[assignment]
    """([one description for each index and time field], why the rest is not computed) of a panel's queries on documents.
    `sources`: cards.Datasources; `added`: the dashboard's own filters."""
    found: dict[tuple[str, str], list[dict[str, Any]]] = {}
    why: str | None = None
    for t in asked:
        ds = t.get("datasource") or {}
        ref = str(ds.get("uid") or "")
        uid, kind = sources.find("" if ref.startswith("-- ") else ref, ds.get("type"), values)
        if not (KIND.search(kind or "") if kind else of_documents(t)):
            continue
        try:
            index, time = sources.documents(uid)
            mine = [f for u, f in added if not u or u == ref or (sources.find(u, "", values)[0] or u) == uid]
            part = part_of(t, values, mine)
            found.setdefault((index, time), []).append(part)
        except Unread as ex:
            why = why or str(ex)
    every = [p for some in found.values() for p in some]
    _apart(every)
    return [{"index": index, "time": time, "filter": [], "parts": [{k: p[k] for k in ("filter", "metrics", "buckets", "formulas") if k in p} for p in some],
             "steps": sorted({n for p in some for n in p.get("steps") or []}), "tops": sorted({n for p in some for n in p.get("tops") or []}),
             "fields": list(dict.fromkeys(f for p in some for f in p.get("fields") or []))}
            for (index, time), some in found.items()], why


def _apart(parts: list[dict[str, Any]]) -> None:
    """Two queries of a panel with the same measure: "number of documents, status:FAILED" and "number of documents, all"."""
    names = [{x["name"] for x in (*p["metrics"], *(p.get("formulas") or [])) if not x.get("hidden")} for p in parts]
    for i, p in enumerate(parts):
        same = {n for j, other in enumerate(names) if j != i for n in names[i] & other}
        end = str(p.get("text") or "all")[:60]
        if sum(str(x.get("text") or "all")[:60] == end for x in parts) > 1:
            end = f"query {i + 1}"
        for x in (*p["metrics"], *(p.get("formulas") or [])):
            if x["name"] in same and not x.get("hidden"):
                old, x["name"] = x["name"], f"{x['name']}, {end}"
                for k in ("steps", "tops"):
                    if k in p:
                        p[k] = [x["name"] if n == old else n for n in p[k]]
