"""(0.20.1) What is done before "there is nothing" is said. One attempt was made, on a metric or with a condition that nobody had checked against the data; it was empty, and the
answer stopped there, or a page of the wiki took its place.

- as_typed: what the question types on a field is in each figure, whoever chose it (a rule, what was asked before, the LLM), or it is said that this source has no such field;
- to_show, with_records: the fields that the question wants to see, of the last records;
- again: nothing was read of a server: the metrics that do hold it are asked of the data themselves (one small query), and the figure is read there. Never without a condition that
  the person typed: when one has no record, what the field holds is said;
- not_read: figures were asked and none could be read: what was tried and why, and no page in their place.

Each of these is bounded: one more reading, a few small queries, inside the time of the question."""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Iterable

from superset import db

from supagent.knowledge.words import norm
from supagent.light import asking, finder, hosts, listed, lookup, pages, resources, stated
from supagent.light import window as W
from supagent.light.entities import PORT
from supagent.light.reading import Reading, Shared, said_by

log = logging.getLogger(__name__)
LEAST = 4.0                                                    # seconds that must be left for one more try
FEW = 60                                                       # values of a field that are a line each
RECORDS = 10                                                   # records shown


def _source(ident: Any) -> tuple[Any, dict[str, tuple[str, int]]]:
    """(the index or the metric that this figure is read from, {its field or label: (number | word | date, how many values)})."""
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    if o is None:
        return None, {}
    name, kind = (o.parent, "field") if o.kind == "field" else (o.name, "field" if o.kind == "index" else "label")
    rows = db.session.query(KObject.name, KObject.data_type, KObject.stats).filter(KObject.source_id == o.source_id, KObject.kind == kind, KObject.parent == name, KObject.gone_at.is_(None))
    out = {}
    for n, t, stats in rows:
        many = str((stats or {}).get("cardinality") or "")
        out[n] = ("word" if kind == "label" else asking.kind_of(t), int(re.sub(r"\D", "", many) or 0))
    return o, out


def _hows(t: Any) -> list[dict[str, Any]]:
    """The form of each figure, that can be written in."""
    from supagent.light.measures import form_of

    for n, m in enumerate(t.measures):
        if not isinstance(m[2], dict):
            t.measures[n] = (m[0], list(m[1] or []), {**form_of(m[2]), "only": [], "part": []})
        else:
            m[2].setdefault("only", [])
    return [m[2] for m in t.measures]


def _field(name: str, names: dict[str, tuple[str, int]]) -> str | None:
    """The field of this source that is typed: by its name, or the one that holds this word ("REGION": SALES_REGION), as the form is read."""
    return next((n for n in names if n.lower() == name.lower()), None) or asking.alone(name, [n for n, (kind, _m) in names.items() if kind == "word"])


def _as_held(o: Any, name: str, values: Iterable[str]) -> list[str]:
    """These values as this source writes them: "STATUS = failed" is FAILED. One that was not learned stays as it is typed (_what_it_holds looks at the data when nothing has it)."""
    out = []
    for v in values:
        some = [p for p in finder.index().values.get(v.lower(), ()) if o is not None and p[1] == o.source_id and p[2].lower() == name.lower()]
        some = [p[4] for p in some if p[3] in (o.name, o.parent)] or [p[4] for p in some]
        out.append(v if v in some or not some else some[0])
    return list(dict.fromkeys(out))


def _typed(a: Any, q: str) -> list[stated.Said]:
    return [*stated.conditions(q), *a._besides, *a._as_example]


def _renamed(name: str, old: list[Any], new: list[Any], french: bool) -> str:
    """(0.22.1) The title of a figure whose condition is replaced: "errors (SLOT_LABEL = D-1)", then "and for SLOT_LABEL D-2?", counted D-2 under the title of D-1."""
    if {str(v).lower() for v in old} == {str(v).lower() for v in new}:
        return name
    for said in (" or ".join(map(str, old)), " ou ".join(map(str, old)), *map(str, old)):
        out = re.sub(rf"(?<![\w+-]){re.escape(said)}(?!\w|[+-]\d)", lambda _m: (" ou " if french else " or ").join(map(str, new)), name, flags=re.I)
        if out != name:
            return out
    return name


