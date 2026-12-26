"""(0.19.1) "What time did the batch finish last night?", "when does it usually start?", "when was the report delivered?": the hour that the records carry (ENDED_AT,
DELIVERED_AT), of each day, beside the hour that is usual. A source is dated by one field, often a business date without hours: the others were never read, and the
answer was that nothing tracks the hour. No LLM: the words of the question say which end is meant, and the names of the date fields say which field has it."""
from __future__ import annotations

import datetime as dt
import re
import statistics
import time
from dataclasses import dataclass, replace
from typing import Any

from superset import db

from supagent.light import finder
from supagent.light import window as W
from supagent.light.finder import norm
from supagent.light.window import Window, dated

HISTORY = 30                                                 # days that say what is usual
ENOUGH = 4                                                   # days without which nothing is usual
APART = 15                                                   # minutes: less is no delay
NIGHT = 3                                                    # hours without any record: where one day of work ends and the next one begins


@dataclass(frozen=True)
class Moment:
    """One of the moments a record can carry: the words that ask for it, the words of the fields that hold it, how it is said."""
    name: str
    asked: str
    fields: frozenset[str]
    said: tuple[str, str]                                    # "ended", in a sentence; "end", of every day
    usual: tuple[str, str]
    first: bool = False                                      # the first of the day is meant, not the last
    ahead: bool = False                                      # may be after now (a deadline)
    instead: str = ""                                        # read when the source does not have it


def _stems(text: str) -> frozenset[str]:
    return frozenset(finder.stem(w) for w in text.split())


MOMENTS = {m.name: m for m in (
    Moment("due", r"due|deadline|cut-?off|supposed to|expected|echeance|attendue?s?|limite", _stems("deadline due expected echeance cutoff limit limite"), ("due", "attendu"), ("deadline", "\u00e9ch\u00e9ance"), ahead=True),
    Moment("delivered", r"deliver\w*|sent|send|publish\w*|receiv\w*|arriv\w*|available|ready|livr\w*|envoy\w*|publie\w*|recue?s?|disponibles?|prete?s?",
           _stems("delivered delivery sent published received arrived arrival available ready livre livraison envoye recu"), ("delivered", "livr\u00e9"), ("delivery", "livraison"), instead="end"),
    Moment("resolved", r"resolved?|clos(?:e|ed)|solved|resolue?s?|ferme\w*|cloture\w*", _stems("resolved closed solved resolu cloture"), ("resolved", "r\u00e9solu"), ("resolution", "r\u00e9solution")),
    Moment("end", r"finish\w*|end|ends|ended|ending|complet\w*|done|over|termin\w*|fini\w*|acheve\w*", _stems("ended end finished finish completed completion complete terminated fin termine"), ("ended", "termin\u00e9"), ("end", "fin")),
    Moment("start", r"start\w*|begins?|began|begun|launch\w*|commenc\w*|debut\w*|lance\w*|demarr\w*", _stems("started start begin began launched launch debut commence demarre"), ("started", "commenc\u00e9"), ("start", "d\u00e9but"), first=True),
)}

_HOUR = r"(?:(?:at )?what (?:time|hour)|(?:at )?which hour|when|(?:a )?quelle heure|quand)"
_ASKED = re.compile(rf"^\W*(?:(?:and|et|so|ok|hi|hello|bonjour|please|also|but|do you know|tell me|can you (?:tell|say)(?: me)?|i want to know|sais[- ]tu|dis[- ]moi|peux[- ]tu me dire|le|la|les|l')\W+)*{_HOUR}\b|"
                    rf"\b(?:at what (?:time|hour)|a quelle heure)\b|\b(?:when|quand)(?:\W+(?:exactly|exactement|yesterday|today|last night|hier|aujourd'hui|cette nuit|la nuit derniere))?\W*$")
