"""A slow source: what is unusual was found on the panels compared so far. The headline says "at least", and a panel whose
usual values were not read in time is never called normal."""
from __future__ import annotations

import datetime as dt

import pytest


@pytest.fixture()
def say(app):
    from supagent.light import say as module

    return module


@pytest.fixture()
def W(app):
    from supagent.light.window import Window

    return Window(dt.datetime(2026, 9, 23, 23, 30), dt.datetime(2026, 9, 24, 23, 30), "last 24 hours")


def panel(title, verdict="normal", partial=False):
    from supagent.light.reading import Line, Reading

    return Reading(system="grafana", board="g", board_title="Grid", title=title, partial=partial, ident=hash(title) % 10_000, level=True,
                   lines=[Line(name="a", value=9.0, usual=None if partial else 2.0, verdict="" if partial else verdict)])


def test_the_count_is_at_least_when_some_were_not_compared(say, W):
    rs = [panel("Queue", "high"), panel("CPU", partial=True), panel("Memory", partial=True), panel("Disk")]
    said = say.brief(rs, W, False)
    assert said.startswith("**At least 1 of 4 figures") and "(2 not compared in time)" in said.splitlines()[0]
    normal = next(x for x in said.splitlines() if x.startswith("Normal"))
    assert "Disk" in normal and "CPU" not in normal and "Compared only in part" in said and "CPU, Memory" in said
    assert say.brief(rs, W, True).startswith("**Au moins 1 chiffre") and "2 non comparés à temps" in say.brief(rs, W, True)


def test_nothing_unusual_so_far_is_not_all_normal(say, W):
    said = say.headline([panel("Queue"), panel("CPU", partial=True)], W, False)
    assert said.startswith("**Nothing unusual so far** (1 not compared in time)")


def test_the_llm_is_told_not_to_call_them_normal(say, W):
    told = say.for_summary([panel("Queue", "high"), panel("CPU", partial=True), panel("Disk")], W, 2000)
    assert "NORMAL: Disk" in told and "NOT COMPARED IN TIME (do not call them normal): CPU" in told


@pytest.mark.parametrize("french, said", [(False, "**1 of 2 figures needs attention**, last 24 hours."), (True, "**1 chiffre sur 2 demande votre attention**, last 24 hours.")])
def test_a_whole_reading_keeps_its_sure_count(say, W, french, said):
    assert say.headline([panel("Queue", "high"), panel("Disk")], W, french) == said
