"""(0.20.0) What one person may read decides nothing for the others; and a missing right is said, never hidden behind a page of the team."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import data, form, light  # noqa: F401
from tests.test_book_0190 import FAILED, away
from tests.test_data_first_0200 import near  # noqa: F401
from tests.test_light_mode import Talk, _ask

ALL = dict(source="S1", calculate="count")


@pytest.fixture()
def person(data, monkeypatch):  # noqa: F811
    """person(1, 2): who asks may read the source of the lab and these ones; person(lab=False, ...): not the one of the lab."""
    from supagent.light.agent import LightAgent

    def sees(*others, lab=True):
        monkeypatch.setattr(LightAgent, "sources", lambda self: {*({data.source} if lab else ()), *others})
    return sees


def test_a_figure_chosen_by_who_reads_less_is_not_the_one_of_who_reads_more(person, monkeypatch):
    """Seen: "cpu of srv-3" by a person without Prometheus: hours of CPU, in an index of jobs. From then on it was the CPU of everybody, the administrator too."""
    from supagent.light import known

    q = "how many failed runs yesterday?"
    person()
    _t, _s, agent = _ask(monkeypatch, q, Talk(form(**FAILED)))
    assert agent.calls == 1 and len(known.figures()) == 1
    _t, _s, agent = _ask(monkeypatch, "failed runs per robot today", away())
    assert agent.calls == 0                                    # (who may read the same: at once, the same figure)
    person(901)
    llm = Talk(form(**FAILED))
    _t, _s, agent = _ask(monkeypatch, q, llm)
    assert agent.calls == 1 and "Asked before" not in llm.asked[0][0][-1]["content"]      # (who may read more: chosen again, and not told of the other choice)
    _t, _s, agent = _ask(monkeypatch, q, away())
    assert agent.calls == 0 and len(known.figures()) == 1      # (kept for them; Teach shows the figure once)


def test_what_was_chosen_among_more_sources_is_good_for_who_reads_less(person, monkeypatch):
    person(901, 902)
    _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    for others in ((901,), ()):
        person(*others)
        text, _s, agent = _ask(monkeypatch, "how many failed runs yesterday?", away())
        assert agent.calls == 0 and "parcel-runs" in text
    person(901, lab=False)                                     # (the source itself is not theirs)
    text, _s, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk())
    assert "parcel-runs" not in text


def test_a_whole_question_is_kept_the_same_way(ctx):  # noqa: F811
    from superset.extensions import db

    from supagent.light import known
    from supagent.models import KObject, Known, Source

    src = Source(database_id=990, database_name="rights lab", backend="osagg")
    db.session.add(src)
    db.session.flush()
    o = KObject(source_id=src.id, kind="index", name="rights-runs")
    db.session.add(o)
    db.session.commit()
    mine, more = {src.id}, {src.id, 901}
    known.keep("lost run", "lost runs?", [(o.id, [], {"agg": "count"})], seen=mine)
    assert known.recall("lost run", mine)["measures"] and known.recall("lost run", more) is None and known.recall("lost run", {901}) is None and known.recall("lost run", set()) is None
    known.keep("lost run", "lost runs?", [(o.id, ["ZONE"], {"agg": "count"})], seen=more)
    assert known.recall("lost run", more)["measures"][0][1] == ["ZONE"] == known.recall("lost run", mine)["measures"][0][1]      # (one answer for both, when both may read it: the one of who saw the most)
    assert db.session.query(Known).count() == 2
    assert known.forget([{"args": {"known": "lost run"}}]) == 2 and known.recall("lost run", mine) is None      # (not right: chosen again, for all of them)
    known.keep("lost run", "lost runs?", [(o.id, [], {"agg": "count"})])
    assert known.recall("lost run", mine) is None              # (who chose is not known: for nobody)


def test_who_asks_is_always_said_to_the_book(ctx):  # noqa: F811
    """A question that is matched without saying who asks finds what the team taught, never what one person's rights chose."""
    from supagent.light import known, routing

    one = routing.Chosen(["order"], "index:orders", "count")
    kept, real = [], known.figures
    try:
        known.figures = lambda sources=None: kept.append(sources) or [one]
        assert routing.match("orders yesterday", ["order"]) is None and routing.said_in("orders yesterday") == [] and kept == []
        assert routing.match("orders yesterday", ["order"], {1})[0] is one and routing.said_in("orders yesterday", {1}) == [one] and kept == [{1}, {1}]
    finally:
        known.figures = real


@pytest.mark.their_databases
@pytest.mark.parametrize("q", ["failed runs of robot-3 yesterday", "duration of robot-3 today", "number of failed runs yesterday"])
def test_a_missing_right_is_said_and_no_page_hides_it(near, monkeypatch, q):  # noqa: F811
    """Seen: "cpu of srv-3 today" by a person who may query nothing: "No metric data is available. The team documents confirm it is a server"."""
    from supagent.knowledge import curated
    from supagent.light import agent as A, pages

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: set())
    monkeypatch.setattr(curated, "databases_here", lambda: [("asking lab", True)])
    monkeypatch.setattr(pages, "find", lambda *_a, **_k: [NS(text="robot-3 sorts the parcels of the north", title="Robots", path="")])
    monkeypatch.setattr(pages, "sources", lambda _found: "Robots")
    answer, _t, agent = _ask(monkeypatch, q, Talk("No metric data is available for robot-3."))
    assert "You may not query asking lab" in answer and "database access on" in answer and "No metric data" not in answer and "Robots" not in answer, answer
    assert agent.state == "not_allowed"


@pytest.mark.their_databases
def test_what_the_pages_answer_is_still_answered_with_the_reason_after_it(near, monkeypatch):  # noqa: F811
    from supagent.knowledge import curated
    from supagent.light import agent as A, pages

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: set())
    monkeypatch.setattr(curated, "databases_here", lambda: [("asking lab", True)])
    monkeypatch.setattr(pages, "find", lambda *_a, **_k: [NS(text="Night desk: extension 12", title="Contacts", path="")])
    monkeypatch.setattr(pages, "sources", lambda _found: "Contacts")
    answer, _t, _a = _ask(monkeypatch, "whom do I telephone about the lighthouse?", Talk("Telephone the night desk."))
    assert 0 <= answer.lower().find("night desk") < answer.find("You may not query asking lab"), answer
