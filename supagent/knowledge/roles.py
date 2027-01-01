"""(0.22.0) What a field is, from its type and from what it holds: a state, a category, the name of a thing, an identifier, a free text, a code, a measure and its range, a date and which one.
A list of three hundred names with "word" or "number" beside each says nothing of which one to filter by, which one to add up and which one only to show; and nobody describes three hundred
fields. It is computed when it is read, from what was learned: nothing to keep, nothing to correct after an index has changed. What a person wrote of a field always comes first."""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable

from supagent.knowledge.words import norm

RARE = 5.0                                                     # percent of the records: under it a field says nothing of most of them
FEW = 60                                                       # values that can be a line each
SHOWN = 6
_DAY = re.compile(r"(?:19|20)\d\d[-/.]?(?:0[1-9]|1[0-2])[-/.]?(?:0[1-9]|[12]\d|3[01])|(?:0[1-9]|[12]\d|3[01])[-/.](?:0[1-9]|1[0-2])[-/.](?:19|20)\d\d")
_LABEL = re.compile(r"[a-z](?:[+-]\d{1,3})?", re.I)            # D, D-1, J+2
_NAMES_ONE = {"id", "pid", "ppid", "uid", "gid", "uuid", "guid", "port", "ref", "reference", "number", "num", "no", "zip", "phone", "year", "version", "line"}
_CODE = {"code", "status", "level", "priority", "severity", "type", "class", "rank", "category", "signal", "state", "return", "exit"}
_NUMBERS = {"integer", "long", "short", "byte", "unsigned_long", "int", "bigint", "smallint", "tinyint"}
WHOLE = tuple(sorted(_NUMBERS))


@dataclass(frozen=True)
class Role:
    key: str                                                   # state | category | name | identifier | text | day | label | flag | code | measure | epoch | time | date | planned | constant | empty | word
    said: str                                                  # in a few words, for a person and for the LLM
    rare: float | None = None                                  # the percent of the records that have it, when it is low

    @property
    def text(self) -> str:
        return self.said + (f"; {_pct(self.rare)} of the records have it" if self.rare is not None else "")


def _pct(x: float) -> str:
    return "less than 1%" if 0 < x < 1 else f"only {x:.0f}%"


_DATES = [(re.compile(rf"(?:^|_)(?:{rx})(?:_|$)"), said) for rx, said in (      # another date of the record: which one, by its name
    (r"start\w*|begin\w*|begun|debut", "when it started"), (r"end(?:ed)?|clos\w+|finish\w*|complet\w*|resolved|fin|cloture", "when it ended"),
    (r"updat\w*|modif\w*|amended|chang\w*", "when it was last changed"), (r"creat\w*|open(?:ed)?|submit\w*|received?|ouvert\w*", "when it was created"),
    (r"next|due|deadline|expir\w*|matur\w*|planned|scheduled|eta|echeance|prevu\w*", "a date to come (planned, due), not when it happened"))]


def date_says(name: str) -> str:
    """What the name of a date says of it: "when it ended" for closed_on. "": nothing."""
    return next((said for rx, said in _DATES if rx.search("_".join(re.findall(r"[a-z]+|\d+", norm(re.sub(r"([a-z])([A-Z])", r"\1_\2", name)))))), "")


_SERIOUS = re.compile(r"(?:^|_|\.)(?:severity|priority|urgency|criticality|importance|gravite|priorite|urgence|log_?level|loglevel)(?:$|_|\.)", re.I)


def _some(values: Iterable[Any], many: int | None = None) -> str:
    every = [str(v)[:40] for v in values if str(v).strip()]
    return ", ".join(every[:SHOWN]) + ("..." if max(len(every), many or 0) > SHOWN else "")


def _amount(x: Any) -> str:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "?"
    return f"{x:,.0f}" if abs(x) >= 100 or x == int(x) else f"{x:,.3g}"


def _int(x: Any) -> int | None:
    return int(x) if isinstance(x, (int, float)) or str(x or "").isdigit() else None


