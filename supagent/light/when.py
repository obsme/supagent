"""(0.19.0) The periods people say, written as dates: "last business day", "in September", "from Monday to Wednesday", "last quarter", "since the start of the
month". Everything after reads dates (light.window, the figures already chosen, the two sides of a comparison), so a new way to say a period is added here
and nowhere else. The answer says the dates that were read.

What still says a period and is not read is told at the top of the answer (`lost`): figures of the last 24 hours are never given for "last year" in silence."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any, Callable

from supagent.knowledge.period import WEEKDAYS
from supagent.knowledge.words import norm
from supagent.light import window as W

DAY = dt.timedelta(days=1)
_WD = "|".join(WEEKDAYS)
_MONTHS = {n.lower(): i for i, (en, fr) in enumerate(W.MONTHS, 1) for n in (en, norm(fr))}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_COUNT = {w: n for n, words in {1: "one un une", 2: "two deux couple", 3: "three trois", 4: "four quatre", 5: "five cinq", 6: "six", 7: "seven sept", 8: "eight huit", 9: "nine neuf", 10: "ten dix",
                                12: "twelve douze", 14: "fourteen quatorze", 15: "fifteen quinze", 20: "twenty vingt", 24: "twenty-four", 30: "thirty trente", 48: "forty-eight", 60: "sixty soixante",
                                90: "ninety"}.items() for w in words.split()}
_LATER = "|".join(w for w, n in _COUNT.items() if n > 6)
_OPEN = r"(?:business|working|trading|open|week)[- ]?"
_OUVRE = r"jours? (?:ouvres?|ouvrables?|de bourse)"

Span = tuple[dt.date, dt.date]                               # the first and the last day, both read
RULES: list[tuple[re.Pattern[str], Callable[[re.Match[str], dt.date], Span | str | None]]] = []


def _rule(pattern: str) -> Callable[..., Any]:
    def keep(f: Callable[[re.Match[str], dt.date], Span | str | None]) -> Any:
        RULES.append((re.compile(pattern), f))
        return f
    return keep


def _n(word: str) -> int:
    return int(word) if word.isdigit() else _COUNT.get(word, 1)


def _back(day: dt.date, n: int) -> dt.date:
    """n working days before."""
    while n:
        day -= DAY
        n -= day.weekday() < 5
    return day


def _month(year: int, month: int) -> Span:
    return dt.date(year, month, 1), (dt.date(year, month, 1) + dt.timedelta(days=32)).replace(day=1) - DAY


def _quarter(year: int, q: int) -> Span:
    return dt.date(year, 3 * q - 2, 1), _month(year, 3 * q)[1]


def _latest(today: dt.date, year: str | None, span: Callable[[int], Span]) -> Span:
    """That month or that quarter: of the year said, else the last one that began."""
    if year:
        return span(int(year))
    return span(today.year) if span(today.year)[0] <= today else span(today.year - 1)


_DM = r"(\d{1,2})[/.](\d{1,2})(?:[/.](\d{4}|\d{2}))?"


@_rule(rf"(?<![\w/.])(?:from |du |de |le |(between |entre ))?(?:the |le )?{_DM} ?(?:to|until|till|through|au|a|-|(and|et)) ?(?:the |le )?{_DM}(?![\w/:])")
def _written(m: re.Match[str], today: dt.date) -> Span | None:
    if m.group(5) and not m.group(1):                          # "01/09 and 15/09" are two days
        return None

    def day(d: str, month: str, year: str | None, else_: int) -> dt.date:
        return dt.date((int(year) + (2000 if len(year) == 2 else 0)) if year else else_, int(month), int(d))
    try:
        last = day(m.group(6), m.group(7), m.group(8), today.year)
        if not m.group(8) and last > today + 31 * DAY:
            last = last.replace(year=last.year - 1)
        first = day(m.group(2), m.group(3), m.group(4), last.year)
        return (first if first <= last or m.group(4) else first.replace(year=first.year - 1)), last
    except ValueError:
        return None


@_rule(rf"\b(?:from |since |du |de |(between |entre ))?({_WD}) (?:to|until|till|through|au|a|-|(and|et)) ({_WD})\b(?:,? (?:of |de )?(last week|la semaine derniere))?")
def _weekdays(m: re.Match[str], today: dt.date) -> Span | None:
    if m.group(3) and not m.group(1):                          # "Monday and Tuesday" compares two days
        return None
    end = today - dt.timedelta(days=(today.weekday() - WEEKDAYS[m.group(4)]) % 7)
    if m.group(5):
        end = today - dt.timedelta(days=today.weekday() + 7 - WEEKDAYS[m.group(4)])
    return end - dt.timedelta(days=(end.weekday() - WEEKDAYS[m.group(2)]) % 7 or 7), end


@_rule(rf"\b(?:the |le |du |au )?(?:(?:last|previous|past|prior|latest) {_OPEN}day|dernier {_OUVRE}|{_OUVRE} precedent)\b(?!s)")
def _open_day(_m: re.Match[str], today: dt.date) -> Span:
    return _back(today, 1), _back(today, 1)


@_rule(rf"\b(?:the |les |ces |in the |over the )?(?:(?:last|past|previous) (\d+|{'|'.join(_COUNT)}) {_OPEN}days|(\d+|{'|'.join(_COUNT)}) derniers {_OUVRE})\b")
def _open_days(m: re.Match[str], today: dt.date) -> Span:
    return _back(today, min(60, _n(m.group(1) or m.group(2)))), today


@_rule(r"\b(?:the |le |du |au |of the |for the )?(?:(last|previous|past|this|current) quarter|trimestre (dernier|precedent|passe|en cours)|ce (trimestre))\b")
def _this_quarter(m: re.Match[str], today: dt.date) -> Span:
    q = (today.month + 2) // 3
    if (m.group(1) or m.group(2) or m.group(3)) in ("this", "current", "en cours", "trimestre"):
        return _quarter(today.year, q)
    return _quarter(today.year, q - 1) if q > 1 else _quarter(today.year - 1, 4)


@_rule(r"\b(?:(?:in |of |for |during |over |en |au |du |pour )(?:the )?[qt]([1-4])|(?:(?:in |of |for |during |over |au |du |pour )?(?:the |le )?)(first|second|third|fourth|1st|2nd|3rd|4th|premier|deuxieme|troisieme|quatrieme) (?:quarter|trimestre))(?: (?:of |de )?(20\d\d))?\b|"
       r"\b[qt]([1-4]) (20\d\d)\b")
def _named_quarter(m: re.Match[str], today: dt.date) -> Span:
    said = m.group(2)
    q = int(m.group(1) or m.group(4) or 0) or 1 + next(i for i, some in enumerate((("first", "1st", "premier"), ("second", "2nd", "deuxieme"), ("third", "3rd", "troisieme"), ("fourth", "4th", "quatrieme"))) if said in some)
    return _latest(today, m.group(3) or m.group(5), lambda y: _quarter(y, q))


@_rule(rf"\b(?:in |during |over |for )?(?:the |la )?(first|second|third|last|premiere|deuxieme|troisieme|derniere) (?:week|semaine) (?:of|de|du) (?:(?:the |this |ce )?(month|mois)|({_MONTH}))(?: (20\d\d))?\b")
def _week_of_month(m: re.Match[str], today: dt.date) -> Span:
    first, last = _latest(today, m.group(4), lambda y: _month(y, _MONTHS[m.group(3)])) if m.group(3) else _month(today.year, today.month)
    n = {"first": 0, "premiere": 0, "second": 1, "deuxieme": 1, "third": 2, "troisieme": 2}.get(m.group(1))
    return (last - 6 * DAY, last) if n is None else (first + 7 * n * DAY, first + (7 * n + 6) * DAY)


@_rule(r"\b(?:(month|week|quarter|year)[- ]to[- ]date|([mwqy])td|(?:since |from |depuis |a partir de )?(?:the |le )?(?:start|beginning|debut) (?:of |de |du )(?:the |this |la |l'|cette |ce )?(month|week|quarter|year|mois|semaine|trimestre|annee)|"
       r"so far this (month|week|quarter|year))\b")
def _to_date(m: re.Match[str], today: dt.date) -> Span | None:
    if m.group(3) and not re.match(r"(?:since|from|depuis|a partir)", m.group(0)):      # "the start of the month" is no whole month
        return None
    said = (m.group(1) or m.group(2) or m.group(3) or m.group(4))[0]
    return {"m": today.replace(day=1), "w": today - today.weekday() * DAY, "s": today - today.weekday() * DAY, "q": _quarter(today.year, (today.month + 2) // 3)[0],
            "t": _quarter(today.year, (today.month + 2) // 3)[0]}.get(said, today.replace(month=1, day=1)), today


@_rule(r"\b(?:this year|the current year|cette annee|l'annee en cours)\b")
def _year(_m: re.Match[str], today: dt.date) -> Span:
    return today.replace(month=1, day=1), today


@_rule(rf"\b(since |depuis )?(?:(?:in |of |for |during |over |en |de |d'|pour |the month of |(?:au |le |du )?mois (?:de |d'))(?:the month of |mois de )?)?({_MONTH})(?: (20\d\d))?\b(?! ?\d)")
def _named_month(m: re.Match[str], today: dt.date) -> Span | None:
    before = m.string[:m.start()]
    if re.search(r"\d(?:st|nd|rd|th|er)?(?: of)? ?$", before) or not (m.group(3) or m.group(0) != m.group(2)):      # "12 September", "May" alone
        return None
    first, last = _latest(today, m.group(3), lambda y: _month(y, _MONTHS[m.group(2)]))
    return (first, today) if m.group(1) else (first, last)


@_rule(r"\b(?:in |during |of |for |en |la )?(?:week|semaine) (?:number |no |n )?(\d{1,2})\b(?: (?:of |de )?(20\d\d))?")
def _iso_week(m: re.Match[str], today: dt.date) -> Span | None:
    try:
        first = dt.date.fromisocalendar(int(m.group(2) or today.year), int(m.group(1)), 1)
    except ValueError:
        return None
    first = first if m.group(2) or first <= today else dt.date.fromisocalendar(today.year - 1, int(m.group(1)), 1)
    return first, first + 6 * DAY


@_rule(r"\b(?:on the (\d{1,2})(?:st|nd|rd|th)|(?:le|on) (\d{1,2})(?:er)?(?= ?(?:$|[?.!,;:)])(?![.:]?\d)))(?! ?(?:of |de )?(?:" + _MONTH + r"|/|\d))")
def _day_of_month(m: re.Match[str], today: dt.date) -> Span | None:
    day = int(m.group(1) or m.group(2))
    for first in (today.replace(day=1), (today.replace(day=1) - DAY).replace(day=1)):
        try:
            if first.replace(day=day) <= today:
                return first.replace(day=day), first.replace(day=day)
        except ValueError:
            continue
    return None


@_rule(r"\b(?:the |le )?(?:same day|meme jour) (?:of )?(?:last week|the week before|(?:de )?la semaine (?:derniere|precedente))\b")
def _same_day(m: re.Match[str], today: dt.date) -> Span | None:
    rest = m.string[:m.start()] + m.string[m.end():]
    if W.read(rest, dt.datetime.combine(today, dt.time(12))) is not None or re.search(r"\b(?:compar\w*|vs|versus|than|que|with|avec|and|et)\b", rest):
        return None                                            # (the second date of a comparison: light.several)
    return today - 7 * DAY, today - 7 * DAY


# ---- the ones that stay words: the same period, as light.window reads it
@_rule(r"\b(?:recently|lately|these days|recemment|dernierement|ces temps-ci|ces derniers temps|(?:ces|les) derniers jours|(?:in |over )?(?:the |these )?(?:last|past) (?:few|several) days)\b")
def _recently(_m: re.Match[str], _today: dt.date) -> str:
    return "last 7 days"


@_rule(r"\b(?:in |over )?(?:the |la )?(?:(?:last|past|previous) fortnight|derniere quinzaine|quinzaine passee)\b")
def _fortnight(_m: re.Match[str], _today: dt.date) -> str:
    return "last 14 days"


@_rule(r"\b(at|around|about|since|vers|a|depuis) (?:noon|midday|midi)\b")
def _noon(m: re.Match[str], _today: dt.date) -> str:
    return f"{m.group(1)} 12:00"


@_rule(r"\b(at|around|about|since) (\d{1,2})(:\d\d)?(?: o'?clock)? in the (morning|afternoon|evening)\b")
def _hour(m: re.Match[str], _today: dt.date) -> str:
    return f"{m.group(1)} {m.group(2)}{m.group(3) or ''}{'am' if m.group(4) == 'morning' else 'pm'}"


@_rule(rf"\b(last|past|previous|for|in|derniers|dernieres|les|depuis) (?:a )?({_LATER}|couple)(?: of)?(?= (?:derniers |dernieres )?(?:minutes?|hours?|days?|weeks?|months?|heures?|jours?|semaines?|mois)\b)")
def _count(m: re.Match[str], _today: dt.date) -> str:
    return f"{m.group(1)} {_COUNT[m.group(2)]}"


_LONG = re.compile(r"\b(?:in |over |for |sur |pendant )?(?:the |les )?(?:(?:last|past|previous) (\d+|an?|one|two|three|four|five|six) (months?|weeks?|days?|years?)|(\d+|une?|deux|trois|quatre|cinq|six) derni(?:er|ere)s? (mois|semaines|jours|annees|ans)|"
                   r"(last|past) (12) months)\b")
_UNIT = {"m": 30, "w": 7, "s": 7, "d": 1, "j": 1, "y": 365, "a": 365}
# what says a period: when nothing of it was read, the answer says so
_SAYS = re.compile(rf"(?<!\bby )(?<!\bper )(?<!\bpar )(?<!\beach )(?<!\bevery )(?<!\bchaque )\b(?:(?:last|past|previous|l'|la |cette |ce |derniere?s?) ?(?:\w+ )?(?:years?|quarters?|months?|weeks?|days?|nights?|hours?|semesters?|seasons?|summer|winter|spring|"
                   rf"annees?|trimestres?|mois|semaines?|semestres?|jours?|nuits?|heures?)(?: (?:derniere?s?|passee?s?|precedente?s?))?|(?:in |en )(?:19|20)\d\d|(?:the )?(?:day before|previous day)|la veille|(?:since|depuis|until|before|avant|jusqu'a) (?!when\b|quand\b|it\b|they\b|we\b|you\b)(?:the |le |la |l')?[\w-]+|"
                   rf"(?:\d+|an?|one|une?) (?:years?|months?|ans?|annees?|mois) ago|(?:in |on |of |en |de )(?:(?:{_MONTH})(?: (?:19|20)\d\d)?|{_WD})|(?:end|start|beginning|middle|fin|debut|milieu) (?:of |du |de )(?:the |la |l')?(?:month|week|year|quarter|mois|semaine|annee|trimestre)|christmas|noel|easter|paques)\b")


@_rule(r"(?<!hardly )(?<!rarely )\b(?:ever|(?:of |in )?all[ -]time|since the (?:very )?(?:beginning|start)(?! of)|depuis toujours|de tous les temps|depuis le (?:tout )?debut(?! (?:de|du|d'|des)))\b(?! since)")
def _ever(m: re.Match[str], today: dt.date) -> str | None:
    """(0.22.0) "The longest job ever?" was the longest of the last 24 hours. "Did it ever fail this week?" says its own period."""
    rest = f"{m.string[:m.start()]} {m.string[m.end():]}"
    return None if W.read(rest, dt.datetime.combine(today, dt.time(12))) is not None else EVER


EVER = f"last {W.MAX_DAYS} days"
_CHOSEN = {"last 7 days": ("last 7 days", "7 derniers jours"), "last 14 days": ("last 14 days", "14 derniers jours"),
           EVER: (f"{EVER} (the most that is read)", f"{W.MAX_DAYS} derniers jours (le plus qui est lu)")}


def _same_length(q: str) -> str:
    """Without capitals and accents, letter for letter, so that what is found is at the same place in the question."""
    return "".join((norm(c) or c)[:1] if c.strip() else " " for c in q.replace("\u2019", "'"))


def dates(question: str, now: dt.datetime, french: bool = False) -> tuple[str, dict[str, str]]:
    """The question with its periods as dates or as light.window reads them, and what was read for each: {"last business day": "Wednesday 23 September"}."""
    said: dict[str, str] = {}
    today = now.date()
    for rx, what in RULES:
        m = rx.search(_same_length(question))
        got = what(m, today) if m else None
        if m is None or got is None:
            continue
        written = question[m.start():m.end()].strip()
        if isinstance(got, str):
            new = got
            if got in _CHOSEN:                                 # ("recently": the length is a choice of ours)
                said[written] = _CHOSEN[got][int(french)]
        else:
            first, last = got[0], min(got[1], today)
            if first > last or (today - first).days > 5 * 366:
                continue
            most = last - (W.MAX_DAYS - 1) * DAY
            told = W.with_year(W.dated(dt.datetime.combine(max(first, most), dt.time()), dt.datetime.combine(last + DAY, dt.time()), french), dt.datetime.combine(last + DAY, dt.time()), now)
            said[written] = told + ((f" ({W.MAX_DAYS} jours au plus)" if french else f" ({W.MAX_DAYS} days at most)") if first < most else "")
            first = max(first, most)
            new = f"on {first.isoformat()}" if first == last else f"from {first.isoformat()} to {last.isoformat()}"
        question = " ".join(f"{question[:m.start()]} {new} {question[m.end():]}".split())
    m = _LONG.search(_same_length(question))
    if m and (n := m.group(1) or m.group(3) or m.group(6)):
        days = _n(n) * _UNIT[(m.group(2) or m.group(4) or "months")[0]]
        if days > W.MAX_DAYS:
            said[question[m.start():m.end()].strip()] = f"{W.MAX_DAYS} derniers jours (le plus qui est lu)" if french else f"last {W.MAX_DAYS} days (the most that is read)"
            question = " ".join(f"{question[:m.start()]} last {W.MAX_DAYS} days {question[m.end():]}".split())
    return re.sub(r" ([?.!,;:])", r"\1", question) if said else question, said


@_rule(r"(?<![\w/.])(?:on )?(\d{1,2})/(\d{1,2})/(\d{4})(?![\w/])")
def _month_first(m: re.Match[str], _today: dt.date) -> Span | None:
    """09/23/2026: the month is first when the other one is no month."""
    if not (int(m.group(1)) <= 12 < int(m.group(2)) <= 31):
        return None
    day = _day(m.group(2), m.group(1), m.group(3))
    return (day, day) if day else None


def _day(d: str, month: str, year: str | None) -> dt.date | None:
    """That day (of a leap year when none is said); None: there is no such day."""
    try:
        return dt.date((int(year) + (2000 if len(year) == 2 else 0)) if year else 2000, int(month), int(d))
    except ValueError:
        return None


def _soon(day: dt.date, today: dt.date) -> bool:
    try:
        return 0 < (day.replace(year=today.year) - today).days <= 31
    except ValueError:
        return False


_NEXT = re.compile(rf"\b(?:(?:of |for |on |de |pour |du )?(?:tomorrow|apres-demain|demain)|(?:in |over |for |during |within )?(?:the )?(?:(?:next|coming|upcoming) (?:\d+ |few |{'|'.join(w + ' ' for w in _COUNT)})(?:minutes?|hours?|days?|weeks?|months?|years?)|"
                   rf"(?:next|coming|upcoming) (?:nights?|weeks?|weekend|months?|quarters?|years?|hours?|days|{_WD}))|(?:dans |pour |pendant |de |d'ici )?(?:la |le |les |l'|ces )?(?:"
                   rf"(?:\d+ )?(?:heures?|jours?|nuit|semaines?|week-end|mois|trimestre|annee|{_WD}) (?:prochaine?s?|a venir|qui (?:vient|viennent))|(?:\d+ )?prochaine?s? (?:heures?|jours?|nuits?|semaines?|mois|annees?)))\b")
_ANY_DAY = re.compile(rf"(?<![\w/.:-])(?:(?:on |of |for |at |le |du |au |de )(?:the )?)?(?:(?P<y1>\d{{4}})-(?P<m1>\d{{1,2}})-(?P<d1>\d{{1,2}})|(?P<d2>\d{{1,2}})(?:/(?P<m2>\d{{1,2}})(?:/(?P<y2>\d{{4}}|\d{{2}}))?|\.(?P<m3>\d{{1,2}})\.(?P<y3>\d{{4}}))|"
                      rf"(?P<d4>\d{{1,2}})(?:st|nd|rd|th|er)? (?:of )?(?P<n4>{_MONTH})(?: (?P<y4>\d{{4}}))?|(?P<n5>{_MONTH}) (?P<d5>\d{{1,2}})(?:st|nd|rd|th)?(?:,? (?P<y5>\d{{4}}))?)(?![\w/]|[.:-]\d)")
_NO_HOUR = re.compile(r"\b(?:at|around|since|until|a|vers|depuis) (?:2[4-9]|[3-9]\d)(?::|h)\d\d\b")


def cannot(question: str, now: dt.datetime) -> tuple[str, str, str]:
    """(the question without it, "ahead" | "no_such_day", the period): "next week" is not recorded yet, there is no 31/02. The figures given instead of it
    are never given in silence. (question, "", ""): nothing of this."""
    plain, today = _same_length(question), now.date()

    def without(m: re.Match[str], kind: str) -> tuple[str, str, str]:
        rest = re.sub(r" ([?.!,;:])", r"\1", " ".join(f"{question[:m.start()]} {question[m.end():]}".split()))
        return rest, kind, re.sub(r"^(?:on|of|for|at|in|over|during|within|le|du|au|de|dans|pour|pendant) (?:the )?", "", question[m.start():m.end()].strip(), flags=re.I)
    if (m := _NO_HOUR.search(plain)) is not None:
        return without(m, "no_such_day")
    for m in _ANY_DAY.finditer(plain):
        g = m.groupdict()
        year, d = next((g[k] for k in ("y1", "y2", "y3", "y4", "y5") if g[k]), None), next(g[k] for k in ("d1", "d2", "d4", "d5") if g[k])
        month = g["m1"] or g["m2"] or g["m3"] or str(_MONTHS[g["n4"] or g["n5"]])
        day = _day(d, month, year) or (_day(month, d, year) if g["y2"] and int(d) <= 12 else None)
        if day is None and int(d) > 0 and (int(month) <= 12 or year):      # ("3/48 pools": no date at all)
            return without(m, "no_such_day")
        if day is not None and (day > today if year else _soon(day, today)):
            return without(m, "ahead")                         # ("30/09" said on the 24th: not the one of last year, nor the last 24 hours)
    m = _NEXT.search(plain)
    return without(m, "ahead") if m is not None else (question, "", "")


def lost(question: str, now: dt.datetime, french: bool = False) -> str:
    """What says a period in this question (its periods written as dates already) and is not read as one; "" when there is none."""
    plain = _same_length(question)
    far = re.search(r"\b(?:(\d+|an?|one|two|three|une?|deux|trois) (?:years?|ans?|annees?) ago|(\d+) months ago|il y a (?:\d+|une?|deux|trois) (?:ans?|annees?))\b", plain)
    if far and (far.group(2) is None or int(far.group(2)) > 3):
        return question[far.start():far.end()]
    if W.read(question, now, french) is not None:
        return ""
    from supagent.light.asking import age_said

    m, age = _SAYS.search(plain), age_said(question)
    if m and age is not None and m.start() < age.at[1] and age.at[0] < m.end():
        return ""                                              # (0.19.1) ("running since more than 5 hours": an age, no period)
    return question[m.start():m.end()].strip() if m else ""
