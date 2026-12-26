"""(0.19.1) A state that the records just read do not have, the first record of a known figure, a date without hours, and "is it slow?"."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import Said
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


def test_a_state_that_is_not_there_is_asked_back_with_those_that_are(data, monkeypatch):  # noqa: F811
    """Seen: "how many shipments today?", then "and the pending ones?": the pending tasks of another source."""
    _x, trace, _a = _ask(monkeypatch, "how many runs yesterday?", Talk(form(source="S1", calculate="count", name="runs")))
    text, after, a = _ask(monkeypatch, "and the pending ones?", Talk(), earlier=[Said(trace)])
    assert text.startswith("**Nothing is \u201cpending\u201d in parcel-runs**: its STATUS says") and "**FAILED**" in text and a.calls == 0 and a.state == "unclear", text
    assert "and the failed ones?" in a.choices and after[-1]["args"]["choices"] == a.choices[:4]
    text, _t, a = _ask(monkeypatch, "and the failed ones?", Talk(), earlier=[Said(trace), Said(after)])      # (one of them is clicked)
    assert "FAILED" in text and "150" in text and a.calls == 0, text
    text, _t, a = _ask(monkeypatch, "et ceux en attente ?", Talk(), earlier=[Said(trace)])
    assert "attente" in text and a.state == "unclear" and a.calls == 0, text


def test_the_same_after_how_a_subject_goes(data, monkeypatch):  # noqa: F811
    said = []
    for q, has in (("did the runs finish yesterday?", "**Not all of them**"), ("and the pending ones?", "**Nothing is \u201cpending\u201d in parcel-runs**"), ("and the failed ones?", "**150**")):
        text, trace, a = _ask(monkeypatch, q, Talk(), earlier=list(said))
        said.append(Said(trace))
        assert has in text and a.calls == 0, text


@pytest.mark.parametrize("q, word", [("and the pending ones?", "pending"), ("which ones are cancelled?", "cancelled"), ("combien sont annul\u00e9s ?", "annules"), ("and the biggest ones?", ""), ("which ones matter?", ""), ("pending tasks", ""), ("how many servers?", "")])
def test_words_of_a_state(q, word):
    from supagent.light import steps

    assert steps.state_word(q) == word


def test_yesterday_and_not_47_hours_ago():
    from supagent.light import ops

    now = dt.datetime(2026, 9, 24, 23, 30)
    assert ops.since(dt.datetime(2026, 9, 23), now, False) == "yesterday" and ops.since(dt.datetime(2026, 9, 24), now, True) == "aujourd'hui"
    assert ops.since(dt.datetime(2026, 9, 21), now, False) == "3 days ago" and ops.since(dt.datetime(2026, 9, 24, 20, 30), now, True) == "il y a 3 heures" and ops.since(dt.datetime(2026, 9, 23, 0, 5), now, False) == "47 hours ago"


@pytest.mark.parametrize("q, than", [
    ("is pricing slow?", "is pricing slower than usual?"), ("was the latency really high yesterday?", "was the latency higher than usual yesterday?"), ("le site est lent ?", "le site est plus lent que d'habitude ?"),
    ("is the cpu too high?", "is the cpu too high?"), ("how slow is it?", "how slow is it?"), ("is fast delivery on?", "is fast delivery on?"), ("which one is slow?", "which one is slow?")])
def test_slow_is_slower_than_usual(q, than):
    from supagent.light import say

    assert say._so_much(q, True) == than


def test_the_unit_is_no_word_of_a_name():
    from supagent.light.reading import said_by

    assert [said_by(x) for x in ("LATENCY_MS", "DURATION_S", "IS_S", "ERROR_MS_TOTAL")] == ["latency", "duration", "is s", "error ms total"]


def test_the_first_of_a_known_figure_is_when_it_was(data, monkeypatch):  # noqa: F811
    """Seen: "what was the first trade today?" said how many there were, once "trades" was known."""
    for _n in range(2):
        text, _t, a = _ask(monkeypatch, "how many failed runs today?", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    text, _t, a = _ask(monkeypatch, "what was the first failed run today?", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert text.startswith("**The first one: Thu 24/09/2026"), text


def test_a_word_that_the_team_explained_is_read(data, monkeypatch):  # noqa: F811
    from supagent.light import asking
    from supagent.light.agent import LightAgent

    _x, trace, _a = _ask(monkeypatch, "how many runs yesterday?", Talk(form(source="S1", calculate="count", name="runs")))
    a = LightAgent("admin")
    a.before([Said(trace)])
    assert a._no_state("and the stuck ones?")[1:] == ("STATUS", ["FAILED", "SUCCESS"]) and a._no_state("and the failed ones?") is None and a._no_state("by how much?") is None
    monkeypatch.setattr(asking, "definitions", lambda words, *a, **k: ["stuck: longer than 2 hours"] if words == ["stuck"] else [])
    assert a._no_state("and the stuck ones?") is None


def test_show_me_the_reports_of_the_data(light, monkeypatch):  # noqa: F811
    from types import SimpleNamespace

    from supagent.light import finder, reports

    monkeypatch.setattr(reports, "of_user", lambda _u: [])
    a = SimpleNamespace(french=False, username="admin", now=dt.datetime(2026, 9, 24, 23, 30))
    monkeypatch.setattr(finder, "index", lambda: SimpleNamespace(subjects={finder.stem("reports")}))
    assert reports.from_chat("admin", "show me the reports", False, a) is None and "no report" in reports.from_chat("admin", "show me my reports", False, a)
    monkeypatch.setattr(finder, "index", lambda: SimpleNamespace(subjects=set()))
    assert "no report" in reports.from_chat("admin", "show me the reports", False, a)
