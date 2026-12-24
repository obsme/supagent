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

import json
import logging
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from superset import db

from supagent.knowledge.resolve import norm
from supagent.light import finder, setting

log = logging.getLogger(__name__)
SOURCES = 3                # cards given to the LLM
FIELDS = (12, 7, 5)        # fields or labels of the first card, of the second, of the third
VALUES = 6                 # values shown of a field
ENOUGH = 0.4               # the part of the question's words a source must hold to be proposed
SECONDS = 30.0             # for the LLM to fill in the form, its correction included

NUMBER = {"long", "integer", "short", "byte", "double", "float", "half_float", "scaled_float", "unsigned_long", "bigint", "int"}
DATE = {"date", "date_nanos", "timestamp"}
WORD = {"keyword", "boolean", "ip", "constant_keyword", "wildcard", "text", "string", ""}

SYSTEM = """You prepare a question for a monitoring database. You never write SQL or PromQL and you never answer the question: you call ask_data \
with a form, a program writes the query, runs it for the period and for the same period of the weeks before, and compares.
Rules:
- Use only the sources, fields, labels and values of the message, written as they are there.
- Choose the source whose description and fields fit the question best. The definitions of the team are \
orders: what one says to leave out or to count alone is in "only" of every question about that thing (trades: STATUS!=CANCELLED). One about another \
thing is left out (a rule on sales, for a number of orders).
- The same things counted in an index and by a counter (runs, failures, orders): the index, each one is a record there.
- "calculate" says what is computed; "only" keeps the records or series the question is about; "by" gives one line per value.
- "which", "who", "the most", "per": fill in "by" with the field that holds these names.
- Every condition of the question is in "only" (failed: the status that says failed), none that it does not ask.
- A limit on a number field of an index (longer than, above, at most) is in "only" too, with > >= < <= and its unit as the question says it: DURATION>1h, AMOUNT<=5000.
- Leave out what is empty; "period" only when the question gives one. Two different things are asked: call ask_data twice. Never more.
- No source holds it, or only a field that is near but is not what is asked (a response time for a resolution time): call ask_data with source "none".
HOW AN INDEX IS ASKED (OpenSearch): one document is one record.
- how many: calculate = count, the conditions in only
- a rate, a part in %: calculate = share, part = the records counted, only = the records they are a part of. "failure rate in PROD": part = the failed ones, only = PROD
- a number field: average, median, maximum, minimum, sum, p95, with its name in field
- how many different names: distinct, with the field
HOW A METRIC IS ASKED (Prometheus): each label value has its own series.
- a counter only grows: calculate = count (how many in the period) or per_second (a speed, a use of CPU or network)
- a gauge is a level: average, maximum, minimum; sum adds up its series
- a histogram (_bucket): average, median, p95, count; it has no maximum and no minimum
- a rate, a part in %: calculate = share, part = the series counted, only = the series they are a part of"""        # (the same for every question: the LLM server keeps it read)

CALCULATE = ["count", "share", "average", "sum", "maximum", "minimum", "p95", "median", "distinct", "per_second"]
FORM = [{"type": "function", "function": {
    "name": "ask_data", "description": "Ask one source of the message.",
    "parameters": {"type": "object", "properties": {
        "source": {"type": "string", "description": "S1, S2...; none: no source fits"},
        "calculate": {"type": "string", "enum": CALCULATE},
        "field": {"type": "string", "description": "the number field for average, median, sum, maximum, minimum, p95; the field for distinct; else empty"},
        "only": {"type": "array", "items": {"type": "string"}, "description": "conditions, e.g. [\"STATUS=FAILED\", \"env!=DEV\", \"code=500|503\"]"},
        "part": {"type": "array", "items": {"type": "string"}, "description": "for share only: what is counted, e.g. [\"STATUS=FAILED\"]; only then holds the rest of the conditions"},
        "by": {"type": "string", "description": "one field or label: one line per value; empty: one total"},
        "period": {"type": "string", "description": "e.g. \"last 24 hours\", \"yesterday\", \"last 7 days\"; empty: the period of the question"}},
        "required": ["source", "calculate"]}}}]

