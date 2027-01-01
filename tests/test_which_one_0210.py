"""0.21.0: one short name and two machines, a correction of the period alone, what is measured on the servers, and the paths of a source that does not answer."""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import cards_of, data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401
from tests.test_tries_0201 import _gone, _names_read, servers  # noqa: F401

TWO = ("app-7.paris.example:9100", "app-7.london.example:9100")


@pytest.fixture()
def twins(servers, data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    db.session.add(KObject(source_id=data.source, kind="metric", name="node_load1", metric_type="gauge", description="Load of the last minute", stats={"series": 3}))
    db.session.add(KObject(source_id=data.source, kind="label", name="instance", parent="node_load1", stats={"values": [*TWO, "srv-north-3:9100"], "cardinality": 3}))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    yield servers
    _gone(data, "node_load1")
    finder._STATE.update(index=None, checked=0.0)


def test_two_machines_of_one_name_are_asked_which(twins, monkeypatch):
    from supagent.light import finder

    assert finder.index().twins == {"app-7": ["app-7.london.example", "app-7.paris.example"]}
    answer, trace, agent = _ask(monkeypatch, "load of app-7 today", Talk())
    assert agent.state == "unclear" and agent.choices == ["load of app-7.london.example today", "load of app-7.paris.example today"] and "**app-7** is 2 servers here. Which one?" in answer, answer
    _a, _t, agent = _ask(monkeypatch, "2", Talk(), earlier=[Said(trace)])
    names, where = _names_read(agent)
    assert names == ["node_load1"] and "app-7.paris.example" in str(where) and "london" not in str(where), (names, where)


def test_both_machines_are_read_when_both_are_asked(twins, monkeypatch):
    answer, trace, agent = _ask(monkeypatch, "load of app-7, both", Talk())
    assert agent.state != "unclear" and not agent.choices and all(x.split(":")[0] in str([t.get("args") for t in trace]) for x in TWO), (answer, trace)


def test_no_last_week_is_the_same_of_last_week(servers, monkeypatch):  # noqa: F811
    _a, trace, first = _ask(monkeypatch, "cpu usage of the server srv-north-3 today", Talk())
    _a, _t, agent = _ask(monkeypatch, "no, yesterday", Talk(), earlier=[Said(trace)])
    names, where = _names_read(agent)
    assert (names, where) == _names_read(first) and "srv-north-3" in str(where), (names, where)


@pytest.mark.parametrize("q, french", [("what metrics on servers?", False), ("quelles métriques sur les serveurs ?", True)])
def test_what_is_measured_on_the_servers(twins, monkeypatch, q, french):
    answer, _t, agent = _ask(monkeypatch, q, Talk())
    assert ("par serveur" if french else "by server") in answer and ("CPU" in answer) and not agent.readings, answer


def test_nothing_is_measured_on_servers(ctx, monkeypatch):
    from supagent.light import ops, resources

    monkeypatch.setattr(resources, "find", lambda *a, **k: [])
    assert ops.of_servers({1}, False) is None


def test_the_map_that_does_not_answer_is_no_error(ctx, monkeypatch):
    from supagent.light import entities, measures

    def broken(*a, **k):
        raise RuntimeError("away")
    monkeypatch.setattr(entities, "ready_atlas", broken)
    assert measures.servers_of("SHOP", dt.datetime(2026, 3, 2), "admin") == ([], "")


def test_a_column_without_a_dialect_has_standard_quotes():
    from supagent.light.reading import _as_column

    assert _as_column(NS(database=None), 'A "B"') == '"A ""B"""'


def test_the_figure_of_an_application_is_read_on_its_servers(ctx, monkeypatch):
    from supagent.light import agent as A
    from supagent.light import finder, measures, resources

    ix = finder.Index()
    ix.values = {"srv-3": [("label", 1, "instance", "node_cpu_seconds_total", "srv-3:9100")]}
    a = A.LightAgent.__new__(A.LightAgent)
    a.now, a.username, a.french = dt.datetime(2026, 3, 2), "admin", False
    monkeypatch.setattr(a, "sources", lambda: {1}, raising=False)
    monkeypatch.setattr(ix, "places", lambda q, sources=None: {q: ix.values[q]} if q in ix.values else {})
    monkeypatch.setattr(finder, "index", lambda *x, **k: ix)
    monkeypatch.setattr(measures, "servers_of", lambda v, *x: (["srv-9", "srv-3"], "the map"))
    monkeypatch.setattr(resources, "find", lambda keys, where, sources, *x, **k: [(5, "cpu", 0)] if any("srv-3" in str(v) for v in where.values()) else [])
    got = a._on_its_servers((["cpu"], True), {"APPLICATION": "SHOP"}, [], None)
    assert [m[0] for m in got] == [5] and got[0][2]["resource"] == "cpu"
    monkeypatch.setattr(measures, "servers_of", lambda v, *x: ([], ""))
    assert a._on_its_servers((["cpu"], True), {"APPLICATION": "SHOP"}, [], None) == []


@pytest.mark.parametrize("before, said, whole", [("load of the grid tasks today", "tasks", "load of the grid tasks today"), ("failed jobs of the night and of the day", "night jobs", None)])
def test_a_word_put_back_in_its_place(before, said, whole):
    from supagent.light import talk

    got = talk.corrected(f"I mean the {said}", before, False, lambda x: False)
    assert got == whole if whole else isinstance(got, str)


def test_the_neighbours_of_a_server_are_told_once(ctx, monkeypatch):
    """A server written in two ways is one neighbour, and its counts are added up."""
    from superset.extensions import db

    from supagent import security
    from supagent import sources as tools
    from supagent.light import entities as E

    line = lambda name, n: NS(labels={"instance": name}, points=[(0, n)])  # noqa: E731
    conn = NS(client=NS(query=lambda q, at: [line("srv-3", 2), line("srv-3:9100", 3), line("srv-4", 1), line("", 9)]), zone=NS(utc_ms=lambda m: 0), close=lambda: None)
    monkeypatch.setattr(db.session, "get", lambda *a, **k: NS(database_id=1))
    monkeypatch.setattr(security, "can_use_database", lambda d: True)
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: conn)
    via = NS(how="label", source=1, parent="node_load1")
    rows, more, note, where = E._read_pair(via, "application", "instance", "SHOP", dt.datetime(2026, 3, 2))
    assert [(E.bare(n), v) for n, v in rows] == [("srv-3", 5.0), ("srv-4", 1.0)] and where == "metric node_load1" and not more and not note
    assert E._read_pair(via, "instance", "application", "srv-3", dt.datetime(2026, 3, 2))[0] == []
