"""One metric (Prometheus, Mimir) or one index field (OpenSearch) read by its name: the code writes the query.

The LLM never writes PromQL or SQL: it gives a card's number, at most a label or a field to split by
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
import statistics
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterator

from superset import db

from supagent.light.reading import (HOSTS, ENOUGH, LINES, NAMELESS, WEEKS, Line, Reading, Shared, _apart, _fit, _legend, _level_line, _no_data, _who, first_point, keep_past, on_the_hour, past,
                                    _quoted, _same, _settle, _sort, _step, judge_peak, stands_out, usual_windows, whole_days)
from supagent.light import hosts
from supagent.light.asking import SAID, alone
from supagent.light.entities import PORT, _number
from supagent.light.reading import _ident as _series
from supagent.knowledge.words import norm
from supagent.light.same import matcher
from supagent.light.window import Window

log = logging.getLogger(__name__)

NUMBERS = {"long", "integer", "short", "byte", "double", "float", "half_float", "scaled_float", "unsigned_long", "bigint",
           "int"}
DATES = {"date", "date_nanos", "timestamp"}
SPLIT_FIRST = ("application", "app", "service", "service_name", "job", "component", "pool", "queue", "node", "host",
               "hostname", "instance", "server", "namespace", "pod", "device", "status", "code", "mountpoint")
MANY = 60                  # series of a metric past which it is split by one label rather than shown one by one
AGGS = ("avg", "sum", "max", "min", "count", "p95", "median", "distinct")


def how_of(agg: Any) -> tuple[str | None, list[list[Any]], list[list[Any]]]:
    """(the calculation, the conditions [[field, "=" or "!=", [values]]], the part counted of a share in %) of a measure: a word
    ("p95"), or what the form of a question to the data holds (0.15.0)."""
    if isinstance(agg, dict):
        return (None if agg.get("part") else agg.get("agg") or None), list(agg.get("only") or []), list(agg.get("part") or [])
    return agg or None, [], []


def form_of(agg: Any) -> dict[str, Any]:
    """(0.19.0) The same as a form, whatever a measure holds: a word ("p95"), nothing (read as its kind is), or the form itself."""
    return agg if isinstance(agg, dict) else {"agg": agg, "only": [], "part": []}


TIMES = {"@minute": 60, "@hour": 3600, "@day": 86400, "@week": 604800}      # (0.18.0) "per day": a line for each day, by its first moment
TEXT_RECORDS = 20_000                                         # (0.22.0) and when a text without an exact sub-field is what is split by or asked: OpenSearch cannot group it, osagg reads its records
FEW_RECORDS = 5000                                           # (0.19.1) records that a query may read one by one, when nothing else says it
ALL = 500                                                     # (0.18.0) values read to put two figures side by side


def told_of(only: list[list[Any]]) -> str:
    def some(v: list[str]) -> str:                            # (0.21.0) (the 40 servers of an application: the first ones, and how many)
        return " or ".join(v) if len(v) <= 6 else f"{', '.join(v[:3])} and {len(v) - 3} more"
    return " and ".join(f"{k} {'is not' if op == '!=' else op} {some(v)}" for k, op, v in only)      # ("ERROR_CATEGORY is set": 0.20.1)


def _matcher(k: str, op: str, values: list[str]) -> str:
    """A condition on a label, in PromQL."""
    if op == "is":
        return f'{k}{"!=" if values[0] == "set" else "="}""'
    if hosts.is_server(k):                                    # (0.21.0)
        return hosts.matcher(k, values, op)
    if len(values) == 1:
        return f'{k}{op}"{_quoted(values[0])}"'
    return f'{k}{"=~" if op == "=" else "!~"}"{_quoted("|".join(re.escape(v) for v in values))}"'


def _condition(k: str, op: str, values: list[str], word: bool = False) -> str:
    """A condition on a field, in SQL. (0.22.0) `word`: it is a word field, and "" there is no value: seen, 131 "errors" that were the records with ERROR_CATEGORY = ''."""
    if op == "is":                                            # (0.20.1)
        have = values[0] == "set"
        return f"({_ident(k)} IS NOT NULL AND {_ident(k)} <> '')" if have and word else f"({_ident(k)} IS NULL OR {_ident(k)} = '')" if word else f"{_ident(k)} IS {'NOT ' if have else ''}NULL"
    if op in (">", ">=", "<", "<="):                         # (0.17.0) on a number, its values are one
        return f"{_ident(k)} {op} {float(values[0]):.15g}"
    if hosts.is_server(k):                                    # (0.21.0) srv-3, SRV-3 and srv-3.example.com are one server, often inside one index
        return hosts.condition(_ident(k), values, op)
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
    base = re.sub(r"(?:_(?:avg|average|mean|median|max|min|p\d{2,3}|last|current|value))+$", "", re.sub(r"_(total|count|sum|bucket)$", "", name), flags=re.I)      # (0.21.0) db_query_duration_seconds_avg
    for end, said in (("milliseconds", "ms"), ("seconds", "s"), ("_ms", "ms"), ("bytes", "bytes"), ("ratio", "percentunit"),
                      ("percent", "percent"), ("_pct", "percent"), ("_hours", "h"), ("_days", "d"), ("_minutes", "m"), ("_secs", "s"), ("_sec", "s")):      # (0.19.0) FIRST_RESPONSE_HOURS too
        if base.lower().endswith(end):
            return said
    if (plain := re.sub(r"(?<=[A-Za-z]{2})_(?:l|i|d|f|long|int|integer|double|float)$", "", base)) != base and (got := unit_of(plain, None)):
        return got                                             # (0.22.0) MEMORY_USED_BYTES_l: the end is how OpenSearch keeps it
    m = re.search(r"_(EUR|USD|GBP|CHF|JPY|CAD|AUD|CNY|HKD|SGD|SEK|NOK|DKK|PLN|TND|MAD)$", base, re.I)
    return m.group(1).upper() if m else None


def _labels_of(obj: Any) -> dict[str, int]:
    """The metric's labels and how many values each has (0: not known)."""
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

    from supagent.common import now
    from supagent.models import Source
    from supagent.sources import _promagg_connection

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




def _alike(name: str, known: dict[str, int] | list[str]) -> str | None:
    """The label or field of this name; for a server, the one that names the servers here ("by server": node)."""
    real = _real(name, known)
    if real is None and name and hosts.is_server(str(name).strip()):
        real = next(iter(hosts.among(known)), None)
    if real is None and name:                                 # (0.19.0) "by app": the label application
        from supagent.light.entities import family_of

        family = family_of(str(name))
        real = next((x for x in known if family is not None and family_of(x) == family), None)
    if real is None and name:                                 # "par serveur", "par pays": the English word of it
        from supagent.light import finder

        real = next((x for w in finder.english(name) if (x := _alike(w, known))), None)
    return real


def field_of(ident: int, name: str, value: str) -> tuple[str, str] | None:
    """(0.19.0) (the label or field of this source that holds the thing, the thing as it is written there): SALES_REGION and EMEA of "emea", a region; an address with its port. None: it has none."""
    from supagent.light.same import Asked
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    if o is None or not name:
        return None
    index = o.parent if o.kind == "field" else o.name
    mine = list(_labels_of(o)) if o.kind == "metric" else [n for (n,) in db.session.query(KObject.name).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == index, KObject.gone_at.is_(None))]
    asked = Asked({name: value})
    real, written = asked.label(mine, name) if o.kind == "metric" else asked.field(mine, name, index)
    real = real or _splits(name, mine)
    return (real, written or value) if real else None


