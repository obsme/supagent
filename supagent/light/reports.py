"""The daily report: asked in one sentence ("send me the production report every day at 8"), read like any question and
kept in its own conversation, where "why?" or "and yesterday?" go on from it.

* What it reads: the dashboards the sentence names, else the production dashboards of the settings (light.status_boards).
* When: once on each of its days, at its time, by the clock of the server. The beat task supagent.reports_tick looks every
  five minutes; a worker does it when no beat runs. A report whose time passed while the server was down is made up to
  reports.catch_up_hours late, else left for the next day.
* As whom: its owner, with their access at that moment. The figures come out even when the LLM does not answer."""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import time
from typing import Any

from superset import db

from supagent.knowledge.words import norm
from supagent.light import NAMES, finder, say, setting
from supagent.light import window as W
from supagent.light.reading import first_of

log = logging.getLogger(__name__)
TICK = "reports.tick"
ASKS = re.compile(r"\b(?:reports?|rapports?|bilan|synthese|summary)\b")
STOPS = re.compile(r"\b(?:stop|cancel|delete|remove|disable|pause|arrete[rz]?|supprime[rz]?|annule[rz]?|desactive[rz]?|plus de)\b")
SCHEDULES = re.compile(r"\b(?:send|schedule|every|each|set up|setup|create|prepare|plan|envoie[rz]?|envoyer|chaque|tous les|programme[rz]?|"
                       r"planifie[rz]?|cree[rz]?|prepare[rz]?)\b|\b(?:at|a)\s+\d{1,2}\s?(?:h|:|\.|am|pm|$)")
LISTS = re.compile(r"\b(?:my|which|what|list|show|mes|quels|liste[rz]?|voir)\b[^?.]{0,20}\b(?:reports|rapports)\b|"
                   r"\b(?:do i have|have i|ai[- ]je)\b[^?.]{0,20}\b(?:reports?|rapports?)\b")
OF_A_LIST = set("""my which what list show me all the are is there of do have get receive did any your you can please daily weekly scheduled planned active current every day week morning set up
report reports rapport rapports mes quels quelles sont les des la le liste lister listez voir montre montrez moi tous ai je est ce que qui recois planifies programmes quotidiens actifs chaque jour matin
now for and in on to we us our ont nous nos avons""".split())
OF_THE_DATA = re.compile(r"\b(?:late|delayed|missing|missed|failed|failing|broken|wrong|en retard|manquants?|echoues?)\b")
RECURS = re.compile(r"\b(?:every|each|chaque|tous les|toutes les)\s+(?:single\s+)?(?:day|morning|evening|night|weekday|working day|week|"
                    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|jours?|matins?|soirs?|semaines?|jours? ouvres?|lundis?|mardis?|mercredis?|"
                    r"jeudis?|vendredis?|samedis?|dimanches?)\b|\b(?:daily|weekly|quotidien\w*|journalier\w*|hebdomadaire\w*)\b")
TOO_OFTEN = re.compile(r"\b(?:every|each|chaque|toutes les)\s+(?:\d+\s+)?(?:hours?|minutes?|heures?|month|mois)\b|\b(?:hourly|monthly|mensuel\w*)\b")
WEEKLY = re.compile(r"\b(?:every|each|chaque|toutes les)\s+(?:week|semaines?)\b|\b(?:weekly|hebdomadaire\w*)\b")
SENDS = re.compile(r"\b(?:send|e-?mail|mail|tell|give|notify|brief|schedule|program|envoie[rz]?|envoyer|donne[rz]?|dis|dites|previens|"
                   r"prevenez|programme[rz]?|planifie[rz]?|resume[rz]?|summari[sz]e)\b")
