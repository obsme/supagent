"""(0.21.0) "How big is the queue?", and two metrics are a queue: nothing in the question says which one, and the answer was of one of them, chosen by a coin. The person is asked,
once, with a whole question for each; what they choose is kept for everybody (light.known, listed in Teach). A program gets the same questions as its choices.

The code decides, never the LLM, and only when it matters:
* the source that was chosen and another one say the same words of the question, and each one has a word of its own that the question does not say (grid / mq);
* the other one can hold what is asked: the thing (this server, this application), the conditions, the kind of number;
* nothing settles it: what the team taught or explained, a dashboard that reads one and not the other, the conversation, a choice made before, a source fifty times larger.
A question that names one of them, in full or by its own word, is never asked back."""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from typing import Any

from supagent.knowledge.words import norm
from supagent.light import asking, finder, hosts

log = logging.getLogger(__name__)
MOST, LARGER = 4, 50
_SERVER = frozenset(finder.stem(w) for w in "server servers host hosts machine machines node nodes serveur serveurs hote hotes".split())      # (whose figure it is, never which one: node_load5)
# words of a name that say how it is measured, not what it is: two sources that differ by these only are the same thing
_HOW = frozenset(finder.stem(w) for w in """second seconds sec ms millisecond milliseconds minute minutes hour hours byte bytes percent pct ratio total totals count counts counter sum bucket created avg average mean max min maximum minimum last
    value values current currently number num nb size gauge info rate per p50 p90 p95 p99 median all the of in on by for and with day daily date time name id code type label key""".split())


def _own(name: str, common: frozenset[str] = frozenset()) -> set[str]:
    return {t for t in finder.name_tokens(name) if not t.isdigit()} - common


def _said(words: Iterable[str], own: set[str]) -> set[str]:
    """The words of the question that this name says, in its words or in those that mean the same."""
    return {w for w in words if finder.meaning(w) & own}


def _rest(words: Iterable[str], own: set[str]) -> set[str]:
    """What this name says more than the question."""
    asked = {x for w in words for x in finder.meaning(w)}
    return own - asked - _HOW


def _rivals(words: set[str], chosen: str, others: Iterable[str], common: frozenset[str] = frozenset()) -> tuple[set[str], list[str]]:
    """(the words that say them, the names that say as much of the question as the chosen one): each with something of its own, and none of the family of another (grid_queue_tasks,
    grid_queue_pending_tasks: one queue)."""
    mine = _own(chosen, common)
    said, rest = _said(words, mine), _rest(words, mine)
    if not said or not rest:                                  # (nothing of its name is asked; or it is the plain one: DURATION beside WAIT_DURATION)
        return set(), []
    out, seen = [], {_family(chosen, common, said)}
    for name in others:
        own = _own(name, common)
        family = _family(name, common, said)
        if family in seen or not said <= _said(words, own) or not _rest(words, own) - rest or not rest - _rest(words, own):
            continue
        seen.add(family)
        out.append(name)
    return said, out


def _family(name: str, common: frozenset[str], said: set[str]) -> str:
    """The first word of a name that is not asked: the program that sends it, the application whose records these are."""
    asked = {x for w in said for x in finder.meaning(w)}
    return next((t for t in finder.name_tokens(name) if t not in asked | common | _HOW and not t.isdigit()), "")


def holds(card: asking.Card, where: dict[str, list[tuple[str, int, str, str, str]]]) -> bool:
    """Whether this source can say it of the things that the question names."""
    ix = finder.index()
    for name, found in where.items():
        if any(p[0] == "field" and (p[3] == card.name or card.kind == "index" and p[1] == card.source and p[2] in card.fields and _seen(card, p[2], p[4])) or p[0] == "label" and p[1] == card.source and p[2] in card.fields and (
                (some := ix.held_by(p[1], p[2], [name, p[4]])) is None and _seen(card, p[2], p[4]) or some is not None and card.name in some) for p in found):
            continue
        if any(hosts.is_server(p[2]) for p in found) and any(hosts.is_server(f) and _seen(card, f, name) for f in card.fields):      # (instance here, EXEC_HOST there: a server is one thing)
            continue
        return False
    return True


def that_have(words: Iterable[str], where: dict[str, list[tuple[str, int, str, str, str]]], sources: set[int]) -> list[str]:
    """(0.21.0) The indices that hold the things of the question and say one of its words, the best first: "the failed jobs of SHOP", when the index named jobs has no SHOP, and the runs
    (JOB_NAME, APPLICATION = SHOP) have. A value keeps one place for each field name (light.finder), so the fields themselves are asked."""
    from superset import db

    from supagent.models import KObject

    fields = {(p[2], p[4].lower()) for found in where.values() for p in found if p[0] == "field" and p[1] in sources}
    if not fields or not words:
        return []
    rows = db.session.query(KObject.source_id, KObject.parent, KObject.name, KObject.stats).filter(
        KObject.kind == "field", KObject.gone_at.is_(None), KObject.source_id.in_(sources), KObject.name.in_({f for f, _v in fields})).order_by(KObject.id).limit(2000).all()
    held: dict[tuple[int, str], set[str]] = {}
    for source, index, name, stats in rows:
        values = {str(v).lower() for v in (stats or {}).get("values") or []}
        held.setdefault((source, index), set()).update(v for f, v in fields if f == name and v in values)
    every = {str(w).lower() for w in where}
    ix, out = finder.index(), []
    for (source, index), some in held.items():
        if not every <= some | {w for w in every if any(hosts.same(w, v) for v in some)}:
            continue
        own, inside = set(finder.name_tokens(index)), {t for f in ix.fields_of(source, index) for t in finder.name_tokens(f)}
        n = sum(2 * bool(finder.meaning(w) & own) + bool(finder.meaning(w) & inside) for w in asking.words_asked(list(words)))
        if n:
            out.append((-n, index))
    return list(dict.fromkeys(name for _n, name in sorted(out)))


