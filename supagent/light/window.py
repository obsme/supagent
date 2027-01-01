"""The period a question is about, and the usual periods it is compared with (no LLM).

"last 3 hours", "since 8:00", "yesterday", "23 September", "last week", "ce matin", "les 7 derniers jours"... Without a
period: the last 24 hours. Every answer says the period it read. The usual is the same window one, two, three and four
weeks earlier (a Monday is compared with Mondays); a window longer than a week is compared with the windows just before
it, a whole number of weeks away. A source that keeps less than three weeks (Prometheus keeps 15 days unless told
otherwise) is compared with the same hours of the days before: working days with working days, weekends with weekends."""

from __future__ import annotations

import datetime as dt
import math
import re
from dataclasses import dataclass, replace

from supagent.knowledge.words import norm

UNITS = {"minute": 1, "min": 1, "mn": 1, "hour": 60, "hr": 60, "h": 60, "heure": 60, "day": 1440, "d": 1440, "jour": 1440,
         "j": 1440, "week": 10080, "semaine": 10080, "month": 43200, "mois": 43200}
_N = r"(\d{1,4}|an?|one|two|three|four|five|six|une?|deux|trois|quatre|cinq)"
_U = r"(minutes?|min|mn|hours?|hrs?|h|heures?|days?|d|jours?|j|weeks?|semaines?|months?|mois)"
NUMBER = {"a": 1, "an": 1, "one": 1, "un": 1, "une": 1, "two": 2, "deux": 2, "three": 3, "trois": 3, "four": 4, "quatre": 4,
          "five": 5, "cinq": 5, "six": 6}
LAST_N = (re.compile(rf"\b(?:last|past|previous|over the last|in the last)\s+{_N}\s*{_U}\b"),
          re.compile(rf"\b(?:les|des|ces|dans les|sur les|au cours des)?\s*{_N}\s+derni[e]re?s\s+{_U}\b"),
          re.compile(rf"\bdepuis\s+{_N}\s*{_U}\b"), re.compile(rf"\b(?:les|des|ces|dans les|sur les|au cours des)?\s*derni[e]re?s\s+{_N}\s*{_U}\b"), re.compile(rf"\b(?:for|since)\s+(?:the\s+)?(?:last\s+)?{_N}\s*{_U}\b"))
LAST_1 = re.compile(r"\b(?:last|past)\s+(hour|day|minute)\b|\b(?:la\s+)?derniere\s+(heure|journee|minute)\b")
NOW = re.compile(r"\b(?:right now|now|currently|at the moment|live|current|maintenant|en ce moment|actuellement|actuel|actuelle|"
                 r"a l'instant|tout de suite)\b")
# (0.20.0) "now only for SHOP", "and now by zone", "maintenant montre-le par zone": the talk goes on, and the period with it; "and now?" and "now vs yesterday" ask for now
_GOES_ON = re.compile(r"^(\W*(?:(?:ok|okay|and|et|so|donc|then|alors|good|great|thanks|merci|yes|oui)\b\W*)*)(?:now|maintenant)\b\W*(?=(?:only|just|for|with|without|by|per|in|on|the same|same|show|plot|draw|graph|chart|compare|split|group|sort|add|remove|give|list|"
                      r"make|do|put|exclude|limit|filter|seulement|uniquement|juste|pour|avec|sans|par|dans|sur|le meme|la meme|pareil|montre|affiche|trace|dessine|ajoute|enleve|donne|liste|fais|mets|filtre)\b)")
OF_THE = re.compile(r"(?:(?<!day )(?<!days )(?<!end )(?<!start )(?<!beginning )(?<!time )(?<!hour )(?<!jour )(?<!fin )(?<!d\u00e9but )(?<!debut )(?<!heure )\b(?:of the (?P<a>day|week|month)|(?:de la|du) (?P<b>semaine|mois))"
                    r"|\b(?:over|during|throughout) the (?P<c>day|week|month)|\b(?:pendant|durant) (?:la|le) (?P<d>semaine|mois))\b(?! (?:before|of|after|d'avant|d\u2019avant|derni|pass|pr[e\u00e9]c))", re.I)