def as_typed(a: Any, t: Any, q: str) -> None:
    """Each condition that is typed is in each figure."""
    said = _typed(a, q)
    if not said or t.cards or not t.measures:
        return
    for n, (how, m) in enumerate(zip(_hows(t), list(t.measures))):
        _o, names = _source(m[0])
        for s in said:
            real, one = _field(s.name, names), s.op == "=" and len(s.values) == 1
            values, its = _as_held(_o, real or s.name, s.values), {s.name.lower(), (real or s.name).lower()}
            in_where = next((k for k in t.where if k.lower() in its), None)
            every = [*(how.get("only") or []), *(how.get("part") or [])]
            has = [c for c in every if str(c[0]).lower() in its]
            if real is None and in_where is None:
                if any(c[1] == s.op and {str(v).lower() for v in c[2]} == {v.lower() for v in s.values} for c in every):
                    continue                                   # (this source has it under another name, and the form found it: it is written under the figure)
                a._form_first = [*a._form_first, a._say("no_field", what=s.text, name=(_o.parent or _o.name) if _o is not None else "?")]
            elif one and in_where is not None:
                t.where[in_where] = values[0]
            elif has:
                if how.get("called"):
                    how["called"] = _renamed(str(how["called"]), has[0][2], values, a.french)
                if t.plan is not None and len(t.plan.names) == len(t.measures):
                    t.plan.names[n] = _renamed(t.plan.names[n], has[0][2], values, a.french)
                has[0][1:] = [s.op, values]
            elif real is not None:
                how["only"].append([real, s.op, values])


_LISTING = re.compile(r"\b(?:list|enumerate|liste[rz]?|sor(?:s|tir|tez))\b(?!\s+(?:of|des|de)\s+(?:dashboards?|metrics|fields|indices|sources))")
_SPLITS = re.compile(r"\b(?:by|per|par|each|every|chaque|split|group\w*|breakdown|reparti\w*|ventil\w*|which|quel(?:le)?s?|top|most|least|plus|moins)\b")
_PLAIN = {finder.stem(w) for w in "name id key code label info nom".split()}


def _limited(t: Any, how: dict[str, Any]) -> set[str]:
    """The fields that have one value only in this figure: no column says them again."""
    return {str(c[0]).lower() for c in how.get("only") or [] if c[1] == "=" and len(c[2]) == 1} | {k.lower() for k in t.where}


def _asks_split(q: str, field: str) -> bool:
    """The question says by what: "by region", "list the servers that failed"; "list the failed jobs" does not say by JOB_EXEC_TYPE."""
    plain = norm(stated.without(q))
    if _SPLITS.search(plain):
        return True
    said, own = {finder.stem(w) for w in re.findall(r"[a-z]+", plain)}, finder.name_tokens(field)
    return bool(own) and (own[-1] in said or set(own) - _PLAIN <= said or any(stated._same_kind(w, field) for w in re.findall(r"[a-z]+", plain)))


