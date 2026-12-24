"""(0.18.0) The questions asked before. A monitoring asks the same ones every morning: what the LLM chose for one (which source, which
calculation, never a figure) is kept, and the same words on another day, or about another application, are answered without it: at once,
and the same way.

Forgotten after two weeks, when the team changes a rule, a note, a formula or its routing, when a source is gone, and when somebody says that the
answer is not right. Nothing here is shown to be reviewed: it is what the LLM would choose again."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
from typing import Any

import sqlalchemy as sa
from superset import db

from supagent.knowledge.resolve import norm
from supagent.light import asking, finder
from supagent.light import window as W

log = logging.getLogger(__name__)
DAYS = 14                                                    # after that, the LLM chooses again: something better may have been learned
# words that change nothing in what is asked
SMALL = set("""a an the of in for on to is are was were did do does have had has there me show give tell please le la les l de des du d un une en au aux est sont a ete y il elle
we our us my nos notre mes you i can could would and et our was be been ont eu""".split())
PERIOD = set("""today yesterday last past previous this current week weeks month months day days hour hours minute minutes morning night afternoon evening hier avant aujourd hui semaine semaines mois
over during pendant durant within jour jours heure heures derniere dernieres dernier derniers passe passee cette ce matin nuit soir since until depuis from between entre ago il ya""".split())
COUNTS = re.compile(r"\b(?:how many|number of|count of|combien de|combien d|combien|nombre de|nombre d)\b")


def key(q: str, things: dict[str, str], now: dt.datetime, french: bool, more: str = "") -> str:
    """The question without its dates, the things it names under the name of their kind: "# failed job {application}". "": not to be kept (a
    limit on a number is read with the question). `things`: {as written: its label}; `more`: two dates, one line per day."""
    if asking.limits_said(q):
        return ""
    plain = " ".join(norm(q.replace("\u2019", "'")).split())
    for v, label in sorted(things.items(), key=lambda x: -len(x[0])):
        plain = re.sub(rf"(?<![\w-]){re.escape(norm(v))}(?![\w-])", f" {{{label.lower()}}} ", plain)
    plain = COUNTS.sub(" # ", plain)
    dated = bool(more) or W.read(q, now, french) is not None
    if dated:
        plain = re.sub(r"\b\d{4}-\d\d-\d\d\b|\b\d{1,2}[/:]\d{1,2}(?:/\d{2,4})?\b|\b\d{1,2}\s?h(?:\d\d)?\b|\b\d+\s*(?=(?:hours?|days?|weeks?|months?|minutes?|heures?|jours?|semaines?|mois)\b)", " ", plain)
        plain = re.sub(rf"\b(?:\d{{1,2}}(?:st|nd|rd|th|er)?\s+)?(?:{'|'.join(DATED)})\b(?:\s+\d{{4}}\b)?", " ", plain)
    words = [w for w in re.findall(r"\{[^{}]*\}|#|[\w&%.-]+", plain) if w not in SMALL and not (dated and w in PERIOD)]
    out = " ".join(w if w[0] in "{#" else finder.stem(w) for w in words)
    return f"{out} [{more}]" if out and more else out


DATED = ("monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|january|february|march|april|may|june|july|august|september|october|november|december|"
         "janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre").split("|")


def stamp() -> str:
    """This version, what the team wrote, and its routing: a change, and everything is chosen again."""
    from supagent import __version__
    from supagent.models import Entry

    some = db.session.query(sa.func.count(Entry.id), sa.func.max(Entry.id), sa.func.max(Entry.updated_at)).first()
    return "|".join(str(x) for x in (__version__, *some))[:80]


def _mark(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def recall(text: str, sources: set[int]) -> dict[str, Any] | None:
    """What was chosen for these words: {"measures": [[id, by, how]], "plan": {...} or None, "unused": [...], "since": "22/12"}. None: nothing, or
    it is no longer to be trusted."""
    from supagent.models import KObject, Known

    if not text:
        return None
    try:
        row = db.session.query(Known).filter_by(mark=_mark(text)).first()
        if row is None:
            return None
        ids = {int(m[0]) for m in row.chosen["measures"]}
        there = {i for (i,) in db.session.query(KObject.id).filter(KObject.id.in_(ids), KObject.gone_at.is_(None), KObject.source_id.in_(sources or {0}))}
        if row.stamp != stamp() or row.created_at < dt.datetime.utcnow() - dt.timedelta(days=DAYS):
            db.session.delete(row)
            db.session.commit()
            return None
        if ids - there:                                        # (this person may not read it: another one may)
            return None
        row.used = int(row.used or 0) + 1
        out = {**row.chosen, "since": f"{row.created_at:%d/%m}"}
        db.session.commit()
        return out
    except Exception as ex:  # pylint: disable=broad-except   (the table is not there yet: the LLM is asked, as always)
        db.session.rollback()
        log.info("supagent: the questions asked before could not be read: %s", str(ex)[:200])
        return None


def keep(text: str, question: str, measures: list[Any], plan: dict[str, Any] | None = None, unused: list[str] = ()) -> None:
    from supagent.models import Known

    if not text or not measures:
        return
    for again in (True, False):
        try:
            db.session.query(Known).filter_by(mark=_mark(text)).delete()
            db.session.add(Known(mark=_mark(text), words=text[:1000], question=question[:500], stamp=stamp(), used=0,
                                 chosen={"measures": [list(m) for m in measures], "plan": plan, "unused": list(unused)}))
            db.session.commit()
            return
        except Exception as ex:  # pylint: disable=broad-except   (kept by another one at the same moment, or no table yet)
            db.session.rollback()
            if not (again and _made()):
                log.info("supagent: a question was not kept: %s", str(ex)[:200])
                return


def _made() -> bool:
    """The table of an installation whose `superset supagent init` was not run after the upgrade: made at the first question. False: it was there."""
    from supagent.models import Known

    try:
        if sa.inspect(db.engine).has_table(Known.__tablename__):
            return False
        Known.__table__.create(bind=db.engine, checkfirst=True)
        return True
    except Exception:  # pylint: disable=broad-except   (this user may not make a table: the LLM is asked, as always)
        log.info("supagent: the table of the questions asked before was not made", exc_info=True)
        return False


def forget(steps: list[dict[str, Any]]) -> int:
    """Somebody says that this answer is not right: the LLM chooses again the next time."""
    from supagent.models import Known

    marks = [_mark(str(a["known"])) for s in steps or [] if isinstance(a := s.get("args"), dict) and a.get("known")]
    if not marks:
        return 0
    n = db.session.query(Known).filter(Known.mark.in_(marks)).delete(synchronize_session=False)
    db.session.commit()
    return n
