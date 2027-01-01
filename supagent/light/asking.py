"""(0.15.0) A question that no dashboard answers, asked of the data themselves: the indices (osagg: SQL on OpenSearch) and the
metrics (promagg: Prometheus, Mimir). How to ask is settled before anything is asked:

1. the code finds the few sources the question is about, among all the names learned: an index with its fields, a metric with
   its labels, their units and their values, what the panels near the question read, what the team's catalog says of these words;
2. the LLM sees these cards and, for the kinds of sources among them only, how each is asked. It fills in one small form: the
   source, the calculation, the conditions, what to split by, the period. It never writes SQL or PromQL;
3. the code checks the form against what the source really holds (a wrong field or value is said once, with the right ones),
   writes the query (measures.py), has osagg explain it before it runs (EXPLAIN: aggregated by OpenSearch, never documents
   brought back one by one), runs it for the period and for the usual ones, and compares.

A follow-up ("and yesterday?", "only for RISK") needs no LLM: the form is kept with the answer."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from superset import db

from supagent.knowledge import roles
from supagent.knowledge.words import norm
from supagent.light import finder, setting

SAID = {"avg": "average", "sum": "sum", "max": "maximum", "min": "minimum"}      # a calculation as people write it (the forms, the pages, the titles)
WRITTEN = {v: k for k, v in SAID.items()}                                         # and as the queries do

log = logging.getLogger(__name__)
SOURCES = 4                # cards given to the LLM
STOPPED = dt.timedelta(days=3)      # without a record for so long when it was learned: this index had stopped
FIELDS = (12, 9, 6, 5)     # fields or labels of the first card, of the second, of the others
VALUES = 6                 # values shown of a field
SHOWN = (180, 100)         # characters of the description beside the name of the first source, of the others; the rest, when it says something of the question: _own_texts
LEAST, LOW = 0.45, 0.12    # a source is offered from this part of the best one's score, and from this score

NUMBER = {"long", "integer", "short", "byte", "double", "float", "half_float", "scaled_float", "unsigned_long", "bigint", "int"}
DATE = {"date", "date_nanos", "timestamp", "datetime"}
WORD = {"keyword", "boolean", "ip", "constant_keyword", "wildcard", "text", "string", ""}

CALCULATE = ["count", "share", "average", "sum", "maximum", "minimum", "p95", "median", "distinct", "per_second"]

DIRECT = re.compile(r"\b(?:osagg|promagg|promql|prometheus|mimir|opensearch|elasticsearch|sql|index|indexes|indices|raw data|directly|without (?:a |the )?dashboards?|"
                    r"donnees brutes|directement|sans (?:les? )?tableaux?(?: de bord)?)\b")
SAID_DIRECT = {finder.stem(w) for w in "osagg promagg promql prometheus mimir opensearch elasticsearch sql index indexes indices raw directly without query request "
               "brutes directement sans requete interroge interroger "
               "share percent percentage average mean median total sum number count top highest lowest most least maximum minimum "      # (what to calculate, not of what)
               "pourcentage moyenne mediane somme nombre maximum minimum p50 p90 p95 p99 percentile centile".split()}


class Wrong(ValueError):
    """The form asks for what the source has not: said to the LLM once, with what there is."""


@dataclass
class Card:
    """A source the question may be about, as the LLM sees it."""
    key: str                                                 # S1
    kind: str                                                # index | metric
    ident: int                                               # supagent_object id
    name: str
    source: int
    text: str = ""
    fields: dict[str, str] = field(default_factory=dict)     # name -> number | word | date (a label is a word)
    values: dict[str, list[str]] = field(default_factory=dict)
    whole: dict[str, bool] = field(default_factory=dict)     # all its values are known
    idents: dict[str, int] = field(default_factory=dict)     # field -> supagent_object id
    metric_type: str = ""
    units: dict[str, str] = field(default_factory=dict)      # (0.17.0) number field -> its unit, when it was learned
    said: str = ""                                           # (0.19.0) its description, whole
    docs: float = 0.0                                        # its records, and the panels of the team that read it: which one of two is the main one
    shown: int = 0
    timed: str = ""                                          # (0.20.1) the field that dates its records: the program reads the dates
    many: dict[str, int] = field(default_factory=dict)       # (0.20.1) field -> how many values it has, when it was learned
    codes: dict[str, str] = field(default_factory=dict)      # (0.20.0) field -> what somebody wrote that its codes mean: "0 = OK, 2 = failed"
    of_others: frozenset[str] = frozenset()                  # (0.22.0) its fields that bear the name of another application than the one of the question
    notes: dict[str, str] = field(default_factory=dict)      # (0.20.0) field -> what somebody wrote of it in the catalog, whole
    full: dict[str, float] = field(default_factory=dict)     # (0.22.0) field -> the percent of the records that have it, when few have
    roles: dict[str, str] = field(default_factory=dict)      # (0.22.0) field -> what it is (knowledge.roles): state, code, text, identifier...
    over: dt.date | None = None                              # (0.22.0) its records end before the period that is asked
    keys: set[str] = field(default_factory=set)              # (0.19.0) the fields with one value for each record: RUN_ID, a JOB_ID of one run. They name nothing


_NOT_ONE = re.compile(r"object|nested|geo_|binary|flattened|vector|rank_feature|percolator|completion|join|histogram|array|json|struct|map\b|blob|bytea")


def kind_of(data_type: Any) -> str:
    """"number", "date" or "word" of a field; "": it holds no single value. (0.20.1) A type that is not known is a word: the fields that the connector computes are `varchar`, and none
    of them could be asked, because a list of types did not have this one."""
    t = re.sub(r"\s*\(.*", "", str(data_type or "").lower()).strip()
    if t in NUMBER or t in ("decimal", "numeric", "real", "tinyint", "smallint", "int64", "int32", "float64", "float32"):
        return "number"
    if t in DATE or t.startswith("timestamp"):
        return "date"
    return "" if _NOT_ONE.search(t) else "word"


def words_asked(words: list[str]) -> list[str]:
    return [w for w in words if w not in SAID_DIRECT]


# --------------------------------------------------------------------------------------------- #
# 1. the sources of the question
# --------------------------------------------------------------------------------------------- #
def cards(q: str, words: list[str], sources: set[int], allowed: Callable[[int], bool], first: list[Any] = (), least: float = LEAST, before: list[int] = (), near: list[Any] = (),
          most: int = SOURCES, also: Iterable[str] = (), since: dt.datetime | None = None) -> list[Card]:
    """The sources a question is about, the best first (finder.Index.rank): by its words, by the values it names, and by meaning.
    `first`: the metrics or indices the question names, before all others. `least`: the part of the best one's score a source must have.
    `also`: these indices and no other. `before`: what the last answer of the chat read, always among them: the question may be about it (0.16.1). `near`: what a panel with
    these words reads: it comes first, and hides no other (0.17.0). `since`: the start of the period; an index whose data had ended before it comes after the others (0.19.0)."""
    from supagent.models import KObject

    ix, words = finder.index(), list(dict.fromkeys(words_asked(words)))[:12]
    plain = norm(q)
    words += [w for w in dict.fromkeys(finder.stem(x) for x in re.findall(r"[a-z0-9]+", plain)) if w in finder.ASKING and w in ix.index_words and w not in words]      # "the reports", of an index of reports
    meant = set(words) | {finder.stem(x) for w in words for x in finder.others(w)}      # (0.16.1) "échecs" is the value FAILED too
    named = ix.places(q, sources)
    marked: dict[tuple[int, str, str], set[str]] = defaultdict(set)         # a source -> its fields the question speaks of
    said: dict[tuple[int, str, str], list[str]] = defaultdict(list)         # -> the values it writes
    for value, found in named.items():
        for how, source, name, parent, _v in found:
            key = (source, "index" if how == "field" else "metric", parent)
            marked[key].add(name)
            said[key].append(value)
    if not words and not named and not first and not before and not near and not also:
        return []
    ranked = ix.rank(words, named, sources, finder.by_meaning(q, 8) if words or named else [], 12) if (words or named) and not also else []
    own = [(h.source, "metric", h.name) if h.kind == "metric" else (h.source, "index", h.parent if h.kind == "field" else h.name) for h in [*near, *first]]
    for h in [*near, *first]:
        if h.kind == "field":
            marked[(h.source, "index", h.parent)].add(h.name)
    by_field = {(h.source, "index", h.parent) for h in [*near, *first] if h.kind == "field"} - {(h.source, "index", h.name) for h in [*near, *first] if h.kind == "index"}
    if len(by_field) > 1:                                      # (0.22.0) five indices have ERROR_DESCRIPTION: the one of the jobs of X first, not the first ones that were learned
        at_ = {(s, k, n): i for i, (s, k, n, _v) in enumerate(ix.rank(words, named, sources, [], 60))}
        order = iter(sorted((x for x in dict.fromkeys(own) if x in by_field), key=lambda x: at_.get(x, 99)))
        own = [next(order) if x in by_field else x for x in dict.fromkeys(own)]
    own += [(s, "index", n) for n in also for s in sorted(sources) if (s, "index", n) in ix.place_at]      # (0.19.0) these ones only
    top = ranked[0][3] if ranked else 0.0
    told = {t.lower() for line in definitions(words) for t in re.findall(r"[A-Za-z_][\w@.]*", line)}      # the fields the team's definitions name
    out: list[Card] = []
    seen: set[tuple[str, str]] = set()
    turns, late = [*own, *((s, k, n) for s, k, n, v in ranked if v >= max(LOW, least * top))], set()
    for at, (source, kind, name) in enumerate(turns):          # (`turns` grows by the ended ones, put at the end once)
        if len(out) >= most:
            break
        if (kind, name.lower()) in seen or source not in sources:             # the same metric in two databases: the first one
            continue
        o = db.session.query(KObject).filter_by(source_id=source, kind=kind, name=name).filter(KObject.gone_at.is_(None)).first()
        if o is None:
            continue
        key = (source, kind, name)
        if (at >= len(own) or len(by_field) > 1 and key in by_field) and key not in late and ended(o.stats, since):
            late.add(key)
            turns.append(key)
            continue
        seen.add((kind, name.lower()))
        card = _card(f"S{len(out) + 1}", o, marked[key], said[key], meant, told, since)
        if card is not None:
            out.append(card)
    for o in db.session.query(KObject).filter(KObject.id.in_(list(before)), KObject.gone_at.is_(None)) if before else ():
        if o.kind == "field":
            o = db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).filter(KObject.gone_at.is_(None)).first()
        if o is None or o.source_id not in sources or (o.kind, o.name.lower()) in seen:
            continue
        seen.add((o.kind, o.name.lower()))
        card = _card(f"S{len(out) + 1}", o, set(), [], meant, told)
        if card is not None:
            out.append(card)
    return out


def ended(stats: Any, since: dt.datetime | None) -> dt.date | None:
    """(0.19.0) The day of the last record of an index that had stopped before this date: its period was learned days after its last record. None: it goes
    on, or nobody knows."""
    span, seen = (stats or {}).get("time_range") or [], str((stats or {}).get("profiled_on") or "")
    try:
        last, day = dt.date.fromisoformat(str(span[1])[:10]), dt.date.fromisoformat(seen[:10])
    except (ValueError, IndexError, KeyError, TypeError):
        return None
    return last if since is not None and last + STOPPED < since.date() and last + STOPPED <= day else None


def _of_others(rows: list[Any], said: Iterable[str]) -> tuple[frozenset[str], frozenset[str]]:
    """(0.22.0) (the fields that bear the name of another thing than the one that is named, those that bear its name): an index that many applications write has ORCHID_STEPS.load.duration beside
    TULIPS_STEPS.load.duration, by hundreds. Asked of ORCHID, those of TULIPS are empty, and they took the place of the others in what the LLM reads, and in what was asked back."""
    from supagent.light import hosts
    from supagent.light.entities import is_thing

    low, mine, others = {str(v).lower() for v in said}, set(), set()
    for f in rows:
        values = {str(v).lower() for v in (f.stats or {}).get("values") or []}
        if values & low and is_thing(f.name) and not hosts.is_server(f.name):
            mine |= values & low
            others |= values - low
    others = {v for v in others - mine if len(v) >= 3 and v.isalnum() and not v.isdigit()}
    if not others:
        return frozenset(), frozenset()
    named = {f.name: set(re.findall(r"[a-z0-9]+", f.name.lower())) for f in rows}
    return frozenset(n for n, t in named.items() if t & others and not t & mine), frozenset(n for n, t in named.items() if t & mine)


def _card(key: str, o: Any, marked: set[str], said: list[str], words: set[str], told: set[str], since: dt.datetime | None = None) -> Card | None:
    """`said`: the values the question writes; `words`: its words ("failed" is the value FAILED of a status); `told`: the names the
    team's definitions write."""
    from supagent.light.measures import labels_now
    from supagent.models import KObject

    c = Card(key, o.kind, o.id, o.name, o.source_id, metric_type=str(o.metric_type or ""), said=str(o.description or o.backend_help or ""),
             docs=float(d) if isinstance(d := (o.stats or {}).get("docs"), (int, float)) else 0.0, shown=len(finder.index().used.get(f"{o.kind}:{o.name}".lower(), ())))
    rows = db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == ("field" if o.kind == "index" else "label"),
                                            KObject.parent == o.name, KObject.gone_at.is_(None)).all()
    time_field = (o.stats or {}).get("time_field")
    c.timed, c.over = str(time_field or ""), ended(o.stats, since)
    lines: list[tuple[tuple, str]] = []
    c.of_others, its_own = _of_others(rows, said) if o.kind == "index" else (frozenset(), frozenset())
    own = words - set(finder.name_tokens(o.name))              # (0.18.0) "the duration of the jobs", of an index of jobs: its field of a duration, before the ones that also speak of jobs
    for f in rows:
        kind = "word" if o.kind == "metric" else kind_of(f.data_type)
        if not kind or f.name == "le" or f.name.startswith("__"):      # (__tenant_id__: of the storage, not of the thing measured)
            continue
        stats = f.stats or {}
        values = [str(v) for v in stats.get("values") or []] or (["true", "false"] if str(f.data_type or "").lower() == "boolean" else [])      # (0.19.0) nothing to learn of it: LATE is yes or no
        many = stats.get("cardinality") or (2 if str(f.data_type or "").lower() == "boolean" else None)
        many = int(many) if isinstance(many, (int, float)) or str(many or "").isdigit() else None
        c.fields[f.name], c.idents[f.name] = kind, f.id
        c.values[f.name] = values
        if f.unit:
            c.units[f.name] = str(f.unit)
        if f.description and str(f.description_source or "") == "curated":
            c.notes[f.name] = str(f.description)
            if len(_CODES.findall(str(f.description))) > 1:
                c.codes[f.name] = " ".join(str(f.description).split())[:TOLD]
        c.whole[f.name] = bool(values) and many is not None and many <= len(values)
        if o.kind == "index" and _is_key(f.name, stats, many or 0, (o.stats or {}).get("docs")):
            c.keys.add(f.name)
        if many is not None:
            c.many[f.name] = many
        its = roles.role(f.name, f.data_type, stats, o.stats, str(f.unit or "")) if o.kind == "index" else None
        named = f.name in marked or f.name.lower() in told
        if its is not None:
            c.roles[f.name] = its.key
            if its.rare is not None:
                c.full[f.name] = its.rare
        if kind == "date" or o.kind == "index" and str(f.data_type or "").lower() not in WORD | NUMBER and f.name not in marked and f.name.lower() not in told and not set(finder.name_tokens(f.name)) <= words:
            continue                                           # (0.20.1) (a field that the connector computes: it can be asked; shown when it is named)
        low = {v.lower() for v in said}
        if f.name in c.of_others and f.name.lower() not in told:
            continue
        if its is not None and its.key in ("empty", "epoch") and not named:
            continue                                           # (0.22.0) (no record has it; a date written as a number: the program reads the dates)
        hit = [v for v in values[:200] if v.lower() in low and f.name in marked or (len(v) > 2 and finder.stem(norm(v)) in words)]
        shown = (hit + [v for v in values if v not in hit and v.strip()])[:VALUES if (many or 0) <= 30 else 2]
        sort = SORTS.get(its.key, "") if its is not None else ""
        few = f": {', '.join(map(str, (stats.get('few') or [])[:VALUES]))}" if its is not None and its.key == "code" and kind == "number" else ""
        text = f.name + (f" (number{f', {f.unit}' if f.unit else ''}{sort}){few}" if kind == "number" else " (text, only to show)" if its is not None and its.key == "text" else f" (word{f', {many} values' if many else ''}{sort})") + (
            ": " + ", ".join(v[:40] for v in shown) + ("..." if (many or len(values)) > len(shown) else "") if shown and kind == "word" else
            f": {' '.join(str(f.description).split())[:60]}" if f.description and f.name in marked else "")
        near = own & set(finder.name_tokens(f.name))
        rare = f.name in c.full and not named and len(near) < 2 and not (f.name in its_own and near)      # (0.22.0) one step of one job in a hundred has it: after the fields that say something of every record
        rank = (rare, not hit, not near, f.name not in marked and f.name.lower() not in told and not words & set(finder.name_tokens(f.name)), kind == "word" and not 1 < (many or 99) <= 60, kind == "word" and not values, f.id)
        lines.append((rank, text))
    if o.kind == "metric":
        for x in ((o.stats or {}).get("labels") or []) or ([] if c.fields else labels_now(o)):       # known by its name only
            if x != "le" and x not in c.fields and not str(x).startswith("__"):
                c.fields[str(x)] = "word"
                lines.append(((True, True, True, True, True, 0), str(x)))
    if o.kind == "index" and not c.fields:
        return None
    said_ = " ".join(str(o.description or o.backend_help or "").split())[:SHOWN[key != "S1"]]
    head = f"{key}: " + (f"index {o.name}" if o.kind == "index" else f"metric {o.name} ({o.metric_type or 'type not known'}{f', {o.unit}' if o.unit else ''})")
    size = ", ".join(x for x in (f"{c.docs:,.0f} records" if c.docs else "", f"read by {c.shown} panel{'s' if c.shown > 1 else ''} of the team" if c.shown else "") if x)
    c.text = head + (f" ({size})" if size else "") + (f". {said_}" if said_ else "") + (f" Dated by {time_field}." if time_field else "") + (
        f" Its records end on {c.over}." if c.over else "") + "\n  " + (
        "fields: " if o.kind == "index" else "labels: ") + ("; ".join(t for _r, t in sorted(lines, key=lambda x: x[0])[:FIELDS[min(int(key[1:]), len(FIELDS)) - 1]]) or "none")
    return c


