"""(0.18.0) A question that asks for several things: two dates, several figures of several sources, a computation, one line per day.
The dates, the split, the join, the arithmetic and the words are the code's; the played LLM fills in one form."""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import data  # noqa: F401
from tests.test_light_mode import NOW as LIGHT_NOW
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401
from tests.test_tools_api_0170 import routes  # noqa: F401

NOW, DAY = dt.datetime(2026, 9, 24, 23, 30), dt.timedelta(days=1)


# --------------------------------------------------------------------------- two dates
WED, MON = ("23/09 00:00", "24/09 00:00"), ("21/09 00:00", "22/09 00:00")
WEEK, LAST_WEEK = ("21/09 00:00", "24/09 23:30"), ("14/09 00:00", "17/09 23:30")


@pytest.mark.parametrize("q, first, second", [
    ("Compare the failed jobs of yesterday with last Monday", WED, MON),
    ("failed jobs yesterday vs Monday by application", WED, MON),
    ("Compared with last Monday, how many jobs failed yesterday?", WED, MON),
    ("difference between yesterday and last Monday for failed jobs", WED, MON),
    ("Plus d'échecs hier que lundi dernier ?", WED, MON),
    ("Compare les commandes d'hier avec celles du même jour la semaine dernière, par canal", WED, ("16/09 00:00", "17/09 00:00")),
    ("nombre d'erreurs hier et avant-hier, compare", WED, ("22/09 00:00", "23/09 00:00")),
    ("trades per desk yesterday compared to the same day last month", WED, ("26/08 00:00", "27/08 00:00")),
    ("Ratio of failed jobs to all jobs, this week versus last week", WEEK, LAST_WEEK),
    ("Did we have more failed jobs than last week?", WEEK, LAST_WEEK),
    ("Les commandes de cette semaine par rapport à la semaine dernière", WEEK, LAST_WEEK),
    ("orders this month compared to last month by country", ("01/09 00:00", "24/09 23:30"), ("01/08 00:00", "24/08 23:30")),
    ("more orders today than yesterday?", ("24/09 00:00", "24/09 23:30"), ("23/09 00:00", "23/09 23:30")),
    ("errors today vs last week", ("24/09 00:00", "24/09 23:30"), ("17/09 00:00", "17/09 23:30")),
    ("How many jobs failed this morning compared with yesterday?", ("24/09 05:00", "24/09 12:00"), ("23/09 05:00", "23/09 12:00")),
    ("latency last 3 hours vs same time yesterday", ("24/09 20:30", "24/09 23:30"), ("23/09 20:30", "23/09 23:30")),
    ("failed jobs week over week", ("17/09 23:30", "24/09 23:30"), ("10/09 23:30", "17/09 23:30")),
    ("orders on 21 September versus 14 September", MON, ("14/09 00:00", "15/09 00:00")),
    ("compare 15/09 with 22/09 for the trades", ("22/09 00:00", "23/09 00:00"), ("15/09 00:00", "16/09 00:00")),      # the later one is always first
    ("errors of the last 24 hours compared with the previous 24 hours", ("23/09 23:30", "24/09 23:30"), ("22/09 23:30", "23/09 23:30")),
    ("les erreurs des dernières 24 heures comparées à la même période la semaine dernière", ("23/09 23:30", "24/09 23:30"), ("16/09 23:30", "17/09 23:30")),
])
def test_two_dates_are_read_from_the_sentence(q, first, second):
    from supagent.light import several

    d = several.dates(q, NOW, any(w in q for w in ("hier", "semaine")))
    assert tuple(f"{x:%d/%m %H:%M}" for x in (d.window.start, d.window.end)) == first and tuple(f"{x:%d/%m %H:%M}" for x in (d.other.start, d.other.end)) == second and d.even


@pytest.mark.parametrize("q", ["failed jobs of RISK vs PNL yesterday", "Compare the running tasks with the capacity of each pool", "jobs running for more than 3 days", "is it higher than usual?",
                               "And the day before?", "failed jobs the day before yesterday", "orders last week", "", "compare yesterday with yesterday"])
def test_one_date_or_none_compares_nothing(q):
    from supagent.light import several

    assert several.dates(q, NOW) is None


def test_the_names_of_the_periods_and_periods_that_have_not_one_length():
    from supagent.light import several

    d = several.dates("orders this week vs last week", NOW)
    assert (d.window.label, d.other.label, d.cut) == ("this week", "last week until Thursday 23:30", True)
    d = several.dates("commandes de ce mois-ci par rapport au mois dernier", NOW, True)
    assert (d.window.label, d.other.label) == ("ce mois-ci", "le mois dernier jusqu\u2019\u00e0 24/08 23:30")
    d = several.dates("les commandes de cette semaine par rapport au mois dernier", NOW, True)
    assert d.other.label.startswith("le mois dernier")
    d = several.dates("orders of last week compared with last month", NOW)
    assert not d.even and (d.window.label, d.other.label) == ("last week", "last month")
    one = several.dates("and compared with last Monday?", NOW)                      # after an answer about yesterday
    kept = several.against(several.Window(NOW - 2 * DAY, NOW - DAY, "x"), one, NOW, False)
    assert kept.window.label == "x" and kept.even
    moved = several.against(several.Window(NOW - 2 * DAY, NOW - DAY, "x"), several.dates("compared with the same day last week", NOW), NOW, False)
    assert (moved.other.start, moved.other.end) == (NOW - 9 * DAY, NOW - 8 * DAY)


@pytest.mark.parametrize("q, by, hours", [("orders per day over the last week", "day", 168), ("errors by hour", "hour", 24), ("commandes par semaine", "week", 720), ("evolution of the errors", "hour", 24),
                                          ("evolution of the errors", "day", 100), ("errors day by day", "day", 72), ("errors by application", "", 24), ("orders per day", "day", 24)])
def test_one_line_for_each_day(q, by, hours):
    from supagent.light import several

    assert several.by_time(q, several.Window(NOW - dt.timedelta(hours=hours), NOW, "")) == by


def test_seven_days_are_seven_lines():
    from supagent.light import several

    w = several.Window(NOW - 7 * DAY, NOW, "last 7 days")
    assert several.from_the_next(w, "day").start == dt.datetime(2026, 9, 18) and several.from_the_next(w, "hour").start == dt.datetime(2026, 9, 18)
    assert several.from_the_next(several.Window(NOW - DAY, NOW, ""), "day").start == NOW - DAY                          # (a day by day of one day: as it was asked)
    assert several.from_the_next(several.Window(NOW - 30 * DAY, NOW, ""), "week").start == dt.datetime(2026, 8, 31)


# --------------------------------------------------------------------------- several figures
@pytest.mark.parametrize("q, some", [
    ("orders, returns and late shipments by country", ["orders", "returns", "late shipments"]), ("failed and killed jobs per zone", ["failed and killed jobs"]), ("maximum and average duration", ["maximum and average duration"]),
    ("amount of the orders minus the refunds", ["amount of the orders", "refunds"]), ("ratio of failed jobs to all jobs", ["failed jobs", "all jobs"]), ("compare the running tasks with the capacity", ["running tasks", "capacity"]),
    ("jobs with a broken label", ["jobs with a broken label"]), ("les commandes ainsi que les retours", ["commandes", "retours"]), ("failed jobs in the runs index per robot", ["failed jobs in the runs index"])])
def test_the_parts_of_a_question(q, some):
    from supagent.light import finder, several

    ix = NS(said_values={"fail", "kill", "refund", "broken"})
    got = [p for p, _w in several.parts(q, [], ix, lambda t: [w for w in finder.words_of(t) if w not in ("maximum", "average", "the")])]
    assert len(got) >= len(some) - ("ratio" in q) and all(any(s.split()[-1] in g for g in got) for s in some[:len(got)]) and (len(some) > 1 or len(got) == 1)


def test_a_figure_against_its_maximum_asks_for_two():
    from supagent.light import several

    assert several.asked_several("memory used as a percentage of its maximum", None, [("memory used", ["memory"])], "") and several.asked_several("tasks compared with the capacity", None, [], "")
    assert not several.asked_several("failed jobs by application", None, [("failed jobs", ["job"])], "")


# --------------------------------------------------------------------------- the arithmetic
@pytest.mark.parametrize("formula, value", [("A - B", 6.0), ("100 * A / B", 250.0), ("(A + B) / 2", 7.0), ("-A + B", -6.0), ("A / (B - 4)", None), ("A - C", None), ("A * D", None), ("__import__('os')", None), ("A.real", None),
                                            ("A ** B", None), ("A if B else A", None), ("True + A", None), ("A -", None), ("1 + " * 60 + "A", None), ("'A'", None)])
def test_only_arithmetic_is_computed(formula, value):
    from supagent.light import several

    assert several.worth(formula, [10.0, 4.0, None]) == value


@pytest.mark.parametrize("q, names, formula", [("the orders minus the refunds", ("orders", "refunds"), "A - B"), ("ratio of failed jobs to all jobs", ("failed", "all"), "100 * A / B"), ("memory as a percentage of its maximum", ("memory", "maximum"), "100 * A / B"),
                                               ("compare the capacity with the running tasks as a percentage of", ("capacity", "running"), "100 * B / A"), ("orders and returns", ("orders", "returns"), None)])
def test_what_the_words_say_to_compute(q, names, formula):
    from supagent.light import several

    got = several.implied(q, [1, 2], list(names))
    assert [f for _n, f in got] == ([formula] if formula else []) and several.implied(q, [1], ["x"]) == []


@pytest.mark.parametrize("now, then, unit, french, said", [(150, 100, None, False, "+50%"), (101.5, 100, None, True, "+1,5%"), (8.44, 7.88, "percent", False, "+0.56 pts"), (0.5, 0.4, "percentunit", False, "+10 pts"), (5, 0, None, False, "new"), (0, 0, None, False, "no change"),
                                                           (None, 3, None, False, ""), (3, 3.0001, None, True, "stable"), (90, 100, None, False, "-10%")])
def test_a_change_is_said_in_percent_or_in_points(now, then, unit, french, said):
    from supagent.light import several

    assert several.change(now, then, unit, french) == said and several.change(now, then, unit, french, even=False) == ""


# --------------------------------------------------------------------------- the form
def one(name="failed runs", source="S1", calculate="count", field="", only=(), **more):
    return {"name": name, "source": source, "calculate": calculate, "field": field, "only": list(only), **more}


def told(*figures, by="", compute=()):
    return {"content": json.dumps({"figures": list(figures), "by": by, "compute": list(compute)})}


FAILED = one(only=["STATUS=FAILED"])
LONG = one("average duration", calculate="average", field="DURATION_S")


def cards(data, *names):  # noqa: F811
    from supagent.light import asking, finder

    out = []
    for q in names or ("failed runs of the robots", "stops of the conveyors"):
        for c in asking.cards(q, finder.words_of(q), {data.source}, lambda d: True):
            if c.name not in [x.name for x in out]:
                c.key, c.text = f"S{len(out) + 1}", f"S{len(out) + 1}{c.text[2:]}"
                out.append(c)
    return out


def fill(data, llm, q="failed runs and average duration per robot", known=(), defined=()):  # noqa: F811
    from supagent.light import several

    return several.fill(llm, q, cards(data), list(known), list(defined), "yesterday", [])


