"""(0.19.1) What a question asks for and the form has no word for, worked out by the program (light.derived): so many per name on average, a rate at its peak, the records older than so long,
what is left of a capacity, the first record of the day and whose it is. Before, the nearest figure was given, with "was not calculated" at best."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, _then
from tests.test_light_mode import Talk, _ask, light  # noqa: F401
from tests.test_ops_0190 import pool  # noqa: F401

RUNS = dict(source="S1", calculate="count", name="failed runs", only=FAILED)


@pytest.mark.parametrize("q", ["average number of failed runs per robot yesterday", "failed runs per robot yesterday, on average", "how many failed runs does each robot have on average, yesterday?"])
@pytest.mark.parametrize("by", ["ROBOT", ""])
def test_so_many_per_name_on_average_is_one_number(data, monkeypatch, q, by):  # noqa: F811
    text, trace, a = _ask(monkeypatch, q, Talk(form(**RUNS, by=by)))
    assert "**50**" in text.split("\n")[0] and "not calculated" not in text and "per robot" in text and "**150**" in text and "Robots**: **3**" in text, text
    text, _t, a = _then(monkeypatch, trace, "and the day before?")
    assert a.calls == 0 and "**48**" in text.split("\n")[0], text


def test_the_names_that_had_none_count_too(data, monkeypatch):  # noqa: F811
    """BATTERY failures of a zone, per robot: over all the robots of that zone, not over those that had some."""
    text, _t, _a = _ask(monkeypatch, "average number of failed runs per robot in SOUTH yesterday", Talk(form(**{**RUNS, "only": [*FAILED, "ZONE=SOUTH"]}, by="ROBOT")))
    assert "**63**" in text and "Robots**: **2**" in text, text


def test_per_robot_by_zone_has_a_line_for_each_zone(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "average number of failed runs per robot by zone yesterday", Talk(form(**RUNS, by="ZONE")))
    assert "**SOUTH**" in text.split("\n")[0] and "| SOUTH | 63 | 126 | 2 |" in text and "| NORTH | 24 | 24 | 1 |" in text, text


@pytest.mark.parametrize("q", ["robots with more failed runs than the average yesterday", "failed runs by robot yesterday compared with the average"])
def test_beside_the_average_is_still_a_list(data, monkeypatch, q):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(**RUNS, by="ROBOT")))
    assert "| robot-3 | 78 |" in text, text


@pytest.mark.parametrize("q, said", [("how many runs per minute at the peak yesterday?", "**30 per minute**"), ("runs per second at the peak yesterday", "**0.5 per second**"), ("how many runs per second yesterday?", "0.00833 per second"),
                                     ("combien de runs par minute au pic hier ?", "**30 par minute**")])
def test_a_rate_at_its_peak(data, monkeypatch, q, said):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="runs")))
    assert said in text and "not calculated" not in text and "n\u2019a pas" not in text, text


def test_a_rate_over_a_week_looks_into_its_busiest_hours(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "failed runs per minute at the peak this week", Talk(form(**RUNS)))
    assert "**12 per minute**" in text, text


@pytest.mark.parametrize("q", ["which hour had the most failed runs yesterday?", "at what time were there the most failed runs yesterday?", "busiest hour for failed runs yesterday", "\u00e0 quelle heure y a-t-il eu le plus de failed runs hier ?"])
def test_the_hour_that_had_the_most(data, monkeypatch, q):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(**RUNS)))
    assert "23/09 23:00" in text.split("\n")[0] and "(12)" in text.split("\n")[0], text


def test_the_day_that_had_the_most(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "which day had the most failed runs this month?", Talk(form(**RUNS)))
    assert "highest **Thu 24/09**" in text.split("\n")[0], text


@pytest.mark.parametrize("q", ["how many failed runs are older than 3 days?", "combien de failed runs vieux de plus de 3 jours ?", "failed runs older than three days"])
def test_records_older_than(data, monkeypatch, q):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(**RUNS)))
    assert "Not limited" not in text and "Pas limit" not in text and "21/09 23:3" in text and "**5" in text.split("\n")[0], text      # (37 days of 144)


@pytest.mark.parametrize("q", ["what was the first failed run today?", "first failed run of the day", "when did the first failed run happen today and on which robot?", "quel est le premier failed run d'aujourd'hui ?"])
def test_the_first_one_of_the_day_and_whose_it_is(data, monkeypatch, q):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(**RUNS)))
    assert "24/09/2026 00:3" in text.split("\n")[0] and ("robot-" if "robot" in q else "error category") in text.split("\n")[0], text


@pytest.mark.parametrize("q, first", [("how many pool bytes are left?", "Left"), ("what is still free in the pool?", "Left"), ("combien reste-t-il dans le pool ?", "Reste")])
def test_what_is_left_of_a_capacity(pool, monkeypatch, q, first):  # noqa: F811
    _used, use = pool
    use(lambda expr, ms: {"": 300.0} if "used" in expr and "max" not in expr else {"": 1000.0})
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="zq_pool_used_bytes", calculate="sum", name="pool bytes used")))
    assert text.startswith(f"**{first}") and "700" in text.split("\n")[0] and "1000" in text.replace(",", "").replace("\u202f", ""), text


def test_close_to_its_limit_is_in_percent(pool, monkeypatch):  # noqa: F811
    _used, use = pool
    conn = use(lambda expr, ms: {"pool=p1": 91.0, "pool=p2": 12.0} if "/" in expr else {"pool=p1": 910.0, "pool=p2": 120.0})
    text, _t, _a = _ask(monkeypatch, "which pool is close to its limit?", Talk(form(source="zq_pool_used_bytes", calculate="average", name="pool bytes used", by="pool")))
    assert "91" in text.split("\n")[0] and "%" in text.split("\n")[0] and any("100 * sum by (pool) (zq_pool_used_bytes) / sum by (pool) (zq_pool_max_bytes)" in x for x in conn.asked), (text, conn.asked)
