"""(0.15.0) A question no dashboard answers is asked of the data themselves: the sources are found by the code, the LLM fills in a
form, the code checks it, writes the query, has it explained and compares. The SQL runs here on DuckDB, as osagg's last step does."""
from __future__ import annotations

import datetime as dt
import json
from types import SimpleNamespace as NS

import pytest

from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401

DAY = dt.timedelta(days=1)


def form(**args):
    return {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "ask_data", "arguments": json.dumps(args)}}]}


@pytest.fixture()
def data(light, monkeypatch):  # noqa: F811
    """An index of parcel runs (40 days, the failures of robot-3 three times more today) and a counter of the same subject."""
    import duckdb
    from superset.extensions import db
    from superset.models.core import Database

    from supagent import tools
    from supagent.light import agent as A
    from supagent.light import asking, finder
    from supagent.models import Entry, KObject, Known, Source

    con = duckdb.connect()
    con.execute('CREATE TABLE "parcel-runs" ("STARTED_AT" TIMESTAMP, "STATUS" VARCHAR, "ROBOT" VARCHAR, "ZONE" VARCHAR, "DURATION_S" DOUBLE, "ERROR_CATEGORY" VARCHAR)')
    con.execute(f"""INSERT INTO "parcel-runs" SELECT t, CASE WHEN k < bad THEN 'FAILED' ELSE 'SUCCESS' END, robot, CASE WHEN robot = 'robot-1' THEN 'NORTH' ELSE 'SOUTH' END,
                    100.0 + k, CASE WHEN k < bad THEN CASE WHEN k % 2 = 1 THEN 'JAM' ELSE 'BATTERY' END END
                    FROM (SELECT t, robot, k, CASE robot WHEN 'robot-1' THEN 1 WHEN 'robot-2' THEN 2 ELSE CASE WHEN t >= TIMESTAMP '{NOW - DAY}' THEN 9 ELSE 3 END END AS bad
                          FROM generate_series(TIMESTAMP '{NOW - 40 * DAY}', TIMESTAMP '{NOW - dt.timedelta(hours=1)}', INTERVAL 1 HOUR) a(t),
                               (VALUES ('robot-1'), ('robot-2'), ('robot-3')) b(robot), range(10) c(k))""")
    made, asked = [], []

    def keep(o):
        db.session.add(o)
        db.session.flush()
        made.append((type(o), o.id))
        return o

    base = keep(Database(database_name="asking lab", sqlalchemy_uri="sqlite://"))
    src = keep(Source(database_id=base.id, database_name="asking lab", backend="osagg"))

    def words(*values, many=None):
        return {"values": list(values), "cardinality": many or len(values)}
    ix = keep(KObject(source_id=src.id, kind="index", name="parcel-runs", description="Runs of the sorting robots, one document per run", stats={"time_field": "STARTED_AT"}))
    f = {n: keep(KObject(source_id=src.id, kind="field", parent="parcel-runs", name=n, data_type=ty, unit=unit, stats=stats, description=text)) for n, ty, unit, stats, text in (
        ("STARTED_AT", "date", None, {}, None), ("STATUS", "keyword", None, words("FAILED", "SUCCESS"), "how the run ended"), ("ROBOT", "keyword", None, words("robot-1", "robot-2", "robot-3"), None),
        ("ZONE", "keyword", None, words("NORTH", "SOUTH"), None), ("DURATION_S", "double", "seconds", {}, "how long the run took"), ("ERROR_CATEGORY", "keyword", None, words("BATTERY", "JAM"), None),
        ("RUN_ID", "keyword", None, words("a1", "a2", many=9000), None))}
    m = keep(KObject(source_id=src.id, kind="metric", name="conveyor_stops_total", metric_type="counter", description="Stops of the conveyors", stats={"series": 4}))
    for n, v in (("belt", ("B1", "B2")), ("cause", ("jam", "manual"))):
        keep(KObject(source_id=src.id, kind="label", parent="conveyor_stops_total", name=n, stats=words(*v)))
    keep(Entry(classification="rule", category="parcels", title="Rule: robot failure rate", content="The failure rate of the robots is the part of the runs with STATUS = FAILED.", fmt="markdown", enabled=True))
    db.session.commit()

    def run(database, sql, most, extract=False):
        asked.append(sql)
        got = con.cursor().execute(sql).fetchall()            # (a cursor of its own: several figures are read at the same time)
        return [], got[:most], len(got) > most
    monkeypatch.setattr(tools, "_run", run)
    monkeypatch.setattr("supagent.security.can_use_database", lambda d: True)
    sid = src.id
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {sid})
    monkeypatch.setattr(asking, "explained", lambda d, sql: "parcel-runs reads 1 index, 28,800 documents")
    finder._STATE.update(index=None, checked=0.0)
    db.session.query(Known).delete()
    db.session.commit()
    yield NS(asked=asked, con=con, index=ix, fields=f, metric=m, source=sid)
    db.session.rollback()
    db.session.query(Known).delete()
    for model, i in reversed(made):
        db.session.query(model).filter(model.id == i).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def cards_of(q, data):
    from supagent.light import asking, finder

    return asking.cards(q, finder.words_of(q), {data.source}, lambda d: True)


