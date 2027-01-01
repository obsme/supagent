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

from supagent.knowledge.words import norm, singular
from supagent.light import asking, finder, form, hosts, proof, resources, spelled, stated
from supagent.light import window as W
from supagent.light.reading import FULL, Reading, Shared, first_of, how_far, said_by
from supagent.light.window import Window, dated

log = logging.getLogger(__name__)
MOST = 5                                                     # figures of one question
CARDS = 6                                                    # sources shown to the LLM
SECONDS = 90.0                                               # for the LLM to fill in the form, its correction included: a server that others use too is slow at times
FORM_TOKENS = 400                                            # of 870 forms none had more than 160: a model that writes more got lost, and is asked again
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
    back: str = ""                                           # (0.19.0) "week", "month", "period": the one before the first, whatever this one is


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
                rf"\b(?:a|one) day (?:earlier|before(?! yesterday))\b|\b{_MEME}\s+(?:d')?hier\b|\b(?:a\s+)?la veille\b|\b(?:le\s+)?jour (?:d'avant|precedent)\b|"
                rf"\b(?:the\s+)?(?:night before(?: last)?|previous night)\b|\b(?:la\s+)?nuit (?:d'avant|precedente)\b"), 1),
)
# "the week before": the period of the question, just before it
JUST_BEFORE = re.compile(r"\b(?:the\s+)?(?:(?:previous|preceding) (?:one|period|week|month|\d+ (?:minutes|hours|days|weeks))|(?:week|month|period|one) before)\b|\b(?:la |le )?(?:semaine|mois|periode) (?:precedente?|d'avant)\b|\bcel(?:le|ui) d'avant\b|(?<=contre )(?:la|le) precedente?\b|(?<=vs )(?:la|le) precedente?\b|(?<=versus )(?:la|le) precedente?\b|\b(?:les )?\d+ (?:heures|jours|semaines) (?:precedente?s|d'avant)\b")
_OPEN = dt.timedelta(minutes=10)
_JOINS = re.compile(rf"(?:{STRONG.pattern}|\b(?:with|to|and|avec|et|a|au|aux|by|in|sur)\b|,)\s*{_LINK}\s*$")


def _plain(q: str) -> str:
    return W.with_article(" ".join(norm((q or "").replace("’", "'")).split()))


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
        return " ".join((re.sub(r"\bpar rapport\s*$", " ", _JOINS.sub(" ", text[:a])) + " " + text[b:]).split())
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
        back = "week" if re.search(r"week|semaine", m.group(0)) else "month" if re.search(r"month|mois", m.group(0)) else ""
        if back and first.start.time() == dt.time() and (first.start.weekday() == 0 if back == "week" else first.start.day == 1) and by > dt.timedelta(days=1):
            return _the_one_before(Dates(first, first, rest, back=back), now, french)      # (0.21.0) "this week, and the week before": last week until the same moment, not the days just before Monday
        if by < dt.timedelta(days=1) and first.end < now - _OPEN:      # (last night, and the one before)
            by = dt.timedelta(days=1)
            return Dates(first, Window(first.start - by, first.end - by, dated(first.start - by, first.end - by, french)), rest, shift=by)
        return Dates(first, Window(first.start - by, first.start, dated(first.start - by, first.start, french)), rest, shift=by)
    if m is not None and joined and not re.search(r"\d", m.group(0)):      # (0.19.0) "and compared to the week before?": of the period of the answer before; alone, of this week
        back = "week" if re.search(r"week|semaine", m.group(0)) else "month" if re.search(r"month|mois", m.group(0)) else "period"
        first = _period({"week": "this week", "month": "this month"}.get(back, "last 24 hours"), now, False)
        return _the_one_before(Dates(named(first, now, french), first, rest, back=back), now, french) if first is not None else None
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
            tail = right.split(",", 1)[1] if "," in right else after if (after := _after_the_period(right, second, now, french)) else (t.group(0) if (t := re.search(r"\b(?:by|per|par|for each|pour chaque|for|pour|on|of|sur)\b(?!\s*(?:the\s+|la\s+|le\s+)?(?:last|this|" + _DAYS + r"|\d)).*$", right)) else "")
            return Dates(first, other, " ".join(f"{left} {tail}".split()), even, cut, said=second)
    return _up_or_down(text, now, french)


def _after_the_period(right: str, second: Window, now: dt.datetime, french: bool) -> str:
    """(0.21.0) What is said after the second period: "this week vs last week delivered". "": nothing."""
    words = right.split()
    for n in range(1, len(words)):
        got = _period(" ".join(words[:n]), now, french)
        if got is not None and (got.start, got.end) == (second.start, second.end):
            rest = " ".join(words[n:])
            return rest if re.search(r"[^\W\d_]{2}", rest) else ""
    return ""


def _up_or_down(text: str, now: dt.datetime, french: bool) -> Dates | None:
    """(0.19.1) A yes or no about a rise, over one whole week, month or more: that period and the one before. (A day has its usual, which says it better.)"""
    from supagent.light import kpis, steps

    way, noun = steps.which_way(text)
    words = set(finder.words_of(noun))
    if not way or noun and (words & kpis._SERVERS or words <= kpis.OF_ALL):      # ("servers up last week": those that answered)     # pylint: disable=protected-access
        return None
    first = _period(text, now, french)
    if first is None or first.minutes < 3 * 1440:
        return None
    first = named(first, now, french)
    back = "month" if first.start.day == 1 and first.start.time() == dt.time() and first.minutes > 7 * 1440 and first.minutes <= 31 * 1440 else "week" if first.minutes <= 7 * 1440 else "period"
    return _the_one_before(Dates(first, first, text, back=back), now, french)


def _the_one_before(two: Dates, now: dt.datetime, french: bool) -> Dates:
    """The week, the month or the period before the first one: a day has the same day of the week before, a month until today the same days of the month before."""
    first, day = two.window, dt.timedelta(days=1)
    long = first.end - first.start
    if two.back == "month" and first.start == first.start.replace(day=1, hour=0, minute=0):
        start = (first.start - day).replace(day=1)
        whole = first.end == first.end.replace(day=1, hour=0, minute=0)
        other = Window(start, first.start if whole else min(start + long, first.start), "")
    else:
        by = {"week": 7 * day, "month": 28 * day}.get(two.back, long)
        by = by * -(-long // by)                               # ("the last 10 days", the week before: two weeks back, no day is in both)
        other = Window(first.start - by, first.end - by, "")
    return replace(two, other=named(replace(other, label=dated(other.start, other.end, french)), now, french, until=first.end.time() != dt.time()), even=other.end - other.start == long)


def against(first: Window, two: Dates, now: dt.datetime, french: bool) -> Dates:
    """"and compared with last Monday?" after an answer about yesterday: yesterday is the first date."""
    if two.back:
        return _the_one_before(replace(two, window=first), now, french)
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
_RANKED = re.compile(r"^\W*(?:(?:the|les?|which|what|quels?|show|list|give|donne|montre)\s+(?:me\s+|moi\s+)?(?:the\s+|les\s+)?)?(?:(?:top|first|worst|best|premiere?s?|pires?)\s+)?(?:(?:\d{1,2}|two|three|four|five|ten|deux|trois|quatre|cinq|dix)\s+)?"
                     r"(?:(?:first|worst|best|premiere?s?|pires?)\s+)?([\w.-]+)\s+(?:by|par)\s+(?=\S)", re.I)
# a figure against what there is of it: "memory used as a percentage of its maximum"
OF_ITS = re.compile(r"(?:%|\b(?:percent\w*|ratio|share|part|pourcentage|proportion|compared?|comparez?|comparer|versus|vs))\b.{0,60}\b(?:max(?:imum)?|limite?s?|capacit(?:y|e|ies|es)|quotas?|plafond)\b")
MINUS = re.compile(r"\b(?:minus|difference|ecart|less the|moins (?:les?|la|des)|net of)\b")
_BY = (r"(?:(?:split|splitted|group(?:ed)?|broken down|break ?down|divided|sorted|counted|detailed|distribution|distributed|r[e\u00e9]parti(?:e?s?|tion)|ventil\w+|regroup\w+|group[e\u00e9]e?s?|class[e\u00e9]e?s?|"
       r"tri[e\u00e9]e?s?|d[e\u00e9]taill[e\u00e9]e?s?|d[e\u00e9]coup[e\u00e9]e?s?)\s+(?:it |them |these |those |up )?)?")      # (0.20.1) the verb goes with it: "not answered: grouped" stood under the right table
_SPLIT = re.compile(rf"\b{_BY}(?:by|per|par|for each|for every|each|pour chaque|chaque)\s+(?:the\s+|l[ea]s?\s+)?[\w.-]+(?:\s+(?!(?:and|et|with|avec|plus|versus|vs|then|puis|against|contre)\b)[\w.-]+)?", re.I)
# one line for each day, each hour
TIMES = re.compile(r"\b(?:per|by|each|every|for each|par|chaque|pour chaque)\s+(hour|day|week|heure|jour|semaine)\b|\b(hour by hour|day by day|week by week|heure par heure|jour par jour|semaine par semaine)\b|"
                   r"\b(evolution|evolue\w*|over time|au fil du temps|follow(?:s|ed)?|correlat\w*|correl\w*|suit|suivent|suivi|(?:links?|relation(?:ship)?|connection|liens?) (?:between|entre)|(?:related|linked|lie(?:e?s)?) (?:to|with|a|au|aux|avec))\b")
_TIMED = {"hour": "hour", "heure": "hour", "day": "day", "jour": "day", "week": "week", "semaine": "week"}
OF_COMPARING = {finder.stem(w) for w in """link links linked relation relationship connection related lien liens lie lies versus vs than same compared comparison compare difference differences between ratio minus plus divided against its their his respective respectively both together
follow followed during while also number count memes meme celles celle ceux celui ecart entre rapport moins leur leurs ainsi evolution evolue over time each every""".split()}


_BUSIEST = re.compile(r"\b(?:(?:which|what|at what|quel(?:le)?s?|a quel(?:le)?s?)\s+(?P<a>hour|time|moment|day|week|heure|jour|semaine)\b(?=.*\b(?:most|highest|peak\w*|worst|busiest|max(?:imum)?|fewest|least|lowest|le plus|le moins|pics?|pire)\b)|"
                      r"(?:busiest|worst|peak|quietest|heaviest)\s+(?P<b>hour|time|moment|day|week)\b|(?P<c>heure|jour|moment)\s+(?:de pointe|le plus charge|la plus chargee)\b|"
                      r"(?P<d>when|quand)\b(?=.*\b(?:the most|peak\w*|busiest|le plus de|le pic|highest number)\b))")


def busiest(q: str, w: Window) -> str:
    """(0.19.1) "hour" for "which hour had the most failed jobs?", "when was the peak of the orders?": read by hour or by day, the highest one is said first."""
    m = _BUSIEST.search(_plain(q))
    if m is None:
        return ""
    said = _TIMED.get(m.group("a") or m.group("b") or m.group("c") or "", "")
    return said if said and said != "hour" else "hour" if w.minutes <= 2 * 1440 or said else "day"


def by_time(q: str, w: Window) -> str:
    """"day" for "failed jobs per day last week"; "": the question asks for no line per day or hour."""
    m = TIMES.search(_plain(q))
    if m is None:
        return busiest(q, w)
    said = m.group(1) or (m.group(2) or "").split(" ")[0]
    if said:
        return _TIMED[said]
    return "hour" if w.minutes <= (14 if FOLLOWS.search(_plain(q)) else 2) * 1440 else "day" if w.minutes <= 62 * 1440 else "week"


FUNCTION = re.compile(r"\b(?:average|avg|mean|median|max(?:imum)?|min(?:imum)?|total|sum|p95|p99|moyenn?e?|mediane?|somme|totale?)\b")


_ITS = re.compile(r"\b(?:with|avec)(?= (?:their|its|leurs?|son|sa|ses) )")      # (0.19.0) "failed jobs per server with their memory usage"; "servers with their cpu" is one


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
    cuts += [m.span() for m in _ITS.finditer(plain) if not no_figure(re.sub(r"^\W*(?:show|list|give|which|what|the|les?|quels?|quelles?)\b", "", plain[:m.start()]).strip())]
    if RATIO.search(plain) or re.search(r"\b(?:between|entre)\b", plain):
        cuts += [m.span() for m in re.finditer(r"\b(?:to|and|et|sur)\b", plain)]
    at = 0
    if COMPARES.search(plain):                               # "compare the running tasks with the capacity"
        cuts += [m.span() for m in re.finditer(r"\b(?:with|avec)\b", plain)]
    both = bool(RATIO.search(plain) or MINUS.search(plain))     # "the orders minus the refunds": refunded is a status too
    for a, b in [*sorted(set(cuts)), (len(plain), len(plain))]:
        piece, at = plain[at:a].strip(" ,.;:?!"), max(at, b)
        own = [w for w in dict.fromkeys(words_of(piece)) if w not in OF_COMPARING]
        what = {w for w in own if both or FUNCTION.search(piece) or not value_word(w, ix)}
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
TWICE = re.compile(rf"\b(?:how many|number of|count of|combien|nombre d(?:es?|u)?)\b.*\b(?:how many|number of|count of|combien|nombre d(?:es?|u)?)\b|\b{_HOW}(?:\s*(?:,|/|&|\band\b|\bet\b)+\s*(?:(?:and|et)\s+)?(?:the\s+|la\s+|le\s+)?{_HOW})+\b")
# a result between two figures, when one source alone does not hold it
RESULT = re.compile(r"(?:%|\b(?:ratio|percent\w*|minus|differen(?:ce|t from)|divided|net of|margin|proportion|share|part|rate|taux|pourcentage|moins les?|ecart|marge|rapport entre)\b)")


def a_result(q: str) -> bool:
    """A result between figures, or a part in %. (0.19.1) The % of a limit ("cpu above 90%") asks for neither: told so, the LLM divided the idle CPU by the CPU."""
    return RESULT.search(_plain(asking.without_limit(q))) is not None or re.search(r"%\s+(?:of|des?|du|d')\b", _plain(q)) is not None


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
    asks: str = ""                                           # (0.19.0) the kind of answer (light.form.ASKS); "", "figures": the figures themselves
    times: int = 0                                           # "more than 3 times": 4
    notes: list[tuple[str, dict[str, str]]] = field(default_factory=list)      # what the form could not hold, said under the answer
    held: list[list[str]] = field(default_factory=list)      # (0.19.0) for each figure, every name that its source has: see names_held
    strangers: bool = False                                   # (0.21.0) its two sources have no name in common, of all those that they know
    short: str = ""                                          # (0.19.1) the second period is not whole in the source: the day of its first record, or "?" (half_known)
    begins: dt.date | None = None                            # (0.19.0) the day of the first record of what is counted: see begins_on
    trend: bool = False                                      # (0.19.0) "is it going up?": said first, from the days that were read
    split: list[str] = field(default_factory=list)          # the question's own word for `by`: "region" of XY_SALES_REGION
    whose: tuple[str, str] = ("of all", "")                  # (0.19.0) what the parts are of, when only some names were read: see whose_part
    drawn: bool = False                                      # (0.20.0) a chart is asked for (light.drawing)

    def kept(self) -> dict[str, Any]:
        o = self.other
        return {"names": self.names, "by": self.by, "formulas": [list(f) for f in self.formulas], "even": self.even, "lowest": self.lowest, "top": self.top, "share": self.share, "asks": self.asks, "times": self.times,
                "other": [o.start.isoformat(), o.end.isoformat(), o.label] if o is not None else None}


def again(kept: dict[str, Any]) -> Plan:
    """The plan of the last answer, for a follow-up."""
    o = kept.get("other")
    return Plan([str(x) for x in kept.get("names") or []], str(kept.get("by") or ""), [(str(a), str(b)) for a, b in kept.get("formulas") or []],
                Window(dt.datetime.fromisoformat(o[0]), dt.datetime.fromisoformat(o[1]), str(o[2])) if o else None, bool(kept.get("even", True)), bool(kept.get("lowest")), top=int(kept.get("top") or 0), share=bool(kept.get("share")), asks=str(kept.get("asks") or ""), times=int(kept.get("times") or 0))


DATELESS = ("since_when", "last_time", "first_time", "forecast")       # what is asked by these has no period of its own


def follows(last: dict[str, Any], window: Window | None, french: bool, same: bool = True, dates: bool = False) -> Plan:
    """The plan of the last answer over the new period: compared with the same weekday before, when it was; else with nothing. `same`: the question only names another
    thing or other dates (`dates`); else what the last one asked (why, since when) is not asked again."""
    plan = again(last["plan"])
    if plan.asks and (not same or dates and plan.asks in DATELESS):      # ("since when?", then "and yesterday?": the figure of yesterday)
        plan.asks = ""
    if plan.other is not None and window is not None and last.get("period"):
        by = dt.datetime.fromisoformat(last["period"][0]) - plan.other.start
        if (window.start, window.end) == tuple(dt.datetime.fromisoformat(x) for x in last["period"][:2]):
            return plan
        plan.other = Window(window.start - by, window.end - by, dated(window.start - by, window.end - by, french)) if plan.even and by.total_seconds() % 604800 == 0 else None
    return plan


@dataclass
class Known:
    """A figure that needs no LLM: taught by the team, or one everybody asks."""
    measure: tuple[int, list[str], dict[str, Any]]
    name: str
    text: str                                                # for the LLM, when others are left to it


_EXTREME = re.compile(r"\b(?:max\w*|min(?:imum|imale?s?)?|longest|shortest|slowest|fastest|biggest|largest|plus (?:longs?|longues?|courte?s?|lente?s?))\b")


def gather(whole: tuple[str, list[str]], some: list[tuple[str, list[str]]], sources: set[int], allowed: Callable[[int], bool], first: list[Any] = (), before: list[int] = (),
           apart: bool = False, near: list[Any] = (), asks: str = "", since: dt.datetime | None = None) -> list[asking.Card]:
    """The sources of each part, the best two, then those of the whole question: a part alone finds what the whole hides (each source holds
    a few of all its words only), the whole says what a part left out ("the average latency": of the pricing). `apart`: one part of several is left,
    the others are known."""
    cut = len(some) > 1 or apart and bool(some)
    found: list[list[asking.Card]] = [asking.cards(p, own, sources, allowed, most=2, since=since) for p, own in some if own] if cut else []
    every = asking.cards(whole[0], whole[1], sources, allowed, first, 0.3 if cut or a_result(whole[0]) else asking.LEAST, before, near, since=since)
    out: list[asking.Card] = []
    most = min(CARDS, max(asking.SOURCES, len(some) + 1))    # (each one is a second of reading for a local LLM)
    turns = [every[:1], *[f[:2] for f in found], every[1:]] if found else [every]
    for c in [c for n in range(asking.SOURCES) for f in turns for c in f[n:n + 1]]:
        if len(out) < most and not any(x.kind == c.kind and x.name.lower() == c.name.lower() for x in out):
            key = f"S{len(out) + 1}"
            out.append(replace(c, key=key, text=re.sub(r"^S\d+", key, c.text)))
    for name in _beside_them(whole[0], out, sources, asks, whole[1], since):
        if not any(c.name.lower() == name.lower() for c in out):
            out = out[:CARDS - 1] + [replace(c, key=f"S{min(len(out), CARDS - 1) + 1}", text=re.sub(r"^S\d+", f"S{min(len(out), CARDS - 1) + 1}", c.text)) for c in asking.cards(whole[0], whole[1], sources, allowed, most=1, also=[name], since=since)]
    if _EXTREME.search(_plain(whole[0])):                      # the longest job: a histogram does not have it, the number field of an index of the same thing does
        held = {t for c in out if c.kind == "index" for f, kind in c.fields.items() if kind == "number" for t in finder.name_tokens(f)}
        kept = [c for c in out if not (c.name.endswith("_bucket") and set(finder.name_tokens(c.name)) & held)]
        out = [replace(c, key=f"S{i + 1}", text=re.sub(r"^S\d+", f"S{i + 1}", c.text)) for i, c in enumerate(kept)]
    return out


def _that_failed(q: str, words: list[str], some: list[asking.Card], sources: set[int], since: dt.datetime | None) -> list[str]:
    """(0.22.0) "Failures per queue": the index whose records can fail and that has a field for the queues, when no source that was found has both. Three metrics of queues came first, and
    "nothing here says it"."""
    from supagent.light import kpis

    by = _PER.search(_plain(q))
    split = finder.stem(by.group(1)) if by else ""
    if not split or split in finder.ASKING or not any(kpis.went_wrong(w) == "failed" for w in proof._wrong_words(q)):      # pylint: disable=protected-access
        return []
    ix = finder.index()

    def says(fields: Iterable[str]) -> bool:
        return any(finder.meaning(split) & set(finder.name_tokens(f)) for f in fields)
    if any(c.kind == "index" and c.over is None and says(c.fields) and proof.failing(c) for c in some):
        return []
    for source, kind, name, _v in ix.rank(words, (), sources, (), 30):
        if kind == "index" and says(ix.fields_of(source, name)):
            card = next(iter(asking.cards(q, words, {source}, lambda d: True, most=1, also=[name], since=since)), None)
            if card is not None and card.over is None and proof.failing(card):
                return [name]
    return []


_PER = re.compile(r"\b(?:by|per|par|for each|of each|pour chaque|de chaque)\s+(?:the\s+|l[ea]s?\s+)?([a-z][\w.]*)")


def _beside_them(q: str, some: list[asking.Card], sources: set[int], asks: str = "", words: Iterable[str] = (), since: dt.datetime | None = None) -> list[str]:
    """(0.19.0) The indices the words did not find and the question needs: "the return rate" is of the orders (ORDER_ID, in the returns, says so); "jobs that
    failed more than 3 times" needs the source that names its jobs."""
    ix, out, plain = finder.index(), [], _plain(q)
    first = next((c for c in some if c.kind == "index"), None)
    if first is not None and RATE.search(plain):
        own = set(finder.name_tokens(first.name))
        ids = [t for f, k in first.fields.items() for t in [finder.name_tokens(f)] if len(t) == 2 and t[1] == "id" and t[0] not in own]
        near = [n for t in dict.fromkeys(t[0] for t in ids) for n in ix.indices([t], {first.source}, among=next(iter(finder.name_tokens(first.name)), ""))[:1]]
        shared = {f.lower() for f, k in first.fields.items() if k == "word"}
        out += [n for n in near if n != first.name and shared & {t.lower() for t in ix.fields_of(first.source, n)}][:1]
    noun = finder.stem(asking.noun_of(q)) if asks in ("repeated", "stopped", "last_time") else ""
    if noun and not any(asking.naming(noun, c) for c in some):
        out += ix.indices([], sources, named_by=noun)[:1]
    return out or _that_failed(q, list(words), some, sources, since)


RATE = re.compile(r"\b(?:rate|taux|ratio)\b")


def _form(msg: dict[str, Any]) -> dict[str, Any] | None:
    """The form of an answer: a tool call, or JSON written as text."""
    texts = [(c.get("function") or {}).get("arguments") for c in msg.get("tool_calls") or []]
    content = str(msg.get("content") or "")
    at = content.find("{")
    while at >= 0:                                            # (a form in a sentence, or two of them)
        try:
            x, end = json.JSONDecoder().raw_decode(content, at)
            texts.append(x)
        except ValueError:
            end = at + 1
        at = content.find("{", end)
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


_RATE = re.compile(r"\b(?!(?:the|a|an|their|its|worst|best|highest|lowest|what|which|and|of|is|same|by|this|that|average|mean|le|la|un|du)\b)[a-z]+ (?:rate|ratio)\b|\btaux (?:de |d')[a-z]+\b")


def rate_said(q: str) -> str:
    """"The failure rate", "le taux d'échec": the name that the question gives to a part of a whole, as it writes it. "": none."""
    text = " ".join((q or "").replace("’", "'").split())
    m = _RATE.search(_plain(q))
    return "" if m is None else text[m.start():m.end()] if len(text) == len(_plain(q)) else m.group(0)


_COMPUTES = re.compile(r"(?:%|\b(?:ratio|rate|share|part|percent\w*|minus|differen\w*|divided|net|margin|less|per|proportion|compar\w*|versus|vs|sum|total|together|average|mean|"
                       r"taux|pourcentage|moins|ecart|marge|par|rapport|somme|ensemble|moyenne?)\b)")


def fill(llm: Any, q: str, some: list[asking.Card], known: list[Known], defined: list[str], period: str, split: list[str], told: Callable[[Any], None] = lambda usage: None,
         before: str = "", asks: str = "", seconds: float = SECONDS, faults: list[str] | None = None) -> tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]] | None:
    """The form the LLM filled in, checked, then put right by the code where the words leave no doubt."""
    tried: list[dict[str, Any]] = []
    got = _fill(llm, q, some, known, defined, period, split, told, before, asks, seconds, tried, faults if faults is not None else [])
    for form_ in reversed(tried) if got is None else ():       # (0.20.1) refused twice: what is right in it is kept, and what was left out is said
        if (got := mended(form_, q, some, known, defined, split, before, asks)) is not None:
            break
    return _put_right(got, q, some, split) if got is not None else None