STATUS = re.compile(r"\b(?:production|prod|status|state|statut|etat|health|sante|dashboards?|tableaux? de bord)\b")
PAST = re.compile(r"\b(?:last|past|previous|yesterday|derniers?|dernieres?|hier|passee?)\b")
QUESTION = re.compile(r"^\W*(?:why|how|what|when|which|who|where|is|are|was|were|has|have|does|did|pourquoi|comment|combien|quand|quels?|quelles?|qui|est[- ]ce)\b")
AT_ONCE = re.compile(r"\b(?:now|maintenant|right away|tout de suite|immediately)\b")
# a report asked for, and not the word in a question on data ("duration of the report jobs")
WANTED = re.compile(r"^\W*(?:(?:please|can you|could you|i want|i need|i would like|je veux|je voudrais|peux[- ]tu|un|une|the|le|a|my|mon)\s+)*"
                    r"(?:(?:me|moi|make|do|give|get|write|run|show|generate|create|prepare|send|fais|faire|donne[rz]?|envoie[rz]?|genere[rz]?|"
                    r"lance[rz]?|prepare[rz]?|cree[rz]?)[\s-]+(?:me\s+|moi\s+)?(?:the\s+|a\s+|an\s+|my\s+|le\s+|un\s+|mon\s+|la\s+|une\s+)*)?"
                    r"(?:[\w-]+\s+){0,2}(?:reports?|rapports?|bilan|synthese|summary)\b"
                    r"(?=\W*$|\W*\s(?:of|on|for|about|now|please|every|each|at|by|to|today|yesterday|this|last|right|daily|with|and|de|du|des|d|"
                    r"sur|pour|chaque|tous|toutes|a|par|maintenant|quotidien\w*|journalier\w*|hebdomadaire\w*|production|hier|et|avec)\b)")
TIME = re.compile(r"\b(\d{1,2})\s*(?:(?::|h|\.)\s*(\d{2})(?!\d)|h\b|(?=\s*(?:am|pm)\b))\s*(am|pm)?|\b(?:at|a)\s+(\d{1,2})\b(?!\s*(?:days|jours|[:.h]))")
ABOUT = re.compile(r"\b(?:reports?|rapports?|bilan|synthese|summary)\b.*?\b(?:on|about|for|of|regarding|sur|concernant|pour|de|du|des|d)\b(.+)")
NO_NAME = re.compile(r"every|each|weekdays?|working|business|mornings?|evenings?|nights?|noon|am|pm|please|send|e?mail|emails|mails|courriel|chaque|matins?|"
                     r"soirs?|nuits?|midi|minuit|ouvres?|semaine|weekly|hourly|quotidien\w*|journalier\w*|hebdomadaire\w*|partir|from|starting|until|envoie\w*|"
                     r"\d+h\d*|\d+(?:am|pm)|h|plait|svp|status|state|overall|general\w*|everything|platform|plateforme|systems?|systemes?|dashboards?")
DAY_WORDS = ({"monday", "lundi"}, {"tue", "tuesday", "mardi"}, {"wed", "wednesday", "mercredi"}, {"thu", "thursday", "jeudi"},
             {"fri", "friday", "vendredi"}, {"sat", "saturday", "samedi"}, {"sun", "sunday", "dimanche"})
DAY_NAMES = (("Monday", "lundi"), ("Tuesday", "mardi"), ("Wednesday", "mercredi"), ("Thursday", "jeudi"), ("Friday", "vendredi"),
             ("Saturday", "samedi"), ("Sunday", "dimanche"))
MONTHS_FR = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
# --------------------------------------------------------------------------------------------- #
# asked in the chat
# --------------------------------------------------------------------------------------------- #
def time_of(plain: str) -> tuple[int, int] | None:
    """The time written ("8:00", "8am", "7h30", "at 8"), on five minutes."""
    for m in TIME.finditer(plain):
        hour = int(m.group(1) or m.group(4))
        minute = int(m.group(2) or 0)
        half = m.group(3) or (re.match(r"\s*(am|pm)\b", plain[m.end():]) or [None, None])[1]
        if half == "pm" and hour < 12:
            hour += 12
        if half == "am" and hour == 12:
            hour = 0
        if hour < 24 and minute < 60:
            return hour, minute - minute % 5
    if re.search(r"\b(?:noon|midi)\b", plain):
        return 12, 0
    return None


