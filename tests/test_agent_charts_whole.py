"""A chart asked in the chat, with Superset's own MCP service on the learned platform: the guard says what is wrong before
anything is saved, a chart that would be empty is not saved, and a saved one says what it shows."""
from __future__ import annotations

import json
import types

import pytest

from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401

HOUR = "2026-09-24"


@pytest.fixture(scope="module")
def logs_table(full):  # noqa: F811
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db

    from supagent.knowledge.learner import run_learning
    from supagent.models import KObject

    run_learning("test", None, llm=False)
    index = (db.session.query(KObject.parent).filter_by(kind="field", name="app").order_by(KObject.parent).first())[0]
    from superset.models.core import Database

    dbid = db.session.query(Database.id).filter_by(database_name="played-logs").scalar()
    t = db.session.query(SqlaTable).filter_by(table_name=index, database_id=dbid).first()
    if t is None:
        t = SqlaTable(table_name=index, database_id=dbid)
        db.session.add(t)
        db.session.flush()
        t.fetch_metadata()
        db.session.commit()
    yield t.id, index
    from superset.models.slice import Slice

    db.session.rollback()
    for x in [*db.session.query(Slice).filter(Slice.datasource_id == t.id).all(), db.session.get(SqlaTable, t.id)]:
        db.session.delete(x)
    db.session.commit()


@pytest.fixture()
def bridge(ctx, logs_table, monkeypatch):
    from supagent.agent import ChartGuard
    from supagent.security import acting_as
    from supagent.superset_mcp import SupersetMCP

    with acting_as("admin"):
        mcp = SupersetMCP("admin")
        assert mcp.available, mcp.error
        a = types.SimpleNamespace(superset=mcp, question="How many logs per application?", names={"create_virtual_dataset"})
        a.guard = ChartGuard(a)

        def call(name, args):
            called, sent, content = a.guard.before(name, args)
            return content if content is not None else a.guard.after(called, sent, mcp.call(called, sent))

        a.call = call
        yield a
        mcp.close()
        assert not mcp.available and mcp.call("list_charts", {}).startswith("error: ")


def bars(dataset, **over):
    return {"dataset_id": dataset, "config": {"chart_type": "xy", "kind": "bar", "x": {"name": "app"},
                                              "y": [{"name": "app", "aggregate": "COUNT", "label": "logs"}], **over}}


def test_a_chart_is_saved_then_says_what_it_shows(bridge, logs_table):
    from superset.extensions import db
    from superset.models.slice import Slice

    assert "properties" in bridge.superset.schema("generate_chart") and bridge.superset.schema("no_such") == {}
    said = bridge.call("generate_chart", {"request": {**bars(logs_table[0]), "save_chart": True, "chart_name": "Logs per application"}})
    assert '"success": false' not in said.lower() and "the saved chart" in said, said[:1500]
    chart = db.session.query(Slice).filter_by(slice_name="Logs per application").one()
    assert bridge.guard.saved["Logs per application"] == chart.id
    # the same name again: the chart is changed, no second one is made
    assert bridge.guard.before("generate_chart", {"request": {**bars(logs_table[0]), "save_chart": True, "chart_name": "Logs per application"}})[0] == "update_chart"
    # more categories than asked: said
    bridge.question = "Show the top 1 application by logs"
    assert "NOT DONE: the question asks for 1" in bridge.guard.shows(chart.id)
    changed = bridge.guard.before("update_chart", {"request": {"identifier": chart.id, "dataset_id": 4, "config": {}}})
    assert "cannot change the dataset" in changed[2]


def test_what_is_wrong_is_said_before_anything_is_saved(bridge, logs_table):
    from superset.extensions import db
    from superset.models.slice import Slice

    ds, _ = logs_table
    before = db.session.query(Slice).count()
    ask = lambda name="X", **over: bridge.call("generate_chart", {"request": {**bars(ds, **over), "save_chart": True, **({"chart_name": name} if name else {})}})  # noqa: E731
    for over, words in (({"y": [{"name": "nope", "aggregate": "COUNT"}]}, "unknown column 'nope'"),
                        ({"y": [{"name": "count", "aggregate": "COUNT"}]}, "count"),
                        ({"y": [{"name": "app", "aggregate": "MEDIAN"}]}, "MEDIAN"),
                        ({"y": [{"name": "p95", "saved_metric": True}]}, "is not a saved metric"),
                        ({"filters": [{"column": "nope", "op": "=", "value": "a"}]}, "unknown column 'nope'")):
        said = ask(**over)
        assert '"success": false' in said and words in said, (over, said[:600])
    assert "needs a chart_name" in ask(name=None)
    assert "NO ROWS" in ask(filters=[{"column": "app", "op": "=", "value": "no-such-app"}])
    bridge.question = "How many logs per application on 24 September?"
    assert "no filter on the time column" in ask() or "cannot be used in a chart filter" in ask()
    assert db.session.query(Slice).count() == before
    # a table's sort in the words an LLM writes
    from supagent.agent import _sort_entries

    assert _sort_entries(["n DESC", "-n", "app", ["n", True], '["n", false]', "app asc", 3]) == \
        ['["n", false]', '["n", false]', '["app", true]', '["n", true]', '["n", false]', '["app", true]', 3]