# (0.21.0) "during the day yesterday": yesterday; "errors during the morning": of this one
IN_THE = re.compile(r"\b(?:during|over|in|throughout|all through) the day\b|\b(?:pendant|durant|dans|sur) la journ[e\u00e9]e\b", re.I)
THE_PART = re.compile(r"\b(?:during|in) the (morning|afternoon|evening)\b", re.I)
ORDINARILY = re.compile(r"\b(?:how (?:long|many|much|often|high|big|busy|fast)|what|when|combien|quel(?:le)?s?|quand)\b.*\b(?:normally|usually|typically|ordinarily|in general|on an average day|normalement|d.habitude|habituellement|en general|en temps normal)\b"
                        r"|\bwhat(?:'?s| is| are| was)? (?:the|its|their|a) (?:usual|normal|typical) (?!one)[a-z]+|^\W*(?:(?:and|et) )?(?:usually|normally|typically|d.habitude|normalement|habituellement)\W*$")
OF_THE_SAID = {"day": "today", "week": "this week", "month": "this month", "semaine": "cette semaine", "mois": "ce mois"}
TODAY = re.compile(r"\b(?:today|aujourd'? ?hui|so far)\b|(?<!\bfin )(?<!\bordre )(?<!\bdebut )(?<!\bmise a jour )\bdu jour\b(?! (?:d|au|le|ou|meme|precedent|suivant)\b)")      # (0.20.1) "les erreurs du jour"
MORNING = re.compile(r"\b(?:this morning|ce matin)\b")
AFTERNOON = re.compile(r"\b(?:this afternoon|cet(?:te)? apres-midi)\b")
EVENING = re.compile(r"\b(?:this evening|tonight|ce soir|cette soiree)\b")
NIGHT = re.compile(r"\b(?:last night|tonight|overnight|cette nuit|la nuit derniere|the night|la nuit(?! (?:du|des?|derniere|suivante|precedente|d.avant)\b))\b")
_DAY = (r"(?:yesterday|hier|monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|"
        r"jan[a-z]*|feb[a-z]*|fev[a-z]*|mar[a-z]*|apr[a-z]*|avr[a-z]*|ma[iy]|jun[a-z]*|juin|jul[a-z]*|juil[a-z]*|aug[a-z]*|aout|sep[a-z]*|oct[a-z]*|"
        r"nov[a-z]*|dec[a-z]*|\d{1,2}(?:st|nd|rd|th)?|\d{4}|[\d/.-]{5,10})")
_PART = r"(morning|matin(?:ee)?|afternoon|apres-midi|evening|soir(?:ee)?|night|nuit)"
PART = (re.compile(rf"\b{_DAY}(?: in the| at| au| a| dans la)? {_PART}\b"), re.compile(rf"\b{_PART}(?: of| de| du| d'| d| on| le)? ?{_DAY}\b"))
PARTS = {"morning": (5, 12, "morning", "matin"), "afternoon": (12, 18, "afternoon", "après-midi"), "evening": (18, 24, "evening", "soir"), "night": (22, 31, "night", "nuit")}
_WEEKDAY = "(monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)"
WEEKDAY = (re.compile(rf"\b(?:on|last|since|for|of|from|depuis|de|du|le|pour|ce)\s+{_WEEKDAY}\b"), re.compile(rf"\b{_WEEKDAY}\s+(?:dernier|last|passe|{_PART[1:-1]})\b"),
           re.compile(rf"(?<!every )(?<!each )(?<!chaque )\b{_WEEKDAY}\s*[?.!]*$"))                       # ("the Sunday batch" is a name)
