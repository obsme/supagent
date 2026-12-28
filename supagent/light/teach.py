"""(0.18.0) Teach: one box, one sentence, one list. What people tell the chat was in five places (the routing, the rules and the terms of the
catalog, the notes, the pages of the wiki); a person writes one sentence here, as to a colleague, and sees what was understood before it is kept:

    failed jobs = runs of batch-jobs with STATUS=FAILED        a figure: asked with these words, it is read there, without the LLM
    stock = dashboard Shop                                     a dashboard
    late = more than two hours after the planned time          an explanation: the LLM reads it when a question has the word
    https://wiki.example.com/runbook                           a page: this one only
    how many failed jobs yesterday?                            a question: where it goes, nothing is kept

The figure is found with the form of light.asking, as for a question: no second way to read a sentence. One exception: the list's own words
("how many in batch-jobs where STATUS=FAILED") are read by the code, so that a line of the list can be changed without losing anything.
Everything stays where it was kept before (the routing, the catalog, the documents): nothing taught in an older version is lost."""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Any

from superset.extensions import db

from supagent.knowledge.words import norm
from supagent.light import asking, finder, routing

log = logging.getLogger(__name__)
Refused = routing.Refused
LONG, SHOWN, LISTED, SAID_DAYS = 1500, 160, 300, 30
URL = re.compile(r"https?://\S+", re.I)
EQUAL = re.compile(r"\s+(?:=|:=|->|\u2192)\s+")
SIGN = re.compile(r"\s?:\s+|\s+(?:means?|signifie(?:nt)?|veut dire|veulent dire)\s+", re.I)
VERB = re.compile(r"\s+(?:is|are|c['\u2019]est|ce sont|est|sont)\s+", re.I)
OR = re.compile(r"\s*(?:,|/|\bor\b|\bou\b)\s*", re.I)
CALC = {"count": "how many", "distinct": "how many different", "average": "average", "sum": "sum", "maximum": "maximum", "minimum": "minimum", "p95": "95th percentile", "median": "median", "per_second": "per second"}
OWN = re.compile(rf"(?P<calc>{'|'.join(sorted((re.escape(x) for x in CALC.values()), key=len, reverse=True))})(?:\s+(?P<field>\S+))?\s+in\s+(?P<name>\S+)(?:\s+where\s+(?P<only>.+?))?(?:\s+by\s+(?P<by>\S+))?", re.I)
MEANINGS = ("rule", "guide", "formula")                      # the entries read as what a word means


# --------------------------------------------------------------------------------------------- #
# the sentence
# --------------------------------------------------------------------------------------------- #
def cut(text: str) -> tuple[list[str], str]:
    """(the words that are explained, what is said of them); ([], the text) when it explains no word."""
    for sign, most in ((EQUAL, 12), (SIGN, 10), (VERB, 4)):
        for m in sign.finditer(text):
            left, right = text[:m.start()].strip(" \"'\u201c\u201d"), text[m.end():].strip()
            if not left or not right or len(left.split()) > most or sign is EQUAL and _of_a_condition(left):
                break
            words = [w for w in (x.strip(" \"'\u201c\u201d") for x in OR.split(left)) if w and routing.stems(w)]
            if words:
                return words[:routing.PHRASES], right
    return [], text


def _of_a_condition(left: str) -> bool:
    """(0.20.0) Whether this "=" compares a field, and explains no word: "An abandoned job is STATUS = KILLED" was kept as the meaning of "An abandoned job is STATUS"."""
    before, last = left.rpartition(" ")[::2]
    if not before or not any(sign.search(f"{before} ") for sign in (VERB, SIGN)):
        return False
    ix = finder.index()
    return "_" in last or any(ix.names[d] == last for d in ix.by_name.get(last.lower(), ()))