# ---- the sources
def test_the_source_is_found_by_its_fields_and_its_values(data):
    some = cards_of("which robot had the most failed runs per zone?", data)
    assert [c.name for c in some] == ["parcel-runs"] and some[0].key == "S1"
    text = some[0].text
    assert "one document per run" in text and "Dated by STARTED_AT" in text and "DURATION_S (number, seconds)" in text and "9000 values" in text
    first = text.split("fields: ")[1].split("; ")[0]
    assert first.startswith("STATUS (word, 2 values): FAILED")                             # the field that holds "failed" comes first
    assert [c.name for c in cards_of("stops of the conveyors by belt", data)] == ["conveyor_stops_total"]
    assert not cards_of("flux capacitor temperature", data) and not cards_of("", data)


def test_the_teams_definitions_go_with_the_question(data):
    from supagent.light import asking, finder

    q = "failure rate of the robots"
    some = asking.definitions(finder.words_of(q))
    assert some and "STATUS = FAILED" in some[0]
    text = asking.message(q, cards_of(q, data), some, "last 24 hours")
    assert text.index("SOURCES") < text.index("DEFINITIONS OF THE TEAM") < text.index("QUESTION: failure rate") and "ITS PERIOD: last 24 hours" in text
    assert not asking.definitions(["zebra"])
    # one word is enough for a rule on a field of the source; the word it is split by is not what is asked
    some = cards_of("failure per zone", data)
    assert asking.definitions(finder.words_of("failure per zone"), some, ["zone"]) and asking.definitions(["part", "belt"], some)
    assert not asking.definitions(["part", "belt"], cards_of("stops of the conveyors", data)) and not asking.definitions(["belt", "zone"], some)


# ---- the form
@pytest.mark.parametrize("args, said", [
    ({"source": "S9", "calculate": "count"}, "there is no source S9: S1"), ({"source": "S1", "calculate": "guess"}, "calculate is one of"),
    ({"source": "S1", "calculate": "count", "by": "COLOUR"}, "S1 has no field COLOUR (in by)"), ({"source": "S1", "calculate": "count", "only": ["STATUS=LOST"]}, "STATUS has no value LOST; it has FAILED, SUCCESS"),
    ({"source": "S1", "calculate": "count", "only": ["failed"]}, "a condition is written NAME=value"), ({"source": "S1", "calculate": "average", "field": "ROBOT"}, "ROBOT is no number; the number fields: DURATION_S"),
    ({"source": "S1", "calculate": "count", "by": "DURATION_S"}, "by needs a word field"), ({"source": "S1", "calculate": "share", "only": ["STATUS=FAILED"]}, "share needs part"),
    ({"source": "S1", "calculate": "per_second"}, "per_second is for a counter")])
def test_a_wrong_form_is_refused_with_what_is_right(data, args, said):
    from supagent.light import asking

    with pytest.raises(asking.Wrong) as ex:
        asking.checked(args, cards_of("failed runs of the robots", data))
    assert said in str(ex.value)


