"""What the light mode says without the LLM: the fixed sentences (English, French), the figures as the LLM reads them
(compact, the unusual first), and as a person reads them (the answer shown while the LLM writes, and kept when it does
not answer)."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace
from typing import Any, Iterable

from supagent.knowledge.resolve import norm
from supagent.light import NAMES
from supagent.light.reading import ODD, RANK, Line, Reading, human
from supagent.light.window import Window

FRENCH = re.compile(r"[àâçéèêëîïôûùœ]|\b(?:le|la|les|des|du|est|sont|quel|quelle|quels|quelles|combien|pour|avec|sur|dans|une?|"
                    r"montre|donne|moi|etat|bonjour|salut|merci|tableaux?|pourquoi|comment|hier|jour|semaine|cette|ce|aujourd'?hui|"
                    r"y a|il y|des|mes|nos|rapport|fais|envoie|analyser|analysez|"
                    r"depuis|matin|soir|nuit|derni[eè]re?s?|heures?|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|panne|souci|probl[eè]me)\b", re.I)
ENGLISH = re.compile(r"\b(?:the|is|are|what|which|how|many|much|show|give|me|for|with|and|any|why|when|yesterday|today|last|of|"
                     r"dashboards?|please|does|did|do|was|were|every|send|tell|hi|hello|thanks|"
                     r"since|morning|evening|night|hours?|week|monday|tuesday|wednesday|thursday|friday|saturday|sunday|wrong|trouble)\b", re.I)

TEXTS: dict[str, tuple[str, str]] = {
    "help": ("I read your dashboards and metrics and tell you what is unusual. Ask me for example:",
             "Je lis vos tableaux de bord et vos métriques et je dis ce qui est inhabituel. Par exemple :"),
    "thanks": ("You're welcome.", "Avec plaisir."),
    "boards": ("{n} dashboards you can ask about:", "{n} tableaux de bord que vous pouvez interroger :"),
    "more_boards": ("…and {n} more. Name one, or a word of its title.", "…et {n} autres. Citez-en un, ou un mot de son titre."),
    "no_boards": ("No dashboard is known yet. An administrator can press **Refresh the dashboards** in AI agent settings, or "
                  "check that Superset, Grafana or Kibana is switched on there.",
                  "Aucun tableau de bord n'est encore connu. Un administrateur peut appuyer sur **Refresh the dashboards** dans "
                  "les réglages de l'agent, ou vérifier que Superset, Grafana ou Kibana y est activé."),
    "which": ("Several match. Which one? Answer with its number.", "Plusieurs correspondent. Lequel ? Répondez par son numéro."),
    "nothing": ("I found no dashboard or metric for **{what}**.", "Je n'ai trouvé ni tableau de bord ni métrique pour **{what}**."),
    "closest": ("The closest names:", "Les noms les plus proches :"),
    "try_list": ("Ask \"which dashboards do you know?\" for the list.", "Demandez « quels tableaux de bord connais-tu ? » pour la liste."),
    "write": ("I only read dashboards and metrics in this version: I do not create or change anything. I can analyse a "
              "dashboard, check a metric, or send you a daily report.",
              "Dans cette version je lis seulement les tableaux de bord et les métriques : je ne crée et ne modifie rien. Je peux "
              "analyser un tableau de bord, vérifier une métrique, ou vous envoyer un rapport quotidien."),
    "status_none": ("Which dashboards show the state of production? Name one here, or an administrator can choose them once in "
                    "AI agent settings (Production dashboards).",
                    "Quels tableaux de bord montrent l'état de la production ? Citez-en un ici, ou un administrateur peut les "
                    "choisir une fois dans les réglages de l'agent (Production dashboards)."),
    "some_normal": ("**{lost} panels could not be read**; nothing unusual on the {n} that could", "**{lost} panneaux n'ont pas pu être lus** ; rien d'inhabituel sur les {n} autres"),
    "all_normal": ("**All normal**: {n} panels read, none unusual", "**Tout est normal** : {n} panneaux lus, aucun inhabituel"),
    "one_normal": ("**Normal**: nothing unusual", "**Normal** : rien d'inhabituel"),
    "uncompared": ("Compared only in part, their history was not read in time: {what}.",
                   "Comparés en partie seulement, leur historique n'a pas été lu à temps : {what}."),
    "so_far": ("**Nothing unusual so far**", "**Rien d'inhabituel pour l'instant**"),
    "whole": ("Not limited to {who}, nothing in {them} says which one it is: {what}.",
              "Sans limite à {who}, rien dans {them} ne dit duquel il s'agit : {what}."),
    "not_limited": ("**{what}**: no source that I read has this name, so these figures are not limited to it.", "**{what}** : aucune source que je lis n'a ce nom, ces chiffres n'y sont donc pas limités."),
    "no_limit": ("**Not limited to \u201c{what}\u201d**: I could not apply this condition, these are all of them.", "**Sans la condition \u00ab {what} \u00bb** : je n'ai pas pu l'appliquer, tout est compt\u00e9."),
    "llm_silent": ("**The LLM did not answer in time**: the metrics and the indices were not asked. Ask again in a moment.",
                   "**Le LLM n'a pas r\u00e9pondu \u00e0 temps** : les m\u00e9triques et les index n'ont pas \u00e9t\u00e9 interrog\u00e9s. Reposez la question dans un moment."),
    "board_silent": ("**The LLM did not answer in time**: the metrics and the indices were not asked, these figures are read on dashboards. Ask again in a moment.",
                     "**Le LLM n'a pas r\u00e9pondu \u00e0 temps** : les m\u00e9triques et les index n'ont pas \u00e9t\u00e9 interrog\u00e9s, ces chiffres sont lus sur des tableaux de bord. Reposez la question dans un moment."),
    "board_instead": ("The metrics and the indices have nothing that fits: these figures are read on dashboards.", "Les métriques et les index n'ont rien qui corresponde : ces chiffres sont lus sur des tableaux de bord."),
    "not_all": ("{n} more panels of {what} were not read: name the one you want.", "{n} autres panneaux de {what} n'ont pas été lus : nommez celui qui vous intéresse."),
    "own": ("**No record in the period asked**: these figures are over {when}, and not compared with usual ones: {what}.",
            "**Aucun enregistrement sur la période demandée** : ces chiffres portent sur {when}, sans comparaison : {what}."),
    "method": ("**\"Usual\" is the median of the same hours over the 4 weeks before.**", "**« Habituel » est la médiane des mêmes heures sur les 4 semaines précédentes.**"),
    "method_days": ("**\"Usual\" was the median of the same hours of the days before** (this source keeps less than 3 weeks).",
                    "**« Habituel » était la médiane des mêmes heures des jours précédents** (cette source garde moins de 3 semaines)."),
    "method_last": ("For the last answer ({period}), each figure was compared with the same hours of {when}.", "Pour la dernière réponse ({period}), chaque chiffre a été comparé aux mêmes heures de {when}."),
    "method_rule": ("- The median is the middle value of these periods: one bad week does not move it.\n"
                    "- A figure is called unusual when it is at least {change}% away from the median **and** clearly outside the usual differences from week to week. "
                    "A few events more or less are ignored.\n"
                    "- With fewer than 3 periods of history, nothing is called unusual: the answer says there is not enough history.",
                    "- La médiane est la valeur du milieu de ces périodes : une mauvaise semaine ne la change pas.\n"
                    "- Un chiffre est dit inhabituel quand il s’écarte d’au moins {change} % de la médiane **et** sort nettement des écarts habituels d’une semaine à l’autre. "
                    "Quelques événements de plus ou de moins sont ignorés.\n"
                    "- Avec moins de 3 périodes d’historique, rien n’est dit inhabituel : la réponse dit qu’il manque de l’historique."),
    "method_done": ("Compared this way: {what}.", "Comparés ainsi : {what}."),
    "method_not": ("Not compared: {what}.", "Non comparés : {what}."),
    "method_where": ("Each value and its usual one are in *All the figures read*, under the answer; the dashboard is its source.",
                     "Chaque valeur et son habituelle sont dans *All the figures read*, sous la réponse ; sa source est le tableau de bord."),
    "unknown": ("I do not know **{what}**: no dashboard, no metric, no index and no document of the team that I read names it.",
                "Je ne connais pas **{what}** : aucun tableau de bord, aucune métrique, aucun index et aucun document de l’équipe que je lis ne le nomme."),
    "unknown_data": ("I do not know **{what}**: no dashboard, no metric and no index that I read has this name.",
                     "Je ne connais pas **{what}** : aucun tableau de bord, aucune métrique et aucun index que je lis n’a ce nom."),
    "named": ("*{what} (the map)*", "*{what} (la carte)*"),
    "unknown_near": ("Names close to it: {what}.", "Noms proches : {what}."),
    "asked_most_many": ("are first", "sont en tête"), "asked_least_many": ("are the lowest", "sont les plus bas"), "asked_each": (" each", " chacun"),
    "asked_most": ("is first", "est en tête"), "asked_least": ("is the lowest", "est le plus bas"), "asked_name": ("name", "nom"), "asked_value": ("value", "valeur"),
    "asked_odd": ("unusual", "inhabituel"), "asked_more": ("{n} more are in *All the figures read*, under the answer.", "{n} de plus dans *Tous les chiffres lus*, sous la réponse."),
    "asked_left": ("{n} others were read and are not listed: neither unusual nor among the first.", "{n} autres ont été lus et ne sont pas listés : ni inhabituels ni parmi les premiers."),
    "asked_zero": ("**None in this period**.", "**Aucun dans cette période**."),
    "days": ("Dates without hours, read by whole days ({when})", "Dates sans heures, lues par jours entiers ({when})"),
    "days_open": ("today is not over: not compared", "la journée n’est pas finie : sans comparaison"),
    "asked_without": ("**{n} of the {of}** without any, {when}: {what}.", "**{n} sur {of}** sans aucun, {when} : {what}."),
    "asked_all_have": ("**All {of} have some**, {when}: the fewest is **{name}**, **{v}**.", "**Les {of} en ont**, {when} : le plus petit nombre est **{name}**, **{v}**."),
    "asked_none_over": ("**None of the {n}** is {over}: {most} is **{name}**, **{v}**.", "**Aucun des {n}** n\u2019est {over} : {most} est **{name}**, **{v}**."),
    "asked_some_over": ("**{n} of the {of}** are {over}.", "**{n} sur {of}** sont {over}."), "asked_some_over_one": ("**1 of the {of}** is {over}.", "**1 sur {of}** est {over}."),
    "the highest": ("the highest", "le plus haut"), "the lowest": ("the lowest", "le plus bas"),
    "asked_unusual": ("**Unusual**: {what}.", "**Inhabituel** : {what}."), "asked_normal": ("Nothing unusual among them.", "Rien d’inhabituel parmi eux."),
    "asked_alone": ("There is not enough history to say what is usual.", "Pas assez d’historique pour dire ce qui est habituel."),
    "in_inventory": ("**{name}** is a server of the inventory of {repo}, in the groups {groups}.", "**{name}** est un serveur de l’inventaire de {repo}, dans les groupes {groups}."),
    "in_inventory_not_read": ("I could not look for it in the metrics and the indices in time: ask again in a moment.",
                              "Je n’ai pas pu le chercher à temps dans les métriques et les index : redemandez dans un instant."),
    "in_data": ("**{name}** is in the data: {what}. No dashboard shows it.", "**{name}** est dans les données : {what}. Aucun tableau de bord ne le montre."),
    "in_metrics": ("Ask one of its metrics by name, for example: {what}.", "Demandez une de ses métriques par son nom, par exemple : {what}."),
    "unknown_so_far": ("I did not find **{what}** among the names I learned, and some sources did not answer in time: ask again in a moment.",
                       "Je n’ai pas trouvé **{what}** parmi les noms appris, et des sources n’ont pas répondu à temps : redemandez dans un instant."),
    "in_inventory_not_data": ("No dashboard, metric or index that I read names it: I have no figure of it.", "Aucun tableau de bord, métrique ou index que je lis ne le nomme : je n’ai aucun chiffre sur lui."),
    "wanted": ("Also wanted for this answer, not read: {what}.", "Cherché aussi pour cette réponse, pas lu : {what}."),
    "soon": ("*The rest is being read now: ask again in a minute.*", "*Le reste est en cours de lecture : redemandez dans une minute.*"),
    "attention": ("**{k} of {n} panels need attention**", "**{k} panneaux sur {n} demandent votre attention**"),
    "attention_1": ("**{k} of {n} panels needs attention**", "**{k} panneau sur {n} demande votre attention**"),
    "attention_one": ("**Unusual**", "**Inhabituel**"),
    "no_usual": ("**No alert**, but not enough history to say whether these values are usual",
                 "**Aucune alerte**, mais pas assez d'historique pour dire si ces valeurs sont habituelles"),
    "no_values": ("**No value could be read**", "**Aucune valeur n'a pu être lue**"),
    "together": ("Same time: {what}.", "Au même moment : {what}."),
    "normal": ("Normal: {what}.", "Normal : {what}."),
    "no_data": ("**No data in this period**", "**Aucune donnée sur cette période**"),
    "quiet": ("**No data**: {what}. The same period of the weeks before has none either.", "**Aucune donnée** : {what}. La même période des semaines d’avant n’en a pas non plus."),
    "empty": ("No data in this period: {what}.", "Aucune donnée sur cette période : {what}."),
    "unread": ("Not read: {what}.", "Non lu : {what}."),
    "usually": ("usually", "d'habitude"), "peak": ("peak", "pic"), "usual_peak": ("usual peak", "pic habituel"), "at": ("on", "le"), "now": ("now", "maintenant"), "end": ("at the end", "à la fin"), "better": ("Better than usual: {what}.", "Mieux que d’habitude : {what}."),
    "average": ("on average", "en moyenne"), "new": ("not there before", "absent auparavant"),
    "source": ("Source", "Source"), "to": ("to", "au"),
    "llm_down": ("*The AI service did not answer ({why}): these are the figures, without its explanation.*",
                 "*Le service d'IA n'a pas répondu ({why}) : voici les chiffres, sans son explication.*"),
    "unsure": ("*Left out of the text: {what}, not found in the values read.*",
               "*Retiré du texte : {what}, absent des valeurs lues.*"),
    "pages": ("Team pages: {what}", "Pages de l'équipe : {what}"),
    "stale": ("no recent data", "pas de données récentes"),
    "only_reads": ("This service only reads. Daily reports are asked for, listed and stopped in supagent's own chat.",
                   "Ce service ne fait que lire. Les rapports quotidiens se demandent, se listent et s'arrêtent dans le chat de supagent."),
    "links_now": ("The links are read over the last 24 hours only. For figures of another period, name what you want: *failed jobs of {what} yesterday*.",
                  "Les liens sont lus sur les dernières 24 heures seulement. Pour les chiffres d'une autre période, dites lesquels : *échecs de {what} hier*."),
}


def is_french(question: str, before: bool | None = None) -> bool:
    """The question's language, English when nothing says; a word or a name alone keeps the conversation's."""
    fr, en = len(FRENCH.findall(question or "")), len(ENGLISH.findall(question or ""))
    if fr == en:
        return bool(before)
    return fr > en


def text(key: str, french: bool, **kw: Any) -> str:
    return TEXTS[key][1 if french else 0].format(**kw)


# --------------------------------------------------------------------------------------------- #
# for the LLM
# --------------------------------------------------------------------------------------------- #
def tokens(s: str) -> int:
    """About how many tokens a text is (names and figures: a little over 3 characters each)."""
    return int(len(s) / 3.2) + 1


def basis(readings: Iterable[Reading], french: bool | None = None) -> str:
    """What "usual" is in these figures: the 4 weeks before, or the days before for a source that keeps less. `french`: for
    a person, said only when it is not the weeks (None: for the LLM, always)."""
    done = [r for r in readings if r.compared]
    days = [r for r in done if r.against == "days"]
    if french is None:
        if not days:
            return "the same hours of the 4 weeks before"
        if len(days) == len(done):
            return "the same hours of the days before (its source keeps less than 3 weeks)"
        return "the same hours of the 4 weeks before, or of the days before for " + ", ".join(dict.fromkeys(r.title for r in days[:6]))
    if not days:
        return ""
    return "habituel = mêmes heures des jours d’avant (moins de 3 semaines d’historique)" if french else \
        "usual = same hours of the days before (less than 3 weeks of history)"


def _facts(x: Line, unit: str | None, level: bool) -> str:
    out = [("average " if level and x.last is not None else "") + human(x.value, unit)]
    if x.verdict == "new":
        out.append("none before")
    elif x.usual is not None:
        out.append(f"{'usual average' if level and x.peak is not None else 'usually'} {human(x.usual, unit)}" + (f" ({x.change:+.0f}%)" if x.change is not None and abs(x.change) >= 1 else ""))
    if level and x.verdict == "low":
        out.append(f"last {human(x.last, unit)}")
    elif level and x.peak is not None and (x.verdict in ODD or x.color):
        out.append(f"peak {human(x.peak, unit)}" + (f" at {x.peak_at}" if x.peak_at else "") +
                   (f" (usual peak {human(x.usual_peak, unit)})" if x.usual_peak is not None else ""))
        out.append(f"last {human(x.last, unit)}")
    if x.step:
        out.append(f"threshold crossed: {x.step}")
    if x.verdict in ("high", "low"):
        out.append(x.verdict.upper())
    elif x.verdict == "better":
        out.append("BETTER THAN USUAL")
    elif x.verdict == "spike":
        out.append("USUAL ON AVERAGE, UNUSUAL PEAK")
    return ", ".join(out)


def _odd(x: Line) -> bool:
    return x.verdict in ODD or bool(x.color)


STATES = {"alert": "ALERT", "unusual": "UNUSUAL", "stale": "NO RECENT DATA", "warning": "THRESHOLD CROSSED", "normal": "normal",
          "unknown": "NO VALUE"}


def _over(readings: Iterable[Reading]) -> str:
    return " This period is over: \"last\" and \"at its end\" are the values when it ended, not now." if any(r.over for r in readings) else ""


def for_llm(readings: list[Reading], w: Window, budget: int, focus: set[int] | None = None) -> str:
    """The figures in a few hundred tokens: the period, then a panel each, the unusual first; the panels the question
    names (`focus`) with their values, the others with one line. Cut at `budget` tokens, and said when it is."""
    focus = focus or set()
    lines = [f"PERIOD: {w.start:%a %d %b %Y %H:%M} to {w.end:%a %d %b %Y %H:%M} ({w.label}). \"usually\" is the median of "
             f"{basis(readings)}." + _over(readings)]
    used, left = tokens(lines[0]), 0
    worst: dict[tuple[str, str], int] = {}
    for r in readings:
        worst[(r.system, r.board_title)] = min(worst.get((r.system, r.board_title), 99), RANK[r.state])
    order = sorted(readings, key=lambda r: ((r.ident or id(r)) not in focus, worst[(r.system, r.board_title)], r.system,
                                            r.board_title, RANK[r.state]))
    board = None
    for r in order:
        head = []
        if (r.system, r.board_title) != board and r.system in NAMES:
            head.append(f"DASHBOARD {r.board_title} ({NAMES[r.system]})")
        elif (r.system, r.board_title) != board:
            head.append(f"SOURCE {r.board_title}")
        part = _panel(r, 12 if (r.ident or id(r)) in focus else 0)
        cost = tokens("\n".join(head + part))
        if used + cost > budget and used > budget // 3:
            part = part[:1]
            cost = tokens("\n".join(head + part))
            if used + cost > budget:
                left += 1
                continue
        board = (r.system, r.board_title)
        lines += head + part
        used += cost
    if left:
        lines.append(f"({left} more panels were read, all less important: not shown here)")
    same = together(readings)
    if same:
        lines.append("SAME TIME (peaks less than 45 minutes apart): " + "; ".join(same))
    return "\n".join(lines)


def _panel(r: Reading, wide: int) -> list[str]:
    name = f"- {r.title or 'panel'}"
    if r.status == "empty":
        return [f"{name}: read, no data in this period: nothing to say about it"]
    if r.status not in ("ok", "quiet"):
        return [f"{name}: {STATES[r.state]}: {r.reason or r.status}"]
    if r.status == "quiet":
        return [f"{name}: {r.reason}"]
    extra = "".join([f" [{r.note}]" if r.note else "", f" [data until {r.until}]" if r.until else "", f" [dates without hours: these are over {r.days}{', today not over: not compared' if r.open else ''}]" if r.days else "", f" [NO RECORD IN THE PERIOD: these are over {r.own}, not compared]" if r.own else "",
                     f" [{r.reason}]" if r.reason else "",
                     "" if any(x.verdict for x in r.lines) else " [no history to compare]"])
    odd = [x for x in r.lines if _odd(x)]
    calm = [x for x in r.lines if not _odd(x)]
    out = [f"{name}: {STATES[r.state]}{extra}"]
    for x in odd[:max(6, wide)]:
        out.append(f"    {x.name or r.title}: {_facts(x, r.unit, r.level)}")
    if len(odd) > max(6, wide):
        out.append(f"    {len(odd) - max(6, wide)} more unusual")
    if wide and calm:
        room = max(3, wide - len(odd))
        out += [f"    {x.name or r.title}: {_facts(x, r.unit, r.level)}" for x in calm[:room]]
        rest = len(calm) - room + r.more
        if rest > 0:
            out.append(f"    {rest} more, lower and normal")
    elif calm:
        out[0 if not odd else -1] += (" | " if odd else ": ") + ("normal: " if odd else "") + "; ".join(
            f"{x.name or r.title} {human(x.value, r.unit)}" for x in calm[:3]) + (
            f"; {len(calm) - 3 + r.more} more" if len(calm) + r.more > 3 else "")
    return out


# --------------------------------------------------------------------------------------------- #
# what happened at the same time
# --------------------------------------------------------------------------------------------- #
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _minutes(at: str) -> int | None:
    m = re.fullmatch(r"(\w{3}) (\d\d):(\d\d)", at or "")
    return DAYS.index(m.group(1)) * 1440 + int(m.group(2)) * 60 + int(m.group(3)) if m and m.group(1) in DAYS else None


def groups(readings: Iterable[Reading], within: int = 45) -> list[list[tuple[int, Reading, Line]]]:
    """The unusual lines of different panels whose peaks are close in time, group by group: often one incident."""
    peaks = [(at, r, x) for r in readings for x in r.lines[:8]
             if (at := _minutes(x.peak_at)) is not None and x.verdict in ("high", "spike")]
    peaks.sort(key=lambda p: p[0])
    out, i = [], 0
    while i < len(peaks):
        group = [p for p in peaks[i:] if p[0] - peaks[i][0] <= within]
        if len({p[1].title for p in group}) > 1:
            out.append(group)
        i += max(1, len(group))
    return sorted(out, key=lambda g: -len(g))[:3]


def _clock(minutes: int) -> str:
    return f"{DAYS[minutes // 1440]} {minutes % 1440 // 60:02d}:{minutes % 60:02d}"


def _named(r: Reading, x: Line) -> str:
    return f"{r.title} ({x.name})" if x.name and x.name != r.title else r.title


def together(readings: Iterable[Reading], within: int = 45) -> list[str]:
    """Each group in one line, its first time first."""
    return [f"{_clock(g[0][0])}: " + ", ".join(dict.fromkeys(_named(r, x) for _t, r, x in g[:6])) for g in groups(readings, within)]


def for_summary(readings: list[Reading], w: Window, budget: int) -> str:
    """What a summary or a "why" needs, grouped by the code: the peaks of one moment together, in the order of time; the
    other unusual figures, each said to be of another time or without one; the names of the normal panels."""
    out = [f"PERIOD: {w.start:%a %d %b %H:%M} to {w.end:%a %d %b %H:%M} ({w.label}). usual = {basis(readings)}.{_over(readings)}"]
    done: set[int] = set()

    def fact(r: Reading, x: Line, timed: bool) -> str:
        done.add(id(x))
        if x.peak is not None and x.peak_at and r.level:
            low = x.verdict == "low"
            said = f"average {human(x.value, r.unit)}" if low else f"peak {human(x.peak, r.unit)}"
            return f"- {_named(r, x)}: {said}" + ("" if low else f" at {x.peak_at}") + (
                f", usual peak {human(x.usual_peak, r.unit)}" if x.usual_peak is not None and not low else "" if x.usual is None else
                f", usual {human(x.usual, r.unit)}" if low else
                f" (its average {human(x.value, r.unit)}, usual average {human(x.usual, r.unit)})") + f", {'at its end' if r.over else 'now'} {human(x.last, r.unit)}"
        return f"- {_named(r, x)}: {human(x.value, r.unit)}" + (
            ", never before" if x.verdict == "new" else f", usual {human(x.usual, r.unit)}" if x.usual is not None else "") + (
            f" ({x.step})" if x.step else "") + ("; its time is not known" if timed else "")

    moments = groups(readings)
    for g in moments:
        first, last = g[0][0], g[-1][0]
        out.append(f"SAME TIME, {_clock(first)}" + (f" to {last % 1440 // 60:02d}:{last % 60:02d}" if last != first else "") + ":")
        out += [fact(r, x, True) for _t, r, x in g[:8]]
    rest = [(r, x) for r in sorted(readings, key=lambda r: RANK[r.state]) for x in r.lines[:6] if _odd(x) and id(x) not in done]
    if rest or any(r.state == "stale" for r in readings):
        out.append("OTHER UNUSUAL FIGURES (not at that time, no link known):" if done else "UNUSUAL FIGURES:")
        for r, x in rest:
            line = fact(r, x, bool(moments))
            if tokens("\n".join(out) + line) > budget:
                out.append("- others, less important")
                break
            out.append(line)
        out += [f"- {r.title}: no recent data ({r.reason})" for r in readings if r.state == "stale"]
    calm = [r.title for r in readings if r.state == "normal" and not r.partial]
    if calm:
        out.append("NORMAL: " + ", ".join(calm[:20]))
    unsure = [r.title for r in readings if _unsure(r)]
    if unsure:
        out.append("NOT COMPARED IN TIME (do not call them normal): " + ", ".join(unsure[:8]))
    lost = [r.title for r in readings if r.state == "unknown" and r.status != "empty"]
    if lost:
        out.append("NOT READ: " + ", ".join(lost[:8]))
    return "\n".join(out)


# --------------------------------------------------------------------------------------------- #
# for a person
# --------------------------------------------------------------------------------------------- #
def period(w: Window, french: bool, readings: Iterable[Reading] = ()) -> str:
    same = w.start.date() == w.end.date()
    out = f"{w.label} ({w.start:%d/%m %H:%M} {'à' if same and french else text('to', french)} {w.end:%H:%M})" if same else \
        f"{w.label} ({w.start:%d/%m %H:%M} {text('to', french)} {w.end:%d/%m %H:%M})"
    return out


def _beside(line: str) -> str:
    """A line of point() without its name, which may hold a ": " of its own."""
    return re.sub(r"^\*\*.*?\*\*\s?:\s*", "", line)


def point(r: Reading, x: Line, french: bool, alone: bool = False) -> str:
    """One unusual line: **panel, series**: figure, its usual, its peak. `alone`: its panel is named already."""
    name = r.title if not x.name or norm(x.name) in norm(r.title) else x.name if alone else f"{r.title}, {x.name}"
    out = fig(x.value, r.unit, french) + (f" {text('average', french)}" if r.level and x.last is not None else "")
    if x.verdict == "new":
        out += f", {text('new', french)}"
    elif x.usual is not None:
        out += f", {text('usually', french)} {fig(x.usual, r.unit, french)}" + (
            f" ({x.change:+.0f}%)" if x.change is not None and abs(x.change) >= 1 else "")
    if r.level and x.verdict == "low":                     # too low: its highest value says nothing
        out += f"; {text('end' if r.over else 'now', french)} {fig(x.last, r.unit, french)}" if x.last is not None else ""
    elif r.level and x.peak is not None and x.peak_at and x.peak != x.value:
        out += f"; {text('peak', french)} {fig(x.peak, r.unit, french)} {text('at', french)} {_day(x.peak_at, french)}"
        if x.usual_peak is not None:
            out += f" ({text('usual_peak', french)} {fig(x.usual_peak, r.unit, french)})"
        out += f", {text('end' if r.over else 'now', french)} {fig(x.last, r.unit, french)}"
    return f"**{name}**: {out}"


def checked(r: Reading, w: Window) -> dict[str, Any]:
    """A metric set for a thing, on its card: its state, its figure and its usual one (0.16.0)."""
    if r.state == "unknown" or not r.lines:
        return {"text": "no data in this period" if r.status == "empty" else f"not read: {r.reason or r.status}", "state": "", "period": w.label}
    x = min(r.lines, key=lambda x: (not _odd(x), -abs(x.change or 0)))
    said = _beside(point(r, x, False))
    wide = f" (for all: {r.note})" if r.note else ""
    return {"text": (f"{x.name}: " if len(r.lines) > 1 and x.name else "") + said + (f" and {len(r.lines) - 1} more, normal" if len(r.lines) > 1 else "") + wide, "period": r.days or w.label,
            "state": "" if r.note else "alert" if x.color == "bad" else "unusual" if _odd(x) else "normal"}


def _day(at: str, french: bool) -> str:
    if not french:
        return at
    d = dict(zip(DAYS, ("lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim.")))
    return f"{d.get(at[:3], at[:3])} {at[4:]}"


def _unsure(r: Reading) -> bool:
    """Nothing unusual was seen, but its usual values were not all read in time: not known to be normal."""
    return r.partial and r.state == "normal"


def not_read(readings: list[Reading]) -> int:
    """How many panels gave no answer (an empty one was read): "nothing unusual" is never said of them."""
    return sum(1 for r in readings if r.state == "unknown" and r.status != "empty")


def headline(readings: list[Reading], w: Window, french: bool, about: str = "") -> str:
    """The state in one line, told by the code and never by the LLM: how many panels need attention, over what period.
    `about`: the value the panels were filtered on."""
    read = [r for r in readings if r.state != "unknown"]
    odd = [r for r in read if r.state != "normal"]
    if not read:
        said = text("no_data" if readings and all(r.status == "empty" for r in readings) else "no_values", french)
    elif odd:
        said = text("attention_one", french) if len(read) == 1 else \
            text("attention" if len(odd) > 1 else "attention_1", french, k=len(odd), n=len(read))
    elif not any(x.verdict for r in read for x in r.lines):
        said = text("no_usual", french)
    else:
        said = text("one_normal", french) if len(read) == 1 else text("all_normal", french, n=len(read))
    lost = not_read(readings)
    if not odd and read and lost >= len(read):               # "all normal" is not said of what most panels did not say
        said = text("some_normal", french, n=len(read), lost=lost)
        return said + (f" {'pour' if french else 'for'} {about}" if about else "") + f", {w.label}."
    unsure = sum(1 for r in read if _unsure(r))              # (a sure count is given only when all of them were compared)
    if unsure and odd:
        said = said.replace("**", "**Au moins " if french else "**At least ", 1)
    elif unsure and any(x.verdict for r in read for x in r.lines):
        said = text("so_far", french)
    s = "s" if french else ""
    less = [f"{lost} {f'non lu{s if lost > 1 else str()}' if french else 'not read'}"] if lost and read else []
    less += [f"{unsure} {f'non comparé{s if unsure > 1 else str()} à temps' if french else 'not compared in time'}"] if unsure else []
    return said + (f" {'pour' if french else 'for'} {about}" if about else "") + (f" ({', '.join(less)})" if less else "") + f", {w.label}."


def brief(readings: list[Reading], w: Window, french: bool, most: int = 5, focus: set[int] | None = None,
          said: str | None = None, about: str = "") -> str:
    """The whole answer without the LLM: what is unusual, with its figures; what is normal; what was not read. `focus`:
    the panels the question names, their values given though normal. `said`: the LLM's few sentences, put between the state
    and the figures (they say what happened at the same time)."""
    read = [r for r in readings if r.state != "unknown"]
    odd = sorted((r for r in read if r.state != "normal"), key=lambda r: RANK[r.state])
    calm = [r for r in read if r.state == "normal" and not r.partial]
    lost = [r for r in readings if r.state == "unknown"]
    out = [headline(readings, w, french, about)]
    if said is not None:
        out += ["", said]
    points: list[str] = []
    after: list[str] = []
    asked = [r for r in read if (r.ident in (focus or ()) or about and r.system in ("metric", "field")) and r.lines]      # (a metric set for this thing is about it)
    if odd and len(asked) <= 3:                            # what the question names comes first, normal or not
        odd.sort(key=lambda r: r not in asked)
        points = [point(r, x, french) for r in asked if r.state == "normal" for x in r.lines[:2]]
        calm = [r for r in calm if r not in asked]
        most += len(points)
        if any(r in asked for r in odd):                   # one of them is unusual: that one first
            points, after = after, points
    for turn in range(3):                                  # each panel's first line, then the second ones
        for r in odd:
            if r.state == "stale":
                if turn == 0:
                    points.append(f"**{r.title}**: {text('stale', french)} ({r.reason})")
                continue
            lines = sorted((x for x in r.lines if _odd(x)), key=lambda x: not _cited(x, said))
            if turn < len(lines):
                points.append(point(r, lines[turn], french))
    points += after
    if not odd:                                            # a question on one thing: its value, though normal
        named = [r for r in read if r.ident in (focus or ())] or (read if len(read) <= 2 else [])
        if named and len(named) == 1:
            out[0] += f" **{named[0].title}**:"
        for r in named[:3]:
            points += [point(r, x, french, len(named) == 1) for x in r.lines[:most if len(named) == 1 else 2]]
    out += [""] + [f"- {p}" for p in points[:max(most, len(odd) if len(odd) <= 8 else most)]] if points else []
    same = together(readings)
    if same and said is None:
        out += ["", text("together", french, what="; ".join(same))]
    good = [(r, x) for r in calm for x in r.lines[:3] if x.verdict == "better"]
    if good and (odd or len(read) > 2):
        out += ["", text("better", french, what="; ".join(f"{_named(r, x)} {fig(x.value, r.unit, french)} ({text('usually', french)} {fig(x.usual, r.unit, french)})" for r, x in good[:4]))]
        calm = [r for r in calm if r not in [g for g, _x in good[:4]]]
    if calm and odd:
        out += ["", text("normal", french, what=", ".join(r.title for r in calm[:8]) + (f" (+{len(calm) - 8})" if len(calm) > 8 else ""))]
    if lost:
        out += ["", unread(lost, french)]
    slow = [r for r in read if r.partial]
    if slow:
        out += ["", text("uncompared", french, what=", ".join(r.title for r in slow[:5]) + (f" (+{len(slow) - 5})" if len(slow) > 5 else ""))]
    if slow or any(r.status == "late" and "ask for it alone" not in str(r.reason) for r in lost):
        out += ["", text("soon", french)]
    return "\n".join(out)


ROWS_SHOWN = 12


def asked(readings: list[Reading], w: Window, french: bool, said: str | None = None, top: int = 0, limit: tuple | None = None) -> str:
    """(0.15.0) The answer to a question asked of the data themselves, by the code: the figure, or who comes first and the table
    of the others, each against its usual. `said`: the LLM's sentences, when the question asks for a reason. `top`: the lines it asks for.
    `limit`: (">", 80.0, "80%"), only what is over it."""
    out: list[str] = [said, ""] if said else []

    def over(r: Reading) -> str:
        return (r.days.replace(" to ", " au ") if french else r.days) or w.label
    for r in [r for r in readings if r.state != "unknown"]:
        name = r.called or r.title                            # (0.18.0) the words the team taught; the source under the answer says what they are
        what = name if "_" in name.split(" ")[0] else name[:1].upper() + name[1:]
        lines = sorted(r.lines, key=lambda x: (1 if r.lowest else -1) * (x.value or 0.0))
        if limit is not None and lines:
            told, lines = _limited(r, lines, limit, french)
            out += [told, ""]
            if not lines:
                continue
        if len(lines) == 1:
            x = lines[0]
            who = f"**{x.name}**, " if x.name and norm(x.name) not in norm(r.title) and norm(x.name) not in norm(name) and x.name not in ("all", "total") else ""
            out += [f"{what}, {over(r)}: {who}{_beside(point(r, x, french)).replace(fig(x.value, r.unit, french), f'**{fig(x.value, r.unit, french)}**', 1)}.", ""]
            continue
        if not lines:                                         # (0.16.1) nothing came back, as in the weeks before: said, never "not enough history"
            out += [text("quiet" if r.status == "quiet" else "empty", french, what=f"{what}, {over(r)}"), ""]
            continue
        first = lines[0]
        usual = f" ({text('usually', french)} {fig(first.usual, r.unit, french)})" if first.usual is not None else ""
        same = [x.name for x in lines if fig(x.value, r.unit, french) == fig(first.value, r.unit, french)]
        names, many = ", ".join(f"**{n}**" for n in same[:3]), "_many" if len(same) > 1 else ""
        if many:                                           # (as many each: neither is the first alone)
            names, usual = names + (f" (+{len(same) - 3})" if len(same) > 3 else ""), text("asked_each", french)
        out += [f"{names} {text(('asked_least' if r.lowest else 'asked_most') + many, french)}: **{fig(first.value, r.unit, french)}**{usual}." if r.lowest or any(x.value for x in lines) else
                text("asked_zero", french), "", f"{what}, {over(r)}:", ""]
        compared, peaks = any(x.usual is not None for x in lines), r.level and not r.lowest and any(x.peak is not None for x in lines)
        head = [text("asked_name", french), text("average", french) if r.level else text("asked_value", french)] + ([text("usually", french)] if compared else []) + (
            [text("peak", french)] if peaks else []) + ([""] if compared else [])
        out += ["| " + " | ".join(h[:1].upper() + h[1:] for h in head) + " |", "|" + "---|" * len(head)]
        for x in lines[:top or ROWS_SHOWN]:
            cells = [x.name.replace("|", "/"), fig(x.value, r.unit, french)] + ([fig(x.usual, r.unit, french) if x.usual is not None else ""] if compared else []) + (
                [fig(x.peak, r.unit, french) if x.peak is not None else ""] if peaks else [])
            if compared:
                cells.append("**" + (text("new", french) if x.verdict == "new" else f"{x.change:+.0f}%" if x.change is not None else text("asked_odd", french)) + "**" if _odd(x) else "")
            out.append("| " + " | ".join(cells) + " |")
        odd = [f"{x.name} ({text('new', french) if x.verdict == 'new' else f'{x.change:+.0f}%' if x.change is not None else fig(x.value, r.unit, french)})" for x in lines if _odd(x)]
        if odd:
            out += ["", text("asked_unusual", french, what=", ".join(odd[:6]) + (f" (+{len(odd) - 6})" if len(odd) > 6 else ""))]
        elif compared:
            out += ["", text("asked_normal", french)]
        more = max(0, len(lines) - (top or ROWS_SHOWN))
        out += [""] + ([text("asked_more", french, n=more) + (" " + text("asked_left", french, n=r.more) if r.more else ""), ""] if more else [])
    known = [r for r in readings if r.state != "unknown"]
    if any(r.lines for r in known) and not any(x.usual is not None or r.open for r in known for x in r.lines):
        out += [text("asked_alone", french), ""]
    lost = [r for r in readings if r.state == "unknown"]
    if lost:
        out += [("" if known else text("no_data" if all(r.status == "empty" for r in lost) else "no_values", french) + f", {w.label}.\n\n") + unread(lost, french), ""]
    return "\n".join(out).strip()


OVER = {">": ("above", "au-dessus de"), ">=": ("at or above", "\u00e0 ou au-dessus de"), "<": ("below", "en dessous de"), "<=": ("at or below", "\u00e0 ou en dessous de")}


def _limited(r: Reading, lines: list[Line], limit: tuple, french: bool) -> tuple[str, list[Line]]:
    """(0.18.0) "Is there a server above 80%?": (yes or no and how many, the lines that are). Of all the names that were read, not only those kept to show."""
    from supagent.light.asking import within

    said = f"{OVER[limit[0]][int(french)]} {limit[2]}"
    if len(lines) == 1 and len(r.every) < 2:
        yes = within(lines[0].value, limit)
        return f"**{('Oui' if yes else 'Non') if french else ('Yes' if yes else 'No')}**, {'' if yes else 'pas ' if french else 'not '}{said}.", lines
    known = {x.name: x for x in lines}
    every = {**({k: v for k, v in r.every.items() if not set(known) - set(r.every)}), **{k: x.value for k, x in known.items()}}
    some = sorted((known.get(k) or replace(lines[0], name=k, value=v, usual=None, change=None, verdict="", last=None, peak=None, color="", step="") for k, v in every.items() if within(v, limit)),
                  key=lambda x: (1 if limit[0][0] == "<" else -1) * (x.value or 0.0))
    if not some:
        k, v = (min if limit[0][0] == "<" else max)(every.items(), key=lambda x: x[1] or 0.0)
        return text("asked_none_over", french, over=said, most=text("the lowest" if limit[0][0] == "<" else "the highest", french), name=k, v=fig(v, r.unit, french), n=len(every)), []
    return text("asked_some_over" + ("_one" if len(some) == 1 else ""), french, n=len(some), of=len(every), over=said), some


def without(r: Reading, names: list[str], w: Window, french: bool) -> str:
    """(0.18.0) "Which applications have no failed job?": of all the names there are, the ones that were not read, or the one that has the fewest."""
    have = {norm(k) for k, v in r.every.items() if v}
    none = [n for n in names if norm(n) not in have]
    if none:
        return text("asked_without", french, n=len(none), of=len(names), what=", ".join(f"**{n}**" for n in none[:20]) + (f" (+{len(none) - 20})" if len(none) > 20 else ""), when=w.label)
    k, v = min(r.every.items(), key=lambda x: x[1])
    return text("asked_all_have", french, of=len(names), name=k, v=fig(v, r.unit, french), when=w.label)


def _cited(x: Line, said: str | None) -> bool:
    """A line the LLM's sentences name: the list under them shows it, not another server of the same panel."""
    name = norm(x.name.split(",")[-1].strip()) if x.name else ""
    return bool(said and name) and re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", norm(said)) is not None


