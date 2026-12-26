"""(0.19.1) What a person asks and how the LLM's form says it: the oldest as the minimum of a date, how many of a metric as a total, getting slower as against the usual."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401
from tests.test_ops_0190 import pool  # noqa: F401

NOW = dt.datetime(2026, 9, 24, 23, 30)


def _card(**fields):
    return SimpleNamespace(kind="index", key="S1", fields=fields)


@pytest.mark.parametrize("calculate, field, q, end", [
    ("minimum", "OPENED_AT", "le ticket le plus vieux, il date de quand ?", "first_time"), ("maximum", "OPENED_AT", "when did the last one come?", "last_time"), ("minimum", "STARTED", "runs", "first_time"),
    ("minimum", "RESPONSE_TIME", "the shortest response", ""), ("average", "STARTED", "runs", ""), ("minimum", "WAIT", "the shortest wait", ""), ("minimum", "", "the oldest run", "")])
def test_the_minimum_of_a_date_is_the_first_time(light, calculate, field, q, end):  # noqa: F811
    from supagent.light import several

    assert several._end_of_date({"calculate": calculate, "field": field}, q, _card(STARTED="date", WAIT="number")) == end


def test_no_card_or_a_metric_has_no_first_time(light):  # noqa: F811
    from supagent.light import several

    f = {"calculate": "minimum", "field": "STARTED"}
    assert several._end_of_date(f, "the oldest", None) == "" and several._end_of_date(f, "the oldest", SimpleNamespace(kind="metric", key="S1", fields={"STARTED": "date"})) == ""


@pytest.mark.parametrize("q, has", [("le run le plus vieux, il date de quand ?", "**Le plus ancien : "), ("when did the oldest parcel run come?", "**The oldest one: ")])
def test_the_oldest_by_a_date_that_is_not_listed(data, monkeypatch, q, has):  # noqa: F811
    text, _t, a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="minimum", name="oldest run", field="STARTED_AT", only=[])))
    assert text.startswith(has) and a.calls == 1, text


def test_how_many_of_a_metric_is_a_total(pool, monkeypatch):  # noqa: F811
    from supagent.light import measures as M

    used, use = pool
    seen = []
    real = M.read_each
    monkeypatch.setattr(M, "read_each", lambda u, jobs, s: seen.extend(jobs) or real(u, jobs, s))
    use(lambda expr, ms: {"": 1030.0})
    _ask(monkeypatch, "how many pool bytes are used right now?", Talk(form(source="zq_pool_used_bytes", calculate="sum", name="pool bytes used", by="")))
    assert any(isinstance(j[2], dict) and j[2].get("whole") and not j[1] for j in seen), seen


@pytest.mark.parametrize("q, value, key", [
    ("is SHOP getting slower this week?", 5.0, "as_usual"), ("is SHOP getting slower this week?", 50.0, "yes_more"), ("SHOP est de plus en plus lent ?", 50.0, "yes_more"), ("has it become faster?", 50.0, "no_more"),
    ("is it getting better than before?", 5.0, "as_usual"), ("which one is getting slower?", 50.0, "")])
def test_getting_slower_is_against_the_usual(light, q, value, key):  # noqa: F811
    from supagent.light import say
    from supagent.light.reading import Line, Reading

    r = Reading(system="metric", board="", board_title="", title="duration", unit="min")
    r.lines = [Line(name="", value=value, usual=5.0, change=None if value == 5.0 else 900.0, verdict="high" if value > 5 else "")]
    said = say.is_normal(q, [r], False)
    assert said == (say.text(key, False) + "\n\n" if key else ""), said


def _target(names, some, **plan):
    from supagent.light import several, window as W
    from supagent.light.agent import Target

    t = Target(measures=[(n + 1, [], {"agg": "count", "only": [["STATUS", "=", [s]]] if s else [], "part": []}) for n, s in enumerate(some)], where={}, window=W.default(NOW, False), said="", generic=False)
    t.plan = several.Plan(names=list(names), **plan)
    return t


def test_the_open_ones_beside_a_figure_of_the_period_are_open_now(light, monkeypatch):  # noqa: F811
    from supagent.light import measures as M
    from supagent.light import ops, several
    from supagent.light.agent import LightAgent
    from supagent.light.reading import Reading, Shared
    from supagent.light.window import Window

    monkeypatch.setattr(ops, "still", lambda *_a: Window(dt.datetime(2026, 9, 1), NOW, "now", True))
    a = LightAgent("admin")
    a.now = NOW
    t = _target(["late runs", "open tickets"], ["", "OPEN"])
    assert a._still(t) == "OPEN" and t.plan.names == ["late runs", "open tickets (now)"]
    assert t.measures[1][2]["open_since"] == "2026-09-01T00:00:00" and "open_since" not in t.measures[0][2] and t.window.label == "last 24 hours"
    seen = []

    def read(_u, jobs, _s):
        seen.extend(jobs)
        return [Reading(system="field", board="", board_title="", title="x") for _j in jobs]
    monkeypatch.setattr(M, "read_each", read)
    several.read("admin", t.measures, t.plan, Shared(t.window, NOW), 5.0)
    assert [j[3].window.start for j in seen] == [t.window.start, dt.datetime(2026, 9, 1)] and all("open_since" not in j[2] for j in seen) and seen[1][4] is False
    a._still(t)                                                # (read again: once, and never twice "(now)")
    assert t.plan.names == ["late runs", "open tickets (now)"]


@pytest.mark.parametrize("plan", [{"asks": "why"}, {"by": "@day"}])
def test_open_ones_over_time_are_of_the_period(light, monkeypatch, plan):  # noqa: F811
    from supagent.light import ops
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(ops, "still", lambda *_a: 1 / 0)
    a, t = LightAgent("admin"), _target(["late runs", "open tickets"], ["", "OPEN"], **plan)
    a.now = NOW
    a._still(t)
    assert not any("open_since" in m[2] for m in t.measures)


@pytest.mark.parametrize("q, over", [("are the pools okay?", True), ("is there enough room in the pools?", True), ("pool bytes by pool", False)])
def test_okay_of_what_is_used_and_what_there_is(pool, monkeypatch, q, over):  # noqa: F811
    _used, use = pool
    use(lambda expr, ms: {"pool=p1": 97.0, "pool=p2": 12.0} if "/" in expr else {"pool=p1": 970.0, "pool=p2": 120.0})
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="zq_pool_used_bytes", calculate="average", name="pool bytes used", by="pool")))
    assert ("at or above 90%" in text and "**p1**" in text and "this is normal" not in text) is over, text


@pytest.mark.parametrize("q, asks", [
    ("when did it happen?", "last_time"), ("when did PRICE fail last night?", "last_time"), ("when did the server crash?", "last_time"), ("quand est-ce que ca a plant\u00e9 ?", "last_time"), ("c'est arriv\u00e9 quand ?", "last_time"),
    ("when did it start to fail?", "since_when"), ("since when does it fail?", "since_when"), ("when did it first happen?", "since_when"), ("why did it happen?", "why"), ("what happened yesterday?", "")])
def test_when_it_happened_is_the_last_time(light, q, asks):  # noqa: F811
    from supagent.light import form as F

    assert F.asks_said(q) == asks


@pytest.mark.parametrize("q, by, has", [
    ("are the pools full?", "pool", "**1 of the 2** is at or above 90% at the highest moment: **p1**, **97%**."), ("how full are the pools?", "pool", "**p1** has the highest"),
    ("is the pool p2 full?", "", "**No**"), ("is the pool p1 full?", "", "**Yes**")])
def test_full_of_what_is_used_and_what_there_is(pool, monkeypatch, q, by, has):  # noqa: F811
    """Seen: "is this pool full?": the tasks that run and the tasks there can be, side by side, and no answer."""
    _used, use = pool
    full = {"pool=p1": 97.0, "pool=p2": 12.0}
    use(lambda expr, ms: {k: v for k, v in full.items() if by or k[-2:] in expr} if "/" in expr else {})
    text, _t, a = _ask(monkeypatch, q, Talk(form(source="zq_pool_used_bytes", calculate="average", name="pool bytes used", by=by, only=[] if by else [f"pool={q.split()[3]}"])))
    assert text.startswith(has) and "%" in text, text


def test_a_place_that_the_source_does_not_have_is_said_once_and_first(data, monkeypatch):  # noqa: F811
    """Seen: "failed jobs in NEW_YORK": "not limited" four times in one answer, and never in the first line."""
    from supagent.light import finder

    ix = finder.index()
    monkeypatch.setitem(ix.values, "new_york", [("field", next(iter(ix.values.values()))[0][1], "REGION", "other", "NEW_YORK")])
    text, _t, a = _ask(monkeypatch, "failed runs in new york yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert text.startswith("**For all, not only NEW_YORK**: this source has no region.") and text.count("NEW_YORK") == 1 and "Failed runs, yesterday: **150**" in text and a.partly, text