def days_of(plain: str) -> list[int]:
    """[0..6], Monday 0; [] is every day."""
    if re.search(r"\b(?:weekdays?|working days?|business days?|week days|jours? ouvres?|en semaine|du lundi au vendredi|monday to friday)\b", plain):
        return [0, 1, 2, 3, 4]
    if WEEKLY.search(plain) and not any(set(re.findall(r"[a-z]+", plain)) & names for names in DAY_WORDS):
        return [0]
    words = {w.rstrip("s") if w.rstrip("s") in {d for g in DAY_WORDS for d in g} else w for w in re.findall(r"[a-z]+", plain)}
    return [i for i, names in enumerate(DAY_WORDS) if names & words]


def from_chat(username: str, q: str, french: bool, agent: Any) -> str | None:
    """What a sentence about a report asks: one now, one every day, the list, no more. None: not about a report."""
    plain = re.sub(r"\bpar rapport (?=a|au|aux|avec)\b", " ", norm(q))      # ("par rapport a la semaine derniere ?": compared with, no report)
    wish = intent(plain)
    if wish is None:
        return None
    user_id = _user_id(username)
    mine = of_user(user_id)
    if wish == "stop":
        return _stop(mine, plain, french)
    if wish == "list":
        if not mine and not _MINE.search(plain) and finder.stem("reports") in finder.index().subjects:
            return None                                        # (0.19.1) "show me the reports", nobody has one here, and an index holds the reports of the platform
        return _list(mine, french)
    if wish == "too often":
        return ("Un rapport arrive au plus une fois par jour, les jours choisis. Demandez par exemple « envoie-moi le rapport de production "
                "chaque jour à 8h »." if french else "A report comes once a day at most, on the days you choose. Ask for example \"send me the "
                "production report every day at 8:00\".")
    if wish == "schedule":
        return _create(user_id, plain, french, agent)
    boards, unknown = _named(plain, agent)
    if unknown and _of_the_data(unknown, agent):
        return None                                        # (0.19.0) "a summary of the failed jobs today": the jobs are asked, no dashboard
    if unknown:
        return _not_known(unknown, french, agent)
    said = compose(agent, boards or (mine[0].boards if len(mine) == 1 else None), french, period=W.read(q, agent.now, french))
    if not mine:
        said += "\n\n" + ("*Pour le recevoir chaque jour : « envoie-moi ce rapport chaque jour à 8h ».*" if french else
                          "*To get it every day: \"send me this report every day at 8:00\".*")
    return said


_MINE = re.compile(r"\b(?:my|mine|scheduled|planned|you send|do i (?:have|get|receive)|mes|planifies|programmes)\b")


def intent(plain: str) -> str | None:
    """What a sentence (already plain: no accent, small letters) wants of the reports: "stop", "list", "schedule", "now",
    "too often" (every hour), or None: it is a question on the data."""
    named, recurs = bool(ASKS.search(plain)), bool(RECURS.search(plain))
    often = bool(TOO_OFTEN.search(plain))
    if (m := WANTED.search(plain)) and OF_THE_DATA.search(re.split(r"\b(?:reports?|rapports?|bilan|synthese|summary)\b", m.group(0))[0]):
        return None                                        # (0.19.0) "late reports by desk": reports of the data, none that is made here
    if not named:                                          # "send me the production status every day at 8:15"
        about = STATUS.search(plain) and SENDS.search(plain) and not PAST.search(plain)
        return "schedule" if recurs and about else "too often" if often and about else None
    if STOPS.search(plain):
        return "stop"
    if LISTS.search(plain) and time_of(plain) is None:       # (0.19.0) and nothing more is asked: "which reports were late?" is a question on the data
        return None if set(re.findall(r"[a-z]{2,}", plain)) - OF_A_LIST else "list"
    if often and (WANTED.search(plain) or SENDS.search(plain)):
        return "too often"
    if QUESTION.match(plain):
        return None
    if AT_ONCE.search(plain) and (WANTED.search(plain) or STATUS.search(plain)):
        return "now"
    if (recurs or SCHEDULES.search(plain)) and (time_of(plain) is not None or recurs) and not PAST.search(plain):
        return "schedule"
    return "now" if WANTED.search(plain) else None


def _user_id(username: str) -> int:
    from superset.extensions import security_manager

    user = security_manager.find_user(username=username)
    if user is None:
        raise ValueError("unknown user")
    return user.id