WHY_FR = [(re.compile(a), b) for a, b in (
    (r"no record in the last (\d+) weeks, by its time column (\S+?)(, nor over .*)?", r"aucun enregistrement depuis \1 semaines, d’après sa colonne de temps \2"),
    (r"slower than the others: it is still being read", "plus lent que les autres, encore en lecture"), (r"not read within (\d+) seconds", r"pas lu en \1 secondes"),
    (r"it takes more than (\d+) seconds, it is read apart", r"il lui faut plus de \1 secondes, il est lu à part"),
    (r"it takes more than (\d+) seconds, ask for it alone or open it", r"il lui faut plus de \1 secondes, demandez-le seul ou ouvrez-le"),
    (r"not read in the time given", "pas lu dans le temps imparti"), (r"its server is too busy.*", "son serveur est trop chargé"),
    (r"its server did not answer in time", "son serveur n’a pas répondu à temps"), (r"its server cannot be reached", "son serveur est injoignable"),
    (r"its data (\S+) is not in the database \(any more\)", r"ses données \1 ne sont pas (ou plus) dans la base"), (r"its server refuses the access", "son serveur refuse l’accès"), (r"you may not see this chart", "vous n’avez pas accès à ce graphique"),
    (r"you may not query its database", "vous n’avez pas accès à sa base"), (r"the chart is gone", "le graphique n’existe plus"), (r"its dataset is gone", "son jeu de données n’existe plus"),
    (r"their OpenSearch indices are in no database.*", "leurs index OpenSearch ne sont dans aucune base de Superset à laquelle vous avez accès"))]