def _texts_asked(t: Any, q: str) -> None:
    """(0.22.0) "Show me the error descriptions of X": a text of the records (ERROR_DESCRIPTION: free, or with too many values for a line each) that the question names whole is shown, record
    by record, and no other field splits them. The records that have one are counted."""
    if t.cards or len(t.measures or []) != 1 or t.plan is not None and (t.plan.asks not in ("", "what_exists") or t.plan.other or t.plan.formulas):
        return
    ident, by = t.measures[0][0], list(t.measures[0][1] or [])
    o, _names = _source(ident)
    if o is None or o.kind != "index":
        return
    how = _hows(t)[0]
    if how.get("agg") != "count" or how.get("show") or how.get("part"):
        return
    from supagent.light import kpis
    from supagent.models import KObject

    said = {finder.stem(w) for w in re.findall(r"[a-z]+", norm(stated.without(q)))}
    some = []
    for name, stats in db.session.query(KObject.name, KObject.stats).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == o.name, KObject.gone_at.is_(None)):
        own, st = set(finder.name_tokens(name)), stats or {}
        if len(own) > 1 and own <= said and "." not in name and (st.get("text") == "free" or int(re.sub(r"\D", "", str(st.get("cardinality") or "")) or 0) > FEW) and own & stated._TEXT:      # pylint: disable=protected-access
            some.append((name, float(st["filled_pct"]) if isinstance(st.get("filled_pct"), (int, float)) else 100.0))
    if len(some) != 1 or by and _asks_split(q, by[0]) and not set(finder.name_tokens(by[0])) <= set(finder.name_tokens(some[0][0])):
        return
    name, full = some[0]
    how["show"] = [name]
    if full < 90 and not any(c[0] == name for c in how["only"]) and not any(kpis.is_state(c) for c in how["only"]):
        how["only"].append([name, "is", ["set"]])
    if by:
        t.measures[0] = (ident, [], how)
        how["called"] = said_by(name)
        if t.plan is not None:
            t.plan.by, t.plan.names = "", [said_by(name)]
    if t.plan is not None:
        t.plan.asks = ""


def to_show(a: Any, t: Any, q: str) -> None:
    """The fields to show, as this source writes them; the first one that has a few values only gives the lines."""
    if not a._show:
        _texts_asked(t, q)
    listing = _LISTING.search(norm(q)) is not None and not (t.plan is not None and t.plan.asks)
    if t.cards or len(t.measures or []) != 1 or not a._show and not listing and not (isinstance(t.measures[0][2], dict) and t.measures[0][2].get("show")):
        return _not_shown(a, t)
    how = _hows(t)[0]
    ident, by, _how = t.measures[0]
    o, names = _source(ident)
    if o is None or o.kind == "metric":
        return _not_shown(a, t)
    if (a._show or listing) and by and how.get("agg") == "count" and not _asks_split(q, by[0]):      # ("list the failed jobs": the form split them by JOB_TYPE)
        t.measures[0] = (ident, [], how)
        by = []
        if t.plan is not None:
            t.plan.by = ""
    if listing and not a._show and not by and how.get("agg") == "count" and not how.get("show"):
        how["show"] = listed.details(o, _limited(t, how))
    if a._show:
        show, lost = stated.resolved([x for x in a._show if x != stated.DETAILS], {n: k for n, (k, _m) in names.items()}, q, a._explained)
        if stated.DETAILS in a._show:
            show = list(dict.fromkeys([*show, *listed.details(o, _limited(t, how))]))
        how["show"] = show or how.get("show") or []
        t.unused = [*t.unused, *(x for x in lost if x not in t.unused)]
    show = [f for f in how.get("show") or [] if f in names]
    limited = _limited(t, how)
    few = [f for f in show if a._show and names[f][0] == "word" and 0 < names[f][1] <= FEW and f.lower() not in limited]
    if few and not by and how.get("agg") == "count" and (t.plan is None or not (t.plan.asks or t.plan.other or t.plan.by)):
        t.measures[0] = (ident, [few[0]], how)
    if show and t.measures[0][1] and how.get("agg") == "count" and not (t.plan is not None and (t.plan.asks or t.plan.other)):
        a._and_all = True                                      # (how many there are, before how many of each)


def _not_shown(a: Any, t: Any) -> None:
    """What was to be shown of each record, and no record is read (several figures, a metric, a dashboard): said, never lost without a word."""
    split = {x for m in t.measures or [] for b in m[1] or [] for x in finder.name_tokens(str(b))}
    lost = [x for x in a._show if x != stated.DETAILS and not {finder.stem(w) for w in re.findall(r"[a-z]+", norm(x))} <= split]
    if lost and (t.cards or t.measures):
        a._form_first = [*a._form_first, a._say("not_shown", what=", ".join(lost))]


