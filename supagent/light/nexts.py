"""(0.19.0) What to ask next: at most three whole questions, chosen by the code from what was just read, and only among those that can be answered here.
The same list is under the answer of the chat, one click each, and in the answer of the tools API, for an AI that knows nothing of the platform: the
figures that go with this one (the memory of that server beside its CPU), who is behind a number, why, when a disk is full.

Each one stands alone (the thing, the measure, the period): nothing is remembered between two calls of the tools."""

from __future__ import annotations

import logging
import re
from typing import Any

from superset import db

from supagent.knowledge.words import norm
from supagent.light import finder, resources, stated
from supagent.light import window as W
from supagent.light.reading import said_by

log = logging.getLogger(__name__)
MOST = 3
# the figures that a person looks at beside this one, the first that can be read here
BESIDE: dict[str, tuple[str, ...]] = {
    "cpu": ("memory", "load"), "memory": ("cpu", "memory kills"), "swap": ("memory", "memory kills"), "disk": ("disk activity", "inodes"), "load": ("cpu", "iowait"), "cores": ("cpu", "load"),
    "iowait": ("disk activity", "load"), "disk activity": ("iowait", "disk"), "inodes": ("disk",), "network in": ("network errors", "cpu"), "network out": ("network errors", "cpu"),
    "network errors": ("network in",), "memory kills": ("memory", "swap"), "down": ("reboots",), "reboots": ("uptime", "memory kills"), "uptime": ("reboots",), "temperature": ("cpu",),
    "heap": ("gc", "memory"), "gc": ("heap", "cpu"), "throttling": ("cpu", "memory"), "pod restarts": ("memory kills", "throttling"), "exporters": ("down",), "units": ("reboots",),
    "tablespaces": ("oracle connections", "asm"), "asm": ("tablespaces",), "database size": ("postgresql connections", "tablespaces"), "deadlocks": ("long transactions", "postgresql connections"), "long transactions": ("deadlocks", "postgresql connections"),
    "probes": ("probe time", "certificates"), "probe time": ("probes",), "certificates": ("probes",), "kafka lag": (), "redis memory": ("redis connections", "redis up"),
    **{f"{k} up": tuple(x for x in (f"{k} connections", f"{k} lag") if x in resources.RESOURCES) for k in resources.ENGINES},
    **{f"{k} connections": tuple(x for x in ("tablespaces" if k == "oracle" else "", "long transactions" if k == "postgresql" else "", "redis memory" if k == "redis" else "", f"{k} lag") if x in resources.RESOURCES) for k in resources.ENGINES},
    **{f"{k} lag": (f"{k} connections", f"{k} up") for k, e in resources.ENGINES.items() if e[4]},
    **{f"{k} {a}": tuple(f"{k} {b}" for b in ("errors", "latency", "refused") if b != a) for k in ("loki", "mimir") for a in ("errors", "latency", "refused")}}


def after(agent: Any) -> list[str]:
    """The questions, for the answer this agent just gave. Never an error: an answer without them is still the answer."""
    try:
        if agent.target is None or not agent.readings:
            return []
        t = agent.target
        other = getattr(agent, "_also_in", "")                 # (0.19.1) two sources have these records: the same question, of the other one
        first = [agent.question.strip(" ?!.") + (f" dans l'index {other}" if agent.french else f" in the {other} index")] if other else []
        board = getattr(agent, "_board_too", "")               # (0.20.0) the data answered, and a dashboard has these words as its title
        first += [("analyse le tableau de bord " if agent.french else "analyse the dashboard ") + board] if board else []
        out = _of_boards(agent) if t.cards else _of_figure(agent, t.measures[0]) if len(t.measures) == 1 and t.plan is None else []
        return list(dict.fromkeys(x[:1].upper() + x[1:] for x in [*first, *out] if x))[:MOST]
    except Exception:  # pylint: disable=broad-except
        db.session.rollback()
        log.warning("supagent: no next question was found", exc_info=True)
        return []


def among(hits: list[Any], french: bool) -> list[str]:
    """Several dashboards match: a whole question for each."""
    from supagent.light import NAMES

    names = [h.name for h in hits]
    return [("analyse le tableau de bord " if french else "analyse the dashboard ") + h.name + (f" ({NAMES[h.system]})" if names.count(h.name) > 1 else "") for h in hits]


def of_things(agent: Any) -> list[str]:
    """What can be asked of the things a question names, when what it asks cannot be done ("restart srv-3")."""
    try:
        where = agent._where(finder.index().places(agent.question, agent.sources()))      # pylint: disable=protected-access
        return [f"qu'est-ce qui ne va pas sur {v} ?" if agent.french else f"what is wrong with {v}?" for v in list(where.values())[:MOST]]
    except Exception:  # pylint: disable=broad-except
        db.session.rollback()
        log.warning("supagent: the things of a question were not found", exc_info=True)
        return []