_BARE = re.compile(r"^\W*(?:(?:and|et|ok|so)\W+)*(?:(?:at )?what (?:time|hour)|(?:a )?quelle heure|when exactly|quand exactement|when|quand)(?: exactly| exactement| was (?:it|that)| c'etait| est[- ]ce que c'etait)?\W*$")
_USUALLY = re.compile(r"\b(?:usually|normally|typically|generally|in general|on average|most days|every (?:day|night|morning)|d'habitude|habituellement|normalement|en general|en moyenne|generalement|tous les (?:jours|soirs|matins)|chaque (?:jour|nuit|soir|matin))\b")
_AS_A_RULE = re.compile(r"\b(?:when|what time|what hour|which hour)\s+(?:does|do|is|are|will|should)\b|\b(?:quand|quelle heure)\s+(?:est[- ]ce que\s+)?(?!(?:a|ont|est|sont|etait|etaient)\b)\w+")
_OTHER = re.compile(r"\bhow (?:many|much|long|late|often|big|slow)\b|\bcombien\b|\bsince when\b|\bdepuis quand\b|\bstart\w*\s+(?:to|\w+ing)\b|\bcommenc\w*\s+(?:a|de)\b|\bwhen (?:will|would)\b.*\b(?:full|reach)\b|\b(?:last|derniere?) (?:time|fois)\b|\b(?:first|last|latest|oldest) one\b")
_OF_IT = _stems("when what time hour which quand quelle heure usually normally typically generally general average most day night morning evening habitude habituellement normalement moyenne generalement tous jour soir matin chaque "
                "every does do did is are was were will should last latest dernier derniere supposed expected usual still really exactly exactement run runs")
_WAS = re.compile(r"^\W*(?:(?:and|et|so|ok|but|mais)\W+)*(?:did|was|were|is|are|has|have|does|do|will|est[- ]ce qu\w*|c'est|c'etait|a|ont|est|sont)\b(?!\s+there\b)|^\W*(?:(?:et|ok|mais)\W+)*l(?:es?|a|')\s*[^?]*\b(?:a|ont|est|sont|etait|etaient|va|vont)\b")
_IN_TIME = {"late": re.compile(r"\b(?:late|delayed|overdue)\b(?=\W*(?:than|last|yesterday|today|tonight|this|again|now|on|in|for|or|at|by|\d+)\b|\W*$)|\b(?:later|behind schedule|en retard|tard|plus tard)\b"), "early": re.compile(r"\b(?:early|earlier|ahead of schedule|en avance|plus tot)\b"),
            "on time": re.compile(r"\b(?:on time|in time|on schedule|as usual|at the usual (?:time|hour)|a l'heure|a temps|dans les temps|comme d'habitude)\b")}


def in_time(q: str) -> str:
    """"late", "early" or "on time" of "did the batch finish late?", "was it on time?": yes or no, by the usual hour. "": another question ("how late was it?" asks a number, "the late jobs" which ones)."""
    plain = norm(q.replace("\u2019", "'"))
    return "" if not _WAS.search(plain) or _OTHER.search(plain) else next((k for k, rx in _IN_TIME.items() if rx.search(plain)), "")


def says_late(o: Any) -> bool:
    """The records of this index say by themselves that they are late (STATUS = LATE, LATE_MINUTES): read there, and not guessed from the usual hour."""
    from supagent.light import asking, kpis

    card = asking.card_of(o)
    return any(kpis.went_wrong(f) == "late" for f in card.fields) or any(kpis.went_wrong(str(v)) == "late" for some in card.values.values() for v in some)


def asked(q: str) -> tuple[Moment, bool] | None:
    """(the moment that is meant, True: as a rule and not one day) of a question for an hour. None: another question."""
    plain = norm(q.replace("\u2019", "'"))
    if not _ASKED.search(plain) and not in_time(q) or _OTHER.search(plain):
        return None
    some = [(m.start(), x) for x in MOMENTS.values() if (m := re.search(rf"\b(?:{x.asked})\b", plain))]
    if not some:                                             # ("was the batch on time?": its end)
        return (MOMENTS["end"], False) if in_time(q) else None
    due = next((x for _at, x in some if x.ahead), None)      # ("when is it supposed to end?": the deadline)
    return due or min(some, key=lambda s: s[0])[1], bool(_USUALLY.search(plain) or _AS_A_RULE.search(plain))