def mended(form_: dict[str, Any], q: str, some: list[asking.Card], known: list[Known], defined: list[str], split: list[str], before: str = "", asks: str = "") -> tuple[Any, Plan, list[str]] | None:
    """A form without the conditions that no source can read: one wrong word in it lost the whole figure. What was left out is said, unless the code has put its own in its place
    (STATUS = ERROR, where the failures are STATUS = FAILED)."""
    left: list[tuple[str, str]] = []
    try:
        got, _wrong = _checked(form_, q, some, {f"R{n}": k for n, k in enumerate(known, 1)}, split, defined, before, left)
    except asking.Wrong:
        return None
    if got is None:
        return None
    kind = str(form_.get("asks") or "").strip().lower()
    got[1].asks = asks or (kind if kind in ("since_when", "last_time", "why") else "")
    _ends(got, q)
    limited = {str(c[0]).lower() for m, _c in got[0] for c in [*(m[2].get("only") or []), *(m[2].get("part") or [])]}
    for text, why in left:
        name = re.match(r"\s*([\w.@-]+)", text)
        if name is None or name.group(1).lower() not in limited:
            named = {c.key: c.name for c in some}
            got[1].notes.append(("left out", dict(what=text[:80], why=re.sub(r"\bS\d+\b", lambda m: named.get(m.group(0), m.group(0)), why)[:240])))
    return got


def by_code(q: str, name: str, conditions: list[str], by: str, some: list[asking.Card], defined: list[str]) -> tuple[Any, Plan, list[str]] | None:
    """(0.20.1) The form made by the code, when the LLM gives none: the records of the source that holds each condition that is written, counted. None: no source holds them all."""
    names = [re.split(r"!=|=", c, maxsplit=1)[0].lower() for c in conditions]
    for card in some:
        if card.kind != "index" or not names or not all(n in {f.lower() for f in card.fields} for n in names):
            continue
        got = mended({"asks": "figures", "figures": [{"name": name, "source": card.key, "calculate": "count", "field": "", "only": conditions}], "by": by, "compute": []}, q, some, [], defined, [by] if by else [])
        if got is not None and not got[1].notes:
            return _put_right(got, q, some)
    return None


_CAPACITY = {finder.stem(w) for w in "max maximum total limit capacity size quota allocatable available".split()}
_USED = re.compile(r"%|\b(?:percent\w*|pourcentage|usage|used|utili[sz]ation|full|satur\w*|taux|occupation)\b")
_PEAK = re.compile(r"\b(?:peak|max(?:imum)?|highest|worst moment|pic|plus haut)\b")


def is_peak(part: str) -> bool:
    """"The peak of the week", "its maximum": of the figure before it, whose answer shows its peak already."""
    return bool(_PEAK.search(norm(part))) and all(_PEAK.search(w) or finder.stem(w) in finder.ASKING for w in re.findall(r"[a-z]{3,}", norm(part)) if w not in ("the", "its", "this", "for", "over", "and"))


_LOST = re.compile(r"\b(?:loss(?:es)?|lost|pertes?|perdu\w*)\b")


def first_said(notes: list[tuple[str, dict[str, Any]]]) -> list[str]:
    """The notes that come before the answer: what was asked has no field, so what follows is something else ("the top 5 users" by application)."""
    return [k for k, _kw in notes if k in ("no name", "no time", "not calculated", "not of it", "left out", "other split", "no split", "not these")]


def elsewhere(plan: Plan) -> bool:
    """Another source than the one the question names was read, and the answer says so: never kept for the next time."""
    return any(k == "not of it" for k, _kw in plan.notes)


_PART_OF = re.compile(r"(?=.*\b100\b)\(?(?:100\*)?\(?([A-F])/([A-F])\)?(?:\*100)?\)?")


def of_its_whole(measures: list[tuple[tuple, asking.Card | None]], plan: Plan) -> tuple[int, str]:
    """(0.19.1) A part in percent has every condition of its whole, and one of its own: "returned orders" counted as all the orders, the test ones too, gave 100.5 %.
    Puts the first ones in. (the figure that is the same as its whole, what to tell the LLM); (-1, ""): none is."""
    for _name, text in plan.formulas:
        m = _PART_OF.fullmatch(re.sub(r"\s", "", text))
        a, b = (ord(m.group(1)) - 65, ord(m.group(2)) - 65) if m is not None else (0, 0)
        if a == b or max(a, b) >= len(measures):
            continue
        (part, card), (whole, other) = measures[a], measures[b]
        if card is None or other is None or part[0] != whole[0] or part[2].get("agg") != whole[2].get("agg") or part[2].get("part") or whole[2].get("part"):
            continue
        said = {str(c[0]).lower() for c in part[2].get("only") or []}
        part[2]["only"] = [*(part[2].get("only") or []), *([*c] for c in whole[2].get("only") or [] if str(c[0]).lower() not in said)]
        if sorted(map(str, part[2]["only"])) == sorted(map(str, ([*c] for c in whole[2].get("only") or []))):
            return a, f"\u201c{plan.names[a]}\u201d counts the same records as \u201c{plan.names[b]}\u201d: a part needs a condition of its own, or its own source"
    return -1, ""


_KINDS = re.compile(r"\b(kinds?|types?|sorts?|genres?|sortes?|natures?)\s+(?:of|de|d)\b")


_USED_UP = {finder.stem(w) for w in "usage use used".split()}


def _its_lines(measures: list[tuple[tuple, asking.Card | None]]) -> set[int]:
    """The figures that are a line of another one: the critical notices, beside the notices by severity. Of a field whose values are all known, and few: each has its line."""
    def of(m: tuple, less: str = "") -> tuple:
        return int(m[0]), str(m[2].get("agg")), str(m[2].get("dated_by") or ""), sorted(str([str(c[0]).lower(), c[1], sorted(str(v).lower() for v in c[2])]) for k in ("only", "part") for c in m[2].get(k) or [] if c[0] != less)

    out = set()
    for n, (m, _c) in enumerate(measures):
        for i, (whole, card) in enumerate(measures):
            field = str(whole[1][0]) if whole[1] else ""
            if i != n and i not in out and card is not None and card.kind == "index" and card.whole.get(field) and len(card.values.get(field) or []) <= 10 and any(
                    c[0] == field and c[1] == "=" for c in m[2].get("only") or []) and of(m, field) == of(whole) and not any(c[0] == field for c in whole[2].get("only") or []):
                out.add(n)
    return out


def _all_of_the_split(measures: list[tuple[tuple, asking.Card | None]], plan: Plan, text: str) -> list[tuple[tuple, asking.Card | None]]:
    """(0.22.0) "Notices by severity this week, how many critical?": a line for each severity, critical among them. The value of the second part was made a condition of the first, and one line was left."""
    if len(measures) > 1 and len(plan.names) == len(measures) and not plan.formulas and not plan.share and _SPLIT.search(text) and (lines := _its_lines(measures)):
        its = [v for n in sorted(lines) for c in measures[n][0][2].get("only") or [] if c[0] in (measures[n][0][1] or []) for v in c[2]]
        plan.names = [x for n, x in enumerate(plan.names) if n not in lines]
        measures = [((m[0], m[1], {**m[2], "lines": its}) if m[1] else m, c) for n, (m, c) in enumerate(measures) if n not in lines]
    if len(measures) != 1 or not measures[0][0][1] or measures[0][1] is None:
        return measures
    (ident, by, how), card = measures[0]
    mine = [c for c in how.get("only") or [] if c[0] == by[0] and c[1] == "=" and len(c[2]) == 1]
    clauses = [x for x in re.split(r"[,;:?]|\b(?:and|et|puis|then|dont|including)\b", text) if x.strip()]
    split = next((x for x in clauses if _SPLIT.search(x) and {finder.stem(w) for w in re.findall(r"[a-z]+", _SPLIT.search(x).group(0))} & {m for t in finder.name_tokens(by[0]) for m in finder.meaning(t)}), "")
    if not mine or len(clauses) < 2 or not split or re.search(rf"(?<!\w){re.escape(norm(str(mine[0][2][0])))}(?!\w)", split):
        return measures
    return [((ident, by, {**how, "only": [c for c in how["only"] if c not in mine], "lines": [str(mine[0][2][0])]}), card)]


def _a_number(measures: list[tuple[tuple, asking.Card | None]], plan: Plan, text: str, split: Iterable[str]) -> list[tuple[tuple, asking.Card | None]]:
    """(0.22.0) "How many jobs of X had errors on Thursday?": 16. The LLM split them by JOB_NAME, because "jobs" is said, and the number that was asked was in no line of the answer."""
    if len(measures) != 1 or list(split) or plan.asks or plan.formulas or plan.top or not _HOW_MANY.search(text) or _SPLIT.search(text) or _WHICH.search(text) or asking.RANKED.search(text):
        return measures
    (ident, by, how), card = measures[0]
    if not by or str(by[0])[:1] in "@+" or how.get("agg") != "count" or how.get("part") or card is None or card.kind != "index":
        return measures
    from supagent.light.entities import family_of

    noun = finder.stem((re.findall(r"[a-z]{3,}", text[_HOW_MANY.search(text).end():]) or [""])[0])
    if noun and noun not in finder.name_tokens(card.name) and (finder.meaning(noun) & set(finder.name_tokens(str(by[0]))) or family_of(noun) is not None and family_of(noun) == family_of(str(by[0]))):
        return measures                                        # ("how many applications had errors": the applications are counted, and a record is no application)
    plan.by = ""
    return [((ident, [], how), card)]


def _its_own_split(measures: list[tuple[tuple, asking.Card | None]], plan: Plan, text: str, split: Iterable[str]) -> list[tuple[tuple, asking.Card | None]]:
    """(0.22.0) "Average duration and biggest memory user?": the users are of the second figure only. The LLM split both by them, and the average that was asked was nowhere."""
    if len(measures) < 2 or len(plan.names) != len(measures) or list(split) or not plan.by or plan.by[:1] in "@+" or plan.formulas or plan.asks or _SPLIT.search(text) or _THEIRS.search(text) or _OF_IT.search(text):
        return measures
    its = {t for t in finder.name_tokens(plan.by) if t not in ("name", "id", "label", "nom")}
    theirs = [w for x in re.split(r"[,;:?]|\b(?:and|et|puis|then)\b", text) if (_EXTREME.search(x) or _MOST_OF.search(x)) and {y for w in finder.words_of(x) for y in finder.meaning(w)} & its for w in [set(re.findall(r"[a-z]+", x))]]
    says = [any(set(re.findall(r"[a-z]+", _plain(n))) <= w for w in theirs) for n in plan.names]
    return [((m[0], [], m[2]), c) if not said and list(m[1] or []) == [plan.by] else (m, c) for said, (m, c) in zip(says, measures)] if any(says) else measures


_OF_IT = re.compile(r"\b(?:which|who|what|whose|quels?|quelles?|qui|lesquel\w*|laquelle|lequel|it|them|they|he|she|this|these|il|ils|elle|elles|lui|eux|en)\b")      # ("which one is the slowest and how many errors does it have?": both are of that one)
_MOST_OF = re.compile(r"\b(?:top|highest|most|worst|busiest|heaviest)\b")
_HOW_MANY = re.compile(r"\b(?:how many|(?:the )?number of|combien|(?:le )?nombre d)")
_WHICH = re.compile(r"\b(?:which|what|who|where|quels?|quelles?|lesquel\w*|qui|each|chaque|every|breakdown|split|repartition|top|most|plus de|versus|vs|compared?|compar\w+)\b")


def _put_right(got: tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]], q: str, some: list[asking.Card], split: Iterable[str] = ()) -> tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]]:
    measures, plan, lost = got
    text = _plain(q)
    same, _why = of_its_whole(measures, plan)
    if same >= 0:                                              # (nothing says which ones: said, no share that is 100 %)
        measures, lost, plan.names, plan.formulas = [x for n, x in enumerate(measures) if n != same], [*lost, plan.names[same]], [x for n, x in enumerate(plan.names) if n != same], []
    each_of = next(iter(split), "") or ("" if plan.by.startswith("@") else plan.by)
    chosen = measures
    measures = [main_source(m, c, plan.names[n] if n < len(plan.names) and len(chosen) > 1 else q, q, some, each_of) for n, (m, c) in enumerate(chosen)]
    if len({c.name for _m, c in chosen if c is not None}) == 1 < len({c.name for _m, c in measures if c is not None}):
        measures = chosen                                      # (0.22.0) ("notices opened or closed": the two of one source; one of the two was read in another index)
    plan.by = plan.by or next((m[1][0] for m, _c in measures if m[1]), "")
    if each_of and len(measures) > 1 and len(plan.names) == len(measures) and not plan.formulas and (whole := _unsplit(measures, plan.names, q)):
        measures, plan.names = [x for n, x in enumerate(measures) if n not in whole], [x for n, x in enumerate(plan.names) if n not in whole]
    measures = _its_own_split(measures, plan, text, split)
    measures = _all_of_the_split(_a_number(of_the_same_things(measures, q, some), plan, text, split), plan, text)
    if len(measures) > 1 and len(plan.names) == len(measures) and (less := _not_asked(measures, plan, q)):
        log.info("supagent: one figure is asked, left out: %s", ", ".join(plan.names[n] for n in sorted(less)))
        measures, plan.names = [x for n, x in enumerate(measures) if n not in less], [x for n, x in enumerate(plan.names) if n not in less]
    if len(measures) > 1 and len(plan.names) == len(measures):
        if not plan.formulas:
            measures, plan.names = _one_each(measures, plan.names)
        plan.names = _told_apart(plan.names, measures)
    if plan.by and len(measures) == 1 and measures[0][0][1]:
        plan.by = measures[0][0][1][0]
    if (other := _another(q, [c for _m, c in measures], some)) is not None and all(m[2].get("agg") == "count" and not m[2].get("part") for m, _c in measures) and (
            its := [how for m, _c in measures if (how := _same_in(m, other, q)) is not None]) and len(its) == len(measures):
        measures = [(how, other) for how in its]               # ("did the night batch finish?" counted in all the runs: the batch has a status FAILED too)
    elif other is not None:
        plan.notes.append(("not of it", dict(name=other.name, used=next(c.name for _m, c in measures if c is not None))))
    ix, asked = finder.index(), {finder.stem(t) for t in re.findall(r"[a-z0-9]+", text)}
    for _m, c in measures:                                     # (0.19.0) one application's metric among many alike, and no application was named
        if c is not None and c.kind == "metric" and (end := ix.alike(c.name)) and not set(finder.name_tokens(c.name.partition("_")[0])) & asked and not any(k == "one of many" for k, _kw in plan.notes):
            plan.notes.append(("one of many", dict(name=c.name, n=ix.ends[end[1:]] - 1, end=end)))
    noun = asking.noun_of(q)
    from supagent.light import kpis

    if len(measures) == 1 and (c := measures[0][1]) is not None and c.kind == "index" and measures[0][0][1] and (kind := _KINDS.search(text)) is not None:      # (0.22.0) "what kinds of failures", "genres d'\u00e9checs": the causes, that no field calls "kind"
        cause = next((f for f, r in c.roles.items() if r == "cause"), "") if any(kpis.went_wrong(w) for w in re.findall(r"[a-z]+", text)) else ""
        if cause and not {finder.stem(w) for w in finder.name_tokens(plan.by)} & {finder.stem(kind.group(1))}:
            (m, _c) = measures[0]
            measures, plan.by = [((m[0], [cause], m[2]), c)], cause
        noun = ""
    if plan.by and noun and len(measures) == 1 and measures[0][1] is not None and _named_wanted(text, plan) and not _names(noun, plan.by, measures[0][1]):
        (m, c) = measures[0]
        if (not _SPLIT.search(text) or asking.RANKED.search(text)) and (better := next((f for f in c.fields if c.fields[f] == "word" and _app(f)), "")) and not _app(plan.by):
            measures, plan.by = [((m[0], [better], m[2]), c)], better      # (no field names its jobs: by application, no internal number of a queue)
        if plan.asks in ("repeated", "stopped") and plan.by in c.keys:
            measures, plan.by = [((m[0], [], m[2]), c)], ""    # (light.ops says that nothing names them)
        elif not plan.notes and not set(finder.name_tokens(plan.by)) & asked:      # (the question says by what: nothing to explain; one reason is enough; CUSTOMER_ID is what names the customers)
            plan.notes.append(("no name", dict(name=c.name, things=noun, by=said_by(plan.by))))
    if LOST_MOST.search(text) and any(m[2].get("lowest") for m, _c in measures):      # "P&L by desk and the biggest loss": the lowest of them is
        lost = [x for x in lost if not _LOST.search(norm(x))]
    if plan.by and len(measures) == 2 and (each := next((n for n, (m, c) in enumerate(measures) if m[2].get("agg") == "distinct" and c is not None and c.idents.get(plan.by) == m[0]), None)) is not None:
        if not plan.formulas:
            plan.formulas = [(f"{plan.names[1 - each]} / {plan.names[each]}", f"{'BA'[each]} / {'AB'[each]}")]
        measures, plan.by = [((m[0], [], m[2]), c) for m, c in measures], ""      # "orders per customer on average": one average, no line for each customer
    if plan.by and not plan.asks and not _named_wanted(text, plan) and any(m[2].get("agg") == "sum" for m, _c in measures) and all(c is not None and plan.by in c.keys for _m, c in measures):
        kept = [n for n, (m, _c) in enumerate(measures) if m[2].get("agg") != "count"]
        measures, plan.names, plan.formulas, plan.by = [((measures[n][0][0], [], {**measures[n][0][2], **({"agg": "avg"} if measures[n][0][2].get("agg") == "sum" else {})}), measures[n][1]) for n in kept], [
            plan.names[n] for n in kept], [], ""               # (0.19.0) "how much is that per order?", an order being one record: its average, no line for each order
    held = [{str(c[0]).lower() for c in m[2].get("only") or [] if c[1] in ("=", "!=")} for m, _c in measures]
    if plan.by and len(measures) > 1 and all(plan.by.lower() in x for x in held) and not _SPLIT.search(text):      # delivered, not delivered: two figures, no line for each status
        measures, plan.by = [((m[0], [], m[2]), c) for m, c in measures], ""
    if len(measures) == 1 and plan.by and not plan.asks and not list(split) and not _SPLIT.search(text) and measures[0][0][2].get("agg") == "count" and not measures[0][0][2].get("part"):
        measures = [((m[0], m[1], {**m[2], "unasked": True}), c) for m, c in measures]      # (0.22.0) ("and the runs on this server?": the LLM made a line for each job; how many there are is said too)
    n = len(measures)
    measures, plan = _used_of(measures, plan, text)
    return measures, plan, [x for x in lost if not _PEAK.search(norm(x))] if len(measures) < n or any(m[2].get("agg") == "usage" for m, _c in measures) else lost      # (its peak is with it)