DATE = re.compile(r"\b(?:le|du|au|on|of|from|since|depuis|for|pour|de)\s+(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?\b")
SINCE_DAY = re.compile(rf"\b(?:since|depuis)\s+(?:the\s+|le\s+|la\s+)?(?:last\s+)?{_DAY}\b")
SINCE = re.compile(r"\b(?:since|depuis)\s+(\d{1,2})(?:[:h](\d{2})|h)?\s*(am|pm)?\b")
BETWEEN = re.compile(r"\b(?:between|from|entre|de)\s+(\d{1,2})(?:[:h](\d{2})?)?\s*(am|pm)?\s*(?:and|to|et|a|-)\s*"
                     r"(\d{1,2})(?:[:h](\d{2})?)?\s*(am|pm)?\b")
AT = re.compile(r"\b(?:at|around|about|near|a|vers|autour de)\s+(\d{1,2})(?:[:h](\d{2})|h)?\s*(am|pm)?(?![\w:%/])")        # "at 2pm", "vers 9h30"
AGO = (re.compile(rf"\b{_N}\s*{_U}\s+ago\b"), re.compile(rf"\bil y a\s+{_N}\s*{_U}\b"))
MIDNIGHT = re.compile(r"\b(?:since|depuis)\s+(?:midnight|minuit)\b")
WEEKEND = re.compile(r"\b(?:this|the|last|over the|ce|le|du|pendant le)\s+week-?\s?end\b(?!\s+(?:batch|job|run))|^\W*week-?\s?end\W*$")
SINCE_ANY = re.compile(r"\b(?:since|depuis)\b")
SINCE_AT = re.compile(rf"\b(?:since|depuis)\s+(?:the\s+|le\s+|la\s+)?(?:last\s+)?{_DAY}\s+(?:at\s+|a\s+)?(\d{{1,2}})(?:[:h](\d{{2}})|h)?\s*(am|pm)?(?![\w:%/])")
AROUND = dt.timedelta(minutes=30)       # on each side of a moment
MAX_DAYS = 92


@dataclass(frozen=True)
class Window:
    start: dt.datetime                 # local, no zone
    end: dt.datetime
    label: str
    named: bool = True                 # the question said it (False: the last 24 hours, by default)

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60

    @property
    def seconds(self) -> int:
        return int((self.end - self.start).total_seconds())

    def before(self, k: int) -> "Window":
        """The k-th usual window: k weeks earlier, or k times the whole weeks a longer window covers."""
        step = dt.timedelta(days=7 * max(1, math.ceil(self.minutes / 10080 - 1e-9)))
        return replace(self, start=self.start - k * step, end=self.end - k * step, label=f"{self.label} -{k}")

    def days_before(self, most: int = 5) -> list["Window"]:
        """The same hours of the days before, of the same sort (a working day, a weekend's), two weeks back at most; none
        for a window longer than a day."""
        if self.minutes > 1440:
            return []
        middle = self.start + (self.end - self.start) / 2
        days = [dt.timedelta(days=k) for k in range(1, 15)]
        return [replace(self, start=self.start - d, end=self.end - d, label=f"{self.label} -{d.days}d") for d in days
                if ((middle - d).weekday() >= 5) == (middle.weekday() >= 5)][:most]

    def ending(self, end: dt.datetime) -> "Window":
        """The window of the same length that ends with the data (a source loaded late is compared like with like)."""
        return self if end >= self.end else replace(self, start=end - (self.end - self.start), end=end)


def _hour(h: str, m: str | None, half: str | None) -> dt.time | None:
    n = int(h)
    if half == "pm" and n < 12:
        n += 12
    if half == "am" and n == 12:
        n = 0
    return dt.time(n, int(m or 0)) if n < 24 and int(m or 0) < 60 else None


DAYS = (("Monday", "lundi"), ("Tuesday", "mardi"), ("Wednesday", "mercredi"), ("Thursday", "jeudi"), ("Friday", "vendredi"), ("Saturday", "samedi"),
        ("Sunday", "dimanche"))