_OUT = re.compile(r"\b(?:(?:go|gone|went|goes|been put) )?out(?=\W*$|\s+(?:yet|already|now|today|tonight|yesterday|this|last|on)\b)|\b(?:partie?s?|sortie?s?|dispo)\b")
_NOT_CAME = re.compile(r"\bover\b(?!\W*$|\s+(?:yet|already|now)\b)|\bclose to\b|\b(?:will|would|does|do|should|can|could|run(?:ning)? out|va|vont)\b|"
                       r"\b(?:ok|okay|fine|well|good|properly|correctly|normally|clean\w*|success\w*|without|errors?|fail\w*|bien|correctement|normalement|sans|succes)\b")      # ("go over the cap", "will it finish?"; "did it finish okay?" asks how it went)
_SURE = 20                                                   # records of one day above which one "yes" says nothing of them


def there(q: str) -> Moment | None:
    """"Is the PNL_DAILY report out?", "did NIGHT_RUN finish?", "was it delivered?": the moment of which it is asked whether it came. None: another question."""
    plain = norm(q.replace("\u2019", "'"))
    if not _WAS.search(plain) or _OTHER.search(plain) or in_time(q) or _ASKED.search(plain) or _NOT_CAME.search(plain):
        return None
    some = [(m.start(), x) for x in MOMENTS.values() if not x.ahead and (m := re.search(rf"\b(?:{x.asked})\b", plain))]
    return min(some, key=lambda s: s[0])[1] if some else MOMENTS["delivered"] if _OUT.search(plain) else None


_WAS_IT = re.compile(r"^\W*(?:(?:and|et|so|ok|but)\W+)*(?:(?:was|is|were|are) (?:it|that|this|they|these|those)|(?:est[- ]ce que )?c'(?:est|etait)|(?:etait|est)[- ](?:il|elle|ce)) (?:\w+ )?(?:late|later|early|earlier|delayed|on time|in time|on schedule|en retard|"
                     r"en avance|a l'heure|tard|a temps)\b(?: than usual)?\W*$")


def bare(q: str) -> bool:
    """"At what time?", "was it late?": of what the answer before said."""
    plain = norm(q.replace("\u2019", "'"))
    return _BARE.search(plain) is not None or _WAS_IT.search(plain) is not None


def words_of(q: str, words: list[str]) -> list[str]:
    """What the question is about: its words, without those that ask for an hour. "The reports" asks for nothing: an index has this name."""
    from supagent.light import kpis, meant

    plain, own = norm(q.replace("\u2019", "'")), finder.index().index_words
    words = [w for w in words if not (in_time(q) and any(rx.search(w) for rx in _IN_TIME.values()) or in_time(q) and w == "retard")]
    return [w for w in words if w in own and kpis._named(w, plain) or w not in _OF_IT and w not in finder.ASKING and w not in meant.NOTHING and not any(re.fullmatch(m.asked, w) or w in m.fields for m in MOMENTS.values())]


def dates_of(o: Any) -> list[str]:
    """The date fields of an index."""
    from supagent.models import KObject

    return [n for n, t in db.session.query(KObject.name, KObject.data_type).filter(KObject.source_id == o.source_id, KObject.kind == "field", KObject.parent == o.name, KObject.gone_at.is_(None))
            if str(t or "").lower() in ("date", "date_nanos", "timestamp")]


def field(o: Any, moment: Moment) -> str:
    """The date field of an index that has this moment: ENDED_AT for the end. "": none has it, or not with its hour."""
    some = dates_of(o)
    for m in (moment, MOMENTS.get(moment.instead)):
        got = [n for n in some if m is not None and set(finder.name_tokens(n)) & m.fields]
        if got:
            return min(got, key=lambda n: ("date" in finder.name_tokens(n), len(n), n))      # (OPENED_TIME before OPENED_DATE)
    return ""