def test_a_field_the_team_set_aside_is_not_charted(bridge, logs_table):
    from supagent.knowledge import excluded

    bridge.guard.agent.question = "How many logs per application?"
    real = excluded.of_table
    try:
        excluded.of_table = lambda dbid, table: [{"name": "app", "why": "use service"}]
        said = bridge.call("generate_chart", {"request": {**bars(logs_table[0]), "save_chart": True, "chart_name": "X"}})
    finally:
        excluded.of_table = real
    assert "not to be used" in said and "use service" in said
    assert bridge.guard._not_used("x", {}) == [] and bridge.guard._not_used(999999, {}) == [] and bridge.guard._dataset("abc") is None and bridge.guard._dataset(999999) is None


def test_the_whole_agent_saves_a_chart(ctx, logs_table, monkeypatch):
    """The real agent (its prompt, its tools, Superset's) with a played LLM."""
    from test_agent_loop import ScriptedLLM, call, say

    from supagent.agent import Agent
    from supagent.security import acting_as

    _set(light__enabled=False)
    try:
        with acting_as("admin"):
            llm = ScriptedLLM([call("generate_chart", {**bars(logs_table[0]), "save_chart": True, "chart_name": "Logs by app"}),
                               call("list_charts", {"request": {}}), call("execute_sql", {"sql": "SELEC"}), call("get_dictionary", {}),
                               *[say("The chart **Logs by app** is saved in Superset; it shows the logs of each application.") for _ in range(6)]])
            a = Agent("admin", llm=llm)
            assert a.superset.available and {"generate_chart", "execute_sql"} <= a.names, a.superset.error
            try:
                answer, trace = a.ask("Save a chart of the logs per application")
            finally:
                a.close()
        assert "Logs by app" in answer and trace[0]["tool"] == "generate_chart" and trace[0]["status"] == "done", trace[0]
        first = "\n".join(str(m["content"]) for m in llm.seen[0])
        assert len(first) > 3000 and "How many" not in first[:20]
    finally:
        _set(light__enabled=None)


def test_a_chart_drawn_as_text():
    from supagent.agent import _short_error, chart_if_missing, show_chart, table_if_missing

    drawn = show_chart("jobs", ["a", "bb"], [4, 0, None], "h")
    assert drawn.splitlines()[0] == "jobs" and "█" in drawn.splitlines()[1] and drawn.endswith("0 h") and show_chart("x", [], []) == "(no data)"
    rows = {"tool": "execute_sql", "status": "done", "result": json.dumps({"rows": [{"app": "a|b", "n": 1234.5}, {"app": "c", "n": 2}]})}
    shown = {"tool": "show_chart", "status": "done", "result": ""}
    table = table_if_missing("Here is the chart.", [rows, shown])
    assert "| app | n |" in table and "| a/b | 1,234.50 |" in table and "| c | 2 |" in table
    assert table_if_missing("x", [rows]) == "" == table_if_missing("| a |\n", [rows, shown]) and table_if_missing("x", [{"tool": "execute_sql", "result": "bad"}, shown]) == ""
    assert "█" in chart_if_missing("| app | n |\n", [rows]) and chart_if_missing("no table", [rows]) == ""
    text = {"tool": "execute_sql", "result": json.dumps({"rows": [{"app": "a", "n": "x"}]})}
    assert chart_if_missing("| a |\n", [text]) == "" == chart_if_missing("| a |\n", [shown]) == chart_if_missing("| a |\n", [{"tool": "execute_sql", "result": "{}"}])
    assert _short_error(ValueError("head\n  x: wrong\nFor further information visit")) == "x: wrong"