def test_the_form_becomes_what_is_read(data):  # noqa: F811
    llm = Talk(told(FAILED, LONG, by="ROBOT"))
    measures, plan, lost = fill(data, llm)
    assert [m for m, _c in measures] == [(data.index.id, ["ROBOT"], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": []}), (data.fields["DURATION_S"].id, ["ROBOT"], {"agg": "avg", "only": [], "part": []})]
    assert plan.names == ["failed runs", "average duration"] and plan.by == "ROBOT" and not plan.formulas and lost == []
    text = llm.asked[0][0][1]["content"]
    assert "S1: index parcel-runs" in text and "S2: metric conveyor_stops_total" in text and "ITS DATES (read by the program): yesterday" in text and "compute" not in text


def test_the_same_figure_twice_is_one_and_what_nothing_holds_is_said(data):  # noqa: F811
    measures, plan, lost = fill(data, Talk(told(FAILED, one("failed runs on Monday", only=["STATUS=FAILED"]), one("weather", source="none"), LONG, compute=[{"name": "x", "formula": "B / D"}])), "ratio of failed runs to the duration")
    assert len(measures) == 2 and plan.names == ["failed runs", "average duration"] and lost == ["weather"]
    assert plan.formulas == [("x", "A / B")]                                       # its letters follow the figures that are left


def test_a_form_that_is_not_right_is_asked_once_more(data):  # noqa: F811
    from supagent.light import several

    llm = Talk(told(FAILED, one("weight", field="WEIGHT", calculate="average"), by="ROBOT"), told(FAILED, LONG, by="ROBOT"))
    measures, _p, _l = fill(data, llm)
    assert len(measures) == 2 and "weight: S1 has no field WEIGHT" in llm.asked[1][0][-1]["content"]
    bad = told(FAILED, one("weight", field="WEIGHT", calculate="average"), by="ROBOT")
    measures, plan, _l = fill(data, Talk(bad, bad))                                # still wrong: the figures that are right are kept
    assert len(measures) == 1 and plan.names == ["failed runs"]
    measures, _p, _l = fill(data, Talk(bad, RuntimeError("away")))
    assert len(measures) == 1
    with pytest.raises(RuntimeError):
        fill(data, Talk(RuntimeError("away")))
    with pytest.raises(several.NoForm):
        fill(data, Talk({"content": "no idea"}, {"content": "{broken"}))
    assert fill(data, Talk(told(one(source="S9")), told("x", one(source="S9")))) is None


def test_a_stopped_question_stops(data):  # noqa: F811
    from supagent.runner import Cancelled

    with pytest.raises(Cancelled):
        fill(data, Talk(told(one("w", field="WEIGHT", calculate="sum"), FAILED), Cancelled()))


def test_a_model_that_calls_once_for_each_figure(data):  # noqa: F811
    calls = [{"function": {"name": "ask_figures", "arguments": json.dumps({**x, "by": "ROBOT"})}} for x in (FAILED, LONG)] + [{"function": {"arguments": "{not json"}}, {"function": {"arguments": {"other": 1}}}]
    measures, plan, _l = fill(data, Talk({"content": "", "tool_calls": calls}))
    assert len(measures) == 2 and plan.by == "ROBOT"


def test_a_source_without_the_split_gives_its_total_and_kin_names_are_one(data):  # noqa: F811
    from supagent.light import several

    measures, plan, _l = fill(data, Talk(told(FAILED, one("stops", source="S2"), by="ROBOT")), "failed runs and stops")
    assert measures[0][0][1] == ["ROBOT"] and measures[1][0][1] == [] and plan.by == "ROBOT"
    card = NS(fields={"app": "word", "job": "word", "value": "number", "nodename": "word"})
    assert several.akin("APPLICATION", card) == "app" and several.akin("server", card) == "nodename" and several.akin("", card) == "" and several.akin("COLOUR", card) == ""


def test_a_condition_nobody_said_is_left_out(data):  # noqa: F811
    from supagent.light import several

    assert several.invented(["application", "=", ["BETA", "GAMMA"]], "failed jobs yesterday") and not several.invented(["application", "=", ["BETA"]], "failed jobs of beta")
    assert not several.invented(["STATUS", "=", ["FAILED"]], "failed jobs") and not several.invented(["DURATION", ">", ["5"]], "x") and not several.invented(["server", "!=", ["test01"]], "x", ["the server test01 is never counted"])
    measures, _p, _l = fill(data, Talk(told(one(only=["STATUS=FAILED|SUCCESS"]), LONG)), "runs and duration")       # every value there is: no condition
    assert measures[0][0][2]["only"] == []


def test_a_known_figure_is_a_ready_source(data):  # noqa: F811
    from supagent.light import several

    known = several.Known((7, ["server"], {"agg": "resource", "resource": "cpu"}), "CPU usage", "CPU usage of the servers")
    llm = Talk(told(one("CPU", source="R1", calculate="ready"), one("", source="S1", calculate="ready"), by="ROBOT"))
    measures, plan, _l = fill(data, llm, known=[known], defined=["- Rule: x"])
    assert measures[0][0] == known.measure and plan.names == ["CPU", "figure 2"] and measures[1][0][2]["agg"] == "count"
    assert "R1: READY. CPU usage of the servers" in llm.asked[0][0][1]["content"] and "DEFINITIONS OF THE TEAM" in llm.asked[0][0][1]["content"]


def test_what_is_computed_comes_from_the_words(data):  # noqa: F811
    share = [{"name": "failure rate", "formula": "100 \u00d7 A / B"}]
    every = one("all runs")
    llm = Talk(told(FAILED, every, compute=share))
    assert fill(data, llm, "failed runs as a percentage of all runs")[1].formulas == [("failure rate", "100 * A / B")] and "It asks for a result between figures" in llm.asked[0][0][1]["content"]
    assert fill(data, Talk(told(FAILED, every, compute=share)), "failed runs and all runs")[1].formulas == []                      # nobody asked for it
    assert fill(data, Talk(told(FAILED, every, compute=[{"name": "x", "formula": "A + Z"}, "no", {"formula": "A"}])), "ratio of failed runs to all runs")[1].formulas == [("failed runs / all runs", "100 * A / B")]


def test_a_level_over_its_maximum_is_sum_over_sum():
    from supagent.light import several

    def level(name, kind="gauge"):
        return ((1, [], {"agg": "avg"}), NS(kind="metric", metric_type=kind, name=name))
    two = [level("memory_used"), level("memory_max")]
    several.levels(two, [("used", "100 * A / B")])
    assert [m[2]["agg"] for m, _c in two] == ["sum", "sum"]
    for some, formula in (([level("load_ratio"), level("memory_max")], "A / B"), ([level("memory_used"), (two[1][0], None)], "A / B"), ([level("memory_used"), level("memory_max")], "A - B")):
        several.levels(some, [("x", formula)])
        assert some[0][0][2]["agg"] == "avg"


# --------------------------------------------------------------------------- side by side
def reading(name, every, unit=None, adds=True, at="", **kw):
    from supagent.light.reading import Reading

    return Reading(system="metric", board="", board_title="lab", title=name, status=kw.pop("status", "ok"), every=every, unit=unit, adds=adds, called=name, at=at, **kw)


def plan(*names, **kw):
    from supagent.light import several

    return several.Plan(list(names), **kw)


W1 = ("window", NOW - DAY, NOW, "yesterday")


def answer(readings, p, q="", french=False, lost=(), w=None):
    from supagent.light import several

    return several.answer(readings, p, w or several.Window(NOW - DAY, NOW, "yesterday"), q, french, lost)


def test_two_sources_are_joined_on_the_name_of_the_server():
    text, table = answer([reading("failed jobs", {"srv-a.example.net": 9.0, "SRV-B": 4.0, "None": 7.0}), reading("CPU", {"srv-a:9100": 60.0, "srv-b": 20.0, "srv-c": 99.0}, "percent", False)], plan("failed jobs", "CPU", by="NODE_NAME"))
    assert text.startswith("**srv-a.example.net** has the most failed jobs: **9**; CPU 60") and "| Node name | Failed jobs | CPU |" in text
    assert "srv-c" not in text and "| (empty) | 7 | \u2013 |" in text and text.index("SRV-B") < text.index("(empty)")          # its CPU alone answers nothing; no name comes last
    assert table["columns"] == ["node name", "failed jobs", "CPU"] and table["rows"][0][:2] == ["srv-a.example.net", "9"]


def test_a_missing_name_is_zero_for_a_count_only():
    text, _t = answer([reading("orders", {"FR": 5.0, "DE": 2.0}), reading("returns", {"FR": 1.0}), reading("latency", {"FR": 3.0}, "ms", False)], plan("orders", "returns", "latency", by="country"))
    assert "| DE | 2 | 0 | \u2013 |" in text


def test_a_name_that_a_source_does_not_have_is_no_zero(data, monkeypatch):  # noqa: F811
    """Seen: "HTTP errors and failed jobs per application": 0 HTTP errors for an application that no web server serves."""
    from supagent.light import several

    p = plan("failed jobs", "HTTP errors", by="app", held=[["RISK", "PNL", "SHOP"], ["SHOP", "web-1.example.net:9100"]])
    text, _t = answer([reading("failed jobs", {"RISK": 30.0, "PNL": 10.0, "SHOP": 2.0}), reading("HTTP errors", {})], p)
    assert "| RISK | 30 | \u2013 |" in text and "| SHOP | 2 | 0 |" in text and "that source has nothing of this name; it is no 0" in text, text
    text, _t = answer([reading("failed jobs", {"RISK": 30.0}), reading("HTTP errors", {})], plan("failed jobs", "HTTP errors", by="app", held=[["RISK"], []]))      # (its names are not all known)
    assert "| RISK | 30 | 0 |" in text and "no 0" not in text, text
    monkeypatch.setattr(several, "known_values", lambda ident, key, how: [key, "x"])
    two = [(data.index.id, ["ZONE"], {"agg": "count"}), (data.metric.id, ["belt"], {"agg": "count"})]      # (no record of a thing is none of them)
    assert several.names_held(two, plan("runs", "stops", by="ZONE")) == [[], ["belt", "x"]]
    assert several.names_held(two[1:], plan("stops", by="belt")) == [] and several.names_held(two, plan("runs", "stops", by="@day")) == []


def test_two_dates_in_one_table():
    from supagent.light import several

    other = several.Window(NOW - 8 * DAY, NOW - 7 * DAY, "last week")
    p = plan("failed jobs", by="app", other=other)
    text, _t = answer([reading("failed jobs", {"RISK": 30.0, "PNL": 10.0}), reading("failed jobs", {"RISK": 20.0, "OLD": 5.0}, at="last week")], p)
    assert "**RISK** has the most failed jobs: **30** (+50%, compared with last week)." in text and "In all: failed jobs **40** (yesterday), 25 (last week), **+60%**." in text
    assert "| App | Yesterday | Last week | Change |" in text and "| PNL | 10 | 0 | new |" in text and "| OLD | 0 | 5 | -100% |" in text
    text, _t = answer([reading("failed jobs", {"RISK": 30.0, "PNL": 10.0}), reading("failed jobs", {"RISK": 40.0, "PNL": 5.0})], p, "which app increased the most?")
    assert text.startswith("**PNL** has the biggest increase of failed jobs: **+5**, from 5 (")
    text, _t = answer([reading("failed jobs", {"RISK": 30.0, "PNL": 10.0}), reading("failed jobs", {"RISK": 40.0, "PNL": 5.0})], p, "which app dropped the most?")
    assert text.startswith("**RISK** has the biggest decrease")
    text, _t = answer([reading("failed jobs", {"": 30.0}), reading("failed jobs", {"": 20.0})], plan("failed jobs", other=other))
    assert text == "**Failed jobs**: **30** (yesterday), 20 (last week): **+50%**."
    text, _t = answer([reading("orders", {"": 30.0}), reading("orders", {"": 20.0})], plan("orders", other=other, even=False))
    assert "+50%" not in text and "do not have the same length" in text


def test_a_rate_over_two_dates_is_said_in_points():
    from supagent.light import several

    other = several.Window(NOW - 8 * DAY, NOW - 7 * DAY, "last week")
    p = plan("failed", "all", by="app", other=other, formulas=[("failure rate", "100 * A / B")])
    text, _t = answer([reading("failed", {"A1": 5.0, "B1": 8.0}), reading("all", {"A1": 50.0, "B1": 200.0}), reading("failed", {"A1": 4.0, "B1": 8.0}), reading("all", {"A1": 50.0, "B1": 200.0})], p)
    assert text.startswith("**A1** has the highest failure rate: **10%** (+2 pts, compared with last week); failed 5, all 50.") and "| B1 | 4% | no change | 8 | no change | 200 | no change |" in text
    text, _t = answer([reading("orders", {"": 100.0}), reading("refunds", {"": 30.0}), reading("orders", {"": 90.0}), reading("refunds", {"": 30.0})], plan("orders", "refunds", other=other, formulas=[("net", "A - B")]))
    assert text.startswith("**Net**: **70** (yesterday), 60 (last week): **+17%**.") and "| orders | 100 | 90 | +11% |" in text
    text, _t = answer([reading("orders", {"": 100.0}), reading("refunds", {"": 30.0})], plan("orders", "refunds", formulas=[("net", "A - B")]))
    assert text.startswith("**Net**: **70**, yesterday.") and "- **Orders**: **100**" in text


def test_a_total_beside_a_table_and_used_in_it():
    text, _t = answer([reading("jobs", {"RISK": 30.0, "PNL": 10.0}), reading("capacity", {"": 80.0}, None, False)], plan("jobs", "capacity", by="app", formulas=[("part", "100 * A / B")]))
    assert "| RISK | 37.5% | 30 |" in text and "**Capacity**, for all together (nothing in it says which app): **80**." in text


def test_day_by_day_side_by_side_with_the_other_week():
    from supagent.light import several

    w, other = several.Window(dt.datetime(2026, 9, 21), NOW, "this week"), several.Window(dt.datetime(2026, 9, 14), NOW - 7 * DAY, "last week until Thursday 23:30")
    days = {f"2026-09-{d}": float(d) for d in (21, 22, 23, 24)}
    p = plan("orders", by="@day", other=other)
    text, _t = answer([reading("orders", days, window=w), reading("orders", {f"2026-09-{d}": 10.0 for d in (14, 15, 16, 17)}, window=other)], p, w=w)
    assert "| Mon 21/09 | 21 | 10 | +110% |" in text and "| Thu 24/09 (until 23:30) | 24 | 10 | +140% |" in text and "Orders: highest **Wed 23/09** (23), lowest **Mon 21/09** (21)." in text
    text, _t = answer([reading("orders", days, window=w), reading("CPU", {k: 5.0 for k in days}, "percent", False, window=w)], plan("orders", "CPU", by="@day"), "did the orders follow the CPU?", w=w)
    assert "too few points to say whether one follows" in text and "CPU: highest" not in text                                                                                                       # (it never moved)
    hours = {f"2026-09-24 {h:02d}:00": 1.0 * h for h in range(3)}
    text, _t = answer([reading("commandes", hours, window=w)], plan("commandes", by="@hour"), french=True, w=several.Window(dt.datetime(2026, 9, 24), dt.datetime(2026, 9, 24, 3), "x"))
    assert "| Heure | Commandes |" in text and "| jeu 24/09 02:00 | 2 |" in text and "au plus haut **jeu 24/09 02:00** (2)" in text


def test_what_was_not_read_not_found_or_cut_is_said():
    from supagent.light.reading import Line

    late = reading("CPU", {}, "percent", False, status="late", reason="not read within 30 seconds")
    text, _t = answer([reading("jobs", {f"A{n:02d}": 50.0 - n for n in range(20)}, full=False, lines=[Line("A03", value=47, usual=10, change=370.0, verdict="high")]), late], plan("jobs", "CPU", by="app"), lost=["the weather", "the weather", ""])
    assert "5 more in" in text and "**Not answered: \u201cthe weather\u201d**" in text and "Not read: CPU" in text and "more than 500 names" in text
    assert "| A03 | 47 (**+370%**) |" in text and "**Unusual**: A03, jobs (+370%)." in text
    text, _t = answer([late], plan("CPU"))
    assert text.startswith("Not read: CPU")
    text, _t = answer([reading("jobs", {"": 4.0}, lines=[Line("", value=4, usual=2, change=100.0, verdict="high")])], plan("jobs"))
    assert text == "- **Jobs**: **4**, usually 2 (**+100%**)"
    text, _t = answer([reading("jobs", {"A": 1.0, "B": 2.0})], plan("jobs", by="app", lowest=True), french=True)
    assert text.startswith("**A** a le moins de jobs: **1**.")


# --------------------------------------------------------------------------- the whole question
def test_two_figures_of_one_index_per_robot(data, monkeypatch):  # noqa: F811
    llm = Talk(told(FAILED, LONG, by="ROBOT"))
    text, trace, agent = _ask(monkeypatch, "failed runs and average duration per robot", llm)
    assert text.startswith("**robot-3** has the most failed runs: **216**; average duration 104.5 s.") and "| robot-1 | 24 | 104.5 s |" in text and agent.calls == 1
    assert "| robot-3 | 216 (**+200%**) |" in text and "**Unusual**: robot-3, failed runs (+200%)." in text and "Source: documents in parcel-runs where STATUS = FAILED by ROBOT" in text
    steps = {t["tool"]: t for t in trace}
    assert steps["plan"]["args"]["plan"]["names"] == ["failed runs", "average duration"] and steps["read_metric"]["table"]["rows"][0][0] == "robot-3"
    # what comes after needs no LLM: the figures are kept
    quiet = Talk(RuntimeError("never asked"))
    text, after, agent = _ask(monkeypatch, "and yesterday?", quiet, earlier=[Said(trace)])
    assert "| Robot | Failed runs | Average duration |" in text and "yesterday (23/09" in text and agent.calls == 0
    text, _t, agent = _ask(monkeypatch, "and compared with last Monday?", quiet, earlier=[Said(after)])
    assert agent.calls == 0 and "compared with Monday 21 September" in text and "yesterday" in text and "| Robot | Failed runs | Compared with Monday 21 September |" in text
    text, _t, agent = _ask(monkeypatch, "and by zone?", quiet, earlier=[Said(trace)])
    assert agent.calls == 0 and "| Zone | Failed runs | Average duration |" in text and "| SOUTH |" in text
    text, _t, agent = _ask(monkeypatch, "only for robot-2", quiet, earlier=[Said(trace)])
    assert agent.calls == 0 and "robot-3" not in text and "48" in text


def test_two_dates_of_one_figure(data, monkeypatch):  # noqa: F811
    text, trace, agent = _ask(monkeypatch, "compare the failed runs of today with yesterday per robot", Talk(told(FAILED, by="ROBOT")))
    assert "| robot-3 | " in text and "yesterday until 23:3" in text and "In all: failed runs" in text and agent.calls == 1 and "compared with" in text.split("Source")[1]
    kept = next(t for t in trace if t["tool"] == "read_metric")["args"]
    text, _t, agent = _ask(monkeypatch, "and in zone SOUTH?", Talk(RuntimeError("never")), earlier=[Said(trace)])
    assert kept.get("plan", {}).get("other") or "plan" in json.dumps(trace)
    assert agent.calls == 0 and "robot-1" not in text and "yesterday until" in text


def test_day_by_day_over_a_week(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "failed runs per day over the last 7 days", Talk(told(FAILED)))
    rows = [x for x in text.split("\n") if x.startswith("| ") and "/09" in x]
    assert len(rows) == 7 and rows[0].startswith("| Fri 18/09 | 144 |") and "(until 23:32)" in rows[-1] and "per day" in text


def test_dates_without_hours_beside_dates_with_hours_cover_the_same_days(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    data.con.execute(f"""CREATE TABLE "parcel-repairs" AS SELECT CAST(t AS TIMESTAMP) AS "REPAIR_DATE", robot AS "ROBOT", 10.0 AS "COST_EUR"
                         FROM generate_series(TIMESTAMP '{LIGHT_NOW.date() - 40 * DAY}', TIMESTAMP '{LIGHT_NOW.date() - DAY}', INTERVAL 1 DAY) a(t), (VALUES ('robot-1'), ('robot-3')) b(robot)""")
    made = [KObject(source_id=data.source, kind="index", name="parcel-repairs", description="Repairs of the robots, one per day", stats={"time_field": "REPAIR_DATE"})]
    made += [KObject(source_id=data.source, kind="field", parent="parcel-repairs", name=n, data_type=t, stats=s) for n, t, s in (
        ("REPAIR_DATE", "date", {}), ("ROBOT", "keyword", {"values": ["robot-1", "robot-3"], "cardinality": 2}), ("COST_EUR", "double", {}))]
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    try:
        llm = Talk(NS)

        def chat(messages, **_kw):
            text = messages[1]["content"]
            repairs, runs = (next(f"S{n}" for n in range(1, 5) if f"S{n}: index {name}." in text) for name in ("parcel-repairs", "parcel-runs"))
            return told(one("failed runs", runs, only=["STATUS=FAILED"]), one("repairs", repairs), by="ROBOT")
        llm.chat = chat
        text, _t, _a = _ask(monkeypatch, "failed runs and repairs of the robots per robot over the last 7 days", llm)
        assert "| robot-3 | 510 | 7 |" in text and "| robot-2 | 336 | 0 |" in text and "17/09 to 23/09" in text                       # both over the same seven whole days (the bad day began at 23:32 on the 23rd)
        text, _t, _a = _ask(monkeypatch, "compare the failed runs and the repairs per robot of the last 7 days with the previous 7 days", llm)
        assert "| robot-1 | 168 | no change | 7 | no change |" in text
    finally:
        for o in made:
            db.session.delete(o)
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_a_reason_is_asked_of_the_llm_over_the_figures(data, monkeypatch):  # noqa: F811
    llm = Talk(told(FAILED, LONG, by="ROBOT"), "robot-3 failed 216 times.")
    text, _t, agent = _ask(monkeypatch, "explain the failed runs and the average duration per robot", llm)
    assert text.startswith("robot-3 failed 216 times.") and "| robot-3 | 216" in text and agent.calls == 2 and "| robot-3 | 216" in llm.asked[1][0][1]["content"]
    text, _t, _a = _ask(monkeypatch, "explain the failed runs and the average duration per robot", Talk(RuntimeError("away")))      # (asked before: one call only)
    assert text.startswith("**robot-3** has the ") and "| robot-3 | 216" in text


def test_the_llm_is_away_or_finds_nothing_the_question_goes_on(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "failed runs and average duration per robot", Talk(RuntimeError("away"), RuntimeError("away"), RuntimeError("away")))
    assert text and "Traceback" not in text
    text, _t, _a = _ask(monkeypatch, "flux capacitors and warp drives", Talk("never"))
    assert "robot" not in text.split("Source")[0]


def test_a_part_nothing_holds_and_a_name_nobody_knows_are_said(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "failed runs and coffee consumption per robot", Talk(told(FAILED, one("coffee consumption", source="none"), by="ROBOT")))
    assert "**Not answered: \u201ccoffee consumption\u201d**" in text and "| robot-3 | 216" in text


@pytest.mark.parametrize("q, yes", [("how many runs were killed and how many failed per zone?", True), ("average and maximum duration by robot", True), ("nombre d'échecs et nombre de colis", True), ("durée moyenne et maximale", True),
                                    ("how many runs failed?", False), ("average duration of the runs and robots", False), ("top 10 and more", False)])
def test_one_subject_asked_in_two_ways_is_two_figures(q, yes):
    from supagent.light import several

    assert several.asked_several(q, None, [("x", ["x"])], "") is yes


def test_a_share_of_one_source_in_another(data):  # noqa: F811
    from supagent.light import finder, several

    class Ix:
        names = {"order": ["shop-orders"], "return": ["shop-returns"], "country": [], "shop": ["shop-orders", "shop-returns"]}

        def search(self, words, kinds, sources, most):
            return [NS(name=n) for n in self.names.get(words[0], [])]
    assert several.two_sources(["order", "return", "country"], Ix(), {1}) and not several.two_sources(["order", "shop"], Ix(), {1}) and not several.two_sources(["shop"], Ix(), {1})
    assert not several.two_sources(finder.words_of("failure rate of the parcel runs"), finder.index(), {data.source})
    assert several.implied("what share of the orders was returned", [1, 2], ["orders", "returned orders"]) == [("returned orders / orders", "100 * B / A")]


def test_pnl_written_with_an_ampersand():
    from supagent.light import finder

    assert "pnl" in finder.words_of("total P&L per desk") and "pnl" in finder.text_tokens("Daily P & L") and "pnl" not in finder.words_of("top and low")


def test_the_words_that_are_values_are_never_forgotten(data):  # noqa: F811
    from supagent.light import asking

    some = cards(data, "failed runs of the robots")
    form_ = {"source": "S1", "calculate": "count", "by": "ROBOT"}
    first = lambda llm, q: asked_of(llm, q, some)[0][0][0]  # noqa: E731
    from tests.test_asking_0150 import fill as asked_of

    assert first(Talk(told(one("x"), by="ROBOT")), "robots with the most failures")[2]["only"] == [["STATUS", "=", ["FAILED"]]]                       # one field has the word: put in, no second call
    mean = {"calculate": "average", "field": "DURATION_S"}
    llm = Talk(told(one("x", **mean)), told(one("x", **mean, only=["STATUS=FAILED"])))
    assert first(llm, "average duration of the failed runs")[2]["only"] == [["STATUS", "=", ["FAILED"]]] and "The question says \u201cfail\u201d: STATUS=FAILED" in llm.asked[1][0][-1]["content"]
    assert asking.completed("runs by status that failed", [asking.checked({**form_, "by": "STATUS"}, some)]) == ""                       # it is the split
    llm = Talk(told(one("runs"), LONG), told(FAILED, LONG))
    measures, _p, _l = fill(data, llm)
    assert measures[0][0][2]["only"] == [["STATUS", "=", ["FAILED"]]] and "FAILED" in llm.asked[1][0][-1]["content"]


def test_conditions_written_in_other_ways(data):  # noqa: F811
    from supagent.light import asking

    some = cards(data, "failed runs of the robots")
    for only in (["STATUS IN ('FAILED', 'SUCCESS')"], ["STATUS", "FAILED", "SUCCESS"], ["STATUS=FAILED|SUCCESS"]):
        assert asking.checked({"source": "S1", "calculate": "count", "only": only}, some)["only"] == [["STATUS", "=", ["FAILED", "SUCCESS"]]]
    assert asking.checked({"source": "S1", "calculate": "count", "only": ["STATUS not in (SUCCESS)"]}, some)["only"] == [["STATUS", "!=", ["SUCCESS"]]]


class Histogram:
    """A Prometheus with a histogram, with or without its _sum and _count."""

    def __init__(self, whole=True):
        self.asked, self.whole, self.zone, self.client = [], whole, NS(utc_ms=lambda d: int(d.timestamp() * 1000)), self

    def label_names(self, names, a, b):
        return ["__name__", "belt"] if self.whole or names[0].endswith("_bucket") else []

    def query(self, expr, ms):
        self.asked.append(expr)
        return [NS(labels={"belt": "B1"}, points=[(ms, 25.0)]), NS(labels={"belt": "B2"}, points=[(ms, 10.0)])]

    def query_range(self, expr, a, b, step):
        self.asked.append(expr)
        return [NS(labels={"belt": "B1"}, points=[(a, 5.0), (b, 25.0)]), NS(labels={"belt": "B2"}, points=[(a, 10.0), (b, 20.0)])]

    def close(self):
        pass


@pytest.mark.parametrize("agg, whole, expr, title, adds", [
    ("avg", True, "sum by (belt) (increase(stop_seconds_sum[86400s])) / sum by (belt) (increase(stop_seconds_count[86400s]))", "stop_seconds, average", False),
    ("count", True, "sum by (belt) (increase(stop_seconds_count[86400s]))", "stop_seconds, number", True), ("sum", True, "sum by (belt) (increase(stop_seconds_sum[86400s]))", "stop_seconds, sum", True),
    ("p95", True, "histogram_quantile(0.95,", "stop_seconds, 95th percentile", False), ("avg", False, "histogram_quantile(0.95,", "stop_seconds, 95th percentile", False)])
def test_a_histogram_has_its_own_average_and_its_own_number(ctx, agg, whole, expr, title, adds):
    from supagent.light import measures
    from supagent.light.reading import Reading, Shared
    from supagent.light.window import Window

    prom = Histogram(whole)
    r = measures._metric(prom, Reading(system="metric", board="", board_title="", title=""), ("stop_seconds_bucket", "histogram", "s", 8), {"belt": 2, "le": 9}, Shared(Window(NOW - DAY, NOW, "x", True), NOW), ["belt"], agg, False)
    assert prom.asked[0].startswith(expr) and r.title.startswith(title) and r.adds is adds and set(r.every) == {"B1", "B2"}


def test_a_histogram_has_no_maximum_and_a_level_has_its_peak(data):  # noqa: F811
    from supagent.light import asking, measures
    from supagent.light.reading import Reading, Shared
    from supagent.light.window import Window

    card = asking.Card("S1", "metric", 1, "stop_seconds_bucket", 1, fields={"belt": "word"}, metric_type="histogram")
    with pytest.raises(asking.Wrong, match="is a histogram: it has no maximum"):
        asking.checked({"source": "S1", "calculate": "maximum"}, [card])
    for agg, value in (("max", 25.0), ("min", 5.0), ("avg", 15.0)):
        r = measures._metric(Histogram(), Reading(system="metric", board="", board_title="", title=""), ("queue", "gauge", None, 2), {"belt": 2}, Shared(Window(NOW - DAY, NOW, "x", True), NOW), ["belt"], agg, False)
        assert r.every["B1"] == value


def test_a_counter_day_by_day(ctx):
    from supagent.light import measures
    from supagent.light.reading import Reading, Shared
    from supagent.light.window import Window

    prom = Histogram()
    w = Window(NOW - 3 * DAY, NOW, "x", True)
    r = measures._metric(prom, Reading(system="metric", board="", board_title="", title=""), ("stops_total", "counter", None, 2), {"belt": 2}, Shared(w, NOW), ["@day"], "count", False)
    assert list(r.every) == ["2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"] and "[1800s]" in prom.asked[0] and "[86400s]" in prom.asked[1]
    prom.query = lambda expr, ms: []
    r = measures._metric(prom, Reading(system="metric", board="", board_title="", title=""), ("load", "gauge", None, 2), {"belt": 2}, Shared(w, NOW), ["@day"], "avg", False)
    assert r.status == "empty"


# --------------------------------------------------------------------------- the LLM's JSON form
class Server:
    """What a server answers in turn to POST /chat/completions."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, method, path, data=None, **_kw):
        self.asked.append(json.loads(data))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return NS(json=lambda: {"choices": [{"message": a, "finish_reason": "stop"}], "usage": {}}, text="")


@pytest.fixture()
def server(ctx, monkeypatch):
    from supagent import llm as L

    kept = {}
    monkeypatch.setattr(L, "_learned", lambda base, model, field, value: kept.__setitem__(field, value))
    monkeypatch.setattr(L, "_record", lambda *a, **k: None)
    monkeypatch.setattr(L, "adapt", lambda *a: None)
    L._FORMS.clear()

    def of(*answers, thinking=False, model="m"):
        cfg = NS(base_url="http://llm/v1", model=model, temperature=0, thinking=thinking, reasoning_effort="", auth="none", timeout=5, context=0)
        x = L.LLM.__new__(L.LLM)
        x.cfg, x.base, x._model, x.last_usage, x.last_finish = cfg, "http://llm/v1", model, None, None
        x._request = s = Server(*answers)
        return x, s, kept
    yield of
    L._FORMS.clear()


TOOL = [{"type": "function", "function": {"name": "ask", "parameters": {"type": "object", "properties": {"a": {"type": "string"}}}}}]
ASKED = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"}]


def test_a_form_is_asked_as_json_and_as_a_tool_call_when_the_server_refuses(server):
    from supagent.llm import LLMError

    llm, s, _k = server({"content": '{"a":"1"}'})
    assert llm.form(ASKED, TOOL, 50, '{"a":"x"}')["content"] == '{"a":"1"}'
    assert s.asked[0]["response_format"]["json_schema"]["schema"] == TOOL[0]["function"]["parameters"] and "tools" not in s.asked[0] and s.asked[0]["messages"][0]["content"].endswith('like {"a":"x"}')
    call = {"content": "", "tool_calls": [{"function": {"name": "ask", "arguments": "{}"}}]}
    for refused in (LLMError("LLM x: HTTP 400: response_format is not supported"), {"content": "I would ask..."}):
        llm, s, kept = server(refused, call, call)
        assert llm.form(ASKED, TOOL, 50)["tool_calls"] and kept["json_schema"] is False and s.asked[1]["tool_choice"] == "required"
        llm.form(ASKED, TOOL, 50)
        assert "tools" in s.asked[2]                                          # it is not tried again
        from supagent import llm as L
        L._FORMS.clear()
    llm, s, _k = server(call, model="gpt-oss-20b")                            # a model that reasons first: the tool call
    assert llm.form(ASKED, TOOL, 50)["tool_calls"] and "tools" in s.asked[0]
    for ex in (LLMError("LLM x: HTTP 400: exceeds the available context size"), LLMError("no answer within 5 s")):
        llm, _s, _k = server(ex)
        with pytest.raises(LLMError):
            llm.form(ASKED, TOOL, 50)


def test_the_profile_says_when_a_server_writes_no_json_form():
    from supagent.llm import profile_said

    assert any("JSON answer to a schema" in x for x in profile_said({"model": "m", "json_schema": False}))


# --------------------------------------------------------------------------- asked before
def test_the_same_words_on_another_day_or_for_another_application_have_one_key():
    from supagent.light import known

    def key(q, more="", french=False, **things):
        return known.key(q, {v: k for k, v in things.items()}, NOW, french, more)
    one_ = key("How many failed jobs yesterday?")
    assert one_ == key("number of failed jobs today") == key("how many failed jobs last Monday?") == key("how many failed jobs on 2026-09-21") == key("How many failed jobs did we have in the last 3 days?") and one_
    assert key("failed jobs of RISK", application="RISK") == key("failed jobs of PNL yesterday", application="PNL") == "fail job {application}"
    assert key("failed jobs of RISK") != key("failed jobs of PNL")                                 # (no known names: two questions)
    assert key("combien de jobs en échec hier ?", french=True) == key("combien de jobs en échec la semaine dernière ?", french=True)
    assert len({one_, key("failed jobs per robot"), key("which robot failed the most?"), key("which robot failed the least?"), key("average duration of the jobs"), key("jobs without errors"), key("how many failed jobs", "per day"), key("top 5 jobs"), key("top 10 jobs")}) == 9
    assert key("jobs longer than 2 hours") == "" and key("") == ""


def test_a_question_asked_before_needs_no_llm(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import known
    from supagent.models import Entry, Known

    db.session.query(Known).delete()
    db.session.commit()
    monkeypatch.setattr(known, "keep_figure", lambda *_a, **_k: "")      # (the whole question alone; the figures: test_book_0190)
    quiet = Talk(RuntimeError("never asked"))
    first, trace, agent = _ask(monkeypatch, "how many failed runs per robot yesterday?", Talk(told_one := {"content": json.dumps({"source": "S1", "calculate": "count", "only": ["STATUS=FAILED"], "by": "ROBOT"})}))
    assert agent.calls == 1 and db.session.query(Known).count() == 1
    text, again, agent = _ask(monkeypatch, "how many failed runs per robot today?", quiet)
    assert agent.calls == 0 and "| robot-3 |" in text and "asked before in the same words" in agent.route["said"] and db.session.query(Known).one().used == 1
    # "not right": it is chosen again
    assert known.forget([{"args": None}, *again]) == 1 and known.forget([]) == 0 and db.session.query(Known).count() == 0
    _text, _t, agent = _ask(monkeypatch, "how many failed runs per robot today?", Talk(told_one))
    assert agent.calls == 1
    # a rule of the team changed, or two weeks passed
    e = db.session.query(Entry).filter_by(title="Rule: robot failure rate").first()
    e.updated_at = dt.datetime.utcnow() + dt.timedelta(minutes=5)
    db.session.commit()
    _text, _t, agent = _ask(monkeypatch, "how many failed runs per robot today?", Talk(told_one))
    assert agent.calls == 1
    db.session.query(Known).one().created_at = dt.datetime.utcnow() - dt.timedelta(days=15)
    db.session.commit()
    _text, _t, agent = _ask(monkeypatch, "how many failed runs per robot today?", Talk(told_one))
    assert agent.calls == 1
    assert known.recall(db.session.query(Known).one().words, {data.source + 999}) is None and db.session.query(Known).count() == 1       # not theirs to read; kept for the others
    db.session.query(Known).delete()
    db.session.commit()


def test_several_figures_asked_before(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import Known

    from supagent.light import entities

    real = entities.is_thing
    monkeypatch.setattr(entities, "is_thing", lambda name: name.lower() == "robot" or real(name))
    figures = told(one(only=["STATUS=FAILED", "ROBOT=robot-2"]), one("average duration", calculate="average", field="DURATION_S", only=["ROBOT=robot-2"]), one("coffee", source="none"))
    text, _t, agent = _ask(monkeypatch, "failed runs, average duration and coffee of robot-2 yesterday", Talk(figures))
    assert agent.calls == 1 and "robot-2" in text
    row, quiet = db.session.query(Known).one(), Talk(RuntimeError("never asked"))
    assert "robot-2" not in json.dumps(row.chosen) and "{robot}" in row.words                          # its name is not kept: the same question of another robot
    text, _t, agent = _ask(monkeypatch, "failed runs, average duration and coffee of robot-3 today", quiet)
    assert agent.calls == 0 and "robot-3" in text and "robot-2" not in text and "**Not answered: \u201ccoffee\u201d**" in text
    text, _t, agent = _ask(monkeypatch, "compare the failed runs of today with yesterday per robot", Talk(told(FAILED, by="ROBOT")))
    text, _t, agent = _ask(monkeypatch, "compare the failed runs of yesterday with last Monday per robot", quiet)
    assert agent.calls == 0 and "compared with Monday 21 September" in text
    db.session.query(Known).delete()
    db.session.commit()


def test_the_table_is_made_at_the_first_question(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.light import known
    from supagent.models import Known

    db.session.commit()
    Known.__table__.drop(bind=db.engine)
    assert known.recall("lost parcel", {1}) is None
    known.keep("lost parcel", "lost parcels?", [(1, [], {})])
    assert db.session.query(Known).one().question == "lost parcels?" and known._made() is False
    db.session.query(Known).delete()
    db.session.commit()
    monkeypatch.setattr(known.sa, "inspect", lambda _e: 1 / 0)
    assert known._made() is False


def test_no_table_yet_is_no_error(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.light import known

    def broken(*_a, **_k):
        raise RuntimeError("no such table: supagent_known")
    monkeypatch.setattr(db.session, "query", broken)
    assert known.recall("x", {1}) is None
    known.keep("x", "x", [(1, [], {})])
    known.keep("", "x", [(1, [], {})])


def test_one_thing_is_taken_out_of_every_figure():
    from supagent.light import several

    def m(*conditions):
        return (1, [], {"only": [list(c) for c in conditions]})
    a, b = m(("application", "=", ["RISK"]), ("status", "=", ["KO"])), m(("APPLICATION", "=", ["RISK"]))
    assert several.apart([a, b], {"risk"}) == {"application": "RISK"} and a[2]["only"] == [["status", "=", ["KO"]]] and b[2]["only"] == []
    assert several.apart([m(("application", "=", ["RISK"])), m(("application", "=", ["PNL"]))], {"risk", "pnl"}) == {} and several.apart([m(("application", "=", ["RISK"])), m()], {"risk"}) == {} and several.apart([m()], set()) == {}


def test_what_could_not_be_read_is_not_kept(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import measures
    from supagent.models import Known

    real = measures.read_named
    monkeypatch.setattr(measures, "read_named", lambda *a, **k: [dataclasses.replace(r, status="error", every={}) for r in real(*a, **k)])
    _ask(monkeypatch, "how many failed runs per robot yesterday?", Talk({"content": json.dumps({"source": "S1", "calculate": "count", "only": ["STATUS=FAILED"], "by": "ROBOT"})}))
    assert db.session.query(Known).count() == 0


def test_a_program_gets_a_row_for_each_figure_with_its_dates(data, monkeypatch):  # noqa: F811
    from supagent import llm
    from supagent.light import api, routing
    from supagent.light import agent as A

    monkeypatch.setattr(llm, "LLM", lambda: Talk(told(FAILED, LONG, by="ROBOT")))
    got = api.ask("admin", "compare the failed runs and the average duration per robot of yesterday with last Monday")
    rows = got["data"]["rows"]
    assert {r["of"] for r in rows} >= {"failed runs", "average duration"} and all(r["period"] and r["name"].startswith("robot-") for r in rows), got
    assert any("compared_with" in r and "value_then" in r for r in rows) and "SELECT" not in json.dumps(got["data"]["rows"])
    said = routing.explain("compare the failed runs and the average duration per robot of yesterday with last Monday", "admin")
    assert "Side by side: failed runs, average duration" in said["text"] and "Compared with" in said["text"] and len(said["sources"]) == 2


def test_rows_without_a_split_and_a_figure_that_stands_alone():
    from supagent.light import several
    from supagent.light.reading import Reading

    def reading(name, every, **k):
        return Reading("", "", "", name, every=every, called=name, **{"adds": True, **k})
    w = several.Window(NOW - dt.timedelta(days=1), NOW, "yesterday")
    a, b = reading("a", {"": 4.0}), reading("b", {"": 2.0})
    plan = several.Plan(names=["a", "b"], by="", formulas=[("part", "A / B")])
    assert [(r["of"], r["value"]) for r in several.rows([a, b], plan, w, 9)] == [("a", 4.0), ("b", 2.0), ("part", 2.0)] and len(several.rows([a, b], plan, w, 1)) == 1
    c = reading("a", {"x": 4.0, "y": 1.0})
    got = several.rows([c, b], several.Plan(names=["a", "b"], by="HOST"), w, 9)
    assert [(r["of"], r["name"] if "name" in r else "") for r in got] == [("a", "x"), ("a", "y"), ("b", "b")]
    assert several.rows([reading("a", {}, adds=False, status="error")], several.Plan(names=["a"], by="HOST"), w, 9) == []


def test_the_names_are_counted_and_none_is_shown(data, app):  # noqa: F811
    from supagent.cli import supagent
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    before = finder.counted()
    apps, ends = [f"app{i}x" for i in range(25)], [f"part{j}_total" for j in range(12)]
    db.session.add_all([KObject(source_id=data.source, kind="metric", name=f"{a}_{e}", parent="") for a in apps for e in ends] + [KObject(source_id=data.source, kind="metric", name="alone_metric", parent="")])
    db.session.commit()
    try:
        got = finder.counted()
        assert got["metrics"] == before["metrics"] + 301 and got["first words of metrics that look like an application"] == 25 and got["metrics that differ by this first word only"] == 300
        assert got["metrics, once those are put together"] == got["metrics, different names"] - 300 + 12 and got["indices"] >= 1 and got["fields"] >= 1
        out = app.test_cli_runner().invoke(supagent, ["names"])
        assert out.exit_code == 0 and "metrics that differ by this first word only" in out.output and "app3x" not in out.output and "parcel" not in out.output, out.output
    finally:
        db.session.query(KObject).filter(KObject.source_id == data.source, KObject.name.like("app%x_part%")).delete(synchronize_session=False)
        db.session.query(KObject).filter(KObject.source_id == data.source, KObject.name == "alone_metric").delete(synchronize_session=False)
        db.session.commit()


# --------------------------------------------------------------------------- figures the team taught, in a longer question
def test_taught_figures_in_a_longer_question_need_no_llm(routes, data, monkeypatch):  # noqa: F811
    from tests.test_tools_api_0170 import FAILED as TAUGHT

    routes(TAUGHT, {"words": ["run time"], "ask": "index:parcel-runs", "calculate": "average", "field": "DURATION_S"}, {"words": ["odd thing"], "ask": "index:parcel-runs", "calculate": "count"})
    quiet = lambda: Talk(RuntimeError("never asked"))  # noqa: E731
    text, trace, agent = _ask(monkeypatch, "failed parcels and run time per robot yesterday", quiet())
    assert agent.calls == 0 and "| Robot | Failed parcels | Run time |" in text and "taught by the team" in agent.route["said"], text
    text, trace, agent = _ask(monkeypatch, "compare the failed parcels of yesterday with last Monday", quiet())
    assert agent.calls == 0 and "Monday 21 September" in text, text
    text, _t, agent = _ask(monkeypatch, "which robot has the least failed parcels and what is its run time yesterday?", quiet())
    assert agent.calls == 0 and "has the fewest" in text or "has the lowest" in text, text
    # one of them is known, the LLM reads the other one only
    llm = Talk(told(one("scans", only=["STATUS=SUCCESS"]), by="ROBOT"))
    text, _t, agent = _ask(monkeypatch, "failed parcels and scans that succeeded per robot yesterday", llm)
    assert agent.calls == 1 and "Failed parcels" in text and "Scans" in text, text
    # a condition it cannot have, a split it has not: the LLM reads the whole
    text, _t, agent = _ask(monkeypatch, "failed parcels and run time per colour yesterday", Talk(RuntimeError("away"), RuntimeError("away")))
    assert "robot" not in text.lower() or "colour" in text.lower()


def test_another_value_is_no_more_the_figure_of_the_team(routes, data, monkeypatch):  # noqa: F811
    from tests.test_tools_api_0170 import FAILED as TAUGHT

    routes(TAUGHT)
    quiet = Talk(RuntimeError("never asked"))
    first, trace, _agent = _ask(monkeypatch, "how many failed parcels yesterday?", quiet)
    assert first.startswith("Failed parcels, yesterday: **")
    text, _t, _agent = _ask(monkeypatch, "and the SUCCESS ones?", quiet, earlier=[Said(trace)])
    assert "Failed parcels" not in text and "SUCCESS" in text, text


def test_a_name_cut_from_one_source_is_read_again_for_the_others(data, monkeypatch):  # noqa: F811
    from supagent.light import measures

    real, asked = measures.read_each, []

    def cut(username, items, seconds):
        got = real(username, items, seconds)
        asked.append([how.get("among") for _i, _b, how, _s, _u in items])
        if len(asked) == 1:                                    # the second figure holds its first names only
            got[1] = dataclasses.replace(got[1], every=dict(list(got[1].every.items())[:1]), full=False)
        return got
    monkeypatch.setattr(measures, "read_each", cut)
    text, _t, _agent = _ask(monkeypatch, "failed runs and average duration per robot yesterday", Talk(told(FAILED, LONG, by="ROBOT")))
    assert len(asked) == 2 and asked[1][0]["ROBOT"] and "\u2013" not in text.split("| Robot |")[1].split("Source")[0], text


def test_a_known_figure_the_form_forgot_is_put_back(data):  # noqa: F811
    from supagent.light import several

    known = [several.Known((data.index.id, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "title": "Failed parcels"}), "Failed parcels", "counted")]
    q = "failed parcels and scans that succeeded yesterday"
    llm = Talk(told(one("scans", only=["STATUS=SUCCESS"]), one("failed parcels", source="none")))
    measures, plan, lost = fill(data, llm, q, known)
    assert plan.names == ["scans", "Failed parcels"] and lost == [] and measures[1][0] == known[0].measure
    assert measures[0][0][2]["only"] == [["STATUS", "=", ["SUCCESS"]]]                       # "failed" belongs to the other one
    # said in its own form: once
    measures, plan, _l = fill(data, Talk(told(one("failed", only=["STATUS=FAILED"]), one("scans", only=["STATUS=SUCCESS"]))), q, known)
    assert plan.names == ["failed", "scans"]


def test_events_of_a_counter_are_whole_numbers():
    from supagent.light.measures import _event

    assert [_event(v) for v in (811.6, 12.4, 9.98, 2.03, 2.4, 0.4, 0.0)] == [812.0, 12.0, 10.0, 2.0, 2.4, 0.4, 0.0]


def test_a_date_of_pandas_is_a_date_like_the_others():
    """A Superset chart of a source read by whole days was "not read": the date of its last record came as pandas writes it."""
    import datetime as dt

    import pandas as pd

    from supagent.light.reading import Reading, _moment, whole_days
    from supagent.light.window import Window

    last, first, now = _moment(pd.Timestamp("2026-09-23 00:00")), _moment(pd.Timestamp("2026-09-01", tz="UTC")), dt.datetime(2026, 9, 24, 14)
    assert type(last) is dt.datetime and first == dt.datetime(2026, 9, 1) and _moment(pd.NaT) is None
    w = Window(now - dt.timedelta(days=1), now, "last 24 hours")
    got = whole_days(Reading("superset", "1", "Desk", "PnL"), w, first, last, now, lambda a, b: False, lambda b: last)
    assert (got.start, got.end) == (dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24))


@pytest.mark.parametrize("q, some", [("killed jobs and failed jobs per region yesterday", ["killed jobs", "failed jobs"]), ("orders and cancelled orders by country", ["orders", "cancelled orders"]), ("cancelled orders and orders", ["cancelled orders", "orders"]),
                                     ("killed and failed jobs per region", 1), ("failed jobs on srv-1 and failed jobs on srv-2", 1), ("in the runs-jobs index, failed jobs yesterday", 1), ("failed jobs, in the jobs index", 1), ("jobs that failed, for the jobs of the night", 1),
                                     ("failed jobs and the application with the most failed jobs", 1), ("in prometheus, failed jobs", 1)])
def test_the_word_said_again_with_another_value_is_another_figure(q, some):
    from supagent.light import finder, several

    ix = NS(said_values={finder.stem(w) for w in ("failed", "killed", "cancelled")})
    got = [p for p, _w in several.parts(q, ["srv-1", "srv-2"], ix, lambda t: [w for w in finder.words_of(t) if w not in ("yesterday", "most", "night", "application", "region", "country", "index", "prometheus", "prometheu")])]
    assert got == some if isinstance(some, list) else len(got) == some, got


# --------------------------------------------------------------------------- what 16 questions never asked before showed
def test_a_word_that_calculates_is_no_value(data):  # noqa: F811
    from supagent.light import asking

    card = asking.Card("S1", "index", 1, "runs", 1, fields={"LINE": "word"}, values={"LINE": ["RATES", "CREDIT"]})
    form = {"measure": (1, [], {"agg": "count", "only": []}), "only": [], "card": card}
    old = asking.finder.index().said_values
    asking.finder.index().said_values = old | {"rate", "credit"}
    try:
        assert asking.unsaid("which application has the highest failure rate?", [form]) == {} and asking.unsaid("failures of the credit line", [form]) == {"credit": [("LINE", "CREDIT")]}
        assert asking.unsaid("failures of RATES", [form]) == {"rate": [("LINE", "RATES")]}
    finally:
        asking.finder.index().said_values = old


def test_the_difference_of_two_figures_and_of_two_dates():
    from supagent.light import several

    names = ["orders", "returns"]
    assert several.implied("difference between orders and returns by country last week", [1, 2], names) == [("orders - returns", "A - B")] == several.implied("\u00e9cart entre les commandes et les retours hier", [1, 2], names)
    assert several.implied("difference between last week and this week in orders and returns", [1, 2], names) == [] == several.implied("diff\u00e9rence entre hier et aujourd'hui", [1, 2], names)


@pytest.mark.parametrize("q, n", [("top 5 servers by failed runs", 5), ("the 3 worst robots", 3), ("the 10 servers with the most failures", 10), ("les 4 serveurs qui ont le plus d'\u00e9checs", 4), ("failures of the last 5 days", 0), ("first runs", 0)])
def test_how_many_lines_are_asked(q, n):
    from supagent.light import several

    assert several.top_of(q) == n and several.again(several.Plan(top=n).kept()).top == n


def test_things_ranked_by_a_figure_are_the_lines(data, monkeypatch):  # noqa: F811
    from supagent.light.agent import LightAgent

    split = lambda q: LightAgent._split(q, [])  # noqa: E731
    assert split("top 2 robots by failed parcels") == ["robots"] and split("top 5 users by number of jobs") == ["users"]
    assert split("top 5 servers by failed runs") == ["servers"] and split("top 5 servers by cpu") == ["servers"] and split("servers by region") == ["region"]
    assert split("failed runs by robot") == ["robot"] and split("failures ranked by failed runs") == []


def test_a_rank_is_no_figure_that_nobody_holds(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "top 2 robots by failed runs and their average duration yesterday", Talk(told(one("top 2 servers", source="none"), FAILED, LONG, by="ROBOT")))
    assert "Not answered" not in text and text.count("| robot-") == 2 and "more in the details" in text, text


def test_who_lost_the_most_is_the_lowest_total():
    from supagent.light import several

    def of(q, name, agg="min"):
        m = (1, ["DESK"], {"agg": agg})
        return several.lost_most(q, m, name), m[2]["agg"], bool(m[2].get("lowest"))
    assert of("which desk lost the most money yesterday?", "PNL_TOTAL") == (True, "sum", True) == of("quel desk a perdu le plus hier ?", "PNL_TOTAL", "max") == of("the worst P&L by desk", "DAILY_PNL")
    assert of("which server lost the most packets?", "packets_dropped_total", "sum") == (False, "sum", False) == of("which desk made the most money?", "PNL_TOTAL", "sum")
    assert of("the minimum pnl of the desk that lost the most", "PNL_TOTAL") == (True, "min", True)


def test_a_weekday_that_is_the_first_date_is_the_one_before():
    from supagent.light import several

    now = dt.datetime(2026, 9, 24, 23, 30)                     # a Thursday
    two = several.dates("compare failed jobs of A and B yesterday and last Wednesday", now)
    assert (two.window.start.day, two.other.start.day) == (23, 16) and several.dates("compare the jobs of yesterday with yesterday", now) is None


def test_a_day_without_any_is_a_zero(data, monkeypatch):  # noqa: F811
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    r = Reading("data", "", "", "x", every={"2026-09-20": 3.0}, adds=True, window=Window(dt.datetime(2026, 9, 18), dt.datetime(2026, 9, 24), "last days"))
    columns, shown, _a = several.side_by_side([r], several.Plan(["failed steps"], "@day"))
    assert sorted(shown) == ["2026-09-18", "2026-09-19", "2026-09-20"] and columns[0].value("2026-09-18") == 0.0      # nothing said after the last one


def test_two_things_and_a_taught_figure_are_both_read(routes, data, monkeypatch):  # noqa: F811
    from tests.test_tools_api_0170 import FAILED as TAUGHT

    routes(TAUGHT)
    never = lambda: Talk(RuntimeError("never asked"))  # noqa: E731
    text, _t, _a = _ask(monkeypatch, "compare failed parcels of robot-1 and robot-3 yesterday", never())
    assert "robot-1" in text and "robot-3" in text, text
    text, _t, _a = _ask(monkeypatch, "failed parcels of robot-1 and robot-3 yesterday and last Monday, compared", never())
    assert "robot-1" in text and "robot-3" in text and "Monday 21 September" in text, text


def test_two_values_compared_have_a_line_each(data, monkeypatch):  # noqa: F811
    from tests.test_asking_0150 import form

    llm = Talk(form(source="S1", calculate="count", only=["ROBOT=robot-1|robot-3"]))
    text, _t, _a = _ask(monkeypatch, "compare the runs of robot-1 and robot-3 yesterday", llm)
    assert "robot-1" in text and "robot-3" in text and "|" in text, text


def test_another_version_chooses_again(ctx, monkeypatch):
    import supagent
    from supagent.light import known

    before = known.stamp()
    monkeypatch.setattr(supagent, "__version__", "9.9.9")
    assert known.stamp() != before and known.stamp().startswith("9.9.9|")


def test_by_a_value_and_by_day_puts_the_values_side_by_side(data, monkeypatch):  # noqa: F811
    one_ = Talk(told(one("runs", only=[]), by="ROBOT"))
    text, _t, _a = _ask(monkeypatch, "number of runs by robot and by day over the last 3 days", one_)
    assert "| Day | robot-1 | robot-2 | robot-3 |" in text and "| Tue 22/09 | 240 | 240 | 240 |" in text, text
    text, _t, _a = _ask(monkeypatch, "runs of robot-1 and robot-3 by day over the last 3 days", Talk(told(one("runs", only=[]))))
    assert "robot-1 | robot-3 |" in text, text


def test_the_columns_of_a_question_by_day_are_few_and_known(monkeypatch, ctx):
    from supagent.light import several

    plan = several.Plan(["runs"], "@day")
    got, said = several.beside([(1, ["ROBOT"], {"agg": "count", "among": {"ROBOT": ["a", "b"]}, "only": [["ROBOT", "=", ["a", "b"]], ["STATUS", "=", ["FAILED"]]]})], plan, False)
    assert plan.names == ["a", "b"] and not said and [m[2]["among"] for m in got] == [{"ROBOT": ["a"]}, {"ROBOT": ["b"]}] and got[0][2]["only"] == [["STATUS", "=", ["FAILED"]]] and got[0][1] == []
    plan = several.Plan(["runs"], "@day")
    got, said = several.beside([(987654, ["ERROR_CATEGORY"], {"agg": "count"})], plan, False)
    assert len(got) == 1 and plan.names == ["runs"] and "One line per day, without a column for each error category" in said
    two = [(1, ["ROBOT"], {"agg": "count"}), (2, [], {"agg": "count"})]
    assert several.beside(two, plan, True)[0] is two and "Une ligne par jour" in several.beside(two, plan, True)[1] and several.beside([(1, [], {})], plan, False)[1] == ""


def test_a_part_of_in_french_is_two_figures(data):  # noqa: F811
    from supagent.light import finder, several
    from supagent.light.agent import LightAgent

    ix = finder.index()
    cut = lambda q: [p for p, _w in several.parts(q, [], ix, LightAgent._own_words)]  # noqa: E731
    assert len(cut("part des retours sur les commandes par pays")) == 2 and len(cut("la part des serveurs")) == 1 == len(cut("the spare part of the robot"))
    got = cut("top 5 servers by failed jobs and their CPU yesterday")
    assert len(got) == 2 and got[0].startswith("failed jobs") and "cpu" in got[1], got


def test_another_date_without_data_is_said():
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    now, then = Window(dt.datetime(2026, 9, 1), dt.datetime(2026, 9, 24), "this month"), Window(dt.datetime(2026, 8, 1), dt.datetime(2026, 8, 24), "last month")
    r, s_ = (Reading("data", "", "", "x", every=e, adds=False, window=w) for e, w in (({"DE": 3.5, "FR": 2.0}, now), ({}, then)))
    text, _t = several.answer([r, s_], several.Plan(["order value"], "COUNTRY", other=then), now, "order value by country this month and last month", False)
    assert "**Nothing to compare with**: no data for order value, last month." in text
    s_.every = {"DE": 1.0}
    assert "Nothing to compare" not in several.answer([r, s_], several.Plan(["order value"], "COUNTRY", other=then), now, "order value by country this month and last month", False)[0]


def test_a_word_in_capitals_that_a_metric_has_is_no_unknown_name(data):  # noqa: F811
    from supagent.light import finder
    from supagent.light.agent import LightAgent

    ix = finder.index()
    assert LightAgent._not_known("number of CONVEYOR stops", {}, ix) == [] and LightAgent._not_known("number of ZZTOP stops", {}, ix) == ["ZZTOP"]


@pytest.mark.parametrize("q, unit, held, got", [
    ("is there a server with more than 80% memory now?", "percentunit", (), (">", 0.8, "80%")), ("servers under 10% of free disk", "percent", (), ("<", 10.0, "10%")),
    ("applications with more than 100 failed jobs yesterday", None, ("fail", "job"), (">", 100.0, "100")), ("applications with at least 1,000 failed jobs", None, ("fail", "job"), (">=", 1000.0, "1,000")),
    ("les serveurs avec au plus 5 jobs", None, ("job",), ("<=", 5.0, "5")), ("robots above 100 yesterday", None, (), (">", 100.0, "100")),
    ("jobs with more than 5 retries by application", None, ("job",), None), ("jobs of more than one hour", None, ("job",), None), ("failed jobs yesterday", None, ("job",), None),
    ("above 80% and below 90%", "percent", (), None), ("more than 80% failed", None, ("fail",), None)])
def test_a_limit_said_of_the_figure_itself(q, unit, held, got):
    from supagent.light import asking

    assert asking.value_limit(q, unit, held) == got


def test_only_what_is_over_the_limit_is_listed():
    from supagent.light import asking, say
    from supagent.light.reading import Line, Reading

    w = NS(label="last hour")
    r = Reading("metric", "", "", "Memory usage by node", unit="percent", lines=[Line("srv-1", 46.0, usual=45.0), Line("srv-2", 91.0), Line("srv-3", 85.0)])
    r.every = {"srv-1": 46.0, "srv-2": 91.0, "srv-3": 85.0, "srv-4": 81.0, "srv-5": 10.0}
    text = say.asked([r], w, False, limit=(">", 80.0, "80%"))
    assert text.startswith("**3 of the 5** are above 80%.") and "| srv-4 | 81" in text and "srv-1" not in text and text.index("srv-2") < text.index("srv-3") < text.index("srv-4"), text
    assert say.asked([r], w, False, limit=(">", 95.0, "95%")) == "**None of the 5** is above 95%: the highest is **srv-2**, **91%**."
    assert "**Aucun des 5** n\u2019est en dessous de 5% : le plus bas est **srv-5**" in say.asked([r], w, True, limit=("<", 5.0, "5%")) and "**1 sur 5** est" in say.asked([r], w, True, limit=("<=", 10.0, "10%"))
    one_ = Reading("metric", "", "", "Memory usage, srv-1", unit="percent", lines=[Line("srv-1", 46.0)])
    assert say.asked([one_], w, False, limit=(">", 80.0, "80%")).startswith("**No**, not above 80%.") and say.asked([one_], w, True, limit=("<", 80.0, "80%")).startswith("**Oui**, en dessous de 80%.")
    assert [asking.within(v, (op, 5.0, "")) for v, op in ((5.0, ">"), (5.0, ">="), (5.0, "<"), (5.0, "<="), (None, "<"))] == [False, True, False, True, False]


def test_a_limit_in_a_table_of_several_figures():
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday")
    some = [Reading("data", "", "", "failed jobs", called="failed jobs", every={"a": 30.0, "b": 4.0, "c": 25.0}, adds=True, window=w), Reading("data", "", "", "CPU", called="CPU usage", unit="percent", every={"a": 50.0, "b": 95.0, "c": 20.0}, window=w)]
    plan = several.Plan(["failed jobs", "CPU usage"], "node")
    text, _t = several.answer(some, plan, w, "servers with more than 20 failed jobs and their CPU yesterday", False)
    assert text.startswith("**2 of the 3** are above 20 (failed jobs).") and "| b |" not in text and "| a | 30 | 50" in text and plan.limited, text
    text, _t = several.answer(some, several.Plan(["failed jobs", "CPU usage"], "node"), w, "servers with more than 99% CPU and their failed jobs", False)
    assert "**None of the 3** is above 99% (CPU usage): the highest is **b**, **95%**." in text, text


def test_a_question_with_a_limit_on_the_figure(data, monkeypatch):  # noqa: F811
    from tests.test_asking_0150 import form

    ask = lambda q: _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")))[0]  # noqa: E731
    text = ask("robots with more than 1000 failed parcel runs yesterday")
    assert text.startswith("**None of the 3** is above 1000: the highest is") and "Not limited" not in text, text
    text = ask("robots with more than 20 failed parcel runs yesterday")
    assert text.startswith("**3 of the 3** are above 20.") and "| robot-1 |" in text, text


def test_yesterday_and_the_day_before_are_two_dates():
    from supagent.light import several

    now = dt.datetime(2026, 9, 24, 23, 30)
    days = lambda q: (lambda two: two and (two.window.start.day, two.other.start.day))(several.dates(q, now))  # noqa: E731
    assert days("nombre de jobs par statut hier et avant-hier") == (23, 22) == days("jobs by status yesterday and the day before yesterday") == days("jobs by status yesterday and the day before")
    assert days("failed jobs today and yesterday") == (24, 23) and days("failed jobs this week and last week") == (21, 14) and days("failed jobs between Monday and Wednesday") is None
    assert days("failed jobs of yesterday and the cpu") is None


def test_who_moved_the_most_is_said_with_its_change():
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    now, then = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday"), Window(dt.datetime(2026, 9, 22), dt.datetime(2026, 9, 23), "the day before")
    some = [Reading("data", "", "", "x", called="failed jobs", every=e, adds=True, window=w) for e, w in (({"a": 2117.0, "b": 426.0, "c": 3.0, "d": 90.0}, now), ({"a": 2038.0, "b": 373.0, "c": 1.0, "d": 100.0}, then))]
    said = lambda q, french=False: several.answer(some, several.Plan(["failed jobs"], "APP", other=then), now, q, french)[0]  # noqa: E731
    text = said("which application had the biggest increase of failed jobs yesterday compared with the day before?")
    assert text.startswith("**a** has the biggest increase of failed jobs: **+79**, from 2,038 (the day before) to 2,117. In proportion, **b**: +14%."), text
    assert said("which application dropped the most?").startswith("**d** has the biggest decrease of failed jobs: **\u221210**, from 100") and "a la plus forte hausse" in said("quelle application augmente le plus ?", True)


def test_a_median_is_a_median(data, monkeypatch):  # noqa: F811
    from supagent.light import finder
    from tests.test_asking_0150 import form

    text, _t, _a = _ask(monkeypatch, "median duration of the parcel runs yesterday", Talk(form(source="S1", calculate="median", field="duration_s")))
    assert "median of duration_s" in text.lower(), text
    assert finder.words_of("total running time of the jobs") == finder.words_of("total duration of the jobs") and "duration" in finder.others("temp") and "open" in finder.others(finder.stem("ouverts"))


def test_hours_are_not_asked_of_dates_without_hours():
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 22), dt.datetime(2026, 9, 24), "last 2 days")
    r = Reading("data", "", "", "trades", called="trades", every={"2026-09-22 00:00": 795.0, "2026-09-23 00:00": 700.0}, adds=True, window=w, days="22/09 to 23/09")
    text, _t = several.answer([r], several.Plan(["trades"], "@hour"), w, "trades per hour the last 2 days", False)
    assert text.startswith("The dates of this source have no hours: one line per day.") and "| Tue 22/09 | 795 |" in text and "00:00" not in text, text


def test_a_word_of_the_field_of_one_figure_does_not_limit_the_other(ctx):
    from supagent.light import asking, several

    card = asking.Card("S1", "index", 1, "returns", 1, fields={"REFUND_EUR": "number", "STATUS": "word", "REASON": "word"}, idents={"REFUND_EUR": 2, "STATUS": 3, "REASON": 4}, values={"STATUS": ["REFUNDED", "OPEN"], "REASON": ["SIZE"]})
    fig = lambda name, calc, field="": {"name": name, "source": "S1", "calculate": calc, "field": field, "only": ["STATUS=REFUNDED"]}  # noqa: E731
    got = {"figures": [fig("refund amount", "sum", "REFUND_EUR"), fig("number of returns", "count")], "by": "REASON"}
    (made, _plan, _lost), _w = several._checked(got, "refund amount and number of returns by reason last week", [card], {}, ["reason"], [])
    assert [m[2]["only"] for m, _c in made] == [[["STATUS", "=", ["REFUNDED"]]], []]
    (made, _plan, _lost), _w = several._checked(got, "number of refunded returns by reason and their refund amount", [card], {}, ["reason"], [])
    assert all(m[2]["only"] for m, _c in made)


def test_by_reason_asks_for_no_explanation():
    import re

    from supagent.light import agent

    for q in ("number of returns by reason last week", "nombre de retours par raison", "failures per cause"):
        assert not agent.WHY.search(q) and not re.search(agent.EXPLAINS, q)
    assert agent.WHY.search("what is the reason of the failures") and re.search(agent.EXPLAINS, "the cause of the delay")


def test_a_split_does_not_take_the_next_figure(data):  # noqa: F811
    from supagent.light import finder, several
    from supagent.light.agent import LightAgent

    got = [p for p, _w in several.parts("combien de tickets par \u00e9quipe et leur temps moyen de r\u00e9solution ?", [], finder.index(), LightAgent._own_words)]
    assert len(got) == 2 and "resolution" in got[1], got


def test_a_split_that_nothing_has_gives_no_other_figure(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "top 5 drivers by number of parcel runs yesterday", Talk(told(one("runs", source="none"))))
    assert "drivers" in text and "| " not in text and "**" in text, text


def test_the_week_before_the_same_day_and_no_per_day_in_a_name(data, monkeypatch):  # noqa: F811
    from supagent.light import several

    now = dt.datetime(2026, 9, 24, 23, 30)
    two = several.dates("notional of cancelled trades yesterday and the week before the same day", now)
    assert (two.window.start.day, two.other.start.day) == (23, 16)
    text, _t, _a = _ask(monkeypatch, "parcel runs per day the last 3 days", Talk(told(one("parcel runs per day"))))
    assert "| Day | Parcel runs |" in text, text


def test_each_hour_has_one_line_and_after_the_last_record_nothing_is_known():
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 23, 6), "this night")
    a = Reading("data", "", "", "x", called="runs", every={"2026-09-23 00:00": 3.0, "2026-09-23 02:00": 5.0, "2026-09-23 05:00": 1.0}, adds=True, window=w)
    b = Reading("data", "", "", "y", called="parcels", every={"2026-09-23 00:00": 9.0, "2026-09-23 01:00": 8.0}, adds=True, window=w, until="2026-09-23 02:40")
    text, _t = several.answer([a, b], several.Plan(["runs", "parcels"], "@hour"), w, "runs and parcels per hour", False)
    rows = [x for x in text.splitlines() if x.startswith("| Wed")]
    assert rows == ["| Wed 23/09 00:00 | 3 | 9 |", "| Wed 23/09 01:00 | 0 | 8 |", "| Wed 23/09 02:00 | 5 | 0 |", "| Wed 23/09 03:00 | 0 | \u2013 |", "| Wed 23/09 04:00 | 0 | \u2013 |", "| Wed 23/09 05:00 | 1 | \u2013 |"], text
    assert "Parcels: **17** in all; highest **Wed 23/09 00:00** (9), lowest **Wed 23/09 02:00** (0)." in text


def test_the_longest_is_not_asked_of_a_histogram(monkeypatch, ctx):
    from supagent.light import asking, several

    bucket = asking.Card("S1", "metric", 1, "job_duration_seconds_bucket", 1, text="S1 metric job_duration_seconds_bucket")
    index = asking.Card("S2", "index", 2, "runs", 1, text="S2 index runs", fields={"DURATION_S": "number"})
    monkeypatch.setattr(asking, "cards", lambda *_a, **_k: [bucket, index])
    names = lambda q: [(c.key, c.name) for c in several.gather((q, ["duration"]), [], {1}, lambda _d: True)]  # noqa: E731
    assert names("average and maximum duration of the runs") == [("S1", "runs")] and [n for _k, n in names("average duration of the runs")] == ["job_duration_seconds_bucket", "runs"]
    index.fields = {"SIZE": "number"}
    assert len(names("longest duration of the runs")) == 2


def test_half_of_a_question_is_never_answered_in_silence(data, monkeypatch):  # noqa: F811
    from tests.test_asking_0150 import form

    average = form(source="S1", calculate="average", field="duration_s")
    text, _t, _a = _ask(monkeypatch, "average and maximum duration of the parcel runs yesterday", Talk(average))
    assert "**Not answered: \u201cmaximum duration" in text and "**Average duration**" in text, text
    text, _t, agent = _ask(monkeypatch, "average and maximum duration of the parcel runs yesterday", Talk(told(one("x", source="none"))))
    assert "duration" in text and "parcel-runs" in text and " s" not in text and not agent.read, text                 # none says it: no other figure instead


def test_what_was_right_the_first_time_is_kept(ctx, monkeypatch):
    from supagent.light import several

    mine = ((1, [], {"agg": "count", "only": []}), None)
    turns = iter([(([mine], several.Plan(["x"]), []), "one: is not right"), (None, "broken")])
    monkeypatch.setattr(several, "_checked", lambda *_a: next(turns))
    llm = NS(form=lambda *_a: told(one("x")), last_usage=None, timeout=1)
    monkeypatch.setattr("supagent.llm.bounded", lambda *_a: __import__("contextlib").nullcontext())
    assert several.fill(llm, "q", [], [], [], "", [])[0] == [mine]


def test_the_field_the_question_names_is_on_the_card(data):  # noqa: F811
    from supagent.light import asking
    from supagent.models import KObject

    o = asking.db.session.query(KObject).filter_by(kind="index", name="parcel-runs").first()
    fields = lambda words: asking._card("S3", o, {f for f in ("ROBOT", "STATUS")}, [], words, set()).text.split("fields: ")[1].split("; ")[0].upper()  # noqa: E731
    assert fields({"parcel", "run", "duration"}).startswith("DURATION_S") and not fields({"parcel", "run"}).startswith("DURATION_S")


@pytest.mark.parametrize("q, kept, said", [("pools with more than 90 killed jobs yesterday", "pools with killed jobs yesterday", "more than 90"), ("orders above 5,000 EUR", "orders", "above 5,000 eur"), ("jobs longer than one hour by pool", "jobs by pool", "longer than one hour")])
def test_a_word_after_the_number_is_no_unit(q, kept, said):
    from supagent.light import asking

    assert asking.without_limit(q) == kept and asking.limits_said(q) == said


def test_who_has_none(data, monkeypatch):  # noqa: F811
    from supagent.light import say, several
    from supagent.light.reading import Reading
    from tests.test_asking_0150 import form

    text, _t, _a = _ask(monkeypatch, "which robots have no failed parcel run yesterday?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")))
    assert text.startswith("**All 3 have some**, yesterday: the fewest is **robot-"), text
    r = Reading("data", "", "", "x", every={"A": 3.0, "b": 0.0}, adds=True)
    assert say.without(r, ["a", "B", "C"], NS(label="hier"), True) == "**2 sur 3** sans aucun, hier : **B**, **C**."
    for q in ("which servers did not run", "quelles applications n'ont pas d'erreur", "quels serveurs sans echec", "which robots without any stop", "which applications have no failed job today", "what desks had zero trades",
              "quelles applications n'ont pas eu d'erreur hier ?", "which servers have not run today"):
        assert several.who_has_none(q) is not None, q
    assert several.who_has_none("which applications have no failed job except RISK") == "failed job"


@pytest.mark.parametrize("q, value", [
    ("orders by country yesterday without the test orders", "TEST"), ("commandes par canal hier sans les commandes de test", "TEST"), ("failed jobs by application yesterday without RISK", "RISK"),
    ("number of jobs by application without the failed ones", "FAILED"), ("which channel had the most orders without test orders?", "TEST"), ("which applications had errors yesterday without RISK?", "RISK"),
    ("which robots failed", "FAILED"), ("jobs with notional above 5", "FAILED"), ("orders without any test order", "TEST"), ("quels canaux ont vendu hier sans les commandes de test ?", "TEST"),
    ("which countries had orders yesterday without the test ones", "TEST"), ("how many jobs with no error by application", "ERROR")])
def test_leaving_something_out_is_never_turned_into_counting_it_alone(q, value):
    """Found before the release: "without the test orders" counted the test orders alone."""
    from supagent.light import several

    m = (1, ["X"], {"agg": "count", "only": [["C", "!=", [value]]]})
    several.positive(q, m)
    assert m[2]["only"] == [["C", "!=", [value]]] and several.who_has_none(q) is None


def test_the_part_of_each_in_the_total(ctx):
    from supagent.light import asking, several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    card = asking.Card("S1", "index", 1, "runs", 1, fields={"STATUS": "word", "CATEGORY": "word"}, idents={"STATUS": 3, "CATEGORY": 4}, values={"STATUS": ["FAILED", "OK"], "CATEGORY": ["DATA"]})
    fig = lambda name, only: {"name": name, "source": "S1", "calculate": "count", "field": "", "only": only}  # noqa: E731
    got = {"figures": [fig("failures by category", ["STATUS=FAILED"]), fig("total runs", [])], "by": "CATEGORY", "compute": [{"name": "x", "formula": "100 * A / B"}]}
    q = "top 3 error categories this week and their part of the failures"
    (made, plan, _lost), _w = several._checked(got, q, [card], {}, ["category"], [])
    assert len(made) == 1 and plan.names == ["failures"] and plan.share and several.again(plan.kept()).share and not plan.formulas and several.asked_several(q, None, [], "")
    w = Window(dt.datetime(2026, 9, 21), dt.datetime(2026, 9, 24), "this week")
    a, b = (Reading("data", "", "", "x", called="failures", every=e, adds=True, window=w) for e in ({"DATA": 30.0, "INFRA": 10.0}, {"DATA": 5.0, "INFRA": 5.0}))
    text, _t = several.answer([a], plan, w, q, False)
    assert text.startswith("**DATA** has the highest part of all failures: **75%**; failures 30.") and "| INFRA | 25% | 10 |" in text, text
    plan.other = Window(dt.datetime(2026, 9, 14), dt.datetime(2026, 9, 17), "last week")
    assert "+25 pts" in several.answer([a, b], plan, w, q, False)[0]


def test_question_words_and_dates_are_no_figure():
    from supagent.light import several

    assert all(several.no_figure(x) for x in ("lesquels", "which ones", "one hour ago", "top 5 servers", "hier", "their share of the total", "leur part du total")) and not any(several.no_figure(x) for x in ("failed jobs", "the amount", ""))


def test_no_error_is_not_the_number_of_the_others():
    from supagent.light import several

    m = (1, ["APP"], {"agg": "distinct", "only": [["STATUS", "!=", ["FAILED"]], ["CHANNEL", "!=", ["TEST"]]]})
    several.positive("quelles applications n'ont pas eu d'erreur hier ?", m)
    assert m[2] == {"agg": "count", "only": [["STATUS", "=", ["FAILED"]], ["CHANNEL", "!=", ["TEST"]]]}
    same = (1, ["APP"], {"agg": "distinct", "only": [["STATUS", "!=", ["FAILED"]]]})
    several.positive("applications not failed", same)
    several.positive("robots without error", (1, ["APP"], "avg"))
    assert same[2]["agg"] == "distinct"


def test_the_rules_are_shown_in_the_notation_of_the_form():
    """Seen: the rule CHANNEL <> 'TEST' copied with its quotes into the JSON of the form, which a local model then never closed."""
    from supagent.light import asking

    assert asking.as_form(["- Orders: CHANNEL <> 'TEST' and STATUS = 'IN PROGRESS'"]) == ["- Orders: CHANNEL!=TEST and STATUS=IN PROGRESS"]
    assert asking.as_form(["- Revenue: STATUS IN ('PAID', 'DELIVERED'), KIND not in (\"A\",\"B\")", 'the "late" ones']) == ["- Revenue: STATUS=PAID|DELIVERED, KIND!=A|B", 'the "late" ones']
    assert asking.as_form(["- Not a rule: the team's own (a > 5)"]) == ["- Not a rule: the team's own (a > 5)"]


def test_a_slow_llm_is_waited_for_and_never_asked_twice(data, monkeypatch):  # noqa: F811
    """Measured on 870 forms: one try in thirteen was stopped at 25 s and asked again, on a server that other people had made slow."""
    from supagent.llm import LLMError

    late, q = LLMError("LLM x: no answer within 90 s"), "failed runs and average duration by robot yesterday"
    llm = Talk(late, told(FAILED, LONG, by="ROBOT"))
    with pytest.raises(LLMError):
        fill(data, llm)
    assert len(llm.answers) == 1                                # (the second answer was never asked for)
    text, _t, agent = _ask(monkeypatch, q, Talk(late, "never asked"))
    assert text.startswith("**The LLM did not answer in time**") and "found no" not in text and "did not answer in time" in agent.route["said"], text


def test_a_form_that_never_ends_is_asked_again_shorter(data):  # noqa: F811
    """A model that got lost is known by its length, not by the clock."""
    right = told(FAILED, LONG, by="ROBOT")

    class Lost(Talk):
        def form(self, messages, tool, tokens, example=""):
            self.seen = getattr(self, "seen", []) + [(messages[-1]["content"], tokens)]
            self.last_finish = "length" if len(self.seen) == 1 else "stop"
            return super().form(messages, tool, tokens, example)
    llm = Lost({"content": '{"figures":[{"name":"failed failed failed'}, right)
    assert len(fill(data, llm)[0]) == 2
    (first, a), (second, b) = llm.seen
    assert a == b <= 400 and second.startswith(first) and "nothing else" in second      # the same question, and no broken form given back to it


def test_the_form_has_the_time_that_is_left(data, monkeypatch):  # noqa: F811
    """A program that must answer in 50 s, or a person who waits: the first try has it all, and what is read afterwards has its share."""
    from types import SimpleNamespace as NS

    from supagent.light import several

    class Timed(Talk):
        def form(self, *a, **k):
            self.had = getattr(self, "had", []) + [self.cfg.timeout]
            return super().form(*a, **k)
    for seconds, most in ((None, several.SECONDS), (31.0, 31.0), (1.0, 5.0)):
        llm = Timed(told(FAILED, LONG, by="ROBOT"))
        llm.cfg = NS(timeout=900)
        several.fill(llm, "failed runs and average duration by robot yesterday", cards(data), [], [], "yesterday", [], **({} if seconds is None else {"seconds": seconds}))
        assert most - 2 < llm.had[0] <= most and llm.cfg.timeout == 900


def test_the_source_line_of_a_metric_says_of_whom():
    from supagent.light import say
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday")
    a, b = (Reading("metric", "", "Prometheus", "runs_total, total over the period", of=of) for of in ("application = RISK", ""))
    line = say.sources([a, b], w, False)
    assert "runs_total, total over the period, application = RISK (Prometheus)" in line and "runs_total, total over the period (Prometheus)" in line, line


def test_several_figures_in_the_chat_itself(data, monkeypatch):  # noqa: F811
    """Seen in the browser only: the time of the last step and the text of the figures had one name, and only the chat asks for steps."""
    from superset.extensions import db

    from supagent import runner
    from supagent.light import agent as A
    from supagent.models import Conversation, Message

    real = A.LightAgent
    monkeypatch.setattr(A, "LightAgent", lambda *a, **k: real("admin", **{**k, "llm": Talk(told(FAILED, LONG, by="ROBOT"))}))
    from superset.extensions import security_manager

    c = Conversation(user_id=security_manager.find_user("admin").id, title="t")
    db.session.add(c)
    db.session.flush()
    db.session.add(Message(conversation_id=c.id, role="user", content="failed runs and average duration by robot yesterday", status="done"))
    db.session.flush()
    m = Message(conversation_id=c.id, role="assistant", content="", status="pending")
    db.session.add(m)
    db.session.commit()
    mid = m.id
    assert runner.run_answer(mid)
    m = db.session.get(Message, mid)
    assert m.status == "done" and "| Robot |" in m.content and "could not answer" not in m.content and m.results[0]["rows"], (m.status, m.content)


def test_no_value_of_the_agent_takes_the_name_of_a_method_or_of_another_value():
    import ast
    import inspect

    from supagent.light import agent as A

    tree = next(n for n in ast.parse(inspect.getsource(A)).body if isinstance(n, ast.ClassDef) and n.name == "LightAgent")
    methods = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    init = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")

    def names(node):
        for t in ast.walk(node):
            if isinstance(t, ast.Attribute) and isinstance(t.ctx, ast.Store) and isinstance(t.value, ast.Name) and t.value.id == "self":
                yield t.attr
    first = list(names(init))
    assert not set(names(tree)) & methods
    assert sorted(first) == sorted(set(first)), sorted({n for n in first if first.count(n) > 1})


def test_what_the_team_taught_is_told_with_a_question_about_several_figures(data, routes, monkeypatch):  # noqa: F811
    """Seen: failed runs taught with two statuses, and "the ratio of failed nightly runs to all the runs" counted FAILED alone."""
    from supagent.light import routing

    routes({"words": ["failed runs"], "ask": "index:parcel-runs", "calculate": "count", "only": ["STATUS=FAILED|SUCCESS"]},
           {"words": ["weather"], "ask": "index:parcel-runs", "calculate": "count"})
    assert [r.words for r in routing.said_in("ratio of failed parcel runs to all parcel runs")] == [["failed runs"]]
    assert routing.said_in("how is production?") == []
    llm = Talk(told(FAILED, one("all runs"), by="ROBOT"))
    got = _ask(monkeypatch, "ratio of failed parcel runs to all parcel runs by robot yesterday", llm)
    assert llm.asked, got                                     # (failed once in twenty full runs, 2026-12-25: what it answered was not shown)
    assert 'questions about "failed runs" are asked of the index parcel-runs, calculate = count, where STATUS=FAILED|SUCCESS' in llm.asked[0][0][-1]["content"]


def test_each_figure_has_the_rules_of_the_team_on_it(monkeypatch):
    """Seen: "failed jobs and orders per day" without the rule on the orders, because two rules on the jobs came first."""
    from supagent.knowledge import catalog
    from supagent.light import asking

    rules = [{"title": f"Failed job rate {n}", "text": "failed jobs over all jobs"} for n in range(3)] + [{"title": "Test orders", "text": "orders of the channel TEST are never counted: CHANNEL <> 'TEST'"}]
    monkeypatch.setattr(catalog, "rules", lambda *a, **k: rules)
    monkeypatch.setattr(catalog, "guides", lambda *a, **k: [])
    monkeypatch.setattr(catalog, "formulas", lambda *a, **k: [])
    words = ["failed", "job", "order"]
    assert not any("Test orders" in x for x in asking.definitions(words, []))
    each = asking.definitions_of_each([["failed", "job"], ["order"]], words, [], [])
    assert any("Test orders" in x for x in each) and len(each) == len(set(each)) == 3, each
    assert asking.definitions_of_each([["order"]], words, [], []) == asking.definitions(words, [])