def test_a_form_is_kept_as_the_source_writes_it(data):
    from supagent.light import asking

    some = cards_of("failed runs of the robots", data)
    got = asking.checked({"source": "s1", "calculate": "count", "only": ["status = failed|success", "zone != north", "RUN_ID=zz9"], "by": "robot", "period": " yesterday "}, some)
    assert got["measure"] == [data.index.id, ["ROBOT"], {"agg": "count", "only": [["STATUS", "=", ["FAILED", "SUCCESS"]], ["ZONE", "!=", ["NORTH"]], ["RUN_ID", "=", ["zz9"]]], "part": []}]
    assert got["period"] == "yesterday"
    got = asking.checked({"source": "S1", "calculate": "p95", "field": "parcel-runs.duration_s", "by": "none"}, some)
    assert got["measure"][0] == data.fields["DURATION_S"].id and got["measure"][1] == []
    got = asking.checked({"source": "S1", "calculate": "count", "only": "ZONE=SOUTH", "part": ["STATUS=FAILED"]}, some, ["robots"])      # a part is a share; "per robot" is never lost
    assert got["measure"][1:] == [["ROBOT"], {"agg": "share", "only": [["ZONE", "=", ["SOUTH"]]], "part": [["STATUS", "=", ["FAILED"]]]}]
    assert asking.checked({"source": "S1", "calculate": "count"}, some, ["colour"])["measure"][1] == ["colour"]      # said by the figure: it has none
    stops = cards_of("stops of the conveyors", data)
    with pytest.raises(asking.Wrong, match="distinct is for an index"):
        asking.checked({"source": "S1", "calculate": "distinct"}, stops)


def test_a_wrong_form_is_said_once_then_the_question_is_left(data):
    from supagent.light import asking

    some = cards_of("failed runs of the robots", data)
    llm = Talk(form(source="S1", calculate="count", by="COLOUR"), form(source="S1", calculate="count", by="ROBOT"))
    got = asking.plan(llm, "q", some, [], "last 24 hours")
    assert got[0]["measure"][1] == ["ROBOT"] and "S1 has no field COLOUR" in llm.asked[1][0][-1]["content"] and llm.asked[0][1]["tool_choice"] == "required"
    assert asking.plan(Talk({"content": "no idea"}, {"content": "still none"}), "q", some, [], "x") == []
    assert asking.plan(Talk(form(source="none", calculate="count")), "q", some, [], "x") == []
    text = {"content": 'Here: {"source": "S1", "calculate": "count"} and {broken}'}       # a form written as text
    assert asking.plan(Talk(text), "q", some, [], "x")[0]["measure"][0] == data.index.id
    bad = {"content": "", "tool_calls": [{"function": {"arguments": "{not json"}}]}
    assert asking.plan(Talk(bad, form(source="S1", calculate="count")), "q", some, [], "x")


# ---- the whole question
def test_who_failed_the_most_is_read_from_the_index_and_compared(data, monkeypatch):
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT"))
    answer, trace, agent = _ask(monkeypatch, "which robot had the most failed runs?", llm)
    assert "**robot-3** is first: **216** (usually 72)" in answer and "| robot-3 | 216 | 72 | **+200%** |" in answer and "| robot-1 | 24 | 24 |  |" in answer
    assert agent.calls == 1 and "asking lab" in answer and "last 24 hours" in answer                      # one call, the figures are the code's
    step = next(t for t in trace if t["tool"] == "plan")
    assert step["args"]["sources"] == ["parcel-runs"] and "28,800 documents" in " ".join(next(t for t in trace if t.get("queries"))["queries"])
    # the follow-ups need no LLM: the form is kept
    quiet = Talk(RuntimeError("never asked"))
    answer, _t, agent = _ask(monkeypatch, "and the week before?", quiet, earlier=[Said(trace)])
    assert "robot-3" in answer and agent.calls == 0 and "16/09 23:30 to 23/09 23:30" in answer
    answer, _t, agent = _ask(monkeypatch, "only for robot-2", quiet, earlier=[Said(trace)])
    assert "**48**" in answer and "ROBOT = robot-2" in answer and agent.calls == 0
    answer, _t, agent = _ask(monkeypatch, "why?", quiet, earlier=[Said(trace)])
    assert "by ERROR_CATEGORY" in answer and "| BATTERY |" in answer and "| JAM |" in answer and agent.calls == 0