MONTHS = (("January", "janvier"), ("February", "février"), ("March", "mars"), ("April", "avril"), ("May", "mai"), ("June", "juin"), ("July", "juillet"),
          ("August", "août"), ("September", "septembre"), ("October", "octobre"), ("November", "novembre"), ("December", "décembre"))


def dated(start: dt.datetime, end: dt.datetime, french: bool, part: str = "") -> str:
    """A period that has no name of its own, in words: "Monday 21 December evening", "21/12 02:00 to 04:00", "21/12 to 23/12"."""
    f = int(french)
    if part or (start.time() == dt.time() and end - start == dt.timedelta(days=1)):
        return f"{DAYS[start.weekday()][f]} {start.day} {MONTHS[start.month - 1][f]}" + (f" {part}" if part else "")
    to = "à" if french else "to"
    if start.time() == end.time() == dt.time():                    # whole days: the last one is meant too
        return f"{start:%d/%m} {'au' if french else 'to'} {end - dt.timedelta(days=1):%d/%m}"
    return f"{start:%d/%m %H:%M} {to} " + (f"{end:%H:%M}" if start.date() == end.date() else f"{end:%d/%m %H:%M}")


def _since_time(start: dt.datetime, midnight: dt.datetime, french: bool) -> str:
    """"since 14:00", "since 21/09 14:00"."""
    return f"{'depuis' if french else 'since'} " + (f"{start:%H:%M}" if start >= midnight else f"{start:%d/%m %H:%M}")


def _since(start: dt.datetime, midnight: dt.datetime, french: bool, part: str = "") -> str:
    day = dt.datetime.combine(start.date(), dt.time())
    name = ("hier" if french else "yesterday") + (f" {part}" if part else "") if day == midnight - dt.timedelta(days=1) else dated(day, day + dt.timedelta(days=1), french, part)
    return f"depuis {name}" if french else f"since {name}"


def _day_named(q: str, today: dt.date) -> tuple[dt.datetime, dt.datetime] | None:
    """"on Monday", "lundi dernier" (the last one that is over), "le 21/12": its day."""
    day = None
    m = next((m for m in (rx.search(q) for rx in WEEKDAY) if m), None)
    if m:
        want = next(i for i, names in enumerate(DAYS) if m.group(1) in (names[0].lower(), names[1]))
        day = today - dt.timedelta(days=(today.weekday() - want) % 7 or 7)
    m = DATE.search(q)
    if day is None and m:
        year = int(m.group(3) or today.year)
        try:
            day = dt.date(year + 2000 if year < 100 else year, int(m.group(2)), int(m.group(1)))
            if m.group(3) is None and day > today:
                day = day.replace(year=day.year - 1)
        except ValueError:
            return None
    if day is None:
        return None
    start = dt.datetime.combine(day, dt.time())
    return start, start + dt.timedelta(days=1)


def _around(moment: dt.datetime, now: dt.datetime, midnight: dt.datetime, french: bool) -> Window:
    """What was going on at a moment: half an hour on each side."""
    day = "" if moment.date() == midnight.date() else ("hier " if french else "yesterday ") if moment.date() == (midnight - dt.timedelta(days=1)).date() else f"{moment:%d/%m} "
    return Window(moment - AROUND, min(moment + AROUND, now), f"{day}{'vers' if french else 'around'} {moment:%H:%M}")


EARLIER = re.compile(r"\b(hour|day|week|month|period|heure|jour|semaine|mois|periode)s? (?:just )?(?:before|earlier|d'avant|avant|precedente?|plus tot)\b|"
                     r"\b(?:previous|preceding|prior|precedente?) (hour|day|week|month|period|heure|jour|semaine|mois|periode)\b")
SPAN = {"hour": 60, "heure": 60, "day": 1440, "jour": 1440, "week": 10080, "semaine": 10080, "month": 43200, "mois": 43200}