# what the LLM is told of a field beside "word" or "number", for those that are easily taken for something else
SORTS = {"code": ", a code", "identifier": ", names one record", "day": ", a day", "planned": ", a date to come"}


def goes_on(got: dict[str, Any], some: list[Card], q: str) -> Card | None:
    """(0.22.0) The index that the LLM chose has no record since before the period, and another one here has all the fields that are asked and goes on: the copy of last month beside the index
    of today. None: this one goes on, the question names it, or no other one is the same."""
    card, how = got["card"], got["measure"][2]
    if card.over is None or card.name.lower() in q.lower():
        return None
    used = {*got["measure"][1], *(c[0] for c in [*(how.get("only") or []), *(how.get("part") or [])]), *(how.get("show") or []), *(n for n, i in card.idents.items() if i == got["measure"][0])} - {""}
    own = {f.lower() for f in card.fields}
    near = [c for c in some if c.kind == "index" and c is not card and c.over is None and {u.lower() for u in used if not u.startswith("@")} <= {f.lower() for f in c.fields}
            and len(own & {f.lower() for f in c.fields}) >= 0.8 * len(own)]
    return near[0] if len(near) == 1 else None


def one_field_each(only: list[list[Any]], card: Card, q: str) -> list[list[Any]]:
    """(0.22.0) A value written once in the question is one condition, of the field that the records have. Seen: APPLICATION = X and the category of one step of one job = x, both at once: no
    record is so. A field that the question itself types stays."""
    from supagent.light import stated

    typed = {s.name.lower() for s in stated.conditions(q)} if q else set()
    strength = lambda f: (f.lower() in typed, card.full.get(f, 100.0), -f.count("."))
    out: list[list[Any]] = []
    for c in only:
        if c[1] == "=" and len(c[2]) == 1 and card.kind == "index" and c[0].lower() not in typed:
            v = str(c[2][0])
            of = [x for x in only if x is not c and x[1] == "=" and len(x[2]) == 1 and str(x[2][0]).lower() == v.lower() and len(re.findall(rf"(?<!\w){re.escape(v)}(?!\w)", q or "", re.I)) < 2]
            if any(strength(x[0]) > strength(c[0]) for x in of):
                continue
            if c[0] in card.full and not of:                   # (the field of a few records alone, and another one of nearly all of them has this value)
                better = [(f, x) for f, values in card.values.items() if f not in card.full for x in values if x.lower() == v.lower()]
                if len(better) == 1:
                    c = [better[0][0], "=", [better[0][1]]]
        if c not in out:
            out.append(c)
    return out