def sentence(r: routing.Route) -> str:
    """A figure in the words of the list; read again as they are (OWN)."""
    if r.kind == "dashboard":
        return f"dashboard {r.name}"
    if not r.calculate:
        return f"{r.kind} {r.name}" + (f" where {' and '.join(r.only)}" if r.only else "")
    return CALC[r.calculate] + (f" {r.field}" if r.field else "") + f" in {r.name}" + (f" where {' and '.join(r.only)}" if r.only else "") + (f" by {r.by}" if r.by else "")


def _conditions(text: str | None) -> list[str]:
    return [c.strip() for c in re.split(r"\s+(?:and|et)\s+", text or "") if c.strip()]


def _as_listed(rest: str) -> dict[str, Any] | None:
    """The figure of a sentence written like the list's own; None: it is not."""
    from supagent.models import KObject

    m = OWN.fullmatch(rest.strip(" ."))
    if not m:
        plain = re.fullmatch(r"(index|metric)\s+(\S+?)(?:\s+where\s+(.+?))?\.?", rest.strip(), re.I)
        return {"ask": f"{plain.group(1).lower()}:{plain.group(2)}", "only": _conditions(plain.group(3))} if plain else None
    kind = db.session.query(KObject.kind).filter(KObject.kind.in_(("index", "metric")), KObject.gone_at.is_(None), db.func.lower(KObject.name) == m.group("name").lower()).order_by(KObject.kind).first()
    if kind is None:
        return None
    return {"ask": f"{kind[0]}:{m.group('name')}", "calculate": next(k for k, v in CALC.items() if v == m.group("calc").lower()), "field": m.group("field") or "",
            "only": _conditions(m.group("only")), "by": m.group("by") or ""}


BOARD = re.compile(r"^(?:the\s+|le\s+)?(?:dashboard|tableau(?: de bord)?)\s+", re.I)


def _board(rest: str) -> str:
    """The dashboard a sentence names: "dashboard Shop", or its whole title. Refused: "dashboard X", and there is no X."""
    from supagent.models import BoardCard

    rest = rest.strip(" .\"'\u201c\u201d")
    said = norm(BOARD.sub("", rest))
    titles = [t for (t,) in db.session.query(BoardCard.board_title).filter(BoardCard.panel == "").distinct() if t]
    found = next((t for t in titles if norm(t) == said), "")
    if not found and BOARD.match(rest) and len(said.split()) < 8:
        own = set(finder.text_tokens(said))
        near = sorted((t for t in titles if own & set(finder.text_tokens(t))), key=lambda t: -len(own & set(finder.text_tokens(t))))[:4]
        raise Refused(f"no dashboard is named \u201c{BOARD.sub('', rest)}\u201d" + (f"; near it: {', '.join(near)}" if near else ""))
    return found


def _figure(words: list[str], rest: str, username: str) -> tuple[routing.Route | None, str]:
    """(the figure the sentence describes, why there is none). The LLM fills in the form of a question, with the source the sentence names first."""
    from supagent.light import say
    from supagent.light.agent import LightAgent

    agent, q = LightAgent(username), f"{words[0]} ({rest})"
    agent.reads_only, agent.now, agent.french = True, routing._now(), say.is_french(rest)
    ix = finder.index()
    named = ix.named(rest, agent.sources())
    target = agent._asked_of_data(q, agent._own_words(q), ix.places(rest, agent.sources()), None, lambda _d: False, named,
                                  hint=f"- A colleague explains what \"{words[0]}\" means: \"{rest[:400]}\". Fill in the calculation this explanation describes, with all its conditions; by only when it says one line for each.")
    if target is None or isinstance(target, str) or not target.measures:
        return None, "the LLM did not answer" if agent._silent else "no metric and no index says it"
    if len(target.measures) > 1 or target.plan is not None:
        return None, "it is made of several figures"
    r = route_of(words, target.measures[0], rest, bool(agent._split(rest, [])))
    return (r, "") if r is not None else (None, "it is a part of a whole, that the LLM computes")