def with_records(a: Any, t: Any, readings: list[Reading], answer: str) -> str:
    """The answer, and the last records with the fields that are asked."""
    how = t.measures[0][2] if len(t.measures or []) == 1 and not t.cards and isinstance(t.measures[0][2], dict) else {}
    if not how.get("show") or not set(how["show"]) - set(t.measures[0][1] or ()) or not any(r.state != "unknown" and not (r.zero and not r.lines) for r in readings) or a.until and a.until - time.monotonic() < LEAST:
        return answer
    if t.plan is not None and t.plan.asks == "listed":         # ("the last 5 failed jobs, with their error message": these ones, with these fields)
        a.listed = next((s["table"] for s in reversed(a.trace) if s.get("table")), None)
        return answer
    from supagent.light import say

    step = a._step("read_metric", {"names": ", ".join(how["show"]), "period": say.period(t.window, a.french)})
    got = listed.shown(a.username, t.measures[0], list(how["show"]), Shared(t.window, a.now, where=t.where), a.french, RECORDS, min(12.0, a.until - time.monotonic()) if a.until else 12.0)
    if got is None:
        a._end(step, "", "error")
        return answer
    text, step["table"], step["queries"] = got
    a.listed = step["table"]
    a._end(step, text[:1500])
    body, cut, source = answer.rpartition("\n\nSource")
    return f"{body}\n\n{text}{cut}{source}" if cut else f"{answer}\n\n{text}"


# --------------------------------------------------------------------------------------------- #
# nothing was read
# --------------------------------------------------------------------------------------------- #
def _empty(readings: list[Reading]) -> bool:
    return bool(readings) and all(r.status == "empty" for r in readings)


def none(readings: list[Reading]) -> bool:
    """No record at all: 0 is an answer, when what was typed is there. (0.22.0) A split without any part is one too, whose weeks before had none either ("quiet"): "No data" was said of it and
    nothing else was looked at."""
    return bool(readings) and all(r.status == "empty" or r.status == "quiet" and not r.lines and not r.blank or r.zero and not any(x.value for x in r.lines) for r in readings)


def _time(a: Any) -> bool:
    return not a.until or a.until - time.monotonic() > LEAST


def again(a: Any, t: Any, readings: list[Reading], q: str) -> tuple[Any, list[Reading]]:
    """(the target, its readings), after one more try when nothing was read."""
    if t.cards or not t.measures or not none(readings) or not _time(a):
        return t, readings
    try:
        kinds = {o.kind for m in t.measures if (o := _source(m[0])[0]) is not None}
        if kinds == {"metric"} and t.where and _empty(readings):
            return _where_it_is(a, t, readings)
        if kinds and "metric" not in kinds:
            return t, _what_it_holds(a, t, q) or readings
    except Exception as ex:  # pylint: disable=broad-except   (the first answer stands)
        from supagent.runner import Cancelled

        if isinstance(ex, Cancelled):
            raise
        db.session.rollback()
        log.warning("supagent: light: no second try: %s", ex)
    return t, readings


_IN_USE = {finder.stem(w) for w in "usage used use busy utilization utilisation percent pct ratio load".split()}
_NOT_IN_USE = {finder.stem(w) for w in "limit limits request requests core cores count info frequency hertz temperature celsius throttled throttles throttling guest scaling online max min quota shares price errors".split()}


def _says(words: Iterable[str], held: Iterable[str]) -> str:
    """Among the metrics that hold a thing, the one whose name says this figure ("cpu"): how much is used, never a limit, a number of cores or a temperature. "": none."""
    fit = [(m, set(finder.name_tokens(m))) for m in held]
    fit = [(m, own) for m, own in fit if own & set(words) and not own & _NOT_IN_USE]
    return min(fit, key=lambda x: (not x[1] & _IN_USE, len(x[1]), x[0]))[0] if fit else ""


