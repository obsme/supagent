"""(0.19.0) What to ask next: whole questions, that can be answered."""

from __future__ import annotations

import pytest

from supagent.light import finder, resources


@pytest.mark.parametrize("french", [False, True])
def test_the_title_of_a_figure_asks_that_figure(app, french):
    """What an answer calls a figure is asked again with the same words, alone or of a server."""
    with app.app_context():
        lost = []
        for key, r in resources.RESOURCES.items():
            if not r.ways:
                continue
            for title in {resources.said(key, french), *([] if key in resources._AS else [r.fr if french else r.title])}:
                got = resources.about(finder.words_of(title), True)
                if got is None or got[0] != [key]:
                    lost.append((key, title, got))
        assert not lost, lost


def test_what_is_beside_a_figure_exists():
    from supagent.light.nexts import BESIDE

    assert all(k in resources.RESOURCES and set(v) <= set(resources.RESOURCES) and k not in v for k, v in BESIDE.items())


# ---- with an answer
from tests.test_answers_0190 import FAILED, asked_by_a_program, form  # noqa: E402
from tests.test_asking_0150 import data, light  # noqa: E402,F401


def test_an_answer_to_a_program_ends_with_its_status_and_what_goes_with_it(data, monkeypatch):  # noqa: F811
    from supagent.light import api

    got = asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", form(name="failed runs", **FAILED))
    assert got["status"] == "answered" and got["next"][0] == "Why so many failed parcel runs yesterday?" and len(got["next"]) <= 3, got
    from supagent.security import acting_as

    with acting_as("admin"):
        text = api.ask("admin", "how many failed parcel runs yesterday?")["text"]
    end = text.split("\n\n")[-1].splitlines()
    assert end[0] == "status: answered" and (len(end) == 1 or end[1].startswith("next: ")) and len(text) <= api.TEXT, text


def test_several_things_match_a_program_is_given_whole_questions(data, monkeypatch):  # noqa: F811
    """Nothing is remembered between two calls: "2" would mean nothing."""
    import types

    from supagent.light import api, nexts
    from supagent.light.agent import LightAgent

    hits = [types.SimpleNamespace(name="Shop", system="grafana", board="1"), types.SimpleNamespace(name="Shop", system="osd", board="2"), types.SimpleNamespace(name="Shop sales", system="osd", board="3")]
    assert nexts.among(hits, False) == ["analyse the dashboard Shop (Grafana)", "analyse the dashboard Shop (Kibana)", "analyse the dashboard Shop sales"]
    monkeypatch.setattr(LightAgent, "_target", lambda self, q: self._which(q, hits))
    got = asked_by_a_program(monkeypatch, "analyse the shop dashboard")
    assert got["status"] == "unclear" and got["choices"][2] == "analyse the dashboard Shop sales" and "next" not in got
    assert "called" not in api.STATUS and "choices" in api.STATUS


def test_no_next_question_never_stops_an_answer(data, monkeypatch):  # noqa: F811
    from supagent.light import nexts

    monkeypatch.setattr(nexts, "_of_figure", lambda *a: 1 / 0)
    got = asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", form(name="failed runs", **FAILED))
    assert got["status"] == "answered" and "next" not in got


@pytest.mark.parametrize("asked, dated, read", [
    ("tickets opened or closed yesterday", True, "tickets opened or closed yesterday"), ("tickets closed or opened today", True, "tickets closed or opened today"), ("avis ouverts ou ferm\u00e9s hier", True, "avis ouverts ou ferm\u00e9s hier"),
    ("tickets opened yesterday", True, "tickets yesterday"), ("how many orders were placed by country today?", True, "how many orders were by country today?"),
    ("open tickets", False, "open tickets"), ("tickets ouverts", False, "tickets ouverts"), ("combien de tickets ouverts hier ?", True, "combien de tickets hier ?"),
    ("commandes pass\u00e9es hier", True, "commandes hier"), ("newly created parcel runs", False, "parcel runs"), ("STATUS = opened", False, "STATUS = opened"), ("opened", False, "opened"),
    ("registered parcels", False, "registered parcels")])      # (REGISTERED is a value of the data: a condition)
def test_what_only_says_that_a_record_came_is_no_condition(data, monkeypatch, asked, dated, read):  # noqa: F811
    monkeypatch.setitem(finder.index().values, "registered", [])
    monkeypatch.setattr(finder.index(), "names", [*finder.index().names, "OPENED_DATE"])
    assert finder.arrived(asked, dated) == read
    monkeypatch.setattr(finder.index(), "names", [*finder.index().names, "OPENED_BY", "ouvert_par", "PLACED_FOR"])
    assert finder.arrived("tickets opened yesterday", True) == "tickets opened yesterday"


def test_so_many_asks_for_the_same_figure(data):  # noqa: F811
    assert finder.words_of("why so many failed parcel runs yesterday?") == finder.words_of("failed parcel runs yesterday") == finder.words_of("pourquoi autant de failed parcel runs hier ?")
