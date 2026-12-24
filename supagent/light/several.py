"""(0.18.0) A question that asks for several things: two dates ("yesterday compared with last Monday"), several figures ("orders, returns and
late shipments by country"), of several sources ("the servers with the most failed jobs, and their CPU"), a computation between them ("the
orders minus the refunds"), one line per day.

The code owns what must never be guessed: the dates, the split, how two sources are put side by side, the arithmetic, the words of the answer.
The LLM fills in one small form, once: which source and which calculation for each figure. A figure the team taught (light.routing) or that
everybody asks (CPU, memory: light.resources) needs no LLM at all."""

from __future__ import annotations

import ast
import datetime as dt
import json
import logging
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable

import sqlalchemy as sa
from superset import db

from supagent.knowledge.resolve import norm
from supagent.light import asking, finder
from supagent.light import window as W
from supagent.light.reading import Reading, Shared
from supagent.light.window import Window, dated

log = logging.getLogger(__name__)
MOST = 5                                                     # figures of one question
CARDS = 6                                                    # sources shown to the LLM
FIRST = 25.0                                                 # for its first try: a local model that got lost writes until it is stopped
SECONDS = 45.0                                               # for the LLM to fill in the form, its correction included
SHOWN = 15                                                   # lines of the table of an answer


# --------------------------------------------------------------------------------------------- #
# two dates
# --------------------------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Dates:
    """The period asked and the one it is compared with."""
    window: Window
    other: Window
    rest: str                                                # the question without the second one
    even: bool = True                                        # both have the same length: their totals can be compared
    cut: bool = False                                        # the second one stops at the same moment: the first is not over
    shift: dt.timedelta | None = None                        # the second is the first one, moved ("the same day last week")
    said: Window | None = None                               # the second one as it was said, before it was cut


_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
_MONTHS = ("january|february|march|april|may|june|july|august|september|october|november|december|janvier|fevrier|mars|avril|mai|juin|juillet|aout|"
           "septembre|octobre|novembre|decembre")
_LINK = r"(?:(?:the|that|those|what|it|they|we|was|were|had|on|in|of|for|from|during|at|la|le|les|l'|ce|celles?|celui|ceux|du|de|des|d'|au|aux|a|en|pendant|pour)\s*(?=\W|\b))*"
# what a period starts with, just after "compared with", "versus"...
STARTS = re.compile(rf"\s*{_LINK}\s*(?:(?:last|past|previous|this|yesterday|today|hier|avant-hier|aujourd'?\s?hui|cette|{_DAYS}|{_MONTHS})\b|"
                    rf"(?:semaine|mois|jour|nuit|week-?\s?end|day|week|month|night)\s+(?:derni|pass|prece|d'avant|before|earlier)|"
                    rf"\d{{4}}-\d\d-\d\d|\d{{1,2}}/\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th|er)?\s+(?:of\s+)?(?:{_MONTHS})\b|"
                    rf"(?:\d+|an?|one|two|three|four|une?|deux|trois|quatre)\s+(?:days?|weeks?|months?|hours?)\s+(?:ago|earlier|before)\b|il y a\b)")
STRONG = re.compile(r"\b(?:vs|versus|than|against|compar\w+(?:\s+(?:it|them|this|that|cela|ca))?\s+(?:to|with|against|a|au|aux|avec)|(?:in|by) comparison (?:to|with)|par rapport (?:a|au|aux)|contre|face a|"
                    r"(?:avec|a|au|aux|que|qu'|et) cel(?:le|les|ui|ux)(?= d)|que(?= (?:hier|la semaine|le mois|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)))(?!\w)\.?")
WEAK = re.compile(r"\b(?:with|to|and|avec|et|or|ou|a|au|aux)\b|,")
WEEKDAY = "monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
COMPARES = re.compile(r"\b(?:compar\w*|differen\w*|versus|vs|evol\w*|ecart|chang\w*)\b")
_BEFORE = r"(?:last|previous|preceding|prior|the previous|the last)"
_AVANT = r"(?:derniere?|passee?|precedente?|d'avant)"
_SAME = r"(?:the\s+)?same\s+(?:(?:week)?day|time|period|hours?|moment|date)"
_MEME = r"(?:(?:le|la|les|au|aux|du|de|des|a)\s+)*memes?\s+(?:jour|heures?|periode|moment|date|creneau)"
# "the same day last week": the period of the question, moved
SHIFTS: tuple[tuple[re.Pattern[str], int], ...] = (
    (re.compile(rf"\b{_SAME}\s+(?:of\s+|in\s+)?(?:the\s+)?{_BEFORE}\s+month\b|\b{_SAME}\s+(?:a|one) month (?:ago|earlier|before)\b|\b(?:month over month|month on month)\b|"
                rf"\b{_MEME}\s+(?:(?:de\s+|du\s+)?(?:le\s+)?mois\s+{_AVANT}|il y a (?:un|1) mois)"), 28),
    (re.compile(rf"\b{_SAME}\s+(?:of\s+|in\s+)?(?:the\s+)?{_BEFORE}\s+week\b|\b{_SAME}\s+(?:a|one) week (?:ago|earlier|before)\b|\b(?:week over week|week on week|wow)\b|"
                rf"\b(?:the\s+)?(?:week before|previous week|last week),?\s+(?:on\s+)?(?:the\s+)?same (?:week)?day\b|\b(?:a|one) week (?:earlier|before)\b|\bune semaine (?:plus tot|avant|auparavant)\b|"
                rf"\b{_MEME}\s+(?:(?:de\s+)?la\s+semaine\s+{_AVANT}|il y a (?:une|1) semaine)"), 7),
    (re.compile(rf"\b{_SAME}\s+(?:on\s+)?(?:yesterday|the day before(?! yesterday)|the previous day)\b|\b(?:day over day|day on day)\b|\b(?:the\s+)?(?:day before(?! yesterday)|previous day)\b|"
                rf"\b(?:a|one) day (?:earlier|before(?! yesterday))\b|\b{_MEME}\s+(?:d')?hier\b|\b(?:a\s+)?la veille\b|\b(?:le\s+)?jour (?:d'avant|precedent)\b"), 1),
)
# "the week before": the period of the question, just before it
JUST_BEFORE = re.compile(r"\b(?:the\s+)?(?:(?:previous|preceding) (?:one|period|week|month|\d+ (?:minutes|hours|days|weeks))|(?:week|month|period|one) before)\b|\b(?:la |le )?(?:semaine|mois|periode) (?:precedente?|d'avant)\b|\bcel(?:le|ui) d'avant\b|\b(?:les )?\d+ (?:heures|jours|semaines) (?:precedente?s|d'avant)\b")
_OPEN = dt.timedelta(minutes=10)
_JOINS = re.compile(rf"(?:{STRONG.pattern}|\b(?:with|to|and|avec|et|a|au|aux|by|in|sur)\b|,)\s*{_LINK}\s*$")


def _plain(q: str) -> str:
    return " ".join(norm((q or "").replace("’", "'")).split())


_LONE = re.compile(rf"(?<![\w/])(\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?|{_DAYS})(?![\w/])")


def _period(text: str, now: dt.datetime, french: bool) -> Window | None:
    """The period this side of a comparison names ("Monday" or "22/09" alone is a day here)."""
    text = text.strip(" ,.;:?!")
    got = (W.read(text, now, french) or (W.read("le " + text, now, french) if re.match(r"(?:mois|jour|week|semaine)\b", text) else None)) if text else None      # ("au mois dernier")
    if got is None and (m := _LONE.search(text)):
        got = W.read("on " + m.group(1), now, french)
    return got


def named(w: Window, now: dt.datetime, french: bool, until: bool = False) -> Window:
    """The period under the name people give it: "last week", "last month"; `until`: cut at the same moment as the one it is compared with."""
    midnight = dt.datetime.combine(now.date(), dt.time())
    monday, first, long = midnight - dt.timedelta(days=now.weekday()), midnight.replace(day=1), w.end - w.start
    before = (first - dt.timedelta(days=1)).replace(day=1)
    days = [(midnight, "today", "aujourd'hui"), (midnight - dt.timedelta(days=1), "yesterday", "hier")]
    longer = [(monday, "this week", "cette semaine"), (monday - dt.timedelta(days=7), "last week", "la semaine derni\u00e8re"), (first, "this month", "ce mois-ci"), (before, "last month", "le mois dernier")]
    day, hour = W.DAYS[w.end.weekday()][int(french)], f"{w.end:%H:%M}"
    if until:
        for start, en, fr in (longer if long > dt.timedelta(days=1) else days):
            if w.start == start:
                at = hour if long <= dt.timedelta(days=1) else f"{day} {hour}" if long <= dt.timedelta(days=7) else f"{w.end:%d/%m %H:%M}"
                return replace(w, label=f"{fr} jusqu\u2019\u00e0 {at}" if french else f"{en} until {at}")
        return w
    if long == dt.timedelta(days=7) and w.start == longer[1][0]:
        return replace(w, label=longer[1][2 if french else 1])
    if w.start == monday and w.end >= now - _OPEN and long > dt.timedelta(days=1):
        return replace(w, label=longer[0][2 if french else 1])
    if w.start == before and w.end == first:
        return replace(w, label=longer[3][2 if french else 1])
    if w.start == first and w.end >= now - _OPEN and long > dt.timedelta(days=7):
        return replace(w, label=longer[2][2 if french else 1])
    return w


def _like(b: Window, now: dt.datetime, french: bool) -> Window:
    """"more failures than last week?": this week, until now."""
    midnight, days = dt.datetime.combine(now.date(), dt.time()), round(b.minutes / 1440, 2)
    if b.start.time() == dt.time() and now - midnight >= dt.timedelta(hours=1):
        if days == 1:
            return Window(midnight, now, "aujourd'hui" if french else "today")
        if days == 7 and b.start.weekday() == 0:
            return Window(midnight - dt.timedelta(days=now.weekday()), now, "cette semaine" if french else "this week")
        if b.start.day == 1 and 28 <= days <= 31:
            return Window(midnight.replace(day=1), now, "ce mois-ci" if french else "this month")
    return W.default(now, french)