# the question names the data, not a dashboard
# a figure, a rank or a split is asked: "how many", "which one the most", "per desk", "average"
PRECISE = re.compile(r"\b(?:how many|how much|number of|count of|which|who|share|percent\w*|rate|ratio|average|mean|median|p\d\d|total|sum of|most|least|highest|lowest|biggest|smallest|top|per|by|"
                     r"combien|nombre|quel(?:le)?s?|qui|part|pourcentage|taux|moyenne?|mediane|somme|plus|moins|par)\b|%")
DIRECT = re.compile(r"\b(?:osagg|promagg|promql|prometheus|mimir|opensearch|elasticsearch|sql|index|indexes|indices|raw data|directly|without (?:a |the )?dashboards?|"
                    r"donnees brutes|directement|sans (?:les? )?tableaux?(?: de bord)?)\b")
SAID_DIRECT = {finder.stem(w) for w in "osagg promagg promql prometheus mimir opensearch elasticsearch sql index indexes indices raw directly without query request "
               "brutes directement sans requete interroge interroger "
               "share percent percentage average mean median total sum number count top highest lowest most least maximum minimum "      # (what to calculate, not of what)
               "pourcentage moyenne mediane somme nombre maximum minimum".split()}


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


def words_asked(words: list[str]) -> list[str]:
    return [w for w in words if w not in SAID_DIRECT]


# --------------------------------------------------------------------------------------------- #
# 1. the sources of the question
# --------------------------------------------------------------------------------------------- #
def cards(q: str, words: list[str], sources: set[int], allowed: Callable[[int], bool], first: list[Any] = (), least: float = ENOUGH, before: list[int] = (), near: list[Any] = ()) -> list[Card]:
    """The sources that hold the most of the question's words, in their name, their fields, their values and their descriptions.
    `first`: the metrics or indices the question names, before all others. `least`: the part of the words a source must hold.
    `before`: what the last answer of the chat read, always among them: the question may be about it (0.16.1). `near`: what a panel with
    these words reads: it comes first, and hides no other (0.17.0)."""
    from supagent.models import BoardCard, KObject

    ix, words = finder.index(), list(dict.fromkeys(words_asked(words)))[:10]
    meant = set(words) | {finder.stem(x) for w in words for x in finder.others(w)}      # (0.16.1) "échecs" is the value FAILED too
    held: dict[tuple[int, str, str], set[str]] = defaultdict(set)           # (source, kind, name) -> the words it holds
    marked: dict[tuple[int, str, str], set[str]] = defaultdict(set)         # -> its fields the question speaks of
    bonus: dict[tuple[int, str, str], float] = defaultdict(float)
    score: dict[tuple[int, str, str], float] = defaultdict(float)

    def of(h: Any) -> tuple[int, str, str]:
        return (h.source, "metric", h.name) if h.kind == "metric" else (h.source, "index", h.parent if h.kind == "field" else h.name)

    for w in words:
        for h in ix.search([w], ["metric", "field", "index"], sources, 60):
            held[of(h)].add(w)
            score[of(h)] = max(score[of(h)], h.score)                          # (of two databases with it, the one the dashboards use)
            if h.kind == "field":
                marked[of(h)].add(h.name)
    said = 0
    for value, found in ix.places(q, sources).items():
        said += 1
        for how, source, name, parent, _v in found:
            key = (source, "index" if how == "field" else "metric", parent)
            if parent:
                held[key].add(f"={value}")
                marked[key].add(name)
    if not held and not first and not before and not near:
        return []
    for n, h in enumerate(first):
        bonus[of(h)] += 2.0 - n / 10
        held[of(h)] |= set()
    shown = {of(h) for h in near}
    for key in shown:
        held[key] |= set()
    for h in ix.search(words, ["panel"], None, 8, allowed) if words else []:      # what the team shows for these words
        c = db.session.get(BoardCard, h.ident)
        for u in (c.uses if c is not None else None) or []:
            what, _s, name = str(u).partition(":")
            for key in [k for k in held if k[1] == what and k[2].lower() == name.lower()]:
                bonus[key] = max(bonus[key], 0.3 * h.share)
    told = {t.lower() for line in definitions(words) for t in re.findall(r"[A-Za-z_][\w@.]*", line)}      # the fields the team's definitions name
    total = max(1, len(words) + said)
    # the search gives a field name once, for one of the indices that have it: the best ones are looked at whole
    for key in sorted(held, key=lambda k: -(len(held[k]) / total + bonus[k]))[:12]:
        own = _own_words(key)
        held[key] |= {w for w in words if w in own}
    best = sorted(held, key=lambda k: (k not in shown, -round(len(held[k]) / total + bonus[k], 3), k[1] != "index", -score[k], k[2]))
    out: list[Card] = []
    seen: set[tuple[str, str]] = set()
    top = max((len(held[k]) / total + bonus[k] for k in best), default=0.0)
    for key in best:
        source, kind, name = key
        if len(out) >= SOURCES or key not in shown and len(held[key]) / total + bonus[key] < max(least, 0.5 * top):
            break
        if (kind, name.lower()) in seen or source not in sources:             # the same metric in two databases: the first one
            continue
        o = db.session.query(KObject).filter_by(source_id=source, kind=kind, name=name).filter(KObject.gone_at.is_(None)).first()
        if o is None:
            continue
        seen.add((kind, name.lower()))
        card = _card(f"S{len(out) + 1}", o, marked[key], [v[1:] for v in held[key] if v.startswith("=")], meant, told)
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