def databases_of(some: list[int]) -> list[str]:
    """The names of the databases that hold these metrics and indices."""
    from supagent.models import KObject, Source

    return sorted({n for (n,) in db.session.query(Source.database_name).join(KObject, KObject.source_id == Source.id).filter(KObject.id.in_(some or [0]))})


def closed_for(a: Any, keys: list[str], words: list[str]) -> str:
    """The CPU of a server is asked, none of this person's sources measures it, and another one does: which database it is, instead of a minute of search and the nearest field with "cpu" in
    its name. "": nobody measures it, or an index of theirs has a field that says how much is used."""
    ix = finder.index()
    others = set(ix.sources) - a.sources()
    found = [f for source in sorted(others) for f in resources.find(keys, {}, {source})]      # (0.21.0) (each database that measures it: the first one may not have this server)
    if not found:
        return ""
    said = {w for k in keys for w in resources.RESOURCES[k].words} - resources.THE_SERVERS      # (0.21.0) (a field SERVER says where, not how much)
    for h in ix.search([w for w in words if w in said], ["field", "metric"], a.sources(), 40):
        own = set(finder.name_tokens(h.name))
        if own & said and (own & _IN_USE or own <= said) and not own & _NOT_IN_USE:
            return ""
    names = databases_of([i for i, _k, _w in found])
    r = resources.RESOURCES[found[0][1]]
    return a._say("no_right_for", figure=r.fr if a.french else r.title, what=", ".join(names)) if names else ""


def learned_elsewhere(a: Any, words: list[str], what: str) -> str:
    """(0.21.0) "The queue?", and only a database that this person may not query has a metric or an index with this word in its name: which one it is. "": theirs have it too (a field is
    enough), or none has."""
    from supagent.models import Source

    ix = finder.index()
    others = set(ix.sources) - a.sources()

    def named(w: str, kinds: list[str], sources: set[int]) -> set[int]:
        return {h.source for h in ix.search([w], kinds, sources, 40) if finder.meaning(w) & set(finder.name_tokens(h.name))}

    if not others or any(named(w, ["metric", "index", "field"], a.sources()) for w in words):
        return ""
    found = [named(w, ["metric", "index"], others) for w in words]
    ids = set.intersection(*found) if found else set()
    names = sorted(n for (n,) in db.session.query(Source.database_name).filter(Source.id.in_(ids))) if ids else []
    return a._say("no_right_for", figure=what, what=", ".join(names)) if names and what else ""


