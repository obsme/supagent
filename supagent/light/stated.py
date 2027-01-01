"""(0.20.1) What a question states by itself, that nobody has to guess: a condition written on a field ("POSITION_LABEL = D", "for the position label D"), the
fields to show ("with their category and their description"), and the sentences that explain before the one that asks ("The fields of the errors are STATUS, ...").

Seen: these were left to the LLM alone. It forgot one, or wrote another in a way that was refused, and the figure was given without the condition, or a page of the
wiki in its place. What is written is applied by the code, whoever fills in the form; what the data cannot hold is said."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Iterable

from supagent.knowledge.words import STOP, norm, stem
from supagent.light import finder

MOST = 6                                                       # conditions of one question
PLACES = 40                                                    # indices with this field that are kept
_NAME = r"@?[A-Za-z_][\w@]*(?:[.-][\w@]+)*"
_QUOTED = r"\"[^\"\n]{1,80}\"|'[^'\n]{1,80}'|\u201c[^\u201d\n]{1,80}\u201d"
_BARE = r"[A-Za-z0-9_][\w.:@/+-]*"
_WRITTEN = re.compile(rf"(?<![\w.@-])(?P<name>{_NAME})\s*(?P<op>!=|<>|==?)\s*(?P<value>{_QUOTED}|{_BARE})")
_NEXT = re.compile(rf"\s*(?:\||,|\bor\b|\bou\b)\s*(?P<value>{_QUOTED}|{_BARE})(?!\s*(?:!=|<>|=|<|>))", re.I)
_AFTER = re.compile(rf"\s+(?:(?:value|valeur)\s+)?(?:(?:is|of|equals?|est|vaut|:|=)\s+|:\s*)?(?P<value>{_QUOTED}|{_BARE})")      # (0.22.1) "slot_label value D-1"
# (0.22.1) "for yesterday's slot_label value (D-1)": one label of a day, where something is asked. Anything else in brackets is a remark: "STATUS (OK, FAILED)", "by CAUSE (DESC)"
_IN_BRACKETS = re.compile(r"\s+(?:(?:value|valeur)\s+)?[(\[]\s*(?P<value>[A-Z](?:[+-]\d{1,3})?)\s*[)\]]")
_ASKED_FOR = re.compile(r"\b(?:for|with|where|whose|having|pour|avec|dont|o[u\u00f9])\s+(?:(?:the|an?|le|la|les|une?)\s+)?(?:[\w-]+['\u2019]s\s+)?$", re.I)
_WORDS = re.compile(r"[A-Za-z@_][\w@]*")
_NONE = {"null", "none", "nil", "empty", "missing", "true", "false"}


@dataclass(frozen=True)
class Said:
    """A condition, as it was typed: the field as the data write it, = or !=, the values; where it is in the question."""
    name: str
    op: str
    values: tuple[str, ...]
    at: tuple[int, int]
    label: bool = False                                        # of a metric

    @property
    def text(self) -> str:
        return f"{self.name}{self.op}{'|'.join(self.values)}"


def fields(ix: Any) -> dict[str, str]:
    """{the name in lower case: as the data write it} of the fields of the indices and the labels of the metrics."""
    got = getattr(ix, "field_names", None)
    if got is None or got[0] != len(ix.names):
        kind = finder.KINDS.index("field")
        some = {n.lower(): n for n, k in zip(ix.names, ix.kinds) if k == kind}
        labels = {p[2].lower(): p[2] for found in ix.values.values() for p in found if p[0] == "label"}
        ix.field_names = got = (len(ix.names), some, labels)
    return {**got[2], **got[1]}


def _value(text: str) -> str:
    return text[1:-1].strip() if text[:1] in "\"'\u201c" else text.rstrip(".:/-+")


def _as_data(text: str) -> bool:
    """Written like a value, and not like a word of the sentence: MEMORY, D, D-1, robot-3, "in quotes"."""
    if text[:1] in "\"'\u201c":
        return True
    v = _value(text)
    return bool(v) and norm(v) not in STOP and (v.isupper() or re.search(r"\d", v) is not None and re.search(r"[A-Za-z]", v) is not None or "_" in v)


def _spoken(q: str, known: dict[str, str]) -> list[tuple[str, int, int]]:
    """The fields written without "=": POSITION_LABEL, or "position label" when a field of several words has this name. (the field, its start, its end)"""
    words, out, i = list(_WORDS.finditer(q)), [], 0
    while i < len(words):
        for n in (4, 3, 2, 1):
            some = words[i:i + n]
            if len(some) < n or any(q[a.end():b.start()] not in (" ", "-") for a, b in zip(some, some[1:])):
                continue
            text = "_".join(w.group(0) for w in some)
            if text.lower() in known and (n > 1 or "_" in text.strip("_") or "@" in text or text.isupper() and len(text) > 2):
                out.append((known[text.lower()], some[0].start(), some[-1].end()))
                i += n - 1
                break
        i += 1
    return out


def conditions(q: str, ix: Any = None) -> list[Said]:
    """The conditions that the question writes on a field, in their order."""
    if not re.search(r"[=_@A-Z\"'\u201c]", q or ""):
        return []
    ix = ix or finder.index()
    kept = getattr(ix, "stated", None)
    if kept is None:
        kept = ix.stated = {}
    if q in kept:
        return kept[q]
    known, out = fields(ix), []

    def more(end: int, values: list[str], of: str = "") -> int:
        while len(values) < 12 and (m := _NEXT.match(q, end)) and _as_data(m.group("value")) and (v := _value(m.group("value"))).lower() not in known:
            if of and not any(p[2] == of for p in ix.values.get(v.lower(), ())) and not (_TYPED_DAY.fullmatch(v) and _TYPED_DAY.fullmatch(values[0])):
                break                                          # (0.22.1) "slot_label D-1 or D-2" are two, "slot_label D-1, SHOP" one: only the first was kept
            values.append(v)
            end = m.end()
        return end

    for m in _WRITTEN.finditer(q):
        name, v = known.get(m.group("name").lower()), _value(m.group("value"))
        if name is None or not v or v.lower() in _NONE:        # (whether it has a value: the form says it)
            continue
        values = [v]
        end = more(m.end(), values)
        out.append(Said(name, "!=" if m.group("op") in ("!=", "<>") else "=", tuple(values), (m.start(), end)))
    taken = [s.at for s in out]
    for name, a, b in _spoken(q, known):
        if any(x <= a < y for x, y in taken):
            continue
        m = _ASKED_FOR.search(q[:a]) and _IN_BRACKETS.match(q, b) or _AFTER.match(q, b)
        if m is None or not _as_data(m.group("value")) or _value(m.group("value")).lower() in known or re.fullmatch(r"[\d.,]+", _value(m.group("value"))):
            continue
        values = [_value(m.group("value"))]
        end = more(m.end(), values, name) if m.re is _AFTER else m.end()
        out.append(Said(name, "=", tuple(values), (a, end)))
    labels = ix.field_names[2] if getattr(ix, "field_names", None) else {}
    out = sorted((Said(s.name, s.op, s.values, s.at, s.name.lower() in labels) for s in out), key=lambda s: s.at)[:MOST]
    if len(kept) > 500:
        kept.clear()
    kept[q] = out
    return out


def places(q: str, ix: Any, sources: set[int] | None) -> dict[str, list[tuple[str, int, str, str, str]]]:
    """The values of these conditions, as finder.Index.places gives a value it has learned: {"D": [("field", source, "POSITION_LABEL", "batch-jobs", "D")]}."""
    out: dict[str, list[tuple[str, int, str, str, str]]] = {}
    for s in conditions(q, ix):
        if s.op != "=" or len(s.values) != 1:
            continue
        v, low = s.values[0], s.name.lower()
        known = [p for p in ix.values.get(v.lower(), ()) if p[2].lower() == low and (sources is None or p[1] in sources)]
        found = known or [("field", ix.sources[d], ix.names[d], ix.parents[d], v) for d in ix.by_name.get(low, ())
                          if finder.KINDS[ix.kinds[d]] == "field" and (sources is None or ix.sources[d] in sources)][:PLACES]
        if not found and s.label:
            found = [("label", source, s.name, parent, v) for source, parent in sorted({(p[1], p[3]) for some in ix.values.values() for p in some if p[0] == "label" and p[2].lower() == low
                                                                                        and (sources is None or p[1] in sources)})[:PLACES]]
        if found:
            out[v] = found
    return out


_DAY = r"[A-Za-z][+-]\d{1,3}"
_TYPED_DAY = re.compile(rf"(?<![\w.:/@+-]){_DAY}(?!\w|[+-]\d|[.:/]\w)")
_ASKED_DAY = re.compile(r"(?<=[=|])\s*[\"']?([A-Za-z](?:[+-]\d{1,3})?)[\"']?\s*(?=$|\|)")


def labels(q: str) -> set[str]:
    """The labels of days that are typed: {"D-1", "W+2"}."""
    return {m.group(0).upper() for m in _TYPED_DAY.finditer(q)}


def as_typed(form: dict[str, Any], q: str) -> dict[str, Any]:
    """(0.22.1) The form with the label of a day that the question types: D-1 stays D-1 when the LLM writes D+1, or D. Only when there is no doubt: one that is typed is asked nowhere, and one with the
    same letter is asked that nobody typed."""
    typed = labels(q)
    figures = [f for f in form.get("figures") or [] if isinstance(f, dict)] if typed else []
    texts = [str(x) for f in figures for k in ("only", "part") for x in (f.get(k) if isinstance(f.get(k), list) else [f.get(k) or ""])]
    asked = {v.upper() for x in texts for v in _ASKED_DAY.findall(x)}
    alone = {m.group(0).upper() for m in re.finditer(r"(?<![\w+-])[A-Za-z](?![\w+-])", q)}
    left, other = typed - asked, asked - typed - alone
    if len(left) != 1 or len(other) != 1 or (mine := next(iter(left)))[0] != (its := next(iter(other)))[0]:
        return form

    def put(x: Any) -> Any:
        return _ASKED_DAY.sub(lambda m: mine if m.group(1).upper() == its else m.group(0), x) if isinstance(x, str) else [put(y) for y in x] if isinstance(x, list) else x
    named = [{**f, **{k: put(f[k]) for k in ("only", "part") if k in f}, "name": re.sub(rf"(?<![\w+-]){re.escape(its)}(?![\w+-])", mine, str(f.get("name") or ""))} for f in figures]
    return {**form, "figures": named}


def without(q: str, ix: Any = None) -> str:
    """The question without its conditions: the words that say what is asked."""
    for s in reversed(conditions(q, ix)):
        q = f"{q[:s.at[0]]} {q[s.at[1]:]}"
    return q


# --------------------------------------------------------------------------------------------- #
# the sentences that explain, and the one that asks
# --------------------------------------------------------------------------------------------- #
_ENDS = re.compile(r"(?<=[.!?;])\s+(?=[^\s])|\s*\n+\s*")
_REQUEST = re.compile(r"\?\s*$|\b(?:give|show|list|tell|find|get|count|compare|plot|draw|display|how|why|need|want|can you|could you|donne[rz]?|montre[rz]?|affiche[rz]?|liste[rz]?|"
                      r"trouve[rz]?|(?<!qui )compte[rz]?|compare[rz]?|combien|quel(?:le)?s?|pourquoi|veux|voudrais|peux[- ]tu|pouvez[- ]vous)\b"
                      r"|^\W*(?:(?:and|so|then|now|et|alors|puis)\s+)?(?:which|who|when|where|qui|quand|what(?!\s+(?:matters?|counts?|is (?:important|relevant|useful)|i|we)\b))\b", re.I)
_ASIDE = re.compile(r"\W*(?:(?:because|as|since|car|parce que|et|and|but|mais)\s+)?(?:i|we|my \w+|our \w+|j|je|on|nous|mon \w+|notre \w+)\b(?!\s+(?:only|just|always|never|call|mean|say|ne|n|appel\w*)\b)(?!['\u2019]?\s*appel)", re.I)      # who asks, and what happened to them
_RELATIVE = re.compile(r"\b(?:which|who|what|when|where|qui|quand)\b", re.I)      # in the middle: "the fields which matter are ..."; "..., which ones failed today" is a question


_DEFINES = re.compile(r"\b(?:is|are|means?|corresponds?|stands? for|holds?|contains?|refers?|est|sont|correspond(?:ent)?|signifie(?:nt)?|veut dire|contien(?:t|nent))\b|"
                      r"\b(?:matters?|look(?:ing|ed)? (?:at|in|into|for)|rely on|go by|we use|i use|check|watch|filter(?:ed)? (?:on|by)|works? with|care about|regard\w+|utilis\w+|se sert|compte(?:nt)?|importe(?:nt)?|filtre\w*)\b|\b(?:fields?|columns?|labels?|champs?|colonnes?)\b[^:]{0,60}:", re.I)


def parted(q: str) -> tuple[str, list[str]]:
    """(what is asked, the sentences that only explain it). A sentence explains when it says what fields of the data are, and asks nothing: "runs with STATUS = FAILED yesterday" has
    no verb that defines, and is a question. What light.agreed understands ("a bad run is one with STATUS = FAILED") is left to it."""
    from supagent.light import agreed
    from supagent.light import window as W

    some = [x.strip() for x in _ENDS.split(q or "") if x.strip()]
    if not some:
        return " ".join((q or "").split()), []
    known = fields(finder.index())

    def explains(x: str) -> bool:
        return _REQUEST.search(x) is None and not (_RELATIVE.search(x) and W.read(x, dt.datetime.now(), False) is not None) and _DEFINES.search(x) is not None and agreed.meaning(x) is None and not agreed.condition(x) and (bool(conditions(x)) or len({n for n, _a, _b in _spoken(x, known)}) > 1)
    told = [x for x in some if explains(x)]
    asks = [x for x in some if x not in told]
    if any(_REQUEST.search(x) for x in asks):                  # "Show me the failed jobs of today. I got the alert this morning.": the period is the one of what is asked
        asks = [x for x in asks if not (_ASIDE.match(x) and _REQUEST.search(x) is None and not conditions(x) and not finder.index().places(x) and agreed.meaning(x) is None and not agreed.condition(x))]
    return " ".join(" ".join(asks if told or len(asks) < len(some) else [q]).split()), [" ".join(x.split()) for x in told]


def whole(asks: str, told: Iterable[str]) -> str:
    """The question with the conditions of its explanations that it does not repeat: "the errors of SHOP" after "... are APPLICATION=SHOP, STATUS": it is there already."""
    ix, said = finder.index(), {norm(w) for w in re.findall(r"[\w.:@/-]+", asks)}
    own = {s.name.lower() for s in conditions(asks, ix)}
    more = [s for x in told for s in conditions(x, ix) if s.name.lower() not in own and not all(norm(v) in said for v in s.values)]
    end = "?" if asks.rstrip().endswith("?") else ""
    return f"{asks.rstrip(' ?.')} ({', '.join(dict.fromkeys(s.text for s in more))}){end}" if more else asks


_ONLY_THIS = re.compile(r"^\W*(?:(?:ok|and|now|then|so|et|puis|alors|please|but|mais|maintenant)\b[\s,]*)*(?:(?:use|take|keep|apply|add|with|only|just|filter|limit|restrict|for|on|in|to|by|it|them|that|this|where|"
                        r"prends?|mets|utilise[rz]?|garde[rz]?|applique[rz]?|ajoute[rz]?|filtre[rz]?|limite[rz]?|avec|seulement|uniquement|pour|sur|par|dans|les?|la|ca|the|please|now|instead|too|also|stp|svp|maintenant|aussi|plutot)\b[\s,]*)*[\W]*$", re.I)


def on_a_field(q: str) -> bool:
    """"same for robot-1 and STATUS = FAILED": what is before the "=" ends with the name of a field, and no verb defines: a condition. Not "a bad run is one with STATUS = FAILED"."""
    before = norm(q).split("=")[0].rstrip(" :") if "=" in (q or "") else ""
    return bool(before) and _DEFINES.search(before) is None and any(before == n or before.endswith(f" {n}") for n in fields(finder.index()))


def alone(q: str) -> list[Said]:
    """The conditions of a message that says nothing else: "Use POSITION_LABEL D-1", "and for the slot label D?", "only STATUS = FAILED": the question before, with these."""
    said = conditions(q)
    return said if said and _ONLY_THIS.match(norm(without(q))) else []


_AS_WRITTEN = re.compile(r"\w_\w|@\w|\b[A-Z]{3,}\b")            # ERROR_CATEGORY, @timestamp, STATUS


def nameless(q: str) -> str:
    """The question without the names of fields that it writes as the data do: "the runs of robot-3 by ERROR_CATEGORY" says nothing of an error. ("By error category" stays: these are words.)"""
    if not _AS_WRITTEN.search(q or ""):
        return " ".join((q or "").split())
    for _n, a, b in reversed(_spoken(q, fields(finder.index()))):
        q = f"{q[:a]} {q[b:]}" if re.fullmatch(r"@?\w+", q[a:b]) and ("_" in q[a:b] or q[a:b].isupper()) else q
    return " ".join(q.split())


def of_everything(q: str) -> bool:
    """Fields are typed, and beside them the question says only what is counted: "the runs for SLOT_LABEL D-1, by ERROR_CATEGORY" are all the runs. The LLM took the word "error" of the
    field for a condition, and counted the failed ones. False when any other word is there ("stuck", "bad"), or when it is of what came before ("these runs")."""
    from supagent.light import asking, kpis

    if not _AS_WRITTEN.search(q or ""):
        return False
    rest, ix = nameless(without(q)), finder.index()
    if rest == " ".join((q or "").split()) or re.search(r"\b(?:its?|they|them|their|those|these|that|same|il|elle|ils|elles|ca|cela|leurs?|ces|meme|pareil)\b", norm(rest)):
        return False
    things = {t for w in ix.places(rest) for t in finder.words_of(w)}
    own = {w for w in asking.words_asked(finder.words_of(asking.without_limit(rest))) if w not in things}
    return bool(own) and own <= ix.subjects and not any(kpis.went_wrong(w) for w in re.findall(r"[a-z]+", norm(rest)))


# --------------------------------------------------------------------------------------------- #
# what to show of each record
# --------------------------------------------------------------------------------------------- #
_SHOW = r"(?:show(?:ing)?|give|display(?:ing)?|list|see|affiche[rz]?|montre[rz]?|donne[rz]?|liste[rz]?)(?:\s+me|[- ]moi|\s+us|[- ]nous)?"
_LEAD = re.compile(rf"(?P<lead>(?:\s*[,;]\s*)?(?:\b(?:and|et|then|puis)\s+)?(?:(?:also|aussi)\s+)?(?:\b(?:{_SHOW}|with|including|avec)\s+)?(?:(?:also|aussi)\s+)?)(?P<whose>\b(?:their|its|leurs?|ses|the|all|les?|la)\s+)?(?=[A-Za-z_@])", re.I)
_ITEM = re.compile(r"(?P<what>[A-Za-z_@][\w@]*(?:[ -](?!(?:and|et|or|ou|with|by|for|in|on|of|from|per|par|pour|de|du|today|yesterday|this|last|please)\b)[A-Za-z_@][\w@]*){0,2})", re.I)
_AND = re.compile(r"\s*(?:,\s*(?:and\s+|et\s+)?|\band\s+|\bet\s+)(?:(?:their|its|the|leurs?|ses|les?|la)\s+)?", re.I)
_WHOSE = re.compile(r"\b(?:their|its|leurs?|ses)\s+$", re.I)


def _types(names: Iterable[str], sources: set[int] | None) -> set[str]:
    """What these fields hold: {"word"}, {"number", "word"}..."""
    from superset import db

    from supagent.light.asking import kind_of
    from supagent.models import KObject

    q = db.session.query(KObject.data_type).filter(KObject.kind == "field", KObject.gone_at.is_(None), KObject.name.in_(sorted(names)[:200])).distinct()
    return {kind_of(t) for (t,) in (q.filter(KObject.source_id.in_(sorted(sources) or [0])) if sources is not None else q)}


# (the text of an error has a name of its own in each index: ERROR_DESCRIPTION, MESSAGE, REASON)
_TEXT = frozenset(stem(w) for w in "text message msg description desc reason libelle texte raison motif".split())
_DETAILS = re.compile(r"\s*(?:,\s*)?(?:\b(?:and|et)\s+)?\b(?:(?:show(?:\s+me)?|give(?:\s+me)?|with|avec|montre[rz]?(?:[- ]moi)?|donne[rz]?(?:[- ]moi)?)\s+(?:(?:all|the|their|its|more|full|some|tous|toutes|plus de|les?|leurs?|ses|des)\s+)*(?:details?|d\u00e9tails?)"
                      r"|in (?:full )?details?|en (?:d\u00e9tails?|details?)|(?:their|leurs?)\s+(?:details?|d\u00e9tails?))\b(?!\s+(?:of|on|about|de|du|des|sur)\b)", re.I)
_DETAILS_OF = re.compile(r"\b(?:(?:all|the|some|more|les?|des|tous les|plus de)\s+)*(?:details?|d\u00e9tails?)\s+(?:of|on|about|for|de|des|du|sur)\s+(?=(?:the|all|les?|la|tous|these|those|ces|failed|last|[a-z]))", re.I)
DETAILS = "details"


def _same_kind(word: str, field: str) -> bool:
    """"server" is said of NODE, "application" of APP: the names of the same kind of thing."""
    from supagent.light.entities import family_of

    return (kind := family_of(word)) is not None and family_of(field) == kind


def _names_it(words: set[str], field: str) -> bool:
    """Each of these words (stems) is one of the field's name, or says the same: "error text" is ERROR_DESCRIPTION, "server" is NODE."""
    own = set(finder.name_tokens(field))
    return bool(words) and (all(w in own or w in _TEXT and own & _TEXT for w in words) or len(words) == 1 and _same_kind(next(iter(words)), field))