def _even(a: Window, b: Window, now: dt.datetime, french: bool) -> tuple[Window, bool, bool]:
    """(the second period, both have one length, it was cut): this week is compared with last week until the same moment, this morning
    with yesterday morning."""
    long, short, day = b.end - b.start, a.end - a.start, dt.timedelta(days=1)
    if abs(long - short) <= _OPEN:
        return b, True, False
    whole = b.start.time() == dt.time() and (b.end.time() == dt.time() or b.end >= now - _OPEN)
    if short < day and whole and long <= day:                 # a part of a day: the same hours of the other day
        start = dt.datetime.combine(b.start.date(), a.start.time())
        if start + short <= now:
            return Window(start, start + short, dated(start, start + short, french)), True, True
    if short <= day < long and whole and (days := round(long / day)) in (7, 28, 29, 30, 31):      # a day with a week, a month: the same day of it
        by = dt.timedelta(days=(a.start - b.start).days // 7 * 7 if days == 7 else 28)
        return Window(a.start - by, a.end - by, dated(a.start - by, a.end - by, french)), True, True
    if day < short < long and a.end >= now - _OPEN and a.start.time() == dt.time() and whole:
        return replace(b, end=b.start + short, label=dated(b.start, b.start + short, french)), True, True
    return b, False, False


_NAMED = (rf"(?:today|yesterday|the day before(?: yesterday)?|(?:last|this) (?:week|month|{WEEKDAY})|this morning|hier|avant[- ]hier|aujourd'hui|la veille|(?:la )?semaine derniere|cette semaine|ce mois(?:-ci)?|"
          rf"(?:le )?mois dernier|(?:{WEEKDAY})(?: dernier)?)")
BOTH = re.compile(rf"(?<!between )(?<!from )(?<!entre )(?<!\bde )\b{_NAMED}\s+(?:and|et)\s+(?:on\s+|for\s+|pour\s+)?{_NAMED}(?!\w)")


def dates(q: str, now: dt.datetime, french: bool = False) -> Dates | None:
    """The two periods of a question that compares them. None: it names one, or none, or compares with the usual."""
    text = _plain(q)
    now = now.replace(second=0, microsecond=0)

    def cleaned(a: int, b: int) -> str:
        return " ".join((_JOINS.sub(" ", text[:a]) + " " + text[b:]).split())
    joined = STRONG.search(text) or COMPARES.search(text) or BOTH.search(text)      # "yesterday and the day before": each of them, not their sum
    for rx, days in SHIFTS:
        m = rx.search(text)
        if m is None:
            continue
        rest = cleaned(m.start(), m.end())
        first = _period(rest, now, french)
        if first is None and not joined and not re.search(r"\bsame\b|\bmemes?\b|\bover\b|\bwow\b", m.group(0)):
            continue                                       # "and the day before?" alone moves the period, it compares nothing
        by = dt.timedelta(days=days)
        if first is None and re.search(r"\bover\b|\bon\b|\bwow\b", m.group(0)):      # "week over week": seven days, and the seven before
            first = W.read(f"last {days} days" if days > 1 else "last 24 hours", now, french)
        first = first or _like(Window(dt.datetime.combine(now.date(), dt.time()), dt.datetime.combine(now.date(), dt.time()) + dt.timedelta(days=1), ""), now, french)
        first = named(first, now, french)
        moved = Window(first.start - by, first.end - by, dated(first.start - by, first.end - by, french))
        return Dates(first, named(moved, now, french, until=first.start.time() == dt.time() and first.end.time() != dt.time()), rest, shift=by)
    m = JUST_BEFORE.search(text)
    if m is not None and joined and (first := _period(rest := cleaned(m.start(), m.end()), now, french)) is not None:
        first, by = named(first, now, french), first.end - first.start
        return Dates(first, Window(first.start - by, first.start, dated(first.start - by, first.start, french)), rest, shift=by)
    for rx in (STRONG, WEAK) if joined else ():
        for m in rx.finditer(text):
            left, right = text[:m.start()], text[m.end():]
            if not STARTS.match(right) or re.search(r"\b(?:more|less|longer|older|greater|fewer|higher|lower|plus|moins)\s*$", left) and re.match(r"\s*(?:\d|an?\b|one\b|two\b|three\b)", right):
                continue                                   # ("RISK versus PNL"; "more than 3 days ago" is a limit)
            if not left.strip(" ,.") and "," in right:         # "Compared with last Monday, how many jobs failed yesterday?"
                right, _c, left = right.partition(",")
            second = _period(right.split(",")[0], now, french) or _period(right, now, french)
            if second is None:
                continue
            first = _period(left, now, french)
            if first is None and rx is WEAK:
                continue
            first = first or _like(second, now, french)
            if (first.start, first.end) == (second.start, second.end):
                if not re.match(rf"\s*(?:(?:the\s+)?(?:last|previous)\s+)?(?:{WEEKDAY})\b", right):
                    continue                                   # "yesterday and last Wednesday", said on a Thursday: the Wednesday before
                second = Window(second.start - dt.timedelta(days=7), second.end - dt.timedelta(days=7), dated(second.start - dt.timedelta(days=7), second.end - dt.timedelta(days=7), french), True)
            if first.start < second.start:                     # "between Monday and Tuesday": what changed since the first
                first, second = second, first
            first = named(first, now, french)
            other, even, cut = _even(first, second, now, french)
            other = named(other, now, french, until=cut)
            tail = right.split(",", 1)[1] if "," in right else (t.group(0) if (t := re.search(r"\b(?:by|per|par|for each|pour chaque|for|pour|on|of|sur)\b(?!\s*(?:the\s+|la\s+|le\s+)?(?:last|this|" + _DAYS + r"|\d)).*$", right)) else "")
            return Dates(first, other, " ".join(f"{left} {tail}".split()), even, cut, said=second)
    return None


def against(first: Window, two: Dates, now: dt.datetime, french: bool) -> Dates:
    """"and compared with last Monday?" after an answer about yesterday: yesterday is the first date."""
    if two.shift is not None:
        other = Window(first.start - two.shift, first.end - two.shift, dated(first.start - two.shift, first.end - two.shift, french))
        return replace(two, window=first, other=other)
    other, even, cut = _even(first, two.said or two.other, now, french)
    return replace(two, window=first, other=named(other, now, french, until=cut), even=even, cut=cut)


# --------------------------------------------------------------------------------------------- #
# what is asked: one figure, or several
# --------------------------------------------------------------------------------------------- #
_CUTS = re.compile(r",|;|\+|/(?= )|\b(?:and|et|vs|versus|against|contre|minus|as well as|together with|along with|ainsi que|compar\w+ (?:to|with|a|au|aux|avec)|divided by|divise\w* par|"
                   r"as an? (?:percentage|percent|share|part|ratio|%) of|in (?:%|percent) of|follow(?:s|ed)?|then|puis)\b|\b(?:moins|less)(?= (?:the|les?|la|des)\b)")
RATIO = re.compile(r"\b(?:ratio|proportion|rapport|part (?=(?:de|des|du)\b)(?=.*\b(?:sur|dans|parmi)\b))")
# "the top 5 servers by failed jobs and their CPU": the servers are the lines, the failed jobs a figure
_RANKED = re.compile(r"^\W*(?:(?:the|les?|which|what|quels?|show|list|give|donne|montre)\s+(?:me\s+|moi\s+)?(?:the\s+|les\s+)?)?(?:(?:top|first|worst|best|premiere?s?|pires?)\s+)?(?:\d{1,2}\s+)?"
                     r"(?:(?:first|worst|best|premiere?s?|pires?)\s+)?([\w.-]+)\s+(?:by|par)\s+(?=\S)", re.I)
# a figure against what there is of it: "memory used as a percentage of its maximum"
OF_ITS = re.compile(r"(?:%|\b(?:percent\w*|ratio|share|part|pourcentage|proportion|compared?|comparez?|comparer|versus|vs))\b.{0,60}\b(?:max(?:imum)?|limite?s?|capacit(?:y|e|ies|es)|quotas?|plafond)\b")
MINUS = re.compile(r"\b(?:minus|difference|ecart|less the|moins (?:les?|la|des)|net of)\b")
_SPLIT = re.compile(r"\b(?:by|per|par|for each|for every|each|pour chaque|chaque)\s+(?:the\s+|l[ea]s?\s+)?[\w.-]+(?:\s+(?!(?:and|et|with|avec|plus|versus|vs|then|puis|against|contre)\b)[\w.-]+)?", re.I)
# one line for each day, each hour
TIMES = re.compile(r"\b(?:per|by|each|every|for each|par|chaque|pour chaque)\s+(hour|day|week|heure|jour|semaine)\b|\b(hour by hour|day by day|week by week|heure par heure|jour par jour|semaine par semaine)\b|"
                   r"\b(evolution|evolue\w*|over time|au fil du temps|follow(?:s|ed)?|correlat\w*|correl\w*|suit|suivent|suivi)\b")
_TIMED = {"hour": "hour", "heure": "hour", "day": "day", "jour": "day", "week": "week", "semaine": "week"}
OF_COMPARING = {finder.stem(w) for w in """versus vs than same compared comparison compare difference differences between ratio minus plus divided against its their his respective respectively both together
follow followed during while also number count memes meme celles celle ceux celui ecart entre rapport moins leur leurs ainsi evolution evolue over time each every""".split()}


def by_time(q: str, w: Window) -> str:
    """"day" for "failed jobs per day last week"; "": the question asks for no line per day or hour."""
    m = TIMES.search(_plain(q))
    if m is None:
        return ""
    said = m.group(1) or (m.group(2) or "").split(" ")[0]
    if said:
        return _TIMED[said]
    return "hour" if w.minutes <= 2 * 1440 else "day" if w.minutes <= 62 * 1440 else "week"


_FUNCTION = re.compile(r"\b(?:average|avg|mean|median|max(?:imum)?|min(?:imum)?|total|sum|p95|p99|moyenn?e?|mediane?|somme|totale?)\b")


_WHERE = re.compile(r"\s*(?:in|on|of|for|from|among|dans|sur|pour|parmi|de|du|des)\b")


def parts(q: str, values: Iterable[str], ix: Any, words_of: Any) -> list[tuple[str, list[str]]]:
    """[(a part of the question, its words)] when it asks for several things: "failed jobs and the average CPU of each server" is two. A part
    without a word of its own is none ("killed" beside "failed jobs": a value; "maximum": how, not what), but "killed jobs and failed jobs",
    with the word said again, are two. `values`: the things the question names; `words_of`: the words of a text that name data."""
    ranked = _RANKED.match(norm(q)) if top_of(q) else None
    text = _SPLIT.sub(" ", norm(q)[ranked.end():] if ranked and no_figure(ranked.group(1)) else q)
    for v in sorted(values, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(v)}(?![\w-])", " ", text)
    plain, out, seen = norm(text.replace("’", "'")), [], []
    cuts = [m.span() for m in _CUTS.finditer(plain)]
    if RATIO.search(plain) or re.search(r"\b(?:between|entre)\b", plain):
        cuts += [m.span() for m in re.finditer(r"\b(?:to|and|et|sur)\b", plain)]
    at = 0
    if COMPARES.search(plain):                               # "compare the running tasks with the capacity"
        cuts += [m.span() for m in re.finditer(r"\b(?:with|avec)\b", plain)]
    both = bool(RATIO.search(plain) or MINUS.search(plain))     # "the orders minus the refunds": refunded is a status too
    for a, b in [*sorted(set(cuts)), (len(plain), len(plain))]:
        piece, at = plain[at:a].strip(" ,.;:?!"), max(at, b)
        own = [w for w in dict.fromkeys(words_of(piece)) if w not in OF_COMPARING]
        what = {w for w in own if both or _FUNCTION.search(piece) or not value_word(w, ix)}
        which = None if _WHERE.match(piece) else set(own) - what      # its values: "killed"; None: "in the runs index" says where, not what
        if not what or any(what <= x and (which is None or y is None or which == y or not which and what != x) for x, y in seen):
            continue
        less = [x < what and (which is None or not y or y == which) for x, y in seen]
        out = [p for p, no in zip(out, less) if not no] + [(piece, own)]
        seen = [s for s, no in zip(seen, less) if not no] + [(what, which)]
    return out[:MOST]


def value_word(w: str, ix: Any) -> bool:
    """A word that says which ones, not what: "failed", "killed", "paid" are values of a field here."""
    return w in getattr(ix, "said_values", ())


_HOW = r"(?:average|avg|mean|median|max(?:imum)?|min(?:imum)?|highest|lowest|total|sum|p95|p99|moyennes?|moyen|mediane?|maximales?|maximum|minimum|minimales?|totale?|somme|nombre|number|count)"
# "how many were killed and how many failed", "average and maximum duration": one subject, two figures
TWICE = re.compile(rf"\b(?:how many|number of|count of|combien|nombre d(?:es?|u)?)\b.*\b(?:how many|number of|count of|combien|nombre d(?:es?|u)?)\b|\b{_HOW}\s*(?:,|/|&|\band\b|\bet\b)\s*(?:the\s+|la\s+|le\s+)?{_HOW}\b")
# a result between two figures, when one source alone does not hold it
RESULT = re.compile(r"(?:%|\b(?:ratio|percent\w*|minus|differen(?:ce|t from)|divided|net of|margin|proportion|share|part|rate|taux|pourcentage|moins les?|ecart|marge|rapport entre)\b)")


def two_sources(words: list[str], ix: Any, sources: set[int]) -> bool:
    """"The share of the orders that was returned": two of its words are the names of two indices, and no name has both."""
    held: list[set[str]] = []
    for w in words:
        some = {h.name.lower() for h in ix.search([w], ["index"], sources, 40)}
        if some and not any(some & x for x in held):
            held.append(some)
        elif some:
            held = [x & some or x for x in held]
    return len(held) > 1


def asked_several(q: str, two: Dates | None, some: list[Any], timed: str) -> bool:
    """The question asks for more than one figure, or for one figure in more than one way."""
    plain = _plain(q)
    return two is not None or len(some) > 1 or bool(timed) or bool(OF_ITS.search(plain)) or bool(TWICE.search(plain)) or bool(OF_ALL.search(plain))


# --------------------------------------------------------------------------------------------- #
# the plan: which figures, over which dates, side by side by what, and what is computed from them
# --------------------------------------------------------------------------------------------- #
@dataclass
class Plan:
    names: list[str] = field(default_factory=list)           # what the question calls each figure, in the order of the measures
    by: str = ""                                             # what each line is: "server", "@day"; "": one total each
    formulas: list[tuple[str, str]] = field(default_factory=list)      # ("failure rate", "100 * A / B")
    other: Window | None = None                              # the second date
    even: bool = True
    lowest: bool = False
    french: bool = False
    window: Window | None = None                             # the days all were read over, when one of them has dates without hours
    top: int = 0                                             # "the top 5": the lines shown
    limited: bool = False                                    # "above 80%": only those were kept
    share: bool = False                                      # "and their part of the total": a column more

    def kept(self) -> dict[str, Any]:
        o = self.other
        return {"names": self.names, "by": self.by, "formulas": [list(f) for f in self.formulas], "even": self.even, "lowest": self.lowest, "top": self.top, "share": self.share,
                "other": [o.start.isoformat(), o.end.isoformat(), o.label] if o is not None else None}


def again(kept: dict[str, Any]) -> Plan:
    """The plan of the last answer, for a follow-up."""
    o = kept.get("other")
    return Plan([str(x) for x in kept.get("names") or []], str(kept.get("by") or ""), [(str(a), str(b)) for a, b in kept.get("formulas") or []],
                Window(dt.datetime.fromisoformat(o[0]), dt.datetime.fromisoformat(o[1]), str(o[2])) if o else None, bool(kept.get("even", True)), bool(kept.get("lowest")), top=int(kept.get("top") or 0), share=bool(kept.get("share")))


def follows(last: dict[str, Any], window: Window | None, french: bool) -> Plan:
    """The plan of the last answer over the new period: compared with the same weekday before, when it was; else with nothing."""
    plan = again(last["plan"])
    if plan.other is not None and window is not None and last.get("period"):
        by = dt.datetime.fromisoformat(last["period"][0]) - plan.other.start
        if (window.start, window.end) == tuple(dt.datetime.fromisoformat(x) for x in last["period"][:2]):
            return plan
        plan.other = Window(window.start - by, window.end - by, dated(window.start - by, window.end - by, french)) if plan.even and by.total_seconds() % 604800 == 0 else None
    return plan


SYSTEM = asking.SYSTEM.split("Rules:\n")[0].replace("ask_data", "ask_figures").replace(
    "with a form, a program writes the query, runs it for the period and for the same period of the weeks before, and compares.",
    "with one form; a program reads each figure, puts them side by side and does the arithmetic.") + """The question asks for several figures, or for one figure over two dates. Rules:
- "figures": one entry for each different thing that is asked (at most 5), in the order of the question. The same figure over two dates is ONE entry: the program \
reads both dates by itself, never write a date or a period.
- Use only the sources, fields, labels and values of the message, written as they are there. Choose for each figure the source whose description and fields fit it best. \
The same things counted in an index and by a counter (runs, failures, orders): the index.
- "name": what the question calls it, 1 to 4 words, in the language of the question.
- "only" keeps the records or series this figure is about (failed: the status that says failed). None that the question does not ask. A condition said of one figure is not \
one of the others: "how many requests failed and the average latency" is the latency of ALL requests. The definitions of the team are orders for every figure about that thing.
- "by", once for all figures: the field or label that gives one line for each ("which servers", "per application"); empty: one total each. The sources may write it differently: \
give the name in the source of the first figure.
- "average and maximum duration", "how many failed and how many were killed": two entries.
- "compute": only when the question asks for a result between figures (a ratio, a difference, a percentage of, per customer): A is the first figure, B the second... \
"100 * A / B", "A - B". Else leave it out.
- A source marked READY is a figure already: calculate = ready, nothing else.
- No source holds a figure, or only something near it: source "none" for that one, with its name.
""" + "HOW AN INDEX IS ASKED" + asking.SYSTEM.split("HOW AN INDEX IS ASKED")[1]

FORM = [{"type": "function", "function": {
    "name": "ask_figures", "description": "The figures the question asks for.",
    "parameters": {"type": "object", "properties": {
        "figures": {"type": "array", "minItems": 1, "maxItems": MOST, "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "source": {"type": "string", "description": "S1, S2...; none"},
            "calculate": {"type": "string", "enum": [*(c for c in asking.CALCULATE if c != "share"), "ready"]},
            "field": {"type": "string", "description": "the number field (the field for distinct); empty for count"},
            "only": {"type": "array", "items": {"type": "string"}, "description": "e.g. [\"STATUS=FAILED\"]"}}, "required": ["name", "source", "calculate", "field", "only"]}},
        "by": {"type": "string"},
        "compute": {"type": "array", "maxItems": 2, "items": {"type": "object", "properties": {"name": {"type": "string"}, "formula": {"type": "string"}}, "required": ["name", "formula"]}}},
        "required": ["figures"]}}}]

