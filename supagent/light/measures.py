"""One metric (Prometheus, Mimir) or one index field (OpenSearch) read by its name: the code writes the query.

The LLM never writes PromQL or SQL in the light mode: it gives a card's number, at most a label or a field to split by
and a value to keep, and this module writes the one right query for the kind of the metric. That is where most wrong
answers came from (a counter read as a level, an average of averages, a missing time filter):

    counter      its increase over the period (a total), or its rate per second when it counts bytes or seconds
    gauge        its average over the period, its last value and its peak
    histogram    its 95th percentile; its average, its number (from _sum and _count)
    field        a number: its average; a word: the documents per value; an index alone: its documents"""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
from typing import Any

from superset import db

from supagent.light.reading import (ENOUGH, LINES, WEEKS, Line, Reading, Shared, _apart, _fit, _legend, _level_line, _no_data, _who, keep_past, on_the_hour, past,
                                    _quoted, _same, _settle, _sort, _step, judge_peak, stands_out, usual_windows, whole_days)
from supagent.light.entities import PORT
from supagent.light.reading import _ident as _series
from supagent.light.window import Window

log = logging.getLogger(__name__)

NUMBERS = {"long", "integer", "short", "byte", "double", "float", "half_float", "scaled_float", "unsigned_long", "bigint",
           "int"}
SPLIT_FIRST = ("application", "app", "service", "service_name", "job", "component", "pool", "queue", "node", "host",
               "hostname", "instance", "server", "namespace", "pod", "device", "status", "code", "mountpoint")
MANY = 60                  # series of a metric past which it is split by one label rather than shown one by one
AGGS = ("avg", "sum", "max", "min", "count", "p95", "median", "distinct")
SAID = {"avg": "average", "sum": "sum", "max": "maximum", "min": "minimum"}


def how_of(agg: Any) -> tuple[str | None, list[list[Any]], list[list[Any]]]:
    """(the calculation, the conditions [[field, "=" or "!=", [values]]], the part counted of a share in %) of a measure: a word
    ("p95"), or what the form of a question to the data holds (0.15.0)."""
    if isinstance(agg, dict):
        return (None if agg.get("part") else agg.get("agg") or None), list(agg.get("only") or []), list(agg.get("part") or [])
    return agg or None, [], []


TIMES = {"@hour": 3600, "@day": 86400, "@week": 604800}      # (0.18.0) "per day": a line for each day, by its first moment
ALL = 500                                                     # (0.18.0) values read to put two figures side by side


def told_of(only: list[list[Any]]) -> str:
    return " and ".join(f"{k} {'is not' if op == '!=' else op} {' or '.join(v)}" for k, op, v in only)


def _matcher(k: str, op: str, values: list[str]) -> str:
    """A condition on a label, in PromQL."""
    if len(values) == 1:
        return f'{k}{op}"{_quoted(values[0])}"'
    return f'{k}{"=~" if op == "=" else "!~"}"{_quoted("|".join(re.escape(v) for v in values))}"'


def _condition(k: str, op: str, values: list[str]) -> str:
    """A condition on a field, in SQL."""
    if op in (">", ">=", "<", "<="):                         # (0.17.0) on a number, its values are one
        return f"{_ident(k)} {op} {float(values[0]):.15g}"
    if len(values) == 1:
        return f"{_ident(k)} {'=' if op == '=' else '<>'} {_text(values[0])}"
    return f"{_ident(k)} {'IN' if op == '=' else 'NOT IN'} ({', '.join(map(_text, values))})"


def unit_of(name: str, unit: str | None, metric_type: str | None = None) -> str | None:
    """A metric's unit: learned, else said by its name."""
    if re.fullmatch(r"[A-Z]{3}", str(unit or "")):            # EUR, USD
        return str(unit)
    u = str(unit or "").lower()
    if u and u not in ("count", "none", "unknown"):
        return {"seconds": "s", "milliseconds": "ms", "ratio": "percentunit", "percent": "percent"}.get(u, u)
    base = re.sub(r"_(total|count|sum|bucket)$", "", name)
    for end, said in (("seconds", "s"), ("milliseconds", "ms"), ("_ms", "ms"), ("bytes", "bytes"), ("ratio", "percentunit"),
                      ("percent", "percent"), ("_pct", "percent")):
        if base.endswith(end):
            return said
    return None


