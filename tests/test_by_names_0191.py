"""0.19.1: "failed runs in AMER", of a source without a region whose servers are srv-amer-003, srv-emea-041: the names of the servers say it, and the answer says so."""
import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("word, only, said", [
    ("amer", [], [["host", "=", ["srv-amer-1", "SRV_AMER_2:9100"]]]), ("AMER", [], [["host", "=", ["srv-amer-1", "SRV_AMER_2:9100"]]]),
    ("ame", [], None), ("NEW_YORK", [], None), ("7", [], None), ("apac", [], None),
    ("amer", [["host", "=", ["srv-amer-1"]]], []), ("amer", [["host", "=", ["srv-emea-1"]]], None)])
def test_the_names_of_the_servers_say_where_they_are(word, only, said):
    from supagent.light.measures import by_the_servers

    assert by_the_servers(word, ["host"], lambda _n: ["srv-amer-1", "SRV_AMER_2:9100", "srv-emea-1", "camera-1"], only) == said


def test_a_place_that_only_the_servers_say(data, monkeypatch):  # noqa: F811
    from supagent.light import finder, measures

    ix = finder.index()
    monkeypatch.setitem(ix.values, "amer", [("field", next(iter(ix.values.values()))[0][1], "REGION", "other", "amer")])
    monkeypatch.setattr("supagent.light.hosts.is_server", lambda name: str(name).lower() == "robot")
    monkeypatch.setattr(measures, "by_the_servers", lambda word, names, names_of, only: [["ROBOT", "=", [v for v in names_of(names[0]) if v != "robot-3"]]] if word == "amer" and names == ["ROBOT"] else None)
    text, _t, a = _ask(monkeypatch, "failed runs in amer yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert "**72**" in text and "amer" in text.split("\n")[0] and "**amer**: the servers with this word in their name." in text and "for all" not in text and "Not limited" not in text, text


@pytest.mark.parametrize("q", ["which ones are in the north?", "the ones in north", "are they in the north?", "lesquels sont dans north ?", "only those in the north"])
def test_which_ones_are_there_is_of_the_answer_before(data, monkeypatch, q):  # noqa: F811
    _text, trace, _a = _ask(monkeypatch, "failed runs yesterday by robot", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"], by="ROBOT")))
    text, _t, a = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])
    assert a.calls == 0 and "Failed runs (NORTH)" in text and "**robot-1**, **24**" in text, text


@pytest.mark.parametrize("q", ["failed runs in emea yesterday", "failed runs in EMEA yesterday"])
def test_a_region_in_small_letters_is_never_lost(data, monkeypatch, q):  # noqa: F811
    """Seen in every version: "failed runs in emea", of a source without a region, was the total of all of them, with no word of it."""
    from supagent.light import finder

    ix = finder.index()
    monkeypatch.setitem(ix.values, "emea", [("field", next(iter(ix.values.values()))[0][1], "REGION", "other", "EMEA")])
    text, _t, a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert text.startswith("**For all, not only EMEA**: this source has no region.") and a.partly, text


@pytest.mark.parametrize("q", ["except north", "without NORTH", "sans north"])
def test_a_zone_is_taken_out(data, monkeypatch, q):  # noqa: F811
    _text, trace, _a = _ask(monkeypatch, "failed runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    text, _t, a = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])
    assert a.calls == 0 and "**126**" in text and "ZONE is not NORTH" in text, text