def _of_words(text: str, known: dict[str, str], sources: set[int] | None) -> bool:
    """This phrase is the name of what a record says in words (its category, its description), and no number that is calculated (its duration)."""
    exact = [n for n, a, b in _spoken(text, known) if (a, b) == (0, len(text))]
    if exact:
        return _types(exact, sources) == {"word"}
    words = {stem(norm(w)) for w in re.findall(r"[A-Za-z]+", text) if norm(w) not in STOP}
    fit = [n for n in known.values() if _names_it(words, n)]
    return bool(fit) and _types(fit, sources) == {"word"}


def to_show(q: str, sources: set[int] | None = None) -> tuple[str, list[str]]:
    """(the question without what it wants to see of each record, these things as it says them): "the errors of today, and show me their categories and their descriptions" is
    ("the errors of today", ["categories", "descriptions"]). Only names of fields that hold words: "and their duration" is a figure, left where it is. "With the details": what
    says which record each one is (DETAILS)."""
    if (d := _DETAILS.search(q) or _DETAILS_OF.search(q)) is not None:
        rest, items = to_show(f"{q[:d.start()]}{q[d.end():]}", sources)
        return " ".join(rest.split()), [*items, DETAILS]
    known = fields(finder.index())
    typed_at = [s.at for s in conditions(q)]
    for m in _LEAD.finditer(q):
        whose, led = bool(_WHOSE.search(m.group("whose") or "")), re.search(rf"\b(?:{_SHOW}|with|including|avec)\b", m.group("lead"), re.I) is not None
        if not (whose or led) or whose and not re.search(r"\w", m.group("lead")) and m.start() > 0 and q[m.start() - 1:m.start()].strip():
            continue
        at, end, items = m.end(), m.end(), []
        while (x := _ITEM.match(q, at)) is not None:
            text = x.group("what")
            if any(a < x.end() and x.start() < b for a, b in typed_at):
                break                                          # ("with STATUS = FAILED": a condition)
            typed = any((a, b) == (0, len(text)) for _n, a, b in _spoken(text, known))
            clear = bool(items) or len(own := {stem(norm(w)) for w in re.findall(r"[A-Za-z]+", text) if norm(w) not in STOP}) > 1 or bool(own & _TEXT)      # ("with the error message", "with
            if not (typed or whose or clear) or not _of_words(text, known, sources):
                break
            items.append(text)
            end = x.end()
            if (more := _AND.match(q, end)) is None:
                break
            at, whose = more.end(), whose or bool(_WHOSE.search(more.group(0)))
        if items:
            return " ".join(f"{q[:m.start()]} {q[end:]}".split()).replace(" ,", ",").strip(" ,"), items
    return q, []