EXAMPLE = ('{"figures":[{"name":"failed runs","source":"S1","calculate":"count","field":"","only":["STATUS=ERROR","STATUS=TIMEOUT"]},'
           '{"name":"average duration","source":"S2","calculate":"average","field":"DURATION","only":[]}],"by":"TEAM","compute":[]}')


@dataclass
class Known:
    """A figure that needs no LLM: taught by the team, or one everybody asks."""
    measure: tuple[int, list[str], dict[str, Any]]
    name: str
    text: str                                                # for the LLM, when others are left to it


_EXTREME = re.compile(r"\b(?:max\w*|min(?:imum|imale?s?)?|longest|shortest|slowest|fastest|biggest|largest|plus (?:longs?|longues?|courte?s?|lente?s?))\b")


def gather(whole: tuple[str, list[str]], some: list[tuple[str, list[str]]], sources: set[int], allowed: Callable[[int], bool], first: list[Any] = (), before: list[int] = (),
           apart: bool = False) -> list[asking.Card]:
    """The sources of each part, the best two, then those of the whole question: a part alone finds what the whole hides (each source holds
    a few of all its words only), the whole says what a part left out ("the average latency": of the pricing). `apart`: one part of several is left,
    the others are known."""
    cut = len(some) > 1 or apart and bool(some)
    found: list[list[asking.Card]] = [asking.cards(p, own, sources, allowed, least=0.5) for p, own in some if own] if cut else []
    for i, (p, _own) in enumerate(some if cut else ()):
        if i < len(found) and not found[i] and (ids := finder.by_meaning(p, 3)):
            found[i] = asking.cards(p, [], sources, allowed, first=[h for h in _hits(ids) if h.source in sources])
    every = asking.cards(whole[0], whole[1], sources, allowed, first, 0.3 if cut else asking.ENOUGH, before)
    out: list[asking.Card] = []
    most = min(CARDS, max(3, len(some) + 1))                 # (each one is a second of reading for a local LLM)
    turns = [every[:1], *[f[:2] for f in found], every[1:]] if found else [every]
    for c in [c for n in range(3) for f in turns for c in f[n:n + 1]]:
        if len(out) < most and not any(x.kind == c.kind and x.name.lower() == c.name.lower() for x in out):
            key = f"S{len(out) + 1}"
            out.append(replace(c, key=key, text=re.sub(r"^S\d+", key, c.text)))
    if _EXTREME.search(_plain(whole[0])):                      # the longest job: a histogram does not have it, the number field of an index of the same thing does
        held = {t for c in out if c.kind == "index" for f, kind in c.fields.items() if kind == "number" for t in finder.name_tokens(f)}
        kept = [c for c in out if not (c.name.endswith("_bucket") and set(finder.name_tokens(c.name)) & held)]
        out = [replace(c, key=f"S{i + 1}", text=re.sub(r"^S\d+", f"S{i + 1}", c.text)) for i, c in enumerate(kept)]
    return out