def is_epoch(stats: dict[str, Any]) -> bool:
    """A date written as a number of seconds or of milliseconds: all its values are between 2001 and 2050."""
    try:
        lo, hi = float(stats["min"]), float(stats["max"])
    except (KeyError, TypeError, ValueError):
        return False
    return 1e9 <= lo <= hi <= 2.53e9 or 1e12 <= lo <= hi <= 2.53e12


def role(name: str, data_type: Any, stats: Any, of: dict[str, Any] | None = None, unit: str = "") -> Role | None:
    """What this field is; None: nothing was learned of it. `of`: what was learned of its index (its time field, its records, the day it was read)."""
    from supagent.light.asking import CAUSE, kind_of
    from supagent.light.entities import is_thing
    from supagent.light.finder import says_a_state
    from supagent.light.kpis import went_wrong

    stats, of, kind = stats or {}, of or {}, kind_of(data_type)
    full = stats.get("filled_pct")
    full = float(full) if isinstance(full, (int, float)) else None
    rare = full if full is not None and full < RARE else None
    tokens = set(re.findall(r"[a-z]+|\d+", norm(re.sub(r"([a-z])([A-Z])", r"\1_\2", name))))
    if stats.get("computed"):
        return Role("label" if "label" in str(stats["computed"]) else "date" if kind == "date" else "word", str(stats["computed"]))
    if full == 0:
        return Role("empty", "empty: no record has it")
    if kind == "date":
        if name == of.get("time_field"):
            return Role("time", "the time of the records")
        if to_come(stats, learned_on(of)):
            return Role("planned", "a date to come (planned, due), not when it happened", rare)
        return Role("date", date_says(name) or "another date of the record", rare)
    if kind == "number":
        if is_epoch(stats):
            return Role("epoch", "a date written as a number", rare)
        few = [str(v) for v in stats.get("few") or []]
        if tokens & _NAMES_ONE and not few:
            return Role("identifier", "a number that names something: never added up", rare)
        if few and (tokens & _CODE or len(few) <= 3 and str(data_type).lower() in _NUMBERS and not unit):
            return Role("code", f"a code: {_some(few)}", rare)
        if stats.get("min") is None:
            return None
        return Role("measure", f"a measure{f' in {unit}' if unit else ''}, from {_amount(stats['min'])} to {_amount(stats.get('max'))}", rare)
    if not kind:
        return None
    if str(data_type or "").lower() == "boolean":
        return Role("flag", "yes or no (true, false)", rare)
    values, many = [str(v) for v in stats.get("values") or []], _int(stats.get("cardinality"))
    said = [v for v in values if v.strip()]
    if stats.get("text") == "free":
        return Role("text", "a free text: to show, not to split by", rare)
    if said and all(_DAY.fullmatch(v) for v in said):
        return Role("day", f"a day written as a word: {_some(said[-2:])}", rare)
    if said and all(_LABEL.fullmatch(v) for v in said) and any(re.search(r"\d", v) for v in said):
        return Role("label", f"a label of days: {_some(said, many)}", rare)
    seen = _int(stats.get("sampled")) or _int(of.get("sampled_docs")) or _int(of.get("docs"))
    if many is not None and seen and many > 20 and many >= 0.9 * seen * (full if full is not None else 100.0) / 100:
        return Role("identifier", "one for each record: it names a record", rare)
    if not values:
        return Role("name", f"names{f', {many:,} of them' if many else ''}", rare) if is_thing(name) else Role("word", f"many values{f' ({many:,})' if many else ''}", rare) if many else None
    if many == 1 and len(said) == 1:
        return Role("constant", f"always {said[0][:40]}", rare)
    if (many or len(values)) <= FEW and _SERIOUS.search(name) and CAUSE.search(name) is None:      # ("severity: how it ended or is going: critical, minor")
        return Role("state" if says_a_state(name) else "category", f"how serious it is: {_some(values, many)}", rare)
    if (many or len(values)) <= FEW and (says_a_state(name) or CAUSE.search(name) is not None or any(went_wrong(v) for v in said) and not is_thing(name)) and not (is_thing(name) and not says_a_state(name)):
        cause = CAUSE.search(name) is not None
        return Role("cause" if cause else "state", f"{'what went wrong' if cause else 'how it ended or is going'}: {_some(values, many)}", rare)
    if is_thing(name):
        return Role("name", f"names, {many or len(values):,} of them: {_some(values, many)}", rare)
    return Role("category", f"a category, {many or len(values)} values: {_some(values, many)}", rare) if (many or len(values)) <= FEW else Role("word", f"{many:,} values: {_some(values, many)}", rare)