def _own_words(key: tuple[int, str, str]) -> set[str]:
    """The words of a source: of its name, its description, its fields or labels."""
    from supagent.models import KObject

    source, kind, name = key
    out = set(finder.name_tokens(name))
    for n, k, text in db.session.query(KObject.name, KObject.kind, KObject.description).filter(
            KObject.source_id == source, KObject.gone_at.is_(None), (KObject.parent == name) | ((KObject.name == name) & (KObject.kind == kind))):
        out |= set(finder.name_tokens(n)) | (set(finder.text_tokens(text or "")) if k == kind else set())
    return out


def _card(key: str, o: Any, marked: set[str], said: list[str], words: set[str], told: set[str]) -> Card | None:
    """`said`: the values the question writes; `words`: its words ("failed" is the value FAILED of a status); `told`: the names the
    team's definitions write."""
    from supagent.light.measures import labels_now
    from supagent.models import KObject

    c = Card(key, o.kind, o.id, o.name, o.source_id, metric_type=str(o.metric_type or ""))
    rows = db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == ("field" if o.kind == "index" else "label"),
                                            KObject.parent == o.name, KObject.gone_at.is_(None)).all()
    time_field = (o.stats or {}).get("time_field")
    lines: list[tuple[tuple, str]] = []
    own = words - set(finder.name_tokens(o.name))              # (0.18.0) "the duration of the jobs", of an index of jobs: its field of a duration, before the ones that also speak of jobs
    for f in rows:
        kind = "word" if o.kind == "metric" else "number" if (t := str(f.data_type or "").lower()) in NUMBER else "date" if t in DATE else "word" if t in WORD else ""
        if not kind or f.name == "le":
            continue
        stats = f.stats or {}
        values = [str(v) for v in stats.get("values") or []]
        many = stats.get("cardinality")
        many = int(many) if isinstance(many, (int, float)) or str(many or "").isdigit() else None
        c.fields[f.name], c.idents[f.name] = kind, f.id
        c.values[f.name] = values
        if f.unit:
            c.units[f.name] = str(f.unit)
        c.whole[f.name] = bool(values) and many is not None and many <= len(values)
        if kind == "date":
            continue
        low = {v.lower() for v in said}
        hit = [v for v in values[:200] if v.lower() in low or (len(v) > 2 and finder.stem(norm(v)) in words)]
        shown = (hit + [v for v in values if v not in hit])[:VALUES if (many or 0) <= 30 else 2]
        text = f.name + (f" (number{f', {f.unit}' if f.unit else ''})" if kind == "number" else f" (word{f', {many} values' if many else ''})") + (
            ": " + ", ".join(v[:40] for v in shown) + ("..." if (many or len(values)) > len(shown) else "") if shown and kind == "word" else
            f": {' '.join(str(f.description).split())[:60]}" if f.description and f.name in marked else "")
        rank = (not hit, not own & set(finder.name_tokens(f.name)), f.name not in marked and f.name.lower() not in told and not words & set(finder.name_tokens(f.name)), kind == "word" and not 1 < (many or 99) <= 60, kind == "word" and not values, f.id)
        lines.append((rank, text))
    if o.kind == "metric":
        for x in ((o.stats or {}).get("labels") or []) or ([] if c.fields else labels_now(o)):       # known by its name only
            if x != "le" and x not in c.fields:
                c.fields[str(x)] = "word"
                lines.append(((True, True, True, True, True, 0), str(x)))
    if o.kind == "index" and not c.fields:
        return None
    said_ = " ".join(str(o.description or o.backend_help or "").split())[:180 if key == "S1" else 100]
    head = f"{key}: " + (f"index {o.name}" if o.kind == "index" else f"metric {o.name} ({o.metric_type or 'type not known'}{f', {o.unit}' if o.unit else ''})")
    c.text = head + (f". {said_}" if said_ else "") + (f" Dated by {time_field}." if time_field else "") + "\n  " + (
        "fields: " if o.kind == "index" else "labels: ") + ("; ".join(t for _r, t in sorted(lines, key=lambda x: x[0])[:FIELDS[min(int(key[1:]), len(FIELDS)) - 1]]) or "none")
    return c


