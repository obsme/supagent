"""(0.19.1) A short question that names a state only, after an answer: "and the failed ones?" is of the same records, and needs no LLM."""
from __future__ import annotations

import pytest

from supagent.light import steps
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, Said
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, said", [
    ("the late ones", ("late", "")), ("and the failed ones?", ("failed", "")), ("how many failed?", ("failed", "many")), ("how many of them failed?", ("failed", "among")), ("which ones were late?", ("late", "which")),
    ("what about the pending ones?", ("pending", "")), ("et ceux en retard ?", ("retard", "")), ("and yesterday the failed ones", ("failed", "")), ("why did they fail?", ("", "")), ("late?", ("", "")),
    ("how many failed jobs by region yesterday?", ("", ""))])
def test_a_state_and_nothing_else(q, said):
    assert steps.in_state(q) == said


@pytest.fixture()
def failed(data, monkeypatch):  # noqa: F811
    _text, trace, _a = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="robot")))
    return lambda q: _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])


@pytest.mark.parametrize("q, has", [
    ("and the successful ones?", "| robot-1 | 216 | 216 |"), ("which ones were successful?", "| robot-1 | 216 | 216 |"), ("how many failed?", "Failed parcel-runs, yesterday: **150**, usually 144"),
    ("et ceux en \u00e9chec ?", "| robot-3 | 78 | 72 |"), ("how many were successful?", "- **Success parcel-runs**: **570**, usually 576\n- **parcel-runs**: **720**, usually 720")])
def test_the_same_records_in_this_state(failed, q, has):
    text, _t, a = failed(q)
    assert has in text and a.calls == 0 and "yesterday" in text + "yesterday" and "24/09 00:00" in text, text


def test_after_how_the_subject_goes(data, monkeypatch):  # noqa: F811
    _text, trace, _a = _ask(monkeypatch, "anything weird with the parcel runs yesterday?", Talk())
    for q, has in (("and the failed ones?", "Failed parcel-runs, yesterday: **150**"), ("which ones failed?", "| robot-3 | 78 | 72 |"), ("and today?", "**Unusual** in parcel-runs, today"), ("and in SOUTH?", "**SOUTH: nothing unusual** in parcel-runs, yesterday."),
                   ("why?", "**150** parcel-runs: FAILED, yesterday")):
        text, _t, a = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])
        assert has in text and a.calls == 0, (q, text)