def _hits(ids: list[int]) -> list[Any]:
    from supagent.models import KObject

    rows = {o.id: o for o in db.session.query(KObject).filter(KObject.id.in_(ids), KObject.gone_at.is_(None))}
    return [finder.Hit(o.kind, o.id, o.name, o.parent or "", o.source_id, 1.0, 0.5) for o in (rows.get(i) for i in ids) if o is not None]


def _form(msg: dict[str, Any]) -> dict[str, Any] | None:
    """The form of an answer: a tool call, or JSON written as text."""
    texts = [(c.get("function") or {}).get("arguments") for c in msg.get("tool_calls") or []]
    content = str(msg.get("content") or "")
    if "{" in content:
        texts.append(content[content.index("{"):content.rindex("}") + 1] if "}" in content else "")
    got = []
    for t in texts:
        try:
            x = json.loads(t or "{}") if isinstance(t, str) else t
        except ValueError:
            continue
        if isinstance(x, dict):
            got.append(x)
    whole = next((x for x in got if isinstance(x.get("figures"), list) and x["figures"]), None)
    if whole is None and (loose := [x for x in got if "source" in x]):      # (a model that calls once for each figure)
        whole = {"figures": loose, "by": next((x["by"] for x in loose if x.get("by")), "")}
    return whole


_COMPUTES = re.compile(r"(?:%|\b(?:ratio|rate|share|part|percent\w*|minus|differen\w*|divided|net|margin|less|per|proportion|compar\w*|versus|vs|sum|total|together|average|mean|"
                       r"taux|pourcentage|moins|ecart|marge|par|rapport|somme|ensemble|moyenne?)\b)")


def fill(llm: Any, q: str, some: list[asking.Card], known: list[Known], defined: list[str], period: str, split: list[str], told: Callable[[Any], None] = lambda usage: None,
         before: str = "") -> tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]] | None:
    """The form the LLM filled in, checked: ([(measure, its source)], the plan, the names of the figures no source holds). None: nothing fits."""
    from supagent.llm import bounded

    ready = {f"R{n}": k for n, k in enumerate(known, 1)}
    head = "\n\n".join(["SOURCES:\n" + "\n".join([f"{key}: READY. {k.text}" for key, k in ready.items()] + [c.text for c in some])] + (
        ["DEFINITIONS OF THE TEAM (to apply when the question is about that thing):\n" + "\n".join(asking.as_form(defined))] if defined else []) + ([f"BEFORE IN THIS CHAT:\n{before}"] if before else []) + [
        f"QUESTION: {q}\nITS DATES (read by the program): {period}" + ("\nIt asks for a result between figures: fill in compute." if RESULT.search(_plain(q)) else "")])
    messages: list[dict] = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": head}]
    until, best = time.time() + SECONDS, None
    for turn in range(2):
        with bounded(llm, max(5.0, min(FIRST if not turn else SECONDS, until - time.time()))):
            try:
                msg = llm.form(messages, FORM, 600, EXAMPLE)
            except Exception as ex:  # pylint: disable=broad-except   (what was right the first time is kept)
                from supagent.runner import Cancelled

                if not isinstance(ex, Cancelled) and not turn and "no answer within" in str(ex):
                    log.info("supagent: several figures: the form took too long, asked once more: %s", ex)
                    continue
                if best is None or isinstance(ex, Cancelled):
                    raise
                return best
        told(getattr(llm, "last_usage", None))
        got = _form(msg)
        try:
            if got is None:
                raise asking.Wrong("call ask_figures with its figures")
            new, wrong = _checked(got, q, some, ready, split, defined)
            best = new if new is not None else best            # (what was right the first time is kept)
            if new is not None and not wrong and not turn:
                wrong = asking.completed(q, [{"measure": m, "only": m[2]["only"], "card": c} for m, c in best[0] if c is not None],
                                         " ".join([k.name for k in known] + [f"{c[0]} {v}" for k in known for c in k.measure[2].get("only") or [] for v in c[2]]))
            if not wrong:
                return best
            raise asking.Wrong(wrong)
        except asking.Wrong as ex:
            log.info("supagent: several figures: the form was not right: %s", ex)
            if turn or until - time.time() < 8:
                return best
            messages += [{"role": "assistant", "content": json.dumps(got, ensure_ascii=False)[:1200] if got else "-"},
                         {"role": "user", "content": f"Not right: {ex}. Call ask_figures again with the whole form."}]
    return best


LOWEST = re.compile(r"\b(?:least|lowest|fewest|smallest|le moins|la moins|les moins|plus bas|plus petite?s?)\b")
_LOSS = r"(?:lost|loses?|losing|loss(?:es)?|perdu\w*|perd|pertes?)"
_MOST = r"(?:most|biggest|largest|worst|le plus|plus (?:gros\w*|grande?s?|fortes?))"
LOST_MOST = re.compile(rf"\b{_LOSS}\b.*\b{_MOST}\b|\b{_MOST}\b.*\b{_LOSS}\b|\b(?:worst|pires?)\b.*\b(?:pnl|p ?& ?l|results?|resultats?)\b")
SIGNED = {"pnl", "profit", "result", "gain", "margin", "income", "resultat", "marge", "earning"}


def lost_most(q: str, measure: tuple, name: str) -> bool:
    """"Which desk lost the most?": of a profit, the lowest total comes first; an LLM reads "the most" as the highest, or takes one record's minimum.
    Changes the calculation. "The most packet loss" is of no profit: False."""
    text = _plain(q)
    if not LOST_MOST.search(text) or not SIGNED & {finder.stem(t) for t in finder.name_tokens(name)}:
        return False
    if measure[2].get("agg") in ("min", "max") and not re.search(r"\b(?:min\w*|max\w*)\b", text):
        measure[2]["agg"] = "sum"
    measure[2]["lowest"] = True
    return True


# "which applications have no failed job?": the names that the figure does not have. Only a question that asks which ones: in "orders by country
# without the test orders", "without" leaves something out, which is the opposite
_NONE = re.compile(r"\b(?:which|what|who|quels?|quelles?|lesquel\w*)\b(?:[\w' -]{1,60}?\b(?:(?:have|has|had|with)\s+(?:had\s+)?(?:no|zero)\b|(?:did|do|does|have|has|had)(?: not|n't)\s+(?:have|had|run)(?:\s+any)?\b|"
                   r"without any\b|(?:ont|a|avec)\s+(?:eu\s+)?(?:zero|aucune?)\b|n'(?:ont|a|avaient|avait)\s+(?:eu\s+)?(?:pas|aucune?)\b(?:\s+eu)?(?:\s+d(?:e\b|'))?|sans aucune?\b)|\s+\w+\s+(?:without|sans)\b)")
_RANKS = re.compile(r"\b(?:most|least|fewest|highest|lowest|biggest|largest|top|first|by|per|each|plus|moins|premiers?|premieres?|par|chaque)\b")
_BUT = re.compile(r"\b(?:without|sans|except|excluding|excepte|sauf|hors|other than|not counting)\b")


def who_has_none(q: str) -> str | None:
    """What the ones that are asked for have none of ("failed job today"); None: the question is not that one."""
    text = _plain(q)
    m = None if _RANKS.search(text) else _NONE.search(text)
    return _BUT.split(text[m.end():])[0].strip() if m else None


TOP = re.compile(r"\b(?:top|first|premiere?s?|meilleure?s?|pires?|worst|best)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:first|worst|best|highest|lowest|biggest|busiest|slowest|premiere?s?|meilleure?s?|pires?)\b"
                 r"|\b(?:the|les)\s+(\d{1,2})\s+\w+\s+(?:with the (?:most|least|highest|lowest)|(?:qui ont|avec|ayant) le (?:plus|moins))\b")


def positive(q: str, measure: tuple) -> None:
    """"Which applications had no error?": the errors of each are counted, and the ones without any are said by the code. An LLM may count the
    others ("not failed"). Changes the calculation, for what the question says there are none of, and for nothing else."""
    how, of = measure[2], who_has_none(q)
    if not of or not isinstance(how, dict) or not measure[1]:
        return
    said = set(finder.words_of(of))
    for _i in range(2):
        said |= {finder.stem(x) for w in said for x in finder.others(w)}
    how["agg"] = "count" if how.get("agg") == "distinct" else how.get("agg")
    how["only"] = [[c[0], "=", c[2]] if c[1] == "!=" and all(set(finder.name_tokens(str(v))) & said for v in c[2]) else c for c in how.get("only") or []]


def top_of(q: str) -> int:
    """5 for "the top 5 servers", "the 5 servers with the most failures"; 0: the question does not say how many."""
    m = TOP.search(_plain(q))
    return int(next(x for x in m.groups() if x)) if m else 0


_NO_DATA = set("which ones one who whom lesquels lesquelles lequel laquelle quels quelles qui ago before same last this now hour hours day days week weeks month months minute minutes yesterday today hier avant "
               "aujourd hui heure heures jour jours semaine semaines mois il y a an une un".split())


def no_figure(name: str) -> bool:
    """"top 5 servers", that an LLM may write as a figure: a rank and things, nothing that is calculated."""
    from supagent.light.entities import is_thing

    if OF_ALL.search(_plain(name)):                            # ("and their share of the total": a column of the first figure)
        return True
    every = re.findall(r"[a-z]+", _plain(name))
    words = [w for w in every if w not in ("the", "les", "top", "first", "worst", "best", "highest", "lowest", "most", "premiers", "of", "by", "per", "par") and w not in _NO_DATA]
    return bool(every) and all(is_thing(w) or is_thing(w.rstrip("s")) for w in words)