def card_of(o: Any) -> Card | None:
    """A source by itself, without a question."""
    return _card("S1", o, set(), [], set(), set())


def definitions(words: list[str], some: list[Card] = (), split: list[str] = (), most: int = 2) -> list[str]:
    """What the team's catalog says of these words: its rules, its guides, its formulas; the best two, in short. One word is enough for
    a rule that names a field of the sources ("revenue": STATUS PAID or DELIVERED); what the question splits by is not its subject."""
    from supagent.knowledge import catalog

    wanted, out = set(words_asked(words)), []
    wanted |= {finder.stem(x) for w in wanted for x in finder.others(w)}      # (0.18.0) "commandes": the rule on the orders
    wanted = wanted - {finder.stem(norm(s)) for s in split} or wanted
    held = {f for c in some for f in c.fields} | {c.name for c in some}
    names = re.compile(r"(?<![\w-])(?:" + "|".join(re.escape(x) for x in sorted(held)) + r")(?![\w-])") if held else None
    for e in [*catalog.rules(), *catalog.guides(), *catalog.formulas()]:
        text = " ".join(str(e.get("text") or "").split())
        own = set(finder.text_tokens(f"{e.get('title')} {text}"))
        n = len(wanted & own) + (len(wanted & set(finder.text_tokens(str(e.get("title") or "")))))
        linked = n > 0 and names is not None and names.search(text) is not None
        if linked or n >= max(1, min(2, len(wanted))):
            out.append((-n - linked, f"- {e.get('title')}: {text[:240]}"))
    return [t for _n, t in sorted(out)[:most]]


# --------------------------------------------------------------------------------------------- #
# 2. the form
# --------------------------------------------------------------------------------------------- #
EXAMPLE = '{"source":"S1","calculate":"count","field":"","only":["STATUS=FAILED","ENV=PROD"],"part":[],"by":"TEAM"}'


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


def message(q: str, some: list[Card], defined: list[str], period: str, before: str = "") -> str:
    return "\n\n".join(["SOURCES:\n" + "\n".join(c.text for c in some)] + (["DEFINITIONS OF THE TEAM (to apply when the question is about that thing):\n" + "\n".join(as_form(defined))] if defined else []) +
                       ([f"BEFORE IN THIS CHAT (what the question leaves out is there: the thing, the conditions, the source; what it says itself comes first):\n{before}"] if before else []) +
                       [f"QUESTION: {q}\nITS PERIOD: {period}"])