def of_which(q: str, sources: set[int], words: list[str], places: dict[str, Any], moment: Moment | None = None) -> tuple[Any, str] | None:
    """(the index, what its records are called) whose hours are asked: the one that its name or its names say, when only one can be meant. None: the LLM chooses.
    `moment`: whether it came is asked (`there`), of the names of this index only: the report DAILY, no region and no job that a report waits for."""
    from supagent.light import kpis
    from supagent.light.measures import field_of
    from supagent.models import KObject

    got = (moment, False) if moment is not None else asked(q)
    if got is None:
        return None
    held = {finder.stem(t) for w in places for t in re.findall(r"[a-z0-9]+", norm(w))} | {finder.stem(norm(w)) for w in places}
    left = [w for w in words_of(q, words) if w not in held and not (moment is not None and _OUT.fullmatch(w))]
    if not left and not places:
        return None
    some = []
    for o in db.session.query(KObject).filter(KObject.kind == "index", KObject.gone_at.is_(None), KObject.source_id.in_(sorted(sources) or [0])):
        own = set(finder.name_tokens(o.name))
        named = [w for w in left if (finder.meaning(w) | {w}) & own]
        if len(named) < len(left) and not all((finder.meaning(w) | {w}) & set(finder.name_tokens(kpis.who_of(o))) for w in left if w not in named):
            continue
        if any(not any(field_of(o.id, f[2], f[4]) for f in found) for found in places.values()):
            continue
        if name := field(o, got[0]):
            theirs = sum(any(f[2] == kpis.who_of(o) for f in found) for found in places.values())      # (the job of the batch, not the job that a report waits for)
            if moment is not None and theirs < len(places):
                continue
            some.append((bool(set(finder.name_tokens(name)) & got[0].fields), len(named), theirs, o))
    if not some:
        return None
    top = max(x[:3] for x in some)
    best = [x[3] for x in some if x[:3] == top]
    return (best[0], kpis.index_names({best[0].source_id}).get(best[0].name, best[0].name)) if len(best) == 1 else None


# --------------------------------------------------------------------------------------------- #
# what is read
# --------------------------------------------------------------------------------------------- #
@dataclass
class Bucket:
    """The records of one hour (or of one day, when their dates have none): the moment that is asked, how many have it, how many there are."""
    at: dt.datetime
    moment: dt.datetime | None
    have: int
    n: int


def _buckets(obj: Any, w: Window, now: dt.datetime, where: dict[str, str], how: dict[str, Any], name: str, m: Moment) -> tuple[Any, list[Bucket]]:
    from supagent.light import measures as M
    from supagent.light.reading import _moment
    from supagent.sources import _run

    x = M.on_index(obj, M.Shared(w, now, where=where, exact=True), [], how)
    if x.r.status == "skipped":
        return x, []
    t, f = M._ident(x.time_field), M._ident(name)

    def rows(more: str, have: bool) -> list[Any]:
        return _run(x.database, f"SELECT DATE_TRUNC('hour', {t}) AS h, {('MIN' if m.first else 'MAX') + f'({f}) AS v, ' if have else ''}COUNT(*) AS n FROM {M._ident(x.index)} WHERE {x.during(w)}{x.cond}{more} GROUP BY 1 ORDER BY 1",
                    24 * (HISTORY + 40), extract=False)[1]
    x.r.query = f"SELECT DATE_TRUNC('hour', {t}) AS h, {'MIN' if m.first else 'MAX'}({f}) AS v FROM {M._ident(x.index)} WHERE {x.during(w)}{x.cond} GROUP BY 1"
    have = {_moment(r[0]): (_moment(r[1]), int(r[2])) for r in rows(f" AND {f} IS NOT NULL" + ("" if m.ahead else f" AND {f} <= '{now:%Y-%m-%d %H:%M:%S}'"), True)}      # (what is to come has not happened)
    return x, [Bucket(at, *(have.get(at) or (None, 0)), int(r[1])) for r in rows("", False) if (at := _moment(r[0])) is not None]


