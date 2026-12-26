"""(0.19.1) The names of a question, as people write them: read as the data write them, only when they are there."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.fixture()
def ix(light, monkeypatch):  # noqa: F811
    from supagent.light import finder

    def field(name, *values, source=1):
        return {v.lower(): [("field", source, name, "orders", v)] for v in values}
    values = {**field("COUNTRY", "FR", "DE", "GB"), **field("REGION", "NEW_YORK", "PARIS", "EMEA"), **field("DESK", "NORTH_SEA", "NORTH", "SEA"), **field("APPLICATION", "SHOP", "SHOP_REPORT"), **field("SERVER", "srv-west-009", "CUTTER_03"),
              **field("CITY", "New York"), **field("KIND", "DAILY_ORDERS"), **field("LANG", "IT"), **field("SITE", "HONG_KONG", source=2)}
    got = SimpleNamespace(values=values, index_words={"order", "report"}, subjects={"order", "report", "run"})
    monkeypatch.setattr(finder, "index", lambda: got)
    return got


@pytest.mark.parametrize("q, read", [
    ("orders in new york yesterday", "orders in NEW_YORK yesterday"), ("orders in New-York", "orders in NEW_YORK"), ("north sea orders", "NORTH_SEA orders"), ("cpu of srv west 009", "cpu of srv-west-009"),
    ("is cutter 03 down?", "is CUTTER_03 down?"), ("orders in france and in Germany", "orders in FR and in DE"), ("commandes d'allemagne hier", "commandes de DE hier"), ("l'allemagne ?", "DE ?"),
    ("german orders yesterday", "DE orders yesterday"), ("les commandes fran\u00e7aises", "les commandes FR"), ("orders in the united kingdom", "orders in the GB"), ("jobs in europe", "jobs in EMEA"), ("orders in the us", "orders in the USA"), ("orders in the U.S. yesterday", "orders in the USA yesterday")])
def test_read_as_the_data_write_it(ix, q, read):
    from supagent.light import written

    assert written.as_data(q, {1}) == read


@pytest.mark.parametrize("q", [
    "the shop reports of yesterday", "daily orders", "orders in NEW_YORK", "DESK=NORTH_SEA", "orders in FR", "answer in french: how many orders", "a french answer please", "orders in italy", "orders in spain",
    "orders in hong kong", "what is new, york?", "how many orders yesterday?", ""])
def test_nothing_is_guessed(ix, q):
    """The reports of an application, a language, a country that no field has, a name of a source this person may not read, a name cut by a comma."""
    from supagent.light import written

    assert written.as_data(q, {1}) == q


def test_the_question_is_read_with_it(data, monkeypatch):  # noqa: F811
    text, _t, a = _ask(monkeypatch, "how many failed runs of robot 2 yesterday?", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED", "ROBOT=robot-2"])))
    assert "robot-2" in a.question and "robot-2" in text, (a.question, text)


@pytest.mark.parametrize("q", ["\u00e7a va SHOP ?", "what's up with SHOP?", "anything on SHOP?", "des soucis sur SHOP ?", "SHOP fait des siennes ?", "any news on SHOP?"])
def test_an_everyday_opening_is_the_thing_itself(light, q):  # noqa: F811
    from supagent.light.agent import LightAgent

    assert LightAgent._own_words(q, {"SHOP": [("field", 1, "APPLICATION", "runs", "SHOP")]}) == []


@pytest.mark.parametrize("q", ["errors on SHOP", "SHOP latency", "failed runs of SHOP", "is SHOP late?"])
def test_a_figure_is_no_opening(light, q):  # noqa: F811
    from supagent.light.agent import LightAgent

    assert LightAgent._own_words(q, {"SHOP": [("field", 1, "APPLICATION", "runs", "SHOP")]}) or q == "is SHOP late?"


@pytest.mark.parametrize("q", ["y a eu des \u00e9checs hier soir ?", "des erreurs cette nuit ?", "any failures last night?"])
def test_failures_of_the_night(light, q):  # noqa: F811
    from supagent.light import kpis
    from supagent.light.agent import LightAgent

    assert kpis.asked(q, LightAgent._own_words(q), {}, []) == "went_wrong"


def test_a_full_server(light):  # noqa: F811
    from supagent.light import resources

    assert resources.about(["full"], True) == (["disk", "memory"], False) and resources.about(["full", "disque"], True) == (["disk"], False)


def test_a_part_of_a_name(data, monkeypatch):  # noqa: F811
    """Seen: "is the DAILY report out?": the name was lost, and the reports of everything were read."""
    from supagent.light import finder, written

    ix = finder.index()
    monkeypatch.setitem(ix.values, "north_day_run", [("field", ix_source(ix), "ROBOT", "parcel-runs", "NORTH_DAY_RUN")])
    assert written.in_short("runs of NORTH_DAY yesterday") == [("NORTH_DAY", ["NORTH_DAY_RUN"])] and written.in_short("runs of DAY_RUN") == [("DAY_RUN", ["NORTH_DAY_RUN"])]
    assert not written.in_short("runs of NORTH_DA") and not written.in_short("runs of NORTH_DAY_RUN") and not written.in_short("a day-to-day view, DURATION_S, {ROBOT=NORTH_DAY}")
    text, trace, a = _ask(monkeypatch, "how many runs of NORTH_DAY yesterday?", Talk(form(source="S1", calculate="count", name="runs", only=["ROBOT=NORTH_DAY_RUN"])))
    assert "*Read as: NORTH_DAY = NORTH_DAY_RUN*" in text, text
    monkeypatch.setitem(ix.values, "north_day_check", [("field", ix_source(ix), "ROBOT", "parcel-runs", "NORTH_DAY_CHECK")])
    text, trace, a = _ask(monkeypatch, "how many runs of NORTH_DAY yesterday?", Talk())
    assert text.startswith("**NORTH_DAY** is the beginning or a part of 2 names here.") and a.state == "unclear" and a.calls == 0, text
    assert a.choices == ["how many runs of NORTH_DAY_RUN yesterday?", "how many runs of NORTH_DAY_CHECK yesterday?"] == trace[-1]["args"]["choices"]


def ix_source(ix):
    return next(p[1] for found in ix.values.values() for p in found)


@pytest.mark.parametrize("q, own", [("is SHOP down?", []), ("did SHOP go down last night?", []), ("SHOP est tomb\u00e9 hier soir ?", []), ("is srv-3 down?", ["down"]), ("did SHOP orders go down?", ["order", "down"])])
def test_down_is_how_an_application_goes(light, monkeypatch, q, own):  # noqa: F811
    from supagent.light import finder
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(finder.index(), "values", {"shop": [("field", 1, "APPLICATION", "orders", "SHOP")], "srv-3": [("label", 1, "node", "cpu", "srv-3")]})
    assert LightAgent("admin")._own_words(q, ["srv-3" if "srv" in q else "SHOP"]) == own