_SEVERAL_ASKED = re.compile(r"[,;&+/]|\b(?:and|or|et|ou|vs|versus|with|avec|without|sans|against|contre|compar\w*|than|que|qui|beside|next to|plus|minus|moins|why|pourquoi|while|when|where|whose|that|which|quand|dont|"
                           r"both|side|cote|together|follow\w*|cause\w*|because|linked?|related?|lien|health\w*|wrong|ok|state|status|etat|everything|tout)\b")


def _unsplit(measures: list[tuple[tuple, asking.Card | None]], names: list[str], q: str) -> set[int]:
    """(0.21.0) "The incidents and the failures by application", and the LLM gives the failures of two sources: the one that has no application gives its place to the one that has."""
    asked = {finder.stem(w) for w in finder.words_of(norm(q))}
    said = [{w for w in asked if finder.meaning(w) & set(finder.words_of(norm(x)))} for x in names]
    return {n for n, (m, c) in enumerate(measures) if c is not None and not m[1] and said[n] and any(x[1] and said[n] <= said[i] for i, (x, _c) in enumerate(measures))}


def _not_asked(measures: list[tuple[tuple, asking.Card | None]], plan: Plan, q: str) -> set[int]:
    """(0.21.0) "FAILED transfers by application" is one figure, and a local LLM gives one for each source that it sees: the failed jobs too, in a second column. The ones that say less of the
    question than another one of them does; none when the question asks for several, or for a calculation."""
    from supagent.light import proof, resources

    if plan.formulas or plan.asks or plan.share or _SEVERAL_ASKED.search(_plain(q)) or any(
            c is None or m[2].get("resource") or m[2].get("kpi") or c.kind == "metric" and resources.of_metric(c.name) is not None for m, c in measures):
        return set()
    if any(c.kind == "metric" and c.metric_type != "counter" and _CAPACITY & {finder.stem(t) for t in finder.name_tokens(c.name)} for _m, c in measures if c is not None):
        return set()                                           # (what is used and what there is: "close to the licence limit?" needs both)
    left = [set(proof.uncovered(q, m, replace(c, said="", notes={}), q)) for m, c in measures]      # type: ignore[type-var]   (what it reads, no word of the long text about its source)
    return {n for n, own in enumerate(left) if any(other < own for other in left)}


def main_source(m: tuple, c: asking.Card | None, name: str, q: str, some: list[asking.Card], by: str = "") -> tuple[tuple, asking.Card | None]:
    """(0.19.0) Two sources can count the same thing ("failed jobs": an index of runs, a small one of the batch, a counter): the code says which one, always the
    same. The one whose name says the subject; the records before a counter; what the team's panels read; then the most records. Only a source that knows every
    word, every condition and every name that the chosen one knows takes its place. (0.21.0) `by`: what the question splits by, when the chosen one has no field for it ("failed jobs and cpu by
    server", of a counter without servers): the one that has it comes first, and is split."""
    if c is None or m[2].get("agg") != "count" or m[2].get("part") or len(some) < 2:
        return m, c
    valued = {finder.stem(t) for x in m[2].get("only") or [] for v in x[2] for t in finder.name_tokens(str(v))}
    asked = {w for w in finder.words_of(norm(name)) if w not in OF_COMPARING and w not in finder.ASKING}
    asked = {w for w in asked if not finder.meaning(w) & valued}

    def worth(card: asking.Card) -> tuple[set[str], tuple]:
        own = {finder.stem(t) for t in finder.name_tokens(card.name)}
        every = own | set(finder.text_tokens(card.said)) | {finder.stem(t) for f in card.fields for t in finder.name_tokens(f)}
        named = {w for w in asked if finder.meaning(w) & own}
        return {w for w in asked if finder.meaning(w) & every}, (not m[1] and bool(by) and bool(asking.held(by, card)), len(named), card.kind == "index", card.shown > 0, len(str(int(card.docs))))

    from supagent.light import kpis, unclear

    knows, best = worth(c)
    things = {w: found for w, found in finder.index().places(q).items() if not any(kpis.is_state([f[2], "=", [w]]) for f in found)}
    bound = bool(things) and unclear.holds(c, things)
    out = (m, c)
    for other in some:
        if other is c or other.metric_type not in ("", "counter"):
            continue
        its, value = worth(other)
        if value <= best or not knows <= its or (how := _same_in(m, other, q, value[1] > best[1])) is None:      # (its name says one word more of the question: "the runs")
            continue
        if bound and not unclear.holds(other, things):          # (0.22.0) (the runs, when it is the loads that have srv-3: the loads stay)
            continue
        best, out = value, ((how[0], [own], how[2]) if not m[1] and by and (own := asking.held(by, other)) else how, other)
    if out[1] is not c:
        log.info("supagent: the form chose %s, the main source of this is %s", c.name, out[1].name)
    return out


def _things_of(m: tuple, c: asking.Card | None) -> set[str]:
    from supagent.light import hosts

    return {hosts.key(v) for v in c.values.get(m[1][0]) or []} if c is not None and len(m[1]) == 1 and c.whole.get(m[1][0]) else set()      # (all of them are known)


def strangers(measures: list[tuple[tuple, asking.Card | None]], q: str) -> list[tuple[int, set[str]]]:
    """[(a figure that can be read elsewhere, the names that the other one has)], of two figures split by things that they have not in common. Never the one whose source the question names."""
    if len(measures) != 2 or any(not _things_of(m, c) for m, c in measures) or _things_of(*measures[0]) & _things_of(*measures[1]):
        return []
    asked = {x for w in finder.words_of(norm(q)) for x in finder.meaning(w)}
    return [(i, _things_of(*measures[1 - i])) for i, (_m, c) in enumerate(measures) if not asked & {finder.stem(t) for t in finder.name_tokens(c.name)}]      # type: ignore[union-attr]


def of_the_same_things(measures: list[tuple[tuple, asking.Card | None]], q: str, some: list[asking.Card]) -> list[tuple[tuple, asking.Card | None]]:
    """(0.21.0) Two figures side by side, by application, from two sources that have no application in common: every line had one figure and a hole. Another source that says the same figure, and
    has names of the other one, takes the place of the one that says less of the question."""
    for i, theirs in strangers(measures, q):
        m, c = measures[i]
        for other in some:
            if other is c or other is measures[1 - i][1] or m[2].get("agg") != "count" or m[2].get("part") or (how := _same_in(m, other, q)) is None or not _things_of(how, other) & theirs:
                continue
            log.info("supagent: %s has none of the names of the other figure: %s", c.name if c is not None else "", other.name)
            return [(how, other) if n == i else x for n, x in enumerate(measures)]
    return measures


def _that_word(q: str, card: asking.Card) -> list[list[Any]]:
    """What this source has under the very word of the question: "failed" is FAILED, and KILLED beside it is another state. []: nothing."""
    return [[f, "=", list(v)] for w in proof._wrong_words(q) for f, v in proof.values_said(finder.stem(norm(w)), card).items()][:1]      # pylint: disable=protected-access


def _same_in(m: tuple, card: asking.Card, q: str, meant: bool = False) -> tuple | None:
    """This count, as another source says it: its split and its conditions under the names they have there. None: it has not all of them. (0.22.0) `meant`: a failure is one under another word,
    KO here and FAILED there."""
    from supagent.light import kpis

    split, only = [], []
    for by in m[1]:
        if not (own := asking.held(by, card) or asking.split_in(q, card)):
            return None
        split.append(own)
    for name, op, values in m[2].get("only") or []:
        if op not in ("=", "!="):
            return None
        near = asking.held(name, card)
        for f in dict.fromkeys(x for x in (near, *(f for f, k in card.fields.items() if k == "word")) if x):
            low = {v.lower(): v for v in card.values.get(f) or []}
            if all(str(v).lower() in low for v in values):
                only.append([f, op, [low[str(v).lower()] for v in values]])
                break
        else:
            if meant and op == "=" and kpis.is_state([name, op, values]) and all(kpis.went_wrong(str(v)) == "failed" for v in values) and len(its := _that_word(q, card) or proof.failing(card)) == 1 and its[0][1] == "=":
                only += its
                continue
            if near is None or card.whole.get(near) and not (hosts.is_server(near) and all(any(hosts.same(x, str(v)) for x in card.values.get(near) or []) for v in values)):      # (a server among thousands: its name is not among the ones learned)
                return None
            only.append([near, op, values])
    return card.ident, split, {**m[2], "only": only}


def said_as(q: str, words: Iterable[str]) -> str:
    """What the question itself calls a figure, in its language: the shortest piece of it that holds all these words (stems)."""
    wanted = {w: finder.meaning(w) for w in words}
    if not wanted:
        return ""
    said = list(re.finditer(r"[\w%.-]+", q))
    stems_, best = [{finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(x.group()))} for x in said], None
    for a in range(len(said)):
        left = dict(wanted)
        for b in range(a, min(len(said), a + len(wanted) + 2)):
            left = {w: s for w, s in left.items() if not s & stems_[b]}
            if not left:
                if best is None or b - a < best[1] - best[0]:
                    best = (a, b)
                break
    return q[said[best[0]].start():said[best[1]].end()].strip(" .,?!") if best else ""


def _named_wanted(text: str, plan: Plan) -> bool:
    """The names of the things are asked: "which jobs", "the longest jobs", "jobs that failed twice"; not "the jobs by application"."""
    return plan.asks in ("repeated", "stopped") or asking.RANKED.search(text) is not None or not _SPLIT.search(text) and bool(re.search(r"\b(?:which|quels?|quelles?|top|longest|slowest|biggest|worst|plus longs?|plus lents?)\b", text))


def _names(noun: str, by: str, card: asking.Card) -> bool:
    """This split shows the things themselves: JOB for "jobs", ERROR_MESSAGE for "error messages", node for "servers"."""
    from supagent.light.measures import _alike as same

    if by in card.keys:                                        # (a number for each run: no name)
        return False
    own = finder.stem(norm(noun))
    tokens = set(finder.name_tokens(by))
    return asking.naming(noun, card) == by or same(noun, [by]) is not None or bool({own, *(finder.stem(x) for x in finder.others(own))} & tokens) and not tokens & {"type", "kind", "status", "mode", "class", "categori"}


def _app(name: str) -> bool:
    from supagent.light.entities import family_of

    family = family_of(name)
    return family is not None and family == family_of("application")


def _used_of(measures: list[tuple[tuple, asking.Card | None]], plan: Plan, text: str) -> tuple[list[tuple[tuple, asking.Card | None]], Plan]:
    """What is used and what there is, two levels: one figure in %, true at each moment, so its peak is one (0.18.0 divided the averages, or the peaks of
    two moments). A plain "A in % of B" keeps its three columns."""
    gauges = {c.ident: c for _m, c in measures if c is not None and c.kind == "metric" and c.metric_type == "gauge"}
    if len(gauges) != 2 or any(c is None or c.ident not in gauges for _m, c in measures) or not (_USED.search(text) or plan.asks == "forecast") or (plan.formulas and not _PEAK.search(text) and not plan.asks):
        return measures, plan
    of = [c for c in gauges.values() if _CAPACITY & {finder.stem(t) for t in finder.name_tokens(c.name)}]
    used = [c for c in gauges.values() if c not in of]
    if len(of) != 1 or len(used) != 1 or of[0].source != used[0].source or not set(finder.name_tokens(of[0].name)) & set(finder.name_tokens(used[0].name)):
        return measures, plan
    m = next(m for m, c in measures if c is not None and c.ident == used[0].ident)
    labels = [x for x in used[0].fields if x in of[0].fields]
    name = plan.formulas[0][0] if plan.formulas else next(n for n, (_m, c) in zip(plan.names, measures) if c is not None and c.ident == used[0].ident)
    how = {**m[2], "agg": "usage", "of": of[0].name, "labels": labels, "title": f"{used[0].name} / {of[0].name}"}
    plan.names, plan.formulas = [name], []
    return [((m[0], [x for x in m[1] if x in labels], how), used[0])], plan


def _end_of_date(f: dict[str, Any], q: str, card: asking.Card | None) -> str:
    """(0.19.1) The minimum of a date is when the first record came, the maximum when the last one did: "le plus vieux ticket" as the minimum of OPENED_TIME, a field that is
    no number, was refused and nothing was found."""
    way, name = str(f.get("calculate") or ""), str(f.get("field") or "")
    if way not in ("minimum", "maximum") or not name or card is None or card.kind != "index":
        return ""
    kind = next((k for x, k in card.fields.items() if x.lower() == name.lower()), None)
    dated = kind == "date" or kind is None and set(finder.name_tokens(name)) & {"date", "time", "at", "day", "timestamp"} and (form.end_said(q) or re.search(r"\b(?:when|date|quand|since)\b", _plain(q)))
    return ("first_time" if way == "minimum" else "last_time") if dated else ""


def _ends(new: tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]], q: str) -> None:
    """"The oldest open ticket", "the latest failed job": when, not how many. A minimum of a field that the question does not name (the hours of the first response) is not
    the oldest record: the records themselves are, by their date."""
    from supagent.light import hours, kpis, listed
    from supagent.models import KObject

    end, measures, hour = form.end_said(q), new[0], hours.asked(q)
    if hour is not None and measures and measures[0][1] is not None and measures[0][1].kind == "index" and hours.field(o := db.session.get(KObject, measures[0][1].ident), hour[0]) and not (hours.in_time(q) and hours.says_late(o)):
        (_ident, _by, how), c = measures[0]                    # (0.19.1) "when did the failed jobs finish?": the hour that these records carry
        if hours.in_time(q):                                   # ("was it late?": the hour says it, no state of a record does)
            how = {**how, **{k: [x for x in how.get(k) or [] if kpis.went_wrong(str(x[0])) != "late" and not any(kpis.went_wrong(str(v)) == "late" for v in x[2])] for k in ("only", "part")}}
        del measures[1:]
        measures[0], new[1].asks = ((c.ident, [], {"agg": "count", "only": [*(how.get("only") or []), *(how.get("part") or [])], "part": [], "sure": True, "moment": hour[0].name}), c), "at_hour"
        new[1].by, new[1].top, new[1].share, new[1].formulas, new[1].names = "", 0, False, [], [
            named_plainly(c) + (f" ({', '.join(some)})" if (some := [str(v) for x in how.get("only") or [] if x[1] == "=" for v in x[2][:3]]) else "")]
        return
    some = listed.asked(q)
    if some is not None and len(measures) == 1 and not measures[0][0][2].get("part") and (c := measures[0][1]) is not None and c.kind == "index" and new[1].asks in ("", "last_time", "since_when"):
        (ident, by, how), c = measures[0]                      # (0.19.1) "the last 5 failed jobs": the records themselves; "the 5 slowest jobs" is a ranking when it is split
        number = how.get("agg") != "count" and ident != c.ident
        plain_ = {finder.stem(w) for w in re.findall(r"[a-z0-9]+", norm(q))}
        if by and some.way in ("big", "low") and number and (by[0] in c.keys or not plain_ & {finder.stem(t) for t in finder.name_tokens(by[0])} and not _SPLIT.search(norm(q))):
            by = []                                            # ("the 5 biggest orders" by ORDER_ID, "the 3 longest batch runs" by JOB: nobody asked by what)
        who = _each_word(q) - {finder.stem(w) for w in finder.name_tokens(c.name)} if some.way in ("big", "low") and number and not by else set()
        if who and (each := next((f for f, kind in c.fields.items() if kind == "word" and f not in c.keys and who & {finder.stem(w) for w in finder.name_tokens(f)}), "")):
            measures[0] = ((ident, [each], how), c)            # ("the 2 slowest robots" of the runs: a line for each robot, no run)
            new[1].by, new[1].top = each, new[1].top or some.n
        elif some.way in ("big", "low") and number and not by or some.way in ("new", "old") and not (number and by):
            measures[0], new[1].asks = ((ident if number and some.way in ("big", "low") else c.ident, [], {**how, "agg": how.get("agg") if number and some.way in ("big", "low") else "count", "listed": [some.n, some.way]}), c), "listed"
            new[1].by, new[1].top, new[1].share, new[1].formulas = "", 0, False, []
            return
    if not end or new[1].asks not in ("", "last_time") and (new[1].asks != "since_when" or form.asks_said(q) == "since_when") or len(measures) != 1 or measures[0][0][2].get("part"):
        return                                                 # (0.19.1) (a "since when" that only the LLM reads in "the oldest ticket, what is its date?")
    (ident, by, how), c = measures[0]
    if end == "last_time" and how.get("agg") != "count" and form.its_number(q):
        new[1].asks = ""                                       # ("how long did the last run take?": see light.derived)
        return
    if how.get("agg") in ("min", "max") and c is not None and c.kind == "index":
        read = {finder.stem(t) for f, i in c.idents.items() if i == ident for t in finder.name_tokens(f)}
        if read & {x for w in finder.words_of(q) for x in finder.meaning(w)}:
            return                                             # ("the longest response time of the latest runs")
        measures[0] = ((c.ident, by, {**how, "agg": "count"}), c)
    elif how.get("agg") != "count":
        return
    new[1].asks = end


_AGAIN_AND_AGAIN = re.compile(r"\b(?:times|repeat\w*|recur\w*|again|keeps?|always|often|each time|every time|several|multiple|many times|flapping|fois|toujours|souvent|repet\w*|recurr\w*|encore|sans cesse)\b")


class NoForm(ValueError):
    """(0.20.0) The LLM answered, twice, and never with the form: a server without a JSON schema nor tool calls, a model too small. It is not "nothing fits"."""