def _seen(card: asking.Card, label: str, written: str) -> bool:
    """The values of this label that were learned have it, or are not all of them."""
    some = card.values.get(label)
    return not some or not card.whole.get(label) or written.lower() in {v.lower() for v in some} or hosts.is_server(label) and any(hosts.same(written, v) for v in some)


def _explained(card: asking.Card, words: set[str]) -> bool:
    """Somebody wrote what it is, with these words."""
    text = card.said if not re.match(r"\s*(?:Probably|Sans doute)\b", card.said or "") else ""
    return bool(text) and bool(_said(words, set(finder.text_tokens(text))))


def sources(q: str, words: Iterable[str], measure: tuple, card: asking.Card | None, some: list[asking.Card], where: dict[str, list[tuple[str, int, str, str, str]]],
            settled: bool = False) -> tuple[set[str], list[asking.Card]]:
    """(the words of the question that several sources say, these sources: the chosen one first); (set(), []): it is clear. `settled`: those that something put aside too, to offer them
    under the answer."""
    from supagent.light import several

    asked = {w for w in words if w not in finder.ASKING and not w.isdigit() and w not in _SERVER}
    if card is None or not asked or card.name in q:
        return set(), []
    same = [c for c in some if c is not card and c.kind == card.kind and c.name != card.name and (card.kind == "index" or (c.metric_type or "gauge") == (card.metric_type or "gauge"))]
    common = frozenset(set.intersection(*(_own(c.name) for c in some if c.kind == "index"))) if card.kind == "index" and sum(c.kind == "index" for c in some) > 1 else frozenset()
    said, names = _rivals(asked, card.name, [c.name for c in same], common)
    out = [c for n in names for c in same if c.name == n][:MOST - 1]
    out = [c for c in out if holds(c, where) and (card.kind != "index" or several._same_in(measure, c, q) is not None)]      # pylint: disable=protected-access
    word = {w for w in said if w not in _own(card.name)}        # ("incidents", and the chosen index is named for the tickets: a dashboard does not settle what the name of the other says)
    out = [c for c in out if settled or not (card.shown and not c.shown and not (word and word <= _own(c.name))) and not (_explained(card, said) and not _explained(c, said)) and not (card.docs > LARGER * max(1.0, c.docs) and card.kind == "index")]
    return (said, [card, *out]) if out else (set(), [])


def named_so(said: set[str], cards: list[asking.Card]) -> asking.Card | None:
    """The one that is called by the word itself, when the chosen one is not: "open incidents" is of the incidents, with an index of tickets beside. None: the names settle nothing."""
    if not cards or not said or said & _own(cards[0].name):
        return None
    some = [c for c in cards[1:] if said <= _own(c.name)]
    return some[0] if len(some) == 1 else None


def fields(q: str, words: Iterable[str], measure: tuple, card: asking.Card | None) -> tuple[set[str], list[str]]:
    """The same for the number that is read in one index: "the average amount", and it has AMOUNT_NET and AMOUNT_GROSS."""
    asked = {w for w in words if w not in finder.ASKING and not w.isdigit() and w not in _SERVER}
    name = next((f for f, i in card.idents.items() if i == measure[0]), "") if card is not None and card.kind == "index" else ""
    if not name or name in q or card is None or card.fields.get(name) != "number" or name in card.notes:
        return set(), []
    others = [f for f, k in card.fields.items() if k == "number" and f != name and f not in card.keys and f not in card.of_others and card.units.get(f, "") == card.units.get(name, "")]
    said, some = _rivals(asked, name, others, frozenset(_own(card.name)))
    return (said, [name, *some[:MOST - 1]]) if some else (set(), [])


def written(q: str, said: set[str]) -> str:
    """These words as the question writes them."""
    return " ".join(dict.fromkeys(w for w in re.findall(r"[^\W\d_][\w-]*", q) if finder.stem(norm(w)) in said))


def asked_of(q: str, name: str, french: bool) -> str:
    """The question, of this source: it names it, and is never asked back again."""
    end = re.search(r"\s*[?.!]*\s*$", q)
    at = end.start() if end is not None else len(q)
    return f"{q[:at]} {'dans' if french else 'in'} {name}{'?' if '?' in q[at:] else ''}"


def with_field(q: str, what: str, name: str, french: bool) -> str:
    """The same for a field: its name in the place of the word, "the average AMOUNT_NET"."""
    from supagent.light import meant

    said = meant.put(q, what, name)
    return said if said != q else asked_of(q, name, french)


def kept(q: str, words: Iterable[str], sources_: set[int]) -> list[tuple[str, str]]:
    """[(the words, the source)] that a person chose for them before, when this question names no source; []: nobody was asked."""
    from supagent.light import known

    ix, asked = finder.index(), {w for w in words if w not in finder.ASKING}
    if not asked or ix.named(q, sources_):
        return []
    return [(what, means) for what, means, _since in known.words_kept() if {finder.stem(w) for w in norm(what).split()} <= asked and any(ix.sources[d] in sources_ for d in ix.by_name.get(means.lower(), ()))]