def _names(obj: Any, w: Window, now: dt.datetime, where: dict[str, str], how: dict[str, Any], name: str, at: dt.datetime, who: str) -> list[str]:
    """Whose this moment is: JOB of the batch run that ended last."""
    from supagent.light import measures as M
    from supagent.sources import _run

    x, f, a = M.on_index(obj, M.Shared(w, now, where=where, exact=True), [], how), M._ident(name), at.replace(microsecond=0)
    rows = _run(x.database, f"SELECT {M._ident(who)} AS w, COUNT(*) AS n FROM {M._ident(x.index)} WHERE {x.during(w)}{x.cond} AND {f} >= '{a:%Y-%m-%d %H:%M:%S}' AND {f} < '{a + dt.timedelta(seconds=1):%Y-%m-%d %H:%M:%S}' "
                            "GROUP BY 1 ORDER BY 2 DESC", 5, extract=False)[1]
    return [str(r[0]) for r in rows if r[0] is not None and str(r[0]) not in M.NAMELESS]


def _states(obj: Any, w: Window, now: dt.datetime, where: dict[str, str], how: dict[str, Any], name: str) -> tuple[str, list[tuple[str, int]]]:
    """(the field that says how it went, its values of this day with their number, the one of the last record first): a run that ended may have failed."""
    from supagent.light import kpis, measures as M
    from supagent.light.reading import _moment
    from supagent.sources import _run

    x, f = M.on_index(obj, M.Shared(w, now, where=where, exact=True), [], how), M._ident(name)
    state = next((n for n in x.fields if kpis.is_status(n)), "")
    if not state:
        return "", []
    rows = _run(x.database, f"SELECT {M._ident(state)} AS s, MAX({f}) AS v, COUNT(*) AS n FROM {M._ident(x.index)} WHERE {x.during(w)}{x.cond} GROUP BY 1", 50, extract=False)[1]
    return state, [(str(r[0]), int(r[2])) for r in sorted(rows, key=lambda r: str(_moment(r[1]) or ""), reverse=True) if r[0] is not None]