def why(reason: str, french: bool) -> str:
    """A reason in the language of the answer (the unknown ones as their server wrote them)."""
    if french:
        for rx, said in WHY_FR:
            if rx.fullmatch(reason):
                return rx.sub(said, reason)
    return reason


def unread(lost: list[Reading], french: bool) -> str:
    """The panels without a value: the empty ones, then those not read, each reason once, a few names."""
    empty = list(dict.fromkeys(r.title or "?" for r in lost if r.status == "empty"))
    first = text("empty", french, what=", ".join(empty[:5]) + (f" (+{len(empty) - 5})" if len(empty) > 5 else "")) if empty else ""
    lost = [r for r in lost if r.status != "empty"]
    if not lost:
        return first
    by: dict[str, list[Reading]] = {}
    for r in lost:
        reason = re.sub(r"no OpenSearch database of Superset you may use has the indices .*",
                        "their OpenSearch indices are in no database of Superset you may use", r.reason or r.status)
        by.setdefault(reason, []).append(r)
    parts = []
    for reason, rs in sorted(by.items(), key=lambda x: -len(x[1]))[:3]:
        names = list(dict.fromkeys(r.title or "?" for r in rs))
        parts.append(f"{', '.join(names[:2])}{f' (+{len(names) - 2})' if len(names) > 2 else ''}: {why(reason, french)[:160]}")
    return (first + "\n\n" if first else "") + text("unread", french, what="; ".join(parts))


