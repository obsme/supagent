"""(0.18.0) The questions asked before. A monitoring asks the same ones every morning: what the LLM chose for one (which source, which
calculation, never a figure) is kept, and the same words on another day, or about another application, are answered without it: at once,
and the same way.

(0.19.0) And each figure by its own words ("failed jobs": this index, this condition), whatever the question adds: by server, per hour, beside another figure,
over two dates. It is an entry of the same book as what the team teaches (light.routing), after it: one figure, one source, in the chat, the tools and the reports.

A whole question is forgotten after two weeks, when the team changes a rule, a note, a formula or its routing, when a source is gone, and when somebody says that the
answer is not right. Nothing here is shown to be reviewed: it is what the LLM would choose again."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
from collections.abc import Iterable
from typing import Any

import sqlalchemy as sa
from superset import db

from supagent.knowledge.words import norm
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


def key(q: str, things: dict[str, str], now: dt.datetime, french: bool, more: str = "", names: Iterable[str] = ()) -> str:
    """The question without its dates, the things it names under the name of their kind: "# failed job {application}". "": not to be kept (a
    limit on a number is read with the question). `things`: {as written: its label}; `more`: two dates, one line per day. `names`: the other values it names (FR, DE), kept as
    they are: "orders in FR and DE" is not "orders in FR", though "de" is a small word."""
    if asking.limits_said(q):
        return ""
    plain = " ".join(norm(q.replace("\u2019", "'")).split())
    for v, label in sorted(things.items(), key=lambda x: -len(x[0])):
        plain = re.sub(rf"(?<![\w-]){re.escape(norm(v))}(?![\w-])", f" {{{label.lower()}}} ", plain)
    for v in names:
        plain = re.sub(rf"(?<![\w{{=-]){re.escape(norm(v))}(?![\w}}-])", f" {{={norm(v)}}} ", plain)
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


def keep(text: str, question: str, measures: list[Any], plan: dict[str, Any] | None = None, unused: list[str] = (), notes: list[Any] = ()) -> None:
    from supagent.models import Known

    if not text or not measures:
        return
    for again in (True, False):
        try:
            db.session.query(Known).filter_by(mark=_mark(text)).delete()
            db.session.add(Known(mark=_mark(text), words=text[:1000], question=question[:500], stamp=stamp(), used=0,
                                 chosen={"measures": [list(m) for m in measures], "plan": plan, "unused": list(unused), "notes": [list(x) for x in notes]}))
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

    marks = [_mark(str(x)) for s in steps or [] if isinstance(a := s.get("args"), dict) for x in [a.get("known"), *(a.get("figures") or [])] if x]
    if not marks:
        return 0
    n = db.session.query(Known).filter(Known.mark.in_(marks)).delete(synchronize_session=False)
    db.session.commit()
    return n


# --------------------------------------------------------------------------------------------- #
# (0.19.0) the figures chosen before, by their own words
# --------------------------------------------------------------------------------------------- #
FIGURE, MOST = "figure: ", 1000
RULES = "2:"                                                 # (0.19.1) how a figure is proved before it is kept: those of older rules are chosen again
_BOOK: dict[str, Any] = {}


def figure_words(words: Iterable[str]) -> str:
    """What a figure is known by: its words, each one as it is in English."""
    return " ".join(sorted({finder.canonical(w) for w in words}))


def figure_key(words: Iterable[str]) -> str:
    return FIGURE + figure_words(words)


def meant_by(words: Iterable[str]) -> str:
    """What the team wrote about these words, as a mark: when it changes, the figure is chosen again."""
    return RULES + _mark("\n".join(asking.definitions(sorted(set(words)))))


def figures() -> list[Any]:
    """The figures chosen before, as entries of the book (routing.Chosen). Read again when one was kept or forgotten."""
    from supagent.light.routing import Chosen
    from supagent.models import Known

    try:
        sign = tuple(db.session.query(sa.func.count(Known.id), sa.func.max(Known.id), sa.func.max(Known.created_at)).filter(Known.words.like(FIGURE + "%")).first())
        if _BOOK.get("sign") != (sign, id(db.engine)):
            some = []
            for row in db.session.query(Known).filter(Known.words.like(FIGURE + "%"), Known.stamp.like(RULES + "%")).order_by(Known.id.desc()).limit(MOST):
                r = row.chosen.get("route") or {}
                some.append((Chosen([row.words[len(FIGURE):]], **{k: v for k, v in r.items() if k in ("ask", "calculate", "field", "only")}, when=f"{row.created_at:%Y-%m-%d}",
                                    called=dict(row.chosen.get("called") or {})), row.stamp))
            _BOOK.update(sign=(sign, id(db.engine)), some=some)
        return [r for r, _s in _BOOK["some"]]
    except Exception as ex:  # pylint: disable=broad-except   (no table yet: the LLM chooses, as always)
        db.session.rollback()
        log.info("supagent: the figures chosen before could not be read: %s", str(ex)[:200])
        return []


def still_meant(r: Any) -> bool:
    """What the team wrote about these words is what it was when the figure was chosen; else it is forgotten."""
    from supagent.models import Known

    stamp_ = next((s for x, s in _BOOK.get("some") or [] if x is r), "")
    if stamp_ == meant_by(r.words[0].split()):
        return True
    db.session.query(Known).filter_by(mark=_mark(FIGURE + r.words[0])).delete()
    db.session.commit()
    return False


def keep_figure(words: Iterable[str], measure: Any, called: dict[str, str] | None = None, question: str = "") -> str:
    """This figure is read this way from now on. Its key; "": it cannot be written as one (a share, a formula of a server), or it is kept already and its
    source is still there: the first choice stays, for everybody."""
    from supagent.light import teach
    from supagent.light.routing import lost
    from supagent.models import Known

    words = figure_words(words).split()
    text = figure_key(words)
    if not words:
        return ""
    had = next((r for r in figures() if FIGURE + r.words[0] == text), None)
    if had is not None and still_meant(had) and not lost(had):
        return ""
    r = teach.route_of([" ".join(words)], measure)
    if r is None:
        return ""
    try:
        db.session.query(Known).filter_by(mark=_mark(text)).delete()
        db.session.add(Known(mark=_mark(text), words=text[:1000], question=question[:500], stamp=meant_by(words), used=0,
                             chosen={"measures": [[measure[0], [], measure[2]]], "plan": None, "unused": [], "route": r.kept(), "called": {k: v[:80] for k, v in (called or {}).items() if v}}))
        db.session.commit()
        return text
    except Exception as ex:  # pylint: disable=broad-except   (kept by another one at the same moment, or no table yet)
        db.session.rollback()
        log.info("supagent: a figure was not kept: %s", str(ex)[:200])
        return ""


def forget_figure(words: str) -> bool:
    """A person says that this choice is not right: the next question chooses again."""
    from supagent.models import Known

    n = db.session.query(Known).filter_by(mark=_mark(FIGURE + words)).delete()
    db.session.commit()
    return bool(n)


# --------------------------------------------------------------------------------------------- #
# (0.19.1) the words that a person explained when the chat asked (light.meant)
# --------------------------------------------------------------------------------------------- #
WORD = "word: "


def word_key(word: str) -> str:
    return WORD + finder.stem(norm(word))


def word_means(word: str) -> str:
    """What a person said that this word is here; "": nobody was asked."""
    from supagent.models import Known

    try:
        row = db.session.query(Known).filter_by(mark=_mark(word_key(word))).first()
        return str((row.chosen or {}).get("means") or "") if row is not None else ""
    except Exception:  # pylint: disable=broad-except   (no table yet)
        db.session.rollback()
        return ""


def keep_word(word: str, means: str, question: str = "") -> bool:
    """The last thing that was said is what it means, for everybody. Listed in Teach, where it is taken out."""
    from supagent.models import Known

    try:
        db.session.query(Known).filter_by(mark=_mark(word_key(word))).delete()
        db.session.add(Known(mark=_mark(word_key(word)), words=word_key(word), question=question[:500], stamp="", used=0, chosen={"word": word[:80], "means": means[:120]}))
        db.session.commit()
        return True
    except Exception as ex:  # pylint: disable=broad-except   (another one at the same moment, or no table yet)
        db.session.rollback()
        log.info("supagent: a word was not kept: %s", str(ex)[:200])
        return False


def words_kept() -> list[tuple[str, str, str]]:
    """[(the word, what it means, since when)], the newest first."""
    from supagent.models import Known

    return [(str(r.chosen.get("word") or ""), str(r.chosen.get("means") or ""), f"{r.created_at:%Y-%m-%d}") for r in
            db.session.query(Known).filter(Known.words.like(WORD + "%")).order_by(Known.id.desc()).limit(MOST)]


def forget_word(word: str) -> bool:
    from supagent.models import Known

    n = db.session.query(Known).filter_by(mark=_mark(word_key(word))).delete()
    db.session.commit()
    return bool(n)


def purge() -> int:
    """The whole questions nobody can be answered from any more (older than DAYS): run by the hourly task."""
    from supagent.models import Known

    n = db.session.query(Known).filter(Known.created_at < dt.datetime.utcnow() - dt.timedelta(days=DAYS), sa.not_(Known.words.like(FIGURE + "%")), sa.not_(Known.words.like(WORD + "%"))).delete(synchronize_session=False)
    db.session.commit()
    return n
