"""Superset's tools for the agent: a query's error with the way out, the datasets a user may use, a calculation saved as a dataset once,
the tries no chart uses taken away; and the Grafana tools with every answer Grafana gives."""
from __future__ import annotations

import datetime as dt
import decimal
import json

import pytest

from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401
from test_tools_whole import T, world  # noqa: F401


def test_a_value_as_text(ctx):
    from supagent.tools_superset import _plain

    assert [_plain(v) for v in (dt.datetime(2026, 12, 23, 10), dt.date(2026, 12, 23), decimal.Decimal("1.5"), float("nan"), b"\x01", None, 3)] == ["2026-12-23 10:00:00", "2026-12-23", 1.5, None, "01", None, 3]


@pytest.mark.parametrize("said,hint", [("x: WHERE term evaluated in memory", "WHERE_HINT"), ("LEFT_WHERE", "LEFT_WHERE_HINT"), ("JOIN_REFUSED", "JOIN_HINT"), ("the filter cannot run in OpenSearch", "STEPS_HINT")])
def test_the_way_out_of_an_error(T, world, monkeypatch, said, hint):  # noqa: F811
    import re

    from supagent import tools_superset as S

    monkeypatch.setattr(S, "LEFT_WHERE", re.compile("LEFT_WHERE"))
    monkeypatch.setattr(S, "JOIN_REFUSED", re.compile("JOIN_REFUSED"))

    def refused(*a, **k):
        raise RuntimeError(said)

    monkeypatch.setattr(S, "_run", refused)
    out = S.execute_sql(S.ExecuteSqlRequest(database_id=world["logs"], sql="SELECT 1"))
    assert out["success"] is False and out["error"].endswith(getattr(S, hint).strip()) or getattr(S, hint).strip()[:40] in out["error"], out


def test_queries_refused_before_and_explained_after(T, world, monkeypatch):  # noqa: F811
    from supagent import tools_superset as S

    q = lambda db_id, sql: S.execute_sql(S.ExecuteSqlRequest(database_id=db_id, sql=sql))  # noqa: E731
    assert "not one the agent may use" in q(999999, "SELECT 1")["error"] and "SUM(increase)" in q(world["metrics"], "SELECT SUM(value) FROM http_requests_total")["error"]
    e = q(world["logs"], "SELECT aplication FROM \"logs-shop-*\" LIMIT 2")["error"]
    assert "app" in e
    monkeypatch.setattr(S, "_run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("AVG(SUM(rate)) is not possible")))
    assert "one level only" in q(world["metrics"], "SELECT AVG(value) FROM node_load1")["error"]
    monkeypatch.setattr(S, "_run", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("this is not supported")))
    assert "What this database can run" in q(world["metrics"], "SELECT AVG(value) FROM node_load1")["error"]


def test_the_datasets_a_user_may_use(T, world):  # noqa: F811
    from supagent import tools_superset as S

    got = S.list_datasets(S.ListDatasetsRequest(search="node_load", database_id=world["metrics"]))
    assert [d["table_name"] for d in got["datasets"]] == ["node_load1"] and S.list_datasets()["count"] >= 2 and S.list_datasets(S.ListDatasetsRequest(page_size=1))["count"] == 1
    i = S.get_dataset_info(S.DatasetInfoRequest(identifier=world["ds"]))
    assert i["table_name"].startswith("logs-shop") and "not found or not allowed" in S.get_dataset_info(S.DatasetInfoRequest(identifier=999999))["error"]