def _labels_of(obj: Any) -> dict[str, int]:
    """The metric's labels and how many values each has (0: not known)."""
    from supagent.light.entities import _number
    from supagent.models import KObject

    out = {str(x): 0 for x in (obj.stats or {}).get("labels") or []}
    for name, stats in db.session.query(KObject.name, KObject.stats).filter(
            KObject.source_id == obj.source_id, KObject.kind == "label", KObject.parent == obj.name,
            KObject.gone_at.is_(None)):
        out[str(name)] = _number((stats or {}).get("cardinality"))      # (">=200" for a label too large to be listed whole)
    return out


def labels_now(obj: Any) -> list[str]:
    """The labels of a metric known by its name only (no dashboard shows it), asked to its source now; [] when it does not say."""
    from superset.models.core import Database

    from supagent.agent import now
    from supagent.models import Source
    from supagent.tools import _promagg_connection

    try:
        source = db.session.get(Source, obj.source_id)
        conn = _promagg_connection(db.session.get(Database, source.database_id))
        try:
            b = int(now().timestamp() * 1000)
            return [x for x in conn.client.label_names([obj.name], b - 86_400_000, b) if x != "__name__"]
        finally:
            conn.close()
    except Exception as ex:  # pylint: disable=broad-except   (its page opens without them)
        db.session.rollback()
        log.info("supagent: the labels of %s were not read: %s", obj.name, str(ex)[:200])
        return []


DULL = {"cpu", "core", "mode", "quantile"}             # they say nothing of who it is: only when there is no other


def _split(labels: dict[str, int], series: int | None) -> list[str]:
    """How a metric with many series is shown when the question does not say: by its best label (few values, a name
    people use), alone when it has none."""
    fit = [x for x in labels if x != "le" and 1 < (labels[x] or MANY + 1) <= MANY]
    for name in SPLIT_FIRST:
        for x in fit:
            if x.lower() == name:
                return [x]
    return sorted(fit, key=lambda x: (x.lower() in DULL or x.startswith("__"), labels[x]))[:1]


def _real(name: str, known: dict[str, int] | list[str]) -> str | None:
    low = {k.lower(): k for k in known}
    return low.get(str(name or "").strip().lower())


HOSTS = ("node", "instance", "host", "hostname", "server", "nodename")       # the labels and fields that name a server


def _alike(name: str, known: dict[str, int] | list[str]) -> str | None:
    """The label or field of this name; for a server, the one that names the servers here ("by server": node)."""
    real = _real(name, known)
    if real is None and str(name or "").strip().lower().rstrip("s") in HOSTS:
        real = next((x for h in HOSTS for x in known if x.lower() == h), None)
    return real


def _found(conn: Any, metric: str, labels: dict[str, int], shared: Shared, a: int, b: int) -> tuple[dict[str, str], list[str]]:
    """({label of this metric: value}, the names it has no label for): a server known as node is looked for under the
    label that names the servers in this metric, with or without its port."""
    out: dict[str, str] = {}
    missing = []
    asked = shared.asked()
    for k, v in shared.where.items():
        real, written = asked.label(labels, k)
        if real and written:
            out[real] = written
            continue
        real = _real(k, labels)
        if real is None and k.lower() in HOSTS:
            for x in [x for h in HOSTS for x in labels if x.lower() == h]:
                hit = next((h for h in conn.client.label_values(x, [metric], a, b) if re.sub(r":\d+$", "", h).lower() == v.lower()), None)
                if hit:
                    real, v = x, hit
                    break
        if real:
            out[real] = v
        else:
            missing.append(k)
    return out, missing


def _said(r: Reading, where: dict[str, str], missing: list[str], by: list[str], split: list[str]) -> None:
    """What was asked and cannot be done, in the figure's own title: a total is never taken for one server's figure."""
    from supagent.light.reading import _unfiltered

    if missing:
        r.title += f" (for all, not only {', '.join(where[k] for k in missing)}: it has no {', '.join(missing)})"
        r.note = _unfiltered(missing)
    lost = [b for b in by if b] if by and not split else []
    if lost:
        r.title += f" (it has no {', '.join(lost)} to split by)"