def _fill(llm: Any, q: str, some: list[asking.Card], known: list[Known], defined: list[str], period: str, split: list[str], told: Callable[[Any], None] = lambda usage: None,
         before: str = "", asks: str = "", seconds: float = SECONDS, tried: list[dict[str, Any]] | None = None, faults: list[str] | None = None) -> tuple[list[tuple[tuple, asking.Card | None]], Plan, list[str]] | None:
    """The form the LLM filled in, checked: ([(measure, its source)], the plan, the names of the figures no source holds). None: nothing fits.
    `asks`: the kind of answer that the words of the question say (light.form.asks_said): told to the LLM, and never lost.
    `seconds`: all the time there is. A server that is slow is waited for: asked again, it would begin again, at the end of its queue."""
    from supagent.llm import bounded

    ready = {f"R{n}": k for n, k in enumerate(known, 1)}
    head = "\n\n".join(["SOURCES:\n" + "\n".join([f"{key}: READY. {k.text}" for key, k in ready.items()] + [c.text for c in some])] + (
        ["DEFINITIONS OF THE TEAM (to apply when the question is about that thing):\n" + "\n".join(asking.as_form(defined))] if defined else []) + (
        [f"BEFORE IN THIS CHAT (what the question leaves out is there: the thing, the conditions, the source; what it says itself comes first):\n{before}"] if before else []) + [
        f"QUESTION: {q}\nITS DATES (read by the program): {period}" + _split_of(q, some, split) + ("\nIt asks for a result between figures, or for a part in %: compute, or share." if a_result(q) else "") + (
            f"\nIts words say: asks = {asks}." if asks and asks != "figures" else "")])
    messages: list[dict] = [{"role": "system", "content": form.SYSTEM}, {"role": "user", "content": head}]
    until, best, filled = time.time() + seconds, None, False
    for turn in range(2):
        with bounded(llm, max(5.0, until - time.time())):
            try:
                msg = llm.form(messages, form.TOOL, FORM_TOKENS, form.EXAMPLE)
            except Exception as ex:  # pylint: disable=broad-except   (what was right the first time is kept)
                from supagent.runner import Cancelled

                if best is None or isinstance(ex, Cancelled):
                    raise
                return best
        told(getattr(llm, "last_usage", None))
        got, maybe = _form(msg), False
        if got is None and not turn and getattr(llm, "last_finish", None) == "length" and until - time.time() > 8:
            log.info("supagent: the form never ended (%d tokens), asked once more", FORM_TOKENS)
            messages[1] = {"role": "user", "content": f"{head}\nThe form only, on one line, nothing else."}
            continue
        try:
            if got is None:
                raise asking.Wrong("call ask_figures with its figures")
            filled = True
            if tried is not None:
                tried.append(got)
            new, wrong = _checked(got, q, some, ready, split, defined, before)
            best = new if new is not None else best            # (what was right the first time is kept)
            if new is not None:
                kind = str(got.get("asks") or "").strip().lower()
                new[1].asks = asks or (kind if kind in form.ASKS and kind != "figures" else "")
                _ends(new, q)
                times = got.get("times")
                if new[1].asks == "at_hour":
                    return new
                if new[1].asks == "repeated" and not asks and (asking.limits_said(q) or not _AGAIN_AND_AGAIN.search(_plain(q))):
                    new[1].asks = ""                           # ("pools with more than 90 killed jobs", "late more than 10 minutes": a limit, no repetition)
                new[1].times = form.times_said(q) or (int(times) if isinstance(times, (int, float)) and 1 < times < 1000 else 0)
                if new[1].asks == "stopped" and not asks and who_has_none(q) is not None and any(m[2].get("only") for m, _c in new[0]):
                    new[1].asks = ""                           # ("which applications have no failed job": of all of them, not of those that had some)
                if not wrong and not turn and new[1].asks in ("repeated", "stopped"):
                    wrong = _names_wanted(q, best[0][0], some)
                if not wrong and not turn and not known:
                    wrong = _of_another(q, [c for _m, c in best[0]], some)
                if not wrong and not turn:
                    wrong = of_its_whole(best[0], best[1])[1]
                if not wrong and not turn:
                    forms = [{"measure": m, "only": [*(m[2]["only"]), *(m[2].get("part") or [])], "card": c} for m, c in best[0] if c is not None]
                    wrong = (asking.forgotten(forms, defined) if len(forms) == 1 and not known else "") or next(
                        (x for n, (m, c) in enumerate(best[0]) if c is not None and (x := proof.doubt(best[1].names[n], m, c, q, some))), "") or proof.unread(q, best[0]) or asking.completed(
                        q, forms, " ".join([k.name for k in known] + [f"{c[0]} {v}" for k in known for c in k.measure[2].get("only") or [] for v in c[2]])) or next(
                        (f"\u201c{w[0]}\u201d is asked, and nothing that the figure \u201c{best[1].names[n]}\u201d reads says it" for n, (m, c) in enumerate(best[0]) if c is not None
                         and (w := [x for x in proof.uncovered(best[1].names[n], m, c, q, defined, things_of(q)) if not proof.stands_for(x, m, q)])), "")      # (0.19.1) "returned runs", and every run is counted
                    maybe = bool(wrong)
            if not wrong:
                return best
            raise asking.Wrong(wrong)
        except asking.Wrong as ex:
            log.info("supagent: the form was not right: %s", ex)
            if faults is not None:
                faults.append(str(ex))
            if turn or until - time.time() < 8:
                if not filled:
                    raise NoForm("the LLM answered without the form") from ex
                return best
            messages += [{"role": "assistant", "content": json.dumps(got, ensure_ascii=False)[:1200] if got else "-"},
                         {"role": "user", "content": f"This is not in the form. {ex}\nWhen it is about what is asked, call ask_figures again with its condition; else call it again with the same form." if maybe else
                          f"Not right: {ex}. Call ask_figures again with the whole form."}]
    return best


def named_plainly(card: asking.Card) -> str:
    """A source as a person says it: "shop tickets", "licence tokens in use"."""
    from supagent.light import kpis

    name = kpis.index_names(set(finder.index().sources)).get(card.name, card.name) if card.kind == "index" else re.sub(r"_(?:total|bucket|sum|count|created)$", "", card.name)
    return " ".join(re.split(r"[-_.:]+", name)).strip().lower()


def said_short(card: asking.Card | None, most: int = 110) -> str:
    """What a source is, in one line: its description, without what the learning was not sure of."""
    text = re.sub(r"^(?:Probably|Sans doute)[ ,:]+", "", " ".join(str(card.said if card is not None else "").split()))
    text = re.split(r"(?<=[a-z)])[.;] ", text)[0]
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "\u2026"


def also_in(q: str, used: asking.Card | None, some: list[asking.Card], where: dict[str, list[tuple]] | None = None) -> str:
    """(0.19.1) The other index that has the records asked, when two of them do and the question says neither ("the failed jobs": of the index jobs, or the JOB_NAME of the
    batch): it is one click away under the answer, and nobody is stopped by a question. "": there is one only."""
    from supagent.light import kpis, unclear
    from supagent.models import KObject

    if used is None or used.kind != "index":
        return ""

    def names_of(c: asking.Card) -> set[str]:
        o = db.session.get(KObject, int(c.ident))
        return set(finder.name_tokens(c.name)) | set(finder.name_tokens(kpis.who_of(o) or "" if o is not None else ""))

    asked = {w for w in finder.words_of(q) if w not in finder.ASKING and w not in kpis.VAGUE and not kpis.went_wrong(w)}
    said = {w for c in some if c.kind == "index" and set(finder.name_tokens(c.name)) <= asked and len(finder.name_tokens(c.name)) > 1 for w in [c.name]}
    mine = asked & names_of(used) - {"name", "id"}
    return "" if said or not mine else next((c.name for c in some if c.kind == "index" and c.name != used.name and mine <= names_of(c) and unclear.holds(c, where or {})), "")


def things_of(q: str) -> list[str]:
    """The values that the question names, as it writes them: SHOP, srv-3, FR."""
    return list(finder.index().places(q))


def _split_of(q: str, some: list[asking.Card], split: list[str]) -> str:
    """The field each source has for what the question splits by: a source that calls the servers NODE has them too."""
    if not split:
        return ""
    has = {c.key: asking.split_in(q, c) or asking.held(split[0], c) for c in some}
    return f"\nBY {split[0]}, in each source: " + ", ".join(f"{k} {f or 'has none'}" for k, f in has.items()) if any(has.values()) else ""


def _of_another(q: str, used: list[asking.Card | None], some: list[asking.Card]) -> str:
    """What to tell the LLM when the question names another source than the one of its form; "": nothing."""
    c = _another(q, used, some)
    return f"the question is about {c.name} ({c.key}), and this form reads {used[0].name}. If {c.key} does not hold what is asked, its source is \"none\"" if c is not None else ""      # type: ignore[union-attr]


def _another(q: str, used: list[asking.Card | None], some: list[asking.Card]) -> asking.Card | None:
    """"Late batch jobs" read from the reports, because these have a status LATE: the source of the message that the question names, and that no figure reads."""
    own = {c.key: set(finder.name_tokens(c.name)) for c in some if c.kind == "index"}
    shared = {t for t in set().union(*own.values()) if sum(t in x for x in own.values()) > 1} if len(own) > 1 else set()
    from supagent.light import stated

    asked = set(finder.words_of(stated.without(q)))            # (0.20.1) ("for position_label D": a condition, not an index of labels)
    split = _each_word(q)
    named = [c for c in some if (mine := own.get(c.key, set()) - shared) and mine <= asked and not mine <= split]      # (0.19.1) "the slowest apps" are asked of the runs, by application: not of the list of the apps
    if named and used and all(c is not None and _says_more(q, c, named[0], own[named[0].key] - shared) for c in used):
        return None
    if not named or not used or any(c is None or c in named or set(finder.name_tokens(c.name)) & (asked - {finder.stem(w) for w in _KIND_WORDS}) for c in used):
        return None
    return named[0]


_BY_WHAT = re.compile(r"\b(?:top|slowest|fastest|busiest|worst|best|biggest|largest|heaviest|longest)\s+(?:\d+\s+)?([a-z]+)\W*(?=$|\b(?:by|per|in|for|of|this|last|yesterday|today|with|on)\b)|"
                      r"\b(?:which|what|quel(?:le)?s?)\s+([a-z]+)\b(?=.*\b(?:most|least|more|slow\w*|fast\w*|highest|lowest|fail\w*|plus|moins)\b)|\b(?:per|by|each|every|par|chaque)\s+([a-z]+)\b|\bles\s+([a-z]+)\s+les\s+(?:plus|moins)\b")


def _each_word(q: str) -> set[str]:
    """The words that say who is ranked or how it is split: the apps of "the slowest apps", "which apps fail most?", "failures per app"."""
    return {finder.stem(w) for m in _BY_WHAT.finditer(norm(q)) for w in m.groups() if w}


def _says_more(q: str, c: asking.Card, named: asking.Card, thing: set[str]) -> bool:
    """(0.19.1) "How many orders were late?" read from the shipments: each one has its ORDER_ID, and only they say LATE. A source that is only like the one named (the reports, for "late
    batch jobs") has no field for these things."""
    if not any((own := set(finder.name_tokens(f)) - _KEY_WORDS) and own <= thing for f in c.fields):
        return False
    words = [w for w in finder.words_of(q) if w not in thing]
    return any(proof.values_said(w, c) and not proof.values_said(w, named) for w in words)


_KEY_WORDS = set("id name number num key ref code uuid".split())
_KIND_WORDS = "job run task record log event document line".split()


def _names_wanted(q: str, first: tuple[tuple, asking.Card | None], some: list[asking.Card]) -> str:
    """"Which jobs did not run": the split names jobs, or another source does. Changes the split when the source itself has the right field; else what
    to tell the LLM; "": it is right, or no source names them."""
    measure, card = first
    noun = asking.noun_of(q)
    if card is None or not noun:
        return ""
    if (own := asking.naming(noun, card)):
        if own not in measure[1]:
            measure[1][:] = [own]
        return ""
    other = next(((c, f) for c in some if c.key != card.key and (f := asking.naming(noun, c))), None)
    return f"{card.key} has no field that names the {noun} ({measure[1][0] if measure[1] else 'by is empty'} does not); {other[0].key} has {other[1]}" if other else ""


RANKING = re.compile(rf"\b(?:{asking._TOP}|{asking._LOW})\b")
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


# (0.19.0) a number of names, in figures or in words; "the last 2 days" and "les 3 premières semaines" count days and weeks
_WORDS_OF = {w: i for i, both in enumerate("two deux|three trois|four quatre|five cinq|six|seven sept|eight huit|nine neuf|ten dix".split("|"), 2) for w in both.split()}
_MANY = rf"(\d{{1,2}}|{'|'.join(_WORDS_OF)})(?!\s+(?:first\s+|last\s+|premiere?s?\s+|dernieres?\s+)?(?:second|minute|hour|day|week|month|quarter|year|heure|jour|semaine|mois|trimestre|annee|an)s?\b)"
_BEST = r"(?:first|worst|best|highest|lowest|biggest|largest|busiest|slowest|fastest|longest|shortest|premiere?s?|meilleure?s?|pires?)"
TOP = re.compile(rf"\b(?:top|{_BEST})\s+{_MANY}\b|\b{_MANY}\s+{_BEST}\b"
                 rf"|\b(?:the|les|des)\s+{_MANY}\s+[\w-]+\s+(?:with the (?:most|least|highest|lowest)|(?:qui ont|avec|ayant) le (?:plus|moins)|(?:les|la|le) (?:plus|moins|pires?|meilleure?s?))\b"
                 rf"|\b(?:which|what|quel(?:le)?s?)\s+(?:(?:are|were|sont|etaient)\s+)?(?:(?:the|les)\s+)?{_MANY}\s+[a-z]")


_OF_THE_FIRST = re.compile(rf"\b(?:of|for|on|des|de|pour|sur)\s+(?:the\s+|les\s+|our\s+|nos\s+)?(?:(?:top|{_BEST})\s+{_MANY}|{_MANY}\s+{_BEST})\s+(?P<a>[a-z][\w-]+)|"
                           rf"\b(?:of|for|on|des|de|pour|sur)\s+(?:the\s+|les\s+)?{_MANY}\s+(?P<b>[a-z][\w-]+)\s+(?:with the (?:most|highest)|(?:les|la|le) plus)\b")


_HAS_MOST = re.compile(r"^(?P<a>[^,?]{2,60}?)\s+(?:of|on|for|in|de|du|des|sur|pour)\s+(?:the\s+|our\s+|l[ea]s?\s+|nos\s+)?(?P<t>[a-z]+)\s+"
                       r"(?:(?:with|where|that ha[sd]|that have|which ha[sd]|which have|having)\s+(?:the\s+)?most\s+|(?:avec|ayant|o[u\u00f9]|qui a|qui ont)\s+(?:il y a\s+)?le plus\s+(?:de\s+|d['\u2019]))(?P<b>[^,?]{3,60}?)\s*\?*\s*$", re.I)
_LEADS = re.compile(r"^\W*(?:(?:what(?:'s| is| are)|show(?: me)?|give(?: me)?|quel(?:le)?s? (?:est|sont)|donne[- ]moi|montre[- ]moi)\s+)?(?:(?:the|l[ea]s?)\s+)?", re.I)


_FAILED_MOST = re.compile(r"^(?P<a>.{2,60}?\bwhere )(?:the )?(?P<b>[\w.:-]+(?: [\w.:-]+)?) (?P<verb>failed|crashed|runs?|ran|stopped)(?: the)?(?P<most> most)(?=\s*\?*\s*$|\s+(?:today|yesterday|this|last)\b)", re.I)      # "where LOAD failed most"


_FAIL_THE_MOST = re.compile(r"^(?P<a>[^,?]{2,60}?)\s+(?:of|on|for|in|de|du|des|sur|pour)\s+(?:the\s+|our\s+|l[ea]s?\s+|nos\s+)?(?P<t>[a-z]+)\s+(?:that|which|qui)\s+(?:fail(?:s|ed)?|crash(?:es|ed)?|[e\u00e9]chou\w+|plant\w+)\s+"
                            r"(?:the\s+|le\s+)?(?P<how>most|plus)(?P<end>\s*\?*\s*$|\s+(?:today|yesterday|this|last|hier|aujourd|cette|ce)\b.*$)", re.I)


def of_the_most(q: str) -> str:
    """(0.21.0) "The incidents of the applications with the most failures" are two figures of each application: "failures and incidents by application", the first
    one ranks them. Without it, what the things were chosen by was lost without a word. The same question when it says no such thing."""
    from supagent.light import finder
    from supagent.light.entities import is_thing

    if (f := _FAIL_THE_MOST.match(q)) is not None:             # "the incidents of the apps that fail the most"
        of, most = ("des", "avec le plus d'\u00e9checs") if f.group("how").lower() == "plus" else ("of the", "with the most failures")
        q = f"{f.group('a')} {of} {f.group('t')} {most}{f.group('end')}"
    q = _FAILED_MOST.sub(lambda m: f"{m.group('a')}most {m.group('b')} {'' if m.group('verb').lower() in ('run', 'runs', 'ran') else m.group('verb') + ' '}jobs", q)
    m = _HAS_MOST.match(q)
    if m is None or not any(is_thing(x) for w in (norm(m.group("t")), norm(m.group("t")).rstrip("s")) for x in (w, *finder.english(w))):
        return q
    a, b, t, french = _LEADS.sub("", m.group("a")), m.group("b"), m.group("t"), bool(re.search(r"\ble plus\b", m.group(0), re.I))
    when = re.search(r"\s+(?:today|yesterday|this (?:week|month|morning)|last (?:week|month|night|\d+ \w+)|aujourd['\u2019]hui|hier|cette (?:semaine|nuit)|ce (?:mois|matin)|l[ea] (?:semaine|mois) derni[e\u00e8]re?)$", b, re.I)
    b, date = (b[:when.start()], when.group(0)) if when else (b, "")
    return f"{b} {'et' if french else 'and'} {a} {'par' if french else 'by'} {t}{date}" if a and b else q


def of_the_first(q: str) -> str:
    """(0.20.0) "servers" of "the memory of the 5 busiest servers": one line for each of them. "": not said."""
    m = _OF_THE_FIRST.search(_plain(q))
    return m.group("a") or m.group("b") if m else ""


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
    said = next(x for x in m.groups() if x) if m else "0"
    return _WORDS_OF.get(said) or int(said)


_NO_DATA = set("which ones one who whom lesquels lesquelles lequel laquelle quels quelles qui ago before same last this now hour hours day days week weeks month months minute minutes yesterday today hier avant "
               "aujourd hui heure heures jour jours semaine semaines mois il y a an une un".split())


def ways_said(q: str) -> list[str]:
    """The calculations asked of one subject: ["average", "maximum"] of "average and maximum duration"."""
    plain = norm(q)
    if re.search(r"\b(?:how many|number of|count of|combien|nombre d)", plain) or (m := TWICE.search(plain)) is None:
        return []
    return list(dict.fromkeys(re.findall(rf"\b{_HOW}\b", m.group(0))))


def said_of(q: str) -> str:
    """What they are asked of: "duration" of "average and maximum duration of the runs"."""
    m = re.search(rf"\b{_HOW}\s*(?:,|/|&|\band\b|\bet\b)\s*(?:the\s+|la\s+|le\s+)?{_HOW}\s+(?:of (?:the )?|de (?:la |l')?|des |du )?(?!and\b)([a-z_]{{3,}})", norm(q))
    return m.group(1) if m else ""


# "the overall volume and status", "key metrics", "is it doing well": what an answer with any figure of the thing says (an AI client writes long questions)
GENERAL = {finder.stem(w) for w in """overall general global volume health healthy key metric metrics kpi kpis indicator indicators figure figures status state states performance issue issues problem problems trouble
well good fine ok okay doing going running situation activity summary overview detail details condition main important relevant other others any all current level levels information info data
sante etat probleme problemes souci soucis bien activite resume apercu principaux principales cle cles indicateur indicateurs chiffre chiffres ensemble globale globales""".split()}


def asked_as(field: str, said: list[str]) -> str:
    """The word that the question used for this field: "region" for XY_SALES_REGION, "" when it said none or its whole name."""
    tokens = finder.name_tokens(field)
    return next((singular(w.lower()) for w in said if len(tokens) > 1 and finder.stem(norm(w)) in tokens), "")


def unanswered(part: str, words: list[str], measures: list[tuple[tuple, asking.Card | None]], plan: Plan, held: set[str], agg: str | None) -> bool:
    """(0.19.0) This part of the question is in none of the figures: its words are not there, or the figure of these words is calculated another way
    ("average and maximum duration", and only the average came). A level shows its peak: no figure of its own is needed for it."""
    if no_figure(part) or not agg and not is_peak(part) and set(words) <= GENERAL:
        return False
    aggs = {m[2].get("agg") for m, _c in measures}
    level = any(c is None or c.kind == "metric" for _m, c in measures) or bool(aggs & {"usage", "resource"})
    lowest = plan.lowest or any(m[2].get("lowest") for m, _c in measures)
    if is_peak(part) or agg == "max":
        return not (level or "max" in aggs or plan.top or plan.by)
    if agg == "min":
        return not (level or "min" in aggs or lowest)
    if agg in ("p95", "median") and agg not in aggs or agg == "avg" and not (level or "avg" in aggs or plan.formulas):
        return True
    if lowest and _LOST.search(norm(part)):
        return False
    if words and all((n := re.fullmatch(r"(\d+)s?", w)) and any(n.group(1) in [str(v) for v in c[2]] for m, _c in measures for c in m[2].get("only") or []) for w in words):
        return False                                           # (0.22.0) ("how many 1s and 137s": EXIT_CODE = 1 is there)
    return not {x for w in words for x in finder.meaning(w)} & held      # (0.21.0) ("duree", and the figure is a duration)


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


_WHEN = (r"(?:right now|now|today|yesterday|aujourd['\u2019]hui|hier|maintenant|(?:this|the last|last|previous|the previous|cette|ce|la|les|le)\s+(?:\d+\s+)?"
         r"(?:minute|hour|day|week|month|quarter|year|heure|jour|semaine|mois|trimestre|ann[e\u00e9]e)s?(?:\s+(?:derni[e\u00e8]re?s?|pass[e\u00e9]e?s?))?)")
_DATED = re.compile(rf"^{_WHEN}(?:['\u2019]s)?[\s,:]+(?=\w)|[\s,(]+(?:(?:for|of|over|in|during|sur|pour|de|depuis|since)\s+)?{_WHEN}\)?$", re.I)