def test_a_rate_keeps_what_is_counted_apart_from_what_it_is_a_part_of(data, monkeypatch):
    llm = Talk(form(source="S1", calculate="share", part=["STATUS=FAILED"], only=["ZONE=SOUTH"], by="ROBOT"))
    answer, _t, _a = _ask(monkeypatch, "failure rate of the robots in zone SOUTH", llm)
    assert "| robot-3 | 90% | 30% |" in answer and "| robot-2 | 20% | 20% |" in answer and "robot-1" not in answer
    assert any("FILTER (WHERE \"STATUS\" = 'FAILED')" in q and "\"ZONE\" = 'SOUTH'" in q.split("WHERE", 2)[2] for q in data.asked)


def test_one_figure_and_a_level_and_the_lowest(data, monkeypatch):
    answer, _t, _a = _ask(monkeypatch, "how long did the robot runs take on average?", Talk(form(source="S1", calculate="average", field="DURATION_S")))
    assert "**104.5 s**, usually 104.5 s" in answer and "|" not in answer.split("Source")[0]
    answer, _t, _a = _ask(monkeypatch, "which robot had the least failed runs?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")))
    assert "**robot-1** is the lowest: **24**" in answer and " ORDER BY v ASC" in data.asked[-1]
    answer, _t, _a = _ask(monkeypatch, "quel robot a le plus de runs failed hier ?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")))
    assert "est en tête" in answer and "d'habitude" in answer.lower() and "| Nom | Valeur |" in answer


def test_no_source_no_llm_or_no_permission_falls_back_to_what_was_said_before(data, monkeypatch):
    from tests.test_light_mode import _set

    answer, _t, agent = _ask(monkeypatch, "flux capacitor temperature", Talk("never"))
    assert agent.calls == 0 and "flux capacitor" in answer
    answer, _t, agent = _ask(monkeypatch, "failed runs of the robots per zone", Talk(RuntimeError("away"), RuntimeError("away")))
    assert answer and "Traceback" not in answer                                             # the LLM is away: the names alone, as before
    _set(light__ask_data=False)
    try:
        _a, trace, agent = _ask(monkeypatch, "which robot had the most failed runs?", Talk("never", "never"))
        assert not [t for t in trace if t["tool"] == "plan"]
    finally:
        _set(light__ask_data=True)


def test_a_question_for_a_reason_has_the_llms_sentences_over_the_table(data, monkeypatch):
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT"), "robot-3 failed 216 times, usually 72.")
    answer, _t, agent = _ask(monkeypatch, "analyse the failed runs per robot in the parcel-runs index", llm)
    assert answer.startswith("robot-3 failed 216 times") and "| robot-3 | 216 |" in answer and agent.calls == 2
    assert "tools" not in llm.asked[1][1]                                                  # its figures are given: no tool is offered


# ---- a metric
class Prom:
    def __init__(self):
        self.asked, self.zone, self.client = [], NS(utc_ms=lambda d: int(d.timestamp() * 1000)), self

    def query(self, expr, ms):
        self.asked.append(expr)
        return [NS(labels={"belt": "B1"}, points=[(ms, 25.0)]), NS(labels={"belt": "B2"}, points=[(ms, 10.0)])]

    query_range = lambda self, expr, a, b, step: self.query(expr, b)  # noqa: E731

    def close(self):
        pass