def of_user(user_id: int) -> list[Any]:
    from supagent.models import Report

    return db.session.query(Report).filter(Report.user_id == user_id).order_by(Report.id).all()


def _named(plain: str, agent: Any) -> tuple[list[dict[str, str]], str]:
    """(the dashboards the sentence names, what it names and no dashboard is called): a whole title, else the words after
    "on", "for", "sur"... when they are all in a title ("a report on the shop every day at 8")."""
    from supagent.light import finder

    ix = finder.index()

    def allowed(d: int) -> bool:
        return d in ix.boards and agent.may_open(*ix.boards[d])

    hits, unknown = agent._titled(plain, ix, allowed), ""
    if not hits:
        m = ABOUT.search(plain)
        said = [w for w in re.findall(r"[a-z0-9]+", m.group(1) if m else "") if not w.isdigit() and len(w) > 1 and w not in finder.STOP and
                finder.stem(w) not in finder.ASKING and not NO_NAME.fullmatch(w) and not any(w.rstrip("s") in names for names in DAY_WORDS)]
        if said:
            found = ix.search([finder.stem(w) for w in said], ("board",), limit=6, allowed=allowed)
            hits = [h for h in found if h.share > 0.99]
            unknown = "" if hits else " ".join(said)
    return [{"system": h.system, "board": h.board, "title": h.name} for h in hits[:6]], unknown


def _of_the_data(words: str, agent: Any) -> bool:
    """A metric, an index or a field that this person may read has one of these words in its name, or as its value."""
    from supagent.light import finder

    ix = finder.index()
    return bool(ix.search([finder.stem(w) for w in words.split()], ("metric", "index", "field"), agent.sources(), 1) or ix.places(words, agent.sources()))


def _not_known(words: str, french: bool, agent: Any) -> str:
    """No report on something else than what was asked: the dashboard is not known, some that are."""
    from supagent.light import finder

    ix = finder.index()
    near = [h.name for h in ix.search([finder.stem(w) for w in words.split()], ("board",), limit=5, allowed=lambda d: d in ix.boards and agent.may_open(*ix.boards[d]))]
    near = near or [b.board_title for b in agent._status_boards()][:5]
    return (f"Aucun tableau de bord ne s'appelle « {words} »." if french else f"No dashboard is called \"{words}\".") + (
        (" Je connais par exemple : " if french else " I know for example: ") + ", ".join(near) + "." if near else "") + (
        " Écrivez son titre, ou « rapport de production »." if french else " Write its title, or \"production report\".")


def when(r: Any, french: bool) -> str:
    """"every day at 08:00", "Monday to Friday at 07:30"."""
    days = sorted(int(d) for d in r.days or [])
    at = f"{r.hour:02d}:{r.minute:02d}"
    if not days or len(days) == 7:
        return f"chaque jour à {at}" if french else f"every day at {at}"
    if days == [0, 1, 2, 3, 4]:
        return f"du lundi au vendredi à {at}" if french else f"Monday to Friday at {at}"
    names = ", ".join(DAY_NAMES[d][1 if french else 0] for d in days)
    return f"chaque {names} à {at}" if french else f"every {names} at {at}"


