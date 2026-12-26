"""(0.19.1) "Was that on robot-3?", "is robot-1 the worst?" after a list: yes or no, its value and its place; the list was just shown."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, _then
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, name, yes", [
    ("was that on POOL_B?", "POOL_B", True), ("is SHOP the worst?", "SHOP", True), ("is it mostly SHOP?", "SHOP", True), ("and was it SHOP?", "SHOP", True), ("c'est surtout SHOP ?", "SHOP", True), ("c'\u00e9tait SHOP ?", "SHOP", True),
    ("SHOP est la pire ?", "SHOP", True), ("is SHOP down?", "SHOP", False), ("is it slow on SHOP?", "SHOP", False), ("and SHOP?", "SHOP", False), ("how many on SHOP?", "SHOP", False), ("is SHOP late?", "SHOP", False)])
def test_the_words_of_it(light, q, name, yes):  # noqa: F811
    from supagent.light import steps

    assert steps.is_it(q, name) is yes


@pytest.mark.parametrize("q, has", [
    ("was that on robot-3?", "**Yes**: robot-3 comes first, with **216**."), ("is robot-1 the worst?", "**No**: robot-1 has 24, number 3 of 3. **robot-3** comes first, with **216**."), ("c'est surtout robot-3 ?", "**Oui** : robot-3 est en t\u00eate, avec **216**.")])
def test_yes_or_no_and_its_place(data, monkeypatch, q, has):  # noqa: F811
    _text, first, _a = _ask(monkeypatch, "failed runs by robot", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="ROBOT")))
    text, _t, a = _then(monkeypatch, first, q)
    assert text.startswith(has) and "| robot" not in text and a.calls == 0, text


def test_a_name_that_is_not_in_the_list(light):  # noqa: F811
    from supagent.light import say
    from supagent.light.reading import Reading

    r = Reading(system="field", board="", board_title="", title="runs")
    r.every = {"a": 3.0, "b": 1.0}
    assert say.place_of("c", [r], False) == "**No**: c is not among the 2 that were read." and say.place_of("a", [], False) == ""