def route_of(words: list[str], measure: Any, why: str = "", split: bool = False) -> routing.Route | None:
    """What was read for a question, as a figure to keep; None: it cannot be written as one."""
    from supagent.light.measures import form_of
    from supagent.models import KObject

    ident, by, how = measure
    o, how = db.session.get(KObject, int(ident)), form_of(how)
    calc = asking.SAID.get(how.get("agg"), how.get("agg"))
    if o is None or calc not in CALC or how.get("part") or how.get("resource"):
        return None
    try:
        return routing.real(routing.route({"words": words, "ask": f"index:{o.parent}" if o.kind == "field" else f"{o.kind}:{o.name}", "calculate": calc, "field": o.name if o.kind == "field" else "",
                                           "only": [f"{c[0]}{c[1]}{'|'.join(map(str, c[2]))}" for c in how.get("only") or []], "by": by[0] if by and split else "", "why": why}))
    except Refused as ex:
        log.info("supagent: teach: %s: %s", words[0], ex)
        return None


def _figure_read(r: routing.Route) -> dict[str, Any]:
    from supagent.models import KObject, Source

    source = db.session.query(Source.database_name).join(KObject, KObject.source_id == Source.id).filter(KObject.kind == r.kind, KObject.name == r.name, KObject.gone_at.is_(None)).first()
    return {"kind": "dashboard" if r.kind == "dashboard" else "figure", "words": r.words, "means": sentence(r), "where": source[0] if source else "", "keep": {"route": r.kept()}}


def read(text: str, username: str, as_said: bool = False, instead_of: str = "") -> dict[str, Any]:
    """What a sentence teaches; nothing is kept. `as_said`: an explanation in its own words, whatever figure it could be. `instead_of`: the line of
    the list that is changed: an explanation stays one, unless it is written as the list writes a figure."""
    text = " ".join((text or "").split())
    if not text:
        raise Refused("write one sentence: failed jobs = the runs with STATUS=FAILED")
    if len(text) > LONG:
        raise Refused(f"one sentence, {LONG} characters at most; a longer text is a page of the wiki: give its address")
    if (alone := URL.fullmatch(text)) or (len(text.split()) < 12 and URL.search(text) and URL.fullmatch(cut(text)[1])):
        from supagent.knowledge.docs import DocError, check_url, detect_reader, refuse_space

        words, address = ([], alone.group(0)) if alone else cut(text)
        try:                                                  # (an intranet address nobody allowed yet: said now, with where to allow it)
            check_url(address)
            refuse_space(address)
        except DocError as ex:
            raise Refused(str(ex)) from ex
        return {"kind": "page", "words": words, "means": address, "repository": detect_reader(address) == "bitbucket", "keep": {"page": address, "title": words[0] if words else ""}}
    if text.endswith("?"):
        return {"kind": "question", **routing.explain(text, username), "words": [short(text)]}
    words, rest = cut(text)
    if not words:
        if len(text.split()) < 4:
            raise Refused(f"say what it means: {text} = \u2026")
        return _meaning([" ".join(text.split()[:8]).rstrip(".,;:")], text, "")
    why = ""
    if not as_said:
        if (own := _as_listed(rest)) is not None:
            r = routing.real(routing.route({"words": words, **own}))
        elif (board := _board(rest)):
            r = routing.real(routing.route({"words": words, "ask": f"dashboard:{board}"}))
        else:
            r, why = (None, "") if instead_of.startswith("entry:") else _figure(words, rest, username)
        if r is not None:
            return {**_figure_read(r), "instead": [f"{', '.join(o.words)} = {sentence(o)}" for o in _same(words, routing.current()[1])], "said": rest}
    return _meaning(words, rest, why)


def _meaning(words: list[str], text: str, why: str) -> dict[str, Any]:
    old = _entry_named(", ".join(words))
    return {"kind": "meaning", "words": words, "means": text, "why": why, "instead": [f"{old.title} = {(old.content or '')[:SHOWN]}"] if old is not None else [], "keep": {"title": ", ".join(words)[:200], "text": text}}