def read_metric(obj: Any, shared: Shared, by: list[str] | None = None, agg: str | None = None, usual: bool = True) -> Reading:
    """A metric of the dictionary over the window, on the database it was learned from, as the current user."""
    from superset.models.core import Database

    from supagent.models import Source
    from supagent.security import can_use_database
    from supagent.tools import _promagg_connection

    r = Reading(system="metric", board="", board_title="", title=obj.name)
    source = db.session.get(Source, obj.source_id)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        r.status, r.reason = "skipped", "you may not query its database"
        return r
    r.board_title = database.database_name
    labels = _labels_of(obj)
    known = (obj.name, str(obj.metric_type or "unknown"), obj.unit, (obj.stats or {}).get("series"))
    conn = _promagg_connection(database)
    db.session.commit()
    try:
        return _metric(conn, r, known, labels, shared, by, agg, usual, (database.id, _who(database)))
    finally:
        conn.close()


def _metric(conn: Any, r: Reading, known: tuple[str, str, str | None, int | None], labels: dict[str, int], shared: Shared,
            by: list[str] | None, agg: Any, usual: bool, whose: tuple = ()) -> Reading:
    name, kind, own_unit, series = known
    r.lowest = isinstance(agg, dict) and bool(agg.get("lowest"))
    figure = agg if isinstance(agg, dict) and agg.get("resource") else None      # (0.16.1) CPU, memory, disk...: its own formula
    among = (agg.get("among") or {}) if isinstance(agg, dict) else {}
    agg, only, share = how_of(agg)
    w = shared.window
    a, b = conn.zone.utc_ms(w.start), conn.zone.utc_ms(w.end)
    if not labels:                                            # no dashboard shows it: its name was learned, not its labels
        labels = {x: 0 for x in conn.client.label_names([name], a, b) if x != "__name__"}
    where, missing = _found(conn, name, labels, shared, a, b) if labels else (dict(shared.where), [])     # (no data: said below)
    timed = next((TIMES[c] for c in by or [] if c in TIMES), 0)
    by = [c for c in by or [] if c not in TIMES] if timed else by
    split = [x for x in (_alike(c, labels) for c in by or []) if x and x != "le"]
    few, own_split = _among(among, lambda a, k: a.label(labels, k))
    split = own_split or split
    if not split and not by and not timed and not where and not only and not share and figure is None and (series or 0) > 12:
        split = _split({k: v for k, v in labels.items() if k not in where}, series)
    if figure is not None and not split and not by and not where and not timed and not figure.get("whole"):      # nobody is named: each server
        split = [x for h in HOSTS for x in labels if x.lower() == h][:1]
    parts = [f'{k}="{_quoted(v)}"' for k, v in where.items()] + [f'{k}=~"({_quoted("|".join(re.escape(PORT.sub("", v)) for v in vs))})(:[0-9]+)?"' if any(PORT.search(v) for v in vs) else _matcher(k, "=", vs) for k, vs in few]
    cond = [_matcher(k, op, v) for k, op, v in only]
    match, counted = ("{" + ", ".join(x) + "}" if x else "" for x in (parts + cond, parts + cond + [_matcher(*c) for c in share]))
    unit = unit_of(name, own_unit, kind)
    counter = kind == "counter" or name.endswith("_total") or (kind in ("histogram", "summary") and
                                                               name.endswith(("_count", "_sum")))
    per = f" by ({', '.join(split)})" if split else ""
    total = wide = events = False
    if figure is not None:
        from supagent.light import resources

        conditions = parts + cond
        expr, unit, split = resources.written(figure, conditions, split, bool(where))
        r.title = str(figure.get("title") or figure["resource"])
        wide = bool(split) and split[0] not in where and not few and not timed and (labels.get(split[0]) or MANY + 1) > MANY
        if wide:                                              # each of many servers: one figure of each, never its whole curve
            expr, total = f"avg_over_time(({expr})[__WINDOW__:__EACH__])", True
    elif share:                                                 # a part of the whole, in %: 0 for what has none of them
        inside = f"sum{per} (increase({name}{counted}[__WINDOW__]))" if counter else f"sum{per} ({name}{counted})"
        whole = f"sum{per} (increase({name}{match}[__WINDOW__]))" if counter else f"sum{per} ({name}{match})"
        expr, total, unit = f"100 * ({inside} or 0 * {whole}) / {whole}", counter, "percent"
        r.title = f"{name}, share of {told_of(share)}"
    elif name.endswith("_bucket") and "le" in labels and agg in ("avg", "count", "sum") and conn.client.label_names([f"{name[:-7]}_count"], a, b):
        base, total = name[:-7], True                         # (0.18.0) its own average and its own number: the 95th percentile is neither
        summed, number = (f"sum{per} (increase({base}_{x}{match}[__WINDOW__]))" for x in ("sum", "count"))
        expr = f"{summed} / {number}" if agg == "avg" else number if agg == "count" else summed
        r.title, unit = f"{base}, {'average' if agg == 'avg' else 'number' if agg == 'count' else 'sum'}", None if agg == "count" else unit
    elif name.endswith("_bucket") and "le" in labels:
        inner = ", ".join(["le"] + split)
        expr = f"histogram_quantile({0.5 if agg == 'median' else 0.95}, sum by ({inner}) (rate({name}{match}[__STEP__])))"
        r.title = f"{name[:-7]}, {'median' if agg == 'median' else '95th percentile'}"
    elif counter and (unit in ("s", "bytes", "ms") or agg == "per_second"):
        expr = f"sum{per} (rate({name}{match}[__STEP__]))"
        r.title = f"{name}, per second"
        unit = {"bytes": "binBps", "s": "seconds per second"}.get(unit, unit or "per second")
        if name.endswith(("cpu_seconds_total",)) and "mode" in labels and "mode" not in where and "mode" not in split and all(k == "mode" and op == "!=" for k, op, _v in only):
            idle = "{" + ", ".join([f'{k}="{_quoted(v)}"' for k, v in where.items()] + ['mode="idle"']) + "}"
            expr, unit = f"1 - avg{per} (rate({name}{idle}[__STEP__]))", "percentunit"
            r.title = f"{name}, CPU busy"
    elif counter:
        expr, total = f"sum{per} (increase({name}{match}[__WINDOW__]))", True
        r.title = f"{name}, total over the period"
        events = not unit and not name.endswith("_sum")
    else:
        how = agg if agg in ("avg", "sum", "max", "min") else "avg"
        expr = f"{how}{per} ({name}{match})" if split or (not where and (series or MANY + 1) > 12) or agg or timed else f"{name}{match}"
        r.title = name + (f", {how}" if expr.startswith(how) else "")
    r.unit, r.level, r.adds = unit, not total or wide, total and not share and not wide and not (name.endswith("_bucket") and agg == "avg")
    if only:
        r.title += " where " + told_of(only)
    if split:
        r.title += f" by {', '.join(split)}"
    if split and where:                                       # (0.16.1) "free space on srv-1", by mountpoint: of whom is said too
        r.title += f", {', '.join(where.values())}"
    elif where:
        r.of = " and ".join(f"{k} = {v}" for k, v in where.items())
    _said(r, shared.where, missing, [c for c in by or [] if c != "le"], split)
    if timed:
        r.window = w
        return _by_time(conn, r, expr, total, timed, w, events)
    step = _step(w)

    def filled(win: Window) -> str:
        return expr.replace("__WINDOW__", f"{win.seconds}s").replace("__EACH__", f"{max(300, win.seconds // 24)}s").replace("__STEP__", f"{300 if wide else max(300, 2 * step)}s")

    def ask(win: Window) -> list[tuple[dict[str, str], list[tuple[float, float]]]]:
        a, b = conn.zone.utc_ms(win.start), conn.zone.utc_ms(win.end)
        key = ("metric", whose, expr, total, step, a, b)
        kept = past(key) if win is not w else None
        if kept is not None:
            return kept
        if total:
            got = conn.client.query(filled(win), b)
        else:
            got = conn.client.query_range(filled(win), a, b, step * 1000)
        out = []
        for s in got:
            pts = [(t / 1000, _event(float(v)) if events else float(v)) for t, v in s.points if v is not None and not math.isnan(v)]
            if pts:
                out.append(({k: v for k, v in s.labels.items() if k != "__name__"}, pts))
        if win is not w:
            keep_past(key, out)
        return out

    def named(lab: dict[str, str], alone: bool) -> str:
        own = {k: v for k, v in lab.items() if k not in where and not (k == "instance" and {"node", "host", "pod"} & set(lab))}
        out = ", ".join(where.values()) if alone and where else _legend(own, None, alone) or ("total" if total else "all")
        return PORT.sub("", out) if figure is not None else out      # (a server's CPU is not its exporter's port's)

    r.query = filled(w)
    found = ask(w)
    if not found:
        r.title += f", {', '.join(where.values())}" if where and not split else ""
        return _no_data(r, None, lambda k: bool(ask(w.before(k)))) if not where and not only else _none(r, where, only)
    lines: dict[tuple, Line] = {}
    for lab, pts in found:
        name_ = named(lab, len(found) == 1)
        lines[_series(0, lab)] = Line(name=name_, value=round(pts[-1][1], 6)) if total else _level_line(name_, pts)
    names = {k: x.name for k, x in lines.items()}
    r.every, r.window = {x.name: float(x.value or 0.0) for x in lines.values()}, w
    if agg in ("max", "min") and not total:                  # (0.18.0) "the longest queue": the highest moment, not the average of the period
        r.every = {named(lab, len(found) == 1): (max if agg == "max" else min)(v for _t, v in pts) for lab, pts in found if pts}
    _apart(lines)
    if figure is not None and figure.get("free"):             # (the most room it had is no peak)
        for x in lines.values():
            x.peak = None
    seen: list[tuple[dict[tuple, float], dict[tuple, float]]] = []      # each usual period: the values, the peaks

    def read_all(wins: list[Window]) -> None:
        for win in wins:
            got = ask(win)
            if got:
                said = [(_series(0, lab), named(lab, len(found) == 1), pts) for lab, pts in got]
                seen.append((_same(names, {k: (n, pts[-1][1] if total else sum(v for _t, v in pts) / len(pts)) for k, n, pts in said}),
                             _same(names, {k: (n, max(v for _t, v in pts)) for k, n, pts in said})))

    if usual:
        read_all([on_the_hour(w.before(k), w) for k in range(1, WEEKS + 1)])
        if len(seen) < ENOUGH:                                # its server keeps less than three weeks: the days before
            weeks, seen = seen, []
            read_all([on_the_hour(x, w) for x in w.days_before()])
            if len(seen) >= ENOUGH:
                r.against = "days"
            else:
                seen = weeks
    _settle(r, lines, [v for v, _p in seen], lambda _k: total and not share and not wide)
    if not total and len(seen) >= ENOUGH and any(stands_out(x) for x in lines.values()):
        for key, line in lines.items():
            if stands_out(line):
                judge_peak(line, [p[key] for _v, p in seen[:3] if key in p])
        _sort(r, list(lines.values()))
    return r


