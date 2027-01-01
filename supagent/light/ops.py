"""(0.19.0) The questions that no single number answers: since when, the last time, which ones several times, which ones did not run, why, when will it
be full. The LLM (or the words of the question) only says which one is asked, and of which records; what is read, the arithmetic and the sentences are
the code's. An operation that cannot be done on a source says so: another figure is never given in its place."""

from __future__ import annotations

import datetime as dt
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any

from superset import db

from supagent.knowledge.words import norm
from supagent.light import asking, finder, form, hosts, resources
from supagent.light import measures as M
from supagent.light import window as W
from supagent.light.entities import PORT
from supagent.light.reading import NAMELESS, ODD, Line, Reading, Shared, first_of, judge, said_by
from supagent.light.window import DAYS, Window, dated

SHORT, LONG = 35, 400                                        # days looked back for a beginning: first a month, then what is kept
LEVEL = 14                                                   # days whose hours are read, to know when a level left its usual
SHOWN = 15                                                   # lines of a table
NAMES = 5000                                                 # names read to know which ones are missing
BEFORE = 7                                                   # days before, to know which names are expected
JUMP = 1.5                                                   # a level is another one from this ratio
CAUSES, PLACES = 3, 4                                        # fields that say a cause, a place, read for "why"
SOON = 120                                                   # days past which a limit is too far to be said as a date


@dataclass
class Found:
    """What an operation gives: the sentences, the whole table, what was read, over which dates."""
    text: str
    readings: list[Reading] = field(default_factory=list)
    table: dict[str, Any] = field(default_factory=dict)
    window: Window | None = None
    queries: list[str] = field(default_factory=list)          # those of the splits: in the steps, not in the line of the sources
    partly: bool = False                                     # some of what it needed was not read
    of_what: bool = False                                    # (0.19.1) "since when?" of a state that is as usual: of which of its figures?


_SAY = {
    "also by": (", also by {what}", ", aussi par {what}"),
    "none kept": ("**None**: no {what} in what is kept, since {first} ({n} days).", "**Aucun** : pas de {what} dans ce qui est conserv\u00e9, depuis le {first} ({n} jours)."),
    "not now": ("**Not at the moment**: the last {what} are of **{last}** ({n} that day). They had started on {start}.",
                "**Plus en ce moment** : les derniers {what} sont du **{last}** ({n} ce jour-l\u00e0). Ils avaient commenc\u00e9 le {start}."),
    "since oldest": ("**Since the oldest record that is kept, {first}**: there were {what} on every day since ({n} days). It may have begun before.",
                     "**Depuis le plus ancien enregistrement conserv\u00e9, {first}** : il y a eu des {what} tous les jours depuis ({n} jours). Cela a pu commencer avant."),
    "since": ("**Since {first}**: the first {what} of an unbroken run of {n} days. None on the day before.", "**Depuis {first}** : les premiers {what} d\u2019une suite de {n} jours sans interruption. Aucun la veille."),
    "since today": ("**Since {first}**: none on the days before.", "**Depuis {first}** : aucun les jours pr\u00e9c\u00e9dents."),
    "steady": ("The level has not changed: about **{a}** a day.", "Le niveau n\u2019a pas chang\u00e9 : environ **{a}** par jour."),
    "jumped": ("**The level changed on {when}**: about {a} a day before, about **{b}** a day since.", "**Le niveau a chang\u00e9 le {when}** : environ {a} par jour avant, environ **{b}** par jour depuis."),
    "level since": ("**Since {a}**: {what} left its usual level. {v} at the {most}, usually {u} at that hour.", "**Depuis le {a}** : {what} n\u2019est plus \u00e0 son niveau habituel. {v} au {most}, d\u2019habitude {u} \u00e0 cette heure."),
    "level was": ("**Not at the moment**: {what} is back at its usual level, {now}. The last time it was not: from **{a}** to **{b}**, {v} at the {most}, usually {u} at that hour.",
                  "**Plus en ce moment** : {what} est revenu \u00e0 son niveau habituel, {now}. La derni\u00e8re fois : du **{a}** au **{b}**, {v} au {most}, d\u2019habitude {u} \u00e0 cette heure."),
    "stays": ("**Which ones are still {state} is not known**: this source writes a line at each change of status, and the line {state} stays after the end. Below is the number of these lines.",
              "**Lesquels sont encore {state}, on ne le sait pas** : cette source \u00e9crit une ligne \u00e0 chaque changement d\u2019\u00e9tat, et la ligne {state} reste apr\u00e8s la fin. Voici le nombre de ces lignes."),
    "answers": ("**{name} answers as usual**, since {a} at least.", "**{name} r\u00e9pond comme d\u2019habitude**, depuis le {a} au moins."),
    "level same": ("**It has not changed**: {what} is at its usual level, about **{u}**, since {a} at least.", "**Pas de changement** : {what} est \u00e0 son niveau habituel, environ **{u}**, depuis le {a} au moins."),
    "most": ("most", "plus"), "least": ("least", "moins"),
    "last": ("**The last time: {when}** ({ago}). {n} that day.", "**La derni\u00e8re fois : {when}** ({ago}). {n} ce jour-l\u00e0."),
    "oldest": ("**The oldest one: {when}** ({ago}). {n} in all.", "**Le plus ancien : {when}** ({ago}). {n} en tout."),
    "first": ("**The first one: {when}**{who}. {n} in all, {period}.", "**Le premier : {when}**{who}. {n} en tout, {period}."),
    "at the same": ("{n} more at the same moment", "{n} de plus au m\u00eame moment"),
    "peak rate": ("**{v} per {unit}** at the peak: {n} {what} in the minute of **{at}**. On average **{mean} per {unit}**, {when}.", "**{v} par {unit}** au pic : {n} {what} dans la minute de **{at}**. En moyenne **{mean} par {unit}**, {when}."),
    "in the busiest": ("The peak was looked for in the three busiest hours.", "Le pic a \u00e9t\u00e9 cherch\u00e9 dans les trois heures les plus charg\u00e9es."),
    "often": ("**{part}% of the time**: {v} of {all}, on {n} of {of} days, {when}. The last time: {last}, {m} that day.", "**{part} % du temps** : {v} sur {all}, {n} jours sur {of}, {when}. La derni\u00e8re fois : {last}, {m} ce jour-l\u00e0."),
    "often days": ("**On {n} of {of} days**, {when}: {v} in all. The last time: {last}, {m} that day.", "**{n} jours sur {of}**, {when} : {v} en tout. La derni\u00e8re fois : {last}, {m} ce jour-l\u00e0."),
    "often none": ("**Never**, {when}: none on the {of} days that have records.", "**Jamais**, {when} : aucun sur les {of} jours qui ont des enregistrements."),
    "time between": ("{what}, {how} time from {a} to {b}", "{what}, dur\u00e9e {how} de {a} \u00e0 {b}"),
    "time between note": ("Of those that are {b}: the others have no end yet.", "De ceux qui ont \u00ab {b} \u00bb : les autres n\u2019ont pas encore de fin."),
    "mean avg": ("average", "moyenne"), "mean max": ("longest", "la plus longue"), "mean min": ("shortest", "la plus courte"), "mean median": ("median", "m\u00e9diane"), "mean p95": ("p95", "p95"),
    "no hour": ("**The hour is not known**: nothing that was read here says when it {verb}. What can be read about it:", "**L\u2019heure n\u2019est pas connue** : rien de ce qui a \u00e9t\u00e9 lu ici ne dit quand c\u2019est {verb}. Ce qui peut \u00eatre lu :"),
    "hour states": (" Its {field}: {what}.", " Son {field} : {what}."), "hour last state": (" (the last one: **{v}**)", " (le dernier : **{v}**)"),
    "hour not today": ("**Nothing today yet.** The last one:", "**Rien encore aujourd\u2019hui.** Le dernier :"),
    "hour yes": ("**Yes.**", "**Oui.**"), "hour no": ("**No.**", "**Non.**"),
    "list having": ("**The last {n} that have {field}, one by one**:", "**Les {n} derniers qui ont {field}, un par un** :"),
    "list these": ("**The last {n}, one by one**:", "**Les {n} derniers, un par un** :"),
    "list new": ("**The last {n} {what}**, the newest first:", "**Les {n} derniers {what}**, le plus r\u00e9cent d\u2019abord :"),
    "list old": ("**The {n} oldest {what}**, the oldest first:", "**Les {n} plus anciens {what}**, le plus ancien d\u2019abord :"),
    "list big": ("**The {n} {what} with the highest {number}**:", "**Les {n} {what} en t\u00eate, par {number}** :"),
    "list low": ("**The {n} {what} with the lowest {number}**:", "**Les {n} {what} en bas, par {number}** :"),
    "list all": ("**Only {n} {what}**, no more were found:", "**Seulement {n} {what}**, il n\u2019y en a pas d\u2019autres :"),
    "list days": ("Their dates have no hour: the order within one day is not known.", "Leurs dates n\u2019ont pas d\u2019heure : l\u2019ordre dans une m\u00eame journ\u00e9e n\u2019est pas connu."),
    "list when": ("when", "quand"),
    "cannot listed": ("**The records themselves cannot be listed from this source**: here are its figures.", "**Les enregistrements eux-m\u00eames ne peuvent pas \u00eatre list\u00e9s depuis cette source** : voici ses chiffres."),
    "cannot at_hour": ("**The hour cannot be read from this source**: the date that would say it is a day without an hour. Here are its figures.", "**L\u2019heure ne peut pas \u00eatre lue dans cette source** : la date qui la dirait est un jour sans heure. Voici ses chiffres."),
    "day at": ("{day} at {at}", "{day} \u00e0 {at}"),
    "hour one": ("**{what}: {verb} on {when}**", "**{what} : {verb} le {when}**"),
    "hour latest": (", the last of the {n}{who}", ", le dernier des {n}{who}"),
    "hour first": (", the first of the {n}{who}", ", le premier des {n}{who}"),
    "hour usual": (" Usually at about {at}{more}.", " D\u2019habitude vers {at}{more}."),
    "hour gap": (": **{d}**", " : **{d}**"),
    "hour apart": ("{d} later than usual", "{d} plus tard que d\u2019habitude"),
    "hour early": ("{d} earlier than usual", "{d} plus t\u00f4t que d\u2019habitude"),
    "hour open": (" {n} of them: not {verb} yet.", " {n} d\u2019entre eux : pas encore {verb}."),
    "hour none": ("**{what}: not {verb} yet**, none of the {n}.", "**{what} : pas encore {verb}**, aucun des {n}."),
    "hour rule": ("**{what}: usual {verb} at about {at}** ({n} days)", "**{what} : {verb} d\u2019habitude vers {at}** ({n} jours)"),
    "hour between": (", between {a} and {b} on most days", ", entre {a} et {b} la plupart des jours"),
    "hour last": (" The last one: {when}.", " Le dernier : {when}."),
    "hour of": ("{what} of {day}", "{what} du {day}"),
    "hour so far": ("so far", "jusqu\u2019ici"),
    "hour not over": ("**{what}: still going on**, {have} of the {n} {verb} so far, the last one on {when}.", "**{what} : toujours en cours**, {have} sur {n} {verb} jusqu\u2019ici, le dernier le {when}."),
    "hour few": ("**{what}: no usual hour yet**: too few days of it.", "**{what} : pas encore d\u2019heure habituelle** : trop peu de jours."),
    "hour all day": ("**{what}: no usual hour**, they come all day long.", "**{what} : pas d\u2019heure habituelle**, il en arrive toute la journ\u00e9e."),
    "hour days": ("**{what}: {verb} between {a} and {b}**, day by day.", "**{what} : {verb} entre {a} et {b}**, jour par jour."),
    "cannot how_often": ("**How often cannot be read from this source**: here are its figures.", "**La fr\u00e9quence ne peut pas \u00eatre lue dans cette source** : voici ses chiffres."),
    "cannot of_last": ("**The last one alone cannot be read from this source**: here are its figures.", "**Le dernier seul ne peut pas \u00eatre lu dans cette source** : voici ses chiffres."),
    "cannot at_peak": ("**The peak cannot be read from this source**: here are its figures.", "**Le pic ne peut pas \u00eatre lu dans cette source** : voici ses chiffres."),
    "cannot first_time": ("**The oldest one cannot be read from this source**: here are its figures.", "**Le plus ancien ne peut pas \u00eatre lu dans cette source** : voici ses chiffres."),
    "last hour": ("**The last time: {when}, between {a} and {b}**. {n} that day.", "**La derni\u00e8re fois : {when}, entre {a} et {b}**. {n} ce jour-l\u00e0."),
    "last ones": ("**{n} have the same last date, {when}** ({ago}): {names}.", "**{n} ont la m\u00eame derni\u00e8re date, {when}** ({ago}) : {names}."),
    "of last": ("**{v}**: {what} of the last one, {name}, {when} ({ago}).", "**{v}** : {what} du dernier, {name}, {when} ({ago})."),
    "of last alone": ("**{v}**: {what} of the last one, {when} ({ago}).", "**{v}** : {what} du dernier, {when} ({ago})."),
    "of last ones": ("The last ones came {when} ({ago}): {what} {some}.", "Les derniers sont arriv\u00e9s {when} ({ago}) : {what} {some}."),
    "last of": ("**The last one is of {name}: {when}** ({ago}).", "**Le dernier est de {name} : {when}** ({ago})."),
    "repeated": ("**{n}** of {of} {by} with {what}, {when}, have **{times}**.", "**{n}** {by} sur {of} avec des {what}, {when}, en ont **{times}**."),
    "repeated none": ("**None**: no {by} has {times} {what}, {when}. The most is **{v}**, for {name}.", "**Aucun** : pas de {by} avec {times} {what}, {when}. Le maximum est **{v}**, pour {name}."),
    "over": ("more than {n}", "plus de {n}"), "at least": ("at least {n}", "au moins {n}"),
    "nothing": ("**None**: no {what}, {when}.", "**Aucun** : pas de {what}, {when}."),
    "missing": ("**{n}** {by} with no {what}, {when}, though they had some {before}: {names}.", "**{n}** {by} sans {what}, {when}, alors qu\u2019ils en avaient {before} : {names}."),
    "missing none": ("**None is missing**: the {n} names ({by}) that had records {before} all have some, {when}.", "**Il n\u2019en manque aucun** : les {n} noms ({by}) qui avaient des enregistrements {before} en ont tous, {when}."),
    "irregular": ("Not every day before, and none {when}: {names}.", "Pas tous les jours avant, et aucun {when} : {names}."),
    "most days": ("on most of the {n} days before, at the same hours", "la plupart des {n} jours pr\u00e9c\u00e9dents, aux m\u00eames heures"),
    "on": ("{when}", "{when}"), "seen": ("seen before", "vu avant"), "of days": ("{n} of {of} days", "{n} jours sur {of}"), "last day": ("last on", "vu le"),
    "why total": ("**{v}** {what}, {when}", "**{v}** {what}, {when}"), "why usual": ("usually {u}: {verdict}", "d\u2019habitude {u} : {verdict}"),
    "few more": ("a few more, and such small numbers vary", "un peu plus, et de si petits nombres varient"),
    "normal": ("nothing unusual", "rien d\u2019inhabituel"), "more": ("**{by}**, more than usual", "**{by}**, plus que d\u2019habitude"), "less": ("{by}, less than usual", "{by}, moins que d\u2019habitude"),
    "stands out": ("**What stands out**: {what}.", "**Ce qui ressort** : {what}."),
    "rose": ("{field} **{name}**, {v} instead of about {u}", "{field} **{name}**, {v} au lieu d\u2019environ {u}"),
    "holds": ("{field} **{name}** has {part}% of them", "{field} **{name}** en a {part} %"),
    "rate": ("{field} **{name}** fails more often: {a}% of its records, {b}% for all", "{field} **{name}** \u00e9choue plus souvent : {a} % de ses enregistrements, {b} % pour l\u2019ensemble"),
    "spread": ("**Nothing stands out**: they are spread over all the causes and all the places as usual. No single cause explains them.",
               "**Rien ne ressort** : ils sont r\u00e9partis comme d\u2019habitude sur toutes les causes et tous les endroits. Aucune cause seule ne les explique."),
    "spread places": ("**Nothing stands out**: they are spread as usual.", "**Rien ne ressort** : ils sont r\u00e9partis comme d\u2019habitude."),
    "no cause": ("No field of this source says a cause: only where they happen can be said.", "Aucun champ de cette source ne dit une cause : on ne peut dire que l\u2019endroit."),
    "more names": ("{n} more", "{n} de plus"), "empty": ("(empty)", "(vide)"),
    "full none": ("**None will reach {limit} {horizon}**, at the pace of the last {days} days.", "**Aucun n\u2019atteindra {limit} {horizon}**, au rythme des {days} derniers jours."),
    "full some": ("**{n} will reach {limit} {horizon}**, at the pace of the last {days} days: {names}.", "**{n} atteindront {limit} {horizon}**, au rythme des {days} derniers jours : {names}."),
    "full first": ("The first one: **{name}**, in about **{in_days}** (around {date}): {v} now, {by} a day.", "Le premier : **{name}**, dans environ **{in_days}** (vers le {date}) : {v} maintenant, {by} par jour."),
    "full far": ("None grows fast enough to reach it within {n} days.", "Aucun n\u2019augmente assez vite pour l\u2019atteindre d\u2019ici {n} jours."),
    "was near": ("But it was already close to it in these {days} days: {what}.", "Mais il en a d\u00e9j\u00e0 \u00e9t\u00e9 proche pendant ces {days} jours : {what}."),
    "empty far": ("None falls fast enough to be empty within {n} days.", "Aucun ne baisse assez vite pour \u00eatre vide d\u2019ici {n} jours."),
    "lowest": ("The lowest now: **{name}**, {v}.", "Le plus bas maintenant : **{name}**, {v}."),
    "full now": ("Already there: {names}.", "D\u00e9j\u00e0 atteint : {names}."),
    "highest": ("The highest now: **{name}**, {v}.", "Le plus haut maintenant : **{name}**, {v}."),
    "soon": ("soon", "bient\u00f4t"), "within": ("within {n} days", "d\u2019ici {n} jours"), "pace": ("a day", "par jour"), "reached in": ("reached in", "atteint dans"), "now": ("now", "maintenant"), "days": ("{n} days", "{n} jours"), "ago": ("{t} ago", "il y a {t}"),
    "day": ("{n} day", "{n} jour"), "a day": ("day", "jour"), "how many": ("how many", "nombre"), "when": ("last time", "derni\u00e8re fois"), "part": ("part", "part"), "usual": ("usually", "d\u2019habitude"),
    "of limit": ("{what}, % of {name}", "{what}, en % de {name}"),
    "no limit": ("**I do not know the limit of {what}**, so I cannot say when it is reached. Say it in the question, for example \u201cwhen will it reach 1000?\u201d.",
                 "**Je ne connais pas la limite de {what}**, je ne peux donc pas dire quand elle est atteinte. Dites-la dans la question, par exemple \u00ab quand atteindra-t-il 1000 ? \u00bb."),
    "cannot since_when": ("**When it began cannot be read from this source**: here are its figures.", "**Le d\u00e9but ne peut pas \u00eatre lu dans cette source** : voici ses chiffres."),
    "cannot last_time": ("**The last time cannot be read from this source**: here are its figures.", "**La derni\u00e8re fois ne peut pas \u00eatre lue dans cette source** : voici ses chiffres."),
    "cannot repeated": ("**Which ones, several times, cannot be said**: nothing in this source names them. Here is the total.", "**Impossible de dire lesquels, plusieurs fois** : rien dans cette source ne les nomme. Voici le total."),
    "cannot stopped": ("**Which ones are missing cannot be said**: nothing in this source names them. Here is the total.", "**Impossible de dire lesquels manquent** : rien dans cette source ne les nomme. Voici le total."),
    "cannot why": ("**The cause cannot be read from this source**: here are its figures.", "**La cause ne peut pas \u00eatre lue dans cette source** : voici ses chiffres."),
    "cannot forecast": ("**There is not enough history to say when**: here are the figures.", "**Pas assez d\u2019historique pour dire quand** : voici les chiffres."),
    "names": ("ones", "\u00e9l\u00e9ments"), "cut": ("There are more than {n} names: the others were not read.", "Il y a plus de {n} noms : les autres n\u2019ont pas \u00e9t\u00e9 lus."),
    "open": ("The period is not over: what usually comes later is not counted as missing.", "La p\u00e9riode n\u2019est pas finie : ce qui vient d\u2019habitude plus tard n\u2019est pas compt\u00e9 comme manquant."),
}