def _same(words: list[str], some: list[routing.Route]) -> list[routing.Route]:
    """The figures already taught for one of these words."""
    mine = {frozenset(routing.stems(w)) for w in words}
    return [r for r in some if not r.off and any(frozenset(routing.stems(w)) in mine for w in r.words)]


def _entry_named(title: str) -> Any:
    from supagent.models import Entry

    return db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.classification.in_(MEANINGS), db.func.lower(Entry.title) == title.lower()).first()


SMALL = re.compile(r"\b(?:how|many|much|what|which|who|is|are|was|were|the|a|an|of|on|in|for|by|per|to|do|does|did|we|have|has|had|show|me|give|combien|de|des|du|le|la|les|l|d|quels?|quelles?|sont|est|par|pour|sur|y|a-t-il|"
                   r"most|least|top|first|compare[ds]?|with|and|et)\b")


def short(question: str) -> str:
    """The words of a question that could be taught: without its dates, its small words and what comes after "by"."""
    from supagent.light.agent import TIME_WORD

    plain = re.split(r"\b(?:by|per|par|for each|pour chaque)\b", TIME_WORD.sub(" ", norm((question or "").replace("\u2019", "'"))))[0]
    plain = re.sub(r"\b(?:yesterday|today|last|this|past|week|hier|derniere?s?|cette)\b|[?!.,;:\"']", " ", plain)
    return " ".join([w for w in SMALL.sub(" ", plain).split() if not re.search(r"\d", w)][:4])


def named(question: str) -> str:
    """The same, as it was written: the name of the figure a question asks ("failed ETL jobs")."""
    mine = short(question).split()
    said = [w.strip("?!.,;:\"'()") for w in (question or "").replace("\u2019", "'").split()]
    out = [w for w in said if w and norm(w) in mine]
    return " ".join(out) if len(out) >= len(mine) and out else " ".join(mine)


# --------------------------------------------------------------------------------------------- #
# kept, listed, taken out
# --------------------------------------------------------------------------------------------- #
def keep(what: dict[str, Any], by: str, instead_of: str = "") -> dict[str, Any]:
    """What `read` understood and a person accepted (a page is added by the view, that knows how pages are read). `instead_of`: the line of the
    list it was changed from."""
    from supagent.knowledge.catalog import CatalogError, save_entry

    if isinstance(what.get("route"), dict):
        new = routing.route({k: v for k, v in what["route"].items() if k in routing.Route.__dataclass_fields__ and k not in ("who", "when")})
        for again in (True, False):
            version, some = routing.current()
            kept = []
            for r in some:
                if f"route:{r.words[0]}" == instead_of:
                    continue
                left = [w for w in r.words if r.off or not _same([w], [new])]
                if left:
                    kept.append({**r.kept(), "words": left})
            try:
                routing.save([*kept, new.kept()], by, version, f"{new.words[0]} taught")
                break
            except Refused as ex:                              # two people at the same moment: read again, once
                if not again or "meanwhile" not in str(ex):
                    raise
        if instead_of.startswith("entry:"):
            take_out(instead_of, by)
        return {"id": f"route:{new.words[0]}"}
    title, text = " ".join(str(what.get("title") or "").split())[:200], str(what.get("text") or "").strip()[:LONG]
    if not title or not text:
        raise Refused("write one sentence: late = more than two hours after the planned time")
    old = _entry_of(instead_of) or _entry_named(title)
    try:
        e = save_entry({"title": title, "classification": old.classification if old is not None else "rule", "category": (old.category if old is not None else "") or "Taught", "fmt": "text", "content": text}, by,
                       old.id if old is not None else None)
    except CatalogError as ex:
        db.session.rollback()
        raise Refused(str(ex)) from ex
    if instead_of.startswith("route:"):
        take_out(instead_of, by)
    return {"id": f"entry:{e.id}"}