def test_a_calculation_saved_as_a_dataset(T, world, monkeypatch):  # noqa: F811
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db, security_manager

    from supagent import tools_superset as S

    make = lambda sql, name="Errors by app", d=world["logs"]: S.create_virtual_dataset(S.VirtualDatasetRequest(database_id=d, sql=sql, name=name))  # noqa: E731
    sql = 'SELECT app, COUNT(*) AS n FROM "logs-shop-*" GROUP BY app ORDER BY n DESC'
    one = make(sql)
    made = [one.get("dataset_id")]
    try:
        assert one["reused"] is False and {c["name"] for c in one["columns"]} == {"app", "n"}, one
        assert make(sql + ";")["reused"] is True
        two = make('SELECT level, COUNT(*) AS n FROM "logs-shop-*" GROUP BY level')
        made.append(two["dataset_id"])
        assert two["name"] == "Errors by app (2)"
        assert "give the query" in make("")["error"] and "not found or not allowed" in make(sql, d=999999)["error"] and "time window" in make("SELECT ts, value FROM promql('up')", d=world["metrics"])["error"]
        assert "was not created" in make("SELECT nothing FROM", name="Broken")["error"]
        step = lambda tool, args, res: {"tool": tool, "called": tool, "status": "done", "args": args, "result": res}  # noqa: E731
        trace = [step("create_virtual_dataset", {}, json.dumps(x)) for x in (one, two)] + [step("create_virtual_dataset", {}, "{broken"), {"tool": "x", "status": "error"}]
        assert S.drop_unused_datasets(trace) == []                                                    # no chart saved: kept
        assert S.drop_unused_datasets(trace + [step("generate_chart", {"request": {"dataset_id": one["dataset_id"], "save_chart": True}}, "{}")]) == [two["dataset_id"]]
        assert db.session.get(SqlaTable, two["dataset_id"]) is None and db.session.get(SqlaTable, one["dataset_id"]) is not None
        monkeypatch.setattr(security_manager, "can_access", lambda *a: False)
        assert "may not create datasets" in make(sql)["error"]
    finally:
        monkeypatch.undo()
        db.session.rollback()
        db.session.query(SqlaTable).filter(SqlaTable.id.in_([i for i in made if i])).delete(synchronize_session=False)
        db.session.commit()
    assert S.osagg_safe("SELECT (", "osagg") == "SELECT (" and S.osagg_safe("SELECT a FROM t ORDER BY a", "osagg").startswith("SELECT * FROM (") and "agent_query" not in S.osagg_safe("SELECT * FROM (SELECT a FROM t ORDER BY a) x", "osagg")


def test_the_grafana_tools(T, world, monkeypatch):  # noqa: F811
    from supagent import grafana as G, tools_grafana as TG

    said = {}

    def give(name, default):
        def f(*a, **k):
            v = said.get(name, default)
            if isinstance(v, Exception):
                raise v
            return v(*a, **k) if callable(v) else v
        monkeypatch.setattr(G, name, f)

    rule = {"uid": "r1", "title": "Slow", "folder": "Shop"}
    give("dashboard", {"title": "Shop"})
    give("alert_rule", rule)
    give("alert_rules", [rule])
    give("watch", {"panels": []})
    give("uses", {"panels": []})
    give("dashboards", [])
    give("folders", [{"uid": "f", "title": "Shop", "path": "Shop"}])
    assert TG.grafana_dashboard("Shop")["note"] == TG.DATA_NOTE and TG.grafana_alert_rule("r1")["title"] == "Slow" and TG.grafana_watch("shop")["note"] and TG.grafana_alerts(team="x")["count"] == 1
    said["alert_rule"] = lambda uid: rule if uid == "r1" else (_ for _ in ()).throw(G.GrafanaError("404"))
    assert TG.grafana_alert_rule("slow")["uid"] == "r1"                                               # by its title
    said["alert_rules"] = [rule, {**rule, "uid": "r2", "title": "Slower"}]
    assert len(TG.grafana_alert_rule("slo")["several rules match"]) == 2
    said["alert_rules"] = []
    assert "no alert rule" in TG.grafana_alert_rule("none")
    down = G.GrafanaError("does not answer")
    said.update({k: down for k in ("dashboard", "alert_rules", "watch", "uses", "dashboards", "folders")})
    for f in (lambda: TG.grafana_dashboard("x"), lambda: TG.grafana_alerts(), lambda: TG.grafana_watch("x"), lambda: TG.grafana_metric_uses("up"), lambda: TG.grafana_dashboards(), lambda: TG.grafana_folders()):
        assert "does not answer" in str(f())
    from supagent import grafana_rules as R

    monkeypatch.setattr(R, "sources", lambda **k: [{"source": "memory:1", "text": "alert when load > 5"}])
    assert TG.grafana_rule_sources("load")["count"] == 1
    monkeypatch.setattr(R, "sources", lambda **k: (_ for _ in ()).throw(down))
    assert "does not answer" in TG.grafana_rule_sources()