def _alike(a: tuple, b: tuple) -> bool:
    """The same calculation, of the same records."""
    def key(m: tuple) -> tuple:
        return int(m[0]), m[2].get("agg"), sorted((str(c[0]).lower(), c[1], tuple(sorted(str(v).lower() for v in c[2]))) for c in m[2].get("only") or [])
    return key(a) == key(b)


_THEIRS = re.compile(r"\b(?:their|its|his|her|leurs?|ses|son|sa|these|those|ces|of them|of which|dont)\b")


def _checked(got: dict[str, Any], q: str, some: list[asking.Card], ready: dict[str, Known], split: list[str], defined: list[str]) -> tuple[Any, str]:
    """((measures, plan, not held) or None, what is wrong): the figures that are right are kept, whatever the others."""
    measures: list[tuple[tuple, asking.Card | None]] = []
    names, lost, wrong, place = [], [], [], {}
    by = str(got.get("by") or "").strip()
    for n, f in enumerate(got["figures"][:MOST]):
        if not isinstance(f, dict):
            continue
        name, source = " ".join(str(f.get("name") or "").split())[:60], str(f.get("source") or "").strip()
        if source.lower() in ("none", ""):
            lost.append(name or "?")
            continue
        mine = next((k for key, k in ready.items() if key.lower() == source.lower()), None)
        try:
            if mine is not None:
                measure, card = mine.measure, None
                name = name or mine.name
            else:
                if str(f.get("calculate") or "") == "ready":
                    f = {**f, "calculate": ""}
                measure, card = _one({**f, "by": by}, q, some, split, defined)
                lost_most(q, measure, next((n for n, i in card.idents.items() if i == measure[0]), card.name))
        except asking.Wrong as ex:
            wrong.append(f"{name or source}: {ex}")
            continue
        if any(m == measure for m, _c in measures):              # the same figure twice, for two dates: once
            place[n] = next(i for i, (m, _c) in enumerate(measures) if m == measure)
            continue
        place[n] = len(measures)
        measures.append((measure, card))
        names.append(name or f"figure {n + 1}")
    if not measures:
        return None, "; ".join(wrong)
    for k in ready.values():                                   # known without the LLM, and it said nothing of it: the question asks it all the same
        if len(measures) < MOST and not any(_alike(m, k.measure) for m, _c in measures):
            measures.append((k.measure, None))
            names.append(k.name)
    if len(measures) > 1 and not _THEIRS.search(_plain(q)):    # "the refund amount and the number of returns": the word of REFUND_EUR limits no returns
        fields = [set(finder.name_tokens(next((n for n, i in c.idents.items() if i == m[0]), ""))) if c is not None else set() for m, c in measures]
        for i, (m, _c) in enumerate(measures):
            other = set().union(*(f for j, f in enumerate(fields) if j != i)) - set(finder.text_tokens(names[i]))
            m[2]["only"] = [c for c in m[2].get("only") or [] if c[1] != "=" or c[0].lower() in {str(d).lower() for d in defined} or not all(set(finder.name_tokens(str(v))) and set(finder.name_tokens(str(v))) <= other for v in c[2])]
    lost = [x for x in lost if not any(norm(x) == norm(k.name) for k in ready.values()) and not no_figure(x)]
    letters = {chr(65 + n): chr(65 + i) for n, i in place.items()}
    formulas = []
    if _COMPUTES.search(_plain(q)):
        for c in got.get("compute") or [] if isinstance(got.get("compute"), list) else []:
            text = str(c.get("formula") or "") if isinstance(c, dict) else ""
            text = re.sub(r"\b([A-E])\b", lambda m: letters.get(m.group(1), "?"), text.replace("\u00d7", "*").replace("%", ""))
            if not text or worth(text, [1.0] * len(measures)) is None or len(set(re.findall(r"[A-E]", text))) < 2:
                continue
            formulas.append((" ".join(str(c.get("name") or "").split())[:60] or text, text))
    split_by = next((m[1][0] for m, _c in measures if m[1]), "")
    if split_by:                                               # (a known figure has no split of its own when the question's "by" says the rank: "servers by failed jobs")
        measures = [((m[0], [split_by], m[2]) if c is None and not m[1] else m, c) for m, c in measures]
    if split_by:
        names = [re.sub(r"\s+(?:by|per|par|for each|pour chaque)\s+[\w ]+$", "", x, flags=re.I) or x for x in names]
    share = bool(split_by and OF_ALL.search(_plain(q)))
    if share and len(measures) == 2 and _of_same(measures[0][0], measures[1][0]):      # "their part of the failures": of all of them, no failure rate of each
        measures, names, formulas = measures[:1], names[:1], []
    formulas = formulas or ([] if share else implied(q, measures, names))
    levels(measures, formulas)
    return (measures, Plan(names, split_by, formulas, share=share), lost), "; ".join(wrong)


OF_ALL = re.compile(r"\b(?:their|its|leurs?) (?:own )?(?:part|share|percentage|percent|proportion|pourcentage)\b|\b(?:part|share|percentage|proportion) of the (?:total|whole)\b|% of the total\b|\b(?:part|pourcentage|proportion) du total\b")


def _of_same(a: tuple, b: tuple) -> bool:
    """Two counts of the same records, one of them limited more: 90 failed of 1,000."""
    return int(a[0]) == int(b[0]) and a[2].get("agg") == b[2].get("agg")


def _one(form: dict[str, Any], q: str, some: list[asking.Card], split: list[str], defined: list[str]) -> tuple[tuple, asking.Card]:
    """One figure, as measures.py reads it. A source without the split gives its total; a condition on a thing that nobody named is left out."""
    try:
        got = asking.checked(form, some, split, q)
    except asking.Wrong as ex:
        if "(in by)" not in str(ex) and "by needs a word field" not in str(ex):
            raise
        got = asking.checked({**form, "by": ""}, some, (), "")
        if (near := akin(str(form.get("by") or ""), got["card"])):
            got["measure"][1] = [near]
    card = got["card"]
    got["measure"][2]["only"] = [c for c in got["measure"][2]["only"] if not invented(c, q, defined) and not (      # (every value there is: no condition)
        c[1] == "=" and len(c[2]) > 1 and card.whole.get(c[0]) and {v.lower() for v in card.values.get(c[0]) or []} <= {v.lower() for v in c[2]})]
    return tuple(got["measure"]), got["card"]


def akin(name: str, card: asking.Card) -> str:
    """The field of this source that names the same things as this one: "application" is `app` here (light.entities: the families of names)."""
    from supagent.light.entities import family_of

    family = family_of(name) if name else None
    return next((f for f, kind in card.fields.items() if kind == "word" and family is not None and family_of(f) == family and f.lower() != "job"), "")


def invented(c: list[Any], q: str, defined: list[str] = ()) -> bool:
    """A condition on a thing (an application, a server) whose name is neither in the question nor in what the team defined."""
    from supagent.light.entities import is_thing

    if not is_thing(c[0]) or c[1] not in ("=", "!="):
        return False
    said = set(re.findall(r"[a-z0-9]{2,}", norm(" ".join([q, *defined]))))
    return not any(t in said or any(len(t) > 3 and len(w) > 3 and w[:4] == t[:4] for w in said) for v in c[2] for t in re.findall(r"[a-z0-9]{2,}", norm(str(v))))


def apart(measures: list[Any], said: set[str]) -> dict[str, str]:
    """{label: the thing} the question limits every figure to, taken out of their conditions; {}: they are not about the same one ("RISK
    against PNL")."""
    from supagent.light.entities import is_thing
    from supagent.light.talk import alike

    some = [(m, c) for m in measures for c in m[2].get("only") or [] if is_thing(c[0]) and c[1] == "=" and any(v.lower() in said for v in c[2])]
    if not some or any(len(c[2]) != 1 or c[2][0].lower() != some[0][1][2][0].lower() or not alike((c[0], c[2][0]), (some[0][1][0], some[0][1][2][0])) for _m, c in some):
        return {}
    if len({id(m) for m, _c in some}) < len(measures):         # one figure only is about it: "the failed jobs of RISK and all the jobs"
        return {}
    for m, c in some:
        m[2]["only"].remove(c)
    return {some[0][1][0].lower(): some[0][1][2][0]}


def implied(q: str, measures: list[Any], names: list[str]) -> list[tuple[str, str]]:
    """What the words themselves say to compute from two figures: "minus", "ratio of A to B", "as a percentage of its maximum"."""
    text = _plain(q)
    if len(measures) != 2:
        return []
    if MINUS.search(text) and not re.search(r"\b(?:differen\w*|ecart) (?:between|entre) (?:the |la |le |l')?(?:last|this|yesterday|today|week|month|hier|aujourd|semaine|mois|\w+day\b)", text):
        return [(f"{names[0]} - {names[1]}", "A - B")]
    if RATIO.search(text) or OF_ITS.search(text) or re.search(r"%|\b(?:percent\w*|pourcentage|share|rate|taux|part (?:de|des|du|of))\b", text):
        first, second = (set(finder.text_tokens(n)) for n in names)      # "orders" is what the "returned orders" are a part of
        a, b = (1, 0) if re.search(r"\b(?:max\w*|limit\w*|capac\w*|total|quota\w*|plafond|all|every|tou[st]\w*)\b", norm(names[0])) or first < second else (0, 1)
        return [(f"{names[a]} / {names[b]}", f"100 * {chr(65 + a)} / {chr(65 + b)}")]
    return []


def levels(measures: list[Any], formulas: list[tuple[str, str]]) -> None:
    """The memory used over its maximum: the sum of both, for one of each; the average of the series of one over the average of the other
    says something else as soon as they do not have the same series."""
    for _name, text in formulas:
        two = [measures[ord(x) - 65] for x in re.findall(r"[A-E]", text)] if re.fullmatch(r"\s*(?:100\s*\*\s*)?[A-E]\s*/\s*[A-E]\s*(?:\*\s*100\s*)?", text) else []
        if two and all(c is not None and c.kind == "metric" and c.metric_type == "gauge" and m[2].get("agg") == "avg" and not re.search(r"ratio|percent|pct|celsius|utili[sz]ation", c.name, re.I) for m, c in two):
            for m, _c in two:
                m[2]["agg"] = "sum"