def told(key: str, french: bool, **kw: Any) -> str:
    return _SAY[key][int(french)].format(**kw)


def day_of(at: dt.datetime, french: bool, hour: bool = False) -> str:
    return f"{DAYS[at.weekday()][int(french)][:3]} {at:%d/%m/%Y}" + (f" {at:%H:%M}" if hour else "")


def since(at: dt.datetime, now: dt.datetime, french: bool) -> str:
    """(0.19.1) "3 hours ago"; of a date without hours, "yesterday": never "47 hours ago"."""
    if at.time() == dt.time() and (n := (now.date() - at.date()).days) < 2:
        return ("hier" if french else "yesterday") if n == 1 else ("aujourd'hui" if french else "today")
    return told("ago", french, t=ago(now - at, french))


def ago(long: dt.timedelta, french: bool) -> str:
    m = max(0, int(long.total_seconds() // 60))
    if m < 120:
        return f"{m} minutes"
    if m < 48 * 60:
        return f"{m // 60} {'heures' if french else 'hours'}"
    return told("days", french, n=m // 1440)


def _records(measure: tuple) -> tuple[int, list[str], dict[str, Any]]:
    """The records a figure is about, counted: the failed ones of "the failure rate" too."""
    from supagent.light.measures import form_of

    ident, by, how = measure
    how = form_of(how)
    keep = {k: v for k, v in how.items() if k in ("among", "resource", "way", "free", "title", "of", "labels", "moment", "dated_by", "there", "listed", "show")}
    agg = how.get("agg") if how.get("agg") in ("avg", "sum", "max", "min", "p95", "median", "usage", "resource", "per_second") else "count"
    return int(ident), list(by or []), {**keep, "agg": agg, "only": [*(how.get("only") or []), *(how.get("part") or [])], "part": [], "all": True}


def _counts(measure: tuple) -> bool:
    return _records(measure)[2]["agg"] in ("count", "sum")


def read(username: str, measures: list[tuple], plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """What the operation of the plan says. None: it cannot be done on this source (the caller says so)."""
    from supagent.light import hours, listed

    work = {"at_hour": hours.read, "listed": listed.read, "since_when": since_when, "last_time": last_time, "first_time": first_time, "at_peak": at_peak, "of_last": of_last, "how_often": how_often, "repeated": repeated, "stopped": stopped, "why": why, "forecast": forecast}.get(plan.asks)
    if work is None or not measures:
        return None
    measure = _records(measures[0])
    whose = [v for x in shared.where.values() if norm(v := PORT.sub("", str(x))) not in norm(plan.names[0] if plan.names else "")]
    plan.names = [_called(plan.names[0] if plan.names else "", measure, plan.french) + (f" ({', '.join(whose)})" if whose else ""), *plan.names[1:]]
    return work(username, measure, plan, shared, seconds, q)


def _called(name: str, measure: tuple, french: bool = False) -> str:
    """What the records are called in the answer: the words of the question; never the name of a field that splits them ("error categories")."""
    own = set(finder.text_tokens(name))
    if own and not own <= {finder.stem(w) for w in "reason cause error category message detail why number count time name".split()}:
        return name
    if not measure[2]["only"]:
        return name or "records"
    from supagent.models import KObject

    o = db.session.get(KObject, int(measure[0]))
    words = [(v if v.isupper() and len(v) < 4 else v.lower()).replace("_", " ") for c in measure[2]["only"] if c[1] == "=" for v in map(str, c[2][:2])]      # "failed batch-jobs"
    if o is None or not words:
        return M.told_of(measure[2]["only"])
    its = o.name if o.kind != "field" else o.parent
    if re.fullmatch(r"[a-zA-Z]+(?:-[a-zA-Z]+)?", its):
        return f"{' '.join(words)} {its}"
    return f"enregistrements {' '.join(words)}" if french else f"{' '.join(words)} records"      # (0.22.0) ("KO records", not "ko platform-prod-job_events-*")


def _unread(some: list[Reading], what: str, w: Window, french: bool) -> Found:
    from supagent.light import say

    for r in some:
        r.called = r.called or what
    return Found(say.unread(some, french), some, window=w)


def _table(heads: list[str], cells: list[list[str]], title: str, most: int = SHOWN) -> tuple[list[str], dict[str, Any]]:
    from supagent.light.several import _rows

    clean = [[str(x).replace("|", "/") for x in row] for row in cells]
    return _rows(heads, clean[:most]), {"title": title, "columns": heads, "rows": [[x.replace("**", "") for x in row] for row in clean]}


# --------------------------------------------------------------------------------------------- #
# since when, the last time
# --------------------------------------------------------------------------------------------- #
def jump(values: list[float]) -> int | None:
    """The place where a series of days takes another level, that it keeps: the two sides differ by half at least, and by more than their days do."""
    best, at = 0.0, None
    for i in range(2, len(values) - 1):
        a, b = values[:i], values[i:]
        ma, mb = sum(a) / len(a), sum(b) / len(b)
        apart = (sum((v - ma) ** 2 for v in a) + sum((v - mb) ** 2 for v in b)) / len(values)
        gap = abs(mb - ma)
        if min(ma, mb) * JUMP > max(ma, mb) or gap <= 2 * apart ** 0.5:
            continue
        score = gap * (len(a) * len(b) / len(values)) ** 0.5
        if score > best:
            best, at = score, i
    return at


def back(now: dt.datetime, days: int) -> Window:
    start = dt.datetime.combine(now.date(), dt.time()) - dt.timedelta(days=days)
    return Window(start, now, "")


def _whole(how: dict[str, Any]) -> dict[str, Any]:
    """The same records whatever became of them: "the failed runs of NIGHT_LOAD" are among the runs of NIGHT_LOAD, not among all the runs."""
    from supagent.light.entities import is_thing
    from supagent.light.several import is_name

    return {**how, "only": [c for c in how.get("only") or [] if is_thing(c[0]) or is_name(c)]}


def _by_day(username: str, measure: tuple, shared: Shared, seconds: float) -> tuple[Reading, dict[str, float], list[str], Window]:
    """(the reading, {day: how many}, the days that have any record at all, the dates read): a month, then all that is kept when it began before."""
    ident, _by, how = measure
    until = time.monotonic() + seconds
    out = None
    for days in (SHORT, LONG):
        w = back(shared.now, days)
        s = Shared(w, shared.now, where=shared.where, exact=True)
        mine, every = M.read_each(username, [(ident, ["@day"], how, s, False), (ident, ["@day"], _whole(how), s, False)], max(3.0, until - time.monotonic()))
        if out is not None and "unknown" in (mine.state, every.state):
            return out                                         # (the longer one did not come: the month is what is said)
        there = sorted(k for k, v in every.every.items() if v or how["agg"] not in ("count", "sum"))
        values = {k: v for k, v in mine.every.items() if v or how["agg"] not in ("count", "sum")}
        out = (mine, values, there, w)
        if not there or not values or there[0] > f"{w.start + dt.timedelta(days=2):%Y-%m-%d}" or _start(values, there)[0] != there[0] or until - time.monotonic() < 5:
            break
    return out  # type: ignore[return-value]


def _start(values: dict[str, float], there: list[str]) -> tuple[str, str, int]:
    """(the first day of the last unbroken run, its last day, its number of days); a day without any record breaks nothing."""
    last = max(k for k in values)
    first, n = last, 0
    for day in reversed([d for d in there if d <= last]):
        if day not in values:
            break
        first, n = day, n + 1
    return first, last, max(n, 1)


def since_when(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    from supagent.light import say

    french, what = plan.french, plan.names[0]
    until = time.monotonic() + seconds
    if not _counts(measure):
        return _level(username, measure, plan, shared, seconds, q)
    r, values, there, w = _by_day(username, measure, shared, seconds)
    if r.state == "unknown" and r.status not in ("empty", "quiet", "stale"):
        return _unread([r], what, w, french)
    r.called = what
    first_kept = dt.datetime.fromisoformat(there[0]) if there else w.start
    w = replace(w, start=first_kept, label=dated(first_kept, w.end, french))
    if not values:
        return Found(told("none kept", french, what=what, first=day_of(first_kept, french), n=max(1, (w.end - first_kept).days)), [r], window=w)
    first, last, n = _start(values, there)
    today = f"{shared.now:%Y-%m-%d}"
    recent = [d for d in there if d > last and d != today]
    out: list[str] = []

    def moment(day: str) -> str:
        """The first moment of that day, when the source says one."""
        at = dt.datetime.fromisoformat(day)
        s = Shared(Window(at, min(at + dt.timedelta(days=1), shared.now), ""), shared.now, where=shared.where, exact=True)
        got = M.together(username, [(measure[0], lambda obj: M.edges(obj, s, measure[2]))], max(2.0, min(10.0, until - time.monotonic())))[0][1]
        edge = (got or {}).get("")
        return day_of(edge[0], french, edge[0].time() != dt.time()) if edge else day_of(at, french)
    if recent:
        out.append(told("not now", french, what=what, last=day_of(dt.datetime.fromisoformat(last), french), n=say.fig(values[last], r.unit, french), start=day_of(dt.datetime.fromisoformat(first), french)))
    elif first == there[0] and len(there) > 1:
        out.append(told("since oldest", french, what=what, first=day_of(first_kept, french), n=n))
    else:
        out.append(told("since today" if n == 1 else "since", french, what=what, first=moment(first), n=n))
    days = [d for d in there if first <= d <= last and d != today and d in values]
    if len(days) >= 4 and not recent:
        some = [values[d] for d in days]
        at = jump(some)

        def mean(part: list[float]) -> str:
            v = sum(part) / len(part)
            return say.fig(round(v) if v >= 10 and _counts(measure) else v, r.unit, french)
        out.append(told("steady", french, a=mean(some)) if at is None else told("jumped", french, when=day_of(dt.datetime.fromisoformat(days[at]), french), a=mean(some[:at]), b=mean(some[at:])))
    shown = sorted((d for d in there if d >= first or d in values), reverse=True)
    until_now = "jusqu\u2019\u00e0" if french else "until"
    lines, table = _table([told("a day", french), what], [[day_of(dt.datetime.fromisoformat(d), french) + (f" ({until_now} {shared.now:%H:%M})" if d == today else ""),
                                                             say.fig(values.get(d, 0.0), r.unit, french)] for d in shown], what, 7)
    return Found("\n".join([*out, "", *lines]), [r], table, w)


# the side that a question speaks of: "since when is it slow?" is never answered with an hour that was faster than usual
_ABOVE = re.compile(r"\b(?:slow\w*|long\w*|high\w*|busy|loaded|full|more|increas\w*|r(?:is|os)e\w*|gr[eo]w\w*|worse|late|lente?s?|longue?s?|hauts?|eleve\w*|charge\w*|pleine?s?|augment\w*|mont\w*)\b")
_BELOW = re.compile(r"\b(?:fast\w*|quick\w*|low\w*|less|drop\w*|decreas\w*|f[ae]ll\w*|empty|rapides?|bas(?:se)?s?|baiss\w*|chut\w*|diminu\w*|vides?)\b")


def _level(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str = "") -> Found | None:
    """A level (a queue, a CPU, a duration) is there every day: it has no beginning, but it has a moment when it left its usual. Each hour against the same hour of the other
    days, by the one rule of what is unusual (reading.judge); then the days, for a level that changed and stayed. None: not enough of its history."""
    from supagent.light import say

    french, what, (ident, _by, how) = plan.french, plan.names[0], measure
    near, far = back(shared.now, LEVEL), back(shared.now, SHORT)
    r, days = M.read_each(username, [(ident, ["@hour"], {**how, "all": 2000}, Shared(near, shared.now, where=shared.where, exact=True), False),
                                     (ident, ["@day"], how, Shared(far, shared.now, where=shared.where, exact=True), False)], seconds)
    r.called = what
    if r.state == "unknown" and not r.every:
        return _unread([r], what, near, french) if r.status not in ("empty", "quiet", "stale") else None
    hours = sorted((dt.datetime.fromisoformat(k), v) for k, v in r.every.items())
    lines = []
    for at, v in hours:
        x = Line(name="", value=v)
        judge(x, [b for t, b in hours if t.hour == at.hour and t.date() != at.date()], False, r.unit)
        lines.append((at, x))
    if not any(x.verdict for _at, x in lines):
        return None

    def fig(v: float | None) -> str:
        return say.fig(v, r.unit, french)
    by_day = sorted(days.every.items())
    first, today = lines[0][0], f"{shared.now:%Y-%m-%d}"
    plain = norm(q)
    side = {"low"} if _BELOW.search(plain) and not _ABOVE.search(plain) else set(ODD) - {"low"} if _ABOVE.search(plain) and not _BELOW.search(plain) else set(ODD)
    odd = [n for n, (_at, x) in enumerate(lines) if x.verdict in side]
    whole = [v for k, v in by_day if k != today]
    moved = jump(whole)
    if moved is not None:                                      # (its last days are their own usual)
        a, b = whole[:moved], whole[moved:]
        first = dt.datetime.fromisoformat(by_day[0][0])
        text = told("jumped", french, when=day_of(dt.datetime.fromisoformat(by_day[moved][0]), french), a=fig(sum(a) / len(a)), b=fig(sum(b) / len(b)))
    elif not odd:
        first = dt.datetime.fromisoformat(by_day[0][0]) if by_day else first
        some = sorted(whole or [x.value or 0.0 for _at, x in lines])
        text = told("level same", french, what=what, u=fig(some[len(some) // 2]), a=day_of(first, french))
        if how.get("health"):                                  # (0.19.1) (after "how is srv-3?", that told its memory and its failed runs too: it was "records (srv-3), about 100%")
            return Found(told("answers", french, name=", ".join(shared.where.values()) or what, a=day_of(first, french)), [r], window=replace(near, start=first, label=dated(first, near.end, french)), of_what=True)
    else:
        start = end = odd[-1]
        while any(n in odd for n in (start - 1, start - 2)):   # (an hour at its usual level does not end it)
            start = start - 1 if start - 1 in odd else start - 2
        run = [x for _at, x in lines[start:end + 1] if x.verdict in side]
        top = max(run, key=lambda x: abs((x.value or 0.0) - (x.usual or 0.0)))
        said = {"what": what, "a": day_of(lines[start][0], french, True), "v": fig(top.value), "u": fig(top.usual), "most": told("least" if top.verdict == "low" else "most", french)}
        text = told("level since", french, **said) if end >= len(lines) - 2 else told("level was", french, **said, now=fig(lines[-1][1].value), b=day_of(lines[end][0] + dt.timedelta(hours=1), french, True))
    until_now = "jusqu\u2019\u00e0" if french else "until"
    shown, table = _table([told("a day", french), what], [[day_of(dt.datetime.fromisoformat(k), french) + (f" ({until_now} {shared.now:%H:%M})" if k == today else ""), fig(v)] for k, v in reversed(by_day)], what, 7)
    return Found("\n".join([text[:1].upper() + text[1:], "", *shown]), [r], table, replace(near, start=first, label=dated(first, near.end, french)))


def _where(name: str, how: Any, shared: Shared) -> str:
    """What was read, for the line "Source": the source and every condition. A wrong one must be seen."""
    only = [[k, "=", [v]] for k, v in shared.where.items()] + (list(how.get("only") or []) if isinstance(how, dict) else [])
    return f"{name} where {M.told_of(only)}" if only else name


def last_time(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    from supagent.light import say

    if not _counts(measure):
        return _level(username, measure, plan, shared, seconds)

    french, what, (ident, by, how) = plan.french, plan.names[0], measure
    until = time.monotonic() + seconds
    r = Reading(system="metric", board="", board_title="", title=what, called=what)
    named = shared.window if shared.window.named and W.read(q, shared.now, french) is not None else None      # (0.19.1) "which job finished last yesterday": of these dates
    for days in (0, SHORT, LONG) if named is not None else (SHORT, LONG):
        w = back(shared.now, days) if days or named is None else named
        s = Shared(w, shared.now, where=shared.where, exact=True)
        name, got, ex = M.together(username, [(ident, lambda obj, s=s: M.edges(obj, s, how, by))], max(3.0, until - time.monotonic()))[0]
        if got or ex is not None or until - time.monotonic() < 5:
            break
    r.title = _where(name or what, how, shared)
    if got:
        w = w if w is named else replace(w, start=min(a for a, _b, _n in got.values()), label="")
        w = w if w is named else replace(w, label=dated(w.start, w.end, french))
        ranked = sorted(((k, x) for k, x in got.items() if not by or k not in NAMELESS or len(got) == 1), key=lambda x: x[1][1], reverse=True)
        top, (_a, at, n) = ranked[0]
        if by and top:
            timed, tied = any(x[1].time() != dt.time() for _k, x in ranked), [k for k, x in ranked if x[1] == at and k]
            when = day_of(at, french, timed)
            text = told("last of", french, name=top, when=when, ago=since(at, shared.now, french)) if len(tied) == 1 else told(
                "last ones", french, n=len(tied), names=first_of([f"**{k}**" for k in tied], 5, french), when=when, ago=since(at, shared.now, french))
            lines, table = _table([by[0], told("when", french), told("how many", french)], [[k or told("empty", french), day_of(b, french, timed), say.fig(float(c), None, french)] for k, (_f, b, c) in ranked], what)
            return Found("\n".join([text, "", *lines]), [r], table, w)
        start = dt.datetime.combine(at.date(), dt.time())
        day = Shared(Window(start, start + dt.timedelta(days=1), ""), shared.now, where=shared.where, exact=True)
        same = M.together(username, [(ident, lambda obj: M.edges(obj, day, how))], max(2.0, until - time.monotonic()))[0][1]
        n = (same or {}).get("", (None, None, n))[2]
        return Found(told("last", french, when=day_of(at, french, at.time() != dt.time()), ago=since(at, shared.now, french), n=say.fig(float(n), None, french)), [r], window=w)
    # a metric: the last day with some, then its last hour
    r, values, there, w = _by_day(username, measure, shared, max(3.0, until - time.monotonic()))
    r.called = what
    if r.state == "unknown" and r.status not in ("empty", "quiet", "stale"):
        return _unread([r], what, w, french)
    first_kept = dt.datetime.fromisoformat(there[0]) if there else w.start
    w = replace(w, start=first_kept, label=dated(first_kept, w.end, french))
    if not values:
        return Found(told("none kept", french, what=what, first=day_of(first_kept, french), n=max(1, (w.end - first_kept).days)), [r], window=w)
    last = max(values)
    at = dt.datetime.fromisoformat(last)
    hours = M.read_each(username, [(ident, ["@hour"], how, Shared(Window(at, min(at + dt.timedelta(days=1), shared.now), ""), shared.now, where=shared.where, exact=True), False)], max(3.0, until - time.monotonic()))[0]
    some = [k for k, v in hours.every.items() if v]
    a = dt.datetime.fromisoformat(max(some)) if some else at
    b = min(a + dt.timedelta(hours=1 if some else 24), shared.now)
    return Found(told("last hour", french, when=day_of(at, french), a=f"{a:%H:%M}", b=f"{b:%H:%M}", n=say.fig(values[last], r.unit, french)), [r], window=w)


def first_time(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """"The oldest open ticket": the first of the records that are counted, in what is kept."""
    from supagent.light import say

    french, what, (ident, by, how) = plan.french, plan.names[0], measure
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    if how["agg"] != "count" or o is None or o.kind == "metric":
        return None
    until = time.monotonic() + seconds
    from supagent.light import form

    first = form.first_said(q)                                 # (0.19.1) "the first failed job today", "the oldest late report of last month": of these dates
    w = shared.window if shared.window.named or first else back(shared.now, LONG)
    name, got, ex = M.together(username, [(ident, lambda obj: M.edges(obj, Shared(w, shared.now, where=shared.where, exact=True), how))], seconds)[0]
    r = Reading(system="metric", board="", board_title="", title=_where(name or what, how, shared), called=what)
    if ex is not None or not got:
        if ex is not None or got is None:
            return None
        return Found(told("nothing", french, what=what, when=w.label) if w is shared.window else told("none kept", french, what=what, first=day_of(w.start, french), n=LONG), [r], window=w)
    at, _last, n = got.get("") or next(iter(got.values()))
    whose = who(username, ident, by, how, shared, at, max(2.0, until - time.monotonic()), french, q)
    if first or shared.window.named and re.search(r"\b(?:first|premiere?)\b", norm(q)):      # (its dates are taken out of the question)
        return Found(told("first", french, when=day_of(at, french, at.time() != dt.time()), who=whose, n=say.fig(float(n), None, french), period=w.label), [r], window=w)
    w = replace(w, start=at, label=dated(at, w.end, french))
    return Found(told("oldest", french, when=day_of(at, french, at.time() != dt.time()), ago=since(at, shared.now, french), n=say.fig(float(n), None, french)) + (f"\n\n{_cap(whose.strip(' ,'))}." if whose else ""), [r], window=w)


def _card_of(ident: int) -> Any:
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    head = db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).first() if o is not None and o.kind == "field" else o
    return asking.card_of(head) if head is not None else None


def who(username: str, ident: int, by: list[str], how: dict[str, Any], shared: Shared, at: dt.datetime, seconds: float, french: bool, q: str) -> str:
    """(0.19.1) ", robot robot-3, zone SOUTH": whose the record of this moment is, by the fields that name a thing or a cause. "": nothing names it, or too many are of this moment."""
    taken = {str(c[0]).lower() for c in how.get("only") or [] if c[1] == "=" and len(c[2]) == 1}
    causes, places, _message = fields_of(ident, taken)
    card = _card_of(ident)
    asked = [f for f in (asking.split_in(q, card) if card is not None else "", *(by or [])) if f and f.lower() not in taken]
    fields = list(dict.fromkeys([*asked, *places[:3], *causes[:1]]))[:4]
    if not fields or at.time() == dt.time():
        return ""
    moment = Shared(Window(at.replace(microsecond=0), at.replace(microsecond=0) + dt.timedelta(seconds=1), ""), shared.now, where=shared.where, exact=True)
    got = [x[1] or {} for x in M.together(username, [(ident, lambda obj, f=f: M.edges(obj, moment, how, [f])) for f in fields], seconds)]
    held = [(f, [k for k in g if k and k not in NAMELESS], sum(x[2] for x in g.values())) for f, g in zip(fields, got)]
    more = max((n for _f, _k, n in held), default=0) - 1
    if more > 20:
        return ""
    said = [f"{said_by(f, french).lower()} {' / '.join(k[:3])}" for f, k, _n in held if k]
    return "".join(f", {x}" for x in said) + (f" ({told('at the same', french, n=more)})" if said and more > 0 else "")


def of_last(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """(0.19.1) "How late was the last report?", "how long did the last run take?": the number that the last record has, with its name and its date; those of the same moment side by side."""
    from supagent.light import kpis, say
    from supagent.models import KObject

    french, what, (ident, _by, how) = plan.french, plan.names[0], measure
    until, o = time.monotonic() + seconds, db.session.get(KObject, int(ident))
    head = db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).first() if o is not None and o.kind == "field" else None
    if head is None:
        return None
    named = shared.window if shared.window.named and W.read(q, shared.now, french) is not None else None
    some, got = {"agg": "count", "only": [*how["only"], [o.name, ">=", ["0"]]], "part": []}, None
    for w in (named,) if named is not None else (back(shared.now, SHORT), back(shared.now, LONG)):
        _name, got, _ex = M.together(username, [(head.id, lambda obj, w=w: M.edges(obj, Shared(w, shared.now, where=shared.where, exact=True), some))], max(3.0, until - time.monotonic()))[0]
        if got:
            break
    if not got:
        return None
    at = got[""][1]
    timed = at.time() != dt.time()
    whose, one = kpis.who_of(head), Window(at, at + (dt.timedelta(seconds=1) if timed else dt.timedelta(days=1)), day_of(at, french, timed), True)
    r = M.read_each(username, [(ident, [whose] if whose else [], {**how, "agg": "max", "all": True}, Shared(one, shared.now, where=shared.where, exact=True), False)], max(3.0, until - time.monotonic()))[0]
    r.called, values = what, sorted(((v, k) for k, v in r.every.items() if v is not None), reverse=True)
    if not values:
        return None
    said = {"what": what, "when": day_of(at, french, timed), "ago": since(at, shared.now, french)}
    if len(values) == 1:
        v, name = say.fig(values[0][0], r.unit, french), values[0][1] if whose and values[0][1] not in NAMELESS else ""
        return Found(told("of last" if name else "of last alone", french, v=v, name=f"**{name}**", **said), [r], window=one)
    return Found(told("of last ones", french, some=first_of([f"**{k}** {say.fig(v, r.unit, french)}" for v, k in values], 5, french), **said), [r], window=one)


def at_peak(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """(0.19.1) "How many requests per second at the peak?": the fullest minute, and the average of the period beside it. Of a long period, in its three busiest hours."""
    from supagent.light import proof, say

    french, what, (ident, _by, how), w = plan.french, plan.names[0], measure, shared.window
    until = time.monotonic() + seconds
    if how["agg"] != "count" or w.minutes < 2:
        return None

    def by(unit: str, some: list[Window]) -> list[Reading]:
        return M.read_each(username, [(ident, [unit], {**how, "all": 1500}, Shared(x, shared.now, where=shared.where, exact=True), False) for x in some], max(3.0, until - time.monotonic()))
    parts, long = [w], w.minutes > 1500
    if long:
        hours = by("@hour", [w])[0]
        if not hours.every:
            return _unread([hours], what, w, french) if hours.status not in ("empty", "quiet", "stale") else Found(told("nothing", french, what=what, when=w.label), [hours], window=w)
        total = sum(hours.every.values())
        parts = [Window(a, min(a + dt.timedelta(hours=1), w.end), "") for a in (dt.datetime.fromisoformat(k) for k in sorted(hours.every, key=lambda k: -hours.every[k])[:3])]
    got = by("@minute", parts)
    every = {k: v for r in got for k, v in r.every.items()}
    r = got[0]
    r.called = what
    if not every:
        return _unread([r], what, w, french) if r.status not in ("empty", "quiet", "stale") else Found(told("nothing", french, what=what, when=w.label), [r], window=w)
    total = total if long else sum(every.values())
    top = max(every, key=lambda k: every[k])
    unit = "minute" if "minute" in (proof.a_rate(norm(q)) or "") else "second"
    each = 60 if unit == "second" else 1
    shown = lambda v: say.fig(float(f"{v:.3g}"), None, french)  # noqa: E731
    text = told("peak rate", french, v=shown(every[top] / each), unit={"second": ("second", "seconde"), "minute": ("minute", "minute")}[unit][int(french)], n=say.fig(every[top], None, french), what=what,
                at=day_of(dt.datetime.fromisoformat(top), french, True), mean=shown(total / w.minutes / each), when=w.label)
    lines, table = _table(["minute", what], [[day_of(dt.datetime.fromisoformat(k), french, True), say.fig(every[k], None, french)] for k in sorted(every, key=lambda k: (-every[k], k))[:50]], what, 5)
    return Found("\n".join([text, *(["", told("in the busiest", french)] if long else []), "", *lines]), [r], table, w)


LEFT = 0.1                                                   # a status that records leave: the old days have less than this part of what the last ones have


NOW = ("now", "maintenant")                                    # the period of what is open: since the oldest of them


def still(username: str, measures: list[tuple], where: dict[str, str], now: dt.datetime, seconds: float, french: bool) -> Window | bool | None:
    """"How many tickets are open?", no date said: all those that are open now, whatever the day they came. False: its records keep this status for ever (one record for each change of
    status: those of last month are no open ones). None: it cannot be read, or there is none."""
    from supagent.models import KObject

    o, how = db.session.get(KObject, int(measures[0][0])), _records(measures[0])[2]
    if o is None or o.kind == "metric":
        return None
    whole, days = back(now, LONG), dt.timedelta(days=1)
    old = replace(whole, end=now - 14 * days)

    def of(w: Window) -> Any:
        return lambda obj: M.edges(obj, Shared(w, now, where=where, exact=True), how)
    read = M.together(username, [(o.id, of(w)) for w in (whole, old, replace(whole, start=now - 7 * days))], seconds)
    got = [(x[1] or {}).get("") if x[2] is None and x[1] is not None else None for x in read]
    if got[0] is None:                                         # (0.21.0) read, and none has this status: none is open now, and "no data in the last 24 hours" said nothing
        return replace(whole, label=NOW[int(french)], named=True) if read[0][2] is None and read[0][1] is not None else None
    if (got[1][2] if got[1] else 0) / (LONG - 14) >= LEFT * (got[2][2] if got[2] else 0) / 7 and got[1]:
        return False
    return Window(dt.datetime.combine(got[0][0].date(), dt.time()), now, NOW[int(french)], True)


def how_often(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """On how many days, and which part of the records: over the dates that are named, else over a month. One day says no frequency."""
    from supagent.light import say

    french, what, (ident, _by, how) = plan.french, plan.names[0], measure
    if not _counts(measure):
        return None
    w = shared.window if shared.window.named and shared.window.minutes >= 3 * 1440 else back(shared.now, 30)
    w = w if w.label else replace(w, label="30 derniers jours" if french else "last 30 days", named=True)
    s = Shared(w, shared.now, where=shared.where, exact=True)
    r, every = M.read_each(username, [(ident, ["@day"], how, s, False), (ident, ["@day"], _whole(how), s, False)], seconds)
    r.called = what
    if r.state == "unknown" and r.status not in ("empty", "quiet", "stale") and not r.every:
        return _unread([r], what, w, french)
    all_ = {k: v for k, v in every.every.items() if v}
    some = {k: v for k, v in r.every.items() if v}
    if not some:
        return Found(told("often none", french, when=w.label, of=len(all_)), [r], window=w) if all_ else None
    last, total, whole = max(some), sum(some.values()), sum(all_.values())
    said = {"n": len(some), "of": max(len(all_), len(some)), "when": w.label, "v": say.fig(total, r.unit, french), "last": day_of(dt.datetime.fromisoformat(last), french), "m": say.fig(some[last], r.unit, french)}
    text = told("often", french, part=f"{100 * total / whole:.{1 if total < 0.1 * whole else 0}f}", all=say.fig(whole, every.unit, french), **said) if whole > total else told("often days", french, **said)
    lines, table = _table([told("a day", french), what], [[day_of(dt.datetime.fromisoformat(k), french), say.fig(v, r.unit, french)] for k, v in sorted(some.items(), reverse=True)], what, 7)
    return Found("\n".join([text, "", *lines]), [r], table, w)


# --------------------------------------------------------------------------------------------- #
# which names: several times, not any more
# --------------------------------------------------------------------------------------------- #
def _many(thing: str, n: int = 2) -> str:
    """"applications" for "application" when there are several of them."""
    if n == 1 or not thing or thing[-1] == "s" and thing[-2:] not in ("us", "ss") or not thing[-1].isalpha():
        return thing
    return thing[:-1] + "ies" if thing[-1] == "y" and thing[-2:-1] not in tuple("aeiou") else thing + ("es" if thing[-1] in "sx" or thing[-2:] in ("ch", "sh") else "s")


def repeated(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    from supagent.light import say

    french, what, times, (ident, by, how) = plan.french, plan.names[0], max(2, plan.times or 2), measure
    if not by:
        return None
    r = M.read_each(username, [(ident, by[:1], {**how, "all": NAMES}, shared, False)], seconds)[0]
    r.called, w = what, r.window or shared.window
    if r.state == "unknown" and not r.every:
        return _unread([r], what, w, french) if r.status not in ("empty", "quiet") else Found(told("nothing", french, what=what, when=w.label), [r], window=w)
    names = sorted(((k, v) for k, v in r.every.items() if v and k not in NAMELESS), key=lambda x: (-x[1], x[0]))
    if not names:
        return Found(told("nothing", french, what=what, when=w.label), [r], window=w)
    kept, thing = [x for x in names if x[1] >= times], said_by(by[0])
    least = told("over" if form.over(q, times) else "at least", french, n=say.fig(times - 1 if form.over(q, times) else times, None, french))
    if not kept:
        return Found(told("repeated none", french, by=thing, times=least, what=what, when=w.label, v=say.fig(names[0][1], None, french), name=names[0][0]), [r], window=w)
    lines, table = _table([thing, what], [[k or told("empty", french), say.fig(v, None, french)] for k, v in kept], what)
    out = [told("repeated", french, n=len(kept), of=f"{len(names)}{'' if r.full else '+'}", by=_many(thing, len(names)), what=what, when=w.label, times=least), "", *lines]
    if len(kept) > SHOWN:
        out += ["", told("more names", french, n=len(kept) - SHOWN) + "."]
    return Found("\n".join(out), [r], table, w)


def stopped(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """The names that were there on the days before, at the same hours, and are not in the period: what has not come yet today is not missing."""
    from supagent.light.entities import bare

    french, what, w, (ident, by, how) = plan.french, plan.names[0], shared.window, measure
    if not by:
        return None
    long = w.end - w.start
    if plan.other is not None:
        befores = [plan.other]
    elif long <= dt.timedelta(days=1):
        befores = [Window(w.start - dt.timedelta(days=k), w.end - dt.timedelta(days=k), "") for k in range(1, BEFORE + 1)]
    else:
        step = max(1, -(-long // dt.timedelta(days=7))) * dt.timedelta(days=7)
        befores = [Window(w.start - k * step, w.end - k * step, "") for k in (1, 2, 3)]
    how = {**how, "all": NAMES}
    got = M.read_each(username, [(ident, by[:1], how, Shared(x, shared.now, where=shared.where, exact=True), False) for x in [w, *befores]], seconds)
    now, before, thing = got[0], got[1:], said_by(by[0])
    now.called = what
    if now.state == "unknown" and now.status not in ("empty", "quiet", "stale"):
        return _unread([now], what, w, french)
    here = {bare(k) for k, v in now.every.items() if v}
    seen: dict[str, list[Window]] = {}
    shown: dict[str, str] = {}
    known = [(x, r) for x, r in zip(befores, before) if any(r.every.values())]
    for x, r in known:
        for k, v in r.every.items():
            if v and k not in NAMELESS:
                seen.setdefault(bare(k), []).append(x)
                shown.setdefault(bare(k), k)
    if not seen:
        return Found(told("nothing", french, what=what, when=w.label), [now], window=w)
    gone = sorted((k for k in seen if k not in here), key=lambda k: (-len(seen[k]), k))
    least = 1 if plan.other is not None or len(known) < 2 else -(-len(known) // 2)
    due, others = [k for k in gone if len(seen[k]) >= least], [k for k in gone if len(seen[k]) < least]
    when = plan.other.label if plan.other is not None else told("most days", french, n=len(known)) if long <= dt.timedelta(days=1) else dated(befores[-1].start, befores[0].end, french)

    def some(names: list[str], most: int = 12) -> str:
        return first_of([f"**{shown[k]}**" for k in names], most, french)
    out = [told("missing", french, n=len(due), by=_many(thing, len(due)), what=what, when=w.label, before=when, names=some(due)) if due else
           told("missing none", french, n=len([k for k in seen if len(seen[k]) >= least]), by=thing, what=what, before=when, when=w.label)]
    if others:
        out += ["", told("irregular", french, when=w.label, names=some(others, 6))]
    table: dict[str, Any] = {}
    if gone:
        lines, table = _table([thing, told("seen", french), told("last day", french)],
                              [[shown[k], told("of days", french, n=len(seen[k]), of=len(known)) if plan.other is None else plan.other.label, day_of(max(x.start for x in seen[k]), french)] for k in gone], what)
        out += ["", *lines] if plan.other is None else []
    if w.end >= shared.now - dt.timedelta(minutes=30) and w.start.date() == shared.now.date() and shared.now.hour < 23:
        out += ["", told("open", french)]
    if any(not r.full for r in got):
        out += ["", told("cut", french, n=NAMES)]
    return Found("\n".join(out), [now], table, w)


# --------------------------------------------------------------------------------------------- #
# why
# --------------------------------------------------------------------------------------------- #
RARE_FIELD = 20                                              # percent of the records that have a field that says where or who


def fields_of(ident: int, taken: set[str]) -> tuple[list[str], list[str], str]:
    """(the fields that say a cause, those that say where or who, the one of the messages) of what a figure is read from, best first."""
    from supagent.light.entities import _number, family_of, is_thing
    from supagent.models import KObject

    o = db.session.get(KObject, ident)
    if o is None:
        return [], [], ""
    metric = o.kind == "metric"
    parent = o.name if o.kind in ("metric", "index") else o.parent
    causes, places, messages, families = [], [], [], set()
    for f in db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == ("label" if metric else "field"), KObject.parent == parent, KObject.gone_at.is_(None)).order_by(KObject.id):
        many = _number((f.stats or {}).get("cardinality")) or len((f.stats or {}).get("values") or [])
        if not metric and isinstance(full := (f.stats or {}).get("filled_pct"), (int, float)) and full < RARE_FIELD and not asking.CAUSE.search(f.name):
            continue                                           # (0.22.0) (the host of one step of one job in three hundred, before the one where every job runs)
        if f.name.lower() in taken or f.name == "le" or not metric and str(f.data_type or "").lower() not in asking.WORD:
            continue
        cause = asking.CAUSE.search(f.name) is not None
        if cause and re.search(r"message|description|reason|exception|text|detail", f.name, re.I) and (many > 60 or not many):
            messages.append((many == 0, f.name))
        elif cause and 1 < many <= 200:
            causes.append((many, f.name))
        elif 1 < many <= 500 and is_thing(f.name):
            places.append((many, f.name, family_of(f.name) or f.name.lower()))
    kept = []
    for _n, name, family in sorted(places):
        if family not in families:
            families.add(family)
            kept.append(name)
    return [n for _m, n in sorted(causes)[:CAUSES]], kept[:PLACES], min(messages)[1] if messages else ""


def why(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """The same records by their causes and their places, against the usual: what the data say, no guess."""
    from supagent.light import resources, say

    french, what, (ident, _by, how) = plan.french, plan.names[0], measure
    taken = {str(c[0]).lower() for c in how["only"] if c[1] == "="} | {k.lower() for k in shared.where}
    causes, places, message = fields_of(ident, taken)
    failed = bool(how["only"]) and how["agg"] == "count"
    jobs: list[tuple] = [(ident, [], {**how, "all": False}, shared, True)]
    jobs += [(ident, [f], how, shared, True) for f in [*causes, *places]]
    jobs += [(ident, [f], {**how, "agg": "share", "only": [], "part": how["only"]}, shared, False) for f in places] if failed and len(how["only"]) == 1 else []
    jobs += [(ident, [], {**how, "agg": "share", "only": [], "part": how["only"]}, shared, False)] if failed and len(how["only"]) == 1 else []
    jobs += [(ident, [message], {**how, "all": False}, shared, False)] if message else []
    got = M.read_each(username, jobs, seconds)
    whole = got[0]
    whole.called, w = what, whole.window or shared.window
    if whole.state == "unknown" and not whole.every:
        return _unread([whole], what, w, french) if whole.status not in ("empty", "quiet") else Found(told("nothing", french, what=what, when=w.label), [whole], window=w)
    counts = _counts(measure)
    if not counts and (len(whole.every) > 1 or how.get("resource") in resources.DOWNS):          # (the state of each server: no total, and nothing here says a cause; one that answers: "not down")
        return None
    total = sum(whole.every.values())
    line = whole.lines[0] if len(whole.lines) == 1 else None
    usual = line.usual if line is not None else None
    head = told("why total", french, v=say.fig(total, whole.unit, french), what=what, when=w.label)
    if not total:
        return Found(told("nothing", french, what=what, when=w.label), [whole], window=w)
    unusual = 0.0
    if usual is not None:
        change = f"{100 * (total - usual) / usual:+.0f}%" if usual else f"+{say.fig(total - usual, whole.unit, french)}"
        odd = line is not None and say._odd(line)
        unusual = total - usual if odd else 0.0
        head += "; " + told("why usual", french, u=say.fig(usual, whole.unit, french), verdict=told("few more" if counts and total >= 2 * usual and total - usual >= 2 else "normal", french) if not odd else told("more" if total > usual else "less", french, by=change))
    out, notes, rows = [head + "."], [], []
    by_field = dict(zip([*causes, *places], got[1:1 + len(causes) + len(places)]))
    at = 1 + len(by_field)
    rates = dict(zip(places, got[at:at + len(places)])) if failed and len(how["only"]) == 1 else {}
    every_rate = next(iter(got[at + len(places)].every.values()), None) if rates and got[at + len(places)].every else None
    tables = []
    for f, r in by_field.items():
        held = sorted(((k, v) for k, v in r.every.items() if v and k not in ("", "None", "null")), key=lambda x: -x[1])      # (no name: nothing to look at)
        if not held:
            continue
        lines = {x.name: x for x in r.lines}
        name = said_by(f, french)
        parts = [f"{k or told('empty', french)} {say.fig(v, whole.unit, french)}" + (f" ({100 * v / total:.0f}%)" if counts else "") for k, v in held[:5]]      # (an average has no parts)
        if len(held) < 20 or held[0][1] >= 0.05 * total:      # (200 servers with 1% each say nothing: they are in the table)
            tables.append(f"- **{_cap(name)}**: " + first_of(parts, 5, french, of=len(held)))
        rows += [[name, k or told("empty", french), say.fig(v, whole.unit, french), f"{100 * v / total:.0f}%" if counts else "\u2013", say.fig(lines[k].usual, whole.unit, french) if k in lines and lines[k].usual is not None else "\u2013"] for k, v in held]
        rises = sorted(((v - (lines[k].usual or 0.0), k, v, lines[k].usual or 0.0) for k, v in held if k in lines and lines[k].usual is not None), reverse=True)
        if unusual > 0 and rises and rises[0][0] >= 0.4 * unusual:
            _d, k, v, u = rises[0]
            notes.append((0, rises[0][0] / unusual, told("rose", french, field=name, name=k, v=say.fig(v, whole.unit, french), u=say.fig(u, whole.unit, french))))
        elif counts and rises and unusual <= 0 and rises[0][0] >= 0.1 * total and rises[0][2] >= 2 * max(rises[0][3], 1.0):
            _d, k, v, u = rises[0]
            notes.append((1, rises[0][0] / total, told("rose", french, field=name, name=k, v=say.fig(v, whole.unit, french), u=say.fig(u, whole.unit, french))))
        elif counts and len(held) > 1 and held[0][1] >= max(0.5, 1.5 / len(held)) * total and (f in causes or f not in rates):      # (half of them, when there are two: nothing)
            notes.append((2, held[0][1] / total, told("holds", french, field=name, name=held[0][0] or told("empty", french), part=f"{100 * held[0][1] / total:.0f}")))
        if f in rates and every_rate:
            often = sorted(((v, k) for k, v in rates[f].every.items() if v >= 1.5 * every_rate and r.every.get(k, 0.0) >= max(5.0, 0.05 * total)), reverse=True)
            if often:
                notes.append((1, often[0][0] / every_rate / 10, told("rate", french, field=name, name=often[0][1], a=f"{often[0][0]:.0f}", b=f"{every_rate:.0f}")))
    if notes:
        out += ["", told("stands out", french, what="; ".join(t for _k, _v, t in sorted(notes, key=lambda x: (x[0], -x[1]))[:3]))]
    elif tables and counts:
        out += ["", told("spread" if causes or message else "spread places", french)]
    if not causes and not message:
        out += ["", told("no cause", french)]
    out += ["", *tables]
    if message and got[-1].lines:
        said = sorted(((v, k) for k, v in got[-1].every.items() if v and k and k not in ("None", "null")), reverse=True)[:3]
        if said and said[0][0] >= max(2.0, 0.02 * total):
            out += [f"- **{_cap(said_by(message, french))}**: " + "; ".join(f"\u201c{k[:140]}\u201d {say.fig(v, None, french)}" for v, k in said)]
    _lines, table = _table(["", "", what, told("part", french), told("usual", french)], rows, what)
    whole.title += told("also by", french, what=first_of(list(by_field), 4, french)) if by_field else ""
    return Found("\n".join(out), [whole], table, w, [r.query for r in by_field.values() if r.query])


def _cap(name: str) -> str:
    return name[:1].upper() + name[1:]


# --------------------------------------------------------------------------------------------- #
# when will it be reached
# --------------------------------------------------------------------------------------------- #
_HORIZON = re.compile(r"\b(?:(today|tonight|ce soir|aujourd'?hui)|(tomorrow|demain)|(this week|cette semaine)|(next week|la semaine prochaine)|(this month|ce mois(?:-ci)?)|(next month|le mois prochain)|(this year|cette annee))\b|"
                      r"\b(?:next|within|in|dans|d'ici|sous)\s+(?:the\s+next\s+|les\s+)?(\d{1,3})\s+(?:prochains?\s+)?(days?|weeks?|months?|jours?|semaines?|mois)\b")


def horizon(q: str, now: dt.datetime, french: bool) -> tuple[float, str]:
    """(the days until the end of "this week", how it is said); (0, ""): the question names none."""

    m = _HORIZON.search(norm(q))
    if not m:
        return 0.0, ""
    if m.group(8):
        n = int(m.group(8)) * (7 if re.match(r"week|semaine", m.group(9)) else 30 if re.match(r"month|mois", m.group(9)) else 1)
        return float(n), told("within", french, n=n)
    midnight = dt.datetime.combine(now.date(), dt.time())
    week, month = midnight + dt.timedelta(days=7 - now.weekday()), (midnight.replace(day=1) + dt.timedelta(days=32)).replace(day=1)
    ends = [midnight + dt.timedelta(days=1), midnight + dt.timedelta(days=2), week, week + dt.timedelta(days=7), month, (month + dt.timedelta(days=32)).replace(day=1), midnight.replace(month=1, day=1, year=now.year + 1)]
    n = next(i for i, g in enumerate(m.groups()[:7]) if g)
    said = (("today", "aujourd\u2019hui"), ("tomorrow", "demain"), ("this week", "cette semaine"), ("next week", "la semaine prochaine"), ("this month", "ce mois-ci"), ("next month", "le mois prochain"), ("this year", "cette ann\u00e9e"))[n]
    return (ends[n] - now).total_seconds() / 86400, said[int(french)]


_IN_USE = {finder.stem(w) for w in "used use usage in active running current currently open opened busy count number nb".split()}


def capacity_of(o: Any) -> Any:
    """(0.19.0) The metric of the same source that says how much there is of what this one says is used: tokens_in_use and tokens_total, connections_active and
    connections_max. Its name is the same but for the words of use and of capacity; never "max_usage", a peak. None: none, or several."""
    from supagent.light.several import _CAPACITY
    from supagent.models import KObject

    own = [finder.stem(t) for t in finder.name_tokens(o.name)]
    base = {t for t in own if t not in _IN_USE}
    if set(own) & _CAPACITY or not base:
        return None
    some = [x for x in db.session.query(KObject).filter(KObject.source_id == o.source_id, KObject.kind == "metric", KObject.gone_at.is_(None), KObject.metric_type == o.metric_type,
                                                        KObject.name.like(f"{o.name.partition('_')[0].replace('_', '')}%")).limit(2000)]
    fits = [x for x in some if (t := {finder.stem(w) for w in finder.name_tokens(x.name)}) & _CAPACITY and not t & _IN_USE and t - _CAPACITY == base]
    return fits[0] if len(fits) == 1 else None


def forecast(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    from supagent.light import resources, say
    from supagent.models import KObject

    french, what, (ident, by, how) = plan.french, plan.names[0], measure
    o, now = db.session.get(KObject, ident), shared.now
    if o is None:
        return None
    if o.kind != "metric":
        return _trend(username, measure, plan, shared, seconds, q)
    if how.get("resource"):                                    # a server's disks, each one: the fullest of a server says nothing of the next to be full
        how = {**how, "free": False}
        way = resources.RESOURCES[how["resource"]].ways[int(how["way"])]
        labels = M._labels_of(o)
        host = next(iter(hosts.among(labels)), "")
        by = [x for x in dict.fromkeys([*(M._alike(b, labels) or b for b in by), host, way.each]) if x]      # ("serveurs" is the label that names them)
    at = Shared(Window(now - dt.timedelta(hours=1), now, ""), now, where=shared.where, exact=True)
    name, got, ex = M.together(username, [(ident, lambda obj: M.ahead(obj, at, by, how))], seconds)[0]
    w = Window(now - dt.timedelta(days=M.PACE), now, dated(now - dt.timedelta(days=M.PACE), now, french))
    r = Reading(system="metric", board="", board_title="", title=_where(name or o.name, how, shared), called=what)
    if ex is not None or got is None:
        r.status, r.reason = "error" if ex is not None else "late", str(ex or "its server did not answer in time")[:200]
        return _unread([r], what, w, french)
    r, some, ends = got
    r.called = what
    if not some:
        r.status, r.reason = "empty", "no data in this period"
        return _unread([r], what, w, french)
    if list(some) == ["total"]:                                # (one figure: its own name, never "total")
        some, ends = {what: some["total"]}, {what: x for x in ends.values()}
    unit = r.unit
    limit = asking.value_limit(q, unit, finder.text_tokens(f"{what} {r.title}"))
    top = limit[1] if limit is not None else _reach(q, unit)
    left = top is None and not how.get("resource") and bool(resources.free_words() & {*finder.name_tokens(o.name), *finder.text_tokens(what)})
    if left:                                                   # (0.19.0) what is left of something ends at zero: the same sum, read from the other side
        some, ends, top = {k: (-v, -s) for k, (v, s) in some.items()}, {k: (-b, -a) for k, (a, b) in ends.items()}, 0.0
    top = top if top is not None else {"percent": 100.0, "percentunit": 1.0}.get(str(unit or ""))
    if top is None and (of := capacity_of(o)) is not None:     # (0.19.0) the metric beside it that says how many there are: what is used of them, read again in %
        labels = [x for x in M._labels_of(o) if x in M._labels_of(of)]
        plan.names = [told("of limit", french, what=what, name=of.name), *plan.names[1:]]
        return forecast(username, (ident, [b for b in by if b in labels], {**how, "agg": "usage", "of": of.name, "labels": labels, "title": f"{o.name} / {of.name}"}), plan, shared, seconds, q)
    if top is None:
        first = max(some, key=lambda k: some[k][0])
        return Found(told("no limit", french, what=what) + "\n\n" + told("highest", french, name=first, v=say.fig(some[first][0], unit, french)), [r], window=w)
    said, (days, when) = say.fig(top, unit, french), horizon(q, now, french)
    full = sorted((k for k, (v, _s) in some.items() if v >= 0.9995 * top), key=lambda k: -some[k][0])

    def level(k: str) -> str:
        return say.fig(abs(some[k][0]) if left else some[k][0], unit, french)
    soon = sorted(((top - v) / s, k) for k, (v, s) in some.items() if k not in full and s > 0 and (top - v) / s <= SOON * 3)
    within = [k for d, k in soon if d <= (days or 30)]
    out = []
    if full:
        out.append(told("full now", french, names=first_of([f"**{k}**" for k in full], 8, french)))
    out.append(told("full some", french, n=len(within), limit=said, horizon=when or told("within", french, n=30), days=M.PACE, names=first_of([f"**{k}**" for k in within], 8, french)) if within else
               told("full none", french, limit=said, horizon=when or told("within", french, n=30), days=M.PACE))

    def pace(v: float) -> str:
        v = -v if left else v
        if str(unit) in ("percent", "percentunit"):
            said_ = f"{100 * v if unit == 'percentunit' else v:+.2f} pts"
            return said_.replace(".", ",") if french else said_
        return ("+" if v >= 0 else "\u2212") + say.fig(abs(v), unit, french)

    def long(d: float) -> str:
        n = max(1, round(d))
        return told("day" if n == 1 else "days", french, n=n)
    if soon and soon[0][0] <= SOON:
        d, k = soon[0]
        out.append(told("full first", french, name=k, in_days=long(d), date=day_of(now + dt.timedelta(days=d), french), v=level(k), by=pace(some[k][1])))
    elif not full:
        k = max(some, key=lambda x: some[x][0])
        out += [told("empty far" if left else "full far", french, n=SOON), told("lowest" if left else "highest", french, name=k, v=level(k))]
    near = [(k, ends[k][1]) for k in some if k in ends and k not in full and top - ends[k][1] <= (top - some[k][0]) / 3]
    if near:                                                   # (it is far now, and it was close to its end one of these nights: no pace says that)
        out.append(told("was near", french, days=M.PACE, what=", ".join(f"**{k}** {say.fig(abs(v) if left else v, unit, french)}" for k, v in near)))
    when_ = {k: d for d, k in soon}
    order = sorted(some, key=lambda k: (k not in full, when_.get(k, 1e9), -some[k][0]))
    lines, table = _table([" / ".join(said_by(b) for b in by) or what, told("now", french), told("pace", french), told("reached in", french)],
                          [[k, level(k), pace(some[k][1]), "\u2013" if k not in when_ else long(when_[k])] for k in order], what, 8)
    return Found("\n".join([*out, "", *lines]), [r], table, w)


_REACHES = re.compile(r"\b(?:reach(?:es)?|hit|exceed|pass|get to|go (?:over|above)|atteindr\w*|atteint|depasser\w*|depasse)\s+(?:the\s+|les?\s+)?([\d][\d.,]*)\s?(%|[a-z]+)?")


def _reach(q: str, unit: str | None) -> float | None:
    """1000 for "when will the queue reach 1000?"."""

    m = _REACHES.search(norm(q))
    if not m:
        return None
    try:
        return asking.amount(m.group(1) + (m.group(2) if m.group(2) == "%" else ""), unit or "", "")
    except asking.Wrong:
        return None


def _trend(username: str, measure: tuple, plan: Any, shared: Shared, seconds: float, q: str) -> Found | None:
    """The records of an index per day, and the straight line through them."""
    from supagent.light import say

    french, what = plan.french, plan.names[0]
    top = _reach(q, None)
    r, values, there, w = _by_day(username, measure, shared, seconds)
    days = [d for d in there if d != f"{shared.now:%Y-%m-%d}"][-28:]
    if len(days) < 4:
        return None
    r.called = what
    some = [values.get(d, 0.0) for d in days]
    n, (slope, level) = len(some), M.pace(some)
    w = Window(dt.datetime.fromisoformat(days[0]), shared.now, dated(dt.datetime.fromisoformat(days[0]), shared.now, french))
    by = ("+" if slope >= 0 else "\u2212") + say.fig(abs(slope), r.unit, french)
    if top is None:
        return Found(told("no limit", french, what=what) + "\n\n" + told("highest", french, name=day_of(dt.datetime.fromisoformat(days[some.index(max(some))]), french), v=say.fig(max(some), r.unit, french)), [r], window=w)
    left = (top - level) / slope if slope > 0 else None
    if level >= top:
        text = told("full now", french, names=f"**{what}**, {say.fig(level, r.unit, french)}")
    elif left is None or left > SOON:
        text = told("full none", french, limit=say.fig(top, r.unit, french), horizon=told("within", french, n=SOON), days=n) + f" {_cap(told('now', french))}: {say.fig(level, r.unit, french)}, {by} {told('pace', french)}."
    else:
        text = told("full first", french, name=what, in_days=told("days", french, n=max(1, round(left))), date=day_of(shared.now + dt.timedelta(days=left), french), v=say.fig(level, r.unit, french), by=by)
    return Found(text, [r], window=w)


# --------------------------------------------------------------------------------------------- #
# what there is
# --------------------------------------------------------------------------------------------- #
_HAVE = {
    "none": ("**No metric and no index here is about {what}.** What there is:", "**Aucune m\u00e9trique ni aucun index ici ne parle de {what}.** Ce qu\u2019il y a :"),
    "servers": ("What I can read of the **servers** ({n} figures):", "Ce que je peux lire des **serveurs** ({n} chiffres) :"),
    "head": ("What I can read about **{what}** ({n}):", "Ce que je peux lire sur **{what}** ({n}) :"),
    "index": ("**{name}** (an index of records){about}", "**{name}** (un index d\u2019enregistrements){about}"),
    "metric": ("**{name}** ({kind}{unit}){about}", "**{name}** ({kind}{unit}){about}"), "gauge": ("a level", "un niveau"), "counter": ("a count", "un compteur"), "histogram": ("a distribution", "une distribution"), "other": ("a metric", "une m\u00e9trique"),
    "numbers": ("numbers", "nombres"), "words": ("split or keep by", "d\u00e9couper ou limiter par"), "labels": ("split or keep by", "d\u00e9couper ou limiter par"), "more": ("and {n} more", "et {n} de plus"),
    "others": ("{n} other sources are near: say more of what you look for to see them.", "{n} autres sources sont proches : pr\u00e9cisez ce que vous cherchez pour les voir."),
    "some": ("sources: {n}", "sources : {n}"), "some_metrics": ("metrics: {n}", "m\u00e9triques : {n}"),
    "indices": ("**{n} indices** are known, with {f} fields; {k} are on the dashboards.", "**{n} index** sont connus, avec {f} champs ; {k} sont sur les tableaux de bord."),
    "metrics": ("**{n} metrics** are known, **{k} are read** every day: {boards} by the dashboards, {ready} more by the ready figures (CPU, disks, databases, certificates...).",
                "**{n} m\u00e9triques** sont connues, **{k} sont lues** tous les jours : {boards} par les tableaux de bord, {ready} de plus par les chiffres pr\u00eats (CPU, disques, bases, certificats...)."),
    "rest": ("The other {n} are not used: they come only when a question names them.", "Les {n} autres ne sont pas utilis\u00e9es : elles ne viennent que si une question les nomme."),
    "table": ("| Exporter | Metrics | Read | Not read, for example |", "| Exporter | M\u00e9triques | Lues | Non lues, par exemple |"), "families": ("{n} other groups of names are not shown.", "{n} autres groupes de noms ne sont pas montr\u00e9s."),
    "inside": ("**{name}**: {n} records", "**{name}** : {n} enregistrements"), "dated": (", read by the date {field}", ", lus par la date {field}"), "fields": ("| Field | What it holds |", "| Champ | Ce qu\u2019il contient |"),
    "fields more": ("And {n} other fields.", "Et {n} autres champs."),
    "field of": ("**{name}** is a field of {n} indices:", "**{name}** est un champ de {n} index :"), "field of one": ("**{name}** is a field of {index}.", "**{name}** est un champ de {index}."),
    "shown": ("on the dashboards", "sur les tableaux de bord"), "ask": ("You can ask, for example:", "Vous pouvez demander, par exemple :"),
}
_ABOUT_METRICS = re.compile(r"\b(?:metrics?|metriques?|kpis?|indicateurs?)\b")
_ABOUT_INDICES = re.compile(r"\b(?:fields?|index(?:es)?|indices|champs?)\b")


_WHERE_IS = re.compile(r"\b(?:where(?:'s|s| is| are| can i find| do i find)|(?:which|what) ind(?:ex|exes|ices)|ou (?:est|sont|se trouve\w*|trouver)|quels? index)\b")
_THERE_ARE = re.compile(r"^\W*(?:(?:and|et|so)\s+)?(?:what|which|quels?|quelles?)\s+((?:[\w.-]+\s+){1,3}?)(?:exists?|(?:are|is) there|existent?(?:[- ]t[- ]ils)?|(?:il )?y a(?:[- ]t[- ]il)?|do (?:we|you) have|avons[- ]nous|a[- ]t[- ]on|"
                        r"are (?:possible|known|allowed|used)|sont possibles)\W*$")
_OF_A_NAME = frozenset(finder.stem(w) for w in "field fields column columns champ champs colonne colonnes index indices indexes have has hold holds contain contains contient ont where which what find found stored kept".split())


def of_a_field(q: str, words: list[str], sources: set[int], french: bool, only: list[tuple[int, str]] = ()) -> str | None:
    """(0.22.0) What is asked of a field itself, and of no record: "where is STATUS_INFO?" (the indices that have it, and what it holds in each), "job_events STATUS_INFO values, what are they?",
    "the deals index, what desks are there?", "what statuses exist?". It was a list of indices, or figures of all the records. `only`: the indices that the question names. None: another question."""
    from supagent.light import kpis

    ix, plain = finder.index(), norm(q.replace("\u2019", "'"))
    typed = [w for w in dict.fromkeys(re.findall(r"[A-Za-z@][\w@.]*\w", q)) if (re.search(r"[_.]", w) or w.isupper() and not q.isupper()) and any(finder.KINDS[ix.kinds[d]] == "field" and ix.sources[d] in sources for d in ix.by_name.get(w.lower(), ()))]
    if len(typed) == 1 and _WHERE_IS.search(plain) and not {w for w in words if w not in finder.ASKING} - _OF_A_NAME - set(finder.name_tokens(typed[0])):
        return where_is(typed[0], sources, french, only)
    asked = _THERE_ARE.match(plain)
    of_kind = asked is not None and not kpis.went_wrong(asked.group(1).split()[-1]) and (bool(only) or any(kpis.says_status(w) for w in asked.group(1).split()))
    if not (of_kind or len(typed) == 1 and re.search(r"\b(?:values?|valeurs?)\b", plain)):
        return None
    return values_of(q, words, sources, french, only, True) or (where_is(typed[0], sources, french, only) if typed else None)


def where_is(name: str, sources: set[int], french: bool, only: list[tuple[int, str]] = ()) -> str | None:
    """The indices that have this field, and what it holds in each, those of the dashboards first."""
    from supagent.knowledge import roles
    from supagent.models import KObject

    ix, found = finder.index(), {}
    for d in ix.by_name.get(name.lower(), ()):
        if finder.KINDS[ix.kinds[d]] == "field" and ix.sources[d] in sources and (not only or (int(ix.sources[d]), ix.parents[d]) in only):
            found.setdefault(ix.parents[d], d)
    some = sorted(found.values(), key=lambda d: -ix.boosts[d])
    lines, own = [], name
    for d in some[:WHERE_SHOWN]:
        f = db.session.get(KObject, int(ix.idents[d]))
        o = _object(int(ix.sources[d]), "index", ix.parents[d])
        its = roles.role(f.name, f.data_type, f.stats, (o.stats if o is not None else None) or {}, str(f.unit or "")) if f is not None else None
        own = f.name if f is not None else own
        lines.append(f"`{ix.parents[d]}`" + (f"{' :' if french else ':'} {roles.in_french(its.text) if french else its.text}" if its is not None else ""))
    if not lines:
        return None
    if len(some) == 1:
        return _HAVE["field of one"][int(french)].format(name=own, index=lines[0])
    return "\n".join([_HAVE["field of"][int(french)].format(name=own, n=len(some)), "", *(f"- {x}" for x in lines), *([_HAVE["more"][int(french)].format(n=len(some) - len(lines))] if len(some) > len(lines) else [])])


WHERE_SHOWN = 12


def values_of(q: str, words: list[str], sources: set[int], french: bool, only: list[tuple[int, str]] = (), asked: bool = False) -> str | None:
    """(0.21.0) "What statuses can a run have?": the values of the fields that say it, as they were learned, the source that the question names first. None: it asks no values, or none is known.
    (0.22.0) `asked`: it is known that values are asked. `only`: the indices that the question names, and no other. A field written whole, in capitals or not (position_label), is that one, of each source that has it."""
    from supagent.light import form, kpis

    if not asked and not re.search(form.VALUES, norm(q)):
        return None
    ix, own = finder.index(), [w for w in words if w not in _OF_VALUES]
    of_state = any(kpis.says_status(w) for w in re.findall(r"[a-z]+", norm(q)))
    named = [(h.source, "index" if h.kind != "metric" else "metric", h.parent if h.kind == "field" else h.name) for h in ix.named(q, sources)]
    whole = {w for w in re.findall(r"[a-z0-9@]+(?:[_.][a-z0-9]+)+", q.lower())}
    have = [(int(ix.sources[d]), "index" if finder.KINDS[ix.kinds[d]] == "field" else "metric", ix.parents[d]) for w in whole for d in ix.by_name.get(w, ()) if finder.KINDS[ix.kinds[d]] in ("field", "label") and ix.sources[d] in sources]
    ranked = [(s, "index", n) for s, n in only] or list(dict.fromkeys([*have, *named, *(x[:3] for x in ix.rank(own, (), sources, (), 30))]))
    found: list[tuple[float, str, str, list[str], int]] = []
    ranked = [x for n, x in enumerate(ranked) if x[1:] not in {y[1:] for y in ranked[:n]}]      # (the same index in two databases: once)
    for at, (source, what, name) in enumerate(ranked[:30]):
        o = _object(source, what, name)
        card = asking._card("S1", o, set(), [], set(own), set()) if o is not None else None
        for f, some in {**card.values, **_codes(source, card, own, whole)}.items() if card is not None else ():
            typed = f.lower() in whole or re.search(r"[_.A-Z]", f) is not None and re.search(rf"(?<![\w.]){re.escape(f)}(?![\w])", q) is not None      # (the name of a field, and no word: STATUS_INFO, never `job`)
            if not typed and (what == "metric" and f in ("job", "instance") or of_state and not kpis.is_status(f)):
                continue                                       # ("job status values": those of the status; the label `job` is a program of Prometheus)
            says = {w for w in own if finder.meaning(w) & set(finder.name_tokens(f))}
            if not some or f in card.keys or not (typed or says):
                continue
            about = {w for w in own if w not in says and finder.meaning(w) & set(finder.name_tokens(name))}
            found.append((-(10.0 * typed + 2.0 * len(says) + 3.0 * len(about) + (4.0 if (source, what, name) in named else 0.0)) + at / 100, f, name, some, max(card.many.get(f, 0), len(some))))
    if not found:
        return None
    short = [x for x in found if sum(map(len, x[3])) <= A_TEXT * len(x[3])]      # (0.21.0) ("what error categories": never the texts of the errors, when a field has categories)
    found = sorted(short or found, key=lambda x: x[0])
    alike: dict[tuple, list[Any]] = {}                         # (0.22.0) the indices whose field holds the same values are one line: a status that 16 indices have hid the one that was asked about
    for x in found:
        if x[0] <= found[0][0] + 1.5:
            alike.setdefault((x[1], tuple(sorted(x[3])), x[4]), []).append(x)
    best = [(*xs[0][:2], [x[2] for x in xs], *xs[0][3:]) for xs in alike.values()][:LINES_OF_VALUES]

    def line(f: str, names: list[str], some: list[str], n: int) -> str:
        more = f" {_HAVE['more'][int(french)].format(n=n - min(len(some), 25))}" if n > min(len(some), 25) else ""
        beside = f" {_HAVE['more'][int(french)].format(n=len(names) - 3)}" if len(names) > 3 else ""
        return f"**{f}** ({', '.join(f'`{x}`' for x in names[:3])}{beside}){' :' if french else ':'} {', '.join(some[:25])}{more}."
    return line(*best[0][1:]) if len(best) == 1 else "\n".join(f"- {line(*x[1:])}" for x in best)


LINES_OF_VALUES = 6


def _codes(source: int, card: asking.Card, words: list[str], whole: set[str]) -> dict[str, list[str]]:
    """(0.22.0) {EXIT_CODE: [0, 1, 2, 137]}: the numbers that are codes, of the fields that these words say. "exit codes list" gave the codes of another index, whose field is a word."""
    from supagent.models import KObject

    names = [f for f, kind in card.fields.items() if kind == "number" and (f.lower() in whole or any(finder.meaning(w) & set(finder.name_tokens(f)) for w in words))] if card.kind == "index" else []
    some = db.session.query(KObject).filter(KObject.source_id == source, KObject.kind == "field", KObject.parent == card.name, KObject.name.in_(names)).all() if names else []
    return {o.name: [str(v) for v in few] for o in some if (few := (o.stats or {}).get("few"))}


A_TEXT = 40                                                  # characters: a longer value is a text, no name
_OF_VALUES = frozenset(finder.stem(w) for w in "value values valeur valeurs possible possibles different distinct allowed known can could may have take be peut peuvent avoir prendre etre what which list".split())


def asked_in(text: str, french: bool) -> list[str]:
    """The questions that such a list proposes first."""
    head, _s, rest = text.partition("\n")
    return [x[2:] for x in rest.partition("\n\n")[0].split("\n") if x.startswith("- ")][:4] if head == _HAVE["ask"][int(french)] else []


_OF_A_MACHINE = re.compile(r"(?:node|windows|system)_|up$")


def of_servers(sources: set[int], french: bool) -> str | None:
    """(0.21.0) "What metrics on servers?": the ready figures that a source here has of its servers, each as it is asked. None: there is none."""
    from supagent.models import KObject

    here: list[str] = []
    for key, r in resources.RESOURCES.items():
        found = resources.find([key], {}, sources) if r.ways and not r.apart else []
        if any((o := db.session.get(KObject, i)) is not None and _OF_A_MACHINE.match(o.name) for i, _k, _w in found):
            here.append(resources.said(key, french))
    if not here:
        return None
    one = min(finder.index().servers, key=lambda s: (len(s), s), default="")
    asked = [f"{here[0]}{' de ' if french else ' of '}{one}"] if one else []
    asked.append(f"{here[0]} par serveur" if french else f"{here[0]} by server")
    return "\n".join([_HAVE["servers"][int(french)].format(n=len(here)), "", *(f"- {x}" for x in here), "", _HAVE["ask"][int(french)], *(f"- {x}" for x in asked)])


def inside(some: list[tuple[int, str]], words: list[str], french: bool) -> str:
    """(0.22.0) What an index holds: its records, the date they are read by, what each field is (knowledge.roles), what can be asked. `words`: only the fields that say them, when some do.
    Seen: "what is in the deals index?" gave the list of the exporters. "": nothing was learned of it."""
    from supagent.knowledge import roles

    out: list[str] = []
    names: set[str] = set()
    for source, name in some:
        o = _object(source, "index", name)
        if o is None or name.lower() in names or len(names) > 1:
            continue
        names.add(name.lower())
        fields, more = roles.fields_of(o, 200 if words else FIELDS_SHOWN)
        near = [x for x in fields if any(finder.meaning(w) & set(finder.name_tokens(x[0])) for w in words)] if words else []
        fields, more = (near[:FIELDS_SHOWN], max(0, len(near) - FIELDS_SHOWN)) if near else (fields[:FIELDS_SHOWN], more + max(0, len(fields) - FIELDS_SHOWN))
        if not fields:
            continue
        docs, dated_ = (o.stats or {}).get("docs"), (o.stats or {}).get("time_field")
        about = " ".join(str(o.description or "").split()) if str(o.description_source or "") != "llm" else ""
        out += [_HAVE["inside"][int(french)].format(name=o.name, n=f"{docs:,}" if isinstance(docs, int) else "?") + (_HAVE["dated"][int(french)].format(field=dated_) if dated_ else "") + "." + (f" {about[:200].rstrip('.')}." if about else ""), "",
                _HAVE["fields"][int(french)], "|---|---|", *(f"| {f} | {(roles.in_french(said) if french else said).replace('|', '/')} |" for f, said in fields), ""]
        if more:
            out += [_HAVE["fields more"][int(french)].format(n=f"{more:,}"), ""]
        card = asking._card("S1", o, set(), [], set(), set())
        if card is not None:
            out += [_HAVE["ask"][int(french)], *(f"- {x}" for x in _examples(card, french)[:3]), ""]
    return "\n".join(out).strip()


FIELDS_SHOWN = 14


def exists(q: str, words: list[str], sources: set[int], allowed: Any, french: bool) -> str | None:
    """What was learned about something: its sources, what each one says, what can be asked of it. None: nothing is near."""
    from supagent.models import KObject

    ix, plain = finder.index(), norm(q)
    if words and set(words) <= resources.THE_SERVERS and not _ABOUT_INDICES.search(plain) and (text := of_servers(sources, french)):
        return text
    named = [(h.source, "index" if h.kind != "metric" else "metric", h.parent if h.kind == "field" else h.name, 1.0) for h in ix.named(q, sources)]
    ranked = list(dict.fromkeys(named))
    if not ranked:                                             # its words are in them, never only a near meaning: "kafka" is no JVM memory
        ready = resources.about(words, True) or ([], False)
        ranked = [(o.source_id, "metric", o.name, 1.0) for i, _k, _w in resources.find(ready[0], {}, sources) if (o := db.session.get(KObject, i)) is not None]
        ranked += [x for x in ix.rank(words, ix.places(q, sources), sources, (), 40) if x[:3] not in {y[:3] for y in ranked}]
    kind = "metric" if _ABOUT_METRICS.search(plain) else "index" if _ABOUT_INDICES.search(plain) else ""
    if kind and any(k == kind for _s, k, _n, _v in ranked):
        ranked = [x for x in ranked if x[1] == kind]
    ranked = [x for x in ranked if x[3] >= max(asking.LOW, (asking.LEAST if kind else 0.75) * ranked[0][3])] if ranked else []      # ("what about risk": what is about it, not all that says the word)
    if not ranked:
        return None

    def say_(key: str, **kw: Any) -> str:
        return _HAVE[key][int(french)].format(**kw)
    from supagent.light.cards import cut

    out, asks, most = [say_("head", what=" ".join(w for w in re.findall(r"[\w:.&%-]+", q) if finder.stem(norm(w)) in set(words)) or ", ".join(x[2] for x in ranked[:2]), n=say_("some_metrics" if all(x[1] == "metric" for x in ranked) else "some", n=f"{len(ranked)}" + ("+" if len(ranked) >= 40 else ""))), ""], [], 12 if kind == "metric" else 4
    for source, what, name, _score in ranked[:most]:
        o = _object(source, what, name)
        card = asking._card("S1", o, set(), [], set(words) | {finder.stem(x) for w in words for x in finder.others(w)}, set()) if o is not None else None
        if o is None or card is None:
            continue
        about = re.sub(r"^(?:Probably|Likely)\s+", "", " ".join(str(o.description or o.backend_help or "").split()))
        about = f": {(about[:1].upper() + cut(about, 110)[1:]).rstrip('.')}." if about else "."
        if what == "metric":
            unit = M.unit_of(o.name, o.unit)
            out.append("- " + say_("metric", name=o.name, kind=say_(o.metric_type if o.metric_type in ("gauge", "counter", "histogram") else "other"), unit=f", {unit}" if unit else "", about=about) + _some(card, say_, most > 4))
        else:
            out.append("- " + say_("index", name=o.name, about=about) + _some(card, say_, False))
        asks += _examples(card, french)[:2]
    if len(ranked) > most:
        out += ["", say_("others", n=len(ranked) - most)]
    if asks:                                                   # (first what can be asked: it is what the person came for)
        out = [say_("ask")] + [f"- {a}" for a in dict.fromkeys(asks[:4])] + [""] + out
    return "\n".join(out)


def none_about(what: str, sources: set[int], french: bool) -> str:
    """No metric and no index has these words: said first, then what there is."""
    return "\n\n".join(x for x in (_HAVE["none"][int(french)].format(what=what), all_there_is(sources, french)) if x)


def all_there_is(sources: set[int], french: bool) -> str | None:
    """"Which metrics do we have?", "which ones are not used?": how many there are of each exporter, how many a dashboard or a ready figure reads, some
    of the others."""
    from supagent.models import KObject

    used, everybody = finder.index().used, resources.all_metrics()
    many: dict[str, list[int]] = {}
    left: dict[str, list[str]] = {}
    n: dict[str, int] = {"metric": 0, "index": 0, "field": 0}
    before = ""
    boards = ready = indices = 0
    for kind, name in db.session.query(KObject.kind, KObject.name).filter(KObject.source_id.in_(sorted(sources) or [0]), KObject.kind.in_(("metric", "index", "field")),
                                                                         KObject.gone_at.is_(None)).order_by(KObject.kind, KObject.name).yield_per(5000):
        if kind == "metric" and name == before:                # (the same name in two sources is one metric)
            continue
        before = name if kind == "metric" else before
        n[kind] += 1
        shown = f"{kind}:{name.lower()}" in used
        if kind == "index":
            indices += shown
        if kind != "metric":
            continue
        boards, ready = boards + shown, ready + (name in everybody and not shown)
        family = re.split(r"[_:]", name, maxsplit=1)[0] or name
        row = many.setdefault(family, [0, 0])
        row[0] += 1
        if shown or name in everybody:
            row[1] += 1
        elif len(left.setdefault(family, [])) < 2:
            left[family].append(name)
    if not n["metric"] and not n["index"]:
        return None
    out = []
    if n["index"]:
        out += [_HAVE["indices"][int(french)].format(n=f"{n['index']:,}", f=f"{n['field']:,}", k=f"{indices:,}"), ""]
    if n["metric"]:
        rest = n["metric"] - boards - ready
        out += [_HAVE["metrics"][int(french)].format(n=f"{n['metric']:,}", k=f"{boards + ready:,}", boards=f"{boards:,}", ready=f"{ready:,}") + (" " + _HAVE["rest"][int(french)].format(n=f"{rest:,}") if rest else ""), "",
                _HAVE["table"][int(french)], "|---|---|---|---|"]
        rows = sorted(many.items(), key=lambda x: (-x[1][0], x[0]))
        out += [f"| {k} | {a:,} | {b:,} | {', '.join(left.get(k, []))} |" for k, (a, b) in rows[:FAMILIES]]
        out += ["", _HAVE["families"][int(french)].format(n=len(rows) - FAMILIES)] if len(rows) > FAMILIES else []
    return "\n".join(out).strip()


FAMILIES = 12                                                # lines of that table


def _object(source: int, kind: str, name: str) -> Any:
    from supagent.models import KObject

    return db.session.query(KObject).filter_by(source_id=source, kind=kind, name=name).filter(KObject.gone_at.is_(None)).first()


def _some(card: Any, say_: Any, short: bool) -> str:
    """Its number fields, then what it can be split by, with some values."""
    numbers = [f + (f" ({card.units[f]})" if card.units.get(f) else "") for f, k in card.fields.items() if k == "number"]
    words = [f for f, k in card.fields.items() if k == "word" and (card.values.get(f) or card.kind == "metric") and f != "le"]
    words = [f for f in words if f not in card.keys] or words  # (a number for each record: nobody splits by it)
    words.sort(key=lambda f: not 1 < len(card.values.get(f) or []) <= 60)

    def some(names: list[str], most: int) -> str:
        return ", ".join(names[:most]) + (f" {say_('more', n=len(names) - most)}" if len(names) > most else "")
    if short:
        return f" {say_('labels')}: {some(words, 5)}." if words else ""
    return (f"\n  - {say_('numbers')}: {some(numbers, 4)}" if numbers else "") + (f"\n  - {say_('words')}: {some([w + (' (' + ', '.join(v[:24] for v in card.values[w][:3]) + ')' if card.values.get(w) else '') for w in words], 5)}" if words else "")


BAD = re.compile(r"^(?:fail\w*|error|erreur|killed|ko|late|timeout|abort\w*|reject\w*|cancel\w*|breach\w*|crash\w*)$", re.I)


def _examples(card: Any, french: bool) -> list[str]:
    """Questions that this source answers, in its own words."""
    from supagent.light.entities import is_thing

    known = resources.of_metric(card.name) if card.kind == "metric" else None
    title = (known.fr if french else known.title).lower().replace("cpu", "CPU").replace("jvm", "JVM") if known else re.sub(r"(?:_total|_bucket|_seconds|_bytes)+$", "", card.name) if card.kind == "metric" else re.split(r"[-_.]", card.name)[-1]
    status = next(((f, v) for f, some in card.values.items() for v in some if BAD.match(v)), None)
    thing = next((f for f, k in card.fields.items() if k == "word" and is_thing(f)), None) or next((f for f, v in card.values.items() if 1 < len(v) <= 40 and (status is None or f != status[0])), None)
    number = next((f for f, k in card.fields.items() if k == "number"), None)
    by = f" {'par' if french else 'by'} {'serveur' if french and hosts.is_server(thing) else said_by(thing)}" if thing else ""
    out = []
    if status:
        out.append((f"{title} {status[1]}{by} hier" if french else f"{status[1]} {title}{by} yesterday"))
    if number:
        out.append((f"{said_by(number)} moyen de {title}{by} cette semaine" if french else f"average {said_by(number)} of {title}{by} this week"))
    return out or [f"{title}{by} {'hier' if french else 'yesterday'}"]