def quoted(readings: list[Reading], answer: str) -> list[Reading]:
    """The readings an answer takes its figures from (the same figure and, when the panel has several, the same name); one
    that shares a small number by chance is no source. All of them when none is recognised."""
    flat = re.sub(r"(?<=\d)[\s\u00a0\u202f,](?=\d{3}(?!\d))", "", norm(answer)).replace(",", ".")

    def weight(r: Reading, x: Line) -> float:
        if len(r.lines) > 1 and x.name and norm(x.name.split(",")[-1].strip()) not in flat:
            return 0.0
        best = 0.0
        for v in (x.value, x.peak, x.last):
            m = re.match(r"-?[\d.,]+", human(v, r.unit) if v is not None else "")
            figure = m.group(0).replace(",", "").rstrip(".") if m else ""
            if figure and re.search(rf"(?<![\d.]){re.escape(figure)}(?!\d|\.\d)", flat):
                best = max(best, 1.0 if len(re.sub(r"\D", "", figure)) >= 3 else 0.5 if len(figure) > 1 else 0.2)
        return best

    score = [sum(weight(r, x) for x in r.lines) for r in readings]
    most = max(score, default=0.0)
    return [r for r, n in zip(readings, score) if n >= max(0.2, 0.5 * most)] if most else readings


