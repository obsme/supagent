"""(0.22.0) What a question points at by itself: "only on the job_events index", "see this chart: Status Distribution". Seen on a platform: an index was named and its name was looked
for among the values of the data (a bucket called job_events_log), or the question went to another index whose name differs by one sign and which had ended weeks before; the title of a
chart, given as an example of how to ask, became a condition.

- index: the index that is named, whatever stands between its words (-, _, ., *). It wins over everything else that the words could mean, and nothing else is read. Of several that
  are named so: the ones that have records in the period, then the ones that hold what the question names; else the person says which one;
- chart: the chart that is given as an example: its index, its conditions and what it splits by are those of the question that is asked."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable

from superset import db

from supagent.knowledge.words import norm
from supagent.light import finder

_TABLE = re.compile(r"\btables?\b", re.I)                       # (also what an answer is drawn as: "the failed jobs table")
_KIND = r"(?:index(?:es)?|indices|index[ -]patterns?|data ?sets?|jeux? de donn[e\u00e9]es|tables?)"
_NAME = r"[A-Za-z0-9_*][A-Za-z0-9_.*-]*[A-Za-z0-9_*]"
_LEAD = r"(?:\b(?:only|just|seulement|uniquement)\s+)?(?:\b(?:on|in|of|from|for|using|with|inside|dans|sur|de|du|depuis|avec)\s+)?(?:\b(?:only|just)\s+)?(?:\b(?:the|this|that|our|le|la|les|cet|cette|ce|notre)\s+|\bl['\u2019]\s*)?"
_CALLED = r"(?:(?:named|called|nomm[e\u00e9]e?|appel[e\u00e9]e?|is|=|:)\s+)?"
_BEFORE = re.compile(rf"{_LEAD}\b{_KIND}\s+{_CALLED}[\"'`\u201c]?(?P<name>{_NAME})[\"'`\u201d]?", re.I)      # the index job_events
_AFTER = re.compile(rf"{_LEAD}[\"'`\u201c]?(?P<name>{_NAME}(?:\s+[A-Za-z0-9_]+){{0,3}}?)[\"'`\u201d]?\s+{_KIND}\b(?:\s+only\b|\s+seulement\b)?", re.I)      # the job_events index, the job events index
_ALONE = re.compile(rf"{_LEAD}(?<![\w./{{=:-])(?P<name>{_NAME})(?![\w/}}=:-])", re.I)
MOST = 6                                                       # indices offered when nothing settles which one is meant


def flat(name: Any) -> str:
    """The words of a name, without what stands between them: job-events-*, job_events and Job.Events are one name."""
    return " ".join(re.findall(r"[a-z0-9]+", norm(str(name or ""))))


@dataclass
class Named:
    """An index that the question names: where it is written, as it is typed, and the indices that have this name, [(database, index)]."""
    at: tuple[int, int]
    typed: str
    found: list[tuple[int, str]]
    level: int = 0                                             # 3: written as the data write it; 2: the whole name; 1: its end; 0: a part of it


def _like(typed: str) -> re.Pattern:
    """job_events*: the names that begin so, whatever stands between the words."""
    parts = [flat(x) for x in typed.split("*")]
    return re.compile(("" if parts[0] else "(?:.* )?") + ".*".join(re.escape(p) for p in parts))


def having(typed: str, sources: set[int], part: bool = True) -> tuple[int, list[tuple[int, str]]]:
    """(how near, the indices with this name). `part`: a part of their name is enough, when nothing has the whole of it."""
    want, raw = flat(typed), re.sub(r"[-_.*]+$", "", typed.lower())
    if not want:
        return -1, []
    rx = _like(typed) if "*" in typed else None
    best, out = -1, []
    for source, kind, name in finder.index().places_of:
        if kind != "index" or source not in sources:
            continue
        its = flat(name)
        level = 3 if raw == re.sub(r"[-_.*]+$", "", name.lower()) else 2 if want == its or rx is not None and rx.fullmatch(its) else 1 if part and its.endswith(f" {want}") else 0 if part and f" {want} " in f" {its} " else -1
        if level > best:
            best, out = level, []
        if level == best and level >= 0 and (source, name) not in out:
            out.append((source, name))
    return best, out


def indices(q: str, sources: set[int]) -> list[Named]:
    """The indices that the question names, in its order. A word beside "index" is one when an index has it in its name; a name with a sign inside (job_events) is one without that word,
    when nothing else in the data is called so."""
    ix, out = finder.index(), []

    def free(at: tuple[int, int]) -> bool:
        return not any(at[0] < n.at[1] and n.at[0] < at[1] for n in out)

    def keep(m: re.Match[str], typed: str, start: int, end: int, part: bool = True) -> bool:
        level, found = having(typed, sources, part)
        if found and free((start, end)):
            out.append(Named((start, end), typed, found, level))
        return bool(found)

    for m in _BEFORE.finditer(q):
        if len(m.group("name")) > 2 and norm(m.group("name")) not in finder.STOP:
            keep(m, m.group("name"), *m.span(), _TABLE.search(m.group(0)[:m.start("name") - m.start()]) is None)
    for m in _AFTER.finditer(q):
        words = m.group("name").split()
        for n in range(len(words)):                            # ("the errors of the job events index": the longest that an index is called by)
            typed = " ".join(words[n:])
            if norm(words[n]) in finder.STOP or len(typed) < 3:
                continue
            start = m.start() if not n else m.start("name") + re.search(r"\s*".join(map(re.escape, words[:n])) + r"\s*", m.group("name")).end()
            if n and (lead := re.search(_LEAD + r"$", q[:start], re.I)) is not None:
                start = lead.start()
            if keep(m, typed, start, m.end(), _TABLE.search(m.group(0)[m.end("name") - m.start():]) is None):
                break
    for m in _ALONE.finditer(q):
        name = m.group("name")
        low = name.lower()
        own = low in ix.by_name and "*" not in name
        if own and len({n.lower() for s, kind, n in ix.places_of if kind == "index" and s in sources and flat(n) == flat(name)}) > 1:
            keep(m, name, *m.span(), False)                    # (two indices whose names differ by a sign: the one that is typed)
            continue
        if not re.search(r"[a-z0-9][-_.*]+[a-z0-9*]", low) or own or low in ix.values or name.isupper() and "*" not in name:
            continue                                           # (a name of the data as they write it is read as it always was)
        keep(m, name, *m.span(), "_" in name or "*" in name)
    return sorted(out, key=lambda n: n.at)


def going_on(index: tuple[int, str], sources: set[int], since: dt.datetime | None) -> str:
    """The index with the same name, but for its signs, that has records in the period: the one that is named has ended. "": there is none."""
    from supagent.light import asking

    same = [(s, n) for s, kind, n in finder.index().places_of if kind == "index" and s in sources and flat(n) == flat(index[1]) and n.lower() != index[1].lower()]
    stats = _stats(same)
    alive = list(dict.fromkeys(n for s, n in same if (s, n) in stats and asking.ended(stats[(s, n)], since) is None))
    return alive[0] if len(alive) == 1 else ""


def without(q: str, some: Iterable[Named]) -> str:
    """The question without the names of its indices."""
    for n in sorted(some, key=lambda n: -n.at[0]):
        q = f"{q[:n.at[0]].rstrip()} {q[n.at[1]:].lstrip()}"
    return re.sub(r"\s+([?.!,;:])", r"\1", " ".join(q.split())).strip()


_INSIDE = re.compile(r"\b(?:what|which|que|quoi|qu|quels?|quelles?|describe|explain|contains?|contient|contenu|contents?|inside|fields?|columns?|champs?|colonnes?|decri\w+|expli\w+|tell me about|parle\w*|montre\w*|show)\b")
_OF_FIELDS = frozenset(finder.stem(w) for w in "field fields column columns champ champs colonne colonnes data donnee donnees record records information info contain contains contient contenu content contents inside describe explain show montre there have has hold holds about "
                       "useful main utile utiles know read stored store".split())


def asks_inside(q: str, rest: str) -> bool:
    """(0.22.0) "What is inside the notices index?", "which fields does it have?": what was learned of it, no figure. `rest`: the question without the name of the index. Its values, and what
    the records say ("which errors are in it today"), are other questions."""
    from supagent.light import form

    plain = norm(rest)
    if _INSIDE.search(norm(q)) is None or re.search(r"\b(?:values?|valeurs?)\b", plain):
        return False
    return re.search(r"\b(?:fields|columns|champs|colonnes)\b", plain) is not None or re.search(form.VALUES, plain) is None and not {w for w in finder.words_of(rest) if w not in finder.ASKING} - _OF_FIELDS


def instead(q: str, n: Named, name: str, french: bool) -> str:
    """The same question, on this index."""
    after = q[n.at[1]:].lstrip()
    return f"{q[:n.at[0]].rstrip()} {'dans' if french else 'in'} {name}{'' if re.match(r'[?.!,;:]', after) else ' '}{after}".strip()


def _stats(found: Iterable[tuple[int, str]]) -> dict[tuple[int, str], Any]:
    from supagent.models import KObject

    some = set(found)
    rows = db.session.query(KObject.source_id, KObject.name, KObject.stats).filter(KObject.kind == "index", KObject.name.in_({n for _s, n in some}), KObject.gone_at.is_(None))
    return {(s, n): st or {} for s, n, st in rows if (s, n) in some}


def settled(some: list[Named], places: dict[str, list[tuple]], since: dt.datetime | None) -> tuple[list[tuple[int, str]], dict[tuple[int, str], Any]]:
    """(the indices that are meant, those of the same name that ended before the period). Two names of one index ("on job_events, in the lab_job_events* index") say it better than one."""
    from supagent.light import asking

    sets = [n.found for n in some]
    both = [x for x in sets[0] if all(x in s for s in sets[1:])]
    found = both or list(dict.fromkeys(x for s in sets for x in s))
    stats = _stats(found)
    over = {x: last for x in found if (last := asking.ended(stats.get(x), since)) is not None}
    found = [x for x in found if x not in over] or found
    if len({n for _s, n in found}) > 1 and places:
        held = [sum(any(p[0] == "field" and (p[1], p[3]) == x for p in its) for its in places.values()) for x in found]
        found = [x for x, h in zip(found, held) if h == max(held)]
    if len(sets) > 1 and not both:                             # ("the errors of the runs index and of the trades index": both are asked)
        return found, over
    exact = [x for x in found if any(re.sub(r"[-_.*]+$", "", n.typed.lower()) == re.sub(r"[-_.*]+$", "", x[1].lower()) for n in some)]
    return exact or found, over


# --------------------------------------------------------------------------------------------- #
# a chart, given as an example
# --------------------------------------------------------------------------------------------- #
_CHART = r"(?:charts?|graphs?|panels?|visuali[sz]ations?|viz|dashboards?|graphiques?|panneaux?|visualisations?|courbes?)"
# "like the chart X", "as in the X chart"; never "failed jobs as a chart", which says how to draw the answer
_LIKE = re.compile(rf"\b(?:(?:like|same as|based on|follow(?:ing|s)?|according to|selon|d['\u2019]apr[e\u00e8]s|suivant|suis)(?!\s+(?:an?|une?)\b)|"
                   rf"(?:as|comme|utilise[rz]?|us(?:e|ing))(?:\s+(?:in|on|dans|sur))?\s+(?:the|this|that|our|same|le|la|cet?|cette|notre))\b(?:\s+[\w\[\]()\"'.-]+){{0,8}}?\s+{_CHART}\b", re.I)
_HOW = re.compile(r"\b(?:(?:to |you |will |should )*(?:know|see|learn|understand|find)\s+how\b|how to (?:query|ask|read|filter|count|request|get)|(?:savoir|voir|comprendre)\s+comment\b|comment (?:demander|filtrer|requ[e\u00ea]ter|compter|lire)|"
                  r"(?:as|for)\s+(?:an\s+)?example|par exemple|comme exemple)", re.I)
_SEE = re.compile(rf"\b(?:see|look(?:ing)? at|check|open|voir|vois|voyez|regarde[rz]?|cf\.?)\b(?:\s+\w+){{0,2}}?\s+{_CHART}\b", re.I)
_REQUEST = re.compile(r"\b(?:how (?:many|much|long|often)|count|number of|give|list|combien|nombre de|donne[rz]?|compte[rz]?|liste[rz]?)\b", re.I)


@dataclass
class Chart:
    """A chart as an example of how to ask."""
    ident: int                                                 # supagent_board_card.id
    title: str
    rest: str                                                  # the question without it
    index: str = ""
    only: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
    by: list[str] = field(default_factory=list)
    time: str = ""

    @property
    def said(self) -> str:
        return ", ".join(f"{f} {op} {' / '.join(v)}" for f, op, v in self.only)


def is_example(q: str, empty: bool) -> bool:
    """A chart is named to show how to ask, not to be read. `empty`: the answer before had found nothing, and "see this chart: ..." is said of it."""
    return _LIKE.search(q) is not None or _HOW.search(q) is not None and re.search(rf"\b{_CHART}\b", q, re.I) is not None or empty and _SEE.search(q) is not None


def chart(q: str, allowed: Callable[[int], bool], empty: bool = False) -> Chart | None:
    """The chart that the question gives as an example: the longest title that it writes. None: it gives none, or no chart has this title."""
    from supagent.models import BoardCard

    if not is_example(q, empty):
        return None
    ix, words = finder.index(), [(m.start(), m.end(), norm(m.group(0))) for m in re.finditer(r"[^\W_]+", q)]
    said, best = [w for _a, _b, w in words], None
    charts = [n for n, w in enumerate(said) if re.fullmatch(_CHART, w)]      # (its title comes after this word, or just before it: "failed jobs, like the chart X" is of X)
    for doc, kind in enumerate(ix.kinds):
        if finder.KINDS[kind] != "panel":
            continue
        title = flat(ix.names[doc]).split()
        if len(" ".join(title)) < 8 or best is not None and len(title) <= len(best[1]) or not set(title) <= set(said):
            continue
        at = next((n for n in range(len(said) - len(title) + 1) if said[n:n + len(title)] == title and any(c < n or c == n + len(title) for c in charts)), None)
        if at is not None and allowed(doc):
            best = (doc, title, at)
    if best is None:
        return None
    doc, title, at = best
    start, end = words[at][0], words[at + len(title) - 1][1]
    start, end = start - len(re.search(r"[\[(\"'`\u201c]*$", q[:start]).group(0)), end + len(re.match(r"[\])\"'`\u201d]*", q[end:]).group(0))
    rest = f"{q[:start]} {q[end:]}"
    for rx in (_LIKE, _SEE, _HOW):
        rest = rx.sub(" ", rest)
    out = Chart(ix.idents[doc], ix.names[doc], " ".join(rest.split()).strip(" ,;:.-"))
    card = db.session.get(BoardCard, out.ident)
    if card is not None:
        out.index = next((str(u)[6:] for u in card.uses or [] if str(u).startswith("index:")), "")
        _read(card, out)
    return out


def asks_itself(rest: str) -> bool:
    """What stands beside the chart is a question of its own ("how many errors of SHOP, like the chart X?"), not a remark on the one before ("we should have errors, see ...")."""
    return _REQUEST.search(rest) is not None


def _read(card: Any, out: Chart) -> None:
    """The conditions of a chart, what it splits by and its time field, as its system keeps them. What cannot be read so (a condition in SQL) is left out."""
    spec = card.spec or {}
    if card.system == "superset":
        from superset.models.slice import Slice

        from supagent.knowledge import charts as K

        s = db.session.get(Slice, int(spec.get("chart") or 0))
        if s is None:
            return
        params, ds = K._params(s), getattr(s, "datasource", None)
        out.time = str((ds is not None and K.time_column(params, ds)) or params.get("granularity_sqla") or "")
        out.by = [x for x in K.dims_of(params, out.time) if isinstance(x, str)]
        for f in K.filters_of(params, {out.time})[0]:
            op, v = {"==": "=", "IN": "=", "!=": "!=", "NOT IN": "!="}.get(str(f.get("op") or "").upper(), ""), f.get("val")
            values = tuple(str(x) for x in (v if isinstance(v, list) else [v]) if x not in (None, ""))
            if op and values:
                out.only.append((str(f["col"]), op, values))
    elif card.system == "osd":
        from supagent.light.cards import plain_field

        out.index, out.time = str(spec.get("index") or out.index), str(spec.get("time") or "")
        out.only = [(plain_field(f), op, v) for part in spec.get("filter") or [] for f, op, v in _conditions(part)]
        out.by = [plain_field(b["field"]) for p in (spec.get("parts") or [])[:1] for b in p.get("buckets") or [] if isinstance(b, dict) and b.get("field") and b.get("field") != out.time]


def _conditions(dsl: Any) -> list[tuple[str, str, tuple[str, ...]]]:
    """The plain conditions of an OpenSearch query: one field is one of these values, or is not."""
    if not isinstance(dsl, dict) or len(dsl) != 1:
        return []
    (kind, x), = dsl.items()
    if kind in ("term", "match", "match_phrase", "terms") and isinstance(x, dict) and len(x) == 1:
        (name, v), = x.items()
        v = next((v[k] for k in ("value", "query") if k in v), None) if isinstance(v, dict) else v
        values = tuple(str(y) for y in (v if isinstance(v, list) else [v]) if y not in (None, ""))
        return [(str(name), "=", values)] if values else []
    if kind != "bool" or not isinstance(x, dict):
        return []
    each = {k: [_conditions(y) for y in (v if isinstance(v, list) else [v])] for k, v in x.items() if k in ("filter", "must", "should", "must_not")}
    out = [c for k in ("filter", "must") for some in each.get(k, []) for c in some]
    out += [(f, "!=", v) for some in each.get("must_not", []) if len(some) == 1 for f, op, v in some if op == "="]
    either = each.get("should") or []
    if either and not (each.get("filter") or each.get("must")) and all(len(s) == 1 and s[0][1] == "=" for s in either) and len({s[0][0] for s in either}) == 1:
        out.append((either[0][0][0], "=", tuple(dict.fromkeys(v for s in either for v in s[0][2]))))
    return out