def held(name: str, card: Card) -> str | None:
    """The field of this source that names the same things as this label or word: "server" and `node` are NODE here. None: it has none."""
    from supagent.light.measures import _alike
    from supagent.light.several import akin

    words = [f for f, k in card.fields.items() if k == "word"]
    return next((f for f in words if f.lower() == name.lower()), None) or akin(name, card) or _alike(name, words) or _alike(name.rstrip("s"), words) or alone(name, words)


def alone(name: str, fields: Iterable[str]) -> str | None:
    """(0.19.0) The one field that holds this word, whatever is around it: STATUS_INFO for "status" or "statut", SALES_REGION for "region". JOB_TYPE is no "job"."""
    own = {finder.stem(t) for t in finder.name_tokens(next(iter(finder.english(norm(name))), name))}
    fit = []
    for f in fields if own else ():
        tokens = set(finder.name_tokens(f))
        if all(t in tokens for t in own) and not (tokens - own) & {"type", "kind", "status", "mode", "class", "categori"}:
            fit.append(f)
    return fit[0] if len(fit) == 1 else None


def card_of(o: Any) -> Card | None:
    """A source by itself, without a question."""
    return _card("S1", o, set(), [], set(), set())


TOLD = 240                                                   # characters of a definition given to the LLM, and as many again of the sentences after them that speak of the question
_CODES = re.compile(r"(?<![\w.-])([A-Za-z]{1,3}|\d{1,3})\s*(?:=|:|->|\u2192|\bmeans\b|\bis\b|\bfor\b|\best\b|\bveut dire\b)\s*[\"']?[A-Za-z]")


def _pieces(text: str) -> list[str]:
    return [" ".join(x.split()) for x in re.split(r"\n\s*\n|\n(?=\s*(?:[-*#|]|\d+[.)])\s)|(?<=[.;!?])\s+(?=[\"'(A-Z\u00c0-\u00dd-])", text) if x.strip()]


def _sentences(text: str, wanted: set[str], names: re.Pattern | None) -> str:
    """(0.20.0) What a long text says of the question: its beginning, as always, then the sentences after it that hold a word of the question or write a condition, the best first, in their order.
    Until 0.19.1 the text was cut after 240 characters: a filter written after them was never used."""
    flat = " ".join(text.split())
    if len(flat) <= TOLD:
        return flat
    pieces = _pieces(text)      # (a line that only goes on under another is no new sentence)
    starts = [sum(len(x) + 1 for x in pieces[:n]) for n in range(len(pieces))]
    first = [n for n, at in enumerate(starts) if at < TOLD]
    worth = [(2 * len(wanted & finder.every_token(p)) + (names is not None and names.search(p) is not None and CONDITION.search(p) is not None), -n) for n, p in enumerate(pieces)]
    more: list[int] = []
    for score, n in sorted(worth, reverse=True):
        if score and (-n not in first or -n == first[-1]) and sum(len(pieces[i]) + 1 for i in more) + len(pieces[-n]) <= TOLD:
            more.append(-n)
    if not more:
        return flat[:TOLD]
    begin = " ".join(pieces[i] for i in first if i not in more)
    begin = begin if len(begin) <= TOLD else begin[:TOLD].rsplit(" ", 1)[0] + " ..."      # (cut in a sentence: what follows is another one)
    return " ".join([begin, *(pieces[i] for i in sorted(more))]).strip()


def definitions(words: list[str], some: list[Card] = (), split: list[str] = (), most: int = 2) -> list[str]:
    """What the team's catalog says of these words: its rules, its guides, its formulas; the best two, in short. One word is enough for
    a rule that names a field of the sources ("revenue": STATUS PAID or DELIVERED); what the question splits by is not its subject.
    (0.20.0) Then the words of its glossary, its saved metrics and what the codes of a field mean (STATUS: 2 = failed), when the question says them whole."""
    from supagent.knowledge import catalog

    wanted, out = set(words_asked(words)), []
    wanted |= {finder.stem(x) for w in wanted for x in finder.others(w)}      # (0.18.0) "commandes": the rule on the orders
    wanted = wanted - {finder.stem(norm(s)) for s in split} or wanted
    held = {f for c in some for f in c.fields} | {c.name for c in some}
    names = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(x) for x in sorted(held)) + r")(?![\w-])") if held else None
    strange = _strange(words_asked(words), some) & wanted
    for e in [*catalog.rules(), *catalog.guides(), *catalog.formulas()]:
        text = str(e.get("text") or "")
        own = finder.every_token(f"{e.get('title')} {text}")
        n = len(wanted & own) + len(wanted & finder.every_token(str(e.get("title") or "")))
        linked = n > 0 and names is not None and names.search(text) is not None
        if linked or n >= max(1, min(2, len(wanted))):
            out.append((-len(strange & own), -n - linked, f"- {e.get('title')}: {_sentences(text, wanted, names)}"))
    rules, terms = sorted(out), _words_told(wanted, some, held)
    of_these = _own_texts(wanted, strange, some)
    first = [t for k, _n, t in rules if k] + [t for t in terms if strange & finder.every_token(t)] + [t for k, t in of_these if k]      # (0.20.0) what explains a word that no source has: "heavy", "abandoned"
    return list(dict.fromkeys([*first[:most + 1], *[t for _k, _n, t in rules][:most], *terms[:most], *(t for _k, t in of_these[:most])]))


def _strange(words: list[str], some: list[Card]) -> set[str]:
    """(0.20.0) The words of the question, and what else they are called, that no name, field or value of these sources says: only a definition can. "Heavy jobs": heavy. Every rule
    speaks of the jobs, and the one that says what a heavy one is was the third."""
    if not some:
        return set()
    known_ = finder.index().subjects | {t for c in some for x in (c.name, *c.fields, *c.units.values(), *(v for vs in c.values.values() for v in vs)) for t in finder.name_tokens(str(x))}
    out: set[str] = set()
    for w in words:
        same = {w} | finder.family(w) | {x for x in finder.meaning(w) if finder.canonical(x) == finder.canonical(w)}
        if len(w) > 2 and not same & known_ and not re.search(r"\d", w):
            out |= same
    return out


_LIMITED = re.compile(r"(?<![\w.-])([A-Za-z_][\w.@-]*)\s*(?:=|!=|<>|>|<)")
_LIMITED_IN_WORDS = re.compile(r"(?<![\w.-])([A-Za-z_][\w.@-]*)\s+(?:is|in|not|est|vaut|above|below|over|under)\b")      # (the field as it is written: "the application is ..." is a sentence)


def _writes_a_limit(piece: str, fields: Iterable[str]) -> bool:
    """Whether a sentence writes a condition on one of these fields: "STATUS = LATE", "DURATION_S > 60", "STATUS is LATE"."""
    return any(_named(m, fields) for m in _LIMITED.findall(piece)) or any(m in fields for m in _LIMITED_IN_WORDS.findall(piece))


def filter_words(o: Any) -> set[str]:
    """(0.20.0) The words that the text of an index explains by a condition ("an abandoned job is STATUS = KILLED"): all its records are not what such a word means."""
    from supagent.models import KObject

    text = str(getattr(o, "description", "") or "")
    if o is None or o.kind != "index" or _LIMITED.search(text) is None and _LIMITED_IN_WORDS.search(text) is None:
        return set()
    fields = {n for (n,) in db.session.query(KObject.name).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == o.name, KObject.gone_at.is_(None))}
    its: tuple[set[str], set[str]] = (set(), set(finder.name_tokens(o.name)) | {t for f in fields for t in finder.name_tokens(f)})
    for p in _pieces(text):
        its[0 if _writes_a_limit(p, fields) else 1].update(finder.every_token(p))
    return its[0] - its[1]


def _own_texts(wanted: set[str], strange: set[str], some: list[Card]) -> list[tuple[int, str]]:
    """(0.20.0) [(whether it explains a strange word, a line)]: what the catalog says of these very sources and of their fields, after the few words that are shown of each one:
    the sentences that explain a word of the question, or that write a condition on a field. A filter written in the text of an index never reached the LLM."""
    out = []
    for c in some:
        for name, text in ((c.name, c.said), *((f"{f} of {c.name}", x) for f, x in c.notes.items() if f not in c.codes)):
            of_it, size, explains = [], 0, 0
            for p in _pieces(text) if name != c.name or len(" ".join(text.split())) > SHOWN[c.key != "S1"] else ():
                own = finder.every_token(p)
                k = len(strange & own)
                if (k or name == c.name and _writes_a_limit(p, c.fields)) and size + len(p) <= TOLD:
                    of_it.append((k, p))
                    size, explains = size + len(p), explains or k
            if of_it:
                out.append((-min(explains, 1), -len(wanted & {t for _k, p in of_it for t in finder.every_token(p)}), f"- {name}: {' '.join(p for _k, p in of_it)}"))
    return [(-k, t) for k, _n, t in sorted(out)]


_WRITTEN_AS = re.compile(r"(?<![\w.-])([A-Za-z_][\w.@-]*)\s*(?:=|==)\s*['\"\u2018\u201c]?([\w.-]+)")


def _can_be(text: str, some: list[Card]) -> bool:
    """Whether what a text writes, STATUS = LATE, can be true in one of these sources: "late" is explained for the reports, not for the orders, whose STATUS is never LATE."""
    its = [(f, v) for f, v in _WRITTEN_AS.findall(text)]
    return not its or not some or any((name := _named(f, c.fields)) and (not c.whole.get(name) or v.lower() in {str(x).lower() for x in c.values.get(name) or []}) for c in some for f, v in its)


