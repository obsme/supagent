"""(0.19.1) How one subject goes, no figure being named: "anything weird with the parcel runs?" is their number and what goes wrong in them, beside their usual."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, found", [
    ("anything weird with the parcel runs yesterday?", True), ("is there a problem with the runs?", True), ("are the runs ok today?", True), ("how are the runs doing?", True), ("quelque chose de bizarre avec les runs hier ?", True),
    ("comment vont les runs aujourd'hui ?", True), ("un souci avec les runs ?", True),
    ("how many runs yesterday?", False), ("how long are the runs?", False), ("why are the runs failing?", False), ("which runs are abnormal?", False), ("how are the late runs?", False), ("anything weird?", False), ("is everything running ok?", False), ("is it running fine on robot-3?", False),
    ("is there a problem with the weather?", False), ("are the runs slower than yesterday?", False)])
def test_the_questions_that_ask_how_a_subject_goes(data, q, found):  # noqa: F811
    from superset import db

    from supagent.light import finder, kpis
    from supagent.light.agent import LightAgent
    from supagent.models import Source

    src = {s.id for s in db.session.query(Source)}
    places = finder.index().places(q, src)
    got = kpis.of_subject(src, NOW, q, LightAgent._own_words(q, places), places)
    assert bool(got) is found, got
    if got:
        assert got[0] == "parcel-runs" and [k.kind for k in got[1]][:2] == ["", "failed"]


def test_the_answer(data, monkeypatch):  # noqa: F811
    text, _t, a = _ask(monkeypatch, "anything weird with the parcel runs yesterday?", Talk())
    assert text.startswith("**Nothing unusual** in parcel-runs, yesterday.") and "| parcel-runs | 720 | 720 |" in text and "| parcel-runs: FAILED | 150 | 144 |" in text and a.calls == 0, text
    text, _t, _a = _ask(monkeypatch, "are the runs ok today?", Talk())
    assert text.startswith("**Unusual** in parcel-runs, today: **parcel-runs: FAILED** 276 (usually 138)."), text
    text, _t, _a = _ask(monkeypatch, "how are the parcel runs in SOUTH yesterday?", Talk())
    assert text.startswith("**SOUTH: nothing unusual** in parcel-runs, yesterday.") and "| 480 | 480 |" in text, text
    text, _t, _a = _ask(monkeypatch, "quelque chose de bizarre avec les runs hier ?", Talk())
    assert text.startswith("**Rien d\u2019inhabituel** dans parcel-runs, hier."), text


@pytest.mark.parametrize("q, kind", [
    ("is any server down?", ""), ("how many servers are down?", ""), ("are the servers ok?", "went_wrong"), ("les serveurs ne r\u00e9pondent plus", "went_wrong"), ("anything new?", "changed"), ("what is new?", "changed"), ("quoi de neuf ?", "changed")])
def test_servers_that_are_down_and_what_is_new(light, q, kind):  # noqa: F811
    from supagent.light import kpis
    from supagent.light.agent import LightAgent

    assert kpis.asked(q, LightAgent._own_words(q), {}, []) == kind


@pytest.mark.parametrize("q", ["what's up with the parcel runs?", "anything on the parcel runs today?", "\u00e7a va les parcel runs ?", "any news on the parcel runs?", "quoi de neuf sur les parcel runs ?"])
def test_everyday_openings_about_a_subject(data, q):  # noqa: F811
    import datetime as dt

    from supagent.light import finder, kpis
    from supagent.light.agent import LightAgent

    ix = finder.index()
    assert kpis.of_subject(set(ix.sources), dt.datetime(2026, 9, 24, 23, 30), q, LightAgent._own_words(q), ix.places(q)) is not None