def _clean(name: str, keys: Iterable[str]) -> str:
    """The name that the LLM gives to a figure, without what is no name: the program's own mark of a source ("S1 errors") and the period, which the answer
    says beside it ("failed jobs this week", compared with last week)."""
    out = " ".join(re.sub(rf"\(?\b(?:{'|'.join(map(re.escape, keys)) or '-'})\b\)?:?", " ", name).split())
    out = spelled.whole(out)
    return _DATED.sub("", out).strip(" ,-") or out or name


def _same_words(a: str, b: str) -> bool:
    return bool(finder.words_of(a)) and set(finder.words_of(a)) == set(finder.words_of(b)) and set(re.findall(r"\d+", a)) == set(re.findall(r"\d+", b))


def _conditions(m: tuple) -> set[tuple]:
    return {(c[0], c[1], tuple(sorted(map(str, c[2])))) for c in [*(m[2].get("only") or []), *(m[2].get("part") or [])]}


def _narrower(a: tuple, b: tuple) -> tuple | None:
    """Of two figures with one name, calculated the same way from the same records, the one that has all the conditions of the other. None: each has its own."""
    if a[2].get("agg") != b[2].get("agg") or bool(a[2].get("part")) != bool(b[2].get("part")):
        return None
    x, y = _conditions(a), _conditions(b)
    return a if y <= x else b if x <= y else None


def _one_each(measures: list[tuple[tuple, asking.Card | None]], names: list[str]) -> tuple[list[tuple[tuple, asking.Card | None]], list[str]]:
    """Two figures that read the same thing, now that the source of each is settled, are one (the CPU too, that two Prometheus have); so are two of one name when one only has more conditions
    ("errors for RISK" beside "errors" of all the applications: the first one was asked)."""
    out: list[tuple[tuple, asking.Card | None]] = []
    kept: list[str] = []
    for (m, c), name in zip(measures, names):
        n = next((i for i, (x, _d) in enumerate(out) if x == m or x[2].get("resource") and list(x[1:]) == list(m[1:]) or int(x[0]) == int(m[0]) and list(x[1]) == list(m[1]) and _same_words(kept[i], name) and _narrower(x, m) is not None), None)
        if n is None:
            out.append((m, c))
            kept.append(name)
        elif out[n][0] != m and _narrower(out[n][0], m) is m:
            out[n] = (m, c)
    return out, kept


def _told_apart(names: list[str], measures: list[tuple[tuple, asking.Card | None]]) -> list[str]:
    """Two figures never share a name: "failed jobs (RISK)", "failed jobs (PNL)"."""
    out = list(names)
    for i, name in enumerate(names):
        same = [j for j, x in enumerate(names) if norm(x) == norm(name)]
        if len(same) > 1:
            every = set.intersection(*(_conditions(measures[j][0]) for j in same))
            own = [v for _f, op, some in sorted(_conditions(measures[i][0]) - every) if op != "!=" for v in some]
            agg = str(measures[i][0][2].get("agg") or "")
            if own or len({str(measures[j][0][2].get("agg")) for j in same}) > 1:
                out[i] = f"{name} ({'/'.join(own[:3]) or agg})"
    return out


_THEIRS = re.compile(r"\b(?:their|its|his|her|leurs?|ses|son|sa|these|those|ces|of them|of which|dont)\b")


_THINGS = r"(?:servers?|hosts?|nodes?|machines?|applications?|apps?|serveurs?|jobs? name)"
_WHO_HAS = re.compile(rf"^(?:the )?(?:top |worst )?{_THINGS} (?:with|avec|having) (?:the |le )?(?:most |plus (?:de |d['\u2019])|plus )?|^(?:top|most) (?=\w+ \w)|(?<=\w)(?<! by)(?<! per)(?<! par) {_THINGS}$", re.I)      # (0.21.0) "server with most failures", "top failed job server": the figure is the failures


FAMILY = 12                                                  # figures, when each is one field of a family


def by_family(figures: list[Any], split: list[str], some: list[asking.Card]) -> tuple[list[Any], int]:
    """(0.22.0) "Average duration of ORCHID by step", and the index has one field for each step: ORCHID_STEPS.load.duration, ORCHID_STEPS.price.duration... The fields are the split: one figure for
    each, and how many are left. The split was looked for in a field of its own, and a text of an error that has STEPS in its name was taken."""
    first = figures[0] if figures and all(isinstance(f, dict) for f in figures) else None
    card = next((c for c in some if c.key.lower() == str(first.get("source") or "").strip().lower()), None) if first else None
    if card is None or card.kind != "index" or len(split) != 1 or any((f.get("source"), f.get("calculate"), f.get("only") or []) != (first.get("source"), first.get("calculate"), first.get("only") or []) for f in figures):
        return figures, 0
    parts, words = str(first.get("field") or "").split("."), set(finder.name_tokens(split[0]))
    if len(parts) < 2 or card.fields.get(".".join(parts)) != "number" or not words:
        return figures, 0
    numbers = [f.split(".") for f, k in card.fields.items() if k == "number" and f.count(".") == len(parts) - 1]

    def those(at: int) -> list[list[str]]:
        return [x for x in numbers if all(a == b for n, (a, b) in enumerate(zip(x, parts)) if n != at)]
    at = next((n for n in range(len(parts)) if len(those(n)) > 1 and all(
        (finder.meaning(w) | {w}) & {t for i, x in enumerate(parts) if i != n for t in finder.name_tokens(x)} for w in words)), None)
    if at is None or any(".".join(parts) != str(f.get("field")) and str(f.get("field") or "").split(".") not in those(at) for f in figures) or at and len(those(0)) > 1 and not card.of_others:
        return figures, 0                                      # (the steps of several applications, and none was named: asked back)
    its = sorted(those(at), key=lambda x: (-card.full.get(".".join(x), 100), x[at]))
    name = str(first.get("name") or "") or said_by(parts[-1])
    return [{**first, "field": ".".join(x), "name": f"{name} ({said_by(re.sub(r'_[a-z]$', '', x[at]))})"} for x in its[:FAMILY]], len(its) - len(its[:FAMILY])


def of_its_name(f: dict[str, Any], q: str, chosen: asking.Card, some: list[asking.Card]) -> asking.Card | None:
    """(0.22.0) "Notices closed this week", and a local LLM takes the tickets, which have a state CLOSED: the one source that is called so, when it has a date for what happened. None: the choice stands."""
    if f.get("field") or str(f.get("calculate") or "count") != "count":
        return None
    words = finder.words_of(norm(q))

    def called(c: asking.Card, but: Iterable[str] = ()) -> bool:
        left = {finder.stem(w) for w in but}                   # ("the last report delivered": what happened to it is not its name, and "delivered" is said of the shipments)
        return bool({x for w in words if w not in left for x in finder.meaning(w)} & set(finder.name_tokens(c.name)))
    if called(chosen):
        return None
    its = [c for c in some if c.kind == "index" and (but := proof.two_events(q, c) or tuple(x for x in proof.its_date("", c, q, True)[:1] if x)) and called(c, but)]
    return its[0] if len(its) == 1 else None


def by_events(figures: list[Any], q: str, some: list[asking.Card]) -> list[Any]:
    """(0.22.0) "Notices opened or closed this week", as one figure: one for each of the two dates."""
    f = figures[0] if len(figures) == 1 and isinstance(figures[0], dict) else {}
    card = next((c for c in some if c.key.lower() == str(f.get("source") or "").strip().lower()), None)
    card = of_its_name(f, q, card, some) or card if card is not None else None
    if card is None or f.get("field") or str(f.get("calculate") or "count") != "count" or (two := proof.two_events(q, card)) is None:
        return figures
    its = [next(w for w in re.findall(r"[^\W\d_]+", q) if norm(w) == x) for x in two]
    noun = " ".join(w for w in re.findall(r"[^\W_]+", str(f.get("name") or "")) if norm(w) not in (*two, "and", "or", "et", "ou"))
    return [{**f, "name": f"{noun} {w}".strip()} for w in its]


def _checked(got: dict[str, Any], q: str, some: list[asking.Card], ready: dict[str, Known], split: list[str], defined: list[str], before: str = "", mend: list[tuple[str, str]] | None = None) -> tuple[Any, str]:
    """((measures, plan, not held) or None, what is wrong): the figures that are right are kept, whatever the others. `mend`: see light.asking.checked."""
    from supagent.light import kpis
    from supagent.light.entities import is_thing

    got = stated.as_typed(got, q)
    measures: list[tuple[tuple, asking.Card | None]] = []
    names, lost, wrong, place = [], [], [], {}
    by, every = str(got.get("by") or "").strip(), stated.of_everything(q)
    figures, left_ = by_family(got["figures"], split, some)
    got = {**got, "figures": by_events(figures, q, some)} if figures is got["figures"] and str(got.get("asks") or "") in ("", "figures", "what_exists") else got
    figures, q_split = got["figures"] if not left_ and len(figures) == 1 else figures, " ".join(split)
    if family := figures is not got["figures"]:
        got, by, split = {**got, "figures": figures, "by": ""}, "", []
    for n, f in enumerate(got["figures"][:FAMILY if family else MOST]):
        if not isinstance(f, dict):
            continue
        name, source = _clean(str(f.get("name") or ""), [*(c.key for c in some), *ready]), str(f.get("source") or "").strip()
        name = name if len(name) <= 60 else re.sub(r"\s*\([^()]*$", "", name[:60]).strip() or name[:60]      # (cut, and never in the middle of what is beside it)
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
                if end := _end_of_date(f, q, next((c for c in some if c.key == source), None)):
                    f = {**f, "calculate": "count", "field": ""}
                    if len(got["figures"]) == 1 and str(got.get("asks") or "") in ("", "figures"):
                        got["asks"] = end
                of_ = next((c for c in some if source.lower() in (c.key.lower(), c.name.lower())), None)
                if of_ is not None and (named_ := of_its_name(f, q, of_, some)) is not None:
                    f, of_, source = {**f, "source": named_.key}, named_, named_.key
                when_, date_ = proof.its_date(name, of_, q, len(got["figures"]) == 1) if of_ is not None and str(got.get("asks") or "") in ("", "figures", "what_exists") else ("", "")
                if date_:                                      # (0.22.0) ("closed this week": by the date when they were closed, and no state is asked)
                    f = {**f, "only": proof.without_state(f.get("only"), when_)}
                measure, card = _one({**f, "by": by}, q, some, split, defined, mend, before)
                if date_:
                    measure[2]["dated_by"] = date_
                if every and not any(kpis.is_state(c) for c in measure[2].get("only") or []):      # ("failed jobs", the LLM's name of what are all the jobs)
                    name = re.sub(r"\s+(?:by|per|par)$", "", " ".join(w for w in name.split() if not kpis.went_wrong(w))) or name
                measure = proof.settled(name, measure, card, stated.nameless(stated.without(q)) if every else q, defined) if name else measure
                measure = proof.instead_of(proof.timed(measure, card, q), card, q, before)
                lost_most(q, measure, next((n for n, i in card.idents.items() if i == measure[0]), card.name))
        except asking.Wrong as ex:
            wrong.append(f"{name or source}: {ex}")
            continue
        things = [c for c in measure[2].get("only") or [] if c[0].lower() != "mode"]
        if card is not None and card.kind == "metric" and not measure[2].get("part") and card.name not in q and (own := resources.formula_of(card.name)) is not None and (
                all(c[1] == "=" and is_thing(c[0]) for c in things) and "mode" not in [str(b).lower() for b in measure[1]]):
            from supagent.light.say import is_french           # (0.19.0) "servers down: 1" of `up`, that is 1 when it answers

            measure = resources.measure(measure[0], own[0], own[1], measure[1], False, is_french(q))
            measure[2]["only"] = things                        # (0.20.0) (of this server; "mode != idle" is in the formula)
            name = measure[2]["title"]
        if any(m == measure for m, _c in measures):              # the same figure twice, for two dates: once
            place[n] = next(i for i, (m, _c) in enumerate(measures) if m == measure)
            continue
        twice = next((i for i, (m, _c) in enumerate(measures) if name and int(m[0]) != int(measure[0]) and m[2].get("agg") == measure[2].get("agg") and _same_words(names[i], name)), None)
        if twice is not None:                                  # (0.19.0) "average duration" of the index and of a metric: one name, two values that contradict each other
            place[n] = twice
            continue
        place[n] = len(measures)
        measures.append((measure, card))
        names.append(name or (f"{f.get('calculate')} {said_by(str(f['field']))}" if f.get("field") else f"figure {n + 1}"))
    if not measures:
        return None, "; ".join(wrong)
    for k in ready.values():                                   # known without the LLM, and it said nothing of it: the question asks it all the same
        if len(measures) < MOST and not any(_alike(m, k.measure) for m, _c in measures):
            same = next((n for n, (m, _c) in enumerate(measures) if (int(m[0]) == int(k.measure[0]) or m[2].get("resource") and m[2].get("resource") == k.measure[2].get("resource")) and set(
                finder.words_of(names[n])) == set(finder.words_of(k.name))), None)
            if same is not None:                               # (chosen again by the LLM, another way: once, as it is known)
                measures[same] = (k.measure, None)
                continue
            if k.measure[2].get("resource") and (what_ := set(finder.words_of(k.name)) - _USED_UP) and any(c is not None and c.kind == "index" and m[2].get("agg") != "count" and what_ <= set(
                    finder.name_tokens(next((n for n, i in c.idents.items() if i == m[0]), ""))) for m, c in measures):
                continue                                       # (0.22.0) ("max memory used", read of MEMORY_USED_BYTES: not the memory of the servers beside it)
            measures.append((k.measure, None))
            names.append(k.name)
    if len(measures) > 1 and not family and not _THEIRS.search(_plain(q)):    # "the refund amount and the number of returns": the word of REFUND_EUR limits no returns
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
            said = rate_said(q)
            named = " ".join(str(c.get("name") or "").split())[:60] or text
            formulas.append((said if said and ("/" in named or not finder.words_of(named)) else named, text))
    split_by = next((m[1][0] for m, _c in measures if m[1]), "")
    if split_by:                                               # (a known figure has no split of its own when the question's "by" says the rank: "servers by failed jobs")
        measures = [((m[0], [split_by], m[2]) if c is None and not m[1] else m, c) for m, c in measures]
    if split_by:
        names = [re.sub(r"\s+(?:by|per|par|for each|pour chaque)\s+[\w ]+$", "", x, flags=re.I) or x for x in names]
        names = [_WHO_HAS.sub("", x).strip() or x for x in names]
    share = bool(split_by and OF_ALL.search(_plain(q)))
    if share and len(measures) == 2 and _of_same(measures[0][0], measures[1][0]):      # "their part of the failures": of all of them, no failure rate of each
        measures, names, formulas = measures[:1], names[:1], []
    formulas = formulas or ([] if share else implied(q, measures, names))
    levels(measures, formulas)
    plan = Plan(names, split_by, formulas, share=share)
    if left_:
        plan.notes.append(("more of them", dict(n=left_, what=q_split)))
    return (measures, plan, lost), "; ".join(wrong)


_WITH_THE_REST = re.compile(r"\b(?:all|every|everything|overall|total|totals|whole|others?|rest|compar\w*|versus|vs|against|than|average|share|part|percent\w*|ratio|rate|tous|toutes|tout|autres?|reste|contre|taux|moyenne)\b|%")


# how it goes is asked, in these words: what failed and what ended well are the answer
_HOW_IT_WENT = re.compile(r"\b(?:how (?:is|are|was|were|did|do|does|well)|did|does|ok|okay|fine|well|good|bad|weird|strange|odd|wrong|anything|something|issues?|problems?|troubles?|healthy|health|status|state|states|outcome|results?|"
                          r"finish\w*|succe\w*|normal|unusual|anomal\w*|break ?down|detail\w*|summary|overview|comment|bizarre|souci\w*|problemes?|statuts?|etats?|resultats?|resume|termine\w*|fini\w*|inhabituel\w*|anorma\w*|repartition)\b")


def _of_the_thing(got: tuple[Any, Plan, list[str]], q: str, split: list[str], named_: Iterable[str]) -> tuple[Any, Plan, list[str]]:
    """(0.21.0) "Jobs of SHOP by category": a second column counted the jobs of everybody. "The runs on srv-3": their failures, their successes and their kills beside them, or one line
    for each status. A figure of the same records without the thing that is named, and one limited to a state that nobody said, are not what is asked."""
    from supagent.light import kpis

    measures, plan, lost = got
    plain = norm(q)
    if plan.formulas or plan.asks or plan.share or len(plan.names) != len(measures) or _WITH_THE_REST.search(plain):
        return got
    said = {x for w in finder.words_of(q) + [finder.stem(w) for w in re.findall(r"[a-z0-9]+", plain)] for x in finder.meaning(w)}
    things = {v.lower() for v in named_}

    def limits(m: tuple) -> list[list[Any]]:
        return [c for c in [*(m[2].get("only") or []), *(m[2].get("part") or [])] if isinstance(c, (list, tuple)) and len(c) == 3]

    def key(m: tuple, less: Callable[[list[Any]], bool]) -> tuple:
        return int(m[0]), str(m[2].get("agg")), sorted(str([str(c[0]).lower(), c[1], sorted(str(v).lower() for v in c[2])]) for c in limits(m) if not less(c))

    def named(c: list[Any]) -> bool:
        return c[1] == "=" and any(str(v).lower() in things for v in c[2])

    def unsaid(c: list[Any]) -> bool:
        return kpis.is_state(c) and not any(str(v).lower() in things or said & {finder.stem(t) for t in finder.name_tokens(str(v))} for v in c[2])
    goes = bool(said & _SAYS_WHAT) or _HOW_IT_WENT.search(plain) is not None
    asked = {w for w in finder.words_of(q) if w not in {finder.stem(norm(t)) for v in things for t in re.findall(r"[^\W_]+", v)}}

    def tells(name: str) -> set[str]:
        own = set(finder.words_of(name)) | {finder.stem(t) for t in finder.text_tokens(name)}
        return asked & own or {w for w in asked if finder.meaning(w) & own}      # ("jobs and batch jobs": the word itself first, then what means the same)
    told_ = [tells(f"{n} {c.name}" if c is not None and things and any(named(x) for x in limits(m)) else n) for n, (m, c) in zip(plan.names, measures)]
    keep = list(range(len(measures)))
    for i, (m, _c) in enumerate(measures):
        its = any(named(c) for c in limits(m))
        others = [(j, o) for j, (o, _d) in enumerate(measures) if j != i and j in keep and str(o[2].get("agg")) == str(m[2].get("agg"))]
        if things and not its and any(any(named(c) for c in limits(o)) and (key(o, named) == key(m, named) or int(o[0]) != int(m[0]) and told_[i] <= told_[j]) for j, o in others):
            keep.remove(i)                                     # (of everybody)
        elif told_[i] and any(j < i and int(o[0]) != int(m[0]) and _c is not None and _c.kind == "index" and measures[j][1] is not None and measures[j][1].kind == "index" and measures[j][1].name != _c.name
                              and told_[i] == told_[j] and m[2].get("agg") == "count" for j, o in others) and not {w for w in asked for t in finder.name_tokens(_c.name) if t in finder.meaning(w)} - told_[i]:
            keep.remove(i)                                     # (the same thing, counted in another source: one of them is the answer, and the other one is a click away)
        elif any(unsaid(c) for c in limits(m)) and not goes and any(j != i and not any(unsaid(c) for c in limits(o)) and key(o, unsaid) == key(m, unsaid) for j, (o, _d) in enumerate(measures)):
            keep.remove(i)                                     # (of a state that nobody asked)
    if not keep:
        return got
    measures, plan.names = [measures[i] for i in keep], [plan.names[i] for i in keep]
    if plan.by and not split and not goes and kpis.is_status(plan.by) and not _SPLIT.search(plain):
        measures, plan.by = [((m[0], [], m[2]), c) for m, c in measures], ""
    have = [set(finder.words_of(n)) for n in plan.names]
    return measures, plan, [x for x in lost if set(finder.words_of(x)) not in have]


def one_for_each(measures: list[Any], plan: Plan, names: list[str]) -> tuple[list[Any], list[set[str]]]:
    """(0.21.0) "Runs and cpu of srv-1 and srv-2", and the LLM made "runs srv-1" and "runs srv-2": the same figure of two names is one figure, and has a line for each. The figures, and the
    names that each one is limited to. A difference of them keeps them apart, and so does "is srv-1 slower than srv-2?": nothing there needs a line for each."""
    def its(c: Any) -> set[str]:
        return {n for n in names for v in c[2] if c[1] == "=" and (hosts.same(str(v), n) or norm(str(v)) == norm(n))}

    def limits(m: Any) -> list[Any]:
        return [*(m[2].get("only") or []), *(m[2].get("part") or [])]

    whose = [set().union(*(its(c) for c in limits(m))) for m in measures]
    alike = [repr((int(m[0]), list(m[1] or []), sorted((k, repr(v)) for k, v in m[2].items() if k not in ("only", "part", "called")), sorted(repr(c) for c in limits(m) if not its(c)))) for m in measures]
    first = {a: i for i, a in reversed(list(enumerate(alike)))}
    if plan.formulas or all(whose) or len(plan.names) != len(measures) or not any(first[a] != i and whose[i] and whose[first[a]] for i, a in enumerate(alike)):
        return measures, whose
    keep = [i for i, a in enumerate(alike) if first[a] == i or not whose[i]]
    said = re.compile(r"\s*(?:\b(?:of|on|for|de|du|sur)\s+)?(?<![\w-])(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?![\w-])", re.I)
    together = {i: set().union(*(whose[j] for j, a in enumerate(alike) if first[a] == i)) for i in keep}
    plan.names = [said.sub("", plan.names[i]).strip(" ()") or plan.names[i] if len(together[i]) > len(whose[i]) else plan.names[i] for i in keep]
    return [measures[i] for i in keep], [together[i] for i in keep]