def splits_of(ident: int, most: int = 5) -> list[str]:
    """(0.19.0) What this source can be limited to or split by, as it is said: its fields or labels with a few learned values, applications and servers first, then what it is (a status, a type)."""
    from supagent.light.entities import describes, is_thing
    from supagent.light.reading import said_by
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    if o is None:
        return []
    rows = db.session.query(KObject.name, KObject.stats).filter(KObject.source_id == o.source_id, KObject.kind == ("label" if o.kind == "metric" else "field"), KObject.gone_at.is_(None),
                                                                KObject.parent == (o.parent if o.kind == "field" else o.name))
    few = sorted((not is_thing(n), not describes(n), len(v), n) for n, stats in rows
                 if 1 < len(v := (stats or {}).get("values") or []) and (len(v) <= 60 or is_thing(n)) and not {"id", "uuid", "key", "hash"} & set(re.findall(r"[a-z]+", n.lower())))
    return list(dict.fromkeys(said_by(n).lower() for *_x, n in few))[:most]


def _splits(name: str, known: dict[str, int] | list[str]) -> str | None:
    """The label or field to split by: "and by region?" is SALES_REGION, the only one with this word, as in a question that says all."""
    return _alike(name, known) or alone(name, known)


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
        if real is None and hosts.is_server(k):
            for x in hosts.among(labels)[:4]:
                hit = next((h for h in conn.client.label_values(x, [metric], a, b) if hosts.same(h, v)), None)
                if hit:
                    real, v = x, v if hosts.several(v) else hit
                    break
        if real:
            out[real] = v
        else:
            missing.append(k)
    return out, missing


def by_the_servers(word: str, names: list[str], names_of: Callable[[str], list[str]], only: list[list[Any]]) -> list[list[Any]] | None:
    """(0.19.1) "Failed runs in AMER", of a source without a region whose servers are srv-amer-003, srv-emea-041: their names say it. The condition to add ([]: the figure has it already).
    None: nothing here, or not every name of the servers is known."""
    word = norm(word)
    if not re.fullmatch(r"[a-z]{2,}", word):
        return None

    def says(name: Any) -> bool:
        return word in re.findall(r"[a-z]+", norm(str(name)))

    for name in names:
        if own := next((c for c in only if c[0] == name and c[1] == "=" and c[2]), None):
            if all(says(v) for v in own[2]):
                return []
        elif mine := [v for v in names_of(name) if says(v)]:
            return [[name, "=", mine]]
    return None


def _once(where: dict[str, str], only: list[list[Any]]) -> list[list[Any]]:
    """(0.21.0) The conditions without those that the thing named in the question says already: "SERVER = srv-3 and SERVER = SRV-3.CORP.EXAMPLE"."""
    def said(c: list[Any]) -> bool:
        v = where.get(c[0])
        return v is not None and c[1] == "=" and len(c[2]) == 1 and (hosts.same(str(c[2][0]), v) if hosts.is_server(c[0]) else str(c[2][0]).lower() == v.lower())
    return [c for c in only if not said(c)]


def servers_of(value: str, moment: dt.datetime, name: str = "") -> tuple[list[str], str]:
    """The servers of this thing by the map, for the person who asks. Never an error: the figure is then said to be of all."""
    from flask import g

    from supagent.light import entities as E

    try:
        name = name or getattr(getattr(g, "user", None), "username", "")
        return E.servers_of(value, name, moment) if name and E.ready_atlas() is not None else ([], "")
    except Exception as ex:  # pylint: disable=broad-except
        db.session.rollback()
        log.info("supagent: the servers of %s are not known: %s", value, ex)
        return [], ""


def _said(r: Reading, where: dict[str, str], missing: list[str], by: list[str], split: list[str]) -> None:
    """What was asked and cannot be done, in the figure's own title: a total is never taken for one server's figure."""
    from supagent.light.reading import _unfiltered

    if missing:
        r.title += f" (for all, not only {', '.join(where[k] for k in missing)}: it has no {', '.join(missing)})"
        r.note, r.unheld = _unfiltered(missing), [where[k] for k in missing]
    lost = [b for b in by if b] if by and not split else []
    if lost:
        r.unsplit, r.title = True, f"{r.title} (it has no {', '.join(lost)} to split by)"


@contextmanager
def on_source(obj: Any) -> Iterator[tuple[Any, Reading, tuple, dict[str, int], tuple]]:
    """(the connection, an empty reading, what is known of the metric, its labels, whose answers these are), as the current user; the connection is
    None when its database may not be queried (r.status "skipped")."""
    from superset.models.core import Database

    from supagent.models import Source
    from supagent.security import can_use_database
    from supagent.sources import _promagg_connection

    r = Reading(system="metric", board="", board_title="", title=obj.name)
    source = db.session.get(Source, obj.source_id)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        r.status, r.reason = "skipped", "you may not query its database"
        yield None, r, (), {}, ()
        return
    r.board_title = database.database_name
    labels = _labels_of(obj)
    known = (obj.name, str(obj.metric_type or "unknown"), obj.unit, (obj.stats or {}).get("series"))
    conn = _promagg_connection(database)
    db.session.commit()
    try:
        yield conn, r, known, labels, (database.id, _who(database))
    finally:
        conn.close()


def read_metric(obj: Any, shared: Shared, by: list[str] | None = None, agg: str | None = None, usual: bool = True) -> Reading:
    """A metric of the dictionary over the window, on the database it was learned from, as the current user."""
    with on_source(obj) as (conn, r, known, labels, whose):
        return _metric(conn, r, known, labels, shared, by, agg, usual, whose) if conn is not None else r


