"""Which source answers which question, as the team says it (0.17.0).

The chat and the tools given to other programs find the source of a question by the names and the descriptions of what was learned. The
team can say more: "failed jobs" is asked of this index, with this condition; "queue depth" of this metric; "stock" of this dashboard.
Such a route is a few words and a source, and it wins over what the program would find alone.

A route that says the whole calculation is answered without the LLM, when the question asks nothing more than its words, the names of
things, a period and a "by". Else the LLM fills in the form of light.asking as always, with the route's source first and what it says.

They are one entry of the catalog (classification "routing", YAML): each change is a version with its author, any version comes back.

    routes:
    - words: [failed jobs, jobs en echec]     # one of these; all the words of it are in the question, in any order
      ask: index:batch-jobs                   # index:, metric: or dashboard:
      calculate: count                        # optional, with field, only, by: the form of light.asking
      only: [STATUS=FAILED]
      why: one document for each job run
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import logging
import re
from typing import Any

import yaml
from superset.extensions import db

from supagent.knowledge.words import norm
from supagent.light import asking, finder

log = logging.getLogger(__name__)

CLASS, TITLE = "routing", "Routing: which source answers which question"
KINDS = ("index", "metric", "dashboard")
MOST, PHRASES, SAID = 500, 20, 300                            # routes, phrases of one, characters of a text
GENERAL = {finder.stem(w) for w in "production prod status state statut etat overview summary resume everything".split()}      # "how is production?" is never routed
_KEPT: dict[str, Any] = {}


class Refused(ValueError):
    """A route that cannot be kept: said to the person who writes it."""


@dataclasses.dataclass
class Route:
    words: list[str]
    ask: str                                                  # index:name | metric:name | dashboard:title
    calculate: str = ""
    field: str = ""
    only: list[str] = dataclasses.field(default_factory=list)
    by: str = ""
    why: str = ""
    who: str = ""
    when: str = ""
    off: bool = False

    @property
    def kind(self) -> str:
        return self.ask.partition(":")[0]

    @property
    def name(self) -> str:
        return self.ask.partition(":")[2]

    def kept(self) -> dict[str, Any]:
        """As it is written: without what is empty."""
        return {k: v for k, v in self.__dict__.items() if v}

    def told(self, q: str = "") -> str:                        # pylint: disable=unused-argument
        """What the LLM is told of it: an order, with its conditions written as the team's definitions write them."""
        only = " and ".join(re.sub(r"\s*(!=|>=|<=|=|>|<)\s*(.+)$", lambda m: f" {m.group(1)} " + (m.group(2) if m.group(1)[0] in "<>" else f"'{m.group(2)}'"), c) for c in self.only)
        return f"- The team's routing: questions about \"{self.words[0]}\" are asked of the {self.kind} {self.name}" + (f", calculate = {self.calculate}" if self.calculate else "") + (
            f", field = {self.field}" if self.field else "") + (f", where {only}" if only else "") + (f". {self.why}" if self.why else "")


# --------------------------------------------------------------------------------------------- #
# read and written
# --------------------------------------------------------------------------------------------- #
def _line(x: Any, most: int = SAID) -> str:
    return " ".join(str(x if x is not None else "").split())[:most]


def _some(x: Any) -> list[str]:
    return list(dict.fromkeys(v for v in (_line(v, 200) for v in (x if isinstance(x, list) else [x])) if v))