def _once_each(got: tuple[Any, Plan, list[str]], words: list[str]) -> tuple[Any, Plan, list[str]]:
    """(0.21.0) "Runs and cpu of srv-3": the CPU usage is known, and the LLM read "cpu busy cores" in another metric beside it. One word of the question, one figure: the known one."""
    measures, plan, lost = got
    ready = {w for m, c in measures if c is None and isinstance(m[2], dict) and m[2].get("resource") for w in resources.RESOURCES[m[2]["resource"]].words}
    if not ready or plan.formulas or plan.asks or len(plan.names) != len(measures):
        return got
    asked_ = [{w for w in words if any(w in finder.meaning(x) for x in finder.words_of(n))} for n in plan.names]
    keep = [i for i, (_m, c) in enumerate(measures) if c is None or c.kind != "metric" or not asked_[i] or not asked_[i] <= ready]
    plan.names = [plan.names[i] for i in keep]
    return [measures[i] for i in keep], plan, lost


def split_not_held(q: str, split: list[str], measures: list[tuple[tuple, asking.Card | None]], plan: Plan, french: bool) -> tuple[str, dict[str, Any]] | None:
    """(0.22.0) The note of a split that is asked and that the source does not have. Seen: "deals by host", and deals have no host: the LLM split them by desk, or the total came, and not a word about the host."""
    from supagent.light.entities import family_of

    if len(split) != 1 or plan.asks or not measures or any(c is None or m[2].get("resource") or m[2].get("kpi") or m[2].get("among") for m, c in measures):
        return None
    what, asked, kind = split[0], finder.meaning(finder.stem(norm(split[0]))), family_of(split[0])
    written = {str(b) for m, _c in measures for b in m[1] or []}
    if not asked or any(b[:1] in "@+" for b in written):
        return None
    for _m, c in measures:                                     # (a field of any type that bears the word, or that somebody explained with it: "by error", and there are ERROR_CODE and ERROR_CATEGORY)
        if asking.held(what, c) or any(asked & {*finder.name_tokens(f), *finder.text_tokens(c.notes.get(f, ""))} or kind is not None and kind == family_of(f) for f in c.fields):
            return None
    used = [b for b in sorted(written) if any(b in c.fields for _m, c in measures)]
    words = {x for w in finder.words_of(norm(q)) for x in finder.meaning(w)}
    if len(what) < 2 or any(words & set(finder.name_tokens(b)) for b in used):      # ("the best trader by P&L": the traders are named, and what follows "by" is what ranks them)
        return None
    card = measures[0][1]
    if used:
        return "other split", dict(what=what, name=card.name, field=said_by(used[0], french).lower())
    can = [said_by(f, french).lower() for f, some in card.values.items() if 1 < len(some) <= 12 and f not in card.keys and f not in card.of_others and card.fields.get(f) == "word"][:4]
    return "no split", dict(what=what, name=card.name, fields=told("can split", french, fields=", ".join(can)) if can else "")


def only_asked(got: tuple[Any, Plan, list[str]], q: str, words: list[str], split: list[str], things: Iterable[str] = ()) -> tuple[Any, Plan, list[str]]:
    """(0.19.0) "Orders by country": the orders. Seen: their returns and shipments beside them, and "not answered: tickets", because the sources were near. When one figure is all that the question
    names, one that shares no word with it was not asked. "How is the pricing going?", "the failure rate", "are they linked to the grid?": nothing is taken out."""
    measures, plan, lost = got = _once_each(_of_the_thing(got, q, split, things), words)
    own = {w for w in words if w not in {finder.stem(t) for s in split for t in finder.text_tokens(s)}}
    said = [set(finder.words_of(n)) for n in plan.names]
    if plan.formulas or plan.asks or len(said) != len(measures) or len(said) + len(lost) < 2 or own not in said or FOLLOWS.search(norm(q)) or RESULT.search(norm(q)):
        return got

    def asked_(some: set[str]) -> bool:
        return any(finder.meaning(w) & own for w in some)
    keep = [i for i, s in enumerate(said) if asked_(s)]
    plan.names = [plan.names[i] for i in keep]
    return [measures[i] for i in keep], plan, [x for x in lost if asked_(set(finder.words_of(x)))]


OF_ALL = re.compile(r"\b(?:their|its|leurs?) (?:own )?(?:part|share|percentage|percent|proportion|pourcentage)\b|\b(?:part|share|percentage|proportion) of the (?:total|whole)\b|% of the total\b|\b(?:part|pourcentage|proportion) du total\b")


def _of_same(a: tuple, b: tuple) -> bool:
    """Two counts of the same records, one of them limited more: 90 failed of 1,000."""
    return int(a[0]) == int(b[0]) and a[2].get("agg") == b[2].get("agg")


def _one(form: dict[str, Any], q: str, some: list[asking.Card], split: list[str], defined: list[str], mend: list[tuple[str, str]] | None = None, before: str = "") -> tuple[tuple, asking.Card]:
    """One figure, as measures.py reads it. A source without the split gives its total; a condition on a thing that nobody named is left out."""
    try:
        got = asking.checked(form, some, split, q, mend)
    except asking.Wrong as ex:
        if "(in by)" not in str(ex) and "by needs a word field" not in str(ex):
            raise
        got = asking.checked({**form, "by": ""}, some, (), "", mend)
        if (near := akin(str(form.get("by") or ""), got["card"])):
            got["measure"][1] = [near]
    if (alive := asking.goes_on(got, some, q)) is not None and str(form.get("source") or "") != alive.key:
        log.info("supagent: %s has ended, %s has the same fields and goes on", got["card"].name, alive.name)
        return _one({**form, "source": alive.key}, q, some, split, defined, mend, before)
    card = got["card"]
    got["measure"][2]["only"] = [c for c in got["measure"][2]["only"] if (not invented(c, q, defined) or _of_the_last(c, card, before)) and not (      # (every value there is: no condition)
        c[1] == "=" and len(c[2]) > 1 and card.whole.get(c[0]) and {v.lower() for v in card.values.get(c[0]) or []} <= {v.lower() for v in c[2]})]
    return tuple(got["measure"]), got["card"]


def _of_the_last(c: list[Any], card: asking.Card, before: str) -> bool:
    """(0.22.0) The answer before was limited to this (an application), of the same source, and the LLM repeats it for a question that goes on: it is no invention. Left out, every application was counted without a word."""
    last = re.search(rf"^the last answer read: {re.escape(card.name)},.*?\bonly (.*)$", before, re.M)
    return last is not None and c[1] == "=" and any(f"{c[0]}={v}".lower() in last.group(1).lower() for v in c[2])


def akin(name: str, card: asking.Card) -> str:
    """The field of this source that names the same things as this one: "application" is `app` here (light.entities: the families of names)."""
    from supagent.light.entities import family_of

    family = family_of(name) if name else None
    return next((f for f, kind in card.fields.items() if kind == "word" and family is not None and family_of(f) == family and f.lower() != "job"), "")


_SAYS_WHAT = {finder.stem(w) for w in "status state result outcome etat statut resultat severity priority level error reason cause category type kind class code message flag phase step".split()}


def is_name(c: list[Any]) -> bool:
    """These values are names (DAILY_SALES_REPORT, batch-07), not words that say what a record is (IN_PROGRESS, OUT_OF_MEMORY)."""
    return not _SAYS_WHAT & set(finder.name_tokens(c[0])) and all(len(re.findall(r"[A-Za-z0-9]+", str(v))) > 1 and re.search(r"[_\d-]", str(v)) for v in c[2])


_NTH = re.compile(r"\b(?:second|third|fourth|fifth|last|other|next|previous|\d(?:nd|rd|th)|deuxieme|troisieme|quatrieme|dernier\w*|autres?|suivant\w*|precedent\w*) (?:ones?|\w+)\b|\ble (?:deuxieme|dernier|second|troisieme)\b")


_OF_BEFORE = re.compile(r"\b(?:it|its|they|them|their|that one|those|these|il|elle|ils|elles|ca|cela|leurs?)\b")


def _is_about(line: str, said: set[str]) -> bool:
    """(0.20.0) The question is about what this line of the team explains: "the paint grid servers: srv-1, srv-2" gives its names to a question on the paint grid, not to one on the jobs of a region."""
    from supagent.light.entities import is_thing

    head = re.match(r"\W*(?:note:\s*)?(?:said in this chat, it comes before the others:\s*)?([^:=]{2,80})[:=]", norm(line))
    about = set(finder.words_of(head.group(1) if head else norm(line)))
    of_its_own = {w for w in about if not is_thing(w) and w not in {finder.stem(k) for k in _KIND_WORDS} and w not in finder.ASKING}
    return bool((of_its_own or about) & {finder.stem(w) for w in said})


def invented(c: list[Any], q: str, defined: list[str] = ()) -> bool:
    """A condition on a thing (an application, a server), or on a name (DAILY_SALES_REPORT), which is neither in the question nor in what the team defined: seen, "who receives
    it?" was answered for a report that nobody had named."""
    from supagent.light import kpis
    from supagent.light.entities import is_thing

    if c[1] == "=" and kpis.is_state(c) and stated.of_everything(q) and not any(s.name.lower() == c[0].lower() for s in stated.conditions(q)):      # (0.20.1) (nothing says a state, but the name of a field)
        return not any(proof.written(v, norm(line)) and _is_about(line, set(re.findall(r"[a-z]{2,}", norm(stated.nameless(stated.without(q)))))) for line in defined for v in c[2])
    if c[1] not in ("=", "!=") or not is_thing(c[0]) and (not is_name(c) or _NTH.search(norm(q))):      # ("the second one": of the list before)
        return False
    text = norm(q)
    said, numbers = set(re.findall(r"[a-z]{2,}", text)), {x.lstrip("0") for x in re.findall(r"\d+", text)}
    if any(proof.written(v, norm(line)) and (c[1] == "!=" or _OF_BEFORE.search(text) or _is_about(line, said)) for line in defined for v in c[2]):      # (what a rule leaves out is left out of every question)
        return False
    kind = {finder.stem(t) for t in finder.name_tokens(c[0])}

    def told_(v: Any) -> bool:
        tokens, which = re.findall(r"[a-z]{2,}", norm(str(v))), re.findall(r"\d+", norm(str(v)))
        if which and which[-1].lstrip("0") not in numbers:     # ("is that pool full?" says no POOL_00, "only emea" no srv-emea-029)
            return False
        return bool(which and not tokens) or any((t in said or any(len(t) > 3 and len(w) > 3 and w[:4] == t[:4] for w in said)) and (which or finder.stem(t) not in kind) for t in tokens)

    return not any(told_(v) for v in c[2])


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
        said = rate_said(q)                                    # ("the failure rate": as it is asked, no "failed runs / total runs")
        a, b = (1, 0) if re.search(r"\b(?:max\w*|limit\w*|capac\w*|total|quota\w*|plafond|all|every|tou[st]\w*)\b", norm(names[0])) or first < second else (0, 1)
        return [(said or f"{names[a]} / {names[b]}", f"100 * {chr(65 + a)} / {chr(65 + b)}")]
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
def whose_part(measure: tuple[int, list[str], Any], by: str) -> tuple[str, str]:
    """("of these", "2") after "only NORTH and SOUTH", ("without", "EAST") after "remove EAST": the parts are of what was read, and their name says so. Else ("of all", "")."""
    how = measure[2] if isinstance(measure[2], dict) else {}
    of = lambda signs: list(dict.fromkeys(str(v) for c in how.get("only") or [] if c[1] in signs and str(c[0]).lower() == by.lower() for v in c[2]))  # noqa: E731
    some, gone = of(("=",)) or list((how.get("among") or {}).get(by) or []), of(("!=",))
    return ("of these", str(len(some))) if some else ("without", ", ".join(gone) if len(gone) < 4 else f"{', '.join(gone[:3])}...") if gone else ("of all", "")


def read(username: str, measures: list[tuple[int, list[str], Any]], plan: Plan, shared: Shared, seconds: float) -> list[Reading]:
    """Every figure over the period, then over the second date (in the same order, marked with its name)."""
    from supagent.light import say
    from supagent.light.entities import bare
    from supagent.light.measures import TIMES, form_of, read_each

    timed, until = plan.by in TIMES, time.monotonic() + seconds
    plan.whose = whose_part(measures[0], plan.by) if plan.share and plan.by and measures else ("of all", "")
    jobs = []
    for ident, by, how in measures:
        since = how.get("open_since") if isinstance(how, dict) else None      # (0.19.1) those that are open now, beside a figure of the period (LightAgent._open_beside)
        how = {k: v for k, v in form_of(how).items() if k != "open_since"} | {"all": True, **({} if by or timed else {"whole": True})}
        own = Shared(Window(dt.datetime.fromisoformat(since), shared.now, ""), shared.now, where=shared.where, exact=True) if since else shared
        jobs.append((ident, [plan.by] if timed else list(by or []), how, own, not since and plan.other is None and not timed and (shared.window.minutes <= 2 * 1440 or not how.get("resource"))))
    then = Shared(plan.other, shared.now, where=shared.where, exact=True) if plan.other is not None else None
    got = read_each(username, jobs + ([(i, by, how, then, False) for i, by, how, _s, _u in jobs] if then is not None else []), seconds)
    first, second = got[:len(jobs)], got[len(jobs):]
    whole = next((r.whole for r in first if r.whole is not None), None)
    if whole is not None and len(first) > 1 and (rest := [n for n, r in enumerate(first) if r.whole is None and r.state != "unknown" and jobs[n][3] is shared]) and (left := until - time.monotonic()) > 2:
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
        r.called = name + (f", {say.text(f'most_{r.most}', plan.french)}" if r.most else "")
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
    odd: dict[str, str] = field(default_factory=dict)      # an unusual value -> how far it is from its usual, as it is said
    computed: bool = False
    until: str = ""                                                  # over time: its last record; after it nothing is known, which is no 0
    lines: dict[str, Any] = field(default_factory=dict)              # (0.21.0) each one as it was read, with what is usual for it: for a program
    names: set[str] | None = None                                    # (0.19.0) every name its source has, when all are known: another one is not counted there, which is no 0 either

    def value(self, key: str, then: bool = False) -> float | None:
        some = self.then if then else self.now
        got = (some or {}).get(key)
        if got is None and (self.until and not then and key > self.until or self.names is not None and key not in self.names):
            return None
        return 0.0 if got is None and self.adds and some is not None else got


def side_by_side(readings: list[Reading], plan: Plan) -> tuple[list[Column], dict[str, str], list[Reading]]:
    """(the columns, {key: the name shown}, the figures that have no such split: a total beside the table)."""
    from supagent.light import resources
    from supagent.light.entities import bare, short_names
    from supagent.light.measures import TIMES, _starts, moment
    from supagent.light.reading import ODD

    n = len(plan.names)
    first, second = readings[:n], readings[n:]
    shown: dict[str, str] = {}
    alone = [r for r in first if plan.by and plan.by not in TIMES and (set(r.every) <= {"", "total", "all"} or r.unsplit) and r.every]
    out: list[Column] = []
    delta = None
    short = short_names({bare(k) for r in readings for k in r.every}) if plan.by and plan.by not in TIMES else {}      # (a server nobody learned yet)

    def _key(k: str) -> str:
        if plan.by in TIMES:                                   # ("14:00" is an hour, no port)
            return k
        return short.get(bare(k), bare(k))
    worst: list[str] = []
    for i, r in enumerate(readings if not plan.by else ()):
        worst.append("")
        if len(r.every) > 1:                                   # (never the first of its lines as if it were all of them)
            if not r.adds and str(r.unit or "").startswith("percent"):      # the disks of a server: the one that is nearest to its end, by its name
                least = bool(resources.free_words() & set(finder.text_tokens(f"{r.called} {r.title}")))
                name = worst[i - n] if i >= n and worst[i - n] in r.every else (min if least else max)(r.every, key=lambda k: r.every[k])      # (the same one on the second date)
                worst[i], r.called = name, f"{r.called or (plan.names[i] if i < n else r.title)} ({name}, {told('worst of', plan.french, n=len(r.every))})"
                r.every, r.lines = {"": r.every[name]}, [x for x in r.lines if x.name == name]
            else:
                r.every = {"": sum(r.every.values()) / (1 if r.adds else len(r.every))}
    for i, r in enumerate(first):
        keys = {(_key(k) if plan.by else ""): (k, v) for k, v in reversed(list(r.every.items()))}
        if plan.by and r not in alone:
            for k, (name, _v) in reversed(list(keys.items())):
                shown.setdefault(k, name)
        odd = {(_key(x.name) if plan.by else ""): how_far(x.value, x.usual, r.unit) for x in r.lines if x.verdict in ODD or x.color}
        c = Column(r.called or plan.names[i], r.unit, r.adds, {k: v for k, (_n, v) in keys.items()}, None, odd, until=r.until or "" if plan.by in TIMES else "",
                   names={_key(v) for v in plan.held[i]} | set(keys) if i < len(plan.held) and plan.held[i] and r not in alone else None)
        c.lines = {(_key(x.name) if plan.by else ""): x for x in r.lines}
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
        if plan.begins is not None:                            # (nor a 0 for a day before the first record: an index is often kept a few days)
            began = dt.datetime.combine(plan.begins, dt.time())
            before = [k for k in every if k not in shown and k < min(shown) and _next(k, TIMES[plan.by]) <= began]
            plan.begins, every = plan.begins if before else None, [k for k in every if k not in before]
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
        kept.append(Column(told(f"part {plan.whose[0]}", plan.french, of=out[0].name, names=plan.whose[1]), "percent", False, {k: 100 * (out[0].value(k) or 0.0) / whole for k in shown},
                           {k: 100 * (out[0].value(k, True) or 0.0) / then for k in shown} if second and then else {} if second else None, computed=True))
    return kept, shown, alone