@dataclass
class OnMetric:
    """(0.19.0) The PromQL of a figure: what _metric and the operations of light.ops start from."""
    expr: str = ""
    total: bool = False                                      # one number for the period (an increase); else a level at each moment
    events: bool = False                                     # a number of things that happened: whole numbers
    wide: bool = False
    where: dict[str, str] = field(default_factory=dict)
    split: list[str] = field(default_factory=list)
    only: list[list[Any]] = field(default_factory=list)
    timed: int = 0
    agg: str | None = None
    figure: dict[str, Any] | None = None
    share: bool = False
    now: str = ""                                            # the same at one moment, when `expr` is over the period: who is down now
    most: str = ""                                           # "max" or "min": each one at its highest or its lowest moment, not on average ("above 90% yesterday")
    there: str = ""                                          # how many series there are, whatever their status: none failed is 0, none at all is no answer

    def filled(self, seconds: int, step: int) -> str:
        each = max(300, seconds // (96 if self.most else 24))      # (a peak is looked for every quarter of an hour of a day, each rate over that quarter: none is missed between two)
        return self.expr.replace("__WINDOW__", f"{seconds}s").replace("__EACH__", f"{each}s").replace("__STEP__", f"{(each if self.most else 300) if self.wide else max(600, 2 * step)}s")      # (0.21.0) (two readings at least, also of an exporter that is read every five minutes)


def on_metric(conn: Any, r: Reading, known: tuple[str, str, str | None, int | None], labels: dict[str, int], shared: Shared, by: list[str] | None, agg: Any) -> OnMetric:
    """The query of a metric for what is asked: r gets its title and its unit."""
    name, kind, own_unit, series = known
    r.lowest = isinstance(agg, dict) and bool(agg.get("lowest"))
    figure = agg if isinstance(agg, dict) and agg.get("resource") else None      # (0.16.1) CPU, memory, disk...: its own formula
    among = (agg.get("among") or {}) if isinstance(agg, dict) else {}
    usage = agg if isinstance(agg, dict) and agg.get("agg") == "usage" else None
    most = str(agg.get("most") or "") if isinstance(agg, dict) else ""
    together = isinstance(agg, dict) and bool(agg.get("whole"))      # (0.19.0) one number of all its series, beside other figures: never the one of its first pool
    agg, only, share = how_of(agg)
    w = shared.window
    a, b = conn.zone.utc_ms(w.start), conn.zone.utc_ms(w.end)
    if not labels:                                            # no dashboard shows it: its name was learned, not its labels
        labels = {x: 0 for x in conn.client.label_names([name], a, b) if x != "__name__"}
    where, missing = _found(conn, name, labels, shared, a, b) if labels else (dict(shared.where), [])     # (no data: said below)
    for k in [k for k in missing if not hosts.is_server(k)]:
        if (more := by_the_servers(shared.where[k], hosts.among(labels)[:3], lambda x: conn.client.label_values(x, [name], a, b), only)) is not None:
            only, missing, r.in_names = only + more, [x for x in missing if x != k], [*r.in_names, shared.where[k]]
        elif own := next(iter(hosts.among(labels)), ""):
            some, read_in = shared.once(("servers of", shared.where[k]), lambda k=k: servers_of(shared.where[k], w.end))      # (0.21.0) this source knows servers, no application: those that the map gives to it
            r.servers = some
            if some:
                only, missing, r.on_its = only + [[own, "=", [hosts.parts(x)[0] if not hosts.twins(hosts.parts(x)[0]) else x for x in some]]], [x for x in missing if x != k], [*r.on_its, (shared.where[k], len(some), read_in)]
    only = _once(where, only)
    timed = next((TIMES[c] for c in by or [] if c in TIMES), 0)
    by = [c for c in by or [] if c not in TIMES] if timed else by
    split = [x for x in (_splits(c, labels) for c in by or []) if x and x != "le"]
    few, own_split = _among(among, lambda a, k: a.label(labels, k))
    split = own_split or split
    if not split and not by and not timed and not where and not only and not share and not together and figure is None and (series or 0) > 12:
        split = _split({k: v for k, v in labels.items() if k not in where}, series)
    if figure is not None and not split and not by and not where and not timed and not figure.get("whole"):      # nobody is named: each server
        split = hosts.among(labels)[:1] or _split(labels, series)
        from supagent.light import resources

        split += resources.part_of(figure, labels, split)
    parts = [matcher(k, v, v) for k, v in where.items()] + [f'{k}=~"({_quoted("|".join(re.escape(PORT.sub("", v)) for v in vs))})(:[0-9]+)?"' if any(PORT.search(v) for v in vs) and not hosts.is_server(k)
                                                            else _matcher(k, "=", vs) for k, vs in few]
    cond = [_matcher(k, op, v) for k, op, v in only]
    match, counted = ("{" + ", ".join(x) + "}" if x else "" for x in (parts + cond, parts + cond + [_matcher(*c) for c in share]))
    unit = unit_of(name, own_unit, kind)
    counter = kind == "counter" or name.endswith("_total") and kind != "gauge" or (kind in ("histogram", "summary") and
                                                               name.endswith(("_count", "_sum")))
    per = f" by ({', '.join(split)})" if split else ""
    total = wide = events = False
    now = ""
    if figure is not None:
        from supagent.light import resources

        conditions = parts + cond
        expr, unit, split = resources.written(figure, conditions, split, bool(where) and not timed)      # (one line per day is of the server: its fullest disk at each moment)
        way = resources.RESOURCES[figure["resource"]].ways[int(figure["way"])]
        total = events = way.total
        r.title = str(figure.get("title") or figure["resource"]) + (f", the {'least free' if figure.get('free') else 'highest'} {way.each}" if timed and where and way.each and way.expr.startswith("max$per") else "")
        wide = not total and bool(split) and split[0] not in where and not few and not timed and (labels.get(split[0]) or MANY + 1) > MANY
        now = expr if wide and figure.get("limit") and str(figure["limit"][2]) == "@down" else ""
        if wide:                                              # each of many servers: one figure of each, never its whole curve
            expr, total = f"{most or 'avg'}_over_time(({expr})[__WINDOW__:__EACH__])", True
    elif usage is not None:                                     # (0.19.0) the used part of a capacity, at each moment: its last value and its peak are true ones
        both = [x for x in split if not usage.get("labels") or x in usage["labels"]]
        per = f" by ({', '.join(both)})" if both else ""
        base = "{" + ", ".join(parts + [c for c, (k, *_x) in zip(cond, only) if not usage.get("labels") or k in usage["labels"]]) + "}"
        expr, unit = f"100 * sum{per} ({name}{match}) / sum{per} ({usage['of']}{'' if base == '{}' else base})", "percent"
        r.title, split = str(usage.get("title") or f"{name} / {usage['of']}"), both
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
        if name.endswith("cpu_seconds_total") and "mode" in labels and "mode" not in where and "mode" not in split and all(k != "mode" or op == "!=" for k, op, _v in only):
            idle = "{" + ", ".join(parts + [c for c, (k, *_x) in zip(cond, only) if k != "mode"] + ['mode="idle"']) + "}"
            expr, unit = f"1 - avg{per} (rate({name}{idle}[__STEP__]))", "percentunit"
            r.title, only = f"{name}, CPU busy", [c for c in only if c[0] != "mode"]
    elif counter:
        expr, total = f"sum{per} (increase({name}{match}[__WINDOW__]))", True
        r.title = f"{name}, total over the period"
        events = not unit and not name.endswith("_sum")
    else:
        how = agg if agg in ("avg", "sum", "max", "min") else "avg"
        expr = f"{how}{per} ({name}{match})" if split or (not where and (series or MANY + 1) > 12) or agg or timed else f"{name}{match}"
        r.title = name + (f", {how}" if expr.startswith(how) else "")
    unit = unit or None
    r.unit, r.level, r.adds = unit, not total or wide, total and not share and not wide and not (name.endswith("_bucket") and agg == "avg")
    most = r.most = most if r.level else ""
    if only:
        r.title += " where " + told_of(only)
    if split:
        r.title, r.by = r.title + f" by {', '.join(split)}", split[0]
    if split and where:                                       # (0.16.1) "free space on srv-1", by mountpoint: of whom is said too
        r.title += f", {', '.join(where.values())}"
    elif where:
        r.of = " and ".join(f"{k} = {v}" for k, v in where.items())
    r.limits = [[k, "=", [v]] for k, v in where.items()] + [list(c) for c in only]
    _said(r, shared.where, missing, [c for c in by or [] if c != "le"], split)
    if split and figure is not None and (thing := resources.RESOURCES[figure["resource"]].thing or (split[0] if len(split) > 1 else "")):
        r.by = ", ".join([thing, *split[1:]])
    return OnMetric(expr, total, events, wide, where, split, only, timed, agg, figure, bool(share), now, most, f"count({name}{{{', '.join(parts)}}})")


def _metric(conn: Any, r: Reading, known: tuple[str, str, str | None, int | None], labels: dict[str, int], shared: Shared,
            by: list[str] | None, agg: Any, usual: bool, whose: tuple = ()) -> Reading:
    m, w = on_metric(conn, r, known, labels, shared, by, agg), shared.window
    expr, total, events, wide, where, split, only, agg, figure = m.expr, m.total, m.events, m.wide, m.where, m.split, m.only, m.agg, m.figure
    if m.timed:
        r.window = w
        return _by_time(conn, r, expr, total, m.timed, w, events, m.most)
    step = _step(w)

    def filled(win: Window) -> str:
        return m.filled(win.seconds, step)

    def ask(win: Window) -> list[tuple[dict[str, str], list[tuple[float, float]]]]:
        a, b = conn.zone.utc_ms(win.start if total else first_point(win, step)), conn.zone.utc_ms(win.end)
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
        own = {k: v for k, v in lab.items() if (k not in where or hosts.several(where[k])) and not (k == "instance" and {"node", "host", "pod"} & set(lab))}
        out = ", ".join(where.values()) if alone and where and not any(hosts.several(v) for v in where.values()) else _legend(own, None, alone) or ("total" if total else "all")
        if figure is not None and len(own) > 1 and not (alone and where):      # "srv-a, USERS": the server, then its part
            out = ", ".join(PORT.sub("", own[k]) for k in dict.fromkeys([*split, *own]) if k in own)
        return PORT.sub("", out) if figure is not None else out      # (a server's CPU is not its exporter's port's)

    r.query = filled(w)
    found = ask(w)
    if not found:
        r.title += f", {', '.join(where.values())}" if where and not split else ""
        if total and (where or only) and not figure and conn.client.query(m.there, conn.zone.utc_ms(w.end)):      # (0.19.0) no failed one: 0, no silence
            r.every, r.window, r.zero = ({} if split else {"": 0.0}), w, True
            r.lines = [] if split else [Line(name="total", value=0.0)]
            return r
        return _no_data(r, None, lambda k: bool(ask(w.before(k)))) if not where and not only else _none(r, where, only)
    lines: dict[tuple, Line] = {}
    for lab, pts in found:
        name_ = named(lab, len(found) == 1)
        lines[_series(0, lab)] = Line(name=name_, value=round(pts[-1][1], 6)) if total else _level_line(name_, pts)
    if not total and len(found) <= 3:                         # (0.19.0) what it did over the period, for the picture beside the answer
        zero = conn.zone.utc_ms(w.start) / 1000
        r.trend = {x.name: [[f"{w.start + dt.timedelta(seconds=t - zero):%Y-%m-%dT%H:%M}", round(v, 6)] for t, v in pts] for x, (_lab, pts) in zip(lines.values(), found)}
    if m.now and w.end >= shared.now - dt.timedelta(minutes=10):      # (0.19.0) who is down at this moment, beside who was
        here = {_series(0, {k: v for k, v in s.labels.items() if k != "__name__"}): s.points[-1][1] for s in conn.client.query(m.now, conn.zone.utc_ms(w.end)) if s.points}
        for key, x in lines.items():
            x.last = here.get(key)
    if figure is not None and figure.get("health"):
        from supagent.light.resources import crossed

        for x in lines.values():
            x.color, x.step = crossed(figure["resource"], x.last)
    names = {k: x.name for k, x in lines.items()}
    level = {"max": lambda pts: max(v for _t, v in pts), "min": lambda pts: min(v for _t, v in pts)}.get(m.most) or (lambda pts: sum(v for _t, v in pts) / len(pts))
    if m.most and not total:
        for x, (_lab, pts) in zip(lines.values(), found):
            x.value, x.peak = level(pts), None                # (its highest moment is the figure: no second one beside it)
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
                seen.append((_same(names, {k: (n, pts[-1][1] if total else level(pts)) for k, n, pts in said}),
                             _same(names, {k: (n, max(v for _t, v in pts)) for k, n, pts in said})))

    if usual:
        _so_far(r, lines)
        read_all([on_the_hour(w.before(k), w) for k in range(1, WEEKS + 1)])
        if len(seen) < ENOUGH:                                # its server keeps less than three weeks: the days before
            weeks, seen = seen, []
            read_all([on_the_hour(x, w) for x in w.days_before()])
            if len(seen) >= ENOUGH:
                r.against = "days"
            else:
                seen = weeks
    _settle(r, lines, [v for v, _p in seen], lambda _k: total and not m.share and not wide)
    if not total and len(seen) >= ENOUGH and any(stands_out(x) for x in lines.values()):
        for key, line in lines.items():
            if stands_out(line):
                judge_peak(line, [p[key] for _v, p in seen[:3] if key in p])
        _sort(r, list(lines.values()))
    return r


_HERE = threading.local()                                     # (0.22.0) .keep: what is told of a figure as soon as its own period is read (read_each)


def _so_far(r: Reading, lines: dict[Any, Line], split: list[str] = (), count: bool = False, full: bool = True) -> None:
    """(0.22.0) The figure of the period, before the weeks that it is compared with are read: what is said when their queries take too long. Seen: "its server did not answer in time" of a
    count that had been read in a second."""
    keep = getattr(_HERE, "keep", None)
    if keep is None or not lines:
        return
    got = replace(r, lines=[], every=dict(r.every), partial=True)
    _settle(got, {k: replace(x) for k, x in lines.items()}, [], lambda _k: count, [], full)
    keep(_named_apart(got, split, count))


def _named_apart(r: Reading, split: list[str], count: bool) -> Reading:
    """The records without a name (no value, or "") are said under the table, never ranked among the names."""
    if len(split) == 1 and len(r.lines) > 1:                 # (0.19.0) "None is first for failed jobs": the records without a server are no server
        blank = [x for x in r.lines if x.name in NAMELESS]
        r.nameless = blank[0] if blank else None
        if len(blank) > 1 and count:                           # (0.22.0) (no value, and "": both are records without a name)
            r.nameless = Line(name="None", value=sum(x.value or 0 for x in blank), usual=sum(x.usual or 0 for x in blank) if any(x.usual is not None for x in blank) else None)
        r.lines = [x for x in r.lines if x not in blank]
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


def _by_time(conn: Any, r: Reading, expr: str, total: bool, seconds: int, w: Window, events: bool = False, most: str = "") -> Reading:
    """(0.18.0) A metric per hour, day or week, each read at its end: a counter's increase in it, a level's average over it. (0.19.0) The whole ones
    with one query; the first and the last, when the period cuts them, with one each."""
    lines: dict[str, Line] = {}
    starts = _starts(w, seconds)
    ends = [min(a + dt.timedelta(seconds=seconds), w.end) for a in starts]

    def written(span: int) -> str:
        inner = expr.replace("__WINDOW__", f"{span}s").replace("__EACH__", f"{max(300, span // 24)}s").replace("__STEP__", "300s")
        return inner if total else f"{most or 'avg'}_over_time(({inner})[{span}s:{max(60, span // 48)}s])"

    def put(at: dt.datetime, v: float) -> None:
        lines[moment(at, seconds)] = Line(name=moment(at, seconds), value=round(_event(v) if events else v, 6))
    whole = [(a, b) for a, b in zip(starts, ends) if a >= w.start and (b - a).total_seconds() == seconds]
    r.query = written(seconds)
    zone = {round(conn.zone.utc_ms(b) / 1000): a for a, b in whole}
    if len(whole) > 2 and len({(y - x) for x, y in zip(list(zone), list(zone)[1:])}) == 1:      # (not across a change of the clocks)
        for s in conn.client.query_range(written(seconds), conn.zone.utc_ms(whole[0][1]), conn.zone.utc_ms(whole[-1][1]), seconds * 1000):
            for t, v in s.points:
                if v is not None and not math.isnan(v) and (at := zone.get(round(t / 1000))) is not None:
                    put(at, float(v))
    else:
        whole = []
    for a, b in zip(starts, ends):
        span = int((b - max(a, w.start)).total_seconds())
        if span < 60 or (a, b) in whole:
            continue
        got = conn.client.query(written(span), conn.zone.utc_ms(b))
        value = next((float(v) for s in got for _t, v in s.points if v is not None and not math.isnan(v)), None)
        if value is not None:
            put(a, value)
    if not lines:
        r.status, r.reason = "empty", "no data in this period"
        return r
    lines = dict(sorted(lines.items()))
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


def _last_known(head: Any, w: Window) -> str:
    """The day of the last record of an index that had stopped before this period."""
    from supagent.light.asking import ended

    last = ended(head.stats if head is not None else None, w.start)
    return f"{last:%d/%m/%Y}" if last else ""


def _none(r: Reading, where: dict[str, str], only: list[list[Any]] = ()) -> Reading:
    r.status = "empty"
    r.reason = "no data in this period for " + ", ".join([f"{k} = {v}" for k, v in where.items()] + ([told_of(only)] if only else []))
    return r


def _ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _text(v: Any) -> str:
    return "'" + str(v).replace("'", "''") + "'"


@dataclass
class OnIndex:
    """(0.19.0) Where a figure of an index is read, and of which records: what read_field and the operations of light.ops start from."""
    r: Reading
    agg: str | None = None
    only: list[list[Any]] = field(default_factory=list)
    share: list[list[Any]] = field(default_factory=list)
    database: Any = None
    index: str = ""
    time_field: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    where: dict[str, str] = field(default_factory=dict)      # the things asked, under the fields that hold them here
    missing: list[str] = field(default_factory=list)          # those this index has no field for
    split: list[str] = field(default_factory=list)
    timed: str = ""
    loose: frozenset[str] = frozenset()                        # (0.22.0) the texts without an exact sub-field (keyword)
    ways: frozenset[str] = frozenset()                         # (0.21.0) the fields that write one server in several ways

    @property
    def cond(self) -> str:
        """The conditions, after those on the time."""
        return "".join(f" AND {_condition(k, '=', [v])}" for k, v in self.where.items()) + "".join(f" AND {self.is_(c)}" for c in self.only)

    def is_(self, c: list[Any]) -> str:
        """This condition, in SQL, for the type that its field has here."""
        from supagent.light.asking import kind_of

        t = str(self.fields.get(c[0]) or "").lower()
        return _condition(*c, word=c[1] == "is" and t not in ("", "boolean", "ip", "text") and kind_of(t) == "word")      # ("" has no word: a text without any is not there)

    def by_records(self, w: Window) -> tuple[str, int]:
        """(the text that OpenSearch cannot group or compare, among what is asked; how many records are to be read for it). ("", 0): none is asked."""
        asked = [f for f in dict.fromkeys([*self.split, *self.where, *(c[0] for c in [*self.only, *self.share] if c[1] != "is")]) if f in self.loose]
        if not asked:
            return "", 0
        rest = replace(self, only=[c for c in self.only if c[0] not in self.loose], where={k: v for k, v in self.where.items() if k not in self.loose})
        return asked[0], _like_these(rest, w)

    def col(self, name: str) -> str:
        """The SQL of a field to split by: one line for each server, however it is written."""
        return hosts.one_name(_ident(name)) if name in self.ways else _ident(name)

    def during(self, w: Window) -> str:
        t = _ident(self.time_field)
        return f"{t} >= '{w.start:%Y-%m-%d %H:%M:%S}' AND {t} < '{w.end:%Y-%m-%d %H:%M:%S}'"

    def said(self) -> list[str]:
        return [f"{k} = {v}" for k, v in self.where.items()] + ([told_of(self.only)] if self.only else [])


def on_index(obj: Any, shared: Shared, by: list[str] | None = None, agg: Any = None, undated: bool = False) -> OnIndex:
    """The records a figure is about, as the current user may read them; r.status "skipped" when they cannot be read. `undated`: also those that have no date."""
    from superset.models.core import Database

    from supagent.models import KObject, Source
    from supagent.security import can_use_database
    from supagent.sources import _run

    lowest = isinstance(agg, dict) and bool(agg.get("lowest"))
    among = (agg.get("among") or {}) if isinstance(agg, dict) else {}
    obj_how, agg_of = form_of(agg), agg
    agg, only, share = how_of(agg)
    index = obj.name if obj.kind == "index" else obj.parent
    r = Reading(system="field", board="", board_title="", title=index if obj.kind == "index" else f"{index}.{obj.name}")
    x = OnIndex(r, agg, only, share, index=index)
    source = db.session.get(Source, obj.source_id)
    database = x.database = db.session.get(Database, source.database_id) if source is not None else None
    r.lowest = lowest
    if database is None or not can_use_database(database):
        r.status, r.reason = "skipped", "you may not query its database"
        return x
    r.board_title = database.database_name
    head = db.session.query(KObject).filter_by(source_id=obj.source_id, kind="index", name=index).first()
    r.ended = _last_known(head, shared.window)
    known = db.session.query(KObject.name, KObject.data_type, KObject.stats["text"].as_string()).filter(
        KObject.source_id == obj.source_id, KObject.kind == "field", KObject.parent == index, KObject.gone_at.is_(None)).all()
    fields = x.fields = {n: t for n, t, _text in known}
    x.loose = frozenset(n for n, _t, text in known if text)
    x.time_field = ((head.stats or {}).get("time_field") if head is not None else None) or next((n for n, t in fields.items() if t in ("date", "date_nanos", "timestamp")), "")
    if isinstance(own := obj_how.get("dated_by"), str) and own in fields:      # (0.22.0) "closed this week": the week in which they were closed
        x.time_field = own
    elif obj.kind == "field" and str(obj.data_type or "").lower() in DATES and not (isinstance(agg_of, dict) and agg_of.get("between")):
        x.time_field = obj.name                                # (0.22.0) (the figure of a date, closed_on: how many are dated by it in this period; a line for each moment says nothing)
    r.undated, r.dated = not x.time_field, x.time_field if x.time_field.lower() not in ("@timestamp", "timestamp") else ""
    if r.undated and (not undated or any(c in TIMES for c in by or [])):
        r.status, r.reason = "skipped", "this index has no time field: no period to read"
        return x
    t = _ident(x.time_field)

    def holds(name: str, v: str) -> bool:
        """This field held the value in the weeks that are read: HOST may be the server, or where the job was sent from."""
        a, b = shared.window.before(WEEKS).start, shared.window.end
        _c, rows, _cut = _run(database, f"SELECT COUNT(*) AS v FROM {_ident(index)} WHERE {t} >= '{a:%Y-%m-%d %H:%M:%S}' AND {t} < "
                                        f"'{b:%Y-%m-%d %H:%M:%S}' AND {_condition(name, '=', [v])}", 1, extract=False)
        return bool(rows and rows[0][0])

    asked = shared.asked()
    for k, v in shared.where.items():
        real, written = asked.field(fields, k, index)
        if real and written:
            x.where[real] = written
            continue
        real = _real(k, fields)
        if real is None and hosts.is_server(k):               # a server known as node: under the field that names it here
            real = next((f for f in hosts.among(fields)[:3] if holds(f, v)), None)
        if real is None and (only_one := _splits(k, list(fields))) is not None:      # (0.19.0) "only in emea": SALES_REGION, as "by region" is, when it holds the value
            real, v = next(((only_one, x) for x in dict.fromkeys((v, v.upper(), v.lower(), v.capitalize())) if holds(only_one, x)), (None, v))
        if real:
            x.where[real] = v
        else:
            x.missing.append(k)

    def names_of(name: str) -> list[str]:
        stats = db.session.query(KObject.stats).filter_by(source_id=obj.source_id, kind="field", parent=index, name=name, gone_at=None).scalar() or {}
        return [str(v) for v in stats.get("values") or []] if _number(stats.get("cardinality")) <= len(stats.get("values") or []) else []

    for k in [k for k in x.missing if not hosts.is_server(k)]:
        if (more := by_the_servers(shared.where[k], hosts.among(fields)[:3], names_of, only)) is not None:
            only, x.missing, r.in_names = only + more, [m for m in x.missing if m != k], [*r.in_names, shared.where[k]]
    x.timed = next((c for c in by or [] if c in TIMES), "")
    x.split = [f for f in (_splits(b, [n for n, t in fields.items() if str(t or "").lower() not in {*NUMBERS, "date", "date_nanos", "timestamp"}] if b not in fields else fields) for b in by or [] if b not in TIMES) if f]
    few, own_split = _among(among, lambda a, k: a.field(fields, k, index))
    x.split, x.only = own_split or x.split, _once(x.where, only) + [[k, "=", vs] for k, vs in few]
    r.limits = [[k, "=", [v]] for k, v in x.where.items()] + x.only
    x.ways = frozenset(f for f in [*x.split, *([obj.name] if agg == "distinct" and obj.kind == "field" else [])] if hosts.is_server(f) and _many_ways(obj.source_id, index, f))
    return x


def _many_ways(source: int, index: str, name: str) -> bool:
    """Whether this field of an index writes one server in several ways, or may (its list was cut)."""
    from supagent.models import KObject

    stats = db.session.query(KObject.stats).filter_by(source_id=source, kind="field", parent=index, name=name, gone_at=None).scalar() or {}
    values = [str(v) for v in stats.get("values") or []]
    return hosts.written_in_ways(values) and not any(hosts.twins(hosts.parts(v)[0]) for v in values)


def read_field(obj: Any, shared: Shared, by: list[str] | None = None, agg: str | None = None, usual: bool = True) -> Reading:
    """A field of an index (or an index: its documents) over the window, as the current user: one SQL per period."""
    from supagent.sources import _run

    from supagent.light.kpis import moves, passing

    leaves = bool(passing(agg)) or moves(agg, shared.where)
    usual = usual and not leaves
    planned, lowest = isinstance(agg, dict), isinstance(agg, dict) and bool(agg.get("lowest"))
    agg_ = agg if planned else {}                            # ("sure": a count written by the program: nothing to ask before)
    everything = planned and bool(agg.get("all"))
    most = max(ALL, int(agg["all"])) if everything else ALL
    x = on_index(obj, shared, by, agg, undated=True)
    r = x.r
    r.leaves = leaves
    if r.status == "skipped":
        return r
    agg, only, share, database, index, where, split, timed = x.agg, x.only, x.share, x.database, x.index, x.where, x.split, x.timed
    t, by = _ident(x.time_field), [c for c in by or [] if c not in TIMES] if timed else by
    number = obj.kind == "field" and str(obj.data_type or "").lower() in NUMBERS
    how = agg if agg in AGGS else None
    f = _ident(obj.name)
    pair = [c for c in agg_.get("between") or [] if c in x.fields]
    if len(pair) == 2:                                       # (0.19.1) the time between two dates of a record: from OPENED_TIME to RESOLVED_TIME
        how = how if how in ("avg", "max", "min", "median", "p95") else "avg"
        each = f"DATE_DIFF('second', {_ident(pair[0])}, {_ident(pair[1])})"
        measure = f"QUANTILE_CONT({each}, {0.95 if how == 'p95' else 0.5})" if how in ("p95", "median") else f"{how.upper()}({each})"
        what, count = f"{dict(SAID, p95='95th percentile', median='median').get(how, how)} time from {pair[0]} to {pair[1]}", False
    elif share:
        measure, what, count = f"100.0 * COUNT(*) FILTER (WHERE {' AND '.join(x.is_(c) for c in share)}) / COUNT(*)", f"share of {told_of(share)}", False
    elif obj.kind == "field" and str(obj.data_type or "").lower() in DATES and how != "distinct":
        measure, what, count = "COUNT(*)", "documents", True   # (0.22.0) (dated by it: see on_index)
    elif obj.kind == "field" and not number and how != "distinct":
        split = [obj.name] if obj.name not in where else split      # the documents per value of a word
        measure, what, count = "COUNT(*)", "documents", True
    elif obj.kind == "index" or how == "count":
        measure, what, count = "COUNT(*)", "documents", True
    elif how == "distinct":
        measure, what, count = f"COUNT(DISTINCT {x.col(obj.name)})", f"distinct {obj.name}", False
    elif how in ("p95", "median"):
        measure, what, count = f"QUANTILE_CONT({f}, {0.95 if how == 'p95' else 0.5})", f"{'95th percentile' if how == 'p95' else 'median'} of {obj.name}", False
    else:
        how = how or "avg"
        measure, what, count = f"{how.upper()}({f})", f"{SAID[how]} of {obj.name}", how == "sum"
    said = x.said()
    r.title = f"{what} in {index}" + (f" where {' and '.join(said)}" if said else "") + (
        f" per {timed[1:]}" if timed else f" by {', '.join(split)}" if split else "")
    r.by = split[0] if split and not timed else ""
    _said(r, shared.where, x.missing, by or [], split)
    r.unit = "s" if len(pair) == 2 else "percent" if share else unit_of(obj.name, obj.unit) if number and how not in ("count", "distinct") else None      # (0.19.0) of a sum too: "614,831 EUR", "6.9 h"
    r.adds = count or how == "distinct"
    r.in_all = count and bool(split) and bool(agg_.get("unasked"))
    cols = f"DATE_TRUNC('{timed[1:]}', {t})" if timed else ", ".join(x.col(c) for c in split)

    def sql(win: Window) -> str:
        kept = x.cond[5:] if r.undated else x.during(win) + x.cond
        return (f"SELECT {cols + ', ' if cols else ''}{measure} AS v FROM {_ident(index)}{' WHERE ' + kept if kept else ''}" + (" GROUP BY 1 ORDER BY 1" if timed else f" GROUP BY {cols} ORDER BY v {'ASC' if lowest else 'DESC'}" if cols else ""))

    whole: dict[dt.datetime, bool] = {}                      # a period -> all its names were read

    def ask(win: Window) -> dict[tuple, float]:
        from supagent.light.reading import _moment

        _c, rows, over = _run(database, sql(win), most if everything or timed else 4 * LINES, extract=False)
        whole[win.start] = not over
        if timed:
            return {(moment(_moment(row[0]), TIMES[timed]),): float(row[1]) for row in rows if row[0] is not None and row[1] is not None}
        return {tuple(str(x) for x in row[:-1]) or (what,): float(row[-1]) for row in rows if row[-1] is not None}

    if r.undated:                                             # (0.19.1) "how many applications are there?": the list as it is now
        r.query = sql(shared.window)
        got = ask(shared.window)
        r.every, r.full = {", ".join(k): v for k, v in got.items()} if split else {"": v for v in [*got.values(), 0.0][:1]}, whole[shared.window.start]
        _settle(r, {k: Line(name=", ".join(k), value=v) for k, v in got.items()}, [], lambda _k: count, [], r.full)
        if not r.lines:
            r.status, r.reason = "empty", "nothing in it"
        return r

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
    if planned and not agg_.get("sure"):                     # (0.15.0) osagg says how it would do it before it does it
        from supagent.light.asking import Refused, explained

        try:
            plan = explained(database, r.query)
        except Refused:
            loose, many = x.by_records(w)
            if loose:                                         # (0.22.0) "notices by severity", a text without keyword: read when there are few; else why not, and what to do
                if many > TEXT_RECORDS:
                    raise Refused(f"{loose} is a text without an exact sub-field (keyword): {many:,} records would be read one by one. Ask a shorter period") from None
                usual = usual and many <= FEW_RECORDS
            elif len(pair) != 2 or _run(database, f"SELECT COUNT(*) AS n FROM {_ident(index)} WHERE {x.during(w)}{x.cond}", 1, extract=False)[1][0][0] > FEW_RECORDS:
                raise                                        # (0.19.1) (the time between two dates of some hundred tickets: they are read, there are few)
            plan = ""
        except Exception as ex:  # pylint: disable=broad-except   (an osagg that explains nothing: the query runs, with the same checks)
            db.session.rollback()
            log.info("supagent: a query was not explained: %s", str(ex)[:200])
            plan = ""
        r.query = f"-- {plan}\n{r.query}" if plan else r.query
    now = {k: v for k, v in ask(w).items()}
    r.every, r.full = {", ".join(k): v for k, v in now.items()} if split or timed else {"": v for v in [*now.values(), *([0.0] if count and not now else [])][:1]}, whole[w.start]
    befores, all_there = [], []
    if usual:
        _so_far(r, {k: Line(name=", ".join(k), value=v) for k, v in now.items()}, split, count, whole[w.start])
    for win in usual_windows(r, w, first) if usual else ():
        got = ask(win)
        if got:
            befores.append(got)
            all_there.append(whole[win.start])
    if not now and planned and only and measure != "COUNT(*)" and (blank := _like_these(x, w)):      # (0.19.1) the time to resolve the open tickets: there are 63, none has an end
        r.blank, r.every, r.status, r.reason = blank, {}, "quiet", f"{blank} records, none has this value yet"
        return r
    if not now or (count and not split and not timed and not now.get((what,))):
        if planned and count and (any(sum(b.values()) for b in befores) or only and (agg_.get("sure") or _has_some(x, w))):      # (0.15.0) the index has records, none like this: that is 0, against its usual
            now, r.zero = {} if split else {(what,): 0.0}, True
            r.near = _nearest(x, w) if not agg_.get("sure") else None
            if split and not any(sum(b.values()) for b in befores):
                r.every, r.status = {}, "quiet"
                return r
        elif planned and only and _has_some(x, w):             # (0.19.1) "the books above 90 %": 203 records, the highest 89.6 %: none of them, no missing data
            r.zero, r.near, r.every, r.status, r.reason = True, _nearest(x, w), {}, "quiet", "none of the records of this period"
            return r
        elif where or only:
            return _none(r, where, only)
    _settle(r, {k: Line(name=", ".join(k), value=v) for k, v in now.items()}, befores, lambda _k: count, all_there, whole[w.start])
    _named_apart(r, split, count)
    if not r.lines:
        r.status, r.reason = ("quiet", "none of the records of this period") if r.zero else ("empty", "nothing in this period")
    return r


def _like_these(x: OnIndex, w: Window) -> int:
    """How many records of the period are what is asked, whether they have the value to read or not: the open tickets have no end."""
    from supagent.sources import _run

    _c, rows, _cut = _run(x.database, f"SELECT COUNT(*) AS v FROM {_ident(x.index)} WHERE {x.during(w)}{x.cond}", 1, extract=False)
    return int(rows[0][0] or 0) if rows else 0


def _has_some(x: OnIndex, w: Window) -> bool:
    """The index has records of the things asked in these dates, whatever the conditions of the figure."""
    from supagent.sources import _run

    own = "".join(f" AND {_ident(k)} = {_text(v)}" for k, v in x.where.items())
    _c, rows, _cut = _run(x.database, f"SELECT COUNT(*) AS v FROM {_ident(x.index)} WHERE {x.during(w)}{own}", 1, extract=False)
    return bool(rows and rows[0][0])


def _nearest(x: OnIndex, w: Window) -> tuple[str, float] | None:
    """(0.19.0) None is above 100,000: (the field, the highest there is), so that "none" is no doubt."""
    from supagent.sources import _run

    limit = next((c for c in x.only if c[1] in (">", ">=", "<", "<=")), None)
    if limit is None:
        return None
    others = "".join(f" AND {x.is_(c)}" for c in x.only if c is not limit) + "".join(f" AND {_condition(k, '=', [v])}" for k, v in x.where.items())
    _c, rows, _cut = _run(x.database, f"SELECT {'MAX' if limit[1][0] == '>' else 'MIN'}({_ident(limit[0])}) AS v FROM {_ident(x.index)} WHERE {x.during(w)}{others}", 1, extract=False)
    return (str(limit[0]), float(rows[0][0])) if rows and rows[0][0] is not None else None


def edges(obj: Any, shared: Shared, agg: Any, by: list[str] | None = None) -> dict[str, tuple[Any, Any, int]]:
    """(0.19.0) {name: (the first moment, the last one, how many)} of the records of a figure in the window ("": all together); {} for a metric, and
    when there is none."""
    from supagent.light.reading import _moment
    from supagent.sources import _run

    if obj.kind == "metric":
        return {}
    x = on_index(obj, shared, by, agg)
    if x.r.status == "skipped":
        return {}
    t, cols = _ident(x.time_field), ", ".join(x.col(c) for c in x.split)
    sql = f"SELECT {cols + ', ' if cols else ''}MIN({t}) AS a, MAX({t}) AS b, COUNT(*) AS n FROM {_ident(x.index)} WHERE {x.during(shared.window)}{x.cond}"
    _c, rows, cut = _run(x.database, sql + (f" GROUP BY {cols} ORDER BY n DESC" if cols else ""), ALL, extract=False)
    if cut and cols:                                           # (0.20.1) the texts of the errors, by thousands: the last one is not among the most frequent ones
        return edges(obj, shared, agg)
    return {", ".join(str(v) for v in row[:-3]): (_moment(row[-3]), _moment(row[-2]), int(row[-1])) for row in rows if row[-1]}


def had_then(obj: Any, w: Any) -> bool:
    """(0.19.1) A metric had points in the first tenth of this period: without them its totals are not of the whole period. True when it cannot be asked."""
    from supagent.light.reading import _short

    try:
        with on_source(obj) as (conn, r, _known, _labels, _whose):
            if conn is None or r.status == "skipped":
                return True
            tenth = max(300, w.seconds // 10)
            return bool(conn.client.query(f"count(last_over_time({obj.name}[{tenth}s]))", conn.zone.utc_ms(w.start + dt.timedelta(seconds=tenth))))
    except Exception as ex:  # pylint: disable=broad-except
        log.info("supagent: whether %s had points then is not known: %s", obj.name, _short(ex))
        return True


PACE = 7                                                      # days whose pace is prolonged, to say when a limit is reached


def pace(days: list[float]) -> tuple[float, float]:
    """(0.19.0) (what is gained from one day to the next, the level of the last day) of a value per day: the middle one of the slopes between every two days
    (Theil and Sen), so that one bad night is no trend: a straight line through a disk that was full for six hours said "full in 34 days"."""
    if len(days) < 2:
        return 0.0, days[-1] if days else 0.0
    slope = statistics.median((b - a) / (j - i) for i, a in enumerate(days) for j, b in enumerate(days) if j > i)
    return slope, statistics.median(v - slope * i for i, v in enumerate(days)) + slope * (len(days) - 1)


def ahead(obj: Any, shared: Shared, by: list[str], agg: Any) -> tuple[Reading, dict[str, tuple[float, float]], dict[str, tuple[float, float]]]:
    """(0.19.0) (what is read, {name: (its level now, what it gains in a day at the pace of the last days)}, {name: (its lowest, its highest of these days)}
    for a few names) of a level."""
    with on_source(obj) as (conn, r, known, labels, _whose):
        if conn is None:
            return r, {}, {}
        m = on_metric(conn, r, known, labels, shared, by, agg)
        inner = m.expr.replace("__WINDOW__", "3600s").replace("__EACH__", "300s").replace("__STEP__", "300s")
        at = conn.zone.utc_ms(shared.now)
        day = 86400 * 1000
        r.query = f"avg_over_time(({inner})[1d:1h])"           # (whole days, that end now: what moves within a day is no pace)

        def named(some: list[Any]) -> dict[str, list[float]]:
            out: dict[str, list[float]] = {}
            for s in some:
                own = {k: v for k, v in s.labels.items() if k != "__name__"}
                name = PORT.sub("", ", ".join(PORT.sub("", str(own[k])) for k in m.split if k in own) or _legend(own, None, not own) or "total")
                if pts := [float(v) for _t, v in s.points if v is not None and not math.isnan(v)]:
                    out[name] = pts
            return out
        now, days = named(conn.client.query(inner, at)), named(conn.client.query_range(r.query, at - (PACE - 1) * day, at, day))
        ends = [named(conn.client.query(f"{f}_over_time(({inner})[{PACE}d:1h])", at)) for f in ("min", "max")] if len(now) <= 3 else [{}, {}]
        return r, {k: (v[-1], pace(days.get(k, []))[0]) for k, v in now.items()}, {k: (ends[0][k][-1], ends[1][k][-1]) for k in now if k in ends[0] and k in ends[1]}


def read_named(username: str, items: list[tuple[int, list[str], str | None]], shared: Shared, seconds: float) -> list[Reading]:
    """Several metrics or fields of the dictionary at the same time: (supagent_object id, split by, aggregation) each."""
    return read_each(username, [(*x, shared, True) for x in items], seconds)


def read_each(username: str, items: list[tuple[int, list[str], Any, Shared, bool]], seconds: float) -> list[Reading]:
    """(0.18.0) The same, each over its own period, with its usual or without."""
    import time

    from supagent.light.reading import _short

    begun: dict[int, tuple[Reading, float]] = {}

    def work(n: int, ident: int, by: list[str], agg: Any, shared: Shared, usual: bool) -> Any:
        def read(obj: Any) -> Reading:
            t0 = dt.datetime.now()
            _HERE.keep = lambda r: begun.__setitem__(n, (r, time.monotonic()))
            try:
                r = read_metric(obj, shared, by, agg, usual) if obj.kind == "metric" else read_field(obj, shared, by, agg, usual)
            finally:
                _HERE.keep = None
            r.seconds = round((dt.datetime.now() - t0).total_seconds(), 2)
            return r
        return ident, read
    out, every = [], []                                        # (0.19.0) "also": the same figure in another source, which has other servers
    for ident, by, agg, shared, usual in items:
        also = (agg.get("also") or []) if isinstance(agg, dict) else []
        every.append([(ident, by, agg, shared, usual)] + [(i, by, {**agg, "way": n}, shared, usual) for i, n in also])
    for n, (name, got, ex) in enumerate(together(username, [work(n, *x) for n, x in enumerate(x for some in every for x in some)], seconds, begun)):
        if got is None and n in begun:                         # (0.22.0) only the weeks before were too slow
            log.info("supagent: %s is not compared with the weeks before: %s", name, _short(ex) if ex is not None else "too slow")
        out.append(got if got is not None else begun[n][0] if n in begun else Reading(system="metric", board="", board_title="", title=name, status="error", reason=_short(ex)) if ex is not None else
                   Reading(system="metric", board="", board_title="", title=name, status="late", reason="its server did not answer in time"))
    turn = iter(out)
    return [_joined([next(turn) for _x in some]) for some in every]


def _joined(some: list[Reading]) -> Reading:
    """One figure read in several sources: the servers of all of them in one list. A source that did not answer is said."""
    read = [r for r in some if r.state != "unknown" or r.every]
    if len(some) == 1 or not read:
        return some[0]
    r = replace(read[0])
    for x in list(read[1:]):
        if x.every and 2 * len(set(x.every) & set(r.every)) >= len(x.every):      # (the same servers after all: one source sends its metrics to the other)
            read.remove(x)
            some = [y for y in some if y is not x]
            continue
        r.every = {**x.every, **r.every}
        r.lines, r.more, r.cut = r.lines + x.lines, r.more + x.more, r.cut + x.cut
        r.query, r.compared, r.full, r.partial = f"{r.query}\n{x.query}", r.compared or x.compared, r.full and x.full, r.partial or x.partial
        r.trend = {**x.trend, **r.trend} if len(r.trend) + len(x.trend) <= 3 else {}
    r.board_title = ", ".join(dict.fromkeys(x.board_title for x in read if x.board_title))
    more = r.more
    _sort(r, r.lines)
    r.more += more
    if lost := [x for x in some if x not in read and x.status in ("error", "late")]:
        r.title += f" (not read in {len(lost)} other source{'s' if len(lost) > 1 else ''}: {str(lost[0].reason or '')[:80].replace('(', '').replace(')', '')})"
    return r


AT_ONCE = 5                                                  # queries of one answer sent at the same time to one source
SILENT_S, BRIEF = 60.0, 10.0                                 # a source that left two answers in a row without a word: the next minute it has this long, not the whole time
_SILENT: dict[int, tuple[int, float]] = {}


COMPARE_S = 12.0                                             # (0.22.0) seconds more, once the figures of the period are read, for the weeks they are compared with


def together(username: str, works: list[tuple[int, Any]], seconds: float, begun: dict[int, tuple[Any, float]] | None = None) -> list[tuple[str, Any, BaseException | None]]:
    """(0.19.0) [(the object's name, what the work gave, its error)] of [(supagent_object id, the work on it)], all at the same time, as the user;
    (.., None, None): not done within `seconds`. Each source has its own threads: one that hangs keeps the others from nothing, and each thread takes a
    connection of Superset's own pool for a moment, which has 15."""
    import threading
    import time

    from flask import current_app

    from supagent.models import KObject
    from supagent.security import acting_as

    app = current_app._get_current_object()
    known = {i: (s, n if k != "field" else p) for i, s, k, n, p in db.session.query(KObject.id, KObject.source_id, KObject.kind, KObject.name, KObject.parent).filter(
        KObject.id.in_({int(i) for i, _w in works}))} if works else {}
    db.session.commit()
    out: list[tuple[str, Any, BaseException | None]] = [(known.get(int(i), (0, f"#{i}"))[1], None, None) for i, _w in works]
    of: dict[int, list[tuple[int, int, Any]]] = {}
    for n, (ident, work) in enumerate(works):
        of.setdefault(known.get(int(ident), (0, ""))[0], []).append((n, ident, work))
    lock, began, done = threading.Lock(), time.monotonic(), set()

    def until(source: int) -> float:
        times, at = _SILENT.get(source, (0, 0.0))
        return began + (min(seconds, BRIEF) if times >= 2 and time.time() - at < SILENT_S else seconds)

    def do(i: int, ident: int, work: Any) -> None:
        with app.app_context():
            try:
                with acting_as(username):
                    obj = db.session.get(KObject, ident)
                    if obj is not None:
                        out[i] = (out[i][0], work(obj), None)
            except Exception as ex:  # pylint: disable=broad-except   (said with the metric)
                out[i] = (out[i][0], None, ex)
            finally:
                done.add(i)
                db.session.remove()

    def some(todo: Any, limit: float) -> None:
        while time.monotonic() < limit:
            with lock:
                one = next(todo, None)
            if one is None:
                return
            do(*one)
    threads = []
    for source, mine in of.items():
        todo, limit = iter(mine), until(source)
        threads += [(threading.Thread(target=some, args=(todo, limit), daemon=True, name=f"supagent-measure-{source}-{i}"), limit) for i in range(min(AT_ONCE, len(mine)))]
    for t, _l in threads:
        t.start()
    def waits() -> bool:
        """Something is not read yet, or its comparison still has time."""
        return not begun or any(i not in done and (i not in begun or time.monotonic() - begun[i][1] < COMPARE_S) for i in range(len(works)))
    for t, limit in threads:
        while t.is_alive() and time.monotonic() < limit and waits():
            t.join(min(0.25, max(0.0, limit - time.monotonic())) if begun is not None else max(0.0, limit - time.monotonic()))
    for source, mine in of.items():
        if done & {i for i, _d, _w in mine}:
            _SILENT.pop(source, None)
        else:
            _SILENT[source] = (_SILENT.get(source, (0, 0.0))[0] + 1, time.time())
    return list(out)