# --------------------------------------------------------------------------------------------- #
# the arithmetic
# --------------------------------------------------------------------------------------------- #
def worth(formula: str, values: list[float | None]) -> float | None:
    """A formula over the figures A, B, C...: numbers, letters, + - * / and brackets, nothing else. None: a value is missing, or a division by 0."""
    def of(n: Any) -> float | None:
        if isinstance(n, ast.Expression):
            return of(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.Name) and len(n.id) == 1 and 0 <= ord(n.id) - 65 < len(values):
            return values[ord(n.id) - 65]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = of(n.operand)
            return None if v is None else -v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = of(n.left), of(n.right)
            if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0):
                return None
            return a + b if isinstance(n.op, ast.Add) else a - b if isinstance(n.op, ast.Sub) else a * b if isinstance(n.op, ast.Mult) else a / b
        raise ValueError(formula)
    try:
        return of(ast.parse(formula.strip(), mode="eval")) if len(formula) <= 120 else None
    except (ValueError, SyntaxError, RecursionError):
        return None


# --------------------------------------------------------------------------------------------- #
# read, all at the same time
# --------------------------------------------------------------------------------------------- #
def read(username: str, measures: list[tuple[int, list[str], Any]], plan: Plan, shared: Shared, seconds: float) -> list[Reading]:
    """Every figure over the period, then over the second date (in the same order, marked with its name)."""
    from supagent.light.entities import bare
    from supagent.light.measures import TIMES, read_each

    timed, until = plan.by in TIMES, time.monotonic() + seconds
    jobs = []
    for ident, by, how in measures:
        how = {**(how if isinstance(how, dict) else {"agg": how, "only": [], "part": []}), "all": True, **({} if by or timed else {"whole": True})}
        jobs.append((ident, [plan.by] if timed else list(by or []), how, shared, plan.other is None and not timed and (shared.window.minutes <= 2 * 1440 or not how.get("resource"))))
    then = Shared(plan.other, shared.now, where=shared.where, exact=True) if plan.other is not None else None
    got = read_each(username, jobs + ([(i, by, how, then, False) for i, by, how, _s, _u in jobs] if then is not None else []), seconds)
    first, second = got[:len(jobs)], got[len(jobs):]
    whole = next((r.whole for r in first if r.whole is not None), None)
    if whole is not None and len(first) > 1 and (rest := [n for n, r in enumerate(first) if r.whole is None and r.state != "unknown"]) and (left := until - time.monotonic()) > 2:
        plan.window = Window(whole.start, whole.end, dated(whole.start, whole.end, plan.french))      # one table, one period: the days of the one that has no hours
        same = Shared(plan.window, shared.now, where=shared.where, exact=True)
        for n, r in zip(rest, read_each(username, [(*jobs[n][:3], same, jobs[n][4]) for n in rest], left)):
            first[n] = r
    if then is not None and plan.even:                       # a source read by whole days, or up to its last record: the second date the same way
        by_ = shared.window.start - plan.other.start
        moved = [(n, r.window) for n, r in enumerate(first) if r.window is not None and (r.window.start, r.window.end) != (shared.window.start, shared.window.end)]
        left = until - time.monotonic()
        if moved and left > 2:
            redo = [(*jobs[n][:3], Shared(Window(w.start - by_, w.end - by_, plan.other.label), shared.now, where=shared.where, exact=True), False) for n, w in moved]
            for (n, _w), r in zip(moved, read_each(username, redo, left)):
                second[n] = r
    for r in second:
        r.at = plan.other.label
    for r, name in zip(first + second, plan.names * 2):
        r.called = name
    lead = max(first, key=lambda r: bool(r.every), default=None)
    if lead is not None and plan.by and not timed and len(first) > 1:      # the first names of one figure, in another that has too many to be read whole
        top = [k for k, _v in sorted(first[0].every.items(), key=lambda x: x[1] if plan.lowest else -x[1])[:SHOWN]]
        redo2 = [(n, [k for k in top if bare(k) not in {bare(x) for x in r.every}]) for n, r in enumerate(first) if n and not r.full and r.state != "unknown"]
        redo2 = [(n, lost) for n, lost in redo2 if lost]
        left = until - time.monotonic()
        if redo2 and left > 2:
            more = read_each(username, [(jobs[n][0], jobs[n][1], {**jobs[n][2], "among": {(jobs[n][1] or [plan.by])[0]: lost}}, shared, False) for n, lost in redo2], left)
            for (n, _l), r in zip(redo2, more):
                first[n].every.update({k: v for k, v in r.every.items() if k not in first[n].every})
    return first + second


# --------------------------------------------------------------------------------------------- #
# side by side
# --------------------------------------------------------------------------------------------- #
@dataclass
class Column:
    name: str
    unit: str | None
    adds: bool
    now: dict[str, float]
    then: dict[str, float] | None = None
    odd: dict[str, float | None] = field(default_factory=dict)      # an unusual value -> its change in %
    computed: bool = False
    until: str = ""                                                  # over time: its last record; after it nothing is known, which is no 0

    def value(self, key: str, then: bool = False) -> float | None:
        some = self.then if then else self.now
        got = (some or {}).get(key)
        if got is None and self.until and not then and key > self.until:
            return None
        return 0.0 if got is None and self.adds and some is not None else got


def side_by_side(readings: list[Reading], plan: Plan) -> tuple[list[Column], dict[str, str], list[Reading]]:
    """(the columns, {key: the name shown}, the figures that have no such split: a total beside the table)."""
    from supagent.light.entities import bare, short_names
    from supagent.light.measures import TIMES, _starts, moment
    from supagent.light.reading import ODD

    n = len(plan.names)
    first, second = readings[:n], readings[n:]
    shown: dict[str, str] = {}
    alone = [r for r in first if plan.by and plan.by not in TIMES and set(r.every) <= {"", "total", "all"} and r.every]
    out: list[Column] = []
    delta = None
    short = short_names({bare(k) for r in readings for k in r.every}) if plan.by and plan.by not in TIMES else {}      # (a server nobody learned yet)

    def _key(k: str) -> str:
        if plan.by in TIMES:                                   # ("14:00" is an hour, no port)
            return k
        return short.get(bare(k), bare(k))
    for i, r in enumerate(first):
        keys = {(_key(k) if plan.by else ""): (k, v) for k, v in reversed(list(r.every.items()))}
        if plan.by and r not in alone:
            for k, (name, _v) in reversed(list(keys.items())):
                shown.setdefault(k, name)
        odd = {(_key(x.name) if plan.by else ""): x.change for x in r.lines if x.verdict in ODD or x.color}
        c = Column(r.called or plan.names[i], r.unit, r.adds, {k: v for k, (_n, v) in keys.items()}, None, odd, until=r.until or "" if plan.by in TIMES else "")
        if second:
            s = second[i]
            c.then = {}
            for k, v in s.every.items():
                if plan.by in TIMES and r.window is not None and s.window is not None:      # the second day of the one beside the second day of the other
                    delta = delta or (dt.datetime.combine(r.window.start.date(), dt.time()) - dt.datetime.combine(s.window.start.date(), dt.time()))
                    at = dt.datetime.fromisoformat(k) + delta
                    k = f"{at:%Y-%m-%d}" if len(k) == 10 else f"{at:%Y-%m-%d %H:%M}"
                key = _key(k) if plan.by else ""
                c.then[key] = v
                if plan.by and r not in alone and (r.full or key in keys):
                    shown.setdefault(key, k)
        out.append(c)
    if plan.by in TIMES and shown and (w := next((r.window for r in first if r.adds and r.window is not None), None)) is not None:
        every = [moment(a, TIMES[plan.by]) for a in _starts(w, TIMES[plan.by])]
        shown.update({k: k for k in every if k < max(shown)} if len(every) <= 31 else {})      # a day without any: 0, not left out
    if not plan.by:
        shown = {"": ""}
    elif plan.by not in TIMES:
        counts = [c for c in out if c.adds]
        if counts and len(out) > len(counts):                # a name none of the counts has: its CPU alone answers nothing
            shown = {k: v for k, v in shown.items() if any(c.value(k) or c.value(k, True) for c in counts)} or shown
        shown = {k: "" if v in ("None", "null") else v for k, v in shown.items()}
    whole = sum(v for v in out[0].now.values()) if plan.share and plan.by and out and out[0].adds and first[0].full else 0
    kept = [c for c, r in zip(out, first) if r not in alone and r.state != "unknown" or r.adds and r.status in ("quiet", "empty", "stale")]
    if plan.formulas:
        letters = [c if c in kept else None for c in out]
        totals = {i: next(iter(r.every.values())) for i, r in enumerate(first) if r in alone}
        for name, text in plan.formulas:
            def at(key: str, then: bool, text: str = text) -> float | None:
                return worth(text, [totals.get(i) if i in totals else c.value(key, then) if c is not None else None for i, c in enumerate(letters)])
            now = {k: v for k in shown if (v := at(k, False)) is not None}
            used = [out[ord(x) - 65] for x in sorted(set(re.findall(r"[A-E]", text))) if ord(x) - 65 < len(out)]
            units = {c.unit for c in used}
            ratio = "/" in text
            unit = ("percent" if re.search(r"\b100\b", text) else None) if ratio else units.pop() if len(units) == 1 else None
            kept.append(Column(name, unit, False, now, {k: v for k in shown if (v := at(k, True)) is not None} if second else None, computed=True))
    if whole and out[0] in kept:
        then = sum((out[0].then or {}).values())
        kept.append(Column(told("part of all", plan.french, of=out[0].name), "percent", False, {k: 100 * (out[0].value(k) or 0.0) / whole for k in shown},
                           {k: 100 * (out[0].value(k, True) or 0.0) / then for k in shown} if second and then else {} if second else None, computed=True))
    return kept, shown, alone