def cut_of(some: list[Bucket]) -> int | None:
    """The hour at which one day of work ends and the next one begins: the middle of the longest pause. None: there is no pause, records come all day long."""
    days: dict[int, set[Any]] = {}
    for b in some:
        days.setdefault(b.at.hour, set()).add(b.at.date())
    every = len({b.at.date() for b in some})
    busy = sorted(h for h, d in days.items() if len(d) > max(1, 0.1 * every))
    if not busy:
        return 0
    gaps = [((b - a) % 24 or 24, a) for a, b in zip(busy, [*busy[1:], busy[0]])]
    long, a = max(gaps)
    return None if long <= NIGHT else (a + 1 + long // 2) % 24


@dataclass
class Day:
    start: dt.datetime
    moment: dt.datetime | None
    have: int
    n: int

    @property
    def after(self) -> float:
        """Minutes after the day began: 04:20 of the next morning is late, not early."""
        return (self.moment - self.start).total_seconds() / 60 if self.moment else 0.0


def _day(start: dt.datetime, end: dt.datetime, some: list[Bucket], m: Moment) -> Day:
    mine = [b for b in some if start <= b.at < end]
    moments = [b.moment for b in mine if b.moment is not None]
    return Day(start, (min if m.first else max)(moments) if moments else None, sum(b.have for b in mine), sum(b.n for b in mine))


def read(username: str, measure: tuple, plan: Any, shared: Any, seconds: float, q: str) -> Any:
    from supagent.light import kpis, measures as M, ops
    from supagent.light.reading import Reading
    from supagent.models import KObject

    came = bool(measure[2].get("there")) and asked(q) is None      # ("is it out?", then "at what time?": the hour)
    m, rule = (None if came else asked(q)) or (MOMENTS[str(measure[2].get("moment") or "end")], False)
    french, what, (ident, _by, how) = plan.french, ops._cap(plan.names[0]), measure
    o, until = db.session.get(KObject, int(ident)), time.monotonic() + seconds
    if o is not None and o.kind == "field":
        o = db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).first()
    name = field(o, m) if o is not None and o.kind == "index" else ""
    if not name:
        return None
    how, now = {"agg": "count", "only": how.get("only") or [], "part": [], "sure": True}, shared.now
    named = shared.window.named and not (rule and _USUALLY.search(norm(q.replace("\u2019", "'"))))      # (those of the question before, when it has none)
    w, days_read = shared.window, ""
    if named:                                                # (a business date without hours: "last night" is that day)
        r = M.read_each(username, [(o.id, [], how, M.Shared(w, now, where=shared.where), False)], max(3.0, until - time.monotonic()))[0]
        r.called = what
        if r.state == "unknown" or not any(r.every.values()):
            return ops._unread([r], what, w, french)
        w, days_read = replace(r.window or w, label=w.label), r.days
    whole = Window((w.start if named else now) - dt.timedelta(days=HISTORY), max(w.end, now) if named else now, "")
    _n, got, _ex = M.together(username, [(o.id, lambda obj: _buckets(obj, whole, now, shared.where, how, name, m))], max(3.0, until - time.monotonic()))[0]
    if not got or not got[1]:
        return None
    x, some = got
    if all(b.moment is None or b.moment.time() == dt.time() for b in some):
        return None                                          # (dates without hours there too)
    r = Reading(system="field", board="", board_title=x.r.board_title, title=f"{name} in {x.index}" + (f" where {' and '.join(x.said())}" if x.said() else ""), called=what, query=x.r.query)
    cut, day = cut_of(some) if any(b.at.hour for b in some) else 0, dt.timedelta(days=1)
    steady = cut is not None
    if named and w.end - w.start <= day:
        days = [_day(w.start - n * day, w.end - n * day, some, m) for n in range(HISTORY + 1)]
        asked_, before = [days[0]], days[1:]
    else:
        at = dt.datetime.combine(whole.start.date(), dt.time(cut or 0))
        every = []
        while at < whole.end:
            every.append(_day(at, at + day, some, m))
            at += day
        every = [d for d in every if d.n]
        if named:
            asked_, before = [d for d in every if w.start - day / 2 < d.start < w.end], [d for d in every if d.start <= w.start - day / 2]
        else:
            asked_, before = every[-1:], every[:-1]
    before = [d for d in before if d.moment is not None]
    usual = statistics.median(d.after for d in before) if steady and len(before) >= ENOUGH else None
    if not named and before and asked_ and not m.ahead and (asked_[0].moment is None or usual is not None and not m.first and now < asked_[0].start + dt.timedelta(minutes=usual)):
        asked_, before = before[-1:], before[:-1]              # (tonight's is still going on: the one before is the last that ended)
    said = [d for d in asked_ if d.moment is not None]
    verb = m.said[int(french)]
    r.days, daily = days_read, not any(b.at.hour for b in some)
    r.window = shared.window if named else Window(whole.start, whole.end, dated(whole.start, whole.end, french))

    def hour(d: Day, minutes: float) -> str:
        return f"{d.start + dt.timedelta(minutes=round(minutes)):%H:%M}"

    def when(at: dt.datetime) -> str:
        return ops.told("day at", french, day=ops.day_of(at, french), at=f"{at:%H:%M}")

    def late(d: Day) -> str:                                 # "2 h 27 min later than usual"
        gap = round(d.after - usual) if usual is not None and d.moment is not None else 0
        return ops.told("hour apart" if gap > 0 else "hour early", french, d=f"{abs(gap) // 60} h {abs(gap) % 60:02d} min" if abs(gap) >= 60 else f"{abs(gap)} min") if abs(gap) >= APART else ""

    def goes_on(d: Day) -> bool:                             # (the batch of tonight, at 23:30: what ended so far is not its end)
        return m.name in ("end", "delivered") and d.start + day > now and (d.have < d.n or usual is not None and now < d.start + dt.timedelta(minutes=usual))
    if not said:
        n = sum(d.n for d in asked_)
        return ops.Found((ops.told("hour no", french) + " " if came else "") + ops.told("hour none", french, what=what, verb=verb, n=n) + (ops.told("hour usual", french, at=hour(asked_[0], usual), more="") if usual is not None and asked_ else ""), [r], window=r.window)
    if rule and not named:
        if usual is None:
            text = ops.told("hour all day" if not steady else "hour few", french, what=what, verb=verb, n=len(before))
        else:
            some_ = sorted(d.after for d in before)
            a, b = some_[int(0.1 * (len(some_) - 1))], some_[round(0.9 * (len(some_) - 1))]
            text = ops.told("hour rule", french, what=what, verb=m.usual[int(french)], at=hour(said[-1], usual), n=len(before)) + (ops.told("hour between", french, a=hour(said[-1], a), b=hour(said[-1], b)) if b - a >= 2 else "") + "."
        return ops.Found(text + ops.told("hour last", french, when=when(said[-1].moment)), [r], window=r.window)
    if len(asked_) > 1:
        lines, table = ops._table([ops.told("a day", french), f"{what}: {verb}", ""], [[ops.day_of(d.start, french), f"{d.moment:%H:%M}" if d.moment else "-", ops.told("hour so far", french) if goes_on(d) else late(d)] for d in reversed(asked_)], what, 10)
        over = [d for d in said if not goes_on(d)] or said
        head = ops.told("hour days", french, what=what, verb=verb, a=hour(over[0], min(d.after for d in over)), b=hour(over[0], max(d.after for d in over)))
        return ops.Found("\n".join([head + (ops.told("hour usual", french, at=hour(said[-1], usual), more="") if usual is not None else ""), "", *lines]), [r], table, r.window)
    one = said[0]
    whose = ""
    who = kpis.who_of(o)
    if one.n > 1 and who and until - time.monotonic() > 1:     # which one was the last
        period = Window(w.start, w.end, "") if named else Window(one.start, one.start + day, "")
        _n, names, _ex = M.together(username, [(o.id, lambda obj: _names(obj, period, now, shared.where, how, name, one.moment, who))], max(1.0, until - time.monotonic()))[0]
        whose = " / ".join([x for x in names or [] if norm(x) not in norm(what)][:3])
    whole_name = ops.told("hour of", french, what=what, day=ops.day_of(one.start, french)) if one.moment.date() != one.start.date() and (daily or one.start.time() != dt.time() and not named) else what
    if goes_on(one):
        return ops.Found(ops.told("hour not over", french, what=whole_name, verb=verb, have=one.have, n=one.n, when=when(one.moment)) + (ops.told("hour usual", french, at=hour(one, usual), more="") if usual is not None else ""), [r], window=r.window)
    text = ops.told("hour one", french, what=whole_name, verb=verb, when=when(one.moment))
    if one.n > 1:
        text += ops.told("hour first" if m.first else "hour latest", french, n=one.n, who=f" ({whose})" if whose else "")
    text += "."
    if usual is not None:
        text += ops.told("hour usual", french, at=hour(one, usual), more=ops.told("hour gap", french, d=late(one)) if late(one) else "")
    if one.have < one.n and not m.ahead:
        text += ops.told("hour open", french, n=one.n - one.have, verb=verb)
    if came:                                                  # ("is it out?": what ended and failed is not; the last one of another day is no answer of today)
        day_ = Window(w.start, w.end, "") if named else Window(one.start, one.start + day, "")
        _n, held, _ex = M.together(username, [(o.id, lambda obj: _states(obj, day_, now, shared.where, how, name))], max(1.0, until - time.monotonic()))[0]
        state, values = held or ("", [])
        failed = bool(values) and kpis.went_wrong(values[0][0]) == "failed"
        if not named and one.moment.date() != now.date():
            text = ops.told("hour not today", french) + " " + text
        elif failed or one.n <= _SURE:
            text = ops.told("hour no" if failed else "hour yes", french) + " " + text
        if values:
            text += ops.told("hour states", french, field=state, what=f"**{values[0][0]}**" if len(values) == 1 else ", ".join(f"{v} {n}" for v, n in values[:5]) + (ops.told("hour last state", french, v=values[0][0])))
        return ops.Found(text, [r], window=r.window)
    if usual is not None and (way := in_time(q)):             # ("did the batch finish late?": yes or no, first)
        gap = one.after - usual
        text = ops.told("hour yes" if {"late": gap >= APART, "early": gap <= -APART, "on time": gap < APART}[way] else "hour no", french) + " " + text
    return ops.Found(text, [r], window=r.window)