def fig(v: float | None, unit: str | None, french: bool) -> str:
    """A figure for a person: 5.26 min, 1,296; in French 5,26 min, 1 296."""
    out = human(v, unit)
    return out.replace(",", "\u202f").replace(".", ",") if french and v is not None else out


def sources(readings: list[Reading], w: Window, french: bool) -> str:
    """The dashboards the answer comes from, with their links, and the period read."""
    seen: dict[str, str] = {}
    for r in readings:
        if r.system in NAMES:
            name = f"{NAMES[r.system]}, {r.board_title}"
            seen.setdefault(name, f"[{r.board_title}]({board_link(r)}) ({NAMES[r.system]})" if r.link else name)
        else:
            seen.setdefault(f"{r.board_title}|{r.title}|{r.of}", f"{r.title}{', ' + r.of if r.of else ''} ({r.board_title})")
    late = max((r.until for r in readings if r.until), default="")
    apart: dict[str, list[str]] = {}
    for r in readings:
        if r.own:
            apart.setdefault(r.own, []).append(r.title)
    days: dict[str, bool] = {}
    for r in readings:
        if r.days:
            days[r.days] = days.get(r.days, False) or r.open
    whole = "".join(" · " + text("days", french, when=(d.replace(" to ", " au ") if french else d) + (", " + text("days_open", french) if now else "")) for d, now in days.items())
    shown = list(seen.values())
    return (f"{text('source', french)}: " + ", ".join(shown[:5]) + (f" (+{len(shown) - 5})" if len(shown) > 5 else "") +
            f" · {period(w, french)}" + (f" · {basis(readings, french)}" if basis(readings, french) else "") + (f" · {'données jusqu’au' if french else 'data until'} {late}" if late else "") + whole +
            "".join("\n\n" + text("own", french, when=when(own, french), what=", ".join(names[:6]) + (f" (+{len(names) - 6})" if len(names) > 6 else "")) for own, names in apart.items()))