FOLLOWS = re.compile(r"\b(?:follow(?:s|ed)?|correlat\w*|correl\w*|suit|suivent|suivi)\b")
_SAY = {
    "part of all": ("part of all {of}", "part du total, {of}"),
    "not compared": ("**Not compared with {when}**: the figures of both dates could not be put side by side. Ask again in a moment.", "**Pas compar\u00e9 \u00e0 {when}** : les chiffres des deux dates n\u2019ont pas pu \u00eatre mis c\u00f4te \u00e0 c\u00f4te. Reposez la question dans un moment."),
    "one of": ("**Not answered: {what}**. Ask it alone, or ask again in a moment.", "**Sans r\u00e9ponse : {what}**. Posez-la seule, ou reposez la question dans un moment."),
    "no hours": ("The dates of this source have no hours: one line per day.", "Les dates de cette source n\u2019ont pas d\u2019heures : une ligne par jour."),
    "moved most": ("**{name}** has the biggest {way} of {of}: **{by}**, from {then} ({other}) to {now}.", "**{name}** a la plus forte {way} de {of} : **{by}**, de {then} ({other}) \u00e0 {now}."),
    "in part": ("In proportion, **{name}**: {by}.", "En proportion, **{name}** : {by}."), "rise": ("increase", "hausse"), "fall": ("decrease", "baisse"),
    "no then": ("**Nothing to compare with**: no data for {what}, {when}.", "**Rien à quoi comparer** : aucune donnée pour {what}, {when}."),
    "one split": ("One line per {by}, without a column for each {what}: name up to {n} of them to have one.", "Une ligne par {by}, sans colonne pour chaque {what} : nommez-en jusqu’à {n} pour l’avoir."),
    "extremes": ("{name}: highest **{high}** ({a}), lowest **{low}** ({b}).", "{name} : au plus haut **{high}** ({a}), au plus bas **{low}** ({b})."), "until": ("until", "jusqu\u2019\u00e0"),
    "follow": ("The figures are side by side; whether one follows the other is not computed.", "Les chiffres sont c\u00f4te \u00e0 c\u00f4te ; que l\u2019un suive l\u2019autre n\u2019est pas calcul\u00e9."),
    "empty": ("(empty)", "(vide)"), "is first": ("is first", "est en t\u00eate"), "is last": ("is the lowest", "est le plus bas"), "in all": ("In all", "Au total"), "change": ("change", "\u00e9cart"), "day": ("day", "jour"), "hour": ("hour", "heure"),
    "week": ("week", "semaine"), "points": ("pts", "pts"), "of": ("for", "pour"), "biggest": ("Biggest change", "Plus grand \u00e9cart"), "new": ("new", "nouveau"), "none": ("no data", "pas de donn\u00e9es"),
    "more": ("{n} more are in *All the figures read*, under the answer.", "{n} de plus dans *Tous les chiffres lus*, sous la r\u00e9ponse."),
    "lost": ("**Not answered: {what}**. No metric and no index that I read says it.", "**Sans r\u00e9ponse : {what}**. Aucune m\u00e9trique et aucun index que je lis ne le dit."),
    "uneven": ("The two periods do not have the same length: their totals are not compared in %.", "Les deux p\u00e9riodes n\u2019ont pas la m\u00eame longueur : leurs totaux ne sont pas compar\u00e9s en %."),
    "cut": ("There are more than {n} names: only the first {n} were put side by side.", "Il y a plus de {n} noms : seuls les {n} premiers ont \u00e9t\u00e9 mis c\u00f4te \u00e0 c\u00f4te."),
    "alone": ("**{name}**, for all together (nothing in it says which {by}): **{v}**.", "**{name}**, tous confondus (rien n\u2019y dit quel {by}) : **{v}**."),
    "same": ("no change", "stable"), "unusual": ("**Unusual**: {what}.", "**Inhabituel** : {what}."), "compared": ("compared with", "compar\u00e9 \u00e0"), "usual_mark": ("in bold, against the usual", "en gras, par rapport \u00e0 l\u2019habitude")}


def told(key: str, french: bool, **kw: Any) -> str:
    return _SAY[key][int(french)].format(**kw)


def change(now: float | None, then: float | None, unit: str | None, french: bool, even: bool = True) -> str:
    """"+36%"; for a part in %, in points. "": it cannot be said."""
    if now is None or then is None or not even:
        return ""
    if str(unit or "").lower() in ("percent", "percentunit", "ratio", "%"):
        d = (now - then) * (1 if str(unit).lower() in ("percent", "%") else 100)
        out = "" if abs(d) < 0.005 else f"{d:+.2f}".rstrip("0").rstrip(".") + f" {told('points', french)}"
    elif then == 0:
        out = told("new", french) if now else ""
    else:
        d = 100 * (now - then) / abs(then)
        out = "" if abs(d) < 0.05 else (f"{d:+.1f}" if abs(d) < 10 else f"{d:+.0f}") + "%"
    return (out.replace(".", ",") if french else out) or told("same", french)


def rows(readings: list[Reading], plan: Plan, w: Window, most: int) -> list[dict[str, Any]]:
    """The same table for a program: a row for each figure of each name, which says its dates and what was computed."""
    from supagent.light import say
    from supagent.light.measures import TIMES

    columns, shown, alone = side_by_side(readings, plan)
    out: list[dict[str, Any]] = []
    for k in ([""] if not plan.by else ranked(columns, shown, plan, "") if columns else []):
        for c in columns:
            now, then = c.value(k), c.value(k, True) if plan.other is not None else None
            if now is None and then is None:
                continue
            even = plan.even or not c.adds
            out.append({"of": c.name, "name": k if plan.by in TIMES else shown.get(k, ""), "value": now, "unit": c.unit, "shown": say.fig(now, c.unit, False) if now is not None else None, "period": w.label,
                        **({"compared_with": plan.other.label, "value_then": then} if plan.other is not None else {}), "change": change(now, then, c.unit, False, even) or None, "computed": c.computed or None})
    out += [{"of": r.called, "name": "", "value": v, "unit": r.unit, "shown": say.fig(v, r.unit, False), "period": w.label} for r in alone for v in list(r.every.values())[:1]]
    return [{k: v for k, v in x.items() if v not in (None, "")} for x in out[:most]]


def _next(key: str, seconds: int) -> dt.datetime:
    return dt.datetime.fromisoformat(key) + dt.timedelta(seconds=seconds)


def known_values(ident: int, key: str, how: dict[str, Any]) -> list[str]:
    """All the values of a field or a label, when all were learned: the ones the conditions of the figure leave. []: there may be others."""
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    f = db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == ("label" if o.kind == "metric" else "field"), KObject.gone_at.is_(None),
                                         KObject.parent == (o.name if o.kind in ("metric", "index") else o.parent), sa.func.lower(KObject.name) == key.lower()).first() if o is not None else None
    stats = (f.stats or {}) if f is not None else {}
    mine = [c for c in how.get("only") or [] if c[0].lower() == key.lower()]
    out, only = ({str(v).lower() for c in mine if c[1] == op for v in c[2]} for op in ("!=", "="))
    names = [str(v) for v in stats.get("values") or []]
    many = str(stats.get("cardinality") or len(names))
    if not only and (not many.isdigit() or int(many) > len(names)):
        return []
    return [v for v in names if v.lower() not in out and (not only or v.lower() in only)]


def beside(measures: list[Any], plan: Plan, french: bool) -> tuple[list[Any], str]:
    """"The sales by channel and by day": a line for each day, a column for each channel, when they are few and known. Otherwise the days, and
    what to say of it. A figure over time has no other split."""
    if len(measures) != 1 or not measures[0][1] or plan.formulas:
        split = next((m[1][0] for m in measures if m[1]), "")
        return measures, told("one split", french, by=told(plan.by[1:], french).lower(), what=said_by(split).lower(), n=MOST) if split else ""
    ident, (key, *_more), how = measures[0]
    names = list((how.get("among") or {}).get(key) or []) or known_values(ident, key, how)
    if not 1 < len(names) <= MOST:
        return measures, told("one split", french, by=told(plan.by[1:], french).lower(), what=said_by(key).lower(), n=MOST)
    plan.names = names
    rest = {**how, "only": [c for c in how.get("only") or [] if c[0].lower() != key.lower()]}
    return [(ident, [], {**rest, "among": {key: [v]}, "called": v}) for v in names], ""


_TWO_WAYS = re.compile(rf"\b({_HOW})\s*(?:,|/|&|\band\b|\bet\b)\s*(?:the\s+|la\s+|le\s+)?({_HOW})\b(?:\s+(?:of\s+|de\s+)?(?:the\s+|la\s+|le\s+)?(\w+))?")


def two_ways(q: str, words: list[str]) -> list[tuple[str, list[str]]]:
    """"Average and maximum duration": the average duration, the maximum duration."""
    m = _TWO_WAYS.search(_plain(q))
    return [(" ".join(x for x in (m.group(i), m.group(3)) if x), words) for i in (1, 2)] if m else []


def left_out(some: list[tuple[str, list[str]]], measures: list[Any], held: list[set[str]], agg_of: Callable[[str], str | None]) -> list[str]:
    """The parts of the question that no figure read answers, when it was read as one question after all. `held`: the words of each figure."""
    rest = list(some)
    for m, words in zip(measures, held):
        near = [x for x in rest if set(x[1]) & words]
        agg = m[2].get("agg") if isinstance(m[2], dict) else m[2]
        if near:
            rest.remove(next((x for x in near if agg_of(x[0]) == agg), near[0]))
    return [p for p, _w in rest if not no_figure(p)]