def _create(user_id: int, plain: str, french: bool, agent: Any) -> str:
    boards, unknown = _named(plain, agent)
    if unknown:
        return _not_known(unknown, french, agent)
    if not boards and not agent._status_boards():
        return agent._say("status_none")
    hour, minute = time_of(plain) or (8, 0)
    email = None
    if re.search(r"\b(?:e-?mails?|mail|courriel)\b", plain):
        email = _address(user_id)
    before = {x.id: (when(x, french), x.enabled, x.email, x.language) for x in of_user(user_id)}
    try:
        r, again = create(user_id, hour, minute, days_of(plain), boards, french, email)
    except ValueError as ex:
        return str(ex)
    names = [b["title"] for b in boards] or [b.board_title for b in agent._status_boards()]
    out = [("C'est noté" if french else "Done") + f": **{r.title}**, {when(r, french)}" + (
        f", {'aussi par e-mail à' if french else 'also by e-mail to'} {r.email}" if r.email else "") + "."]
    if again and before.get(r.id) == (when(r, french), r.enabled, r.email, r.language):
        out[0] += " " + ("(Il était déjà réglé ainsi.)" if french else "(It was already set like this.)")
    elif again:
        out[0] += " " + ("(L'heure de votre rapport existant a été changée.)" if french else "(The time of your existing report was changed.)")
    out.append(("Il lit : " if french else "It reads: ") + ", ".join(names) + ".")
    out.append("Chaque rapport arrive dans sa conversation, à gauche. Le bouton **Reports** permet de le lancer, le mettre en pause ou le "
               "supprimer." if french else
               "Each report arrives in its own conversation, on the left. **Reports** runs it now, pauses it or deletes it.")
    if re.search(r"\b(?:e-?mails?|mail|courriel)\b", plain) and not email:
        out.append("*Pas d'e-mail : votre compte n'a pas d'adresse, ou l'agent ne peut pas en envoyer.*" if french else
                   "*No e-mail: your account has no address, or the agent may not send any.*")
    if not running():
        out.append("*Attention : aucun planificateur ne tourne (Celery beat ou worker) ; un administrateur doit le démarrer pour l'envoi "
                   "automatique.*" if french else "*Warning: no scheduler runs (Celery beat or a worker): an administrator must start it for the "
                                                  "report to come by itself.*")
    return "\n\n".join(out)


def _address(user_id: int) -> str | None:
    from superset.extensions import security_manager

    if "send_email" in (setting("agent.disabled_tools", []) or []):
        return None
    address = str(getattr(security_manager.get_user_by_id(user_id), "email", "") or "").strip()
    try:
        from supagent.files import check_recipients

        check_recipients([address])
        return address
    except Exception:  # pylint: disable=broad-except   (no address, a domain that is not allowed)
        return None


def create(user_id: int, hour: int, minute: int, days: list[int], boards: list[dict[str, str]], french: bool,
           email: str | None) -> tuple[Any, bool]:
    """A report written, or the one the user has on the same dashboards with its new time: (report, changed)."""
    from supagent.models import Report

    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError("the time is not one of the day")
    mine = of_user(user_id)
    key = sorted((b["system"], b["board"]) for b in boards)
    r = next((x for x in mine if sorted((b["system"], b["board"]) for b in x.boards or []) == key), None)
    again = r is not None
    if r is None:
        most = max(1, int(setting("reports.max_per_user", 5) or 5))
        if len(mine) >= most:
            raise ValueError(f"Vous avez déjà {len(mine)} rapports (le maximum) : supprimez-en un d'abord." if french else
                             f"You already have {len(mine)} reports (the most allowed): delete one first.")
        r = Report(user_id=user_id)
        db.session.add(r)
    what = ", ".join(b["title"] for b in boards)[:120]
    r.title = (f"Rapport quotidien : {what or 'production'}" if french else f"Daily report: {what or 'production'}")
    r.hour, r.minute, r.days, r.boards = hour, minute - minute % 5, sorted(set(days)), boards
    r.language, r.enabled = "French" if french else "English", True
    r.email = email or (r.email if again else None)
    now = dt.datetime.now()
    # its time today is past already: from tomorrow
    r.last_day = now.date().isoformat() if (now.hour, now.minute) >= (r.hour, r.minute) else None
    db.session.commit()
    return r, again


def _list(mine: list[Any], french: bool) -> str:
    if not mine:
        return ("Vous n'avez aucun rapport. Demandez par exemple « envoie-moi le rapport de production chaque jour à 8h »." if french else
                "You have no report. Ask for example \"send me the production report every day at 8:00\".")
    return "\n".join([("Vos rapports :" if french else "Your reports:"), ""] + [
        f"- **{r.title}**, {when(r, french)}" + ("" if r.enabled else (" (en pause)" if french else " (paused)")) for r in mine])