@pytest.mark.parametrize("args, expr, title", [
    ({"calculate": "share", "part": ["cause=jam"], "by": "belt"},
     '100 * (sum by (belt) (increase(conveyor_stops_total{cause="jam"}[86400s])) or 0 * sum by (belt) (increase(conveyor_stops_total[86400s]))) / sum by (belt) (increase(conveyor_stops_total[86400s]))',
     "conveyor_stops_total, share of cause = jam by belt"),
    ({"calculate": "count", "only": ["cause=jam|manual", "belt!=B2"], "by": "belt"}, 'sum by (belt) (increase(conveyor_stops_total{cause=~"jam|manual", belt!="B2"}[86400s]))',
     "conveyor_stops_total, total over the period where cause = jam or manual and belt is not B2 by belt"),
    ({"calculate": "per_second", "by": "belt"}, "sum by (belt) (rate(conveyor_stops_total[", "conveyor_stops_total, per second by belt")])
def test_a_metric_is_asked_in_promql_by_the_same_form(data, monkeypatch, args, expr, title):
    from supagent import tools

    prom = Prom()
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: prom)
    answer, _t, _a = _ask(monkeypatch, "stops of the conveyors by belt", Talk(form(source="S1", **args)))
    assert prom.asked[0].startswith(expr) and title in answer and "**B1** is first" in answer


# ---- explained before it runs
@pytest.mark.parametrize("lines, said", [
    (["-- osagg 0.2.15", "-- parcel-runs reads 1 index: parcel-runs, 2,094 documents", "-- 1. OpenSearch aggregation (topn) on parcel-runs"], "parcel-runs reads 1 index: parcel-runs, 2,094 documents"),
    (["-- 1. OpenSearch aggregation (topn) on parcel-runs"], ""), (["-- 1. OpenSearch documents on parcel-runs"], None)])
def test_osagg_says_what_it_would_do_and_documents_are_never_brought_back(ctx, monkeypatch, lines, said):
    from contextlib import contextmanager

    from superset import security_manager

    from supagent import tools
    from supagent.light import asking

    ran = []

    @contextmanager
    def conn(*_a):
        yield NS(cursor=lambda: NS(execute=ran.append, fetchall=lambda: [(x,) for x in lines]))
    monkeypatch.setattr(tools, "_db_connection", conn)
    monkeypatch.setattr(tools, "_rls_refusal", lambda *a: None)
    monkeypatch.setattr(security_manager, "raise_for_access", lambda **k: None)
    if said is None:
        with pytest.raises(asking.Refused):
            asking.explained(NS(), 'SELECT COUNT(*) FROM "parcel-runs"')
    else:
        assert asking.explained(NS(), 'SELECT COUNT(*) FROM "parcel-runs"') == said
    assert ran[0].startswith("EXPLAIN SELECT")


@pytest.mark.parametrize("q, a, b", [("and the week before?", 9, 2), ("the day before", 3, 2), ("et la semaine precedente ?", 9, 2), ("previous period", 4, 2)])
def test_the_period_before_the_one_of_the_answer(q, a, b):
    from supagent.light import window as W

    last = W.Window(NOW - 2 * DAY, NOW, "last 2 days", True)
    got = W.earlier(q, last)
    if "day" in q:                                                                        # shorter than the period: moved back by it
        assert (got.start, got.end) == (NOW - 3 * DAY, NOW - DAY)
    else:
        assert (got.start, got.end) == (NOW - a * DAY, NOW - b * DAY)
    assert W.earlier("and yesterday?", last) is None


def test_panels_that_only_come_near_a_precise_question_leave_it_to_the_data(data, monkeypatch):
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT"))
    answer, trace, _a = _ask(monkeypatch, "how many failed runs per robot with a battery problem?", llm)      # ("Battery level" is a panel)
    assert "| robot-3 |" in answer and [t for t in trace if t["tool"] == "plan"]
    _answer, _t, agent = _ask(monkeypatch, "battery level", Talk("fine"))                    # (0.17.0) the data are tried first; they hold nothing: the panel
    assert [t for t, _w in agent.read] == ["Battery level"]
    _answer, trace, agent = _ask(monkeypatch, "analyse battery level")                       # asked for: that panel, nothing is tried
    assert [t for t, _w in agent.read] == ["Battery level"] and not [t for t in trace if t["tool"] == "plan"]