def route(data: Any, n: int = 0) -> Route:
    """One route as it was written. Refused: what is missing."""
    at = f"route {n}: " if n else ""
    if not isinstance(data, dict):
        raise Refused(f"{at}words and ask are expected")
    if unknown := [str(k) for k in data if k not in Route.__dataclass_fields__]:
        raise Refused(f"{at}{', '.join(unknown[:3])}: not known; a route has {', '.join(Route.__dataclass_fields__)}")
    r = Route(_some(data.get("words"))[:PHRASES], _line(data.get("ask")), _line(data.get("calculate"), 20).lower(), _line(data.get("field"), 200), _some(data.get("only"))[:20],
              _line(data.get("by"), 200), _line(data.get("why")), _line(data.get("who"), 100), _line(data.get("when"), 40), bool(data.get("off")))
    if not r.words:
        raise Refused(f"{at}write the words of the questions it is for")
    if lost := next((w for w in r.words if not stems(w)), ""):
        raise Refused(f"{at}\u201c{lost}\u201d has no word that says what is asked")
    if general := next((w for w in r.words if set(stems(w)) <= GENERAL), ""):
        raise Refused(f"{at}\u201c{general}\u201d asks for the general state of production: choose the dashboards it reads in Settings")
    if r.kind not in KINDS or not r.name:
        raise Refused(f"{at}ask is index:name, metric:name or dashboard:title")
    if r.calculate and r.calculate not in asking.CALCULATE:
        raise Refused(f"{at}calculate is one of {', '.join(asking.CALCULATE)}")
    if wrong := next((c for c in r.only if not re.match(r"\s*[^=!<>]+?\s*(?:!=|>=|<=|=|>|<)\s*\S", c)), ""):
        raise Refused(f"{at}a condition is written NAME=value, not {wrong}")
    if r.kind == "dashboard" and (r.calculate or r.only or r.field or r.by):
        raise Refused(f"{at}a dashboard is read as it is: no calculation, no condition")
    if r.calculate == "share":
        raise Refused(f"{at}a share is left to the LLM: say what is counted in why, and leave calculate empty")
    return r


def check(data: Any) -> dict[str, Any]:
    """The whole entry, checked as it is saved (the catalog's page writes it as text too)."""
    if data is None:
        return {"routes": []}
    if not isinstance(data, dict) or not isinstance(data.get("routes") or [], list):
        raise Refused("routing: a YAML mapping with routes: a list of {words, ask, calculate, only, by, why}")
    some = data.get("routes") or []
    if len(some) > MOST:
        raise Refused(f"{MOST} routes at most")
    out, seen = [route(x, n) for n, x in enumerate(some, 1)], {}
    for n, r in enumerate(out, 1):
        for w in r.words:
            if (other := seen.setdefault(frozenset(stems(w)), n)) != n and not r.off and not out[other - 1].off:
                raise Refused(f"route {n}: \u201c{w}\u201d is in route {other} already")
    return {"said": _line(data.get("said")), "routes": [r.kept() for r in out]}


def _row() -> tuple[int, int] | None:
    from supagent.models import Entry

    row = db.session.query(Entry.id, Entry.version).filter(Entry.classification == CLASS, Entry.deleted_at.is_(None), Entry.enabled.is_(True)).order_by(Entry.id).first()
    return (row[0], row[1]) if row else None


def current() -> tuple[int, list[Route]]:
    """(the version, the routes). Read once for each version."""
    from supagent.models import Entry

    row = _row()
    if row is None:
        return 0, []
    if _KEPT.get("row") != row:
        try:
            got = [route(x) for x in check(yaml.safe_load(db.session.get(Entry, row[0]).content or ""))["routes"]]
        except (ValueError, yaml.YAMLError):
            log.warning("supagent: the routing could not be read: the sources are found by their names alone", exc_info=True)
            got = []
        _KEPT.update(row=row, routes=got)
    return row[1], _KEPT["routes"]


def save(routes: list[Any], by: str, version: int, said: str = "") -> dict[str, Any]:
    """The whole list, as the page shows it. `version`: the one that was looked at; what somebody else saved since is never written over."""
    from supagent.knowledge.catalog import CatalogError, _dump, save_entry

    row = _row()
    if (row[1] if row else 0) != int(version or 0):
        raise Refused("somebody changed the routing meanwhile: reload the page")
    before = {tuple(r.words): r.kept() for r in current()[1]}
    now, some = dt.datetime.now().strftime("%Y-%m-%d"), []
    for n, x in enumerate(routes if isinstance(routes, list) else [], 1):
        r = route({k: v for k, v in x.items() if k in Route.__dataclass_fields__} if isinstance(x, dict) else x, n)
        old = before.get(tuple(r.words))
        same = old is not None and {k: v for k, v in old.items() if k not in ("who", "when")} == {k: v for k, v in r.kept().items() if k not in ("who", "when")}
        r.who, r.when = (old.get("who", ""), old.get("when", "")) if same and old else (by, now)
        if not same and not r.off:
            r = real(r, n)
        some.append(r.kept())
    data = check({"said": said or f"{len(some)} route{'s' if len(some) != 1 else ''}", "routes": some})
    try:
        e = save_entry({"title": TITLE, "classification": CLASS, "category": "Routing", "fmt": "yaml", "content": _dump(data)}, by, row[0] if row else None, row[1] if row else None)
    except CatalogError as ex:
        db.session.rollback()
        raise Refused(str(ex)) from ex
    log.info("supagent: the routing: %s by %s (version %s)", data["said"], by, e.version)
    return {"version": e.version, "said": data["said"]}