def _stop(mine: list[Any], plain: str, french: bool) -> str:
    on = [r for r in mine if r.enabled]
    if not on:
        return "Vous n'avez aucun rapport actif." if french else "You have no active report."
    named = [r for r in on if any(norm(b["title"]) in plain for b in r.boards or [])] or on
    if len(named) > 1 and not re.search(r"\b(?:all|every|tous|toutes)\b", plain):
        return (("Lequel ? Dites son tableau de bord, ou utilisez **Reports**.\n\n" if french else
                 "Which one? Name its dashboard, or use **Reports**.\n\n") + _list(named, french))
    for r in named:
        r.enabled = False
    db.session.commit()
    return (("En pause : " if french else "Paused: ") + ", ".join(f"**{r.title}**" for r in named) + ". " +
            ("Il se reprend ou se supprime dans **Reports**." if french else "Resume or delete it in **Reports**."))


# --------------------------------------------------------------------------------------------- #
# written
# --------------------------------------------------------------------------------------------- #
def compose(agent: Any, boards: list[dict[str, str]] | None, french: bool, before: list[str] | None = None,
            period: W.Window | None = None) -> str:
    """The report's text: the state in one line, a short summary, what changed since the last one, a row per dashboard,
    the unusual figures. `period`: the one asked, else the last 24 hours."""
    from supagent.light.agent import Target

    agent.french = french
    if not hasattr(agent, "now"):
        from supagent.common import now

        agent.now = now()
    pairs = [(b["system"], b["board"]) for b in boards or [] if agent.may_open(b["system"], b["board"])] or \
        [(b.system, b.board) for b in agent._status_boards()]
    if not pairs:
        return agent._say("status_none")
    step = agent._step("report", {})
    agent.whole = True
    target = agent._made(Target(cards=agent._in_turn(pairs), window=period or W.default(agent.now, french)))
    readings = agent._read(target)
    odd = [r for r in readings if r.state not in ("normal", "unknown")]
    keys = sorted({f"{r.title}: {x.name}" if x.name and x.name != r.title else r.title for r in odd for x in r.lines if say._odd(x)} |
                  {r.title for r in odd if r.state == "stale"})
    step["args"] = {"state": {**agent._state(target, ""), "odd": keys[:200]}}
    agent._end(step, f"{len(odd)} / {len(readings)}")
    known = [r for r in readings if r.state != "unknown"]
    d = agent.now
    day = f"{DAY_NAMES[d.weekday()][1]} {d.day} {MONTHS_FR[d.month - 1]} {d.year}" if french else f"{d:%A} {d.day} {d:%B %Y}"
    head = f"**{'Rapport de production' if french else 'Production report'}, {day}** · {say.period(target.window, french)}"
    state = say.headline(readings, None, french)              # (0.19.0) the same sentence as in the chat
    points = [say.point(r, x, french) for r in say.worst_first(odd) for x in r.lines if say._odd(x)][:10]
    figures = ("**Chiffres inhabituels**\n\n" if french else "**Unusual figures**\n\n") + "\n".join(f"- {p}" for p in points) if points else ""
    same = say.together(readings)
    tail = [x for x in (_changes(keys, before, french), _by_board(readings, french), figures,
                        agent._say("together", what="; ".join(same)) if same else "",
                        say.unread([r for r in readings if r.state == "unknown"], french) if len(known) < len(readings) else "",
                        say.sources(known or readings, target.window, french)) if x]
    agent.partial = "\n\n".join([head, state] + tail)
    summary = ""
    if odd and int(setting("light.max_llm_calls", 2) or 0) > 0:
        try:
            agent._short = True
            summary = agent._llm_answer("Rapport quotidien de production" if french else "Daily production report", [], target, readings, 1)
        except Exception as ex:  # pylint: disable=broad-except   (the report comes out with its figures)
            from supagent.runner import Cancelled

            if isinstance(ex, Cancelled):
                raise
            from supagent.light.agent import _why

            db.session.rollback()
            log.warning("supagent: a report without its summary: %s", ex)
            summary = agent._say("llm_down", why=_why(ex))
    return "\n\n".join(x for x in [head, state, summary] + tail if x)