def _where_it_is(a: Any, t: Any, readings: list[Reading]) -> tuple[Any, list[Reading]]:
    """The metrics that hold the thing, asked of the data themselves: the same figure of one of these, else which ones they are."""
    from dataclasses import replace

    from supagent.models import KObject

    key = next((k for k in t.where if hosts.is_server(k)), next(iter(t.where)))
    name = PORT.sub("", str(t.where[key]))
    its = next((s for r in readings for s in r.servers), "")      # (0.21.0) "are the servers of SHOP up?", read in the Prometheus that has none of them: where one of them is
    said, name = name, its or name
    found = lookup.find(name, a.username, a.sources(), min(4.0, a.until - time.monotonic() - 1) if a.until else 4.0)
    held = {m for some in found.held.values() for m in some}
    what = ", ".join(dict.fromkeys(str(m[2].get("title") or m[2].get("called") or "") if isinstance(m[2], dict) else "" for m in t.measures)).strip(", ") or t.said
    if not held:
        if found.whole:
            a._form_first = [*a._form_first, a._say("no_metric_has", name=name if not its else f"{said} ({name})")]
        return t, readings
    label = next((p[2] for p in found.places if p[0] == "label"), key)
    where = {**{k: v for k, v in t.where.items() if k != key}, label: next((p[4] for p in found.places if p[0] == "label"), name)}
    inside: dict[int, set[str]] = {}
    for (source, _label), some in found.held.items():
        inside[source] = inside.get(source, set()) | some
    others: list[tuple] = []
    named = ""
    for ident, by, how in t.measures:
        how = how if isinstance(how, dict) else {}
        if how.get("resource"):
            best = resources.find([how["resource"]], where, a.sources(), [p[1] for p in found.places if p[0] == "label"], held=True)
            others += [resources.measure(i, k, way, list(by or []), False, a.french) for i, k, way in best]
            if not best and (near := _says(resources.RESOURCES[how["resource"]].words, held)):      # (no exporter that is known: the metric of this server whose name says it, and the answer names it)
                ident_ = next((h.ident for h in finder.index().search(finder.name_tokens(near), ["metric"], a.sources(), 40) if h.name == near), None)
                others += [(ident_, list(by or []), None)] if ident_ is not None else []
                named = a._say("read_in", what=how.get("title") or what, metric=near, name=name) if ident_ is not None else ""
            continue
        o = db.session.get(KObject, int(ident))
        words = [w for w in finder.name_tokens(o.name if o is not None else "")]
        hits = [h for h in finder.index().search(words, ["metric"], a.sources(), 40) if h.name in held and h.share >= 0.5]
        hits.sort(key=lambda h: (o is None or h.name != o.name, h.name not in inside.get(h.source, ())))      # (0.21.0) (the same metric first, in the source that has this server)
        others += [(hits[0].ident, list(by or []), how)] if hits else []
    if others and [m[0] for m in others] != [m[0] for m in t.measures]:
        other = replace(t, measures=others, where=where if not its else t.where, plan=None)
        got = a._read(other)
        if not _empty(got):
            log.info("supagent: light: nothing in the first metric for %s, read in another one", name)
            a._form_first = [*a._form_first, *([named] if named else [])]
            return other, got
    words = {w for m in t.measures if isinstance(m[2], dict) and m[2].get("resource") for w in resources.RESOURCES[m[2]["resource"]].words} or {finder.stem(norm(w)) for w in re.findall(r"\w+", what)}
    some = sorted(held, key=lambda m: (-len(words & set(finder.name_tokens(m))), m))      # (those that speak of it first)
    a._form_first = [*a._form_first, a._say("held_elsewhere", name=name, what=what[:1].lower() + what[1:] if not what[1:2].isupper() else what,
                                                 some=", ".join(f"`{m}`" for m in some[:6]) + ((f" et {len(some) - 6} autres" if a.french else f" and {len(some) - 6} more") if len(some) > 6 else ""))]
    return t, readings