def test_a_long_list_says_what_is_in_the_table_and_what_is_not(ctx):
    from supagent.light import say
    from supagent.light.reading import Line, Reading
    from supagent.light.window import Window

    w = Window(NOW - DAY, NOW, "last 24 hours")
    r = Reading(system="metric", board="", board_title="lab", title="node_load5 by node", lines=[Line(f"srv-{i:03}", value=float(i), usual=float(i), change=0.0, verdict="normal") for i in range(40)], more=160)
    r.lines[3].verdict, r.lines[3].change = "high", 50.0
    text = say.asked([r], w, False)
    assert "**srv-039** is first" in text and "28 more are in *All the figures read*" in text and "160 others were read and are not listed" in text and "**Unusual**: srv-003 (+50%)." in text
    assert "node_load5 by node, last 24 hours:" in text                                       # a metric's name keeps its letters
    r.lines[3].verdict = "normal"
    assert "Nothing unusual among them." in say.asked([r], w, False) and "Rien d’inhabituel" in say.asked([r], w, True)
    gone = Reading(system="metric", board="", board_title="lab", title="node_load5", status="empty", reason="no data in this period")
    assert "No data in this period" in say.asked([gone], w, False)


def test_a_label_a_metric_has_no_more_is_said_in_words(ctx):
    from supagent.light.reading import _short

    assert _short(RuntimeError('Error: column "node" does not exist in metric "fed_temperature". It has: job, env')) == "its data have no node now"


@pytest.mark.parametrize("said", ["yesterday", "23/09 to 24/09", "23/09 00:00 to 24/09 00:00", "yesterday (23/09 00:00 to 24/09 00:00)", "2026-09-23 to 2026-09-24", "2026-09-23 00:00 to 2026-09-24 00:00",
                                  "Wed 23 Sep 2026 00:00 to Thu 24 Sep 2026 00:00", "2026-09-23T00:00:00/2026-09-24T00:00:00"])
def test_the_period_of_the_question_written_back_by_the_llm_stays_that_period(ctx, said):
    """Seen: the LLM read a source for "23/09 to 24/09", the two whole days, under an answer about yesterday: twice the orders."""
    from supagent.light import window as W

    yesterday = W.read("yesterday", NOW)
    got = W.written(said, yesterday, NOW)
    assert (got.start, got.end) == (yesterday.start, yesterday.end), said


def test_none_of_them_is_a_zero_against_its_usual_and_an_osagg_that_explains_nothing_still_answers(data, monkeypatch):
    from supagent.light import asking

    def no_explain(d, sql):
        raise RuntimeError("EXPLAIN is not supported")
    monkeypatch.setattr(asking, "explained", no_explain)
    con = data.con
    con.execute("UPDATE \"parcel-runs\" SET \"STATUS\" = 'SUCCESS' WHERE \"STARTED_AT\" >= TIMESTAMP '2026-09-23 23:30:00'")
    answer, _t, _a = _ask(monkeypatch, "how many robot runs failed?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert "**0**, usually 144" in answer and "-100%" in answer
    answer, _t, _a = _ask(monkeypatch, "which robot had the most failed runs?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")))
    assert "| robot-3 | 0 | 72 |" in answer and "is first" not in answer and "None in this period" in answer