def real(r: Route, n: int = 0) -> Route:
    """The route with its names as the source writes them. Refused: the source or a field does not exist (checked when it is saved, never
    when a question comes: a source that is gone is passed over)."""
    from supagent.models import BoardCard, KObject

    at = f"route {n}: " if n else ""
    if r.kind == "dashboard":
        found = next((t for (t,) in db.session.query(BoardCard.board_title).filter(BoardCard.panel == "").distinct() if norm(t or "") == norm(r.name)), None)
        if found is None:
            raise Refused(f"{at}no dashboard is named \u201c{r.name}\u201d")
        r.ask = f"dashboard:{found}"
        return r
    some = db.session.query(KObject).filter(KObject.kind == r.kind, KObject.gone_at.is_(None), db.func.lower(KObject.name) == r.name.lower()).order_by(KObject.id).all()
    if not some:
        raise Refused(f"{at}no {r.kind} is named \u201c{r.name}\u201d in what was learned")
    r.ask = f"{r.kind}:{some[0].name}"
    if r.calculate or r.only or r.by or r.field:
        card = asking._card("S1", some[0], set(), [], set(), set())
        try:
            asking.checked({"source": "S1", "calculate": r.calculate or "count", "field": r.field, "only": r.only, "by": r.by}, [card] if card else [])
        except asking.Wrong as ex:
            raise Refused(f"{at}{str(ex).replace('S1', r.name)}") from ex
    return r


def lost(r: Route) -> str:
    """(0.19.0) Why this route can no longer be followed: its index, its field or its dashboard is gone, or has another name. "": it can."""
    if r.off:
        return ""
    try:
        real(dataclasses.replace(r))
    except Refused as ex:
        return re.sub(r" \(in \w+\)", "", str(ex).partition("; it has ")[0])
    return ""


# --------------------------------------------------------------------------------------------- #
# used
# --------------------------------------------------------------------------------------------- #
def stems(text: str) -> list[str]:
    """The words of a phrase that say what is asked."""
    return list(dict.fromkeys(finder.stem(w) for w in re.findall(r"[a-z0-9]+", norm(text)) if len(w) > 1 and w not in finder.STOP and not w.isdigit()))


@dataclasses.dataclass
class Chosen(Route):
    """(0.19.0) A figure nobody taught: what was chosen the first time these words were asked (light.known.figures). The same figure by server, per hour or
    beside another one is then read from the same source, as a taught one is: two answers never contradict each other."""
    called: dict[str, str] = dataclasses.field(default_factory=dict)      # {"en": as the question of that day called it}

    def told(self, q: str = "") -> str:
        """As the question calls it (`q`): the LLM gives this name back, and an English answer had the French name of the first person who asked."""
        from supagent.light.several import said_as

        said = said_as(q, self.words[0].split()) or self.called.get("en") or self.called.get("fr") or self.words[0]      # (else as a person called it: "failed jobs", never the stems it is kept under)
        return super().told().replace(f"- The team's routing: questions about \"{self.words[0]}\"", f"- Asked before: the figure \"{said}\"", 1).replace(" are asked of the ", " was read from the ", 1) + (
            ". The same source again, unless it has not what this question asks")


def match(q: str, words: list[str] | None = None, sources: set[int] | None = None) -> tuple[Route, str] | None:
    """(the route of the question, its words that are there): the longest phrase whose words are all in the question; what the team taught, then
    (`words`: what the question asks, without its dates, its names and its split) what was chosen before for exactly these words, by who may read at least the same `sources`."""
    return _among(q, current()[1]) or (chosen(words, sources) if words and sources else None)