def _entry_of(ident: str) -> Any:
    from supagent.models import Entry

    e = db.session.get(Entry, int(ident[6:])) if re.fullmatch(r"entry:\d+", ident or "") else None
    return e if e is not None and e.deleted_at is None and e.classification in MEANINGS else None


def take_out(ident: str, by: str) -> dict[str, Any]:
    """A line of the list removed; what `keep` needs to put it back, when it can. A page is removed by the view."""
    from supagent.knowledge.catalog import CatalogError, delete_entry
    from supagent.models import Message

    if ident.startswith("route:"):
        version, some = routing.current()
        gone = next((r for r in some if r.words[0] == ident[6:]), None)
        if gone is None:
            raise Refused("it is not in the list any more: reload the page")
        routing.save([r.kept() for r in some if r is not gone], by, version, f"{gone.words[0]} removed")
        return {"route": gone.kept()}
    if (e := _entry_of(ident)) is not None:
        back = {"title": e.title, "text": e.content}
        try:
            delete_entry(e.id, by=by)
        except CatalogError as ex:
            db.session.rollback()
            raise Refused(str(ex)) from ex
        return back
    if ident.startswith("chosen:"):
        from supagent.light import known

        if ident.startswith("chosen:word:"):
            if not known.forget_word(ident[12:]):
                raise Refused("it is not in the list any more: reload the page")
            return {}
        if not known.forget_figure(ident[7:]):
            raise Refused("it is not in the list any more: reload the page")
        return {}
    if re.fullmatch(r"said:\d+", ident) and (m := db.session.get(Message, int(ident[5:]))) is not None and m.feedback_reason:
        m.feedback_reason = None
        db.session.commit()
        return {}
    raise Refused("it is not in the list any more: reload the page")


def listed() -> dict[str, Any]:
    """Everything the chat was taught, the newest first: figures, dashboards, explanations, pages; and what readers said of an answer that was not
    right. The terms of a glossary and the notes of an older version are counted, with where they are."""
    from supagent.models import Doc, Entry, Message, Note

    out: list[dict[str, Any]] = []
    for r in routing.current()[1]:
        out.append({"id": f"route:{r.words[0]}", "kind": "dashboard" if r.kind == "dashboard" else "figure", "words": r.words, "means": sentence(r), "why": r.why, "who": r.who, "when": r.when, "off": r.off,
                    "edit": f"{', '.join(r.words)} = {sentence(r)}", "ask": f"{r.words[0]} yesterday?", "bad": routing.lost(r)[:SHOWN]})
    for e in db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.classification.in_(MEANINGS)).order_by(Entry.id):
        text = " ".join((e.content or "").split())
        same = norm(text).startswith(norm(e.title.rstrip("\u2026 "))) and len(e.title) > 30      # (a sentence kept under its first words)
        if e.fmt == "yaml":                                  # (the catalog's own keys: read and changed there)
            continue
        out.append({"id": f"entry:{e.id}", "kind": "meaning", "words": [e.title], "same": same or norm(text).startswith(norm(e.title.rstrip("\u2026 "))), "means": ("" if same and len(text) <= len(e.title) + 1 else text[:SHOWN] + ("\u2026" if len(text) > SHOWN else "")), "who": e.updated_by or "", "when": f"{e.updated_at:%Y-%m-%d}" if e.updated_at else "",
                    "off": not e.enabled, "edit": f"{e.title} = {text}" if len(text) + len(e.title) < LONG and cut(f"{e.title} = {text}")[1] == text and e.fmt != "yaml" else ""})
    for d in db.session.query(Doc.id, Doc.title, Doc.url, Doc.kind, Doc.status, Doc.error, Doc.fetched_at, Doc.created_by, Doc.enabled).order_by(Doc.id):
        out.append({"id": f"page:{d.id}", "kind": "page", "words": [d.title or d.url or f"page {d.id}"], "means": d.url or "a file", "who": d.created_by or "", "when": f"{d.fetched_at:%Y-%m-%d}" if d.fetched_at else "", "off": not d.enabled,
                    "bad": (d.error or "not read")[:SHOWN] if d.status == "error" else "", "waits": d.kind == "url" and d.fetched_at is None and not d.error})
    out.sort(key=lambda x: (bool(x.get("bad")), x["kind"] in ("figure", "dashboard"), x["when"]), reverse=True)      # (0.19.0) what is broken, what words mean, then the explanations; the newest first
    since = dt.datetime.utcnow() - dt.timedelta(days=SAID_DAYS)
    said = []
    for m in db.session.query(Message).filter(Message.feedback == -1, Message.feedback_reason.isnot(None), Message.feedback_reason != "", Message.created_at > since).order_by(Message.id.desc()).limit(20):
        q = db.session.query(Message.content).filter(Message.conversation_id == m.conversation_id, Message.id < m.id, Message.role == "user").order_by(Message.id.desc()).first()
        said.append({"id": f"said:{m.id}", "kind": "said", "words": [" ".join((q[0] if q else "").split())[:SHOWN]], "means": m.feedback_reason[:SHOWN], "when": f"{m.created_at:%Y-%m-%d}", "edit": f"{short(q[0]) if q else ''} = {m.feedback_reason}"[:LONG]})
    elsewhere = {"terms": db.session.query(Entry.id).filter(Entry.deleted_at.is_(None), Entry.enabled.is_(True), Entry.classification == "glossary").count(),
                 "notes": db.session.query(Note.id).filter(Note.scope == "team").count()}
    return {"taught": out[:LISTED], "total": len(out), "said": said, "chosen": _chosen(), "elsewhere": {k: v for k, v in elsewhere.items() if v}}


