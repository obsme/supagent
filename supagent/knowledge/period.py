"""Does a query cover the period of the question? A question with a date or a period ("on 23 September",
"yesterday", "last week", "right now") needs queries that filter the time of what they read: the index's
time field (the dictionary's) or ts for metrics, never business dates (position dates, D-1, D-6) unless
the question speaks of them. A question about one whole day ("on 23 September", no hours, no comparison)
needs the query to cover that day: not a part of it, not another day.

A query that does not is sent back once with the reason (sent again unchanged, it runs). Queries that only
list values (SELECT DISTINCT without aggregates) are not checked."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any


from supagent.dates import MONTH_END, MONTH_WORDS

MONTHS = {"jan": 1, "feb": 2, "fev": 2, "fév": 2, "mar": 3, "apr": 4, "avr": 4, "may": 5, "mai": 5, "jun": 6,
          "juin": 6, "jul": 7, "juil": 7, "aug": 8, "aou": 8, "aoû": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
          "déc": 12}
MONTH = rf"({MONTH_WORDS}){MONTH_END}"            # a month's name (not "markets", "decisions"): one group
DAY_MONTH = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er)?\s+(?:of\s+)?{MONTH}(?:\s+(\d{{4}}))?", re.I)
MONTH_DAY = re.compile(rf"\b{MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(\d{{4}}))?", re.I)
ISO_DAY = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DAY_RANGE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er)?\s*(?:to|-|–|and|until|till|au|à|et)\s*(\d{{1,2}})"
                       rf"(?:st|nd|rd|th|er)?\s+{MONTH}(?:\s+(\d{{4}}))?", re.I)
# a day said relative to another ("And on the 23rd?", "Et le 23 ?", "the day before", "la veille", "that day"): its
# month, or its day, is the one of the day named just before it (in the same text, or else in the questions before)
BARE_DAY = re.compile(
    r"\b(?:the|on)\s+(?P<en>\d{1,2})(?:st|nd|rd|th)(?=\s*(?:[?.!,;:)]|['’]s\b|$|(?:and|or|instead|too|also|then|please|at|"
    r"as well)\b))|\ble\s+(?P<fr>\d{1,2})(?:er)?(?=\s*(?:[?.!,;:)]|$|(?:et|ou|aussi|alors|plut[ôo]t|[àa])\b))", re.I)
TWO_DAYS_AGO = re.compile(r"\b(?:the\s+)?day\s+before\s+yesterday\b|\bavant[- ]hier\b", re.I)
WEEKDAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
            "lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4, "samedi": 5, "dimanche": 6}
_WD_EN = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_WD_FR = "lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche"
# "last Monday", "this past Monday", "on Monday", "lundi dernier", "ce lundi": the most recent one before today
# (a model counted 22 September, a Tuesday, as "last Monday" from Thursday 24). Not a bare weekday ("the expiry
# Monday effect", "every Monday"): no day of its own.
WEEKDAY_REF = (re.compile(rf"\b(?:last|this past|past|on)\s+({_WD_EN})\b(?!s)", re.I),
               re.compile(rf"\b({_WD_FR})\s+(?:dernier|pass[ée])\b", re.I),
               re.compile(rf"\bce\s+({_WD_FR})\b", re.I))
DAY_BEFORE = re.compile(r"\b(?:the\s+)?day\s+before\b(?!\s+yesterday)|\bthe\s+previous\s+day\b|\bla\s+veille\b|"
                        r"\ble\s+jour\s+(?:d'avant|pr[ée]c[ée]dent)\b", re.I)
DAY_AFTER = re.compile(r"\b(?:the\s+)?(?:next|following)\s+day\b|\b(?:the\s+)?day\s+after\b(?!\s+tomorrow)|"
                       r"\ble\s+lendemain\b|\ble\s+jour\s+(?:d'apr[èe]s|suivant)\b", re.I)
# (0.10.7) "the same weekday one week earlier", "two weeks before", "une semaine plus tôt": a day said from another one
# (a model took "one week earlier" than 23 September for the 22nd); "a week ago" is from today, not here
WEEK_SHIFT = re.compile(r"\b(?:(?:the\s+)?same\s+(?:week)?day\s+(?:of\s+)?)?(?P<n>one|a|1|two|2|three|3|four|4)\s+weeks?\s+"
                        r"(?P<way>earlier|before|prior|later|after)\b|"
                        r"\b(?P<nfr>une|deux|trois|quatre|1|2|3|4)\s+semaines?\s+(?P<wayfr>plus\s+t[ôo]t|avant|auparavant|"
                        r"plus\s+tard|apr[èe]s)\b", re.I)
WEEKS = {"one": 1, "a": 1, "1": 1, "two": 2, "2": 2, "three": 3, "3": 3, "four": 4, "4": 4, "une": 1, "deux": 2,
         "trois": 3, "quatre": 4}
SAME_DAY = re.compile(r"\b(?:that|the same|this same) day\b(?!\s+(?:last|of last|the previous|previous|a week|one "
                      r"week|the week|a month|of the previous|before|after)\b)|\bce jour[- ]l[àa]\b|"
                      r"\ble m[êe]me jour\b(?!\s+(?:de la semaine|du mois|la semaine|le mois))", re.I)
RELATIVE_DAY = {"yesterday": -1, "hier": -1, "today": 0, "aujourd'hui": 0, "aujourd hui": 0, "aujourd’hui": 0}


def days_named(question: str, today: dt.date) -> list[dt.date]:
    """The days the question names, in order (23 September, September 23, 2026-09-23, yesterday, today; "the 23rd",
    "the day before" from the day named before it)."""
    return list(dict.fromkeys(d for _s, _e, d, _full in _days_in(question or "", today)))


def _explicit(text: str, today: dt.date) -> list[tuple[int, int, dt.date]]:
    """The days written in full (23 September, September 23, 2026-09-23, yesterday, today), in order: (start, end,
    day)."""
    found: list[tuple[int, int, dt.date | None]] = []
    for m in DAY_MONTH.finditer(text):
        found.append((m.start(), m.end(), _day(int(m.group(1)), m.group(2), m.group(3), today)))
    for m in MONTH_DAY.finditer(text):
        found.append((m.start(), m.end(), _day(int(m.group(2)), m.group(1), m.group(3), today)))
    for m in ISO_DAY.finditer(text):
        try:
            found.append((m.start(), m.end(), dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
        except ValueError:
            pass
    for m in TWO_DAYS_AGO.finditer(text):
        found.append((m.start(), m.end(), today - dt.timedelta(days=2)))
    for rx in WEEKDAY_REF:
        for m in rx.finditer(text):
            if re.search(r"\b(?:every|each|chaque|tous les)\s+$", text[max(0, m.start() - 12):m.start()], re.I):
                continue
            back = (today.weekday() - WEEKDAYS[m.group(1).lower()]) % 7 or 7
            found.append((m.start(), m.end(), today - dt.timedelta(days=back)))
    low = TWO_DAYS_AGO.sub(lambda m: " " * len(m.group(0)), text.lower())
    for word, delta in RELATIVE_DAY.items():
        for m in re.finditer(rf"(?<![\w']){re.escape(word)}(?![\w'])", low):
            found.append((m.start(), m.end(), today + dt.timedelta(days=delta)))
    return sorted(((s, e, d) for s, e, d in found if d is not None), key=lambda x: x[0])


def _days_in(text: str, today: dt.date) -> list[tuple[int, int, dt.date, bool]]:
    """Every day the text names, in order: (start, end, day, written in full). A day said relative to another
    ("the 23rd", "le 23", "the day before", "la veille") is read from the day named just before it in the text, or
    from one written right after it ("the day before 23 September"); with none it is no
    day ("And the 2nd?" after "Which application failed most?")."""
    items: list[tuple[int, int, Any, bool]] = [(s, e, d, True) for s, e, d in _explicit(text, today)]
    for m in BARE_DAY.finditer(text):
        items.append((m.start(), m.end(), ("day", int(m.group("en") or m.group("fr"))), False))
    for rx, delta in ((DAY_BEFORE, -1), (DAY_AFTER, 1), (SAME_DAY, 0)):
        for m in rx.finditer(text):
            items.append((m.start(), m.end(), ("shift", delta), False))
    for m in WEEK_SHIFT.finditer(text):                # (0.10.7) "one week earlier", "deux semaines avant"
        n = WEEKS[(m.group("n") or m.group("nfr")).lower()]
        back = re.match(r"(?:earlier|before|prior|plus\s+t|avant|aupar)", (m.group("way") or m.group("wayfr")).lower())
        items.append((m.start(), m.end(), ("shift", -7 * n if back else 7 * n), False))
    items.sort(key=lambda x: x[0])
    out: list[tuple[int, int, dt.date, bool]] = []
    last: dt.date | None = None
    for i, (start, end, v, full) in enumerate(items):
        if full:
            out.append((start, end, v, True))
            last = v
            continue
        right_after = next((x[2] for x in items[i + 1:] if x[3] and 0 <= x[0] - end and (
            x[0] - end <= 3 or re.fullmatch(r"\s*(?:than|que|from)\s+", text[end:x[0]], re.I))), None)
        base = right_after if v[0] == "shift" and right_after else last
        if base is None:
            continue
        try:
            day = base.replace(day=v[1]) if v[0] == "day" else base + dt.timedelta(days=v[1])
        except (ValueError, OverflowError):            # no such day, or past the calendar (9999-12-31 + 1)
            continue
        out.append((start, end, day, False))
        last = day
    return out


def _day(day: int, month: str, year: str | None, today: dt.date) -> dt.date | None:
    key = month.lower().rstrip(".")
    number = next((v for k, v in MONTHS.items() if key.startswith(k)), None)
    try:
        return dt.date(int(year) if year else today.year, number, day) if number else None
    except ValueError:
        return None


# "last weekend", "le week-end dernier": the Saturday and Sunday before today (0.9.5: a model counted Sunday and
# Monday, 20 and 21 September, as last weekend from Wednesday 23, and no check knew the weekend)
LAST_WEEKEND = re.compile(r"\b(?:last|past|previous|the last|the past)\s+week-?end\b|\b(?:le\s+)?(?:dernier\s+week-?end|"
                          r"week-?end\s+(?:dernier|pass[ée]))\b", re.I)
THIS_WEEKEND = re.compile(r"\bthis\s+week-?end\b|\bce\s+week-?end\b", re.I)


def weekend_named(question: str, today: dt.date) -> tuple[dt.datetime, dt.datetime] | None:
    """The Saturday 00:00 to Monday 00:00 the question names: last weekend (the latest one over before today: on a
    Saturday or a Sunday, the one of the week before), this weekend (on a Saturday or a Sunday, the current one)."""
    sat = today - dt.timedelta(days=(today.weekday() - 5) % 7)       # the latest Saturday, today included
    if LAST_WEEKEND.search(question or ""):
        start = sat - dt.timedelta(days=7) if today.weekday() >= 5 else sat
    elif THIS_WEEKEND.search(question or "") and today.weekday() >= 5:
        start = sat
    else:
        return None
    first = dt.datetime(start.year, start.month, start.day)
    return first, first + dt.timedelta(days=2)


# "this week", "last week", "this month", "last month" (cette semaine, la semaine dernière, ce mois-ci, le mois dernier):
# calendar weeks from Monday, calendar months (0.9.5: "opened this week" asked on Thursday 24 September was counted
# from Tuesday 22, called Monday)
THIS_WEEK = re.compile(r"\bthis\s+week\b(?!-?end)|\bcette\s+semaine\b", re.I)
LAST_WEEK = re.compile(r"\b(?:last|previous|past)\s+week\b(?!-?end|s)|\bla\s+semaine\s+(?:derni[èe]re|pass[ée]e|pr[ée]c[ée]dente)\b",
                       re.I)
THIS_MONTH = re.compile(r"\bthis\s+month\b|\bce\s+mois(?:-ci)?\b", re.I)
LAST_MONTH = re.compile(r"\b(?:last|previous|past)\s+month\b(?!s)|\ble\s+mois\s+(?:dernier|pass[ée]|pr[ée]c[ée]dent)\b", re.I)


def calendar_named(question: str, today: dt.date) -> list[tuple[dt.datetime, dt.datetime]]:
    """The calendar weeks (from Monday) and months the question names, as [start, end) of whole days (the current one
    whole: a query of what is past of it, up to today, is not held off)."""
    out: list[tuple[dt.datetime, dt.datetime]] = []
    day = lambda d: dt.datetime(d.year, d.month, d.day)  # noqa: E731
    monday = today - dt.timedelta(days=today.weekday())
    first = today.replace(day=1)
    if THIS_WEEK.search(question or ""):
        out.append((day(monday), day(monday) + dt.timedelta(days=7)))
    if LAST_WEEK.search(question or ""):
        out.append((day(monday) - dt.timedelta(days=7), day(monday)))
    if THIS_MONTH.search(question or ""):
        nxt = (first + dt.timedelta(days=32)).replace(day=1)
        out.append((day(first), day(nxt)))
    if LAST_MONTH.search(question or ""):
        prev = (first - dt.timedelta(days=1)).replace(day=1)
        out.append((day(prev), day(first)))
    return out


def ranges_named(question: str, today: dt.date) -> list[tuple[dt.datetime, dt.datetime]]:
    """The spans of whole days the question names ("the week of 14 to 20 September", "last weekend", "this week",
    "last month"): [start, end)."""
    out = []
    weekend = weekend_named(question, today)
    if weekend:
        out.append(weekend)
    return out + calendar_named(question, today) + day_ranges(question, today)


def day_ranges(question: str, today: dt.date) -> list[tuple[dt.datetime, dt.datetime]]:
    """The spans of whole days the question writes out ("from 14 to 20 September"): [start, end)."""
    out = []
    for m in DAY_RANGE.finditer(question or ""):
        a, b = _day(int(m.group(1)), m.group(3), m.group(4), today), _day(int(m.group(2)), m.group(3), m.group(4), today)
        if a and b and a < b:
            try:
                out.append((dt.datetime(a.year, a.month, a.day),
                            dt.datetime(b.year, b.month, b.day) + dt.timedelta(days=1)))
            except OverflowError:                      # the calendar's last day: no day after it
                continue
    return out


TODAY_PART = re.compile(r"\bthis (?:morning|afternoon|evening)\b|\btonight\b|\bce (?:matin|soir)\b|"
                        r"\bcet apr[èe]s-midi\b", re.I)


def period_window(text: str, today: dt.date) -> tuple[dt.datetime, dt.datetime] | None:
    """[start, end) of the days a question's period covers: its named days, its spans of days, a part of today ("this
    morning"); None when its period is not a set of days (the last hours, the week before...)."""
    spans = ranges_named(text, today)
    days = days_named(text, today)
    if not days and TODAY_PART.search(text or ""):
        days = [today]
    days = [d for d in days if d < dt.date.max]        # the calendar's last day: no day after it (OverflowError)
    starts = [a for a, _b in spans] + [dt.datetime(d.year, d.month, d.day) for d in days]
    ends = [b for _a, b in spans] + [dt.datetime(d.year, d.month, d.day) + dt.timedelta(days=1) for d in days]
    return (min(starts), max(ends)) if starts else None


