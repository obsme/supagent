"""(0.19.1) "The last 5 failed jobs", "the 10 oldest open tickets", "the 3 longest runs of yesterday": the records themselves, one line each, with what names them. They were counted, or only
the first of them was said. The words of the question say how many and from which end; the source and the conditions are those of the figure that counts them."""
from __future__ import annotations

import datetime as dt
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any

from superset import db

from supagent.light import finder
from supagent.light.finder import norm
from supagent.light.window import Window, dated

log = logging.getLogger(__name__)
MOST = 50                                                    # records in one answer
FIELDS = 5                                                   # columns beside the date
_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twenty": 20, "few": 5, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7, "huit": 8, "neuf": 9,
          "dix": 10, "vingt": 20, "quelques": 5}
_N = rf"(?P<n{{0}}>\d{{{{1,3}}}}|{'|'.join(_WORDS)})"
_NEW = r"(?:very )?(?:last|latest|newest|most recent|dernier|derniere|derniers|dernieres)"
_OLD = r"(?:oldest|earliest|first|premiers?|premieres?)"
_BIG = r"(?:longest|slowest|biggest|largest|highest|most expensive|heaviest)"
_LOW = r"(?:shortest|fastest|smallest|lowest|cheapest)"
_UNIT = r"(?!\s*(?:full |whole |business |working |calendar )?(?:seconds?|minutes?|mins?|hours?|days?|nights?|evenings?|mornings?|weeks?|weekends?|months?|quarters?|years?|times?|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|weekdays?|"
_UNIT += r"heures?|jours?|nuits?|soirs?|matins?|semaines?|mois|trimestres?|annees?|ans?|fois|lundis?|mardis?|mercredis?|jeudis?|vendredis?|samedis?|dimanches?|ones?|of|de|des)\b)(?=\s+[a-z])"
_WAYS = (("new", re.compile(rf"\b{_NEW}\s+{_N.format(1)}\b{_UNIT}|\b{_N.format(2)}\s+{_NEW}\b{_UNIT}|\b{_N.format(3)}\s+(?:[a-z][\w-]*\s+){{1,3}}les plus recente?s\b|\b{_N.format(4)} plus recente?s\b")),
         ("old", re.compile(rf"\b{_OLD}\s+{_N.format(1)}\b{_UNIT}|\b{_N.format(2)}\s+{_OLD}\b{_UNIT}|\b{_N.format(3)}\s+(?:[a-z][\w-]*\s+){{1,3}}les plus (?:anciens|anciennes|vieux|vieilles)\b|\b{_N.format(4)} plus (?:anciens|anciennes|vieux|vieilles)\b")),
         ("big", re.compile(rf"\b{_BIG}\s+{_N.format(1)}\b{_UNIT}|\b{_N.format(2)}\s+{_BIG}\b{_UNIT}|\b{_N.format(3)}\s+(?:[a-z][\w-]*\s+){{1,3}}les plus (?:longs|longues|lents|lentes|gros|grosses|grands|grandes|chers|cheres)\b|"
                            rf"\b{_N.format(4)} plus (?:longs|longues|lents|lentes|gros|grosses|grands|grandes|chers|cheres)\b")),
         ("low", re.compile(rf"\b{_LOW}\s+{_N.format(1)}\b{_UNIT}|\b{_N.format(2)}\s+{_LOW}\b{_UNIT}|\b{_N.format(3)}\s+(?:[a-z][\w-]*\s+){{1,3}}les plus (?:courts|courtes|rapides|petits|petites)\b|\b{_N.format(4)} plus (?:courts|courtes|rapides|petits|petites)\b")))


_RANK = re.compile(rf"{_NEW}|{_OLD}|{_BIG}|{_LOW}|most|recent|recente?s?|expensive|plus|les|the|{'|'.join(_WORDS)}|\d+|longs?|longues?|lente?s?|gros|grosses?|grande?s?|cheres?|chers?|courte?s?|rapides?|petite?s?|anciens?|anciennes?|vieux|vieilles?")


@dataclass(frozen=True)
class Asked:
    n: int
    way: str                                                 # "new", "old": by their date; "big", "low": by the number that is read


def asked(q: str) -> Asked | None:
    """How many records are asked for, and from which end. None: another question ("the last 5 days", "the last one", "top 5 servers")."""
    plain = norm(q.replace("\u2019", "'"))
    for way, rx in _WAYS:
        if m := rx.search(plain):
            said = next(v for v in m.groupdict().values() if v)
            n = int(said) if said.isdigit() else _WORDS[said]
            return Asked(min(n, MOST), way) if n > 1 else None
    return None


def own_key(field: str, index: str) -> bool:
    """TICKET_ID of the tickets: the number of the record itself; no ORDER_ID there."""
    t = finder.name_tokens(field)
    return bool(t) and t[-1] in ("id", "key", "ref", "number", "num") and bool(set(t[:-1])) and set(t[:-1]) <= set(finder.name_tokens(index))