def _words_told(wanted: set[str], some: list[Card], held: set[str]) -> list[str]:
    from supagent.knowledge import catalog

    out = []
    for t in catalog.terms():
        if t["of"] and t["of"] not in held:
            continue
        for title in re.split(r"\s*/\s*", t["title"]):      # ("position date / business date": two names of one thing)
            own = set(finder.name_tokens(title)) - finder.ASKING or set(finder.name_tokens(title))
            if own and all(finder.meaning(w) & wanted for w in own) and _can_be(t["text"], some):
                condition = bool(CONDITION.search(t["text"]))
                out.append((not condition, -len(own), f"- {t['title']}: {_sentences(t['text'], wanted, None)}"))
                break
    for c in some:
        for f, said in c.codes.items():
            if wanted & (finder.every_token(said) | {w for t in finder.every_token(said) for w in finder.meaning(t)}):
                out.append((False, 0, f"- {f} of {c.name}: {said}"))
    return [x for *_o, x in sorted(out)]


# --------------------------------------------------------------------------------------------- #
# 2. the form
# --------------------------------------------------------------------------------------------- #
_QUOTED = r"""['"\u2018\u2019\u201c\u201d]([^'"\u2018\u2019\u201c\u201d]{1,60})['"\u2018\u2019\u201c\u201d]"""
_IN = re.compile(rf"(?<![\w-])([\w.@-]+)\s+(not\s+)?in\s*\(\s*({_QUOTED}(?:\s*,\s*{_QUOTED})*)\s*\)", re.I)
_IS = re.compile(rf"(?<![\w-])([\w.@-]+)\s*(==|=|!=|<>)\s*{_QUOTED}")


def as_form(defined: list[str]) -> list[str]:
    """(0.18.0) The conditions of the team's rules, written as the form writes them: CHANNEL <> 'TEST' is CHANNEL!=TEST. A model copies what it
    reads; a quote inside a JSON text has to be escaped, and a local model gets lost there (measured: 2 forms of 3 broken, for none)."""
    out = []
    for line in defined:
        line = _IN.sub(lambda m: f"{m[1]}{'!=' if m[2] else '='}{'|'.join(re.findall(_QUOTED, m[3]))}", line)
        line = _IS.sub(lambda m: f"{m[1]}{'!=' if m[2] in ('!=', '<>') else '='}{m[3]}", line)
        out.append(line)
    return out


def definitions_of_each(parts: list[list[str]], words: list[str], some: list[Card], split: list[str], most: int = 6) -> list[str]:
    """(0.18.0) What the team says of each figure of a question: the best two of each one. The best two of the whole question were all on its
    first figure, and "failed jobs and orders" counted the test orders."""
    found = [definitions(p, some, split) for p in (parts if len(parts) > 1 else [])] + [definitions(words, some, split)]
    return list(dict.fromkeys(line for rank in range(2 if len(found) > 2 else 4) for lines in found for line in lines[rank:rank + 1]))[:most]      # (0.20.0) one figure: its rules, then the words of the glossary and the texts of its sources


CONDITION = re.compile(r"(?<![\w-])([\w.@-]+)\s*(?:=|==|!=|<>)\s*['\"\u2018\u2019]([^'\"\u2018\u2019]{1,60})['\"\u2018\u2019]")


def forgotten(forms: list[dict[str, Any]], defined: list[str]) -> str:
    """The definition given that writes a condition on a field of the source (STATUS = 'CANCELLED') of which the form says nothing:
    a local model reads the rule one time and not the other. "": none, the forms are as the rules say, or name their fields."""
    for f in forms:
        said = {c[0] for c in f["only"]} | set(f["measure"][1])
        for d in defined:
            if any((name := _named(m.group(1), f["card"].fields)) and name not in said for m in CONDITION.finditer(d)) and not any(
                    _named(m.group(1), f["card"].fields) in said for m in CONDITION.finditer(d)):
                return d.lstrip("- ")
    return ""


CALCULATES = {finder.stem(w) for w in "rate rates ratio taux part parts proportion latency duration duree time temps speed vitesse level niveau size taille amount montant value valeur volume".split()}


def unsaid(q: str, forms: list[dict[str, Any]], spoken: str = "") -> dict[str, list[tuple[str, str]]]:
    """(0.18.0) {a word of the question: the (field, value) of the source it names} when no form uses it: "the servers with the most
    failures" asked without STATUS = FAILED counts everything. Only words that are values here, and no subject ("job", "order").
    `spoken`: the words of the figures known without the LLM: they are said already, by those."""
    from supagent.light import stated
    from supagent.light.steps import refused

    ix, bare = finder.index(), stated.nameless(q)              # (0.20.1) ("the runs by ERROR_CATEGORY": the "error" of this name was read as STATUS = FAILED)
    others_say = {finder.stem(w) for w in finder.words_of(spoken)}
    no = re.search(r"\b(?:not|no|without|except\w*|exclud\w*|other than|sans|hors|sauf|pas|aucune?)\b|n't\b", norm(q)) is not None
    used = {(c[0], v.lower()) for f in forms for c in f["only"] if c[1] != "!=" or no for v in c[2]}      # ("cancelled orders" are not STATUS != CANCELLED)
    out: dict[str, list[tuple[str, str]]] = {}
    for w in dict.fromkeys(words_asked(finder.words_of(without_limit(bare)))):
        meant = {w} | {finder.stem(x) for x in finder.others(w)}
        if not meant & ix.said_values or meant & ix.subjects or meant & others_say:
            continue
        found = [(name, v) for f in forms for name, some in f["card"].values.items() if f["card"].fields.get(name) == "word" and name not in f["measure"][1]
                 for v in some[:200] if len(v) > 2 and finder.stem(norm(v)) in meant and (w not in CALCULATES or re.search(rf"\b{re.escape(v)}\b", q))]      # "the failure rate" is not RATES
        found = [(n, v) for n, v in found if not refused(q, v)]      # ("failed and not SUCCESS": never put in)
        said = " ".join(norm(f"{c[0]} {v}") for f in forms for c in f["only"] if c[1] != "!=" or no for v in c[2])
        if found and not any((n, v.lower()) in used for n, v in found) and not any(m in said for m in meant):
            out[w] = list(dict.fromkeys(found))
    return out


def completed(q: str, forms: list[dict[str, Any]], spoken: str = "") -> str:
    """The records of one figure are counted and one field alone has the word: its condition is put in. Else what to tell the LLM; "": nothing."""
    for w, found in unsaid(q, forms, spoken).items():
        if len(forms) == 1 and len(found) == 1 and forms[0]["measure"][2].get("agg") == "count":
            field, value = found[0]                            # ("in NORTH and SOUTH": one or the other, no record is in both)
            only = forms[0]["measure"][2]["only"]
            held = next((c for c in only if c[0] == field and c[1] == "="), None)
            condition = [field, "=", [*(held[2] if held else []), value]]
            forms[0]["measure"][2]["only"] = [c for c in only if c is not held] + [condition]
            forms[0]["only"] = [c for c in forms[0]["only"] if held is None or c != held] + [condition]
            continue
        return f"The question says \u201c{w}\u201d: " + " or ".join(f"{n}={v}" for n, v in found[:4])
    return ""


