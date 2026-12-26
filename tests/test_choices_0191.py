"""(0.19.1) A question back can always be answered by one click: its choices are whole questions, kept with the answer for the page and given by the tools."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, _then
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


def _choices(trace):
    return next((s["args"]["choices"] for s in reversed(trace) if (s.get("args") or {}).get("choices")), [])


@pytest.mark.parametrize("q", ["restart robot-3", "stop robot-3 please"])
def test_what_it_cannot_do_offers_what_it_can(data, monkeypatch, q):  # noqa: F811
    _text, trace, a = _ask(monkeypatch, q, Talk())
    assert a.state == "refused" and (_choices(trace) == a.choices[:4])


def test_words_that_are_of_nothing_offer_what_can_be_asked(data, monkeypatch):  # noqa: F811
    _t, first, _a = _ask(monkeypatch, "failed runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="")))
    _text, trace, a = _then(monkeypatch, first, "the third one")
    assert a.state == "unclear" and _choices(trace) == a.choices[:4]


def test_an_answer_offers_no_choice(data, monkeypatch):  # noqa: F811
    _t, trace, a = _ask(monkeypatch, "failed runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="")))
    assert not a.state and not _choices(trace)


def test_a_question_back_without_a_step_keeps_the_subject(light):  # noqa: F811
    from types import SimpleNamespace

    from supagent.light.agent import LightAgent

    a = LightAgent("admin")
    a.state, a.choices = "refused", ["what is wrong with srv-3?"]
    _answer, trace = a._done("No.")
    assert [s["tool"] for s in trace] == ["ask"] and _choices(trace) == ["what is wrong with srv-3?"]
    b, state = LightAgent("admin"), {"measures": [[1, [], {}]], "question": "cpu of srv-3"}
    b.before([SimpleNamespace(role="assistant", steps=[{"tool": "read_metric", "args": {"state": state}}]), SimpleNamespace(role="assistant", steps=trace)])
    assert b.last == state                                     # ("restart it", refused, then "and its memory?")