def columns(o: Any, taken: set[str], number: str = "") -> list[str]:
    """What says which record it is: its own number, whose it is, where, the cause, its state; and the number that ranks them."""
    from supagent.light import asking, kpis, ops
    from supagent.models import KObject

    fields = {f.name: f for f in db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == o.name, KObject.gone_at.is_(None))}
    words = {n: f for n, f in fields.items() if str(f.data_type or "").lower() in asking.WORD and n.lower() not in taken}
    key = [n for n in words if own_key(n, o.name)]
    causes, places, _message = ops.fields_of(o.id, taken)
    states = [n for n in words if kpis.is_status(n)]
    some = [number, *key[:1], kpis.who_of(o), *places[:2], *causes[:1], *states[:1]]
    return [n for n in dict.fromkeys(some) if n and n in fields and n.lower() not in taken][:FIELDS]


def details(o: Any, taken: set[str]) -> list[str]:
    """(0.20.1) "With the details": what says which record it is, and what it says happened."""
    from supagent.light import ops
    from supagent.models import KObject

    head = o if o.kind == "index" else db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).first()
    return list(dict.fromkeys([*(columns(head, taken) if head is not None else []), *(x for x in [ops.fields_of(o.id, taken)[2]] if x)]))


def _records(obj: Any, w: Window, now: dt.datetime, where: dict[str, str], how: dict[str, Any], a: Asked, number: str, show: list[str] | None = None) -> tuple[Any, list[str], str, list[Any]]:
    """(where it is read, the columns, the date they are shown by, the records). A date without hours says no order in its day: the hour at which they began does."""
    from supagent.light import hours
    from supagent.light import measures as M
    from supagent.light.reading import _moment
    from supagent.models import KObject
    from supagent.sources import _run

    x = M.on_index(obj, M.Shared(w, now, where=where, exact=True), [], how)
    if x.r.status == "skipped":
        return x, [], "", []
    head = db.session.query(KObject).filter_by(source_id=obj.source_id, kind="index", name=x.index).first()
    cols = [c for c in show if c in x.fields] if show else columns(head, {str(c[0]).lower() for c in x.only if c[1] == "=" and len(c[2]) == 1} | {k.lower() for k in x.where}, number)
    many = f" AND {M._ident(number)} IS NOT NULL" if number else ""

    def rows(at: str, cols: list[str]) -> list[Any]:
        by = f"{M._ident(number)} {'DESC' if a.way == 'big' else 'ASC'}" if number else f"{M._ident(at)} {'DESC' if a.way == 'new' else 'ASC'}"
        x.r.query = f"SELECT {', '.join(M._ident(c) for c in [at, *cols])} FROM {M._ident(x.index)} WHERE {x.during(w)}{x.cond}{many} ORDER BY {by} LIMIT {a.n}"
        return _run(x.database, x.r.query, a.n, extract=False)[1]
    at, got = x.time_field, None
    for some in dict.fromkeys((tuple(cols), tuple(c for c in cols if c != cols[bool(number)]), tuple(c for c in cols[:1] if number))):      # (a field that was learned and is gone from the index: the list without it)
        try:
            cols, got = list(some), rows(at, list(some))
            break
        except Exception as ex:  # pylint: disable=broad-except
            db.session.rollback()
            log.info("supagent: %s: the records were not listed with %s: %s", x.index, ", ".join(some), str(ex)[:200])
    if got is None:
        return x, [], "", []
    if got and all((d := _moment(r[0])) is not None and d.time() == dt.time() for r in got) and (other := hours.field(head, hours.MOMENTS["start"])) and other != at:
        at, got = other, rows(other, cols)
    return x, cols, at, got


def shown(username: str, measure: tuple, show: list[str], shared: Any, french: bool, most: int = 10, seconds: float = 12.0) -> tuple[str, dict[str, Any], list[str]] | None:
    """(0.20.1) (the last records of a figure with these fields, as a table; the same for the page; the query): "today's errors, with their category and their description"."""
    from supagent.light import measures as M
    from supagent.light import ops
    from supagent.light.reading import _moment, said_by
    from supagent.models import KObject

    o = db.session.get(KObject, int(measure[0]))
    if o is None or o.kind == "metric":
        return None
    how = {"agg": "count", "only": [*(measure[2].get("only") or []), *(measure[2].get("part") or [])], "part": []}
    if having := _only_some_have(o, show, how["only"]):
        how["only"].append([having, "is", ["set"]])
    _name, got, ex = M.together(username, [(o.id, lambda obj: _records(obj, shared.window, shared.now, shared.where, how, Asked(most, "new"), "", show))], seconds)[0]
    if ex is not None or not got or not got[2] or not got[3]:
        return None
    x, cols, _at, rows = got
    timed = any((d := _moment(row[0])) is not None and d.time() != dt.time() for row in rows)
    lines, table = ops._table([ops.told("list when", french), *(said_by(c, french) for c in cols)],
                              [[ops.day_of(d, french, timed) if (d := _moment(row[0])) is not None else "-", *("-" if v is None else " ".join(str(v).split())[:200] for v in row[1:])] for row in rows], "", most)
    return "\n".join([ops.told("list having" if having else "list these", french, n=len(rows), field=having), "", *lines]), table, [x.r.query]