def chosen(words: list[str], sources: set[int]) -> tuple[Route, str] | None:
    from supagent.light import known

    asked = known.figure_words(words)
    return next(((r, r.words[0]) for r in known.figures(sources) if r.words[0] == asked), None)


def _among(q: str, some: list[Route]) -> tuple[Route, str] | None:
    asked = set(stems(q))
    meant = asked | {finder.stem(x) for w in asked for x in finder.others(w)}
    best: tuple[int, int, Route, str] | None = None
    for r in some:
        for phrase in () if r.off else r.words:
            own = set(stems(phrase))
            if own <= meant and (best is None or (len(own), len(own & asked)) > best[:2]):
                best = (len(own), len(own & asked), r, phrase)
    return (best[2], best[3]) if best else None


def said_in(q: str, sources: set[int] | None = None, most: int = 3) -> list[Route]:
    """(0.18.0) The routes to data whose words are all in the question ("the ratio of failed nightly runs to all the runs": failed runs): what the
    team means by them is told to the LLM with a question about several figures. The longest first. `sources`: those that who asks may read (none said: what the team taught only)."""
    asked = set(stems(q))
    meant, out = asked | {finder.stem(x) for w in asked for x in finder.others(w)}, []
    from supagent.light import known

    for r in current()[1]:
        if not r.off and r.kind != "dashboard" and (n := max((len(own) for x in r.words if (own := set(stems(x))) and own <= meant), default=0)):
            out.append((-n, r))
    for r in known.figures(sources) if sources else ():        # (0.19.0) then what was chosen before, when the team taught nothing of these words
        if (own := set(r.words[0].split())) <= {finder.canonical(w) for w in asked} and not any(own & {t for x in taught.words for t in stems(x)} for _n, taught in out if not isinstance(taught, Chosen)):
            out.append((1 - len(own) / 10, r))
    return [r for _n, r in sorted(out, key=lambda x: x[0])[:most]]


def left(words: list[str], phrase: str, by: list[str]) -> list[str]:
    """The words of the question that the route does not explain: the LLM reads them."""
    own = set(stems(phrase)) | {t for b in by for t in (finder.stem(norm(b)), *finder.name_tokens(b))}
    own |= {finder.stem(x) for w in own for x in finder.others(w)}
    return [w for w in asking.words_asked(words) if w not in own and not finder.others(w) & own]


SHARE = re.compile(r"\b(?:share|percent\w*|rate|ratio|part|pourcentage|taux|proportion)\b|%")


def form(r: Route, q: str, words: list[str], phrase: str, by: list[str], agg: str | None) -> dict[str, Any] | None:
    """The form the route fills in alone. None: the question asks something else, or more: the LLM reads it."""
    if left(words, phrase, by) or SHARE.search(norm(q)) and not SHARE.search(norm(phrase)):
        return None
    calc = asking.SAID.get(agg or "", agg or "")
    if not r.calculate:
        return None
    if calc and calc != r.calculate and not (r.calculate == "count" and calc in ("sum", "maximum", "minimum")):      # ("the total", "the highest number of failed jobs")
        if r.calculate not in ("average", "maximum", "minimum", "sum", "p95", "median"):
            return None
    else:
        calc = r.calculate
    return {"source": "S1", "calculate": calc, "field": r.field, "only": r.only, "by": by[0] if by else r.by}


# --------------------------------------------------------------------------------------------- #
# tried: where a question goes, before anything is read
# --------------------------------------------------------------------------------------------- #
ENGINE = {"osagg": "OpenSearch (osagg)", "promagg": "Prometheus (promagg)"}