FEW_RARE = 4
FIRST = ("time", "state", "cause", "category", "name", "code", "label", "day", "flag", "measure", "text", "date", "planned", "word", "identifier")      # what is asked of the records, the most often first


def fields_of(index: Any, most: int = 30) -> tuple[list[tuple[str, str]], int]:
    """([(field, what it is)], how many others) of an index, for people and for the programs that ask: those that nearly every record has first, and what is asked the most. A description that
    a person wrote is what is said."""
    from superset import db
    from supagent.models import KObject

    some = []
    for f in db.session.query(KObject).filter(KObject.source_id == index.source_id, KObject.kind == "field", KObject.parent == index.name, KObject.gone_at.is_(None)):
        its = role(f.name, f.data_type, f.stats, index.stats, str(f.unit or ""))
        if its is None or its.key == "empty":
            continue
        own = " ".join(str(f.description).split())[:120] if f.description and str(f.description_source or "") == "curated" else ""
        some.append(((its.rare is not None, not own, FIRST.index(its.key) if its.key in FIRST else len(FIRST), f.name.count("."), f.name), (f.name, f"{own} ({its.text})" if own else its.text)))
    some.sort(key=lambda x: x[0])
    first = [x for x in some if not x[0][0]][:most]
    kept = first + [x for x in some if x[0][0]][:min(FEW_RARE, most - len(first))]      # (the steps of each job, that one record in a hundred has: a few of them say what they are)
    return [x for _k, x in kept], len(some) - len(kept)


# --------------------------------------------------------------------------------------------- #
# which date is the time of the records
# --------------------------------------------------------------------------------------------- #
_NOT_WHEN = re.compile(r"(?:^|_)(?:next|due|deadline|expir\w*|matur\w*|birth\w*|valid\w*|planned|scheduled|promised|target|until|eta|close[ds]?|closing|end(?:ed)?|finish\w*|resolved|amended|updated?|modified|delivered|"
                       r"response|position|cob|business|value|settle\w*|echeance|cloture|fin|prevu\w*|naissance)(?:_|$)")
_WHEN = re.compile(r"(?:^|_)(?:timestamp|event|start\w*|begin\w*|begun|creat\w*|open(?:ed)?|execut\w*|occur\w*|happen\w*|log|received?|submitted|debut|ouvert\w*)(?:_|$)")


def _at(x: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(x)[:16])
    except ValueError:
        return None


def learned_on(of: dict[str, Any] | None) -> dt.datetime | None:
    """The day an index was read."""
    return _at((of or {}).get("profiled_on"))


def to_come(stats: dict[str, Any], seen: dt.datetime | None) -> bool:
    """Its last value is more than two days after it was learned: a date that is planned."""
    last = _at(stats.get("max"))
    return last is not None and seen is not None and last > seen + dt.timedelta(days=3)


def _whole_days(stats: dict[str, Any]) -> bool:
    """Every value is the beginning of a day, in this time zone or in UTC, in summer or in winter: it says no hour."""
    a, b = _at(stats.get("min")), _at(stats.get("max"))
    return a is not None and b is not None and a.date() != b.date() and all(x.minute == 0 and (x.hour <= 2 or x.hour >= 22) for x in (a, b)) and abs((a.hour + 12) % 24 - (b.hour + 12) % 24) <= 1


