"""What answers teach (the learned answers): a saved chart kept with its database, the same question answered another way, an admin's
corrections checked before they are kept, and the queries that would mislead refused or explained."""
from __future__ import annotations

import json

import pytest

from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401
from test_tools_whole import T, world  # noqa: F401

Q = "How many errors per application?"


def _chart(tool="generate_chart", **req):
    return [{"tool": tool, "called": tool, "status": "done", "seconds": 1, "args": {"request": req}, "full": "[]", "result": "[]"}]


def _sql(sql, db_id, **kw):
    full_ = json.dumps({"success": True, "rows": [{"n": 1}], "row_count": 1})
    return [{"tool": "execute_sql", "called": "execute_sql", "status": "done", "seconds": 1, "args": {"request": {"database_id": db_id, "sql": sql}}, "full": full_, "result": full_, **kw}]


@pytest.fixture()
def clean(T, world):  # noqa: F811
    from superset.extensions import db

    from supagent.models import Recipe

    yield world
    db.session.rollback()
    db.session.query(Recipe).delete()
    db.session.commit()


def test_which_database_a_step_read(T, world):  # noqa: F811
    from supagent.knowledge.experience import database_of, final_database, final_query

    assert database_of("generate_chart", {"dataset_id": world["ds"]}) == world["logs"] and database_of("update_chart", {"identifier": world["chart"]}) == world["logs"] and database_of("update_chart", {"identifier": "x"}) == 0
    assert database_of("generate_chart", {"dataset_id": 999999}) == 0 and database_of("generate_chart", {"dataset_id": "odd"}) == 0
    assert database_of("promql_query", {"database": world["metrics"]}) == world["metrics"] and database_of("export_excel", {"database": world["logs"], "sql": "SELECT 1"}) == world["logs"]
    assert final_query(_chart(config={"b": 1, "a": 2})) == ("generate_chart", '{"a": 2, "b": 1}') and final_database([]) == 0 and final_query([]) == (None, None)
    assert final_database(_chart(dataset_id=world["ds"])) == world["logs"]


def test_a_chart_marked_helpful(clean):
    from supagent.knowledge.experience import record_recipe

    r = record_recipe(1, 1, Q, _chart(dataset_id=clean["ds"], config={"viz": "bar"}))
    assert r.database_id == clean["logs"] and r.query == '{"viz": "bar"}' and r.target == str(clean["ds"])
    assert record_recipe(2, 1, Q, []) is None and record_recipe(2, 1, Q, _sql("", clean["logs"])) is None and record_recipe(2, 1, Q, _sql("SELECT 1", clean["logs"]), generic={"reusable": False}) is None


def test_the_same_question_answered_another_way(clean):
    from superset.extensions import db

    from supagent.knowledge.experience import kept_questions, record_recipe

    g = {"question": "How many errors per application?", "generic": True}
    a = record_recipe(1, 1, "errors of shop yesterday", _sql('SELECT app, COUNT(*) FROM "logs-shop-*" GROUP BY 1', clean["logs"]), generic=g)
    a.args = {**a.args, "_path": {**(a.args.get("_path") or {}), "text": "read the logs first"}}
    db.session.commit()
    b = record_recipe(2, 1, "errors again", _sql("SELECT app, COUNT(*) FROM \"logs-shop-*\" WHERE level = 'ERROR' GROUP BY 1", clean["logs"]), generic={**g, "same_as": a.id})
    assert b.id == a.id and "ERROR" in b.query and b.uses == 2 and b.args["_path"]["text"] == "read the logs first"        # the newest way, the admin's words kept
    assert record_recipe(2, 1, "errors again", _sql("SELECT app, COUNT(*) FROM \"logs-shop-*\" WHERE level = 'ERROR' GROUP BY 1", clean["logs"]), generic={**g, "same_as": a.id}).uses == 2     # counted once
    b.status = "confirmed"
    db.session.commit()
    c = record_recipe(3, 1, "errors", _sql('SELECT MAX(duration_ms) FROM "logs-shop-*"', clean["logs"]), generic={**g, "same_as": a.id})
    assert c.id != a.id                                                                      # a way an admin confirmed is changed by an admin only
    assert [i for i, _q in kept_questions("errors per application", clean["logs"])] and kept_questions("", clean["logs"]) == []