def plan(llm: Any, q: str, some: list[Card], defined: list[str], period: str, split: list[str] = (), told: Callable[[Any], None] = lambda usage: None,
         before: str = "") -> list[dict[str, Any]]:
    """The forms the LLM filled in, checked: [{"measure": [id, by, how], "period": text, "said": text}]; [] when no source fits."""
    from supagent.llm import bounded

    messages: list[dict] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": message(q, some, defined, period, before)}]
    until = time.time() + SECONDS
    kept: list[dict[str, Any]] = []                        # a right form, asked again for a rule it leaves out
    for turn in range(2):
        try:
            with bounded(llm, max(5.0, until - time.time())):
                msg = llm.form(messages, FORM, 300, EXAMPLE)
        except Exception as ex:  # pylint: disable=broad-except   (the first form was right: a second call that fails takes nothing away)
            from supagent.runner import Cancelled

            if not kept or isinstance(ex, Cancelled):
                raise
            log.info("supagent: asking the data: the rule was not asked again: %s", ex)
            return kept
        told(getattr(llm, "last_usage", None))
        forms = _forms(msg)
        try:
            if not forms:
                raise Wrong("call ask_data with a form")
            if kept and all(str(f.get("source") or "").strip().lower() in ("none", "") for f in forms):
                return kept
            if all(str(f.get("source") or "").strip().lower() in ("none", "") for f in forms):
                return []
            got = [checked(f, some, split if re.search(r"\b(?:per|par|each|chaque)\b", norm(q)) else [], q) for f in forms if str(f.get("source") or "").strip().lower() not in ("none", "")][:2]
            said = completed(q, got)
            rule = "" if turn else forgotten(got, defined) or said
            if not rule or until - time.time() < 8:
                return got
            kept = got
            messages += [{"role": "assistant", "content": json.dumps(forms, ensure_ascii=False)[:800]},
                         {"role": "user", "content": f"This is not in the form. {rule}\nWhen it is about what is asked, call ask_data again with its condition; else call it again with the same form."}]
        except Wrong as ex:
            log.info("supagent: asking the data: the form was not right: %s", ex)
            if turn or until - time.time() < 5:
                return kept
            messages += [{"role": "assistant", "content": json.dumps(forms, ensure_ascii=False)[:800] or "-"},
                         {"role": "user", "content": f"Not right: {ex}. Call ask_data again with the whole form."}]
    return []


def definitions_of_each(parts: list[list[str]], words: list[str], some: list[Card], split: list[str], most: int = 6) -> list[str]:
    """(0.18.0) What the team says of each figure of a question: the best two of each one. The best two of the whole question were all on its
    first figure, and "failed jobs and orders" counted the test orders."""
    found = [definitions(p, some, split) for p in (parts if len(parts) > 1 else [])] + [definitions(words, some, split)]
    return list(dict.fromkeys(line for rank in range(2) for lines in found for line in lines[rank:rank + 1]))[:most]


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
    ix = finder.index()
    others_say = {finder.stem(w) for w in finder.words_of(spoken)}
    used = {(c[0], v.lower()) for f in forms for c in f["only"] for v in c[2]}
    out: dict[str, list[tuple[str, str]]] = {}
    for w in dict.fromkeys(words_asked(finder.words_of(without_limit(q)))):
        meant = {w} | {finder.stem(x) for x in finder.others(w)}
        if not meant & ix.said_values or meant & ix.subjects or meant & others_say:
            continue
        found = [(name, v) for f in forms for name, some in f["card"].values.items() if f["card"].fields.get(name) == "word" and name not in f["measure"][1]
                 for v in some[:200] if len(v) > 2 and finder.stem(norm(v)) in meant and (w not in CALCULATES or re.search(rf"\b{re.escape(v)}\b", q))]      # "the failure rate" is not RATES
        said = " ".join(norm(f"{c[0]} {v}") for f in forms for c in f["only"] for v in c[2])
        if found and not any((n, v.lower()) in used for n, v in found) and not any(m in said for m in meant):
            out[w] = list(dict.fromkeys(found))
    return out


def completed(q: str, forms: list[dict[str, Any]], spoken: str = "") -> str:
    """The records of one figure are counted and one field alone has the word: its condition is put in. Else what to tell the LLM; "": nothing."""
    for w, found in unsaid(q, forms, spoken).items():
        if len(forms) == 1 and len(found) == 1 and forms[0]["measure"][2].get("agg") == "count":
            condition = [found[0][0], "=", [found[0][1]]]
            forms[0]["measure"][2]["only"].append(condition)
            forms[0]["only"] = [*forms[0]["only"], condition]
            continue
        return f"The question says \u201c{w}\u201d: " + " or ".join(f"{n}={v}" for n, v in found[:4])
    return ""