def earlier(question: str, last: Window, french: bool = False) -> Window | None:
    """(0.15.0) "and the week before?" after an answer: the period before the one it was about; None: nothing like it is asked."""
    m = EARLIER.search(" ".join(norm((question or "").replace("’", "'")).split()))
    if m is None:
        return None
    length = last.end - last.start
    unit = dt.timedelta(minutes=SPAN.get(m.group(1) or m.group(2), 0)) or length
    start, end = (last.start - unit, last.start) if unit >= length else (last.start - unit, last.end - unit)
    return Window(start, end, dated(start, end, french))


_DATE = r"(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})/(\d{1,2})(?:/(\d{4}))?|(?:\w{3,9}\.? )?(\d{1,2}) ([a-zéû]{3,9})\.?(?: (\d{4}))?)(?:[ t]+(\d{1,2}):(\d{2})(?::\d{2})?)?"
SPAN_WRITTEN = re.compile(_DATE + r"\s*(?:to|au|a|until|/|-|–)\s*" + _DATE, re.I)


def written(text: str, about: Window, now: dt.datetime, french: bool = False) -> Window:
    """(0.15.0) A period the LLM writes for a reading. It was given the one of the question by its dates, and writes them back in its
    own way ("23/09 to 24/09", which a person would mean as two whole days): the same dates are that same period."""
    m = SPAN_WRITTEN.search(norm(text or ""))
    if m:
        def day(at: int, clock: dt.datetime) -> tuple[bool, dt.datetime | None]:
            g = m.groups()[at:at + 11]
            month = int(g[1] or g[4] or 0) or next((i for i, names in enumerate(MONTHS, 1) if any(norm(n)[:3] == (g[7] or "")[:3] for n in names)), 0)
            try:
                d = dt.datetime(int(g[0] or g[5] or g[8] or clock.year), month, int(g[2] or g[3] or g[6]), int(g[9] or 0), int(g[10] or 0))
            except (TypeError, ValueError):
                return False, None
            return g[9] is not None, d
        (at_a, a), (at_b, b) = day(0, about.start), day(11, about.end)
        if a and b:
            if (a if at_a else a.date()) == (about.start.replace(second=0) if at_a else about.start.date()) and \
                    (b if at_b else b.date()) == (about.end.replace(second=0) if at_b else about.end.date()):
                return about
            if at_a and at_b and a < b:
                return Window(a, min(b, now), dated(a, min(b, now), french)) if a < now else about
    return read(text, now, french) or about


def with_year(label: str, end: dt.datetime, now: dt.datetime) -> str:
    """(0.19.0) "Thursday 25 December 2025", "01/12 to 31/12 (2025)": a period of another year says which one."""
    if end > dt.datetime(now.year, 1, 1) or f"{end.year}" in label or not re.search(r"\d", label):
        return label
    year = (end - dt.timedelta(seconds=1)).year
    return f"{label} ({year})" if re.search(r"\d$", label) else f"{label} {year}"


_NO_ARTICLE = ((re.compile(r"(?<!\bla )(?<!\bcette )(?<!\bune )\b(semaine|nuit|journ[e\u00e9]e|matin[e\u00e9]e|soir[e\u00e9]e|ann[e\u00e9]e)(?= (?:derni[e\u00e8]re|pass[e\u00e9]e|pr[e\u00e9]c[e\u00e9]dente|d['\u2019]avant)\b)", re.I), r"la \1"),
               (re.compile(r"(?<!\ble )(?<!\bce )(?<!\bau )(?<!\bdu )(?<!\bun )\b(mois|trimestre|week-?end)(?= (?:dernier|pass[e\u00e9]|pr[e\u00e9]c[e\u00e9]dent|d['\u2019]avant)\b)", re.I), r"le \1"))


def with_article(plain: str) -> str:
    """(0.21.0) "nuit derniere", "mois dernier" typed without their article: with it, as every rule reads them."""
    for rx, whole in _NO_ARTICLE:
        plain = rx.sub(whole, plain)
    return plain