def test_an_admins_corrections(clean, T):  # noqa: F811
    from supagent.knowledge import experience as X
    from supagent.models import Recipe

    logs, metrics = clean["logs"], clean["metrics"]
    r = X.record_recipe(1, 1, Q, _sql('SELECT app, COUNT(*) AS n FROM "logs-shop-*" GROUP BY 1', logs))
    ok = X.check_recipe_query(r, r.query)
    assert ok["ok"] and ok["rows"] and ok["columns"] == ["app", "n"]
    for q, why in (("", "is empty"), ("SELECT nothing FROM", ""), ('SELECT * FROM "no-such"', "")):
        with pytest.raises(X.RecipeError, match=why):
            X.check_recipe_query(r, q)
    p = Recipe(tool="promql_query", database_id=metrics, question=Q, query="node_load1", args={"expr": "node_load1"})
    assert X.check_recipe_query(p, "node_load1")["rows"] >= 1
    with pytest.raises(X.RecipeError):
        X.check_recipe_query(p, "sum((")
    c = Recipe(tool="generate_chart", database_id=logs, question=Q, query="{}")
    assert X.check_recipe_query(c, "{}")["ok"] and X.check_recipe_query(Recipe(tool="path"), "x")["note"] == "a path: nothing to run" and X.check_recipe_query(Recipe(tool="investigation"), "x")["ok"]
    with pytest.raises(X.RecipeError, match="not JSON"):
        X.check_recipe_query(c, "{")
    with pytest.raises(X.RecipeError, match="unknown or not one you may query"):
        X.check_recipe_query(Recipe(tool="execute_sql", database_id=999999), "SELECT 1")
    with pytest.raises(X.RecipeError, match="tool error|SUM|counter"):
        X.check_recipe_query(Recipe(tool="execute_sql", database_id=metrics), "SELECT SUM(value) FROM http_requests_total")
    assert X.edit_recipe(r, "Errors by application", 'SELECT app FROM "logs-shop-*"', "admin").previous["question"] and r.edited_by == "admin" and r.args["request"]["sql"] == 'SELECT app FROM "logs-shop-*"'
    assert X.edit_recipe(p, None, "node_load5", "admin").args["expr"] == "node_load5" and X.edit_recipe(c, None, '{"a": 1}', "admin").query == '{"a": 1}'
    for args, why in ((("", None), "question is empty"), ((None, ""), "query is empty")):
        with pytest.raises(X.RecipeError, match=why):
            X.edit_recipe(r, *args, "admin")
    with pytest.raises(X.RecipeError, match="not JSON"):
        X.edit_recipe(c, None, "{", "admin")


def test_the_teams_words_for_a_table(clean):
    from superset.extensions import db

    from supagent.knowledge.experience import RecipeError, add_associations
    from supagent.models import Association

    r = add_associations("basket checkout", clean["metrics"], "node_load1", "admin")
    assert r["kind"] == "metric" and len(r["words"]) == 2 and add_associations("basket", clean["metrics"], "node_load1", "admin")["words"]
    for text, name, why in (("the", "node_load1", "write one or more words"), ("basket", "no_such", "not an index or a metric")):
        with pytest.raises(RecipeError, match=why):
            add_associations(text, clean["metrics"], name, "admin")
    db.session.query(Association).delete()
    db.session.commit()


def test_queries_that_would_mislead(clean):
    from superset.extensions import db
    from superset.models.core import Database

    from supagent.knowledge import experience as X
    from supagent.models import KObject

    m, lo = db.session.get(Database, clean["metrics"]), db.session.get(Database, clean["logs"])
    assert "adds up rate" in X.rate_as_count(m, "SELECT SUM(rate) FROM http_requests_total", "how many requests?") and X.rate_as_count(m, "SELECT SUM(increase), 'rate' FROM http_requests_total", "how many requests?") is None and X.rate_as_count(m, "SELECT rate FROM (", "how many?") is None
    assert "counts samples" in X.count_of_counter(m, "SELECT COUNT(*) FROM http_requests_total") and "counts its samples" in X.count_of_counter(m, "SELECT COUNT(*) FROM node_load1", "how many servers?")
    for sql in ("SELECT COUNT(*) AS samples FROM http_requests_total", "SELECT COUNT(", "SELECT COUNT(1)", "SELECT 1"):
        assert X.count_of_counter(m, sql) is None
    assert X.guard_sql(lo, "SELECT 1") is None and X.guard_sql(m, "SELECT (") is None and X.guard_sql(m, "SELECT 1") is None and X.guard_sql(m, "SELECT value FROM node_load1") is None
    o = db.session.query(KObject).filter_by(kind="metric", name="node_load1").first()
    kept = o.stats
    o.stats = {**(kept or {}), "series": 10 ** 7, "window": "24 h", "data_from": "2026-12-01", "data_to": "2026-12-20"}
    db.session.commit()
    try:
        assert "about 10,000,000 series" in X.guard_sql(m, "SELECT value FROM node_load1")
        none = json.dumps({"rows": [{"v": None}]})
        n = X.window_note(m, "SELECT AVG(value) AS v FROM node_load1", none)
        assert "the last 24 h before now" in n and "node_load1 from 2026-12-01 to 2026-12-20" in n
        for sql, content in (("SELECT AVG(value) FROM node_load1 WHERE ts > 1", none), ("SELECT AVG(value) FROM node_load1", "x"), ("SELECT AVG(value) FROM node_load1", json.dumps({"rows": [{"v": 1}]})), ("SELECT DISTINCT instance FROM node_load1", json.dumps({"rows": []})),
                             ("SELECT AVG(value) FROM no_such", none), ("SELECT AVG(value FROM", none)):
            assert X.window_note(m, sql, content) is None, sql
        assert X.window_note(m, "SELECT COUNT(*) FROM node_load1", json.dumps({"first_rows": [{"n": 0}]}))
    finally:
        o.stats = kept
        db.session.commit()
