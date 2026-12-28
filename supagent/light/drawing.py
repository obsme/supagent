"""(0.20.0) A chart asked for in the chat: "show me a chart of the failed jobs", "trace la courbe du CPU de srv-3", "make a chart of it".

Until 0.19.1 the word "chart" sent any question to the dashboards. It says how to show the answer, and nothing of where to read it: it is taken out of the
question, which is asked of the metrics and the indices like any other, and what was read is drawn. The code draws, never the LLM: a line over time
for a number, a line each for a few names, bars for a ranking, two bars for two dates."""

from __future__ import annotations

import re
from typing import Any

from supagent.light import finder
from supagent.light.picture import bar, line

NAMES, BARS = 5, 15                                            # lines of one picture, bars of one picture
_SORT = r"(?:line|bars?|column|area|pie|time[- ]?series|trend|small|simple|nice|little|quick|petite?|jolie?|beau)"
_WHAT = rf"(?:{_SORT}\s+)*(?:charts?|graphs?|graphics?|plots?|curves?|histograms?|visuali[sz]ations?|graphiques?|graphes?|courbes?|histogrammes?|camemberts?)(?:\s+(?:en|\u00e0|a|de)\s+(?:barres?|lignes?|secteurs?|b\u00e2tons?))?\b"
_A = r"(?:(?:a|an|the|one|some|this|same|un|une|le|la|les|des|du)\s+|l')?"
_VERB = r"(?:show|give|make|build|draw|create|plot|display|get|do|generate|prepare|want|need|add|see|put|turn|fai[st]|faire|faites|montre[rz]?|affiche[rz]?|trace[rz]?|dessine[rz]?|donne[rz]?|cr[\u00e9e]{1,2}[rz]?|g[\u00e9e]n[\u00e8e]re[rz]?|veux|voudrais|voir)"
_ME = r"(?:[- ](?:me|us|moi|nous))?"
_OF = r"(?:\s*(?::|\b(?:of|for|with|showing|about|on|that shows?|to (?:see|compare|show)|which shows?|avec|sur|pour|montrant|qui montre|des|du|de(?=\s))\b(?!\W*$)|\bd['\u2019])\s*)?"
_IT = r"(?:it|this|that|them|these|those|all that|the same|\u00e7a|ca|cela|celui-ci|(?:the|this|these|those|le|la|les|ce|ces|cette)\s+(?:same\s+)?(?:last\s+)?(?:answers?|results?|figures?|numbers?|values?|r\u00e9sultats?|r\u00e9ponses?|chiffres?|valeurs?))"
# the noun at the head of the sentence: "show me a bar chart of ...", "graph of ..."
_HEAD = re.compile(rf"^\W*{finder._KIND}(?:{_VERB}{_ME}\s+)?{_A}{_WHAT}{_OF}", re.I)      # pylint: disable=protected-access
# the verb: "plot the memory of ...", "trace-moi le CPU de ..."
_DRAW = re.compile(rf"^\W*{finder._KIND}(?:plot|draw|graph|chart|visuali[sz]e|trace[rz]?|dessine[rz]?|visualise[rz]?){_ME}\s+(?=\w)", re.I)      # pylint: disable=protected-access
# beside the question: "... in a chart", "... and make a graph of it", "... sous forme de graphique"
_BESIDE = re.compile(rf"(?:\s*,)?\s*(?:\b(?:and|then|et|puis)\s+)?(?:\b{_VERB}{_ME}\s+(?:{_IT}\s+)?)?\b(?:in|as|on|with|into|using|by|en|sous forme de|sous la forme d['\u2019]|dans|avec|comme|par)\s+{_A}{_WHAT}(?:\s+(?:please|svp))?", re.I)
_AND = re.compile(rf"(?:\s*,\s*|\s+(?:and|then|et|puis)\s+)(?:(?:and|then|et|puis)\s+)?(?:{_VERB}|plot|draw|graph|chart|visuali[sz]e){_ME}\s+(?:{_A}{_WHAT}(?:\s+(?:of|for|de|pour)\s+{_IT})?|{_IT})\s*(?=$|[.?!,])", re.I)
_LAST = re.compile(rf"^\W*(?:(?:of|for|from|with|de|du|avec|pour)\s+)?(?:{_IT})?\W*$", re.I)
# a page of the team, or its charts themselves: these are read, nothing is drawn
_PAGES = re.compile(r"\b(?:dash(?:board)?s?|tableaux? de bord|boards?|panels?|panneaux?|grafana|kibana|superset|opensearch dashboards?)\b", re.I)
_THEIRS = re.compile(rf"\b(?:which|what|how many|list|all|any|quel(?:le)?s?|combien de|liste[rz]?|tous|toutes)\s+(?:\w+\s+){{0,2}}(?:charts|graphs|plots|visuali[sz]ations|graphiques|graphes|courbes)\b|"
                     rf"\b(?:analy[sz]e[rz]?|explain|describe|read|open|check|summari[sz]e|what (?:does|do|is|says?)|what's|explique[rz]?|ouvre[rz]?|que (?:dit|disent|montre|montrent))\s+(?:\w+\s+){{0,2}}{_WHAT}", re.I)
_LINE = re.compile(r"\b(?:line|time[- ]?series|trend|curves?|courbes?|lignes?|over time|evolution|\u00e9volution|au fil du temps)\b", re.I)
_BARS = re.compile(r"\b(?:bars?|columns?|histogram(?:me)?s?|pie|barres?|b\u00e2tons?|camemberts?|secteurs?)\b", re.I)