def moment(at: dt.datetime, seconds: int) -> str:
    """The name of a line of time, that sorts by itself: "2026-09-23", "2026-09-23 14:00"."""
    return f"{at:%Y-%m-%d}" if seconds >= 86400 else f"{at:%Y-%m-%d %H:%M}"


def _starts(w: Window, seconds: int) -> list[dt.datetime]:
    """The first moments of the hours, days or weeks of a period; the first one may begin before it."""
    at = w.start.replace(minute=0, second=0, microsecond=0) if seconds < 86400 else dt.datetime.combine(w.start.date(), dt.time())
    if seconds >= 604800:
        at -= dt.timedelta(days=at.weekday())
    out = []
    while at < w.end and len(out) < ALL:
        out.append(at)
        at += dt.timedelta(seconds=seconds)
    return out


def _event(v: float) -> float:
    """(0.18.0) Prometheus stretches an increase to the ends of its period: 811.6 failed jobs are 812. Below ten, only what is nearly whole."""
    return float(round(v)) if abs(v) >= 10 or abs(v) >= 1 and abs(v - round(v)) <= 0.03 * abs(v) else v


def _by_time(conn: Any, r: Reading, expr: str, total: bool, seconds: int, w: Window, events: bool = False) -> Reading:
    """(0.18.0) A metric per hour, day or week, each read at its end: a counter's increase in it, a level's average over it."""
    lines: dict[str, Line] = {}
    ends = [min(a + dt.timedelta(seconds=seconds), w.end) for a in _starts(w, seconds)]
    for a, b in zip(_starts(w, seconds), ends):
        span = int((b - max(a, w.start)).total_seconds())
        if span < 60:
            continue
        inner = expr.replace("__WINDOW__", f"{span}s").replace("__STEP__", "300s")
        r.query = r.query or (inner if total else f"avg_over_time(({inner})[{span}s:{max(60, span // 48)}s])")
        got = conn.client.query(inner if total else f"avg_over_time(({inner})[{span}s:{max(60, span // 48)}s])", conn.zone.utc_ms(b))
        value = next((float(v) for s in got for _t, v in s.points if v is not None and not math.isnan(v)), None)
        if value is not None:
            lines[moment(a, seconds)] = Line(name=moment(a, seconds), value=round(_event(value) if events else value, 6))
    if not lines:
        r.status, r.reason = "empty", "no data in this period"
        return r
    r.every, r.level = {k: float(x.value or 0.0) for k, x in lines.items()}, False
    r.lines = list(lines.values())
    return r