def _when(agent: Any) -> str | None:
    """The period in words that are read again as the same one; None: it has no such words."""
    w = agent.window
    if w is None or not w.named:
        return ""
    again = W.read(w.label, agent.now, agent.french)
    return " " + w.label if again is not None and (again.start, again.end) == (w.start, w.end) else None


def _of_figure(agent: Any, measure: Any) -> list[str]:
    ident, by, how = measure
    how, fr, when = how if isinstance(how, dict) else {}, agent.french, _when(agent)
    if when is None:
        return []
    typed = {s.name.lower() for s in stated.conditions(agent.question)}
    where = {k: v for k, v in agent.target.where.items() if k.lower() not in typed}
    thing = next(iter(where.values()), "") if len(where) == 1 else ""
    known = [r for r in agent.readings if r.state != "unknown"]
    if not known:
        return []
    linked = (f"\u00e0 quoi est li\u00e9 {thing} ?" if fr else f"what is {thing} linked to?") if thing and _on_the_map(agent, thing) else ""
    if key := how.get("resource"):
        found = resources.find(BESIDE.get(key, ()), dict(agent.target.where), agent.sources())
        if not thing and agent.target.where:
            return []
        of = (f" de {thing}" if fr else f" of {thing}") if thing else (" par serveur" if fr else " by server")
        out = [resources.said(k, fr) + of + when for _i, k, _w in found]
        full = [f"quand le disque de {thing} sera-t-il plein ?" if fr else f"when will the disk of {thing} be full?"] if key == "disk" and thing else []
        return [*full, *out[:MOST - len(full) - bool(linked)], linked]
    return [*_of_records(agent, ident, by, how, thing, when), linked]


def _of_records(agent: Any, ident: int, by: list[str], how: dict[str, Any], thing: str, when: str) -> list[str]:
    """A number of records: why, and by whom."""
    from supagent.light import kpis, say, teach
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    if o is None or o.kind == "metric" or how.get("agg") != "count" or agent.target.unused:      # (0.19.1: "returned runs by robot", when nothing says "returned")
        return []
    fr, out = agent.french, []
    index = o.parent if o.kind == "field" else o.name
    what = teach.named(re.sub(r"['\u2019]s\b", " ", stated.without(agent.question)))
    also = "".join(f" {('avec' if fr else 'with') if not n else ('et' if fr else 'and')} {s.name} {s.op} {' or '.join(s.values)}" for n, s in enumerate(stated.conditions(agent.question)))      # (0.20.1) (what was typed goes on, as it was typed)
    if thing:
        what = " ".join(w for w in what.split() if w.lower() != thing.lower())
    if norm(what) in ("same", "pareil", "meme", "the same", "le meme"):      # ("do the same for STOCK": of the figure, with its conditions)
        what = str(how.get("called") or "").partition(" (")[0]
        also = "".join(f" {('avec' if fr else 'with') if not n else ('et' if fr else 'and')} {c[0]} = {c[2][0]}" for n, c in enumerate(c for c in how.get("only") or [] if c[1] == "=" and len(c[2]) == 1 and not kpis.is_state(c)))
    if not what:
        return []
    of = ((f" de {thing}" if fr else f" of {thing}") if thing else "") + also
    mine = [k for k in kpis.book(agent.sources(), agent.now) if k.measure[0] == ident or (o.kind == "field" and k.name.startswith(index))]
    split = next((k.split for k in mine if k.split), "")
    wrong = any(op == "=" and kpis.bad([str(v) for v in values]) for _f, op, values in how.get("only") or [])
    if any((x.value or 0) > 0 and (wrong or say._odd(x)) for r in agent.readings for x in r.lines):      # pylint: disable=protected-access
        out.append(f"pourquoi autant de {what}{of}{when} ?" if fr else f"why so many {what}{of}{when}?")
    if split and not by and not thing:
        out.append(f"{what} {'par' if fr else 'by'} {said_by(split, fr)}{also}{when}")
    return out


def _of_boards(agent: Any) -> list[str]:
    """Production, or a dashboard: the first things that are still unusual."""
    from supagent.light import glance, say
    from supagent.light.entities import Viewer

    viewer = Viewer(agent.username)
    going, over = say.going_on(agent.readings)
    return [glance.ask_about(viewer, r, agent.french) for r in say.worst_first(going or over)[:MOST]]


def _on_the_map(agent: Any, thing: str) -> bool:
    from supagent.light import entities

    if not entities.ready():
        return False
    viewer = entities.Viewer(agent.username)
    return any(entities.bare(thing) in viewer.values(k) for k in entities.atlas().kinds.values() if viewer.kind(k))