def when(own: str, french: bool) -> str:
    """The period of figures read over another one than asked, in the language of the answer."""
    if not french:
        return own
    for a, b in (("the dashboard's own period, ", "la période propre au tableau de bord, "), ("its last records, up to ", "ses derniers enregistrements, jusqu’au "), ("all its records", "tous ses enregistrements")):
        own = own.replace(a, b)
    return own


def board_link(r: Reading) -> str:
    """A panel's link without the panel: the whole dashboard."""
    return re.sub(r"[?&]viewPanel=[^&#]*", "", r.link or "")


def table(readings: list[Reading], french: bool = False) -> dict[str, Any]:
    """Every figure read, for the page's table (Excel and CSV): one row per series, the unusual first."""
    rows: list[list[Any]] = []
    for r in sorted(readings, key=lambda r: RANK[r.state]):
        for x in r.lines:
            state = {"high": "HIGH", "low": "LOW", "new": "NEW", "better": "better"}.get(x.verdict, "") or \
                ({"bad": "ALERT", "warn": "WARNING"}.get(x.color, "") or ("normal" if x.verdict == "normal" else ""))
            rows.append([r.title, x.name or r.title, human(x.value, r.unit), human(x.usual, r.unit) if x.usual is not None else "",
                         f"{x.change:+.0f}%" if x.change is not None else "", state,
                         f"{human(x.peak, r.unit)} {x.peak_at}".strip() if x.peak is not None and x.peak_at else "", r.board_title])
        if not r.lines:
            rows.append([r.title, "", "", "", "", r.reason or r.status, "", r.board_title])
    columns = ["Panneau", "Série", "Valeur", "Habituel", "Écart", "État", "Pic", "Tableau de bord"] if french else \
        ["Panel", "Series", "Value", "Usual", "Change", "State", "Peak", "Dashboard"]
    return {"columns": columns, "rows": rows, "title": "Figures read" if not french else "Chiffres lus"}


