"""What a small LLM adds by itself: a server that nobody named, an index that does not have the thing asked. Neither may reach a query."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.usefixtures("app")


@pytest.fixture()
def world(ctx, monkeypatch):
    from supagent.light import agent, asking, finder

    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    ix = finder.Index()
    a = agent.LightAgent.__new__(agent.LightAgent)
    a._history, a.last, a._of_whole = [], None, ""
    card = asking.Card("S1", "index", 1, "incidents", 1, fields={"SERVER": "word", "STATE": "word"})
    return NS(agent=a, card=card, ix=ix, asking=asking)


def form(*conditions):
    return (1, [], {"agg": "count", "only": [list(c) for c in conditions]})


@pytest.mark.parametrize("q, given, kept", [
    ("incidents open on srv-3?", ["srv-9"], []), ("incidents open on srv-3?", ["srv-3"], ["srv-3"]), ("incidents open on SRV-3.corp.example?", ["srv-3"], ["srv-3"]),
    ("incidents open on srv-3 and srv-9?", ["srv-3", "srv-9"], ["srv-3", "srv-9"]), ("incidents open on srv-3?", ["srv-3", "srv-9"], ["srv-3"]), ("incidents of the lyon servers", ["srv-lyon-1"], ["srv-lyon-1"])])
def test_a_server_that_nobody_named_is_no_condition(world, q, given, kept):
    m = form(("SERVER", "=", list(given)), ("STATE", "=", ["OPEN"]))
    world.agent._not_invented(m, world.card, q, [])
    assert [c[2] for c in m[2]["only"] if c[0] == "SERVER"] == ([kept] if kept else [])
    assert ["STATE", "=", ["OPEN"]] in m[2]["only"]                 # (only servers are looked at)


def test_a_server_of_the_conversation_or_of_the_catalog_is_kept(world):
    world.agent._history = [{"role": "user", "content": "how is srv-9?"}]
    m = form(("SERVER", "=", ["srv-9"]))
    world.agent._not_invented(m, world.card, "and its incidents?", [])
    assert m[2]["only"] == [["SERVER", "=", ["srv-9"]]]
    world.agent._history = []
    world.agent._not_invented(m, world.card, "incidents of the main server", ["- Main server: SERVER = srv-9"])
    assert m[2]["only"] == [["SERVER", "=", ["srv-9"]]]
    world.agent._not_invented(m, None, "incidents", [])             # a ready figure has no card
    assert m[2]["only"]
    world.agent._not_invented(m, world.card, "incidents", [])
    assert m[2]["only"] == []


def test_the_index_that_has_the_thing_is_asked(world, monkeypatch):
    from supagent.light import unclear

    without, having = world.card, world.asking.Card("S2", "index", 2, "runs", 1, fields={"APPLICATION": "word"})
    monkeypatch.setattr(unclear, "holds", lambda c, where: c is having)
    places = {"SHOP": [("field", 1, "APPLICATION", "runs", "SHOP")]}
    got = ([(form(), without)], NS(names=["jobs"]))
    assert world.agent._that_hold(got, [without, having], places) == [having]
    assert world.agent._that_hold(([(form(), having)], NS()), [without, having], places) == []      # it has it: the choice stands
    assert world.agent._that_hold(got, [without], places) == [] == world.agent._that_hold(got, [without, having], {}) == world.agent._that_hold(None, [having], places)


def test_the_sources_that_have_the_thing_are_proposed(ctx, monkeypatch):
    """"The failed jobs of BAKERY": the index named jobs has no BAKERY, the runs have."""
    from superset.extensions import db

    from supagent.light import agent, asking, finder, unclear
    from supagent.models import KObject, Source

    source = Source(database_id=991, database_name="made up", backend="osagg")
    db.session.add(source)
    db.session.commit()

    def index(name, **fields):
        return [KObject(source_id=source.id, kind="index", name=name, stats={"docs": 100, "time_field": "AT"}), KObject(source_id=source.id, kind="field", parent=name, name="AT", data_type="date", stats={})] + [
            KObject(source_id=source.id, kind="field", parent=name, name=n, data_type="keyword", stats={"values": v, "cardinality": len(v)}) for n, v in fields.items()]
    made = index("grid-jobs", APPLICATION=["FLORIST", "GROCER"], STATUS=["FAILED", "DONE"]) + index("tickets-x", APPLICATION=["BAKERY", "FLORIST"]) + index("runs-x", APPLICATION=["BAKERY", "GROCER"], JOB_NAME=["LOAD"], STATUS=["FAILED", "DONE"])
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    try:
        ix, sources = finder.index(), {source.id}
        a = agent.LightAgent.__new__(agent.LightAgent)
        monkeypatch.setattr(agent.LightAgent, "sources", lambda self: sources)
        for q, words, names in (("failed jobs of BAKERY", ["job"], ["runs-x"]), ("failed jobs of GROCER", ["job"], ["grid-jobs"])):
            where = ix.places(q, sources)
            cards = asking.cards(q, words, sources, lambda d: True, most=1, also=["grid-jobs"])
            assert [c.name for c in a._with_those_that_hold(cards, q, words, where, lambda d: True)] == names
        where = ix.places("weather of BAKERY", sources)
        assert unclear.that_have(["weather"], where, sources) == [] == unclear.that_have([], where, sources) == unclear.that_have(["job"], {}, sources)
        assert a._with_those_that_hold(cards, "weather of BAKERY", ["weather"], where, lambda d: True) == cards
        assert a._with_those_that_hold(cards, "jobs of BAKERY", ["job"], where, lambda d: True)[0].key == "S1"
    finally:
        for o in [*made, source]:
            db.session.delete(o)
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_half_of_a_name_is_no_condition(world, monkeypatch):
    """"SHOP_LOAD FAILED": the job, and no APPLICATION = SHOP beside it."""
    from supagent.light import proof

    card = world.asking.Card("S1", "index", 1, "runs", 1, fields={"JOB_NAME": "word", "APPLICATION": "word", "STATUS": "word"}, values={"JOB_NAME": ["SHOP_LOAD"], "APPLICATION": ["SHOP", "GROCER"], "STATUS": ["FAILED", "DONE"]})
    m = form(("JOB_NAME", "=", ["SHOP_LOAD"]), ("STATUS", "=", ["FAILED"]))
    assert [c[0] for c in proof.settled("SHOP_LOAD FAILED", m, card, "SHOP_LOAD FAILED today", [])[2]["only"]] == ["JOB_NAME", "STATUS"]
    m = form(("STATUS", "=", ["FAILED"]))
    assert ["APPLICATION", "=", ["SHOP"]] in proof.settled("SHOP failed", m, card, "failed runs of SHOP", [])[2]["only"]


@pytest.mark.parametrize("held, has", [(["srv-3:9100", "srv-4:9100"], True), (["SRV-3.CORP.EXAMPLE:9100"], True), (["srv-4:9100"], False), ([], True)])
def test_a_metric_that_has_the_server_under_another_writing(world, monkeypatch, held, has):
    """The tasks of srv-3: a metric with instance = srv-3:9100 has it, and no other source takes its place."""
    from supagent.light import unclear

    card = world.asking.Card("S1", "metric", 1, "grid_host_tasks", 7, fields={"instance": "word"}, values={"instance": held}, whole={"instance": True})
    assert unclear.holds(card, {"srv-3.corp.example": [("label", 7, "instance", "node_load1", "srv-3.corp.example")]}) is has
