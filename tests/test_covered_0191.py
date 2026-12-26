"""(0.19.1) No word of a figure is lost without a word: a part has the conditions of its whole and one of its own; a word that nothing says is asked once more of the LLM, then said;
the last one is of the dates that are asked, with every name that has the same date."""
from __future__ import annotations

import json

import pytest

from supagent.light import finder, form as F
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED
from tests.test_light_mode import Talk, _ask, light  # noqa: F401

RUN = {"source": "S1", "calculate": "count", "field": "", "only": []}


def share(a, b, name="failure rate"):
    whole = {"asks": "figures", "by": "", "figures": [{**RUN, **a}, {**RUN, **b}], "compute": [{"name": name, "formula": "100 * A / B"}]}
    return {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "ask_figures", "arguments": json.dumps(whole)}}]}


def test_a_part_has_the_conditions_of_its_whole(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "what part of the runs failed yesterday?", Talk(share({"name": "failed runs", "only": FAILED}, {"name": "runs", "only": ["ZONE=SOUTH"]})))
    assert "**126**" in text and "ZONE = SOUTH" in text, text      # (the 150 of all the zones, over the runs of one, was a wrong part)


@pytest.mark.parametrize("q, name", [("what part of the runs was returned yesterday?", "returned runs"), ("quelle part des runs a \u00e9t\u00e9 renvoy\u00e9e hier ?", "runs renvoy\u00e9s")])
def test_a_part_that_is_the_whole_is_no_part(data, monkeypatch, q, name):  # noqa: F811
    f = share({"name": name}, {"name": "runs"})
    llm = Talk(f, f)
    text, _t, a = _ask(monkeypatch, q, llm)
    assert "100%" not in text and "100 %" not in text and a.calls == 2, text
    assert "Not limited to" in text or "nothing here" in text.lower() or "Sans la condition" in text, text
    assert not a.next, a.next                                  # (no other question on a word that nothing says)


def test_a_word_that_nothing_says_is_asked_again_then_said(data, monkeypatch):  # noqa: F811
    f = form(**{**RUN, "name": "returned runs"})
    text, _t, a = _ask(monkeypatch, "how many returned runs yesterday?", Talk(f, f))
    assert a.calls == 2 and "**Not limited to \u201creturned\u201d**" in text and "**720**" in text, text
    text, _t, a = _ask(monkeypatch, "how many cancelled runs yesterday?", Talk(form(**{**RUN, "name": "cancelled runs"}), form(**{**RUN, "name": "cancelled runs", "only": FAILED})))
    assert a.calls == 2 and "**150**" in text, text             # (the second form says it)


def test_a_thing_that_has_another_name_here_is_said(data, monkeypatch):  # noqa: F811
    f = form(**{**RUN, "name": "voyages"})
    text, _t, a = _ask(monkeypatch, "how many voyages yesterday, for the parcels?", Talk(f, f))
    assert "**\u201cvoyages\u201d** was read as **parcel runs**" in text and "**720**" in text, text


@pytest.mark.parametrize("q, name, only", [("how many failed runs yesterday?", "failed runs", FAILED), ("different robots that failed yesterday", "different robots failed", FAILED), ("combien de runs \u00e9chou\u00e9s hier ?", "runs \u00e9chou\u00e9s", FAILED),
                                           ("main cause of the failures yesterday", "main failures", FAILED)])
def test_words_that_are_said_cost_nothing(data, monkeypatch, q, name, only):  # noqa: F811
    text, _t, a = _ask(monkeypatch, q, Talk(form(**{**RUN, "name": name, "only": only})))
    assert a.calls <= 1 and "Not limited" not in text and "read as" not in text, text


def test_the_last_one_is_of_the_dates_asked(data, monkeypatch):  # noqa: F811
    last = form(**{**RUN, "name": "last failure", "only": FAILED}, by="ROBOT", asks="last_time")
    text, _t, _a = _ask(monkeypatch, "which robot failed last yesterday?", Talk(last))
    assert "**3 have the same last date, Wed 23/09/2026 23:32**" in text and "**robot-1**" in text.split("\n")[0] and "| robot-3 | Wed 23/09/2026 23:32 | 78 |" in text, text
    text, _t, _a = _ask(monkeypatch, "which robot failed last?", Talk(last))
    assert "Thu 24/09/2026" in text and "has the most" not in text, text      # (the figure is known from the first question, and still its last time is asked)


@pytest.mark.parametrize("q, asks", [("which job finished last last night", "last_time"), ("which robot failed last?", "last_time"), ("quel job a fini en dernier hier ?", "last_time"), ("the last one to finish yesterday", "last_time"),
                                     ("which jobs failed last night?", ""), ("failed runs last week", ""), ("how many runs ended last month?", "")])
def test_failed_last_is_no_last_night(q, asks):
    assert F.asks_said(q) == asks


def test_everyday_words():
    assert "return" in finder.others(finder.stem("renvoyee")) and finder.canonical(finder.stem("annulees")) == "cancelled"[:len(finder.canonical(finder.stem("annulees")))]
    assert {"limit"} <= finder.others("cap") and "ticket" in finder.others("incident") and "server" in finder.others("box")