def read(question: str, now: dt.datetime, french: bool = False) -> Window | None:
    """The period the question names, None when it names none."""
    w = _read(with_article(question or ""), now, french)
    return w if w is None or not re.match(r"\w+ \d{1,2} \w+$|\d\d/\d\d", w.label) else replace(w, label=with_year(w.label, w.end, now))


SOME_HOURS = re.compile(r"\b(?:(?:outside|during|in|within|out of|apart from|en|hors|pendant|durant|aux) )?(?:les |des |the |our |nos )?(?:(?:normal |usual )?(?:working|business|office|opening) hours|heures (?:ouvr[e\u00e9]e?s|ouvrables|de bureau|de travail|"
                        r"d['\u2019]ouverture)|jours ouvr[e\u00e9]s|(?:working|business|week) ?days(?: only)?|(?:every|each) (?:weekday|weekend|night|morning|evening)|(?:chaque|tous les|toutes les) (?:nuits?|matins?|soirs?|week-?ends?))\b", re.I)


def only_now(question: str, w: Window) -> bool:
    """(0.20.0) "Right now", "currently", and no other period: for what is still open or running, those that are so now, whenever they began."""
    return w.label in ("last hour", "derni\u00e8re heure") and NOW.search(norm(question or "")) is not None and not any(rx.search(norm(question)) for rx in (*LAST_N, LAST_1))