FOLLOWS = re.compile(r"\b(?:follow(?:s|ed)?|correlat\w*|correl\w*|suit|suivent|suivi|(?:links?|relation(?:ship)?|connection|liens?) (?:between|entre)|(?:related|linked|lie(?:e?s)?) (?:to|with|a|au|aux|avec))\b")
_SAY = {
    "not of it": ("**Not about {name}**: no field of {name} says it, {used} was read instead.", "**Pas sur {name}** : aucun champ de {name} ne le dit, {used} a \u00e9t\u00e9 lu \u00e0 la place."),
    "more of them": ("{n} more have such a field ({what}): name one to see it.", "{n} autres ont un tel champ ({what}) : nommez-en un pour le voir."),
    "one of many": ("**Of {name} only**: {n} other metrics end with {end}, each with its own first word. Say which one you mean.",
                    "**De {name} seulement** : {n} autres m\u00e9triques finissent par {end}, chacune avec son premier mot. Dites laquelle vous voulez."),
    "none in both": ("**No name is in both**: the sources of \u201c{a}\u201d and \u201c{b}\u201d write other names here, so the lines cannot be compared.",
                     "**Aucun nom n\u2019est dans les deux** : les sources de \u00ab {a} \u00bb et de \u00ab {b} \u00bb \u00e9crivent d\u2019autres noms ici, les lignes ne se comparent donc pas."),
    "not there": ("\u2013: that source has nothing of this name; it is no 0.", "\u2013 : cette source n\u2019a rien de ce nom ; ce n\u2019est pas un 0."),
    "begins": ("The first record is of {day}: nothing is known of the days before.", "Le premier enregistrement est du {day} : on ne sait rien des jours d\u2019avant."),
    "goes up": ("**{name}: up**. {b} {each} over the last 7 days, {a} over the 7 days before{by}.", "**{name} : en hausse**. {b} {each} sur les 7 derniers jours, {a} sur les 7 jours d\u2019avant{by}."),
    "goes down": ("**{name}: down**. {b} {each} over the last 7 days, {a} over the 7 days before{by}.", "**{name} : en baisse**. {b} {each} sur les 7 derniers jours, {a} sur les 7 jours d\u2019avant{by}."),
    "goes same": ("**{name}: stable**. {b} {each} over the last 7 days, {a} over the 7 days before{by}.", "**{name} : stable**. {b} {each} sur les 7 derniers jours, {a} sur les 7 jours d\u2019avant{by}."),
    "a day": ("a day", "par jour"), "on average": ("on average", "en moyenne"),
    "no trend": ("Not enough days here to say whether it goes up or down.", "Pas assez de jours ici pour dire si \u00e7a monte ou baisse."),
    "one split at a time": ("One split at a time: *by {other}* gives the other one.", "Une r\u00e9partition \u00e0 la fois : *par {other}* donne l\u2019autre."),
    "no time": ("**Not a time**: nothing read here says how long; this is {name}, the nearest.", "**Pas une dur\u00e9e** : rien de ce qui est lu ici ne dit combien de temps ; voici {name}, le plus proche."),
    "not calculated": ("**\u201c{what}\u201d was not calculated**: this is {how}.", "**\u00ab {what} \u00bb n\u2019est pas calcul\u00e9** : voici {how}."),
    "how count": ("the number over the whole period", "le nombre sur toute la p\u00e9riode"), "how sum": ("the total of the whole period", "le total de toute la p\u00e9riode"),
    "how each": ("the figure of each one", "le chiffre de chacun"),
    "read state": ("**{what}** was read as {how}: nothing here has this word.", "**{what}** a \u00e9t\u00e9 lu comme {how} : rien ici n'a ce mot."),
    "read as": ("**{what}**: nothing here has this name; read as **{name}**.", "**{what}** : rien ici ne porte ce nom ; lu comme **{name}**."),
    "other split": ("**By {what}**: {name} has no field for it, so it is split by **{field}**.", "**Par {what}** : {name} n\u2019a pas de champ pour cela, c\u2019est donc d\u00e9coup\u00e9 par **{field}**."),
    "no split": ("**By {what}**: {name} has no field for it, so this is the total.{fields}", "**Par {what}** : {name} n\u2019a pas de champ pour cela, c\u2019est donc le total.{fields}"),
    "can split": (" It can be split by {fields}.", " Le d\u00e9coupage est possible par {fields}."),
    "not these": ("**Not the {what}**: what follows is read in {used}, not in {name}.", "**Pas les {what}** : ce qui suit est lu dans {used}, pas dans {name}."),
    "nearest": ("**{what}**: no field of {name} says it; {field} was read, the nearest.", "**{what}** : aucun champ de {name} ne le dit ; {field} a \u00e9t\u00e9 lu, le plus proche."),
    "left out": ("**Without \u201c{what}\u201d**, which could not be applied: {why}.", "**Sans \u00ab {what} \u00bb**, qui n\u2019a pas pu \u00eatre appliqu\u00e9 : {why}."),
    "no name": ("{name} has no field that names the {things}: shown by {by}.", "{name} n\u2019a pas de champ qui nomme les {things} : pr\u00e9sent\u00e9 par {by}."),
    "part of all": ("part of all {of}", "part du total, {of}"),
    "part of these": ("part of the {of} of these {names}", "part du total de ces {names}, {of}"), "part without": ("part of all {of} without {names}", "part du total sans {names}, {of}"),
    "not compared": ("**Not compared with {when}**: the figures of both dates could not be put side by side. Ask again in a moment.", "**Pas compar\u00e9 \u00e0 {when}** : les chiffres des deux dates n\u2019ont pas pu \u00eatre mis c\u00f4te \u00e0 c\u00f4te. Reposez la question dans un moment."),
    "no hours": ("The dates of this source have no hours: one line per day.", "Les dates de cette source n\u2019ont pas d\u2019heures : une ligne par jour."),
    "moved most": ("**{name}** has the biggest {way} of {of}: **{by}**, from {then} ({other}) to {now}.", "**{name}** a la plus forte {way} de {of} : **{by}**, de {then} ({other}) \u00e0 {now}."),
    "in part": ("In proportion, **{name}**: {by}.", "En proportion, **{name}** : {by}."), "rise": ("increase", "hausse"), "fall": ("decrease", "baisse"),
    "no then": ("**Nothing to compare with**: no data for {what}, {when}.", "**Rien à quoi comparer** : aucune donnée pour {what}, {when}."),
    "one split": ("One line per {by}, without a column for each {what}: name up to {n} of them to have one.", "Une ligne par {by}, sans colonne pour chaque {what} : nommez-en jusqu’à {n} pour l’avoir."),
    "extremes all": ("{name}: **{all}** in all; highest **{high}** ({a}), lowest **{low}** ({b}).", "{name} : **{all}** en tout ; au plus haut **{high}** ({a}), au plus bas **{low}** ({b})."),
    "extremes": ("{name}: highest **{high}** ({a}), lowest **{low}** ({b}).", "{name} : au plus haut **{high}** ({a}), au plus bas **{low}** ({b})."), "until": ("until", "jusqu\u2019\u00e0"),
    "together": ("**Yes, they move together**: when {a} rises, {b} does too ({r} on a scale of 0 to 1, over {n} points). It does not say that one causes the other.", "**Oui, ils \u00e9voluent ensemble** : quand {a} monte, {b} aussi ({r} sur une \u00e9chelle de 0 \u00e0 1, sur {n} points). Cela ne dit pas que l\u2019un cause l\u2019autre."),
    "against": ("**Yes, they move in opposite ways**: when {a} rises, {b} falls ({r} on a scale of 0 to 1, over {n} points). It does not say that one causes the other.", "**Oui, en sens contraire** : quand {a} monte, {b} baisse ({r} sur une \u00e9chelle de 0 \u00e0 1, sur {n} points). Cela ne dit pas que l\u2019un cause l\u2019autre."),
    "a little": ("**Only a little**: {a} and {b} move together some of the time ({r} on a scale of 0 to 1, over {n} points).", "**Un peu seulement** : {a} et {b} \u00e9voluent parfois ensemble ({r} sur une \u00e9chelle de 0 \u00e0 1, sur {n} points)."),
    "apart": ("**No, nothing shows it**: {a} and {b} do not move together ({r} on a scale of 0 to 1, over {n} points).", "**Non, rien ne le montre** : {a} et {b} n\u2019\u00e9voluent pas ensemble ({r} sur une \u00e9chelle de 0 \u00e0 1, sur {n} points)."),
    "follow": ("There are too few points to say whether one follows the other.", "Il y a trop peu de points pour dire si l\u2019un suit l\u2019autre."),
    "each day": ("{name}: **{v}** per {unit} on average.", "{name} : **{v}** par {unit} en moyenne."),
    "empty": ("(empty)", "(vide)"), "in all": ("In all", "Au total"), "change": ("change", "\u00e9cart"), "day": ("day", "jour"), "hour": ("hour", "heure"),
    "week": ("week", "semaine"), "points": ("pts", "pts"), "of": ("for", "pour"), "biggest": ("Biggest change", "Plus grand \u00e9cart"), "new": ("new", "nouveau"), "none": ("no data", "pas de donn\u00e9es"),
    "before": ("The {n} before are in the details.", "Les {n} pr\u00e9c\u00e9dentes sont dans les d\u00e9tails."),
    "more": ("{n} more in the details.", "{n} de plus dans les d\u00e9tails."),
    "lost": ("**Not answered: {what}**. I found nothing that says it: ask for it alone, or name its source.", "**Sans r\u00e9ponse : {what}**. Je n\u2019ai rien trouv\u00e9 qui le dise : demandez-le seul, ou nommez sa source."),
    "short": ("**Not compared**: the first record is of {day}, so {when} is not whole.", "**Pas de comparaison** : le premier enregistrement est du {day}, {when} n\u2019est donc pas enti\u00e8re."),
    "short of": ("**Not compared**: the data do not go back to the beginning of {when}.", "**Pas de comparaison** : les donn\u00e9es ne remontent pas au d\u00e9but de la p\u00e9riode ({when})."),
    "uneven": ("The two periods do not have the same length: their totals are not compared in %.", "Les deux p\u00e9riodes n\u2019ont pas la m\u00eame longueur : leurs totaux ne sont pas compar\u00e9s en %."),
    "worst of": ("the worst of {n}", "le pire des {n}"),
    "cut": ("There are more than {n} names: only the first {n} were put side by side.", "Il y a plus de {n} noms : seuls les {n} premiers ont \u00e9t\u00e9 mis c\u00f4te \u00e0 c\u00f4te."),
    "alone": ("**{name}**, for all together (nothing in it says which {by}): **{v}**.", "**{name}**, tous confondus (rien n\u2019y dit quel {by}) : **{v}**."),
    "yes": ("**Yes.**", "**Oui.**"), "no": ("**No.**", "**Non.**"),
    "more of two": ("**{a}** is the higher one: **{v}**, against {u} for {b}", "**{a}** est au-dessus : **{v}**, contre {u} pour {b}"), "as much": ("**The same**: {v} for {a} and for {b}.", "**Pareil** : {v} pour {a} et pour {b}."),
    "same": ("no change", "stable"), "unusual": ("**Unusual**: {what}.", "**Inhabituel** : {what}."), "compared": ("compared with", "compar\u00e9 \u00e0"), "usual_mark": ("in bold, against the usual", "en gras, par rapport \u00e0 l\u2019habitude")}


_WHY_LEFT = ((re.compile(r"(?P<name>\S+) has no (?:field|label) (?P<field>\S+).*", re.S), ("{name} has no field {field}", "{name} n\u2019a pas de champ {field}")),
             (re.compile(r"(?P<field>\S+) has no value (?:like )?(?P<value>.+?); it has (?P<some>.*)", re.S), ("{field} has no value {value}, it has {some}", "{field} n\u2019a pas la valeur {value}, il a {some}")))


def why_left(why: str, french: bool) -> str:
    """(0.22.0) Why a condition was left out, for a person: what is told to the LLM ("(in only)", all the fields of the source, in English) is not for them."""
    for rx, said in _WHY_LEFT:
        if m := rx.fullmatch(why.strip()):
            got = {k: v.strip() for k, v in m.groupdict().items()}
            if "some" in got:
                got["some"] = ", ".join(got["some"].split(", ")[:6])
            return said[int(french)].format(**got)
    return "cette condition n\u2019existe pas dans ces donn\u00e9es" if french else why


def told(key: str, french: bool, **kw: Any) -> str:
    if key == "left out":
        kw = {**kw, "why": why_left(str(kw.get("why") or ""), french)}
    return _SAY[key][int(french)].format(**kw)


def change(now: float | None, then: float | None, unit: str | None, french: bool, even: bool = True) -> str:
    """"+36%"; for a part in %, in points. "": it cannot be said."""
    if now is None or then is None or not even:
        return ""
    out = told("new", french) if now and not then and str(unit or "").lower() not in FULL else how_far(now, then, unit)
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
            even, read = not plan.short and (plan.even or not c.adds), c.lines.get(k)
            its = {"usual": read.usual, "change_percent": read.change, "unusual": say._odd(read)} if read is not None and read.usual is not None and read.value == now else {}      # pylint: disable=protected-access
            out.append({**its, "of": c.name, "name": (k if plan.by in TIMES else shown.get(k, "")) or c.name, "value": now, "unit": c.unit, "shown": say.fig(now, c.unit, False) if now is not None else None, "period": w.label,
                        **({"compared_with": plan.other.label, "value_then": then} if plan.other is not None else {}), "change": change(now, then, c.unit, False, even) or None, "computed": c.computed or None})
    out += [{"of": r.called, "name": r.called, "value": v, "unit": r.unit, "shown": say.fig(v, r.unit, False), "period": w.label} for r in alone for v in list(r.every.values())[:1]]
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


def names_held(measures: list[Any], plan: Plan) -> list[list[str]]:
    """The names that each metric measures, when all were learned: an application without a web server has no "0 HTTP errors". []: not known, or an index: it has a record
    for each thing that happened, and a name without one had none. (0.21.0) Two sources that know all their names, and have none in common, are of two worlds: no 0 beside the other's."""
    from supagent.light import hosts
    from supagent.light.measures import TIMES, field_of
    from supagent.models import KObject

    if len(measures) < 2 or not plan.by or plan.by in TIMES:
        return []
    metrics = {i for (i,) in db.session.query(KObject.id).filter(KObject.id.in_([int(m[0]) for m in measures]), KObject.kind == "metric")}
    real = [field_of(m[0], str(m[1][0]), "") if m[1] and str(m[1][0])[:1] not in "@+" else None for m in measures]
    every = [known_values(m[0], f[0], {}) if f else [] for m, f in zip(measures, real)]
    each = [{hosts.key(v) for v in some} for some in every]
    plan.strangers = len(each) == 2 and min(map(len, each)) > 1 and not each[0] & each[1]
    return every if plan.strangers else [some if int(m[0]) in metrics else [] for m, some in zip(measures, every)]


def _first_day(o: Any) -> dt.date | None:
    """The day of the first record of an index (or of the index of a field), as it was learned."""
    from supagent.models import KObject

    if o is not None and o.kind == "field":
        o = db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == "index", KObject.name == o.parent).first()
    try:
        return dt.date.fromisoformat(str(((o.stats or {}).get("time_range") or [])[0])[:10]) if o.kind == "index" else None
    except (AttributeError, IndexError, ValueError):
        return None


def first_day(ident: int) -> dt.date | None:
    """The day of the first record of what is read, when it was learned."""
    from supagent.models import KObject

    return _first_day(db.session.get(KObject, int(ident)))


def of_all_beside(measures: list[Any], plan: Plan) -> dict[int, list[str]]:
    """(0.21.0) {the place of a figure: the names that it is not limited to}. "The exports of SHOP time out, what is the memory like?": the runs of SHOP, and the memory of every server. It is
    said, and a program gets it in "not_limited_to". Not of a figure that is split, that is computed with another one, or whose own name holds the thing."""
    from supagent.light.entities import is_thing
    from supagent.models import KObject

    if len(measures) < 2 or plan.formulas or plan.asks:
        return {}
    things = [list(dict.fromkeys(str(v) for c in [*(m[2].get("only") or []), *(m[2].get("part") or [])] if c[1] == "=" and is_thing(c[0]) for v in c[2])) if isinstance(m[2], dict) else [] for m in measures]
    every, out = list(dict.fromkeys(v for some in things for v in some)), {}
    for n, m in enumerate(measures):
        if not every or things[n] or m[1] or not isinstance(m[2], dict) or m[2].get("among") or OF_EVERY.search(norm(plan.names[n] if n < len(plan.names) else "")):
            continue
        o = db.session.get(KObject, int(m[0]))
        own = {finder.stem(t) for t in finder.name_tokens(o.name)} if o is not None else set()
        if left := [v for v in every if not {finder.stem(t) for t in finder.name_tokens(v)} & own]:
            out[n] = left
    return out


OF_EVERY = re.compile(r"\b(?:all|total|overall|whole|every|global\w*|tous|toutes|totale?|ensemble)\b")


def half_known(measures: list[Any], plan: Plan) -> None:
    """(0.19.1) The period before is compared only when the source has it whole: with data since the 18th of last month, "this month against last month" said +166 %."""
    from supagent.light.measures import had_then
    from supagent.models import KObject

    if plan.other is None:
        return
    for m in measures:
        o = db.session.get(KObject, int(m[0]))
        first = _first_day(o)
        if first is not None and first > plan.other.start.date() or first is None and o is not None and o.kind == "metric" and not had_then(o, plan.other):
            plan.even, plan.short = False, f"{first:%d/%m/%Y}" if first is not None else "?"
            return


def begins_on(measures: list[Any], plan: Plan) -> dt.date | None:
    """The day of the first record of the indices that are counted by day: the days before it have no 0, nothing is known of them. None: not by day, not known, or a metric."""
    from supagent.light.measures import TIMES
    from supagent.models import KObject

    if plan.by not in TIMES or plan.other is not None:
        return None
    first = [_first_day(db.session.get(KObject, int(m[0]))) for m in measures]
    return min(first) if first and None not in first else None


def beside(measures: list[Any], plan: Plan, french: bool) -> tuple[list[Any], str]:
    """"The sales by channel and by day": a line for each day, a column for each channel, when they are few and known. Otherwise the days, and
    what to say of it. A figure over time has no other split."""
    if len(measures) == 1 and [b for b in measures[0][1] or [] if b[:1] == "@"]:      # (it has its days already)
        return measures, ""
    if len(measures) != 1 or not measures[0][1] or plan.formulas:
        split = next((m[1][0] for m in measures if m[1]), "")
        return measures, told("one split", french, by=told(plan.by[1:], french).lower(), what=said_by(split).lower(), n=MOST) if split else ""
    from supagent.light.measures import field_of

    ident, (key, *_more), how = measures[0]
    asked_, key = key, (field_of(ident, key, "") or (key, ""))[0]      # ("status" is STATUS_INFO here; what was chosen among them is under the word of the question)
    among = how.get("among") or {}
    names = list(among.get(asked_) or among.get(key) or []) or known_values(ident, key, how)
    if not 1 < len(names) <= MOST:
        return measures, told("one split", french, by=told(plan.by[1:], french).lower(), what=said_by(key).lower(), n=MOST)
    plan.names = names
    rest = {**how, "only": [c for c in how.get("only") or [] if c[0].lower() not in (key.lower(), asked_.lower())]}
    return [(ident, [], {**rest, "among": {key: [v]}, "called": v}) for v in names], ""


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


_MOVES = re.compile(r"\b(?:increas\w*|grow\w*|grew|rise|rose|rising|chang\w*|evol\w*|augment\w*|hausse|baiss\w*|decreas\w*|drop\w*|fell|chut\w*|(?:got|gets?|getting|became) (?:worse|better)|worsen\w*|deteriorat\w*|degrad\w*|improv\w*|empir\w*|amelior\w*)\b")
_FALLS = re.compile(r"\b(?:improv\w*|amelior\w*|(?:got|gets?|getting|became) better|decreas\w*|drop\w*|fell|baiss\w*|chut\w*)\b")


def ranked(columns: list[Column], shown: dict[str, str], plan: Plan, q: str) -> list[str]:
    """The keys in the order of the answer: by what was computed, else by the first figure; by the change when the question is about it."""
    from supagent.light.measures import TIMES

    if plan.by in TIMES:
        return sorted(shown)
    lead = next((c for c in columns if c.computed), columns[0])
    if plan.other is not None and _MOVES.search(_plain(q)):
        fall = _FALLS.search(_plain(q))
        return sorted(shown, key=lambda k: (not shown[k], ((lead.value(k) or 0.0) - (lead.value(k, True) or 0.0)) * (1 if fall else -1)))
    return sorted(shown, key=lambda k: (not shown[k], lead.value(k) is None, (1 if plan.lowest else -1) * (lead.value(k) or 0.0),      # (0.19.0) as many of the first: by the next ones
                                       *(-(c.value(k) or 0.0) for c in columns if c is not lead and not plan.lowest), shown[k]))


def at_their_worst(q: str, measures: list[Any], w: Window) -> list[Any]:
    """(0.19.0) "Which servers went above 90% yesterday?": each one at its highest moment (its lowest one, for "below 10%"), never its average of the day:
    a server at 97% for an hour was said to be under it. As they are, when the question says "on average", or is about now."""
    from supagent.light import resources
    from supagent.light.measures import form_of, unit_of
    from supagent.models import KObject

    if w.minutes <= 60 or _MEAN.search(norm(q)) or not (asking.limits_said(q) or asking.meant_limit(q, "%")):
        return measures
    out = []
    for m in measures:
        how, o = form_of(m[2]), db.session.get(KObject, int(m[0]))
        way = resources.RESOURCES[how["resource"]].ways[int(how["way"])] if how.get("resource") else None
        unit = "percentunit" if how.get("agg") == "usage" else way.unit if way else unit_of(o.name, o.unit) if o is not None else ""
        limit = (asking.value_limit(q, unit, finder.text_tokens(f"{how.get('title') or ''} {how.get('called') or ''} {o.name}")) or asking.meant_limit(q, unit)) if o is not None and o.kind == "metric" else None
        out.append(m if limit is None else (m[0], m[1], {**how, "most": "min" if limit[0][0] == "<" else "max"}))
    return out


_MEAN = re.compile(r"\b(?:average|avg|mean|moyenn?e?s?|on average|en moyenne)\b")


def follow(a: Column, b: Column, keys: list[str], french: bool) -> str:
    """(0.19.0) "Is there a link between the CPU and the failed jobs?": how alike the two lines move (the correlation of their values at the same moments)."""
    some = [(x, y) for k in keys if (x := a.value(k)) is not None and (y := b.value(k)) is not None]
    n = len(some)
    mx, my = (sum(x for x, _y in some) / n, sum(y for _x, y in some) / n) if n else (0.0, 0.0)
    sx, sy = sum((x - mx) ** 2 for x, _y in some) ** 0.5, sum((y - my) ** 2 for _x, y in some) ** 0.5
    if n < 8 or not sx or not sy:
        return told("follow", french)
    r = sum((x - mx) * (y - my) for x, y in some) / (sx * sy)
    said = f"{abs(r):.2f}".replace(".", "," if french else ".")
    return told("apart" if abs(r) < 0.35 else "a little" if abs(r) < 0.6 else "together" if r > 0 else "against", french, a=a.name, b=b.name, r=said, n=n)