def _among(among: dict[str, list[str]], real: Any) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """(0.16.1) The few things compared, as this metric or this index writes them: [(its label, the values)], and its label to split by."""
    from supagent.light.same import Asked

    out: dict[str, list[str]] = {}
    for k, values in among.items():
        for v in values:
            name, written = real(Asked({k: v}), k)
            if name:
                out.setdefault(name, []).append(written or v)
    return list(out.items()), list(out)[:1]


def _none(r: Reading, where: dict[str, str], only: list[list[Any]] = ()) -> Reading:
    r.status = "empty"
    r.reason = "no data in this period for " + ", ".join([f"{k} = {v}" for k, v in where.items()] + ([told_of(only)] if only else []))
    return r


def _ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _text(v: Any) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def read_field(obj: Any, shared: Shared, by: list[str] | None = None, agg: str | None = None, usual: bool = True) -> Reading:
    """A field of an index (or an index: its documents) over the window, as the current user: one SQL per period."""
    from superset.models.core import Database

    from supagent.models import KObject, Source
    from supagent.security import can_use_database
    from supagent.tools import _run

    planned, lowest = isinstance(agg, dict), isinstance(agg, dict) and bool(agg.get("lowest"))
    everything = planned and bool(agg.get("all"))
    among = (agg.get("among") or {}) if isinstance(agg, dict) else {}
    agg, only, share = how_of(agg)
    index = obj.name if obj.kind == "index" else obj.parent
    r = Reading(system="field", board="", board_title="", title=index if obj.kind == "index" else f"{index}.{obj.name}")
    source = db.session.get(Source, obj.source_id)
    database = db.session.get(Database, source.database_id) if source is not None else None
    r.lowest = lowest
    if database is None or not can_use_database(database):
        r.status, r.reason = "skipped", "you may not query its database"
        return r
    r.board_title = database.database_name
    head = db.session.query(KObject).filter_by(source_id=obj.source_id, kind="index", name=index).first()
    fields = {n: t for n, t in db.session.query(KObject.name, KObject.data_type).filter(
        KObject.source_id == obj.source_id, KObject.kind == "field", KObject.parent == index, KObject.gone_at.is_(None))}
    time_field = (head.stats or {}).get("time_field") if head is not None else None
    if not time_field:
        time_field = next((n for n, t in fields.items() if t in ("date", "date_nanos", "timestamp")), None)
    if not time_field:
        r.status, r.reason = "skipped", "this index has no time field: no period to read"
        return r
    t = _ident(time_field)

    def holds(name: str, v: str) -> bool:
        """This field held the value in the weeks that are read: HOST may be the server, or where the job was sent from."""
        a, b = shared.window.before(WEEKS).start, shared.window.end
        _c, rows, _cut = _run(database, f"SELECT COUNT(*) AS v FROM {_ident(index)} WHERE {t} >= '{a:%Y-%m-%d %H:%M:%S}' AND {t} < "
                                        f"'{b:%Y-%m-%d %H:%M:%S}' AND {_ident(name)} = {_text(v)}", 1, extract=False)
        return bool(rows and rows[0][0])

    where: dict[str, str] = {}
    missing: list[str] = []
    asked = shared.asked()
    for k, v in shared.where.items():
        real, written = asked.field(fields, k, index)
        if real and written:
            where[real] = written
            continue
        real = _real(k, fields)
        if real is None and k.lower() in HOSTS:               # a server known as node: under the field that names it here
            real = next((x for h in HOSTS for x in fields if x.lower() == h and holds(x, v)), None)
        if real:
            where[real] = v
        else:
            missing.append(k)
    timed = next((c for c in by or [] if c in TIMES), "")
    by = [c for c in by or [] if c not in TIMES] if timed else by
    split = [x for x in (_alike(b, fields) for b in by or []) if x]
    few, own_split = _among(among, lambda a, k: a.field(fields, k, index))
    split, only = own_split or split, only + [[k, "=", vs] for k, vs in few]
    number = obj.kind == "field" and str(obj.data_type or "").lower() in NUMBERS
    how = agg if agg in AGGS else None
    f = _ident(obj.name)
    if share:
        measure, what, count = f"100.0 * COUNT(*) FILTER (WHERE {' AND '.join(_condition(*c) for c in share)}) / COUNT(*)", f"share of {told_of(share)}", False
    elif obj.kind == "field" and not number and how != "distinct":
        split = [obj.name] if obj.name not in where else split      # the documents per value of a word
        measure, what, count = "COUNT(*)", "documents", True
    elif obj.kind == "index" or how == "count":
        measure, what, count = "COUNT(*)", "documents", True
    elif how == "distinct":
        measure, what, count = f"COUNT(DISTINCT {f})", f"distinct {obj.name}", False
    elif how in ("p95", "median"):
        measure, what, count = f"QUANTILE_CONT({f}, {0.95 if how == 'p95' else 0.5})", f"{'95th percentile' if how == 'p95' else 'median'} of {obj.name}", False
    else:
        how = how or "avg"
        measure, what, count = f"{how.upper()}({f})", f"{SAID[how]} of {obj.name}", how == "sum"
    said = [f"{k} = {v}" for k, v in where.items()] + ([told_of(only)] if only else [])
    r.title = f"{what} in {index}" + (f" where {' and '.join(said)}" if said else "") + (
        f" per {timed[1:]}" if timed else f" by {', '.join(split)}" if split else "")
    _said(r, shared.where, missing, by or [], split)
    r.unit = "percent" if share else unit_of(obj.name, obj.unit) if number and not count and how != "distinct" else None
    r.adds = count or how == "distinct"
    cond = "".join(f" AND {_ident(k)} = {_text(v)}" for k, v in where.items()) + "".join(f" AND {_condition(*c)}" for c in only)
    cols = f"DATE_TRUNC('{timed[1:]}', {t})" if timed else ", ".join(_ident(x) for x in split)

    def sql(win: Window) -> str:
        return (f"SELECT {cols + ', ' if cols else ''}{measure} AS v FROM {_ident(index)} WHERE {t} >= '{win.start:%Y-%m-%d %H:%M:%S}'"
                f" AND {t} < '{win.end:%Y-%m-%d %H:%M:%S}'{cond}" + (" GROUP BY 1 ORDER BY 1" if timed else f" GROUP BY {cols} ORDER BY v {'ASC' if lowest else 'DESC'}" if cols else ""))

    whole: dict[dt.datetime, bool] = {}                      # a period -> all its names were read

    def ask(win: Window) -> dict[tuple, float]:
        from supagent.light.reading import _moment

        _c, rows, over = _run(database, sql(win), ALL if everything or timed else 4 * LINES, extract=False)
        whole[win.start] = not over
        if timed:
            return {(moment(_moment(row[0]), TIMES[timed]),): float(row[1]) for row in rows if row[0] is not None and row[1] is not None}
        return {tuple(str(x) for x in row[:-1]) or (what,): float(row[-1]) for row in rows if row[-1] is not None}

    def ends() -> tuple[Any, Any]:
        from supagent.light.reading import _moment

        win = Window(shared.window.before(WEEKS + 1).start, min(shared.window.end, shared.now), "")
        _c, rows, _cut = _run(database, f"SELECT MIN({t}) AS a, MAX({t}) AS b FROM {_ident(index)} WHERE {t} >= "
                                        f"'{win.start:%Y-%m-%d %H:%M:%S}' AND {t} <= '{win.end:%Y-%m-%d %H:%M:%S}'", 1, extract=False)
        return (_moment(rows[0][0]), _moment(rows[0][1])) if rows else (None, None)

    first, last = shared.once(("field", obj.source_id, index), ends)
    w = shared.window

    def newest(b: dt.datetime, a: dt.datetime | None = None) -> Any:
        from supagent.light.reading import _moment

        _c, rows, _cut = _run(database, f"SELECT MAX({t}) AS b FROM {_ident(index)} WHERE {t} > '{a or w.before(WEEKS + 1).start:%Y-%m-%d %H:%M:%S}' AND {t} < '{b:%Y-%m-%d %H:%M:%S}'", 1, extract=False)
        return _moment(rows[0][0]) if rows else None
    daily = whole_days(r, w, first, last, shared.now, lambda a, b: newest(b, a) is not None, newest) if not shared.exact else None
    w = daily or w
    if last is None or last < w.start:
        return _no_data(r, last, lambda k: bool(sum(ask(w.before(k)).values())))
    w = daily or (_fit(r, w, last) if not shared.exact else w)
    usual, r.window = usual and not r.open and not timed, w
    r.query = sql(w)
    if planned:                                              # (0.15.0) osagg says how it would do it before it does it
        from supagent.light.asking import Refused, explained

        try:
            plan = explained(database, r.query)
        except Refused:
            raise
        except Exception as ex:  # pylint: disable=broad-except   (an osagg that explains nothing: the query runs, with the same checks)
            db.session.rollback()
            log.info("supagent: a query was not explained: %s", str(ex)[:200])
            plan = ""
        r.query = f"-- {plan}\n{r.query}" if plan else r.query
    now = {k: v for k, v in ask(w).items()}
    r.every, r.full = {", ".join(k): v for k, v in now.items()} if split or timed else {"": v for v in [*now.values(), *([0.0] if count and not now else [])][:1]}, whole[w.start]
    befores, all_there = [], []
    for win in usual_windows(r, w, first) if usual else ():
        got = ask(win)
        if got:
            befores.append(got)
            all_there.append(whole[win.start])
    if not now or (count and not split and not timed and not now.get((what,))):
        if planned and count and any(sum(b.values()) for b in befores):      # (0.15.0) the index has records, none like this: that is 0, against its usual
            now = {} if split else {(what,): 0.0}
        elif where or only:
            return _none(r, where, only)
    _settle(r, {k: Line(name=", ".join(k), value=v) for k, v in now.items()}, befores, lambda _k: count, all_there, whole[w.start])
    if not r.lines:
        r.status, r.reason = "empty", "nothing in this period"
    return r