def _read(question: str, now: dt.datetime, french: bool) -> Window | None:
    from supagent.knowledge.period import period_window

    now = now.replace(second=0, microsecond=0)
    question = question or ""
    if (m := IN_THE.search(question)) and (w := _read(f"{question[:m.start()]} {question[m.end():]}", now, french)) is not None:
        return w
    if not any(rx.search(norm(question)) for rx in PART) and (m := THE_PART.search(question)) and _read(f"{question[:m.start()]} {question[m.end():]}", now, french) is None:
        question = THE_PART.sub(lambda m: f"this {m.group(1)}", question)
    question = OF_THE.sub(lambda m: OF_THE_SAID[next(x for x in m.groups() if x).lower()], question)      # (0.19.0) "now and the peak of the week": the week, whose last value is now
    q = with_article(_GOES_ON.sub(r"\1", " ".join(norm((question or "").replace("’", "'")).split())))
    midnight = dt.datetime.combine(now.date(), dt.time())
    say = (lambda en, fr: fr if french else en)
    m = next((m for m in (rx.search(q) for rx in AGO) if m), None)
    if m:                                                                      # "2 hours ago": that moment; "3 days ago": that day
        n = int(m.group(1)) if m.group(1).isdigit() else NUMBER.get(m.group(1), 1)
        span = dt.timedelta(minutes=min(max(1, n) * (UNITS.get(m.group(2)) or UNITS.get(m.group(2).rstrip("s")) or 60), MAX_DAYS * 1440))
        if span < dt.timedelta(days=1):
            return Window(now - span, now, _since_time(now - span, midnight, french)) if SINCE_ANY.search(q) else _around(now - span, now, midnight, french)
        day = midnight - dt.timedelta(days=span.days)
        return Window(day, day + dt.timedelta(days=1), say("yesterday", "hier") if span.days == 1 else dated(day, day + dt.timedelta(days=1), french))
    if MIDNIGHT.search(q) and now > midnight:
        return Window(midnight, now, say("since midnight", "depuis minuit"))
    if WEEKEND.search(q):                                                      # the one going on, else the last one
        saturday = midnight - dt.timedelta(days=(now.weekday() - 5) % 7)
        return Window(saturday, min(saturday + dt.timedelta(days=2), now), dated(saturday, saturday + dt.timedelta(days=2), french))
    for rx in LAST_N:
        m = rx.search(q)
        if m:
            n = int(m.group(1)) if m.group(1).isdigit() else NUMBER.get(m.group(1), 1)
            unit = m.group(2)
            minutes = UNITS.get(unit) or UNITS.get(unit.rstrip("s")) or 60
            if rx is LAST_N[2] and unit == "h" and 6 <= n <= min(11, now.hour):      # "depuis 8h", asked at 15:00: since eight o'clock
                break
            span = min(max(1, n) * minutes, MAX_DAYS * 1440)
            names = {1: ("minute", "minute"), 60: ("hour", "heure"), 1440: ("day", "jour"), 10080: ("week", "semaine"),
                     43200: ("month", "mois")}[minutes]
            s = "s" if n > 1 else ""
            fr_s = "" if names[1] == "mois" else s
            fem = "" if names[1] in ("jour", "mois") else "e"        # derniers jours, dernières heures
            word = f"derni{'è' if fem else 'e'}r{fem}{s}"
            return Window(now - dt.timedelta(minutes=span), now,
                          say(f"last {n} {names[0]}{s}" if n > 1 else f"last {names[0]}", f"{n} {word} {names[1]}{fr_s}" if n > 1 else f"{word} {names[1]}"))
    m = LAST_1.search(q)
    if m:
        unit = m.group(1) or {"heure": "hour", "journee": "day", "minute": "minute"}[m.group(2)]
        span = {"hour": 60, "day": 1440, "minute": 5}[unit]
        return Window(now - dt.timedelta(minutes=span), now, say(f"last {unit}", {"hour": "dernière heure", "day":
                      "dernières 24 heures", "minute": "5 dernières minutes"}[unit]))
    days = period_window(re.sub(r"\bd['’]\s?(?=hier|avant|aujourd)", "de ", question or ""), now.date()) or _day_named(q, now.date())
    since = SINCE_DAY.search(q) is not None
    base = days[0] if days and (days[1] - days[0]).days == 1 else midnight
    m = BETWEEN.search(q)
    if m and (":" in m.group(0) or "h" in re.sub(r"[a-z]{2,}", "", m.group(0)) or m.group(3) or m.group(6)):
        a, b = _hour(m.group(1), m.group(2), m.group(3) or m.group(6)), _hour(m.group(4), m.group(5), m.group(6))
        if a and b and a != b:
            start, end = dt.datetime.combine(base.date(), a), dt.datetime.combine(base.date(), b)
            if end < start:
                end += dt.timedelta(days=1)
            if start < now:
                return Window(start, min(end, now), dated(start, min(end, now), french))
    m = SINCE_AT.search(q)
    if m and days and (days[1] - days[0]).days == 1 and (m.group(2) or m.group(3) or "h" in m.group(0).split()[-1]):      # "since Monday 14h"
        a = _hour(m.group(1), m.group(2), m.group(3))
        if a and dt.datetime.combine(days[0].date(), a) < now:
            start = dt.datetime.combine(days[0].date(), a)
            return Window(start, now, _since_time(start, midnight, french))
    m = SINCE.search(q)
    if m and (m.group(2) or m.group(3) or "h" in m.group(0).split()[-1]):
        a = _hour(m.group(1), m.group(2), m.group(3))
        if a:
            start = dt.datetime.combine(base.date(), a)
            start -= dt.timedelta(days=1) if start >= now else dt.timedelta()
            return Window(start, now, say(f"since {start:%H:%M}", f"depuis {start:%H:%M}"))
    m = AT.search(q)
    if m and (m.group(2) or m.group(3) or "h" in m.group(0).split()[-1]):       # (a number alone is no time: "at 5 servers")
        a = _hour(m.group(1), m.group(2), m.group(3))
        if a:
            moment = dt.datetime.combine(base.date(), a)
            moment -= dt.timedelta(days=1) if moment >= now and base == midnight else dt.timedelta()
            if moment < now:
                return _around(moment, now, midnight, french)
    if SINCE_ANY.search(q):                                                    # "since this morning": until now, not until noon
        for rx, hours, en, fr in ((MORNING, 5, "this morning", "ce matin"), (AFTERNOON, 12, "this afternoon", "cet après-midi"),
                                  (EVENING, 18, "this evening", "ce soir"), (NIGHT, -2, "last night", "cette nuit")):
            if rx.search(q) and now - midnight > dt.timedelta(hours=hours):
                return Window(midnight + dt.timedelta(hours=hours), now, say(f"since {en}", f"depuis {fr}"))
    if MORNING.search(q):
        end = min(now, midnight + dt.timedelta(hours=12))
        if end - midnight >= dt.timedelta(hours=1):
            return Window(midnight + dt.timedelta(hours=min(5, max(0, now.hour - 1))), end, say("this morning", "ce matin"))
    for rx, hour, en, fr in ((AFTERNOON, 12, "this afternoon", "cet après-midi"), (EVENING, 18, "this evening", "ce soir")):
        start = midnight + dt.timedelta(hours=hour)
        if rx.search(q) and now - start >= dt.timedelta(minutes=30):      # (asked before it began: the night before, or the last hours)
            return Window(start, min(now, midnight + dt.timedelta(hours=18)) if hour == 12 else now, say(en, fr))
    m = next((m for m in (rx.search(q) for rx in PART) if m), None)
    if m and days and (days[1] - days[0]).days == 1:                          # "yesterday evening", "lundi matin"
        w = m.group(1)
        a, b, en, fr = PARTS["morning" if w[0] == "m" else "afternoon" if w[0] == "a" else "evening" if w[0] in "es" else "night"]
        start, end = days[0] + dt.timedelta(hours=a), days[0] + dt.timedelta(hours=b)
        if start < now:
            day = days[0] == midnight - dt.timedelta(days=1)
            if since:
                return Window(start, now, _since(start, midnight, french, fr if french else en))
            return Window(start, min(end, now), say(f"yesterday {en}", f"hier {fr}") if day and en != "night" else
                          say("last night", "la nuit dernière") if day else dated(days[0], days[1], french, fr if french else en))
    if NIGHT.search(q):
        end = midnight + dt.timedelta(hours=7)
        return Window(midnight - dt.timedelta(hours=2), min(end, now), say("last night", "cette nuit"))
    if days and (days[1] - days[0]).days <= MAX_DAYS and days[0] < now:
        start, end = days
        if since and start != midnight and now - start <= dt.timedelta(days=MAX_DAYS):
            return Window(start, now, _since(start, midnight, french))
        if start == midnight:
            return Window(start, now, say("today", "aujourd'hui")) if now - start >= dt.timedelta(minutes=30) else \
                Window(now - dt.timedelta(hours=1), now, say("last hour", "dernière heure"))
        this = re.search(r"\b(?:this (week|month)|(?:cette (semaine)|ce (mois)))\b(?! (?:last|before|derni|d'avant))", q)      # (0.19.0) not "21/09 to 27/09" on the 24th
        if this and start <= now < end:
            return Window(start, now, say(*{"week": ("this week", "cette semaine"), "semaine": ("this week", "cette semaine")}.get(this.group(1) or this.group(2) or this.group(3), ("this month", "ce mois-ci"))))
        label = say("yesterday", "hier") if start == midnight - dt.timedelta(days=1) and (end - start).days == 1 else dated(start, end, french)
        return Window(start, min(end, now), label)
    if TODAY.search(q) and now - midnight >= dt.timedelta(minutes=30):
        return Window(midnight, now, say("today", "aujourd'hui"))
    if NOW.search(q):
        return Window(now - dt.timedelta(hours=1), now, say("last hour", "dernière heure"))
    if ORDINARILY.search(q):                                                   # "how long does it take normally?": of a month, not of a day that is not over
        return Window(now - dt.timedelta(days=30), now, say("last 30 days", "30 derniers jours"))
    return None


def default(now: dt.datetime, french: bool = False) -> Window:
    now = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)      # the same period for 5 minutes: a
    return Window(now - dt.timedelta(hours=24), now, "dernières 24 heures" if french else "last 24 hours", named=False)   # follow-up finds what was read
