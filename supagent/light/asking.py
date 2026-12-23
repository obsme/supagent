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
from typing import Any, Callable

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
- "calculate" says what is computed; "only" keeps the records or series the question is about; "by" gives one line per value.
- "which", "who", "the most", "per": fill in "by" with the field that holds these names.
- Every condition of the question is in "only" (failed: the status that says failed), none that it does not ask.
- Leave out what is empty; "period" only when the question gives one. Two different things are asked: call ask_data twice. Never more.
- No source holds it, or only a field that is near but is not what is asked (a response time for a resolution time): call ask_data with source "none".
HOW AN INDEX IS ASKED (OpenSearch): one document is one record.
- how many: calculate = count, the conditions in only
- a rate, a part in %: calculate = share, part = the records counted, only = the records they are a part of. "failure rate in PROD": part = the failed ones, only = PROD
- a number field: average, maximum, minimum, sum, p95, with its name in field
- how many different names: distinct, with the field
HOW A METRIC IS ASKED (Prometheus): each label value has its own series.
- a counter only grows: calculate = count (how many in the period) or per_second (a speed, a use of CPU or network)
- a gauge is a level: average, maximum, minimum; sum adds up its series
- a histogram: p95
- a rate, a part in %: calculate = share, part = the series counted, only = the series they are a part of"""        # (the same for every question: the LLM server keeps it read)

CALCULATE = ["count", "share", "average", "sum", "maximum", "minimum", "p95", "distinct", "per_second"]
FORM = [{"type": "function", "function": {
    "name": "ask_data", "description": "Ask one source of the message.",
    "parameters": {"type": "object", "properties": {
        "source": {"type": "string", "description": "S1, S2...; none: no source fits"},
        "calculate": {"type": "string", "enum": CALCULATE},
        "field": {"type": "string", "description": "the number field for average, sum, maximum, minimum, p95; the field for distinct; else empty"},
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


def words_asked(words: list[str]) -> list[str]:
    return [w for w in words if w not in SAID_DIRECT]


# --------------------------------------------------------------------------------------------- #
# 1. the sources of the question
# --------------------------------------------------------------------------------------------- #
def cards(q: str, words: list[str], sources: set[int], allowed: Callable[[int], bool], first: list[Any] = (), least: float = ENOUGH) -> list[Card]:
    """The sources that hold the most of the question's words, in their name, their fields, their values and their descriptions.
    `first`: the metrics or indices the question names, before all others. `least`: the part of the words a source must hold."""
    from supagent.models import BoardCard, KObject

    ix, words = finder.index(), list(dict.fromkeys(words_asked(words)))[:10]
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
    if not held and not first:
        return []
    for n, h in enumerate(first):
        bonus[of(h)] += 2.0 - n / 10
        held[of(h)] |= set()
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
    best = sorted(held, key=lambda k: (-round(len(held[k]) / total + bonus[k], 3), k[1] != "index", -score[k], k[2]))
    out: list[Card] = []
    seen: set[tuple[str, str]] = set()
    top = len(held[best[0]]) / total + bonus[best[0]]
    for key in best:
        source, kind, name = key
        if (fit := len(held[key]) / total + bonus[key]) < max(least, 0.5 * top) or len(out) >= SOURCES:
            break
        if (kind, name.lower()) in seen or source not in sources:             # the same metric in two databases: the first one
            continue
        o = db.session.query(KObject).filter_by(source_id=source, kind=kind, name=name).filter(KObject.gone_at.is_(None)).first()
        if o is None:
            continue
        seen.add((kind, name.lower()))
        card = _card(f"S{len(out) + 1}", o, marked[key], [v[1:] for v in held[key] if v.startswith("=")], set(words), told)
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
        c.whole[f.name] = bool(values) and many is not None and many <= len(values)
        if kind == "date":
            continue
        low = {v.lower() for v in said}
        hit = [v for v in values[:200] if v.lower() in low or (len(v) > 2 and finder.stem(norm(v)) in words)]
        shown = (hit + [v for v in values if v not in hit])[:VALUES if (many or 0) <= 30 else 2]
        text = f.name + (f" (number{f', {f.unit}' if f.unit else ''})" if kind == "number" else f" (word{f', {many} values' if many else ''})") + (
            ": " + ", ".join(v[:40] for v in shown) + ("..." if (many or len(values)) > len(shown) else "") if shown and kind == "word" else
            f": {' '.join(str(f.description).split())[:60]}" if f.description and f.name in marked else "")
        rank = (not hit, f.name not in marked and f.name.lower() not in told and not words & set(finder.name_tokens(f.name)), kind == "word" and not 1 < (many or 99) <= 60, kind == "word" and not values, f.id)
        lines.append((rank, text))
    if o.kind == "metric":
        for x in ((o.stats or {}).get("labels") or []) or ([] if c.fields else labels_now(o)):       # known by its name only
            if x != "le" and x not in c.fields:
                c.fields[str(x)] = "word"
                lines.append(((True, True, True, True, 0), str(x)))
    if o.kind == "index" and not c.fields:
        return None
    said_ = " ".join(str(o.description or o.backend_help or "").split())[:180 if key == "S1" else 100]
    head = f"{key}: " + (f"index {o.name}" if o.kind == "index" else f"metric {o.name} ({o.metric_type or 'type not known'}{f', {o.unit}' if o.unit else ''})")
    c.text = head + (f". {said_}" if said_ else "") + (f" Dated by {time_field}." if time_field else "") + "\n  " + (
        "fields: " if o.kind == "index" else "labels: ") + ("; ".join(t for _r, t in sorted(lines, key=lambda x: x[0])[:FIELDS[min(int(key[1:]), len(FIELDS)) - 1]]) or "none")
    return c


def definitions(words: list[str], some: list[Card] = (), split: list[str] = (), most: int = 2) -> list[str]:
    """What the team's catalog says of these words: its rules, its guides, its formulas; the best two, in short. One word is enough for
    a rule that names a field of the sources ("revenue": STATUS PAID or DELIVERED); what the question splits by is not its subject."""
    from supagent.knowledge import catalog

    wanted, out = set(words_asked(words)), []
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
def message(q: str, some: list[Card], defined: list[str], period: str) -> str:
    return "\n\n".join(["SOURCES:\n" + "\n".join(c.text for c in some)] + (["DEFINITIONS OF THE TEAM (to apply when the question is about that thing):\n" + "\n".join(defined)] if defined else []) +
                       [f"QUESTION: {q}\nITS PERIOD: {period}"])


def plan(llm: Any, q: str, some: list[Card], defined: list[str], period: str, split: list[str] = (), told: Callable[[Any], None] = lambda usage: None) -> list[dict[str, Any]]:
    """The forms the LLM filled in, checked: [{"measure": [id, by, how], "period": text, "said": text}]; [] when no source fits."""
    from supagent.llm import bounded

    messages: list[dict] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": message(q, some, defined, period)}]
    until = time.time() + SECONDS
    kept: list[dict[str, Any]] = []                        # a right form, asked again for a rule it leaves out
    for turn in range(2):
        try:
            with bounded(llm, max(5.0, until - time.time())):
                msg = llm.chat(messages, tools=FORM, max_tokens=300, tool_choice="required")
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
            got = [checked(f, some, split if re.search(r"\b(?:per|par|each|chaque)\b", norm(q)) else []) for f in forms if str(f.get("source") or "").strip().lower() not in ("none", "")][:2]
            rule = "" if turn else forgotten(got, defined)
            if not rule or until - time.time() < 8:
                return got
            kept = got
            messages += [{"role": "assistant", "content": json.dumps(forms, ensure_ascii=False)[:800]},
                         {"role": "user", "content": f"A definition of the team is not in the form. {rule}\nWhen it is about what is asked, call ask_data again with its condition; else call it again with the same form."}]
        except Wrong as ex:
            log.info("supagent: asking the data: the form was not right: %s", ex)
            if turn or until - time.time() < 5:
                return kept
            messages += [{"role": "assistant", "content": json.dumps(forms, ensure_ascii=False)[:800] or "-"},
                         {"role": "user", "content": f"Not right: {ex}. Call ask_data again with the whole form."}]
    return []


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


def checked(form: dict[str, Any], some: list[Card], asked: list[str] = ()) -> dict[str, Any]:
    """The form as what measures.py reads: the names as the source writes them. Wrong: what is not there, and what is. `asked`: what
    the question says after "by" or "per": kept though the form left it out (its answer then says what the source has not)."""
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
        if got is None:
            raise Wrong(f"{card.key} has no {what} {name} ({use}); it has {', '.join(usable[:20]) or 'none'}")
        return got

    def conditions(where: str) -> list[list[Any]]:
        out: list[list[Any]] = []
        given = form.get(where) or []
        for text in given if isinstance(given, list) else [given]:
            m = re.match(r"\s*([^=!<>]+?)\s*(!=|<>|=)=?\s*(.+?)\s*$", str(text))
            if not m:
                raise Wrong(f"a condition is written NAME=value, not {text}")
            name = real(m.group(1), f"in {where}")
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
    by = str(form.get("by") or "").strip()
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
        if calc in ("average", "sum", "maximum", "minimum", "p95", "distinct"):
            name = real(form.get("field"), "in field")
            if calc != "distinct" and card.fields.get(name) != "number":
                raise Wrong(f"{name} is no number; the number fields: {', '.join(f for f, k in card.fields.items() if k == 'number') or 'none'}")
            ident = card.idents[name]
    elif calc == "distinct":
        raise Wrong("distinct is for an index")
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