def _forms(v: str) -> list[str]:
    """The other forms of a word: "timeouts" is TIMEOUT, "fail" FAILED. Only a word: never D-1 for D-10."""
    low = v.lower()
    if not re.fullmatch(r"[a-z]{3,}(?:[ _-][a-z]{2,})*", low):
        return []
    cut = [low[:-len(end)] + put for end, put in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e")) if low.endswith(end) and len(low) - len(end) > 2]
    return list(dict.fromkeys(x for x in [*cut, f"{low}s", f"{low}ed", f"{low}d"] if x != low))


def _what_it_holds(a: Any, t: Any, q: str) -> list[Reading]:
    """No record of the period has what was typed: what this field holds is said. Never a figure without the condition; and nothing is said when the value is there (no error is 0).
    The field has it in other letters ("failed", FAILED): the figure is read again with these."""
    from supagent.light.measures import read_named

    ident, _by, how = t.measures[0]
    if not isinstance(how, dict):
        return []
    names, first = _source(ident)[1], len(a._form_first)
    for s in [s for s in _typed(a, q) if s.op == "="][:2]:

        name = _field(s.name, names)
        if name is None:
            continue

        def by_value(only: list[Any], name: str = name) -> tuple[list[Any], int]:
            """(the values of this field in the period, how many more there are)"""
            got = read_named(a.username, [(ident, [name], {"agg": "count", "part": [], "only": only})], Shared(t.window, a.now, where={}), min(10.0, a.until - time.monotonic()) if a.until else 10.0)
            return [x for r in got for x in r.lines if x.value], sum(r.more for r in got)

        def held(values: Iterable[str], name: str = name) -> list[str]:
            return [x.name for x in by_value([[name, "=", list(dict.fromkeys(w for v in values for w in (v, v.upper(), v.lower(), v.capitalize())))]])[0]]      # (asked by its name: the longest lists are cut)

        real = held(s.values)
        if not real and len(s.values) == 1 and len(near := held(_forms(s.values[0]))) == 1:      # ("timeouts", and the data write TIMEOUT)
            real = near
            a._form_first = [*a._form_first, a._say("typed", what=f"{s.values[0]} = {near[0]}")]
        asked = next((c for c in how.get("only") or [] if str(c[0]).lower() == name.lower()), None)
        if real and asked is not None and not set(real) & set(asked[2]):
            asked[2] = real
            return a._read(t)
        if len(real) == 1 and asked is None and (key := next((k for k, v in t.where.items() if k.lower() == name.lower() and v != real[0]), None)):
            t.where[key] = real[0]
            return a._read(t)
        lines, more = by_value([]) if not real and _time(a) else ([], 0)
        if lines:
            lines, more = sorted(lines, key=lambda x: -(x.value or 0))[:5], more + max(0, len(lines) - 5)
            some = ", ".join(f"{x.name} ({x.value:,.0f})" for x in lines) + (a._say("and_more", n=f"{more:,}") if more else "")
            a._form_first = [*a._form_first, a._say("holds", field=name, value=" / ".join(s.values), some=some)]
            break
    return _not_typed(a, t, q) if len(a._form_first) == first and _time(a) else []


def _not_typed(a: Any, t: Any, q: str) -> list[Reading]:
    """(0.22.0) Nothing has a condition that nobody typed: "errors" was read as STATUS_INFO = KO. What this field holds under the other conditions is looked at: another word for a failure is
    read in its place; else it is said, and a 0 can be believed; no record at all is said as such."""
    from supagent.light import kpis
    from supagent.light.measures import read_named

    ident, _by, how = t.measures[0]
    typed, plain = {s.name.lower() for s in _typed(a, q)}, set(re.findall(r"[a-z0-9]+", norm(q)))
    mine = [c for c in how.get("only") or [] if c[1] == "=" and str(c[0]).lower() not in typed and not all(set(re.findall(r"[a-z0-9]+", norm(str(v)))) <= plain for v in c[2])]
    if not mine or how.get("agg") != "count":
        return []
    c = next((x for x in mine if kpis.is_state(x)), mine[0])
    others = [x for x in how["only"] if x is not c]
    got = read_named(a.username, [(ident, [c[0]], {"agg": "count", "part": [], "only": others})], Shared(t.window, a.now, where=dict(t.where)), min(10.0, a.until - time.monotonic()) if a.until else 10.0)
    if not got or any(r.state == "unknown" and r.status != "empty" for r in got):
        return []                                              # (it could not be read: nothing is said of it)
    lines = sorted((x for r in got for x in r.lines if x.value), key=lambda x: -(x.value or 0))
    if not lines and a._alive is not None:
        return []                                              # (its index has ended: said, with the one that goes on)
    if not lines:
        what = " \u00b7 ".join([*(f"{k} = {v}" for k, v in t.where.items()), *(f"{x[0]} {x[1]} {' / '.join(map(str, x[2]))}" for x in others)])
        a._form_first = [*a._form_first, a._say("no_record", what=f" ({what})" if what else "", field=c[0])]
        return []
    failed = [x.name for x in lines if kpis.went_wrong(x.name) == "failed" and x.name not in c[2]] if any(kpis.went_wrong(str(v)) == "failed" for v in c[2]) else []
    if failed:
        said, c[2] = f"{c[0]} = {' / '.join(map(str, c[2]))}", failed
        a._form_first = [*a._form_first, a._say("read_instead", was=said, field=c[0], value=" / ".join(failed))]
        return a._read(t)
    more = sum(r.more for r in got) + max(0, len(lines) - 5)
    a._form_notes = [*a._form_notes, a._say("holds_now", field=c[0], some=", ".join(f"{x.name} ({x.value:,.0f})" for x in lines[:5]) + (a._say("and_more", n=f"{more:,}") if more else ""))]
    return []


# --------------------------------------------------------------------------------------------- #
# figures are asked, or a page
# --------------------------------------------------------------------------------------------- #
_OF_A_PAGE = re.compile(r"\b(?:who|whom|contact\w*|call|escalat\w*|procedure|runbook|how (?:do|can|should|to)\b|what (?:is|are|does|do) (?:the |an? )?(?:\w+ )?(?:mean\w*|purpose|role|rule|definition|procedure)|"
                        r"explain|describe|documentation|wiki|page|qui|contacter|appeler|procedure|comment (?:faire|on)|explique\w*|que veut dire|signifie)\b")


def asks_data(a: Any, q: str) -> bool:
    """Figures or records are asked: a condition on a field, fields to show or that were explained, a date, a number of something. "Whom do I call for the grid?" asks a page."""
    plain = norm(q)
    if not a._data_wanted() or not a.sources():
        return False
    if stated.conditions(q) or a._explained or a._show:
        return True
    if _OF_A_PAGE.search(plain):
        return False
    from supagent.light.agent import COUNTED

    return W.read(q, a.now, a.french) is not None or COUNTED.search(plain) is not None or asking.DIRECT.search(plain) is not None or resources.about(a._own_words(q), False) is not None


def not_read(a: Any, q: str, said: str) -> str:
    """Why no figure is given: what was looked at, what was refused; then where the pages speak of it, one line."""
    out = [said]
    looked = next((s["args"]["sources"] for s in reversed(a.trace) if s.get("tool") == "plan" and (s.get("args") or {}).get("sources")), [])
    if looked and not a._silent:                               # (the LLM did not answer: nothing was looked at)
        out.append(a._say("looked_in", what=", ".join(looked[:5])))
    if a._faults and not a._silent:
        out.append(a._say("refused_form", why=a._faults[-1][:240]))
    found = pages.find(pages.names_in(q), a._own_words(q), own=True)
    if found:
        out.append(a._say("pages", what=pages.sources(found)))
    return "\n\n".join(out)


def same_of(a: Any, q: str) -> str:
    """"And for srv-4?" after "I do not know srv-3": what was asked of srv-3, of srv-4."""
    before = a.last.get("unheard") or {}
    names = a._precise(q) if before.get("q") and before.get("name") else []
    if len(names) != 1 or a._own_words(q, names):
        return q
    a._anew = False
    return str(before["q"]).replace(str(before["name"]), names[0])


def by_code(a: Any, q: str, words: list[str], cards: list[asking.Card], by: list[str], defined: list[str]) -> Any:
    """The form, when the LLM gave none that can be read: only for a number of records, of a source that has every field that is typed or explained."""
    from supagent.light import several

    if a._aggregate(q) is not None:
        return None
    typed = stated.conditions(q)
    more = [n for x in a._explained for n, _a, _b in stated._spoken(x, stated.fields(finder.index()))]
    if not typed and not more:
        return None
    some = [c for c in cards if c.kind == "index" and {n.lower() for n in more} <= {f.lower() for f in c.fields}] or cards
    rest = stated.without(q)
    name = " ".join(dict.fromkeys(w for w in re.findall(r"[^\W\d_]+", rest) if finder.stem(norm(w)) in words))[:60]
    conditions = [s.text for s in typed]
    if not conditions:
        held = [(k, v) for k, v in a._where(finder.index().places(q, a.sources())).items()]
        conditions = [f"{f}={v}" for k, v in held for f in [asking.held(k, some[0])] if f] if some else []
    got = several.by_code(rest if name else q, name or q[:60], conditions, by[0] if by else "", some, defined)
    if got is not None:
        log.info("supagent: light: the form made by the code: %s", conditions)
    return got

