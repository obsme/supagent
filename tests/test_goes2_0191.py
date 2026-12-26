"""(0.19.1) "Did the runs finish?", "were they on time?", "is it too busy?": answered from the data by the code, with what was asked before kept."""
from __future__ import annotations

import pytest

from supagent.light import resources
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import Said
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, has", [
    ("did the parcel runs finish ok yesterday?", "**Not all of them**, yesterday: **FAILED 150** (usually 144), of the 720 in parcel-runs."), ("did the parcel runs in NORTH complete yesterday?", "**NORTH: not all of them**, yesterday: **FAILED 24**"),
    ("les runs se sont bien pass\u00e9s hier ?", "**Pas tous**, hier : **FAILED 150** (d'habitude 144), sur les 720 de parcel-runs."), ("were the runs on time yesterday?", "**Not all of them**, yesterday"),
    ("were the regulatory runs on time yesterday?", "**Not limited to \u201cregulatory\u201d**"), ("anything wrong with the nightly runs yesterday?", "**Nothing unusual** in parcel-runs, yesterday.")])
def test_did_it_finish(data, monkeypatch, q, has):  # noqa: F811
    text, _t, a = _ask(monkeypatch, q, Talk())
    assert has in text and a.calls == 0, text


def test_split_after_it(data, monkeypatch):  # noqa: F811
    _text, trace, _a = _ask(monkeypatch, "did the runs finish yesterday?", Talk())
    text, _t, a = _ask(monkeypatch, "for which robot?", Talk(), earlier=[Said(trace)])
    assert "| Robot | FAILED | parcel-runs |" in text and "| robot-3 | 78 | 240 |" in text and text.startswith("**robot-3** has the most FAILED: **78**") and a.calls == 0, text


@pytest.mark.parametrize("words, thing, keys", [("busy", True, ["cpu", "memory"]), ("overloaded", True, ["cpu", "memory"]), ("busy", False, None), ("space busy", True, ["disk", "cpu"]), ("disk busy", True, ["disk"]), ("health", True, None)])
def test_too_busy(words, thing, keys):
    from supagent.light import finder

    got = resources.about([finder.stem(w) for w in words.split()], thing)
    assert (got[0] if got else None) == keys


def test_a_question_on_reports_is_no_report_of_supagent(data):  # noqa: F811
    from supagent.light import reports

    assert reports.intent("were regulatory reports on time this week?") is None and reports.intent("production report") == "now" and reports.intent("show me the reports") == "list"


@pytest.mark.parametrize("q, first", [
    ("did we have more runs in NORTH or in SOUTH yesterday?", "**Runs SOUTH** is the higher one: **480**, against 240 for runs NORTH (+100%)."), ("compare the runs of NORTH and SOUTH yesterday", "**Runs SOUTH** is the higher one"),
    ("runs in NORTH and runs in SOUTH yesterday", "- **Runs NORTH**: **240**"), ("were there more runs than usual in NORTH and SOUTH yesterday?", "- **Runs NORTH**: **240**")])
def test_which_one_is_more_comes_first(q, first):
    from supagent.light.several import Column, which_is_more

    some = [Column("runs NORTH", None, True, {"": 240.0}), Column("runs SOUTH", None, True, {"": 480.0})]
    said = which_is_more(some, "", q, False)
    assert (said[0].startswith(first) if first[0] == "*" else said == []), said


@pytest.mark.parametrize("q, has", [("anything weird with the parcel runs on 12/02/2026?", "**No record** in parcel-runs"), ("les runs du 12/02/2026 se sont bien pass\u00e9s ?", "**Aucun enregistrement** dans parcel-runs")])
def test_no_record_is_no_good_news(data, monkeypatch, q, has):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk())
    assert has in text and "24/09/2026 22:32" in text and "nusual" not in text and "inhabituel" not in text, text