def read_named(username: str, items: list[tuple[int, list[str], str | None]], shared: Shared, seconds: float) -> list[Reading]:
    """Several metrics or fields of the dictionary at the same time: (supagent_object id, split by, aggregation) each."""
    return read_each(username, [(*x, shared, True) for x in items], seconds)


def read_each(username: str, items: list[tuple[int, list[str], Any, Shared, bool]], seconds: float) -> list[Reading]:
    """(0.18.0) The same, each over its own period, with its usual or without."""
    import threading

    from flask import current_app

    from supagent.light.reading import _short
    from supagent.models import KObject
    from supagent.security import acting_as

    app = current_app._get_current_object()
    db.session.commit()
    out: list[Reading | None] = [None] * len(items)

    def work(i: int, ident: int, by: list[str], agg: Any, shared: Shared, usual: bool) -> None:
        with app.app_context():
            t0, name = dt.datetime.now(), f"#{ident}"
            try:
                with acting_as(username):
                    obj = db.session.get(KObject, ident)
                    if obj is not None:
                        name = obj.name
                        r = read_metric(obj, shared, by, agg, usual) if obj.kind == "metric" else read_field(obj, shared, by, agg, usual)
                        r.seconds = round((dt.datetime.now() - t0).total_seconds(), 2)
                        out[i] = r
            except Exception as ex:  # pylint: disable=broad-except   (said with the metric)
                out[i] = Reading(system="metric", board="", board_title="", title=name, status="error", reason=_short(ex))
            finally:
                db.session.remove()

    threads = [threading.Thread(target=work, args=(i, *x), daemon=True, name=f"supagent-measure-{i}") for i, x in enumerate(items)]
    for t in threads:
        t.start()
    limit = dt.datetime.now() + dt.timedelta(seconds=seconds)
    for t in threads:
        t.join(max(0.0, (limit - dt.datetime.now()).total_seconds()))
    return [r or Reading(system="metric", board="", board_title="", title="", status="late",
                         reason=f"not read within {int(seconds)} seconds") for r in out]