def asked(q: str) -> tuple[str, str] | None:
    """(what kind: "line", "bars" or "", the question without the words that ask for a chart), or None: none is asked for. The question is "" when the chart is of the answer before."""
    if _PAGES.search(q) or _THEIRS.search(q):
        return None
    rest = _AND.sub(" ", _BESIDE.sub(" ", q))
    if (head := _HEAD.match(rest)) or (head := _DRAW.match(rest)):
        rest = rest[head.end():]
    if rest == q:
        return None
    kind = "bars" if _BARS.search(q) else "line" if _LINE.search(q) else ""
    rest = " ".join(rest.split()).strip(" ,;:")
    return kind, "" if _LAST.match(rest) else rest


def step_of(w: Any) -> str:
    """The step of a line over this period: some tens of points."""
    return "@minute" if w.minutes <= 180 else "@hour" if w.minutes <= 3 * 1440 else "@day" if w.minutes <= 120 * 1440 else "@week"


def _ranking(readings: list[Any], plan: Any, w: Any, q: str, french: bool) -> dict[str, Any] | None:
    """Bars: a name each, two bars when two dates (or two figures of one unit) are compared."""
    from supagent.light import several

    asked = several.top_of(q)                                  # ("the 5 busiest servers": five, and nothing said of the others)
    most = min(asked or BARS, BARS)
    if plan is None:
        r = next((r for r in readings if r.lines and r.state != "unknown"), None)
        rows = sorted((x for x in r.lines if x.value is not None), key=lambda x: (x.value if r.lowest else -x.value)) if r is not None else []
        return bar(r.called or r.title, r.by, [(x.name, [x.value]) for x in rows[:most]], [r.called or r.title], r.unit, 0 if asked else len(rows)) if r is not None else None
    columns, shown, _alone = several.side_by_side(readings, plan)
    columns = [c for c in columns if c.unit == columns[0].unit][:3]
    if not columns or not shown:
        return None
    keys = several.ranked(columns, shown, plan, q)
    if plan.other is not None:
        c = columns[0]
        return bar(c.name, plan.by, [(shown[k], [c.value(k), c.value(k, True)]) for k in keys[:most]], [w.label, plan.other.label], c.unit, 0 if asked else len(keys))
    return bar(columns[0].name if len(columns) == 1 else " / ".join(c.name for c in columns), plan.by, [(shown[k], [c.value(k) for c in columns]) for k in keys[:most]], [c.name for c in columns], columns[0].unit, 0 if asked else len(keys))


def _over_time(agent: Any, t: Any, measures: list[Any], names: list[str], w: Any, seconds: float) -> dict[str, Any] | None:
    """A line for each figure (or each name), a point for each hour or day: read once more, by the hour."""
    from supagent.light import several
    from supagent.light.measures import Shared

    p = t.plan
    plan = several.Plan(list(names), by=step_of(w), formulas=list(p.formulas) if p is not None else [], other=p.other if p is not None and len(measures) == 1 else None, even=p.even if p is not None else True, french=agent.french, drawn=True)
    flat = [(int(m[0]), [], {k: v for k, v in (m[2] if isinstance(m[2], dict) else {"agg": m[2], "only": [], "part": []}).items() if k not in ("limit", "lowest")}) for m in measures]
    got = several.read(agent.username, flat, plan, Shared(several.from_the_next(w, plan.by[1:]), agent.now, where=t.where, back=t.back), seconds)
    _text, table = several.answer(got, plan, w, "", agent.french)
    return table.get("picture")


def draw(agent: Any, t: Any, readings: list[Any], kind: str, seconds: float = 12.0) -> dict[str, Any] | None:
    """The picture of what was just read for this question, or None: there is nothing to draw (one value, no value)."""
    from supagent.light import picture, several
    from supagent.light.measures import TIMES

    known = [r for r in readings if r.state != "unknown" and not r.at]
    if not t.measures or not known:
        return None
    p, w = t.plan, t.window
    if p is not None and p.by in TIMES:                        # (its days or hours are the answer: drawn from them)
        return agent.picture
    if p is None and kind != "bars" and len(known) == 1 and known[0].trend and len(known[0].lines) <= min(NAMES, len(known[0].trend)):
        return line(known[0].called or known[0].title, [(n, [(a, v) for a, v in pts]) for n, pts in known[0].trend.items()], known[0].unit, False, True)
    split = next((m[1][0] for m in t.measures if m[1]), "")
    among = next((m[2]["among"] for m in t.measures if isinstance(m[2], dict) and m[2].get("among")), None) or {}
    named = [str(n) for v in among.values() for n in v]
    if split and (kind == "bars" or kind != "line" and not (named and len(named) <= NAMES and (p is None or p.other is None))):
        return _ranking(readings, p, w, t.question or agent.question, agent.french)
    names = list(p.names) if p is not None else [str(known[0].called or known[0].title)]
    measures = [(int(m[0]), list(m[1] or []), m[2]) for m in t.measures]
    if split:                                                  # the first names of the ranking, or those that were compared: a line each
        first = named[:NAMES] or [x.name for x in sorted((x for x in known[0].lines if x.value is not None), key=lambda x: (x.value if known[0].lowest else -x.value))][:NAMES] or \
            sorted(known[0].every, key=lambda k: -(known[0].every[k] or 0.0))[:NAMES]
        ident, by, how = measures[0]
        how = {**(how if isinstance(how, dict) else {"agg": how, "only": [], "part": []}), "among": {by[0]: first}}
        plan = several.Plan(names[:1], by=step_of(w), french=agent.french)
        measures, _note = several.beside([(ident, [by[0]], how)], plan, agent.french)
        names = [str(x) for x in plan.names]
        if len(measures) < 2:
            measures, names = [(ident, [], how)], first[:1]
    made = _over_time(agent, t, measures[:NAMES], names[:NAMES], w, seconds)
    return made or (_ranking(readings, p, w, t.question or agent.question, agent.french) if split else picture.of_readings(known, []))