def explain(question: str, username: str, use_llm: bool = True) -> dict[str, Any]:
    """Where this question goes and why, for the Routing page and for the tool `route`: nothing is read. `use_llm`: False, what the
    code finds alone."""
    from supagent.light import cards, say
    from supagent.light.agent import LightAgent, Target

    agent, question = LightAgent(username), " ".join((question or "").split())[:500]
    agent.reads_only, agent.code_only, agent.now, agent.french = True, not use_llm, _now(), say.is_french(question)
    question = agent._by_name(question)
    said = agent._without_reading(question)
    if said is None:
        cards.ensure()
    if said is None and agent._linked(question) is not None:
        return {"question": question, "goes_to": "the map", "sources": [], "decided_by": "code", "why": "a question about links", "llm_calls": 0,
                "text": "Goes to the map: a question about what is linked to what."}
    target = None if said else agent._target(question)
    if not isinstance(target, Target):
        return {"question": question, "goes_to": "", "sources": [], "decided_by": "", "llm_calls": agent.calls,
                "text": "No source: " + (" ".join(str(said or target).split())[:400])}
    some = sources_of(target)
    by = agent.route or {"by": "code", "said": "the names, the values and the descriptions of what was learned"}
    goes = " and ".join(dict.fromkeys(s["engine"] for s in some)) or "nothing"
    limited = ", ".join(f"{k} = {v}" for k, v in target.where.items())
    lines = [f"Goes to {goes}."] + [f"- {s['kind']} {s['name']}" + (f" ({s['database']})" if s.get("database") else "") + (f": {s['calculates']}" if s.get("calculates") else "") for s in some[:6]]
    lines += [f"Limited to {limited}."] if limited else []
    if target.plan is not None:                               # (0.18.0) several figures side by side
        lines += [f"Side by side: {', '.join(target.plan.names)}" + (f"; computed: {', '.join(n for n, _t in target.plan.formulas)}" if target.plan.formulas else "") + "."]
        lines += [f"Compared with {target.plan.other.label}."] if target.plan.other is not None else []
    lines += [f"Period: {target.window.label}.", f"Decided by {by['by']}: {by['said']}."]
    return {"question": question, "goes_to": goes, "sources": some, "limited_to": dict(target.where), "period": target.window.label, "decided_by": by["by"], "why": by["said"],
            "route": {k: by[k] for k in ("route", "ask", "why", "who") if by.get(k)}, "llm_calls": agent.calls, "text": "\n".join(lines)}


def _now() -> dt.datetime:
    from supagent.common import now

    return now()


def sources_of(target: Any) -> list[dict[str, Any]]:
    """What a target reads: the engine, the source, what is calculated; the same for the page, the tools and the answer."""
    from supagent.light import NAMES
    from supagent.light.measures import form_of, told_of
    from supagent.models import BoardCard, KObject, Source

    out: list[dict[str, Any]] = []
    for ident, by, how in target.measures:
        o = db.session.get(KObject, int(ident))
        if o is None:
            continue
        s = db.session.get(Source, o.source_id)
        how = form_of(how)
        what = asking.SAID.get(how.get("agg"), how.get("agg") or "its usual figure") if not how.get("resource") else str(how.get("title") or how["resource"])
        said = what + (f" of {o.name}" if o.kind == "field" else "") + (f" of {told_of(how['part'])}" if how.get("part") else "") + (f" where {told_of(how['only'])}" if how.get("only") else "") + (
            f" by {', '.join(by)}" if by else "")
        out.append({"engine": ENGINE.get(str(s.backend if s else ""), str(s.backend if s else "")), "kind": "index" if o.kind == "field" else o.kind, "name": o.parent if o.kind == "field" else o.name,
                    "database": s.database_name if s else "", "calculates": said})
    if target.cards:
        seen: dict[tuple[str, str], int] = {}
        for system, title in db.session.query(BoardCard.system, BoardCard.board_title).filter(BoardCard.id.in_(target.cards)):
            seen[(system, title)] = seen.get((system, title), 0) + 1
        out += [{"engine": f"a dashboard ({NAMES.get(system, system)})", "kind": "dashboard", "name": title, "calculates": f"{n} panel{'s' if n > 1 else ''}"} for (system, title), n in seen.items()]
    return out