def test_a_query_that_would_bring_the_documents_back_is_not_run(data, monkeypatch):
    from supagent.light import asking

    def refused(d, sql):
        raise asking.Refused("it would bring the documents back one by one")
    monkeypatch.setattr(asking, "explained", refused)
    answer, _t, _a = _ask(monkeypatch, "how many robot runs failed?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert "one by one" in answer and not any("COUNT(*)" in q for q in data.asked)


def test_the_french_chips_under_an_answer_are_understood(ctx):
    from supagent.light import window as W
    from supagent.light.agent import AGAIN, WHY

    last = W.Window(NOW - DAY, NOW, "dernières 24 heures", True)
    for q in ("Et la semaine d’avant ?", "And the week before?"):
        assert AGAIN.search(q) and W.earlier(q, last).end == NOW - DAY
    assert WHY.search("pourquoi ?") and WHY.search("why?")


def test_two_with_the_same_figure_are_both_first(ctx):
    from supagent.light import say
    from supagent.light.reading import Line, Reading
    from supagent.light.window import Window

    w = Window(NOW - DAY, NOW, "last 24 hours")
    r = Reading(system="field", board="", board_title="lab", title="documents in runs by CAUSE", lines=[Line("DATA", value=3.0), Line("MEMORY", value=3.0), Line("INFRA", value=2.0)])
    assert say.asked([r], w, False).startswith("**DATA**, **MEMORY** are first: **3** each.") and "sont en tête: **3** chacun." in say.asked([r], w, True)
    r.lines += [Line(f"C{i}", value=3.0) for i in range(3)]
    assert "(+2) are first" in say.asked([r], w, False)


# ---- found by the review before it was sent
def test_after_another_answer_a_precise_question_still_goes_to_the_data(data, monkeypatch):
    """The rule "the panels only come near" was for the first question of a conversation only: the next ones went to the dashboards."""
    q = "how many failed runs per robot with a battery problem?"
    _answer, trace, _a = _ask(monkeypatch, "payment errors", Talk("fine"))
    answer, trace, _a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT")), earlier=[Said(trace)])
    assert "| robot-3 |" in answer and [t for t in trace if t["tool"] == "plan"]


@pytest.mark.parametrize("q, again", [("only for robot-2", True), ("for robot-2 ?", True), ("pour robot-2 ?", True), ("just NORTH", True), ("For each robot, how many runs failed today?", False),
                                      ("Pour chaque robot, combien de runs ont echoue ?", False), ("For the robots of the zone SOUTH, the average duration", False)])
def test_a_short_only_for_is_of_the_last_answer_a_whole_question_is_not(ctx, q, again):
    from supagent.light.agent import AGAIN

    assert bool(AGAIN.search(q)) is again


@pytest.fixture()
def daily(data, monkeypatch):
    """The same runs with a date and no hour, asked at 14:00: today has half of its records."""
    from supagent import agent as classic

    data.now = dt.datetime(2026, 9, 24, 14)
    data.con.execute("DELETE FROM \"parcel-runs\" WHERE \"STARTED_AT\" >= TIMESTAMP '2026-09-24 14:00:00'")
    data.con.execute("UPDATE \"parcel-runs\" SET \"STARTED_AT\" = date_trunc('day', \"STARTED_AT\"), \"STATUS\" = 'SUCCESS'")
    monkeypatch.setattr(classic, "now", lambda: data.now)
    return data


def test_dates_without_hours_are_read_by_whole_days(daily, monkeypatch):
    def ask(q, **args):
        return _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", **args)))[0]
    answer = ask("how many robot runs?")
    assert "23/09: **720**, usually 720." in answer and "Dates without hours, read by whole days (23/09)" in answer and "%" not in answer      # (half a day of today: -42 %)
    answer = ask("how many robot runs over the last 7 days?")
    assert "17/09 to 23/09: **5,040**, usually 5,040." in answer
    answer = ask("combien de runs de robots hier ?")
    assert "habitude 720" in answer.replace("\u202f", "") and "lues par jours entiers (23/09)" in answer
    answer = ask("how many robot runs today?")
    assert "**420**" in answer and "usually" not in answer and "today is not over: not compared" in answer and "enough history" not in answer
    answer = ask("how many robot runs yesterday evening?")
    assert "23/09: **720**" in answer


def test_a_daily_load_of_the_day_before_is_no_silence(daily, monkeypatch):
    daily.con.execute("DELETE FROM \"parcel-runs\" WHERE \"STARTED_AT\" >= TIMESTAMP '2026-09-23 00:00:00'")
    answer = _ask(monkeypatch, "how many robot runs?", Talk(form(source="S1", calculate="count")))[0]
    assert "22/09: **720**, usually 720." in answer                                          # its last day, not "no data in the last 24 hours"


def test_records_with_hours_are_not_taken_for_dates(ctx):
    from supagent.light.reading import Reading, whole_days
    from supagent.light.window import Window

    r = Reading(system="field", board="", board_title="", title="x")
    now = dt.datetime(2026, 9, 24, 14)
    w = Window(now - DAY, now, "last 24 hours", False)
    a, b = dt.datetime(2026, 8, 20), dt.datetime(2026, 9, 24)
    assert whole_days(r, w, a, b, now, lambda x, y: True, lambda x: None) is None and not r.days                 # hourly records, the last one at midnight
    assert whole_days(r, w, a, b + dt.timedelta(hours=9), now, lambda x, y: False, lambda x: None) is None
    assert whole_days(r, w, b, b, now, lambda x, y: False, lambda x: None) is None                                # one day only: nothing says it
    assert whole_days(r, w, a, b, now, lambda x, y: False, lambda x: None) is None                                # today alone: read as it is
    # a date kept in UTC, 01:00 or 23:00 here
    for h, start in ((1, dt.datetime(2026, 9, 23, 1)), (23, dt.datetime(2026, 9, 22, 23))):
        t = dt.timedelta(hours=h if h < 12 else h - 24)
        got = whole_days(r, w, a + t, b + t, now, lambda x, y: False, lambda x: b + t - DAY)
        assert (got.start, got.end, r.days, r.open) == (start, start + DAY, "23/09", False)


def test_two_values_of_a_field_mean_either_one(data, monkeypatch):
    """STATUS=ERROR and STATUS=TIMEOUT, given as two conditions, were both asked of one record: none, a failure rate of 0 %."""
    from supagent.light import asking

    some = cards_of("failed runs of the robots", data)
    got = asking.checked({"source": "S1", "calculate": "share", "part": ["ERROR_CATEGORY=JAM", "ERROR_CATEGORY=battery", "ERROR_CATEGORY=JAM"], "only": ["ZONE!=NORTH", "ZONE!=SOUTH", "STATUS=FAILED"]}, some)
    assert got["measure"][2] == {"agg": "share", "part": [["ERROR_CATEGORY", "=", ["JAM", "BATTERY"]]], "only": [["ZONE", "!=", ["NORTH", "SOUTH"]], ["STATUS", "=", ["FAILED"]]]}
    answer, _t, _a = _ask(monkeypatch, "failure rate of the robot runs?", Talk(form(source="S1", calculate="share", part=["ERROR_CATEGORY=JAM", "ERROR_CATEGORY=BATTERY"])))
    assert "**40%**, usually 20%" in answer


def test_a_rule_left_out_of_the_form_is_asked_once(data):
    """A local model applies a rule one time and not the other: the code sees that the form says nothing of the field it names."""
    from supagent.light import asking

    q = "failure rate of the robots"
    some = cards_of(q, data)
    rules = ["- Rule: the test zone: Runs of the test zone are never counted (ZONE = 'NORTH')."]
    bare = {"source": "S1", "calculate": "share", "part": ["STATUS=FAILED"], "by": "ROBOT"}
    llm = Talk(form(**bare), form(**bare, only=["ZONE!=NORTH"]))
    got = asking.plan(llm, q, some, rules, "last 24 hours")
    assert got[0]["measure"][2]["only"] == [["ZONE", "!=", ["NORTH"]]] and "Runs of the test zone are never counted" in llm.asked[1][0][-1]["content"]
    assert asking.plan(Talk(form(**bare), form(**bare)), q, some, rules, "x")[0]["measure"][2]["only"] == []             # it does not apply: as it was
    assert asking.plan(Talk(form(**bare), form(source="none", calculate="count")), q, some, rules, "x")[0]["measure"][1] == ["ROBOT"]
    assert asking.plan(Talk(form(**bare), form(source="S7", calculate="count")), q, some, rules, "x")[0]["measure"][1] == ["ROBOT"]      # a wrong second form: the first one
    assert asking.plan(Talk(form(**bare), RuntimeError("away")), q, some, rules, "x")[0]["measure"][1] == ["ROBOT"]       # the second call fails: the first form
    with pytest.raises(RuntimeError):
        asking.plan(Talk(RuntimeError("away")), q, some, rules, "x")
    llm = Talk(form(**bare, only=["ZONE=SOUTH"]))
    assert asking.plan(llm, q, some, rules, "x") and len(llm.asked) == 1                                                 # its field is said: one call