def today(d: dt.datetime) -> str:
    return f"{d:%A %d %B %Y, %H:%M}"


def method(last: dict[str, Any], french: bool) -> str:
    """(0.14.3) How the usual values were made and what is called unusual, from what the last answer did: written by the code, the
    LLM was never told the rule."""
    from supagent.tools import USUAL_MIN_CHANGE

    done, days, no = ((last.get("basis") or {}).get(k) or [] for k in ("weeks", "days", "none"))
    out = [text("method_days" if days and not done else "method", french)]
    if last.get("period") and (done or days):
        a, b, label, _named = last["period"]
        start, end = dt.datetime.fromisoformat(a), dt.datetime.fromisoformat(b)
        w = Window(start, end, label, bool(_named))
        moments = [w.before(k).end for k in range(1, 5)] if done else [x.end for x in w.days_before()]
        out += ["", text("method_last", french, period=f"{label}, {start:%d/%m %H:%M} {text('to', french)} {end:%d/%m %H:%M}",
                         when=", ".join(f"{d:%d/%m}" for d in moments))]
    out += ["", text("method_rule", french, change=round(100 * USUAL_MIN_CHANGE))]

    def some(names: list[str]) -> str:
        return ", ".join(names[:6]) + (f" (+{len(names) - 6})" if len(names) > 6 else "")
    if done or days:
        out += ["", text("method_done", french, what=some(done + days))] + ([text("method_not", french, what=some(no))] if no else []) + ["", text("method_where", french)]
    return "\n".join(out)
