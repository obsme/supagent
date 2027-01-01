"""(0.22.0) Very wide indices: one field for each step of each application. The fields of another application are not of this one, and the fields of a family are a split."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest


@pytest.fixture(autouse=True)
def _loaded(ctx):
    global asking, several, reading      # pylint: disable=global-statement
    from supagent.light import asking, reading, several


def rows(*names, **values):
    return [NS(name=n, stats={"values": values.get(n, [])}) for n in names]


STEPS = [f"{a}_STEPS_o.{s}_o.duration_d" for a in ("ORCHID", "TULIPS") for s in ("load", "price", "send_report")]


def wide(**kw):
    return NS(**{"key": "S1", "kind": "index", "fields": {**{f: "number" for f in STEPS}, "APPLICATION": "word", "ORCHID_STEPS_o.load_o.error_text": "word"}, "full": {}, "of_others": frozenset(STEPS[3:]), **kw})


def figure(field, **kw):
    return {"name": "average duration", "source": "S1", "calculate": "average", "field": field, "only": ["APPLICATION=ORCHID"], **kw}


def test_the_fields_that_bear_another_name():
    some = rows("APPLICATION", "HOST", "STATUS", "DURATION_d", *STEPS, APPLICATION=["ORCHID", "TULIPS", "AB", "12"], HOST=["srv-1", "duration"], STATUS=["OK", "LOAD"])
    others, its = asking._of_others(some, ["orchid"])
    assert others == set(STEPS[3:]) and its == set(STEPS[:3])
    assert asking._of_others(some, ["ORCHID", "TULIPS"]) == (set(), set()) and asking._of_others(some, []) == (set(), set())
    assert asking._of_others(some, ["srv-1"]) == (set(), set()) and asking._of_others(some, ["ok"]) == (set(), set())      # (a server, a state: no owner of a field)


def test_the_fields_of_a_family_are_the_split():
    got, left = several.by_family([figure(STEPS[0])], ["step"], [wide()])
    assert [f["field"] for f in got] == STEPS[:3] and left == 0 and got[2]["name"] == "average duration (send report)" and got[0]["only"] == ["APPLICATION=ORCHID"]
    got, left = several.by_family([figure(STEPS[1]), figure(STEPS[0])], ["etapes"], [wide()])
    assert [f["field"] for f in got] == STEPS[:3]


@pytest.mark.parametrize("figures, split, card", [
    ([figure(STEPS[0])], ["host"], {}), ([figure(STEPS[0])], [], {}), ([figure("DURATION_d")], ["step"], {}), ([figure(STEPS[0], source="S2")], ["step"], {}), ([figure(STEPS[0]), figure(STEPS[1], calculate="maximum")], ["step"], {}),
    ([figure(STEPS[0])], ["step"], {"of_others": frozenset()}), ([figure("ORCHID_STEPS_o.load_o.error_text")], ["step"], {}), (["nothing"], ["step"], {}), ([], ["step"], {}), ([figure(STEPS[0]), figure(STEPS[4])], ["step"], {})])
def test_what_is_no_family(figures, split, card):
    assert several.by_family(figures, split, [wide(**card)]) == (figures, 0)


def test_a_large_family_is_cut_and_said(monkeypatch):
    monkeypatch.setattr(several, "FAMILY", 2)
    got, left = several.by_family([figure(STEPS[0])], ["step"], [wide(full={STEPS[2]: 90, STEPS[0]: 20, STEPS[1]: 5})])
    assert [f["field"] for f in got] == [STEPS[2], STEPS[0]] and left == 1
    assert "3 more" in several.told("more of them", False, n=3, what="step") and "3 autres" in several.told("more of them", True, n=3, what="step")


def test_the_name_of_a_nested_field():
    assert reading.said_by("ORCHID_STEPS_o.load_o.duration_d") == "orchid steps load duration" and reading.said_by("@timestamp") == "@timestamp"