def resolved(items: Iterable[str], names: dict[str, str], q: str, told: Iterable[str] = ()) -> tuple[list[str], list[str]]:
    """(the fields of this source that these words name, the words that none of them has). `names`: {field: number | word | date}; two fields with the word: the one that the
    explanations name (`told`), then the one whose other words the question says too ("errors": ERROR_CATEGORY, not JOB_CATEGORY)."""
    from supagent.light.measures import _alike

    low = {n.lower(): n for n, kind in names.items() if kind != "date"}
    said = {t for w in re.findall(r"[a-z]+", norm(q)) for t in (stem(w), *finder.others(stem(w)))}
    before = {n.lower() for x in told for n, _a, _b in _spoken(x, low)}
    out: list[str] = []
    lost: list[str] = []
    for text in items:
        hit = [n for n, _a, _b in _spoken(text, low)][:1]
        if not hit:
            words = {stem(norm(w)) for w in re.findall(r"[A-Za-z]+", text) if norm(w) not in STOP}
            fit = [n for n in low.values() if words <= set(finder.name_tokens(n))] or [n for n in low.values() if _names_it(words, n)] or [n for n in low.values() if words & {x for t in finder.name_tokens(n) for x in finder.meaning(t)}]
            best = [n for n in fit if n.lower() in before] or [n for n in fit if set(finder.name_tokens(n)) <= said | words] or fit
            hit = sorted(best, key=lambda n: (len(finder.name_tokens(n)), n))[:1] or [x for x in [_alike(text, list(low.values()))] if x]
        out += [n for n in hit if n not in out]
        lost += [] if hit else [text]
    return out[:4], lost