def from_the_next(w: Window, timed: str) -> Window:
    """"Per day over the last 7 days" at 23:30: seven days, not the last half hour of an eighth one."""
    from supagent.light.measures import TIMES

    day = dt.datetime.combine(w.start.date(), dt.time())
    if timed == "week":
        day -= dt.timedelta(days=day.weekday())
    step = dt.timedelta(seconds=TIMES[f"@{timed}"])
    first = day + -(-(w.start - day) // step) * step
    return replace(w, start=first) if w.start < first and first + 2 * step < w.end else w


def _moment_said(key: str, french: bool) -> str:
    at = dt.datetime.fromisoformat(key)
    return f"{W.DAYS[at.weekday()][int(french)][:3]} {at:%d/%m}" + (f" {at:%H:%M}" if len(key) > 10 else "")


_MOVES = re.compile(r"\b(?:increas\w*|grow\w*|grew|rise|rose|rising|chang\w*|evol\w*|augment\w*|hausse|baiss\w*|decreas\w*|drop\w*|fell|chut\w*)\b")
_FALLS = re.compile(r"\b(?:decreas\w*|drop\w*|fell|baiss\w*|chut\w*)\b")


def ranked(columns: list[Column], shown: dict[str, str], plan: Plan, q: str) -> list[str]:
    """The keys in the order of the answer: by what was computed, else by the first figure; by the change when the question is about it."""
    from supagent.light.measures import TIMES

    if plan.by in TIMES:
        return sorted(shown)
    lead = next((c for c in columns if c.computed), columns[0])
    if plan.other is not None and _MOVES.search(_plain(q)):
        fall = _FALLS.search(_plain(q))
        return sorted(shown, key=lambda k: (not shown[k], ((lead.value(k) or 0.0) - (lead.value(k, True) or 0.0)) * (1 if fall else -1)))
    return sorted(shown, key=lambda k: (not shown[k], lead.value(k) is None, (1 if plan.lowest else -1) * (lead.value(k) or 0.0), shown[k]))


def answer(readings: list[Reading], plan: Plan, w: Window, q: str, french: bool, lost: Iterable[str] = ()) -> tuple[str, dict[str, Any]]:
    """(what is said, the whole table for the page). The code writes it: every figure is one that was read, or computed from two that were."""
    from supagent.light import say
    from supagent.light.measures import ALL, TIMES

    def fig(c: Column, v: float | None) -> str:
        return say.fig(v, c.unit, french) if v is not None else "\u2013"
    n = len(plan.names)
    out: list[str] = []
    if plan.by == "@hour" and readings and all(r.days for r in readings if r.every):      # (dates without hours: a line for each day)
        plan.by = "@day"
        for r in readings:
            r.every = {k[:10]: v for k, v in r.every.items()}
        out += [told("no hours", french), ""]
    columns, shown, alone = side_by_side(readings, plan)
    table: dict[str, Any] = {"columns": [], "rows": [], "title": "Chiffres lus" if french else "Figures read"}
    unread = [r for r in readings if r.state == "unknown" and not r.every]
    if columns and shown:
        keys, other = ranked(columns, shown, plan, q), plan.other
        if plan.by and plan.by not in TIMES and (over := next(((c, x) for c in columns if (x := asking.value_limit(q, c.unit, finder.text_tokens(c.name))) is not None), None)):
            c, limit = over
            inside = [k for k in keys if asking.within(c.value(k), limit)]
            said = f"{say.OVER[limit[0]][int(french)]} {limit[2]}"
            if not inside:
                k = (min if limit[0][0] == "<" else max)(keys, key=lambda k: c.value(k) or 0.0)
                out += [say.text("asked_none_over", french, over=f"{said} ({c.name})", most=say.text("the lowest" if limit[0][0] == "<" else "the highest", french), name=shown[k], v=fig(c, c.value(k)), n=len(keys)), ""]
            else:
                out += [say.text("asked_some_over" + ("_one" if len(inside) == 1 else ""), french, n=len(inside), of=len(keys), over=f"{said} ({c.name})"), ""]
                keys = inside
            plan.limited = True
        lead = next((c for c in columns if c.computed), columns[0])

        def even(c: Column) -> bool:
            return plan.even or not c.adds and not (c.computed and lead.unit != "percent")

        def moved(c: Column, k: str) -> str:
            return change(c.value(k), c.value(k, True), c.unit, french, even(c)) if other is not None else ""
        label = (lambda k: _moment_said(k, french)) if plan.by in TIMES else (lambda k: shown[k].replace("|", "/") or told("empty", french))
        head = "" if not plan.by else told(plan.by[1:], french) if plan.by in TIMES else said_by(plan.by)
        if not plan.by:
            k = ""
            if other is not None:
                for c in columns if len(columns) == 1 else ():
                    out += [f"**{_cap(c.name)}**: **{fig(c, c.value(k))}** ({w.label}), {fig(c, c.value(k, True))} ({other.label})" + (f": **{moved(c, k)}**." if moved(c, k) else "."), ""]
                if len(columns) > 1:
                    if lead.computed:
                        out += [f"**{_cap(lead.name)}**: **{fig(lead, lead.value(k))}** ({w.label}), {fig(lead, lead.value(k, True))} ({other.label})" + (f": **{moved(lead, k)}**." if moved(lead, k) else "."), ""]
                    out += _rows(["", w.label, other.label, told("change", french)], [[c.name, fig(c, c.value(k)), fig(c, c.value(k, True)), moved(c, k)] for c in columns]) + [""]
            else:
                if lead.computed:
                    out += [f"**{_cap(lead.name)}**: **{fig(lead, lead.value(k))}**, {w.label}.", ""]
                out += [f"- **{_cap(c.name)}**: **{fig(c, c.value(k))}**" + _against(c, k, readings, plan, french) for c in columns if not (lead.computed and c is lead)] + [""]
            table["columns"] = [told("change", french) if False else "", w.label] + ([other.label, told("change", french)] if other is not None else [])
            table["rows"] = [[c.name, fig(c, c.value(k))] + ([fig(c, c.value(k, True)), moved(c, k)] if other is not None else []) for c in columns]
        else:
            if plan.by not in TIMES and keys and other is not None and _MOVES.search(_plain(q)) and (d := (lead.value(keys[0]) or 0.0) - (lead.value(keys[0], True) or 0.0)):
                top, fall = keys[0], d < 0
                part = [k for k in keys if lead.value(k, True) and lead.value(k) is not None and abs(lead.value(k, True) or 0) >= abs(lead.value(top, True) or 0) / 20]      # (1 -> 3 is no news)
                most = (min if fall else max)(part, key=lambda k: (lead.value(k) - lead.value(k, True)) / abs(lead.value(k, True))) if part else top
                out += [told("moved most", french, name=label(top), way=told("fall" if fall else "rise", french), of=lead.name, by=("+" if d > 0 else "\u2212") + fig(lead, abs(d)), then=fig(lead, lead.value(top, True)),
                             now=fig(lead, lead.value(top)), other=other.label) + (" " + told("in part", french, name=label(most), by=moved(lead, most)) if most != top and moved(lead, most) else ""), ""]
            elif plan.by not in TIMES and keys:
                top = keys[0]
                rest = ", ".join(f"{c.name} {fig(c, c.value(top))}" for c in columns if c is not lead and c.value(top) is not None)
                out += [f"**{label(top)}** {told('is last' if plan.lowest else 'is first', french)} {told('of', french)} {lead.name}: **{fig(lead, lead.value(top))}**" + (
                    f" ({moved(lead, top)}, {told('compared', french)} {other.label})" if other is not None and moved(lead, top) else "") + (f"; {rest}" if rest else "") + ".", ""]
            whole = [c for c in columns if c.adds and all(r.full for r in readings if r.called == c.name)]
            if other is not None and whole and len(shown) > 1:
                sums = [(c, sum(c.now.values()), sum((c.then or {}).values())) for c in whole]
                out += [told("in all", french) + ": " + "; ".join(f"{c.name} **{fig(c, a)}** ({w.label}), {fig(c, b)} ({other.label})" + (f", **{x}**" if (x := change(a, b, c.unit, french, even(c))) else "") for c, a, b in sums) + ".", ""]
            if other is not None and len(columns) == 1:
                heads = [head, w.label, other.label, told("change", french)]
                cells = [[label(k), fig(lead, lead.value(k)), fig(lead, lead.value(k, True)), moved(lead, k)] for k in keys]
            elif other is not None:
                heads = [head] + [h for c in columns for h in (c.name, f"{told('compared', french)} {other.label}")]
                cells = [[label(k)] + [x for c in columns for x in (fig(c, c.value(k)), moved(c, k))] for k in keys]
            else:
                heads = [head] + [c.name for c in columns]
                cells = [[label(k)] + [fig(c, c.value(k)) + (f" (**{c.odd[k]:+.0f}%**)" if c.odd.get(k) is not None else "") for c in columns] for k in keys]
            if plan.by in TIMES and len(keys) > 2:
                open_ = keys[-1:] if w.end < _next(keys[-1], TIMES[plan.by]) else []
                for c in columns:
                    some = [(v, k) for k in keys if k not in open_ and (v := c.value(k)) is not None]
                    if some and max(some)[0] > min(some)[0]:
                        out += [told("extremes", french, name=_cap(c.name), high=label(max(some)[1]), a=fig(c, max(some)[0]), low=label(min(some)[1]), b=fig(c, min(some)[0]))]
                out.append("")
                if open_:
                    cells[-1][0] += f" ({told('until', french)} {w.end:%H:%M})"
            most = 60 if plan.by in TIMES else plan.top or SHOWN
            out += _rows(heads, cells[:most]) + [""]
            if plan.by in TIMES and len(columns) > 1 and FOLLOWS.search(_plain(q)):
                out += [told("follow", french), ""]
            if len(cells) > most:
                out += [told("more", french, n=len(cells) - most), ""]
            if other is None and any(c.odd for c in columns) and plan.by not in TIMES:
                odd = [f"{label(k)}, {c.name} ({c.odd[k]:+.0f}%)" for c in columns for k in keys if c.odd.get(k) is not None]
                out += ([told("unusual", french, what=", ".join(odd[:6]) + (f" (+{len(odd) - 6})" if len(odd) > 6 else "")), ""] if odd else [])
            table["columns"], table["rows"] = [x.replace("**", "") for x in heads], [[x.replace("**", "") for x in row] for row in cells]
    for r in alone:
        out += [told("alone", french, name=_cap(r.called), by=said_by(plan.by), v=say.fig(next(iter(r.every.values())), r.unit, french)), ""]
    if plan.other is not None and shown and (gone := [c.name for c in columns if not (c.computed or c.adds) and any(c.value(k) is not None for k in shown)
                                                      and all(c.value(k, True) is None for k in shown)]):
        out += [told("no then", french, what=", ".join(gone), when=plan.other.label), ""]
    if plan.other is not None and not plan.even and any(c.adds for c in columns):
        out += [told("uneven", french), ""]
    if any(not r.full for r in readings[:n]):
        out += [told("cut", french, n=ALL), ""]
    if lost := list(dict.fromkeys(x for x in lost if x)):
        out += [told("lost", french, what=", ".join(f"\u201c{x}\u201d" for x in lost)), ""]
    if unread:
        out += [say.unread([_as_called(r) for r in unread], french), ""]
    return "\n".join(out).strip(), table


def said_by(name: str) -> str:
    """ERROR_CATEGORY: "error category"."""
    return " ".join(name.replace("_", " ").split()).lower() if name.isupper() or "_" in name else name


def _cap(name: str) -> str:
    return name if re.match(r"\w+[-_.]\w", name) else name[:1].upper() + name[1:]      # "srv-7" is written as it is


def _rows(head: list[str], cells: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(_cap(h.replace("|", "/")) for h in head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(row) + " |" for row in cells]


def _against(c: Column, key: str, readings: list[Reading], plan: Plan, french: bool) -> str:
    """The usual of a total, as every answer says it."""
    from supagent.light import say

    r = next((r for r in readings if r.called == c.name and not c.computed), None)
    x = r.lines[0] if r is not None and len(r.lines) == 1 else None
    if x is None or x.usual is None:
        return ""
    return f", {say.text('usually', french)} {say.fig(x.usual, c.unit, french)}" + (f" (**{x.change:+.0f}%**)" if key in c.odd and x.change is not None else "")


def _as_called(r: Reading) -> Reading:
    return replace(r, title=f"{r.called}" + (f" ({r.at})" if r.at else "")) if r.called else r