def _forms(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """The forms of an answer: the arguments of its tool calls."""
    out = []
    for c in (msg.get("tool_calls") or [])[:2]:
        args = (c.get("function") or {}).get("arguments")
        try:
            args = json.loads(args or "{}") if isinstance(args, str) else args
        except ValueError:
            continue
        if isinstance(args, dict):
            out.append(args)
    return out


def _named(name: Any, known: Any) -> str | None:
    low = {str(k).lower(): k for k in known}
    text = str(name or "").strip().strip("\"'`").lower()
    return low.get(text) or low.get(text.rsplit(".", 1)[-1])


TIME = {**dict.fromkeys(("ms", "millisecond", "milliseconde"), 0.001), **dict.fromkeys(("s", "sec", "second", "seconde"), 1.0), **dict.fromkeys(("m", "mn", "min", "minute"), 60.0),
        **dict.fromkeys(("h", "hr", "hour", "heure"), 3600.0), **dict.fromkeys(("d", "j", "day", "jour"), 86400.0)}
SIZE = {**dict.fromkeys(("b", "byte", "octet"), 1.0), **{f"{p}{end}": 1024.0 ** n for n, p in enumerate("kmgtp", 1) for end in ("b", "ib", "o", "io")}}      # (0.19.0) as the answers write them: 1 GiB for 1 GB
MANY = {"k": 1e3, "thousand": 1e3, "mille": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, "milliard": 1e9}
NUMBERS = {w: n for n, some in {0.5: "half", 1: "a an one un une", 2: "two deux", 3: "three trois", 4: "four quatre", 5: "five cinq", 6: "six", 7: "seven sept", 8: "eight huit", 9: "nine neuf", 10: "ten dix",
                              12: "twelve douze", 15: "fifteen quinze", 20: "twenty vingt", 30: "thirty trente", 45: "forty-five quarante-cinq", 60: "sixty soixante", 100: "hundred cent"}.items() for w in some.split()}
NUMBER_SAID = r"(?:half an?\b|une demi[- ]?|(?:" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")\b|\d(?:[\d.,]*\d)?)"
SAID_LIMIT = re.compile(r"\b((?:more|greater|longer|higher|bigger|larger|less|fewer|lower|shorter|smaller|older|newer|younger) than|above|below|under|over|at least|at most|exceed(?:s|ed|ing)?|plus d[e']|moins d[e']|au moins|au plus|"
                        r"(?:superieure?s?|inferieure?s?) a|au dela de|(?:au[- ]desso?us|en[- ]dessous) d[e']|sous(?: les?| la)?(?= \d)|vieux de|vieilles? de|depass\w+)\s*(" + NUMBER_SAID + r"\s?(%|[a-z\u20ac$]+)?)")
_ON_ITS_WAY = re.compile(r"(?:\b(?:has|have|had|was|were|is|are|went|goes?|gone|going|got|gets?|rose|climbed|passed|stayed|been|a|ont|est|sont|etait|etaient|ete|(?:mont|pass|rest)\w*)\s+)+$")      # ("went above 90%", "sont pass\u00e9s au-dessus de 90 %")


_TOOK = re.compile(r"\b(?:took|takes?|taken|taking|last(?:s|ed|ing)|ran|running|waited|waits|waiting)\s+$")      # (0.21.0) "took over 1h": no period
UNITS = {*TIME, *MANY, "%", "\u20ac", "$", "week", "month", "year", "semaine", "mois", "an"} | set("eur euro usd dollar gbp pound chf jpy yen percent pourcent pct b kb mb gb tb kib mib gib tib byte octet ko mo go to core coeur ms "
                                                                                             "celsius degree degre rps qps".split())


@dataclass
class Age:
    """How old the records are that the question asks for. `always`: "older than"; else only of what is under way ("open for more than 3 days")."""
    long: dt.timedelta
    said: str
    at: tuple[int, int]
    always: bool


_LONG_AGO = {"week": 7, "semaine": 7, "month": 30, "mois": 30, "year": 365, "an": 365}
_MORE = r"(?:more than|over|at least|longer than|plus d[e']|au moins)"
_AGE = re.compile(rf"\b(?:(?P<old>(?:older than|(?:plus )?(?:vieux|vieilles?|anciens?|anciennes?) (?:de|que)(?: plus de)?)\s*(?P<a>{NUMBER_SAID})\s*(?P<ua>[a-z]+)|{_MORE}\s*(?P<b>{NUMBER_SAID})\s*(?P<ub>[a-z]+)\s+old)|"
                  rf"(?P<since>(?:(?:for|since|depuis|de)\s+)?{_MORE}\s*(?P<c>{NUMBER_SAID})\s*(?P<uc>[a-z]+)))\b(?!\s+ago\b)")


def age_said(q: str) -> Age | None:
    """(0.19.1) "Older than 3 days", "open for more than a week": the records that began before that. "More than 3 days ago" is a period."""
    text = norm(q)
    m = _AGE.search(text)
    if m is None:
        return None
    n, unit = next((n, u) for n, u in ((m.group("a"), m.group("ua")), (m.group("b"), m.group("ub")), (m.group("c"), m.group("uc"))) if n)
    one = unit.rstrip("s") if unit.rstrip("s") in TIME or unit.rstrip("s") in _LONG_AGO else unit
    each = TIME.get(one) or _LONG_AGO.get(one, 0) * 86400.0
    number = NUMBERS.get(n.strip()) if n.strip() in NUMBERS else float(n.replace(",", ".")) if re.fullmatch(r"\d+(?:[.,]\d+)?", n.strip()) else 0.5 if n.startswith(("half", "une demi")) else None
    if not each or not number or each * number < 60:
        return None
    return Age(dt.timedelta(seconds=each * number), " ".join(text[m.start():m.end()].split()), m.span(), m.group("old") is not None)


def _limits(q: str) -> list[tuple[int, int, str]]:
    """(where it starts, where it ends, its amount as it is written) of each limit of the question."""
    text, out = norm(q), []
    for m in SAID_LIMIT.finditer(text):
        unit = (m.group(3) or "").rstrip("s") or (m.group(3) or "")
        if not (m.group(1) == "over" and (unit in TIME or unit in ("week", "month", "year")) and _ON_ITS_WAY.search(text[:m.start()]) is None and _TOOK.search(text[:m.start()]) is None) and not re.match(r"\s+ago\b", text[m.end():]):
            word = m.group(3) and m.group(3) not in UNITS and unit not in UNITS       # (0.18.0) "more than 90 killed jobs": killed is no unit
            out.append((m.start(), m.start(3) if word else m.end(), m.group(2)[:len(m.group(2)) - len(m.group(3))].rstrip() if word else m.group(2)))
            out[-1] = (out[-1][0], out[-1][0] + len(text[out[-1][0]:out[-1][1]].rstrip()), out[-1][2])
    return out


def limits_of(text: str) -> list[tuple[int, int, str]]:
    """(0.20.0) The limits of any text, a meaning said in the chat for one."""
    return _limits(text)


def limits_of_figure(q: str) -> list[tuple[int, int, str]]:
    """(0.19.1) The limits without the age: "older than 3 days" is no number of a figure (light.derived.older)."""
    age = age_said(q)
    return [x for x in _limits(q) if age is None or not age.always or x[0] >= age.at[1] or age.at[0] >= x[1]]


def limits_said(q: str) -> str:
    """(0.17.0) "more than one hour", "above 5000": what the question limits by a number. "": nothing. "over 24 hours" and "more than 3 days
    ago" are periods."""
    return ", ".join(" ".join(norm(q)[a:b].split()) for a, b, _n in _limits(q))


_TOGETHER = re.compile(r"\b(?:on|in|during|within) the same (?:day|night|hour|week|month|morning|minute)\b(?! (?:last|of|as|the|next|a)\b)|\bin a row\b|\bconsecutive(?:ly)?(?: \w+)?|\bback to back\b|\ble meme (?:jour|mois)\b(?! (?:que|de))|"
                       r"\b(?:only )?(?:on (?:a |any )?(?:week|working |business )days?|at (?:the )?weekends|on weekends|(?:during|in|outside(?: of)?|after) (?:business|working|office|opening) hours)\b|"
                       r"\b(?:en semaine\b(?!\s+\d)|(?:les )?jours ouvre\w*|(?:pendant |en dehors d)?(?:les |es )?heures (?:de bureau|ouvre\w*)|le week-?end(?=\W*$)(?<!ce week-end))|"
                       r"\bla meme (?:nuit|heure|semaine)\b(?! (?:que|de))|\bd'affilee\b|\b(?:fois|jours?|nuits?) de suite\b|\b\w+ consecuti\w+")


def together_said(q: str) -> str:
    """(0.19.1) "On the same day", "in a row", "on a weekday", "during office hours": which of the records, by their time, and no figure here can choose them. "": nothing of it."""
    m = _TOGETHER.search(norm(q.replace("\u2019", "'")))
    return m.group(0) if m else ""


_NEARLY = re.compile(r"\bover ?load\w*|\btoo (?:busy|loaded)\b|\bsurcharg\w*|\btrop charge\w*|\bsatur\w*|\brunning (?:out|low|short)\b|\b(?:close|near|nearly|almost|approach\w*|proches?|presque|pres)\b.{0,30}\b"
                     r"(?:limite?s?|max(?:imum)?|capacit\w*|full|quotas?|plafond|pleine?s?)\b|(?<!how )\bfull(?! (?:list|name|report|detail|text|day|week|month|picture|year)\w*)\b|\bpleine?s?\b")
_FULL = re.compile(r"\b(?:ran|run|went|runs|are|is|were|was|we|get|got) out\b|\bexhausted\b|\bmaxed out\b|\ba court\b|\bepuise\w*|"
                   r"\b(?:hit|hits|reach|reached|atteint\w*|atteindre)\b.{0,20}\b(?:limite?s?|max(?:imum)?|capacit\w*|quotas?|plafond)\b")
_IN_THE_RED = re.compile(r"\b(?:los(?:e|es|t|ing)|perdu\w*|perd|perdent)\b.{0,12}\b(?:money|cash|argent)\b|\b(?:negati[vf]\w*|in the red|dans le rouge|en perte)\b")
_ANY_OF = re.compile(r"\b(?:which|who|any|quels?|quelles?|qui|un des|une des)\b")
PARTS = ("percent", "percentunit", "ratio", "%")              # units of a part of a whole
_WHO_FIRST = re.compile(r"\b(?:closest|nearest|most|highest|busiest|fullest|top|le plus|la plus|les plus)\b")


def meant_limit(q: str, unit: str | None) -> tuple[str, float, str] | None:
    """(0.19.1) "Was a server overloaded?", "did we run out of licences?", "is a disk full?": yes or no, so a limit is meant: 90% of what there is, 99% when nothing is left ("ran out"). The answer says which
    one was taken. Of a part of a whole only (a percentage); None: the question says no such thing, or says its own limit."""
    text = norm(q)
    if re.fullmatch(r"[A-Z]{3}", unit or "") and _IN_THE_RED.search(text) and _ANY_OF.search(text) and not _limits(q):      # "which desks lost money?": below zero
        return "<", 0.0, "0"
    said = "90%" if _NEARLY.search(text) else "99%" if _FULL.search(text) else ""
    if not said or unit not in PARTS or _limits(q) or _WHO_FIRST.search(text):
        return None
    return ">=", float(amount(said, unit or "", "")), said


_SMALL = set("in on of for per by en de sur par pour yesterday hier today now last this and et".split())


def value_limit(q: str, unit: str | None, held: Iterable[str]) -> tuple[str, float, str] | None:
    """(0.18.0) ("more than", 80.0, "80%") when the one limit of the question fits a figure that was read: "more than 80% memory" one in %,
    "more than 100 failed jobs" a number of them. `held`: the words of the figure. None: it says something else."""
    some = limits_of_figure(q)
    if len(some) != 1:
        return None
    a, b, said = some[0]
    word = norm(q)[a:b]
    follows = re.match(r"\s*([a-z]+)", norm(q)[b:])
    tail = follows.group(1) if follows else ""
    if unit is None and tail and re.search(r"\d$", said) and finder.stem(tail) not in set(held) and tail not in _SMALL:
        return None                                            # ("5 retries": of the records, not of their number)
    try:
        n = float(amount(said, unit or "", ""))
    except Wrong:
        return None
    less = bool(re.match(r"(?:less|fewer|lower|shorter|smaller|newer|younger|below|under|moins|inferieur|sous|au[- ]dessous|en[- ]dessous)", word))
    even = "<=" if re.match(r"at most|au plus", word) else ">=" if re.match(r"at least|au moins", word) else "<" if less else ">"
    return even, n, said


def within(v: float | None, limit: tuple[str, float, str]) -> bool:
    op, n, _said = limit
    return v is not None and (v > n if op == ">" else v >= n if op == ">=" else v < n if op == "<" else v <= n)


def without_limit(q: str) -> str:
    """The question without it: "above 5,000 EUR" says how much, never of what: no source is looked for by these words."""
    some, text = _limits(q), q if len(norm(q)) == len(q) else norm(q)
    for a, b, _n in reversed(some):
        before = _ON_ITS_WAY.search(norm(text[:a]))
        a = before.start() if before is not None and len(norm(text[:a])) == a else a
        text = f"{text[:a].rstrip()} {text[b:].lstrip()}".strip()
    return text if some else q


class NoUnit(Wrong):
    """The unit of a field is not known: a limit said with a unit cannot be asked of it."""


def _by_name(name: str) -> str:
    """(0.21.0) The unit that a field says itself, when nobody explained it: SIZE_BYTES, DURATION_SEC, FILE_MB. "1 Go" of SIZE_BYTES was more than 1 byte."""
    from supagent.light.measures import unit_of

    if m := re.search(r"(?:^|_)([kmgtp])i?(?:b|o|bytes?|octets?)$", name, re.I):
        return m.group(1).lower() + "b"
    return str(unit_of(name, None) or "")


def amount(text: str, unit: str, name: str = "") -> float:
    """The number of a limit, in the unit of its field: "1h" of a field in seconds is 3600. NoUnit: "2 hours" of a field whose unit nobody said."""
    m = re.fullmatch(r"(half an?|une demi[- ]?|[a-z-]+(?=\s|$)|-?\d[\d.,\s]*)\s*([a-z%\u20ac$]*)", norm(text).strip())
    if not m:
        raise Wrong(f"{text} is no number")
    head = m.group(1).strip()
    if head[0].isalpha():
        n = 0.5 if head.startswith(("half", "une demi")) else NUMBERS.get(head)
        if n is None:
            raise Wrong(f"{text} is no number")
    else:
        try:
            n = float(re.sub(r"[,\s](?=\d{3}(?:\D|$))", "", head).strip().rstrip(",.").replace(",", "."))
        except ValueError as ex:
            raise Wrong(f"{text} is no number") from ex
    of, own = m.group(2).rstrip("s") if len(m.group(2)) > 2 else m.group(2), (unit or _by_name(name)).strip().lower()
    last = (own.split() or [""])[-1]
    mine = TIME.get(last.rstrip("s") if len(last) > 2 else last)
    if not of:
        return n
    if mine is not None:
        if of not in TIME:
            raise NoUnit(f"{text}: {name or 'this field'} is in {unit}")
        return float(f"{n * TIME[of] / mine:.12g}")
    if of == "%":
        if own in ("ratio", "percentunit"):
            return n / 100
        if own in ("percent", "%") or re.search(r"pct|percent", name, re.I):
            return n
        raise NoUnit(f"{text}: the unit of {name or 'this field'} is not known")
    if of in SIZE and (whole := SIZE.get("b" if own in ("bytes", "decbytes", "binbps") else own)) is not None:      # (0.19.0) "less than 5 GB" of a figure in bytes was 5 bytes
        return n * SIZE[of] / whole
    if of in TIME and not (own and of in MANY) or of in SIZE and (of not in ("b", "to") if not own else of not in ("b", "go", "to", "mo", "ko")):      # (0.21.0) "plus de 1 Go" of a SIZE whose unit nobody said: said, never "more than 1"
        raise NoUnit(f"{text}: the unit of {name or 'this field'} is not known")
    return n * MANY.get(of, 1)                                 # (EUR, tasks: what the field holds)


def _said_amount(q: str, written: str, unit: str, name: str) -> float:
    """The number of a condition: the question's own, put in the unit of the field. What the LLM wrote only says which one, when there are several."""
    said = [n for _a, _b, n in _limits(q)]
    if not said:
        return amount(written, unit, name)
    if len(said) == 1:
        return amount(said[0], unit, name)
    try:
        mine = amount(written, unit, name)
    except NoUnit:
        mine = None
    digits = re.sub(r"[^\d.]", "", written)
    for n in said:
        got = amount(n, unit, name)
        if mine is not None and abs(got - mine) <= 1e-9 * max(1.0, abs(got)) or digits and digits == re.sub(r"[^\d.]", "", n):
            return got
    raise Wrong(f"{name}: {written} is not in the question; it says {' and '.join(said)}")


# (0.19.0) what stands between "which" and the names: "which 5 servers", "which are the three slowest applications", "quels sont les 5 serveurs"
_WHICH = re.compile(r"\b(which|quel(?:le)?s?)\s+((?:is|are|was|were|sont|est|[eé]taient|[eé]tait)\s+)?(?:(?:the|our|les?|la|nos)\s+|l['’])?(?:(?:top|first|last|worst|best|premi[eè]re?s?|derni[eè]re?s?|pires?|meilleure?s?)\s+)?"
                    r"(?:(?:\d{1,3}|two|three|four|five|ten|deux|trois|quatre|cinq|dix)\s+)?(?:(?:top|first|last|worst|best|highest|lowest|biggest|largest|busiest|slowest|fastest|longest|shortest|premi[eè]re?s?|derni[eè]re?s?|pires?|meilleure?s?)\s+)?(?=[^\W\d])", re.I)


def which_names(q: str) -> str:
    """The question with its "which" right before the names it asks for: "which servers have the most" for "which are the 5 servers with the most"."""
    q = _WHICH.sub(r"\1 ", q or "")
    has = _HAVING.match(q)
    return f"which {q[has.end():]}" if has and finder.stem(norm(has.group(1))) not in finder.index().subjects else q


# (0.19.0) "pools with more than 90 killed jobs", "list the applications that have...": which ones
_HAVING = re.compile(r"\W*(?:(?:show|list|give)(?: me)?\s+|listez?\s+|donnez?(?:[- ]moi)?\s+)?(?:(?:only\s+)?(?:the|all the|all|les|tous les|toutes les)\s+)?(?=([^\W\d_][\w-]+s)\s+(?:with|having|(?:that|which|who) ha(?:ve|d)|above|over|below|under|avec|ayant|qui (?:ont|avaient))\b)", re.I)


def told_of_records(card: Card) -> set[str]:
    """What the records are said to be (failed, late) and what they are (runs): "by failed runs" ranks, it splits by nothing."""
    return finder.index().subjects | {finder.stem(t) for some in card.values.values() for v in some[:50] for t in re.findall(r"[a-z]+", norm(str(v)))}


NO_PART = r"(?!(?:part|share|proportion|percentage|pourcentage|fraction)\s+(?:of|de|des|du)\b|(?:part|proportion|pourcentage|fraction)\s+d['\u2019])"      # (0.19.1) "quelle part des commandes": a result, no field


def split_in(q: str, card: Card) -> str:
    """(0.17.0) The field the question writes after "by", "per" or "which", when the program knows it by its name: "by error category" is
    ERROR_CATEGORY, "which server" the field that names the servers, whatever the LLM chose."""
    from supagent.light.measures import _alike

    fields = {f: finder.name_tokens(f) for f, kind in card.fields.items() if kind == "word"}
    q = which_names(q)
    for rx in (r"by|per|par|for each|each|pour chaque|chaque", rf"(?:which|quel(?:le)?s?)(?=\s+{NO_PART})"):
        said = [m.group(1).split() for m in re.finditer(rf"\b(?:{rx})\s+(?:the\s+|l[ea]s?\s+)?((?:[\w.-]+\s*){{1,5}})", q, re.I)]
        best, most = "", 1
        for some in said:
            told = [t for w in some for t in finder.name_tokens(w)]
            for f, own in fields.items():
                if len(own) > most and set(told[:len(own)]) == set(own):
                    best, most = f, len(own)
        for some in said if not best else ():
            best = best or _alike(some[0], list(fields)) or _alike(some[0].rstrip("s"), list(fields)) or (alone(some[0], list(fields)) if finder.stem(norm(some[0])) not in told_of_records(card) else "") or ""
        if best:
            return best
    return ""


_NO_NOUN = {finder.stem(w) for w in "is are was were do does did has have had there quand when how who why will est sont ont".split()}
_NOUN = re.compile(r"^\W*(?:(?:show|list|give|tell)(?: me)?|what are|donne\w*(?: moi)?|liste\w*)?\s*(?:the|all|all the|which|what|les|quels?|quelles?)?\s*(?:top\s+)?(?:\d+\s+)?([a-z][\w-]+)")


RANKED = re.compile(r"\btop \d{1,3}\s+([a-z][\w-]+)\s+(?:by|par)\b")


_TOP = r"most|worst|highest|biggest|largest|longest|slowest|busiest|top one|top|first|le plus|la plus|les plus|pires?|plus (?:lente?s?|haute?s?|grande?s?|elevee?s?|gros\w*|longue?s?|longs?|chargee?s?)"
_LOW = r"least|lowest|fewest|smallest|le moins|la moins|les moins|plus (?:basse?s?|petite?s?|faibles?)"
_THEN = r"\s*(?:[,;]\s*(?:and\s+|et\s+)?|\s(?:and|et)\s+)(?:also\s+|aussi\s+)?"
_HAS = (r"has|have|had|is|are|was|were|did|costs?|takes?|uses?|fails?|failed|makes?|sells?|sold|spends?|lasts?|runs?|ran|gets?|got"
        r"|a|ont|est|sont|en a|en ont|avait|avaient|coutent?|prend|prennent|dure|durent|consomment?|utilisent?|vend|vendent")
# "..., and which application has the most?": no figure of its own, the first one for each application
_AND_WHO = re.compile(rf"{_THEN}(?:(?:by|for|in|on|from|dans|sur|pour|par)\s+)?(?:which|what|quel(?:le)?s?|laquelle|lequel|lesquels|lesquelles)\s+(?:(ones?|of (?:them|these|those)|d'entre \w+)\s+)?(?:([a-z_][\w-]*)\s+)?"
                      rf"(?:(?:{_HAS})\s+)?(?:the\s+|les?\s+|la\s+)?(?:({_TOP})|({_LOW}))(?:\s+(?:of (?:them|all)|de (?:tous|toutes)))?\s*[?.!]*$")
_AND_ALL = re.compile(rf"{_THEN}(?:(?:how (?:many|much)|combien)\s+(?:(?:are there|y en a[- ]t[- ]il|is it|is that)\s+)?(?:in total|overall|altogether|in all|au total|en tout)|(?:what (?:is|are)\s+|quel est\s+)?(?:the|le)\s+(?:overall\s+)?total)\s*[?.!]*$")


def with_all(q: str) -> tuple[str, bool]:
    """(0.19.0) (the question of one figure, its total is asked beside it): "how many jobs failed yesterday, and which application has the most?" is the
    failed jobs by application, with their total. ("...", False): nothing of this."""
    from supagent.light.entities import is_thing

    plain = norm(q.replace("\u2019", "'"))
    if len(plain) != len(q):
        return q, False
    if (m := _AND_ALL.search(plain)) is not None and m.start() > 5:
        return q[:m.start()].rstrip(" ,;?") + "?", True
    if (m := _AND_WHO.search(plain)) is None or m.start() < 5:
        return q, False
    one, thing, _top, low = m.groups()
    if thing in ("one", "ones") or thing and re.fullmatch(_HAS, thing):
        one, thing = "one", None
    rest = q[:m.start()].rstrip(" ,;?")
    if not thing and not re.search(r"\b(?:by|per|par|each|chaque)\b", norm(rest)) and not any(is_thing(w) or is_thing(w.rstrip("s")) for w in re.findall(r"[a-z_]+", norm(rest))):
        return q, False                                        # ("the average time of the requests, and which one is the slowest?": nothing says which ones)
    if thing and re.search(rf"\b(?:by|per|par|each|chaque)\s+(?:the\s+)?{re.escape(thing)}", norm(rest)):
        thing = None
    french = bool(re.search(r"\b(?:quel|laquelle|lequel|lesquel)", m.group(0)))
    return rest + (f" {'par' if french else 'by'} {thing}" if thing else "") + ((", le plus bas" if french else ", the lowest") if low else "") + "?", True


def noun_of(q: str) -> str:
    """The things a question wants the names of: "jobs" for "which jobs did not run", "jobs that failed more than 3 times"."""
    from supagent.light.entities import is_thing

    subjects, plain = finder.index().subjects, norm(which_names(q))
    if ranked := RANKED.search(plain):                         # "top 5 users by number of jobs": the users
        return ranked.group(1)
    asked = re.search(r"\b(?:which|quel(?:le)?s?|top \d{1,3}|(?:the|les) \d{1,3})\s+([a-z][\w-]+)(?:\s+([a-z][\w-]+))?", plain)      # (0.19.0) "which 2 pools had the most failed jobs": the pools
    if asked and not ((after := asked.group(2) or "").endswith("s") and finder.stem(after) in subjects) and any(is_thing(x) for w in (asked.group(1), asked.group(1).rstrip("s")) for x in (w, *finder.english(w))):
        return asked.group(1)
    said = next((w for w in re.findall(r"[a-z][\w-]+", norm(q)) if w.endswith("s") and finder.stem(w) in subjects), "")      # ("which batch jobs", "the longest running jobs")
    m = None if said else re.search(r"\b(?:which|what|quels?|quelles?)\s+([a-z][\w-]+)", plain) or _NOUN.search(norm(q))
    return said or (m.group(1) if m and finder.stem(m.group(1)) not in finder.ASKING | _NO_NOUN else "")


def _is_key(name: str, stats: dict[str, Any], many: int, docs: Any) -> bool:
    """A number given to each record, not the name of a thing that comes back: "which run failed twice" has no answer by RUN_ID."""
    if not {"id", "uuid", "guid", "key", "number", "num", "ref", "nr"} & set(re.split(r"[^a-z]+", re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower())):
        return False
    top = stats.get("top") or []
    most = float(top[0][1] or 0) if top and isinstance(top[0], (list, tuple)) and len(top[0]) > 1 else None
    return many >= 5000 or many > 5 and (most is not None and most <= 2 or isinstance(docs, (int, float)) and many >= 0.5 * docs > 0)


def naming(noun: str, card: Card) -> str:
    """The field of this source whose values are the names of these things: JOB, JOB_NAME for "jobs"; "": it has none (JOB_TYPE names no job)."""
    from supagent.light.measures import _alike

    own = finder.stem(norm(noun))
    if not own:
        return ""
    usable = [f for f, k in card.fields.items() if k == "word" and f not in card.keys]
    meant = {own} | {finder.stem(x) for x in finder.others(own)}
    fields = {f: [t for t in finder.name_tokens(f) if t not in ("name", "id", "label", "nom")] for f in usable}
    return next((f for f, t in fields.items() if t == [own]), "") or next((f for f, t in fields.items() if len(t) == 1 and t[0] in meant), "") or _alike(noun, usable) or _alike(noun.rstrip("s"), usable) or ""


_LIKE = re.compile(r"^\s*(?P<name>[\w.@-]+)\s*(?P<op>=~|!~|~=?|\b(?:not\s+)?(?:i?like|matches|regexp|rlike)\b)\s*(?P<v>.+?)\s*$", re.I)


def _pattern(text: Any) -> Any:
    """(0.21.0) instance=~"srv-lon-.*|app-1.*" and HOST LIKE 'srv-lon-%': the names with stars, as every condition holds them."""
    from supagent.light import hosts

    if (m := _LIKE.match(str(text))) is None:
        return text
    v = re.sub(r"^\(\?[a-z]+\)", "", m.group("v").strip("\"'")).strip("\"'")
    v = v[1:-1] if v.startswith("(") and v.endswith(")") else v.replace("(", "").replace(")", "") if v.count("(") == v.count(")") else v
    some = [hosts.with_stars(x.strip().strip("\"'").replace("%", "*")).replace("\\", "") for x in v.split("|")]
    return f"{m.group('name')}{'!=' if m.group('op').lower().startswith(('!', 'not')) else '='}" + "|".join(x for x in some if x)


def _one_by_one(given: list[Any], usable: list[str]) -> list[str]:
    """(0.19.0) The conditions as they are meant, however they are written: "A=x and B=y" are two; "A=x|A=y" and "A=x or A=y" are A=x|y. One condition is
    about one field: "A=x|B=y" cannot be read, and is said."""
    out: list[str] = []
    starts = re.compile(r"\s*(\|+|&+|(?<=\s)(?:and|or|et|ou)(?=\s)|[,;](?=\s*[\w.@-]+\s*[=!<>]))\s*([\w.@-]+)\s*(!=|<>|>=|<=|==?|>|<)", re.I)
    for text in given:
        rest = re.sub(r"([\w.@-]+)\s+(not\s+)?in\s*\((.+?)\)(?=\s*(?:$|[|&,;]|(?:and|or|et|ou)\b))", lambda m: f"{m.group(1)}{'!=' if m.group(2) else '='}" + "|".join(  # (0.18.0) STATUS IN ('ERROR', 'TIMEOUT')
            v.strip().strip("\"'") for v in m.group(3).split(",")), str(text), flags=re.I)
        first = re.match(r"\s*([\w.@-]+)\s*(!=|<>|>=|<=|==?|>|<)", rest)
        at = 0
        while first and (m := starts.search(rest, at)):
            field = _named(m.group(2), usable)
            if field is None:                                  # (it is part of the value)
                at = m.end()
                continue
            either, same = m.group(1).lower() not in ("and", "et", ",", ";") and not m.group(1).startswith("&"), field == _named(first.group(1), usable) and m.group(3)[0] == first.group(2)[0]
            if same and m.group(3)[0] not in "<>":
                rest, at = f"{rest[:m.start()]}|{rest[m.end():].lstrip()}", m.start() + 1
            elif either:
                raise Wrong(f"one condition is about one field, not {text}: either one or the other of two fields cannot be asked at once")
            else:
                out.append(rest[:m.start()].strip())
                rest = rest[m.start(2):]
                first, at = re.match(r"\s*([\w.@-]+)\s*(!=|<>|>=|<=|==?|>|<)", rest), 0
        out.append(rest)
    return out


_IS_SET = re.compile(r"^\s*(?P<name>[\w.@-]+)\s*(?:(?P<set>is\s+not\s+(?:null|none|empty|missing)|(?:!=|<>)\s*(?:null|none|nil|empty|\"\"|'')?|exists?)|(?P<empty>is\s+(?:null|none|empty|missing)|==?\s*(?:null|nil|\"\"|'')|not\s+exists?))\s*$", re.I)


def checked(form: dict[str, Any], some: list[Card], asked: list[str] = (), q: str = "", mend: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    """The form as what measures.py reads: the names as the source writes them. Wrong: what is not there, and what is (everything that is wrong, at once). `asked`: what
    the question says after "by" or "per": kept though the form left it out (its answer then says what the source has not). `q`: the question. `mend`: (0.20.1) what cannot be read is
    left out and written there with its reason, and the rest is asked: one condition that was wrong lost the whole figure, and a page of the wiki was given in its place."""
    from supagent.light.measures import _alike

    card = next((c for c in some if c.key.lower() == str(form.get("source") or "").strip().lower() or c.name.lower() == str(form.get("source") or "").strip().lower()), None)
    if card is None:
        raise Wrong(f"there is no source {form.get('source')}: {', '.join(c.key for c in some)}")
    what = "label" if card.kind == "metric" else "field"
    usable = [f for f, k in card.fields.items() if k != "date"]
    calc = str(form.get("calculate") or "count").strip().lower()
    if calc in ("list", "show", "none", "records", "values"):  # (0.20.1) the records themselves: how many, and what is shown of them
        form, calc = {**form, "field": ""}, "count"
    if calc not in CALCULATE:
        raise Wrong(f"calculate is one of {', '.join(CALCULATE)}")

    def real(name: Any, use: str) -> str:
        got = _named(name, usable) or _alike(str(name or ""), usable)
        if got is None and (own := set(finder.name_tokens(str(name or "")))) and len(near := [f for f in usable if own <= set(finder.name_tokens(f))]) == 1:
            got = near[0]                                      # (0.17.0) DURATION, when one field alone holds this word: RUN_DURATION_S
        if got is None:
            raise Wrong(f"{card.key} has no {what} {name} ({use}); it has {', '.join(usable[:20]) or 'none'}")
        return got

    dates = [f for f, k in card.fields.items() if k == "date"]
    faults: list[str] = []

    def conditions(where: str) -> list[list[Any]]:
        out: list[list[Any]] = []
        given = form.get(where) or []
        for text in [x for x in (given if isinstance(given, list) else [given]) if str(x).strip()] if not _one_field(given, usable) else [given]:
            try:
                some_ = _some(where, [text] if text is not given else given)
            except NoUnit:
                raise
            except Wrong as ex:
                if mend is None:
                    faults.append(str(ex))
                else:
                    mend.append((str(text), str(ex)))
                continue
            for name, op, values in some_:
                same = next((c for c in out if c[0] == name and c[1] == op and op in ("=", "!=")), None)
                if same is not None:                           # STATUS=ERROR and STATUS=TIMEOUT: either one, never both at once
                    same[2] += [v for v in values if v not in same[2]]
                else:
                    out.append([name, op, values])
        return out

    def _some(where: str, given: Any) -> list[list[Any]]:
        from supagent.light import hosts, stated

        out: list[list[Any]] = []
        if isinstance(given, list) and len(given) > 1 and not any(re.search(r"[=<>]|\bin\b", str(x), re.I) for x in given) and _named(given[0], usable):
            given = [f"{given[0]}=" + "|".join(str(x) for x in given[1:])]      # (0.18.0) ["STATUS", "ERROR", "TIMEOUT"]
        for text in _one_by_one([_pattern(x) for x in given] if isinstance(given, list) else [_pattern(given)], usable):
            if (bare := _named(str(text).strip(), [*usable, *dates])) is not None:
                if mend is not None or bare in dates:
                    continue                                   # (0.20.1) a field alone says no condition
            if (dated_ := re.match(r"\s*([\w.@-]+)\s*(?:=|!|<|>|\s(?:is|in|between|not)\b)", str(text), re.I)) and (when := _named(dated_.group(1), dates)) is not None and _named(dated_.group(1), usable) is None:
                if when == card.timed or len(dates) == 1:
                    continue                                   # (0.20.1) "@timestamp = today": the dates of the question are read by the program
                raise Wrong(f"{when} is a date: the program reads the dates of the question, on {card.timed or 'its time field'}")
            if (set_ := _IS_SET.match(str(text))) and (its := _named(set_.group("name"), usable)) is not None and not {"null", "none", "empty"} & {v.lower() for v in card.values.get(its) or []}:
                out.append([its, "is", ["set" if set_.group("set") else "empty"]])      # (0.20.1) ERROR_CATEGORY != null: the records that have one
                continue
            m = re.match(r"\s*([^=!<>]+?)\s*(!=|<>|>=|<=|=|>|<)=?\s*(.+?)\s*$", str(text))
            if not m:
                raise Wrong(f"a condition is written NAME=value, not {text}")
            name = real(m.group(1), f"in {where}")
            if m.group(2) in (">", ">=", "<", "<="):           # (0.17.0)
                if card.kind != "index" or card.fields.get(name) != "number":
                    raise Wrong(f"{name} is no number field of an index: {m.group(2)} cannot be asked of it")
                try:
                    out.append([name, m.group(2), [format(_said_amount(q, m.group(3).strip("\"'"), card.units.get(name, ""), name), ".15g")]])
                except NoUnit as ex:                           # left out, and the answer says so: a guess would be wrong by sixty, or by a thousand
                    log.info("supagent: asking the data: %s", ex)
                continue
            values = [v.strip().strip("\"'") for v in m.group(3).split("|") if v.strip().strip("\"'")]
            if len(values) == 1 and set(values[0]) <= set("*%") and card.kind == "index" and (CAUSE.search(name) or name in card.full):
                out.append([name, "is", ["set" if m.group(2) == "=" else "empty"]])      # (0.22.0) ERROR_CATEGORY=*: the records that have one
                continue
            if any(set(v) <= set("*%") for v in values):       # (0.19.0) ORDER_ID=*: no order has this name, and 0 would be the answer
                raise Wrong(f"{m.group(3)} is no value: a condition holds the values of {name} that are asked; without it, all of them are counted")
            low = {v.lower(): v for v in card.values.get(name) or []}
            if len(values) == 1 and values[0].lower() not in low and len(some_ := re.split(r"\s*,\s*|\s+(?:or|ou)\s+", values[0])) > 1 and all(v.lower() in low for v in some_):
                values = some_                                 # (0.19.0) CHANNEL=WEB, APP; CHANNEL=WEB or APP
            for v in [v for v in values if hosts.several(v)]:      # (0.21.0) the servers stay as they are written, of another field these are the values that were learned
                its = [x for k, x in low.items() if hosts.like(v).fullmatch(k)]
                if not hosts.is_server(name):
                    if not its:
                        raise Wrong(f"{name} has no value like {v}; it has {', '.join(list(low.values())[:20])}")
                    values = [x for w in values for x in (its if w == v else [w])]
            for i, v in enumerate(values):
                if v.lower() in low:
                    values[i] = low[v.lower()]
                elif hosts.several(v) and hosts.is_server(name) and any(hosts.like(v).fullmatch(k) for k in low):
                    continue
                elif v.upper() in stated.labels(q) and any(re.fullmatch(rf"{v[0]}(?:[+-]\d{{1,3}})?", k, re.I) for k in low):
                    values[i] = v.upper()                      # (0.22.1) D-1 as it is typed: told that it does not exist, the LLM took D
                elif card.whole.get(name):
                    raise Wrong(f"{name} has no value {v}; it has {', '.join(list(low.values())[:20])}")
            op = "!=" if m.group(2) in ("!=", "<>") else "="
            same = next((c for c in out if c[0] == name and c[1] == op), None)
            if same is not None:                           # STATUS=ERROR and STATUS=TIMEOUT: either one, never both at once
                same[2] += [v for v in values if v not in same[2]]
            elif values:
                out.append([name, op, values])
        return out

    only, part = conditions("only"), conditions("part")
    if faults:
        raise Wrong("; ".join(dict.fromkeys(faults)))
    if part and calc != "share":
        calc = "share"
    if calc == "share":
        only = [c for c in only if c not in part]
        if not part:
            raise Wrong("share needs part: the records counted (the failed ones); only holds the ones they are a part of")
    by = (split_in(q, card) if q else "") or str(form.get("by") or "").strip()
    many_ = [n for x in re.split(r"\s*[,;/+&|]\s*|\s+(?:and|et|then|puis)\s+", by) if (n := _named(x, usable))] if by and _named(by, usable) is None else []
    show = []
    if len(many_) > 1:                                         # (0.20.1) "by ERROR_CATEGORY, ERROR_DESCRIPTION": a line for each category; both are shown of each record
        words_ = sorted((f for f in many_ if card.fields[f] == "word" and card.roles.get(f) != "text"), key=lambda f: card.many.get(f) or 10 ** 9)
        by, show = (words_[0] if words_ and (card.many.get(words_[0]) or 0) <= FEW_LINES else ""), list(dict.fromkeys(many_))
    split = [real(by, "in by")] if by and by.lower() not in ("none", "null") else []
    if not split and asked:
        split = [_named(asked[0], usable) or _alike(asked[0], usable) or next(
            (f for f in usable if card.fields[f] == "word" and finder.stem(norm(asked[0])) in finder.name_tokens(f)), asked[0])]
    if split and card.roles.get(split[0]) == "text":           # (0.22.0) (a line for each text would be a line for each record)
        show, split = list(dict.fromkeys([*show, split[0]])), []
    if split and card.fields.get(split[0]) == "number" and card.roles.get(split[0]) != "code":      # (0.22.0) "by exit code": 0, 1, 2, 137 are names written as numbers
        raise Wrong(f"{split[0]} is a number: by needs a word field")
    ident, agg = card.ident, WRITTEN.get(calc, calc)
    if card.kind == "index":
        if calc == "per_second":
            raise Wrong("per_second is for a counter metric; an index is counted: count")
        if calc in ("average", "sum", "maximum", "minimum", "p95", "median", "distinct"):
            name = real(form.get("field"), "in field")
            if calc != "distinct" and card.fields.get(name) != "number":
                raise Wrong(f"{name} is no number; the number fields: {', '.join(f for f, k in card.fields.items() if k == 'number') or 'none'}")
            if calc in ("average", "sum", "median", "p95") and card.roles.get(name) in ("identifier", "epoch"):
                raise Wrong(f"{name} is a number that names something: it has no {calc}")
            ident = card.idents[name]
            if calc == "distinct" and split in ([], [name]) and q and _WHO.search(norm(q)) and not _NUMBER.search(norm(q)):
                ident, agg, split = card.ident, "count", [name]      # (0.19.0) "who receives it?": the names, not how many they are
    elif calc == "distinct":
        raise Wrong("distinct is for an index")
    elif calc in ("maximum", "minimum") and card.name.endswith("_bucket"):
        raise Wrong(f"{card.key} is a histogram: it has no {calc}; a number field of an index has one")
    only, part = one_field_each(only, card, q), one_field_each(part, card, q)
    return {"measure": [ident, split, {"agg": agg, "only": only, "part": part, **({"show": show} if show else {})}], "period": str(form.get("period") or "").strip(),
            "card": card, "only": only + part}


FEW_LINES = 200                                              # values of a field that can be a line each


def _one_field(given: Any, usable: list[str]) -> bool:
    """["STATUS", "ERROR", "TIMEOUT"]: one condition, written as a list."""
    return isinstance(given, list) and len(given) > 1 and not any(re.search(r"[=<>]|\b(?:in|is|exists?)\b", str(x), re.I) for x in given) and _named(given[0], usable) is not None and _named(given[1], usable) is None


_WHO = re.compile(r"\b(?:who|whom|which|what|list|qui|quel(?:le)?s?|liste)\b")
_NUMBER = re.compile(r"\b(?:how many|how much|number|count|combien|nombre)\b")
CAUSE = re.compile(r"(?:^|_)(?:error|failure|fail|cause|reason|exception)(?:_|$)|(?:error|failure)_?(?:category|type|class|code|message)", re.I)


def ready() -> bool:
    return bool(setting("light.ask_data", True)) and int(setting("light.max_llm_calls", 2) or 0) > 0


# --------------------------------------------------------------------------------------------- #
# 3. explained before it runs
# --------------------------------------------------------------------------------------------- #
class Refused(ValueError):
    pass


def explained(database: Any, sql: str) -> str:
    """What osagg would do for this query, in one line, asked before it runs (no data is read). Refused: it would bring documents
    back one by one. "": this version explains nothing (the query runs as it is)."""
    from superset.extensions import security_manager

    from supagent.sources import _check_select, _db_connection, _rls_refusal

    limited, _ = _check_select(sql, 100)
    security_manager.raise_for_access(database=database, sql=limited, schema="default")
    _rls_refusal(database, limited)
    with _db_connection(database, False, 100) as conn:
        db.session.commit()
        cur = conn.cursor()
        cur.execute("EXPLAIN " + limited)
        lines = [str(r[0]).replace("\u00a0", " ") for r in cur.fetchall()]
    if any(re.match(r"-- \d+\. OpenSearch documents\b", x) for x in lines):
        raise Refused("it would bring the documents back one by one")
    return next((x[3:].strip() for x in lines if re.search(r"\breads? \d", x)), "")