def _changes(keys: list[str], before: list[str] | None, french: bool) -> str:
    """Against the last report: what is new, what is over."""
    if before is None:
        return ""
    new, over = [k for k in keys if k not in set(before)], [k for k in before if k not in set(keys)]
    if not new and not over:
        return ("Depuis le dernier rapport : rien de nouveau." if french else "Since the last report: nothing new.") if keys else ""

    def some(items: list[str]) -> str:
        return first_of(items, 5, french)

    parts = [f"{'nouveau' if french else 'new'}: {some(new)}"] if new else []
    parts += [f"{'terminé' if french else 'over'}: {some(over)}"] if over else []
    return ("**Depuis le dernier rapport** : " if french else "**Since the last report**: ") + "; ".join(parts) + "."


def _by_board(readings: list[Any], french: bool) -> str:
    boards: dict[tuple[str, str], list[Any]] = {}
    for r in readings:
        boards.setdefault((r.system, r.board_title), []).append(r)
    rows = ["| Tableau de bord | État | À regarder |" if french else "| Dashboard | State | To look at |", "|---|---|---|"]
    for (system, title), rs in boards.items():
        odd = [r for r in rs if r.state not in ("normal", "unknown")]
        read = [r for r in rs if r.state != "unknown"]
        link = say.board_link(rs[0])
        name = f"[{title.replace('|', '/')}]({link})" if link else title.replace("|", "/")
        state = ("non lu" if french else "not read") if not read else ("normal" if not odd else
                 f"{len(odd)} {'inhabituel(s) sur' if french else 'unusual of'} {len(read)}")
        rows.append(f"| {name} ({NAMES.get(system, system)}) | {state} | {first_of([r.title.replace('|', '/') for r in odd], 4, french) or '-'} |")
    return "\n".join(rows)


# --------------------------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------------------------- #
def open_message(r: Any) -> int:
    """The report's next answer, waiting, in its conversation (made at its first run): its message id."""
    from supagent.models import Conversation, Message

    conv = db.session.get(Conversation, r.conversation_id) if r.conversation_id else None
    if conv is None or conv.user_id != r.user_id:
        conv = Conversation(user_id=r.user_id, title=(r.title or "Daily report")[:120])
        db.session.add(conv)
        db.session.flush()
        r.conversation_id = conv.id
    busy = db.session.query(Message).filter(Message.conversation_id == conv.id, Message.status.in_(("pending", "running"))).first()
    if busy is not None:
        return busy.id
    db.session.add(Message(conversation_id=conv.id, role="user", content=r.title or "Daily report", status="done"))
    m = Message(conversation_id=conv.id, role="assistant", status="pending", steps=[{"tool": "report", "status": "pending", "args": {"report": r.id}}])
    db.session.add(m)
    conv.updated_at = dt.datetime.utcnow()
    r.last_status, r.last_error, r.last_at = "running", None, dt.datetime.utcnow()
    db.session.commit()
    return m.id


def of_message(m: Any) -> int | None:
    """The report a waiting answer is for."""
    first = (m.steps or [None])[0]
    if isinstance(first, dict) and first.get("tool") == "report" and first.get("status") == "pending":
        return (first.get("args") or {}).get("report")
    return None


def answer(agent: Any, report_id: int, earlier: list[Any]) -> tuple[str, list[dict[str, Any]]]:
    """The answer of a report's message (runner.run_answer): what changed is told against its last one."""
    from supagent.models import Report

    r = db.session.get(Report, report_id)
    if r is None:
        return "This report was deleted.", []
    before = None
    for m in reversed(earlier or []):
        if m.role != "assistant" or m.status != "done":
            continue
        for s in m.steps or []:
            state = (s.get("args") or {}).get("state") if isinstance(s, dict) else None
            if isinstance(state, dict) and "odd" in state:
                before = list(state["odd"])
        if before is not None:
            break
    text = compose(agent, r.boards or None, r.language == "French", before)
    return text, agent._done(text)[1]