def _forms(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """The forms of an answer: tool calls, or JSON written as text (some models do)."""
    out = []
    for c in (msg.get("tool_calls") or [])[:2]:
        args = (c.get("function") or {}).get("arguments")
        try:
            args = json.loads(args or "{}") if isinstance(args, str) else args
        except ValueError:
            continue
        if isinstance(args, dict):
            out.append(args)
    if not out:
        for text in re.findall(r"\{[^{}]*\}", str(msg.get("content") or ""))[:2]:
            try:
                got = json.loads(text)
            except ValueError:
                continue
            if isinstance(got, dict) and "source" in got:
                out.append(got)
    return out


def _named(name: Any, known: Any) -> str | None:
    low = {str(k).lower(): k for k in known}
    text = str(name or "").strip().strip("\"'`").lower()
    return low.get(text) or low.get(text.rsplit(".", 1)[-1])


TIME = {**dict.fromkeys(("ms", "millisecond", "milliseconde"), 0.001), **dict.fromkeys(("s", "sec", "second", "seconde"), 1.0), **dict.fromkeys(("m", "mn", "min", "minute"), 60.0),
        **dict.fromkeys(("h", "hr", "hour", "heure"), 3600.0), **dict.fromkeys(("d", "j", "day", "jour"), 86400.0)}
MANY = {"k": 1e3, "thousand": 1e3, "mille": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, "milliard": 1e9}
NUMBERS = {w: n for n, some in {0.5: "half", 1: "a an one un une", 2: "two deux", 3: "three trois", 4: "four quatre", 5: "five cinq", 6: "six", 7: "seven sept", 8: "eight huit", 9: "nine neuf", 10: "ten dix",
                              12: "twelve douze", 15: "fifteen quinze", 20: "twenty vingt", 30: "thirty trente", 45: "forty-five quarante-cinq", 60: "sixty soixante", 100: "hundred cent"}.items() for w in some.split()}
NUMBER_SAID = r"(?:half an?\b|une demi[- ]?|(?:" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + r")\b|\d(?:[\d.,]*\d)?)"
SAID_LIMIT = re.compile(r"\b((?:more|greater|longer|higher|bigger|larger|less|fewer|lower|shorter|smaller) than|above|below|under|over|at least|at most|exceed(?:s|ed|ing)?|plus d[e']|moins d[e']|au moins|au plus|"
                        r"(?:superieure?s?|inferieure?s?) a|au dela de|depass\w+)\s*(" + NUMBER_SAID + r"\s?(%|[a-z\u20ac$]+)?)")


UNITS = {*TIME, *MANY, "%", "\u20ac", "$", "week", "month", "year", "semaine", "mois", "an"} | set("eur euro usd dollar gbp pound chf jpy yen percent pourcent pct b kb mb gb tb kib mib gib tib byte octet ko mo go to core coeur ms "
                                                                                             "celsius degree degre rps qps".split())


def _limits(q: str) -> list[tuple[int, int, str]]:
    """(where it starts, where it ends, its amount as it is written) of each limit of the question."""
    text, out = norm(q), []
    for m in SAID_LIMIT.finditer(text):
        unit = (m.group(3) or "").rstrip("s") or (m.group(3) or "")
        if not (m.group(1) == "over" and (unit in TIME or unit in ("week", "month", "year"))) and not re.match(r"\s+ago\b", text[m.end():]):
            word = m.group(3) and m.group(3) not in UNITS and unit not in UNITS       # (0.18.0) "more than 90 killed jobs": killed is no unit
            out.append((m.start(), m.start(3) if word else m.end(), m.group(2)[:len(m.group(2)) - len(m.group(3))].rstrip() if word else m.group(2)))
            out[-1] = (out[-1][0], out[-1][0] + len(text[out[-1][0]:out[-1][1]].rstrip()), out[-1][2])
    return out


def limits_said(q: str) -> str:
    """(0.17.0) "more than one hour", "above 5000": what the question limits by a number. "": nothing. "over 24 hours" and "more than 3 days
    ago" are periods."""
    return ", ".join(" ".join(norm(q)[a:b].split()) for a, b, _n in _limits(q))


_SMALL = set("in on of for per by en de sur par pour yesterday hier today now last this and et".split())


def value_limit(q: str, unit: str | None, held: Iterable[str]) -> tuple[str, float, str] | None:
    """(0.18.0) ("more than", 80.0, "80%") when the one limit of the question fits a figure that was read: "more than 80% memory" one in %,
    "more than 100 failed jobs" a number of them. `held`: the words of the figure. None: it says something else."""
    some = _limits(q)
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
    less = bool(re.match(r"(?:less|fewer|lower|shorter|smaller|below|under|moins|inferieur)", word))
    even = "<=" if re.match(r"at most|au plus", word) else ">=" if re.match(r"at least|au moins", word) else "<" if less else ">"
    return even, n, said


def within(v: float | None, limit: tuple[str, float, str]) -> bool:
    op, n, _said = limit
    return v is not None and (v > n if op == ">" else v >= n if op == ">=" else v < n if op == "<" else v <= n)


def without_limit(q: str) -> str:
    """The question without it: "above 5,000 EUR" says how much, never of what: no source is looked for by these words."""
    some, text = _limits(q), q if len(norm(q)) == len(q) else norm(q)
    for a, b, _n in reversed(some):
        text = f"{text[:a].rstrip()} {text[b:].lstrip()}".strip()
    return text if some else q


class NoUnit(Wrong):
    """The unit of a field is not known: a limit said with a unit cannot be asked of it."""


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
    of, own = m.group(2).rstrip("s") if len(m.group(2)) > 2 else m.group(2), (unit or "").strip().lower()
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
    if of in TIME and not (own and of in MANY):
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


def split_in(q: str, card: Card) -> str:
    """(0.17.0) The field the question writes after "by", "per" or "which", when the program knows it by its name: "by error category" is
    ERROR_CATEGORY, "which server" the field that names the servers, whatever the LLM chose."""
    from supagent.light.measures import _alike

    fields = {f: finder.name_tokens(f) for f, kind in card.fields.items() if kind == "word"}
    for rx in (r"by|per|par|for each|each|pour chaque|chaque", r"which|quel(?:le)?s?"):
        said = [m.group(1).split() for m in re.finditer(rf"\b(?:{rx})\s+(?:the\s+|l[ea]s?\s+)?((?:[\w.-]+\s*){{1,5}})", q, re.I)]
        best, most = "", 1
        for some in said:
            told = [t for w in some for t in finder.name_tokens(w)]
            for f, own in fields.items():
                if len(own) > most and set(told[:len(own)]) == set(own):
                    best, most = f, len(own)
        for some in said if not best else ():
            best = best or _alike(some[0], list(fields)) or _alike(some[0].rstrip("s"), list(fields)) or ""
        if best:
            return best
    return ""


def checked(form: dict[str, Any], some: list[Card], asked: list[str] = (), q: str = "") -> dict[str, Any]:
    """The form as what measures.py reads: the names as the source writes them. Wrong: what is not there, and what is. `asked`: what
    the question says after "by" or "per": kept though the form left it out (its answer then says what the source has not). `q`: the question."""
    from supagent.light.measures import _alike

    card = next((c for c in some if c.key.lower() == str(form.get("source") or "").strip().lower() or c.name.lower() == str(form.get("source") or "").strip().lower()), None)
    if card is None:
        raise Wrong(f"there is no source {form.get('source')}: {', '.join(c.key for c in some)}")
    what = "label" if card.kind == "metric" else "field"
    usable = [f for f, k in card.fields.items() if k != "date"]
    calc = str(form.get("calculate") or "count").strip().lower()
    if calc not in CALCULATE:
        raise Wrong(f"calculate is one of {', '.join(CALCULATE)}")

    def real(name: Any, use: str) -> str:
        got = _named(name, usable) or _alike(str(name or ""), usable)
        if got is None and (own := set(finder.name_tokens(str(name or "")))) and len(near := [f for f in usable if own <= set(finder.name_tokens(f))]) == 1:
            got = near[0]                                      # (0.17.0) DURATION, when one field alone holds this word: RUN_DURATION_S
        if got is None:
            raise Wrong(f"{card.key} has no {what} {name} ({use}); it has {', '.join(usable[:20]) or 'none'}")
        return got

    def conditions(where: str) -> list[list[Any]]:
        out: list[list[Any]] = []
        given = form.get(where) or []
        if isinstance(given, list) and len(given) > 1 and not any(re.search(r"[=<>]|\bin\b", str(x), re.I) for x in given) and _named(given[0], usable):
            given = [f"{given[0]}=" + "|".join(str(x) for x in given[1:])]      # (0.18.0) ["STATUS", "ERROR", "TIMEOUT"]
        for text in given if isinstance(given, list) else [given]:
            if (some_ := re.match(r"\s*([^=!<>(]+?)\s+(not\s+)?in\s*\((.+)\)\s*$", str(text), re.I)):      # (0.18.0) STATUS IN ('ERROR', 'TIMEOUT')
                text = f"{some_.group(1)}{'!=' if some_.group(2) else '='}" + "|".join(some_.group(3).split(","))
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
            low = {v.lower(): v for v in card.values.get(name) or []}
            for i, v in enumerate(values):
                if v.lower() in low:
                    values[i] = low[v.lower()]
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
    if part and calc != "share":
        calc = "share"
    if calc == "share":
        only = [c for c in only if c not in part]
        if not part:
            raise Wrong("share needs part: the records counted (the failed ones); only holds the ones they are a part of")
    by = (split_in(q, card) if q else "") or str(form.get("by") or "").strip()
    split = [real(by, "in by")] if by and by.lower() not in ("none", "null") else []
    if not split and asked:
        split = [_named(asked[0], usable) or _alike(asked[0], usable) or next(
            (f for f in usable if card.fields[f] == "word" and finder.stem(norm(asked[0])) in finder.name_tokens(f)), asked[0])]
    if split and card.fields.get(split[0]) == "number":
        raise Wrong(f"{split[0]} is a number: by needs a word field")
    ident, agg = card.ident, {"average": "avg", "maximum": "max", "minimum": "min"}.get(calc, calc)
    if card.kind == "index":
        if calc == "per_second":
            raise Wrong("per_second is for a counter metric; an index is counted: count")
        if calc in ("average", "sum", "maximum", "minimum", "p95", "median", "distinct"):
            name = real(form.get("field"), "in field")
            if calc != "distinct" and card.fields.get(name) != "number":
                raise Wrong(f"{name} is no number; the number fields: {', '.join(f for f, k in card.fields.items() if k == 'number') or 'none'}")
            ident = card.idents[name]
    elif calc == "distinct":
        raise Wrong("distinct is for an index")
    elif calc in ("maximum", "minimum") and card.name.endswith("_bucket"):
        raise Wrong(f"{card.key} is a histogram: it has no {calc}; a number field of an index has one")
    return {"measure": [ident, split, {"agg": agg, "only": only, "part": part}], "period": str(form.get("period") or "").strip(),
            "card": card, "only": only + part}


CAUSE = re.compile(r"(?:^|_)(?:error|failure|fail|cause|reason|exception)(?:_|$)|(?:error|failure)_?(?:category|type|class|code|message)", re.I)


def causes(measures: list[Any], most: int = 2) -> list[tuple[int, list[str], dict[str, Any]]]:
    """"Why?" after records were counted (the failed runs): the same records by the fields of their index that say a cause (an error
    category, a reason), those with the fewest values first. The data's own answer, before any LLM's."""
    from supagent.models import KObject

    out: list[tuple[int, list[str], dict[str, Any]]] = []
    for ident, by, how in [m for m in measures if isinstance(m[2], dict)][:1]:
        o = db.session.get(KObject, int(ident))
        if o is None or o.kind not in ("index", "field"):
            continue
        index = o.name if o.kind == "index" else o.parent
        head = o if o.kind == "index" else db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=index).first()
        found = []
        for f in db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == index, KObject.gone_at.is_(None)):
            many = (f.stats or {}).get("cardinality")
            if CAUSE.search(f.name) and str(f.data_type or "").lower() in WORD and f.name not in (by or []) and isinstance(many, int) and 1 < many <= 200:
                found.append((many, f.name))
        for _many, name in sorted(found)[:most] if head is not None else ():
            out.append((head.id, [name], {"agg": "count", "only": [*(how.get("only") or []), *(how.get("part") or [])], "part": []}))
    return out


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

    from supagent.tools import _check_select, _db_connection, _rls_refusal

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