def _chosen() -> list[dict[str, Any]]:
    """(0.19.0) The figures the chat chose a source for by itself (light.known): every question about them is answered from there. A person says that it is
    right (it is taught then), or what it should be."""
    from supagent.light import known

    taught, out = routing.current()[1], []
    for word, means, when in known.words_kept():               # (0.19.1) a word that somebody explained when the chat asked
        out.append({"id": f"chosen:word:{word}", "kind": "chosen", "words": [word], "means": means, "when": when, "edit": f"{word} = {means}", "bad": "", "keep": {"title": word, "text": means}})
    for r in known.figures():
        name = r.called.get("en") or r.called.get("fr") or r.words[0]
        if _same([name, r.words[0]], taught):
            continue
        out.append({"id": f"chosen:{r.words[0]}", "kind": "chosen", "words": [name], "means": sentence(r), "when": r.when, "edit": f"{name} = {sentence(r)}", "bad": routing.lost(r)[:SHOWN],
                    "keep": {"route": {**{k: v for k, v in r.kept().items() if k in ("ask", "calculate", "field", "only", "by")}, "words": [name]}}})
    return out


def to_correct(question: str, steps: list[dict[str, Any]]) -> str:
    """What a person changes under an answer that is not right: the sentence it was read with, all its ways to say it; else the start of one."""
    got = routing.match(question)
    if got is not None:
        return f"{', '.join(got[0].words)} = {sentence(got[0])}"
    return from_answer(question, steps) or f"{short(question)} = "


def from_answer(question: str, steps: list[dict[str, Any]]) -> str:
    """The sentence that would keep the way an answer was read ("always answer it this way"); "": it is no single figure, or it is taught already."""
    state = next((a["state"] for s in reversed(steps or []) if isinstance(a := s.get("args"), dict) and isinstance(a.get("state"), dict)), None) or {}
    words, measures = short(question), state.get("measures") or []
    if not words or not routing.stems(words) or state.get("plan") or state.get("cards") or len(measures) != 1 or routing.match(question) is not None:
        return ""
    try:
        r = route_of([words], measures[0], "", False)
    except (TypeError, ValueError, KeyError):
        return ""
    return f"{words} = {sentence(r)}" if r is not None else ""