def _only_some_have(o: Any, show: list[str], only: list[Any]) -> str:
    """(0.22.0) "Show me their descriptions", of 223 records of which 4 have one: the last 10 lines were 10 times "-". The first of these fields, when each of them is empty in many records and
    no condition says it already; "": the last records are shown, whatever they have."""
    from supagent.models import KObject

    head = o.name if o.kind == "index" else o.parent
    full = {n: (st or {}).get("filled_pct") for n, st in db.session.query(KObject.name, KObject.stats).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == head, KObject.name.in_(show), KObject.gone_at.is_(None))}
    if not show or any(not isinstance(full.get(f), (int, float)) or full[f] >= MOSTLY for f in show) or any(c[0] in show for c in only):
        return ""
    return show[0]


MOSTLY = 60                                                   # percent of the records that have a field: above it, the last ones are shown as they are


def read(username: str, measure: tuple, plan: Any, shared: Any, seconds: float, q: str) -> Any:
    from supagent.light import kpis, ops, say
    from supagent.light import measures as M
    from supagent.light.reading import Reading, _moment, said_by
    from supagent.models import KObject

    (ident, _by, how), french, what = measure, plan.french, plan.names[0]
    a = asked(q) or (Asked(*how["listed"]) if how.get("listed") else None)      # ("the last 5 failed jobs", then "and yesterday?")
    o, until = db.session.get(KObject, int(ident)), time.monotonic() + seconds
    if a is None or o is None or o.kind == "metric":
        return None
    number = o.name if o.kind == "field" and a.way in ("big", "low") else ""
    if a.way in ("big", "low") and not number:
        return None
    show = how.get("show")                                    # (0.20.1) "with the error message and the server"
    how, got = {"agg": "count", "only": how.get("only") or [], "part": []}, None
    tries = (shared.window,) if shared.window.named else tuple(ops.back(shared.now, d) for d in ((ops.SHORT, ops.LONG) if a.way == "new" else (ops.LONG, ops.SHORT)))      # ("the 3 oldest": of all that is kept)
    for w in tries:
        _name, got, ex = M.together(username, [(o.id, lambda obj, w=w: _records(obj, w, shared.now, shared.where, how, a, number, [number, *show] if show and number else show))], max(3.0, until - time.monotonic()))[0]
        if got is not None and got[2] and (a.way != "new" or len(got[3]) >= a.n) or until - time.monotonic() < 4:
            break
    if not got or not got[2]:
        return None
    x, cols, at, rows = got
    r = Reading(system="field", board="", board_title=x.r.board_title, title=x.index + (f" where {' and '.join(x.said())}" if x.said() else ""), called=what, query=x.r.query)
    w = w if w.label else replace(w, label=dated(w.start, w.end, french))
    what = " ".join(x for x in what.split() if not _RANK.fullmatch(norm(x))) or ("enregistrements" if french else "records")
    if not rows:
        return ops.Found(ops.told("nothing", french, what=what, when=w.label), [r], window=w)
    timed = any((d := _moment(row[0])) is not None and d.time() != dt.time() for row in rows)

    def cell(name: str, v: Any) -> str:
        if v is None:
            return "-"
        if name == number:
            return say.fig(float(v), M.unit_of(o.name, o.unit), french)
        return str(v)
    heads = [ops.told("list when", french), *(said_by(c, french) for c in cols)]
    lines, table = ops._table(heads, [[ops.day_of(d, french, timed) if (d := _moment(row[0])) is not None else "-", *(cell(c, v) for c, v in zip(cols, row[1:]))] for row in rows], what, max(a.n, 10))
    of = [str(c[2][0]) for c in x.only if c[1] == "=" and len(c[2]) == 1 and not kpis.is_state(c) and norm(str(c[2][0])) not in norm(what)] + [str(v) for v in x.where.values() if norm(str(v)) not in norm(what)]
    what = (what if french else ops._many(what, 2)) + (f" ({', '.join(dict.fromkeys(of))})" if of else "")      # ("the last 10 trades (WOOL)")
    head = ops.told(f"list {a.way}" if len(rows) == a.n else "list all", french, n=len(rows), what=what, number=said_by(number, french).lower())
    notes = [] if timed or a.way not in ("new", "old") or len({str(row[0])[:10] for row in rows}) == len(rows) else ["", ops.told("list days", french)]
    if a.way in ("big", "low") and not shared.window.named:  # (nobody said of which days)
        head = head[:-1] + f", {w.label}:"
    return ops.Found("\n".join([head, "", *lines, *notes]), [r], table, w)