def after(report_id: int, message_id: int) -> None:
    """A report's run is over: its state kept, its e-mail sent."""
    from supagent.models import Message, Report

    r, m = db.session.get(Report, report_id), db.session.get(Message, message_id)
    if r is None or m is None:
        return
    r.last_status = "done" if m.status == "done" else "error"
    r.last_error = None if m.status == "done" else str(m.content or m.status)[:1000]
    r.last_seconds = (dt.datetime.utcnow() - r.last_at).total_seconds() if r.last_at else None
    db.session.commit()
    if m.status == "done" and r.email:
        try:
            from superset.extensions import security_manager

            from supagent.files import send_email
            from supagent.security import acting_as

            with acting_as(security_manager.get_user_by_id(r.user_id).username):
                send_email([r.email], f"{r.title}, {dt.date.today():%d/%m/%Y}", _absolute(m.content or ""))
        except Exception as ex:  # pylint: disable=broad-except   (the report is in the chat; the page says why no e-mail)
            db.session.rollback()
            r = db.session.get(Report, report_id)
            r.last_error = f"not sent by e-mail: {str(ex)[:400]}"
            db.session.commit()
            log.warning("supagent: report %s: %s", report_id, r.last_error)


def lost(conversation_id: int) -> None:
    """(0.19.0) The process that made a report died, and there is no time left to make it again: the page says so."""
    from supagent.models import Report

    db.session.query(Report).filter(Report.conversation_id == conversation_id, Report.last_status == "running").update(
        {"last_status": "error", "last_error": "the process that made it was stopped"}, synchronize_session=False)
    db.session.commit()


def _absolute(text: str) -> str:
    """Superset's own links with its address, for an e-mail."""
    from flask import current_app

    base = str(current_app.config.get("WEBDRIVER_BASEURL_USER_FRIENDLY") or current_app.config.get("WEBDRIVER_BASEURL") or "").rstrip("/")
    return re.sub(r"\]\((/[^)]*)\)", lambda m: f"]({base}{m.group(1)})", text) if base else text


# --------------------------------------------------------------------------------------------- #
# on time
# --------------------------------------------------------------------------------------------- #
def due(r: Any, now: dt.datetime) -> bool:
    """On its day, its time past by less than reports.catch_up_hours, not made today."""
    if not r.enabled or (r.days and now.weekday() not in [int(d) for d in r.days]) or r.last_day == now.date().isoformat():
        return False
    late = (now - now.replace(hour=r.hour, minute=r.minute, second=0, microsecond=0)).total_seconds()
    return 0 <= late <= 3600 * max(1, int(setting("reports.catch_up_hours", 6) or 6))


def tick(now: dt.datetime | None = None) -> list[int]:
    """The reports due now, each claimed once whatever the number of beats and workers: their ids."""
    from supagent.models import Report

    seen()
    if not setting("reports.enabled", True):
        return []
    now = now or dt.datetime.now()
    today, out = now.date().isoformat(), []
    for r in db.session.query(Report).filter(Report.enabled.is_(True)).all():
        if due(r, now):
            n = db.session.query(Report).filter(Report.id == r.id, (Report.last_day.is_(None)) | (Report.last_day != today)).update(
                {"last_day": today}, synchronize_session=False)
            db.session.commit()
            if n:
                out.append(r.id)
    return out


def seen() -> None:
    """The scheduler looked: the page says when it does not any more."""
    from supagent.models import Meta

    row = db.session.query(Meta).filter(Meta.key == TICK).first()
    if row is None:
        db.session.add(Meta(key=TICK, value=json.dumps(time.time())))
    else:
        row.value = json.dumps(time.time())
    db.session.commit()


def running() -> bool:
    """A scheduler looked in the last quarter of an hour."""
    from supagent.models import Meta

    row = db.session.query(Meta).filter(Meta.key == TICK).first()
    try:
        return row is not None and time.time() - float(json.loads(row.value)) < 900
    except (TypeError, ValueError):
        return False


def run(report_id: int) -> int | None:
    """A report made here and now: its message id."""
    from supagent.models import Report
    from supagent.runner import run_answer

    r = db.session.get(Report, report_id)
    if r is None:
        return None
    mid = open_message(r)
    run_answer(mid)
    return mid


def to_json(r: Any) -> dict[str, Any]:
    return {"id": r.id, "title": r.title, "hour": r.hour, "minute": r.minute, "days": r.days or [], "when": when(r, False),
            "boards": [b.get("title") for b in r.boards or []], "language": r.language, "email": r.email, "enabled": bool(r.enabled),
            "conversation_id": r.conversation_id, "last_at": r.last_at, "last_status": r.last_status, "last_error": r.last_error,
            "last_seconds": r.last_seconds}
