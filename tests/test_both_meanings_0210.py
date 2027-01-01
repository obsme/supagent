"""Two metrics that say it of one thing are both given; what a server's panels and its ready figures say is said once; a missing right is said as such."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.usefixtures("app")


@pytest.fixture()
def agent(ctx, monkeypatch):
    from supagent.light import finder
    from supagent.light.agent import LightAgent

    ix = finder.Index()
    monkeypatch.setattr("supagent.light.finder.index", lambda *a, **k: ix)
    monkeypatch.setattr("supagent.light.routing.said_in", lambda *a, **k: [])
    return LightAgent("admin")


def cards():
    from supagent.light import asking

    return [asking.Card("S1", "metric", 1, "job_duration_seconds_avg", 1), asking.Card("S2", "metric", 2, "http_request_duration_seconds_avg", 1), asking.Card("S3", "metric", 3, "node_load1", 1)]


def both(agent, places, how=None, chose=(), **plan):
    from supagent.light import several

    p, some = several.Plan(names=["duration"], **plan), cards()
    got = agent._each_meaning("was SHOP slow?", ["duration"], places, [((1, [], {"agg": "avg", "only": [], **(how or {})}), some[0])], some, [], list(chose), p)
    return [m[0] for m, _c in got], p.names


SHOP = {"SHOP": [("label", 1, "application", "job_duration_seconds_avg", "SHOP")]}


def test_both_are_given_of_a_thing_that_is_named(agent, monkeypatch):
    from supagent.light import unclear

    monkeypatch.setattr(unclear, "holds", lambda card, where: True)
    assert both(agent, SHOP) == ([1, 2], ["job duration", "http request duration"])
    assert both(agent, SHOP, {"only": [["application", "=", ["SHOP"]]]})[0] == [1, 2]                 # the thing itself is no condition of its own
    assert both(agent, SHOP, {"only": [["code", "=", ["500"]]]})[0] == [1]                            # another condition: the other metric may not have it
    assert both(agent, {})[0] == [1]                                                                  # nobody is named: which one is asked back
    assert both(agent, SHOP, chose=[("slow", "job_duration_seconds_avg")])[0] == [1]                  # it was chosen before
    assert both(agent, SHOP, asks="why")[0] == [1]


def reading(ident, lines=1, status="ok"):
    from supagent.light.reading import Line, Reading

    r = Reading("grafana", "b", "B", f"r{ident}")
    r.ident, r.status, r.lines = ident, status, [Line("x", 1.0)] * lines
    return r


@pytest.mark.parametrize("panel, kept, cards_left", [
    ((1, "ok"), ["r1", "ready down"], [1]),                    # the panel gives the CPU: not said twice; whether it answers is always said
    ((0, "empty"), ["ready down", "ready cpu"], []),           # the panel is of another Prometheus: no "no data" beside the figures
    ((0, "late"), ["r1", "ready down", "ready cpu"], [1])])    # it was not read: that is said
def test_a_server_is_said_once(agent, monkeypatch, panel, kept, cards_left):
    from supagent.light.reading import Line, Reading

    ready = []
    for key in ("down", "cpu"):
        r = Reading("metric", "", "", f"ready {key}")
        r.lines, r.status = [Line("srv-1", 1.0)], "ok"
        ready.append(r)
    monkeypatch.setattr(agent, "_metrics_of", lambda ids: {1: {"node_cpu_seconds_total"}})
    t = NS(measures=[(9, [], {"resource": "down", "way": 0}), (8, [], {"resource": "cpu", "way": 0})], cards=[1])
    assert [r.title for r in agent._once_each(t, [reading(1, *panel)], ready)] == kept and t.cards == cards_left


def test_a_missing_right_is_no_empty_search(agent, monkeypatch):
    monkeypatch.setattr(agent, "sources", lambda: set())
    monkeypatch.setattr(agent, "_data_wanted", lambda: True)
    agent._theirs = [("Metrics lab", True)]
    said = agent._nothing(["server", "up"], "are the servers up?", [])
    assert "may not query Metrics lab" in said and agent._shut == said
    agent._shut = ""
    assert agent._exists("the queue?", ["queue"], lambda n: True) == said == agent._shut and agent.state != "not_found"


def test_the_conditions_of_every_figure(ctx):
    from supagent.light import api

    def got(*some, where=None):
        return api.limits(NS(target=NS(where=where or {}), readings=[NS(limits=x) for x in some]))

    assert got([["A", "=", ["x"]], ["S", "!=", ["OK"]]]) == {"A": "x", "S": "is not OK"} and got([["N", ">", ["5"]], ["N", "<", ["9"]]]) == {"N": "> 5 and < 9"}
    assert got([["A", "=", ["x"]]], [["A", "=", ["x"]], ["S", "=", ["OK"]]]) == {"A": "x"}              # what only one of them has is in its title
    assert got(None, where={"node": "srv-1"}) == {"node": "srv-1"} and api.limits(NS(target=None, readings=[])) == {}
