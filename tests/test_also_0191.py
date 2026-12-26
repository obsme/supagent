"""(0.19.1) Two indices have the records asked: the answer is of one, the same question of the other is the first suggestion under it."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.test_light_mode import light  # noqa: F401


def _card(name, ident, kind="index"):
    return SimpleNamespace(name=name, ident=ident, kind=kind)


@pytest.fixture
def two(light, monkeypatch):  # noqa: F811
    from supagent.light import kpis, several

    who = {1: "JOB_NAME", 2: "APPLICATION", 3: "CUSTOMER"}
    monkeypatch.setattr(several.db.session, "get", lambda _m, i: SimpleNamespace(id=i))
    monkeypatch.setattr(kpis, "who_of", lambda o: who.get(o.id, ""))
    return _card("night-batch", 1), _card("grid-jobs", 2), _card("shop-orders", 3)


@pytest.mark.parametrize("q, used, other", [
    ("how many failed jobs yesterday?", 1, "night-batch"), ("how many failed jobs yesterday?", 0, "grid-jobs"), ("failed jobs in the grid-jobs index", 1, ""), ("how many orders yesterday?", 2, ""),
    ("how many errors yesterday?", 1, "")])
def test_the_other_source_of_the_same_records(two, q, used, other):
    from supagent.light import several

    assert several.also_in(q, two[used], list(two)) == other


def test_no_other_source_of_a_metric(two):
    from supagent.light import several

    assert several.also_in("failed jobs", _card("jobs_total", 4, "metric"), list(two)) == "" and several.also_in("failed jobs", None, list(two)) == ""


@pytest.mark.parametrize("q, french, said", [("how many failed jobs yesterday?", False, "How many failed jobs yesterday in the night-batch index"), ("combien de jobs en \u00e9chec ?", True, "Combien de jobs en \u00e9chec dans l'index night-batch")])
def test_it_is_the_first_suggestion(light, monkeypatch, q, french, said):  # noqa: F811
    from supagent.light import nexts

    monkeypatch.setattr(nexts, "_of_figure", lambda _a, _m: ["why so many?", "jobs by server", "what is it linked to?"])
    agent = SimpleNamespace(target=SimpleNamespace(cards=[], measures=[(1, [], {})], plan=None), readings=[1], _also_in="night-batch", question=q, french=french)
    assert nexts.after(agent)[0] == said and len(nexts.after(agent)) == 3
