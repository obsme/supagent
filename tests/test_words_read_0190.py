"""(0.19.0) Every word of the question is read, or said: what the replay of 176 known questions found."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401
from tests.test_several_0180 import FAILED, LONG, cards, fill, one, told
from tests.test_tools_api_0170 import routes  # noqa: F401


def test_a_word_that_names_a_number_field_is_read_or_the_llm_is_told(data):  # noqa: F811
    """Seen: "average order amount per customer" answered by the number of orders per customer."""
    runs, robots = one("total runs"), one("robots", calculate="distinct", field="ROBOT")
    llm = Talk(told(runs, robots, compute=[{"name": "average duration per robot", "formula": "A / B"}]), told(LONG, by="ROBOT"))
    measures, plan, _lost = fill(data, llm, "average run duration per robot over the last 30 days")
    assert [m[2]["agg"] for m, _c in measures] == ["avg"] and plan.by == "ROBOT"
    said = llm.asked[1][0][-1]["content"]
    assert "duration" in said and "DURATION_S" in said


def test_what_is_read_already_is_not_asked_again(data):  # noqa: F811
    for q, form in (("average duration of the failed runs per robot", told(one("average duration", calculate="average", field="DURATION_S", only=["STATUS=FAILED"]), by="ROBOT")),
                    ("how many failed runs per robot", told(FAILED, by="ROBOT")), ("failed runs per robot", told(FAILED, by="ROBOT")), ("failed runs and average duration per robot", told(FAILED, LONG, by="ROBOT"))):
        llm = Talk(form)
        fill(data, llm, q)
        assert len(llm.asked) == 1, q


def test_a_number_is_asked_for_only_when_the_question_calculates(data):  # noqa: F811
    """ "Late deliveries by carrier" is how many, though DELIVERY_DAYS is a number; "the average delivery..." is that number."""
    from supagent.light import proof

    card = next(c for c in cards(data) if c.kind == "index")
    card.fields = {**card.fields, "PICKING_WEIGHT": "number"}
    count = [((card.ident, [], {"agg": "count", "only": [], "part": []}), card)]
    assert proof.unread("late pickings per robot", count) == "" and "PICKING_WEIGHT" in proof.unread("average picking per robot", count)


def test_one_name_is_one_figure_in_one_source_too(data):  # noqa: F811
    """Seen: "errors by category for STOCK" with a second column "errors" of all the applications."""
    named = one("failed runs", only=["STATUS=FAILED", "ROBOT=robot-1"])
    for some in ((named, FAILED), (FAILED, named)):
        measures, plan, _lost = fill(data, Talk(told(*some, by="STATUS")), "failed runs of robot-1 by status")
        assert len(measures) == 1 and plan.names == ["failed runs"] and ["ROBOT", "=", ["robot-1"]] in measures[0][0][2]["only"]


@pytest.mark.parametrize("name, said", [("S1 errors", "errors"), ("errors (S2)", "errors"), ("failed jobs this week", "failed jobs"), ("Pending tasks now", "Pending tasks"), ("jobs en \u00e9chec hier", "jobs en \u00e9chec"),
                                        ("orders of the last 7 days", "orders"), ("S1", "S1"), ("today", "today"), ("day-ahead trades", "day-ahead trades"), ("S10 tickets", "S10 tickets"), ("weekly orders", "weekly orders"),
                                        ("avg duration", "average duration"), ("this week avg basket", "average basket"), ("nb of jobs", "number of jobs"), ("nb jobs", "number of jobs"), ("today's orders", "orders"),
                                        ("last week", "last week"), ("todays orders", "todays orders")])
def test_the_name_of_a_figure_is_a_name(name, said):
    from supagent.light import several

    assert several._clean(name, ["S1", "S2", "R1"]) == said


def test_the_marks_of_the_sources_never_reach_the_answer(data):  # noqa: F811
    """Seen: "S1 errors 114, S2 errors 864"."""
    a = one("S1 failed runs yesterday", only=["STATUS=FAILED", "ROBOT=robot-1"])
    measures, plan, _lost = fill(data, Talk(told(a, one("S2 failed runs yesterday", only=["STATUS=FAILED"]), by="STATUS")), "failed runs of robot-1 by status")
    assert len(measures) == 1 and plan.names == ["failed runs"]


def test_two_figures_never_share_a_name(data):  # noqa: F811
    a, b = one("failed runs", only=["STATUS=FAILED", "ROBOT=robot-1"]), one("failed runs", only=["STATUS=FAILED", "ROBOT=robot-2"])
    measures, plan, _lost = fill(data, Talk(told(a, b)), "failed runs of robot-1 and of robot-2")
    assert len(measures) == 2 and plan.names == ["failed runs (robot-1)", "failed runs (robot-2)"]


@pytest.mark.parametrize("name, value, said", [("batch jobs fail", "FAILED", "failed batch jobs"), ("pricing errors", "ERROR", "pricing errors"), ("render timeouts", "TIMEOUT", "render timeouts"), ("Paid orders were", "PAID", "Paid orders")])
def test_a_noun_stays_where_the_question_has_it(name, value, said):
    from supagent.light import several

    assert several.as_noun(name, {"only": [["STATUS", "=", [value]]]}) == said


def test_a_ranking_by_another_field_says_it_first(data):  # noqa: F811
    from supagent.light import several

    _m, plan, _l = fill(data, Talk(told(one("runs"), by="STATUS")), "top 5 users by number of runs yesterday")
    assert [k for k, _kw in plan.notes] == ["no name"] and plan.notes[0][1]["things"] == "users"
    assert several.first_said(plan.notes) == ["no name"] and several.first_said([("nearest", {})]) == []
    _m, plan, _l = fill(data, Talk(told(one("runs"), by="ROBOT")), "top 5 robots by number of runs yesterday")
    assert not plan.notes


def test_the_second_one_who_asks_reads_the_same_first_line(data, monkeypatch):  # noqa: F811
    """What is kept of a question kept its form alone: asked again, nothing said any more that no field names the users."""
    from superset import db

    from supagent.models import Known

    q = "top 5 users by number of runs yesterday"
    llm = Talk(told(one("runs"), by="STATUS"), "never asked")
    texts = [_ask(monkeypatch, q, llm) for _n in range(2)]
    assert len(llm.asked) == 1 and any("user" in r.words for r in db.session.query(Known))
    for text, _t, agent in texts:
        assert "no field that names the users" in text.split("\n")[0] and agent.partly and any("names the users" in x for x in agent.notes), text


def test_a_count_with_a_limit_has_the_name_of_the_question(data):  # noqa: F811
    """Seen: "Documents in ... where STATUS = LATE and LATE_MINUTES > 10", in a column "Value"."""
    from supagent.light import proof

    card = next(c for c in cards(data) if c.kind == "index")
    how = {"agg": "count", "only": [["STATUS", "=", ["FAILED"]], ["DURATION_S", ">", ["600"]]], "part": []}
    assert proof.plain((card.ident, [], how), card, False) == "FAILED records (DURATION_S > 600)"


def test_so_much_per_record_is_the_average_of_the_records(data):  # noqa: F811
    """Seen: "revenue this month", then "how much is that per order?": 956 lines, each an order and its amount."""
    q, by = "how much time is that per run id?", "RUN_ID"
    for some in ([one("time", calculate="sum", field="DURATION_S")], [one("time", calculate="sum", field="DURATION_S"), one("runs")]):
        measures, plan, _lost = fill(data, Talk(told(*some, by=by)), q)
        assert [m[2]["agg"] for m, _c in measures] == ["avg"] and not plan.by and not measures[0][0][1] and plan.names == ["time"], (measures, plan)
    measures, plan, _lost = fill(data, Talk(told(one("time", calculate="sum", field="DURATION_S"), by=by)), "which run id took the most time?")
    assert plan.by == by