def time_field_of(dates: dict[str, dict[str, Any]], votes: Counter[str] | None = None, seen: dt.datetime | None = None) -> tuple[str | None, str]:
    """(the date field that says when a record happened, why). `dates`: {field: its stats}; `votes`: {field: how many panels of the team read this index by it}; `seen`: the day it was read. The team's panels say it best:
    @timestamp can be the hour at which a night load wrote the records. Else what the field holds: nearly every record has it, it is not a date to come, it has hours; then its name."""
    if not dates:
        return None, ""
    known = {re.sub(r"\.keyword$", "", f): n for f, n in (votes or {}).items()}
    chosen = [(n, f) for f, n in known.items() for f in [f if f in dates else f"{f}_date" if f"{f}_date" in dates else f.removesuffix("_date")] if f in dates and (dates[f].get("filled_pct") is None or dates[f]["filled_pct"] >= 50)]
    if chosen:
        n, best = max(chosen, key=lambda x: (x[0], x[1]))
        return best, f"dashboards ({n} panel{'s' if n > 1 else ''})"

    def worth(f: str) -> tuple:
        st, plain = dates[f], re.sub(r"[^a-z0-9]+", "_", norm(re.sub(r"([a-z])([A-Z])", r"\1_\2", f)))
        full = st.get("filled_pct")
        return (full is None or full >= 90, not to_come(st, seen), not _whole_days(st), "timestamp" in plain, _NOT_WHEN.search(plain) is None, _WHEN.search(plain) is not None, full or 0.0)

    return max(dates, key=worth), ""                             # (as many reasons for two of them: the first one of the index)


# --------------------------------------------------------------------------------------------- #
# the same, in French
# --------------------------------------------------------------------------------------------- #
_FRENCH = [(re.compile(rx), fr) for rx, fr in (
    (r"how serious it is:", "sa gravit\u00e9 :"), (r"how it ended or is going:", "comment il a fini ou o\u00f9 il en est :"), (r"what went wrong:", "ce qui n\u2019a pas march\u00e9 :"), (r"a category, (\d+) values:", "une cat\u00e9gorie, \\1 valeurs :"),
    (r"names, ([\d,]+) of them:", "des noms, \\1 en tout :"), (r"names, ([\d,]+) of them", "des noms, \\1 en tout"), (r"a code:", "un code :"), (r"a label of days:", "un libell\u00e9 de jours :"), (r"a day written as a word:", "un jour \u00e9crit comme un mot :"),
    (r"a measure( in \S+)?, from (\S+) to (\S+)", lambda m: f"une mesure{' en' + m.group(1)[3:] if m.group(1) else ''}, de {m.group(2)} \u00e0 {m.group(3)}"), (r"yes or no \(true, false\)", "oui ou non (true, false)"),
    (r"a free text: to show, not to split by", "un texte libre : \u00e0 montrer, pas \u00e0 d\u00e9couper"), (r"a number that names something: never added up", "un num\u00e9ro qui nomme quelque chose : jamais additionn\u00e9"),
    (r"one for each record: it names a record", "un par enregistrement : il nomme l\u2019enregistrement"), (r"a date written as a number", "une date \u00e9crite comme un nombre"), (r"the time of the records", "la date des enregistrements"),
    (r"when it started", "quand il a commenc\u00e9"), (r"when it ended", "quand il a fini"), (r"when it was last changed", "quand il a chang\u00e9 en dernier"), (r"when it was created", "quand il a \u00e9t\u00e9 cr\u00e9\u00e9"),
    (r"a date to come \(planned, due\), not when it happened", "une date \u00e0 venir (pr\u00e9vue, \u00e9ch\u00e9ance), pas quand cela s\u2019est pass\u00e9"), (r"another date of the record", "une autre date de l\u2019enregistrement"),
    (r"many values \(([\d,]+)\)", "beaucoup de valeurs (\\1)"), (r"many values", "beaucoup de valeurs"), (r"([\d,]+) values:", "\\1 valeurs :"), (r"\balways ", "toujours "), (r"empty: no record has it", "vide : aucun enregistrement ne l\u2019a"),
    (r"; less than 1% of the records have it", " ; moins de 1 % des enregistrements l\u2019ont"), (r"; only (\d+)% of the records have it", " ; seulement \\1 % des enregistrements l\u2019ont"))]


def in_french(said: str) -> str:
    """What a field is, for a question in French. Its values stay as they are written."""
    for rx, fr in _FRENCH:
        said = rx.sub(fr, said, count=1)
    return said
