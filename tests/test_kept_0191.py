"""(0.19.1) What is kept of a question for the next ones: never a condition that only that question had. The orders of France, asked once, were "the orders" for everybody after it."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


def _kept():
    from superset import db

    from supagent.models import Known

    return {k.words: k.chosen for k in db.session.query(Known)}


@pytest.mark.parametrize("q, name, only, figure", [
    ("how many runs in the northern area yesterday?", "runs", ["ZONE=NORTH"], False),                 # (a place, said in other words)
    ("north or south runs yesterday?", "north or south runs", ["ZONE=NORTH"], False),                 # (half of what is asked)
    ("how many failed runs yesterday?", "failed runs", FAILED, True)])                                # (how they ended is part of the figure)
def test_a_figure_is_of_no_place(data, monkeypatch, q, name, only, figure):  # noqa: F811
    _ask(monkeypatch, q, Talk(*[form(source="S1", calculate="count", name=name, only=only)] * 3))
    assert any(k.startswith("figure: ") for k in _kept()) is figure, _kept()


def test_the_orders_are_not_those_of_one_country(data, monkeypatch):  # noqa: F811
    _ask(monkeypatch, "how many runs in the northern area yesterday?", Talk(*[form(source="S1", calculate="count", name="runs", only=["ZONE=NORTH"])] * 3))
    text, _t, _a = _ask(monkeypatch, "how many runs yesterday?", Talk(form(source="S1", calculate="count", name="runs")))
    assert "**720**" in text, text


def test_letters_are_no_word(light):  # noqa: F811
    from supagent.light import proof

    assert not proof.taught(["COUNTRY", "=", ["FR"]], ["- An order comes from the shop."]) and proof.taught(["COUNTRY", "=", ["FR"]], ["- A local order has COUNTRY = FR."])
    assert not proof.written("IT", "with the limits") and proof.written("CANCELLED", "a cancelled order is no sale") and not proof.written("web", "website")


def test_a_question_of_every_server_keeps_nothing_of_one(light):  # noqa: F811
    from supagent.light.agent import LightAgent

    named = LightAgent._named_in
    places, key = {"srv-west-9": [("field", 1, "node", "cpu", "srv-west-9")]}, "{node} act strang"
    assert named([[1, [], {"agg": "avg", "only": [["region", "=", ["apac"]]]}]], places, key)            # (its region, that the LLM read in its name)
    assert named([[1, [], {"agg": "avg", "only": [], "called": "load srv-west-9"}]], places, key) and named([[1, [], {"agg": "avg", "only": []}]], places, key, ["load srv-west-9"])
    assert not named([[1, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]]}]], places, key) and not named([[1, [], {"agg": "avg", "only": [["region", "=", ["emea"]]]}]], places, "{node} slow emea")
    assert not named([[1, [], {"agg": "count", "only": [["COUNTRY", "=", ["FR"]]]}]], {}, "# order france")      # (the words are kept with it)


def test_what_was_kept_by_older_rules_is_chosen_again(light):  # noqa: F811
    from superset import db

    from supagent.light import known
    from supagent.models import Known

    for n, stamp in enumerate(("da39a3ee5e6b4b0d3255bfef95601890afd80709", known.meant_by(["order"]))):
        db.session.add(Known(mark=f"k{n}", words=f"figure: order{n}", question="orders", stamp=stamp, chosen={"measures": [], "route": {"ask": "index:orders", "calculate": "count", "only": ["COUNTRY=FR"]}}))
    db.session.commit()
    assert [r.words for r in known.figures()] == [["order1"]]