# --------------------------------------------------------------------------------------------- #
# suggested by the LLM, from what was learned; kept by a person
# --------------------------------------------------------------------------------------------- #
SUGGEST = """You prepare the routing of a monitoring assistant: which words of a question are answered by this source. You are given one source with its fields and \
some of their values. Call suggest_routes with the 3 routes that people of a production team would ask most: first what fails or is late, then how many, then how long or how much.
Rules:
- words: 2 short phrases of 2 or 3 words that mean the same, as people say them, one in English and one in French (failed jobs, jobs en échec). Name the thing the records are about, never a field's name, \
a person, a server, a date or a period.
- calculate and field: field only for a number field; count needs none.
- only: NAME=value with a field and a value that are written in the source; empty when nothing is to be left out.
- by: a word field, only when the answer is of no use without it; else leave it out.
- why: at most 8 words in English, for a colleague.
- Two routes never have the same words. Only what this source really says."""
LONGEST = 50.0                                                # seconds for one source: a small local model writes slowly, a web server waits for about a minute
SUGGEST_FORM = [{"type": "function", "function": {"name": "suggest_routes", "description": "The routes to this source", "parameters": {"type": "object", "properties": {"routes": {
    "type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "object", "properties": {
        "words": {"type": "array", "items": {"type": "string"}}, "calculate": {"type": "string", "enum": [c for c in asking.CALCULATE if c != "share"]}, "field": {"type": "string"},
        "only": {"type": "array", "items": {"type": "string"}}, "by": {"type": "string"}, "why": {"type": "string"}}, "required": ["words", "calculate", "only", "why"]}}}, "required": ["routes"]}}}]


def unrouted(username: str, most: int = 12) -> list[dict[str, str]]:
    """The sources this person may read that no route names yet, the ones with the most records first: what a suggestion is asked for."""
    from supagent.light import entities
    from supagent.models import KObject

    mine, done = entities.Viewer(username).sources, {r.ask for r in current()[1]}
    if not mine:
        return []
    of = db.session.query(KObject).filter(KObject.source_id.in_(mine), KObject.gone_at.is_(None))
    some = sorted(of.filter(KObject.kind == "index"), key=lambda o: (not o.description, -float((o.stats or {}).get("docs") or 0), o.name))
    some = [o for o in some if f"index:{o.name}" not in done][:most]
    return [{"ask": f"index:{o.name}", "said": _line(o.description, 160)} for o in some]


def suggest(ask: str, username: str, llm: Any = None) -> dict[str, Any]:
    """What the LLM proposes for one source: each route checked as if a person had written it, those that cannot work left out. Nothing is saved."""
    from supagent.light import entities
    from supagent.llm import LLM, bounded
    from supagent.models import KObject

    kind, _s, name = ask.partition(":")
    o = db.session.query(KObject).filter(KObject.kind == kind, KObject.name == name, KObject.gone_at.is_(None), KObject.source_id.in_(entities.Viewer(username).sources or {0})).first() if kind in ("index", "metric") else None
    if o is None:
        raise Refused(f"no index or metric is named \u201c{name}\u201d among what you may read")
    told = {n for (n,) in db.session.query(KObject.name).filter(KObject.source_id == o.source_id, KObject.parent == o.name, KObject.description.isnot(None), KObject.gone_at.is_(None))}
    card = asking._card("S1", o, told, [], {finder.stem(w) for w in ("failed", "error", "status", "duration")}, set())
    if card is None:
        raise Refused(f"no field of {name} was learned")
    llm = llm or LLM()
    with bounded(llm, LONGEST):
        msg = llm.chat([{"role": "system", "content": SUGGEST}, {"role": "user", "content": f"SOURCE\n{card.text}"}], tools=SUGGEST_FORM, max_tokens=450, tool_choice="required")
    taken = {frozenset(stems(w)) for r in current()[1] for w in r.words}
    out, left = [], []
    for form in asking._forms(msg):
        for x in (form.get("routes") if isinstance(form.get("routes"), list) else [])[:5]:
            if not isinstance(x, dict):
                continue
            words = [w for w in _some(x.get("words")) if stems(w) and frozenset(stems(w)) not in taken]
            try:
                r = real(route({**{k: x.get(k) for k in ("calculate", "field", "only", "by", "why")}, "field": x.get("field") if x.get("calculate") not in ("count", "per_second") else "", "words": words, "ask": ask}))
            except Refused as ex:
                left.append(str(ex))
                continue
            taken |= {frozenset(stems(w)) for w in r.words}
            out.append(r.kept())
    if left:
        log.info("supagent: routing: %s suggestions for %s were left out: %s", len(left), ask, "; ".join(left)[:400])
    return {"ask": ask, "routes": out, "left_out": len(left)}