# (0.19.1) "did we sell more on the app or on the web?", "did SHOP answer slower than STOCK?", "compare SHOP and STOCK": which one, in the first line
_WHICH_MORE = re.compile(r"\b(?:more|less|fewer|higher|lower|slower|faster|quicker|better|worse|bigger|larger|smaller|longer|shorter|greater|busier|later|earlier|plus|moins|mieux|pire|meilleure?s?)\b.*\b(?:than|or|que|qu'|ou)\b(?! (?:\d|usual|normal|before|yesterday|last|d.habitude|hier|avant|not|pas))|"
                         r"\b(?:compar\w+|versus|vs|difference between|difference entre|which (?:one )?(?:is|was|has|had|have)|lequel|laquelle)\b")


def _it_did(q: str, now: float | None, then: float | None, moved: str, french: bool) -> str:
    """"Did the returns go up last month?": yes or no, before the two numbers."""
    from supagent.light import steps

    way = steps.which_way(q)[0]
    if not way or now is None or then is None or not moved:
        return ""
    return told("yes" if moved != told("same", french) and (now > then) == (way == "up") else "no", french) + " "


def which_is_more(columns: list[Column], k: str, q: str, french: bool) -> list[str]:
    """The first line of two figures that the question compares. []: it does not, or they are no two of the same kind."""
    from supagent.light import say

    if len(columns) != 2 or not _WHICH_MORE.search(_plain(q)):
        return []
    a, b = sorted(columns, key=lambda c: -(c.value(k) or 0.0))
    v, u = a.value(k), b.value(k)
    if v is None or u is None or a.unit != b.unit:
        return []
    if v == u:
        return [told("as much", french, a=a.name, b=b.name, v=say.fig(v, a.unit, french)), ""]
    by = change(v, u, a.unit, french, True) if u > 0 else ""
    return [told("more of two", french, a=_cap(a.name), b=b.name, v=say.fig(v, a.unit, french), u=say.fig(u, a.unit, french)) + (f" ({by})" if by else "") + ".", ""]


def answer(readings: list[Reading], plan: Plan, w: Window, q: str, french: bool, lost: Iterable[str] = ()) -> tuple[str, dict[str, Any]]:
    """(what is said, the whole table for the page). The code writes it: every figure is one that was read, or computed from two that were."""
    from supagent.light import say, steps
    from supagent.light.measures import ALL, TIMES

    def fig(c: Column, v: float | None) -> str:
        return say.fig(v, c.unit, french) if v is not None else "\u2013"
    n = len(plan.names)
    out: list[str] = []
    if plan.by == "@hour" and readings and all(r.days for r in readings if r.every):      # (dates without hours: a line for each day)
        plan.by = "@day"
        for r in readings:
            r.every = {k[:10]: v for k, v in r.every.items()}
        out += [told("no hours", french), ""] if any(r.every for r in readings) else []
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
                out += [say.text("asked_some_over" + ("_one" if len(inside) == 1 else ""), french, n=len(inside), of=len(keys), over=f"{said} ({c.name})", who=shown[inside[0]], v=fig(c, c.value(inside[0]))), ""]
                keys = inside
            plan.limited = True
        lead = next((c for c in columns if c.computed), columns[0])
        if plan.by and plan.by not in TIMES:                   # (what ranks them is read first, its bars beside it: no "4,250 jobs" before "9.27%")
            columns = [lead, *(c for c in columns if c is not lead)]

        def even(c: Column) -> bool:
            return not plan.short and (plan.even or not c.adds and not (c.computed and lead.unit != "percent"))

        def moved(c: Column, k: str) -> str:
            return change(c.value(k), c.value(k, True), c.unit, french, even(c)) if other is not None else ""
        label = (lambda k: _moment_said(k, french)) if plan.by in TIMES else (lambda k: shown[k].replace("|", "/") or told("empty", french))
        head = "" if not plan.by else told(plan.by[1:], french) if plan.by in TIMES else asked_as(plan.by, plan.split) or said_by(plan.by, french)
        if not plan.by:
            k = ""
            if other is not None:
                for c in columns if len(columns) == 1 else ():
                    out += [_it_did(q, c.value(k), c.value(k, True), moved(c, k), french) + f"**{_cap(c.name)}**: **{fig(c, c.value(k))}** ({w.label}), {fig(c, c.value(k, True))} ({other.label})" + (f": **{moved(c, k)}**." if moved(c, k) else "."), ""]
                if len(columns) > 1:
                    if lead.computed:
                        out += [f"**{_cap(lead.name)}**: **{fig(lead, lead.value(k))}** ({w.label}), {fig(lead, lead.value(k, True))} ({other.label})" + (f": **{moved(lead, k)}**." if moved(lead, k) else "."), ""]
                    out += _rows(["", w.label, other.label, told("change", french)], [[c.name, fig(c, c.value(k)), fig(c, c.value(k, True)), moved(c, k)] for c in columns]) + [""]
            else:
                if lead.computed:
                    out += [f"**{_cap(lead.name)}**: **{fig(lead, lead.value(k))}**, {w.label}.", ""]
                out += which_is_more(columns, k, q, french) if not lead.computed else []
                out += [f"- **{_cap(c.name)}**: **{fig(c, c.value(k))}**" + _against(c, k, readings, plan, french) for c in columns if not (lead.computed and c is lead)] + [""]
            table["columns"] = [told("change", french) if False else "", w.label] + ([other.label, told("change", french)] if other is not None else [])
            table["rows"] = [[c.name, fig(c, c.value(k))] + ([fig(c, c.value(k, True)), moved(c, k)] if other is not None else []) for c in columns]
        else:
            if plan.by not in TIMES and keys and other is not None and not plan.short and (lead.adds or lead.value(keys[0], True) is not None) and _MOVES.search(_plain(q)) and (d := (lead.value(keys[0]) or 0.0) - (lead.value(keys[0], True) or 0.0)):
                top, fall = keys[0], d < 0
                part = [k for k in keys if lead.value(k, True) and lead.value(k) is not None and abs(lead.value(k, True) or 0) >= abs(lead.value(top, True) or 0) / 20]      # (1 -> 3 is no news)
                most = (min if fall else max)(part, key=lambda k: (lead.value(k) - lead.value(k, True)) / abs(lead.value(k, True))) if part else top
                out += [told("moved most", french, name=label(top), way=told("fall" if fall else "rise", french), of=lead.name, by=("+" if d > 0 else "\u2212") + fig(lead, abs(d)), then=fig(lead, lead.value(top, True)),
                             now=fig(lead, lead.value(top)), other=other.label) + (" " + told("in part", french, name=label(most), by=moved(lead, most)) if most != top and moved(lead, most) else ""), ""]
            elif plan.by not in TIMES and keys:
                top = keys[0]
                rest = ", ".join(f"{c.name} {fig(c, c.value(top))}" for c in columns if c is not lead and c.value(top) is not None)
                out += [f"{say.leads(f'**{label(top)}**', lead.name, french, plan.lowest, lead.adds and not lead.unit)}: **{fig(lead, lead.value(top))}**" + (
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
                cells = [[label(k)] + [fig(c, c.value(k)) + (f" (**{c.odd[k]}**)" if c.odd.get(k) else "") for c in columns] for k in keys]
            open_: list[str] = []
            if plan.by in TIMES and len(keys) > 2:
                open_ = keys[-1:] if w.end < _next(keys[-1], TIMES[plan.by]) else []
                for c in columns:
                    some = [(v, k) for k in keys if k not in open_ and (v := c.value(k)) is not None]
                    now_ = [(v, k) for k in open_ if c.adds and other is None and (v := c.value(k)) is not None and some and v > max(some)[0]]      # (0.19.1) the day that is not over has more already: it is the highest
                    if some and (now_ or max(some)[0] > min(some)[0]):
                        if other is None and c.adds and len(columns) == 1 and _MEAN.search(_plain(q)):      # ("the average number of failed jobs per day": that number first)
                            each = sum(v for v, _k in some) / len(some)
                            out += [told("each day", french, name=_cap(c.name), v=fig(c, round(each) if each >= 100 else each), unit=told(plan.by[1:], french).lower())]
                        out += [told("extremes all" if c.adds and other is None else "extremes", french, all=fig(c, sum(c.now.values())), name=_cap(c.name), high=label(max(some + now_)[1]), a=fig(c, max(some + now_)[0]), low=label(min(some)[1]), b=fig(c, min(some)[0]))]
                out.append("")
                if open_:
                    cells[-1][0] += f" ({told('until', french)} {w.end:%H:%M})"
            most = (24 if plan.by == "@hour" else 31) if plan.by in TIMES else plan.top or SHOWN      # (0.21.0) (60 lines of hours are no answer: its highest and its lowest are said above)
            if plan.trend and plan.by == "@day" and other is None:
                out = [*trends(columns, [k for k in keys if k not in open_], french), "", *out]
            table["picture"] = _picture(columns, keys, most, plan, w, bool(_MOVES.search(_plain(q))))
            linked = plan.by in TIMES and len(columns) > 1 and bool(FOLLOWS.search(_plain(q)))
            out += [] if linked else _rows(heads, cells[-most:] if plan.by in TIMES else cells[:most]) + [""]      # (whether they move together: the picture and the details have the points)
            if linked:
                out = [follow(columns[0], columns[1], [k for k in keys if k not in open_], french), "", *out]
            if plan.strangers and len(columns) > 1:            # (0.21.0) said first: the lines cannot be compared
                out = [told("none in both", french, a=columns[0].name, b=columns[1].name), "", *out]
            elif plan.by not in TIMES and any(c.names is not None and c.value(k) is None and c.adds for c in columns for k in keys[:most]):
                out += [told("not there", french), ""]
            if plan.begins is not None and plan.by in TIMES:
                out += [told("begins", french, day=f"{plan.begins:%d/%m/%Y}"), ""]
            if len(cells) > most and not linked:
                out += [told("before" if plan.by in TIMES else "more", french, n=len(cells) - most), ""]
            if other is None and any(c.odd for c in columns) and plan.by not in TIMES:
                odd = [f"{label(k)}, {c.name} ({c.odd[k]})" for c in columns for k in keys if c.odd.get(k)]
                out += ([told("unusual", french, what=first_of(odd, 6, french)), ""] if odd else [])
            table["columns"], table["rows"] = [x.replace("**", "") for x in heads], [[x.replace("**", "") for x in row] for row in cells]
    if not shown and not unread and not alone:                 # (0.19.0) no line at all: zero is an answer, an empty message is none
        named = list(dict.fromkeys(_cap(r.called or r.title) for r in readings[:n]))
        zero = [r for r in readings[:n] if r.zero or r.blank]
        out += [say.none_of(zero, first_of(named, 4, french), w.label, french) if zero else say.text("quiet" if any(r.status == "quiet" for r in readings[:n]) else "empty", french, what=first_of(named, 4, french), when=w.label), ""]
    if shown and (silent := [r for r in readings[:n] if r.adds and r.status in ("empty", "stale") and r.ended]):      # (0.19.0) "is the database fine?", its log stopped last week: "errors: 0"
        what = first_of(list(dict.fromkeys(re.sub(r"^.*?\bin ([\w.*:-]+).*$", r"\1", r.title) for r in silent)), 3, french)
        out = [say.text("asked_silent", french, what=what) + say.ended(silent, french), "", *out]
    for r in alone:
        out += [told("alone", french, name=_cap(r.called), by=said_by(plan.by, french), v=say.fig(next(iter(r.every.values())), r.unit, french)), ""]
    if plan.other is not None and shown and (gone := [c.name for c in columns if not (c.computed or c.adds) and any(c.value(k) is not None for k in shown)
                                                      and all(c.value(k, True) is None for k in shown)]):
        out += [told("no then", french, what=", ".join(gone), when=plan.other.label), ""]
    if plan.other is not None and plan.short:
        no = [told("short" if plan.short != "?" else "short of", french, day=plan.short, when=plan.other.label), ""]
        out = [*no, *out] if _MOVES.search(_plain(q)) or steps.which_way(q)[0] else [*out, *no]      # (0.19.1: the change is what is asked: that it cannot be said comes first)
    elif plan.other is not None and not plan.even and any(c.adds for c in columns):
        out += [told("uneven", french), ""]
    if any(not r.full for r in readings[:n]):
        out += [told("cut", french, n=ALL), ""]
    if lost := list(dict.fromkeys(x for x in lost if x)):
        out += [told("lost", french, what=", ".join(f"\u201c{x}\u201d" for x in lost)), ""]
    if unread:
        out += [say.unread([_as_called(r) for r in unread], french), ""]
    return "\n".join(out).strip(), table


def trends(columns: list[Column], days: list[str], french: bool) -> list[str]:
    """"**It goes up**: 164 a day over the last 7 days, 144 over the 7 days before (**+14%**)": whole weeks, so that a Sunday is compared with a Sunday."""
    from supagent.light import say

    out, many = [], len(columns) > 1
    for c in columns[:5]:
        late, early = [[v for k in part if (v := c.value(k)) is not None] for part in (days[-7:], days[-14:-7])]
        if len(late) < 5 or len(early) < 5:
            continue
        a, b = sum(early) / len(early), sum(late) / len(late)
        moved = change(b, a, c.unit, french, True)
        way = "same" if abs(b - a) < 0.1 * max(abs(a), abs(b)) or a == b else "up" if b > a else "down"
        out.append(("- " if many else "") + told(f"goes {way}", french, name=_cap(c.name), a=say.fig(round(a, 1) if c.adds else a, c.unit, french), b=say.fig(round(b, 1) if c.adds else b, c.unit, french), by=f" (**{moved}**)" if moved and way != "same" else "",
                                                 each=told("a day", french) if c.adds else told("on average", french)))
    return out or [told("no trend", french)]


def _picture(columns: list[Column], keys: list[str], most: int, plan: Plan, w: Window, moves: bool = False) -> dict[str, Any] | None:
    """(0.19.0) A line for a figure over time (two dates: two lines), a bar in each row of a ranking (light.picture)."""
    from supagent.light import picture
    from supagent.light.measures import TIMES

    if plan.by not in TIMES:                                   # (ranked by what changed: the bars of today's values say something else)
        return picture.bars([columns[0].value(k) for k in keys[:most]]) if not (plan.other is not None and moves) else None
    tops = [max((abs(v) for v in c.now.values()), default=0.0) for c in columns]
    done = [k for k in keys if not (k == keys[-1] and columns[0].adds and w.end < _next(k, TIMES[plan.by]))]      # (the hour that goes on is no fall)
    at = {k: str(k).replace(" ", "T")[:16] for k in done}
    if plan.other is not None:
        c = columns[0]
        return picture.line(_cap(c.name), [(w.label, [(at[k], c.value(k)) for k in done]), (plan.other.label, [(at[k], c.value(k, True)) for k in done])], c.unit, True, plan.drawn) if len(columns) == 1 else None
    if any(c.unit != columns[0].unit for c in columns) or not (plan.drawn and len(columns) > 3) and max(tops) > 8 * min(tops):      # (never two scales on one picture, nor a line that looks flat: one picture each, the same hours)
        return picture.each([picture.line(_cap(c.name), [(c.name, [(at[k], c.value(k)) for k in done])], c.unit, True, plan.drawn) for c in columns])
    return picture.line(_cap(columns[0].name) if len(columns) == 1 else _cap(" / ".join(c.name for c in columns)), [(c.name, [(at[k], c.value(k)) for k in done]) for c in columns], columns[0].unit, True, plan.drawn)


# the words that link a sentence and name nothing: "orders were paid", "there are more errors than", "ont \u00e9t\u00e9"
_LINKS = re.compile(r"(?<![\w-])(?:is|are|was|were|be|been|has|have|had|did|does|do|there|that|which|who|than|will|would|should|could|can|may|might|(?:more|fewer|less)(?=.* than\b)|est|sont|ont|\u00e9t\u00e9|ete|a-t-il|y a|qui|que)(?![\w-])", re.I)


def as_noun(name: str, how: dict[str, Any], french: bool = False) -> str:
    """"batch jobs fail" of "why did the batch jobs fail?" names no figure: "failed batch jobs". "Paid orders were" is "paid orders"."""
    name, _at, beside = name.partition(" (")                   # (0.19.0) what is beside it is as it was written: "(ROBOT = a or b or c)" lost its second "or"
    beside = _at + beside
    words = _LINKS.sub(" ", name).split() or name.split()
    words = [w for i, w in enumerate(words) if norm(w) not in {norm(x) for x in words[:i]} or w.isdigit()]      # ("Total pnl total")
    name = " ".join(words)
    if french or len(words) < 2:
        return name + beside
    last = {finder.stem(norm(words[-1]))} | {finder.stem(x) for x in finder.others(finder.stem(norm(words[-1])))}
    value = next((str(c[2][0]).lower() for c in how.get("only") or [] if c[1] == "=" and str(c[2][0]).isalpha() and finder.stem(norm(str(c[2][0]))) in last), "")
    if norm(words[-1]) == f"{value}s":                         # ("pricing errors": a noun, no verb)
        return name + beside
    return (f"{value} {' '.join(words[:-1])}" if value else name) + beside


def of_all(name: str, things: Iterable[str]) -> str:
    """The name of a figure without whose it is: "average duration of SHOP" is "average duration", and SHOP is said beside it. The next question may ask the same of another
    one ("same for STOCK"): the name must hold for both."""
    out = name
    for v in sorted({str(x) for x in things if x}, key=len, reverse=True):
        v = re.escape(v)
        out = re.sub(rf"\s*\([\w.]+ = {v}\)|(?:\s*\b(?:of|for|on|in|at|de|du|des|pour|sur)\s+(?:the\s+|l[ea]\s+)?|\s*\bd['\u2019])?(?<![\w.-]){v}(?![\w-]|\.\w)(?:['\u2019]s\b)?", "", out, flags=re.I)
    out = re.sub(r"\(\s*\)|(?:\s*(?:,|\b(?:and|et|or|ou|vs|versus)\b))+\s*$|^\s*(?:(?:,|\b(?:and|et|or|ou)\b)\s*)+", "", out)
    return " ".join(out.split()).strip(" ,;:-") or name


RANK = {finder.stem(x) for x in "slowest fastest highest lowest longest shortest biggest largest smallest worst best most least top first last busiest".split()}


def own_name(q: str, name: str, how: dict[str, Any], words: list[str] = (), by: str = "", source: str = "") -> str:
    """(0.19.0) What the question itself calls this figure: "failed jobs". Every word of it is in the question, and what is counted only in part says
    so: "jobs (STATUS = FAILED)". When a word of the question (`words`) is in none of it, its source is beside it: "p95 latency (pricing)" for "the
    p95 latency of the web services". "": no such name, the source's own words are shown."""
    from supagent.light.entities import family_of
    from supagent.light.measures import told_of

    name = re.sub(r"(?:\s+(?:of|for|in|on|by|the|de|des|du|la|le|les|par|pour|sur))+\W*$", "", name, flags=re.I)      # ("returns of")
    written = {w.lower(): w for w in re.findall(r"[\w.-]+", q) if w.isupper()}
    name = re.sub(r"[\w.-]+", lambda m: written.get(m.group(0), m.group(0)), name)      # ("fr returns": FR)
    own = set(finder.name_tokens(name))
    if how.get("agg") == "count" and any(c[1] in (">", ">=", "<", "<=") and own <= set(finder.name_tokens(c[0])) for c in how.get("only") or []):
        name = asking.noun_of(q)                               # ("reports late more than 10 minutes": reports, LATE_MINUTES only says which)
        own = set(finder.name_tokens(name))
    said = {finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(q))}
    if not own or not own <= said | {o for w in said for o in finder.others(w)}:
        return ""
    each = set(finder.name_tokens(f"{by} {said_by(by)}")) if by else set()
    each |= {finder.stem(t) for t in re.findall(r"[a-z]+", norm(name)) if family_of(by) is not None and family_of(t) == family_of(by)} if by else set()      # ("the slowest apps", by APPLICATION)
    if not own - RANK - each - {o for w in each for o in finder.others(w)}:      # ("slowest carrier": it says who, not what was read)
        return ""
    known = own | {o for w in own for o in finder.others(w)}
    more = [c for c in how.get("only") or [] if c[1] != "!=" and not any(set(finder.name_tokens(str(v))) & known for v in c[2])]
    known |= {t for x in (by, source, *(str(v) for c in how.get("only") or [] for v in c[2])) for t in finder.name_tokens(x)}
    left = [w for w in words if w not in known and not {finder.stem(x) for x in finder.others(w)} & known]
    beside = [x for x in (source if left else "", told_of(more) if more else "") if x]
    return name + (f" ({', '.join(beside)})" if beside else "")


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
    return f", {say.text('usually', french)} {say.fig(x.usual, c.unit, french)}" + (f" (**{c.odd[key]}**)" if c.odd.get(key) else "")


def _as_called(r: Reading) -> Reading:
    return replace(r, title=f"{r.called}" + (f" ({r.at})" if r.at else "")) if r.called else r
