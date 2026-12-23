"""The full agent's tools, each called as the agent calls it, on the played platform's real drivers. No mail and no browser: both are played."""
from __future__ import annotations

import io
import json
import os
import stat

import pytest

from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401

DAY = ("2026-12-22 10:00", "2026-12-23 10:00")


@pytest.fixture(scope="module")
def world(full, tmp_path_factory):  # noqa: F811
    """The platform learned (no LLM), a dataset of the logs, one of a metric, two charts, a dashboard."""
    import osagg.metadata
    import promagg.dbapi

    from superset.connectors.sqla.models import SqlaTable, SqlMetric
    from superset.extensions import db, security_manager as sm
    from superset.models.core import Database
    from superset.models.dashboard import Dashboard
    from superset.models.slice import Slice

    from supagent.knowledge.learner import run_learning

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()
    run_learning("test", None, llm=False)
    _set(agent__databases=["played-metrics", "played-logs"])
    os.environ["SUPAGENT_EXPORT_DIR"] = str(tmp_path_factory.mktemp("exports"))
    ids = {d.database_name: d for d in db.session.query(Database).filter(Database.database_name.in_(("played-metrics", "played-logs")))}
    admin = sm.find_user(username="admin")
    logs_ = SqlaTable(table_name="logs-shop-2026.12.22", database=ids["played-logs"], schema="default")
    load = SqlaTable(table_name="node_load1", database=ids["played-metrics"], schema="default")
    load.metrics = [SqlMetric(metric_name="load", expression="AVG(value)")]
    db.session.add_all([logs_, load])
    db.session.commit()
    params = {"viz_type": "echarts_timeseries_line", "x_axis": "@timestamp", "metrics": ["count"], "groupby": ["app"], "adhoc_filters": [
        {"clause": "WHERE", "expressionType": "SIMPLE", "subject": "@timestamp", "operator": ">=", "comparator": "2026-12-22"},
        {"clause": "WHERE", "expressionType": "SIMPLE", "subject": "@timestamp", "operator": "<", "comparator": "2026-12-23"},
        {"clause": "WHERE", "expressionType": "SIMPLE", "subject": "level", "operator": "==", "comparator": "ERROR"}]}
    charts = [Slice(slice_name="Errors per hour", datasource_id=logs_.id, datasource_type="table", viz_type=params["viz_type"], params=json.dumps(params), owners=[admin]),
              Slice(slice_name="Load now", datasource_id=load.id, datasource_type="table", viz_type="big_number_total", params=json.dumps({"viz_type": "big_number_total", "metric": "load"}), owners=[admin])]
    dash = Dashboard(dashboard_title="Shop in Superset", slices=charts, owners=[admin], published=True)
    db.session.add_all([*charts, dash])
    db.session.commit()
    out = {"logs": ids["played-logs"].id, "metrics": ids["played-metrics"].id, "chart": charts[0].id, "number": charts[1].id, "dash": dash.id, "ds": logs_.id}
    yield out
    db.session.rollback()
    for x in (dash, *charts, logs_, load):
        db.session.delete(db.session.merge(x))
    db.session.commit()
    os.environ.pop("SUPAGENT_EXPORT_DIR", None)
    _set(agent__databases=None)


@pytest.fixture()
def T(world):
    from supagent import tools
    from supagent.security import acting_as

    with acting_as("admin"):
        yield tools


@pytest.fixture()
def mail(monkeypatch):
    from superset.utils import core

    sent = []
    monkeypatch.setattr(core, "send_email_smtp", lambda to, subject, page, config, files=None, images=None, **k: sent.append({"to": to, "subject": subject, "page": page, "files": files, "images": images}))
    return sent


@pytest.fixture()
def browser(monkeypatch, tmp_path):
    """A Chromium that writes the image it is asked for."""
    from PIL import Image

    b = io.BytesIO()
    im = Image.new("RGB", (200, 400), "white")
    im.paste((200, 0, 0), (10, 10, 100, 60))
    im.save(b, format="PNG")
    (tmp_path / "one.png").write_bytes(b.getvalue())
    exe = tmp_path / "chromium"
    exe.write_text(f"#!/bin/sh\nfor a in \"$@\"; do case $a in --screenshot=*) cp {tmp_path}/one.png \"${{a#--screenshot=}}\";; esac; done\n", encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CHROMIUM_BIN", str(exe))
    return b.getvalue()


SQL = 'SELECT app, COUNT(*) AS n FROM "logs-shop-2026.12.22" GROUP BY app ORDER BY n DESC'
SERIES = 'SELECT level, app, COUNT(*) AS n FROM "logs-shop-2026.12.22" GROUP BY level, app'


def test_an_excel_extract(T, world, mail):
    r = T.export_excel(SQL, world["logs"], "orders", "Orders", email_to=["ops@example.com"])
    assert r.get("rows") == 4 and r["columns"] == ["app", "n"] and os.path.getsize(r["path"]) > 1000 and not r["truncated"], r
    assert mail[0]["to"] == "ops@example.com" and mail[0]["files"] == [r["path"]]
    cut = T.export_excel(SQL.replace("ORDER BY n DESC", "ORDER BY n DESC LIMIT 2"), world["logs"])
    assert cut["limited_by_sql"] == 2 and "LIMIT 2" in cut["note"]
    assert "error" in T.export_excel('SELECT * FROM "no-such-index"', world["logs"]) and "error" in T.export_excel("DELETE FROM x", world["logs"])


def test_an_image_from_a_query(T, world, browser):
    for kind, sql in (("bar", SQL), ("line", SERIES), ("bar", SERIES)):
        r = T.chart_from_sql(sql, kind, "Logs", "lines", world["logs"])
        assert r.get("rows") and r["bytes"] == len(browser), r
    assert "label column" in T.chart_from_sql('SELECT COUNT(*) AS n FROM "logs-shop-2026.12.22"', database=world["logs"])["error"]


def test_no_browser_is_said(T, world, monkeypatch, tmp_path):
    exe = tmp_path / "chromium"
    exe.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    exe.chmod(0o755)
    monkeypatch.setenv("CHROMIUM_BIN", str(exe))
    assert "Chromium made no image" in T.chart_from_sql(SQL, database=world["logs"])["error"]
    monkeypatch.delenv("CHROMIUM_BIN")
    monkeypatch.setenv("PATH", str(tmp_path / "nothing"))
    assert "no Chromium on this host" in T.chart_from_sql(SQL, database=world["logs"])["error"] and T.screenshots_possible() is False


def test_a_screenshot_of_a_chart_a_link_and_a_dashboard(T, world, browser, monkeypatch):
    from superset.utils import screenshots as S

    seen = []
    for c in (S.ChartScreenshot, S.DashboardScreenshot):
        monkeypatch.setattr(c, "get_screenshot", lambda self, user=None, **k: seen.append(self.url) or browser)
    assert T.chart_image(world["chart"])["bytes"] == len(browser) and T.chart_image(explore_url="/explore/?form_data_key=abc")["bytes"] == len(browser)
    d = T.chart_image(dashboard_id=world["dash"])
    assert d["bytes"] < len(browser) and len(seen) == 3                                    # the empty bottom of the page is cut off
    for kw, why in (({"chart_id": 999999}, "chart 999999 not found"), ({"dashboard_id": 999999}, "dashboard 999999 not found"), ({}, "give chart_id"),
                    ({"explore_url": "/explore/?x=1"}, "must contain")):
        assert why in T.chart_image(**kw)["error"]
    for c in (S.ChartScreenshot, S.DashboardScreenshot):
        monkeypatch.setattr(c, "get_screenshot", lambda self, user=None, **k: None)
    assert "no screenshot" in T.chart_image(world["chart"])["error"] and "no screenshot" in T.chart_image(dashboard_id=world["dash"])["error"]


def test_a_mail_with_everything(T, world, mail, browser, monkeypatch):
    from superset.utils import screenshots as S

    monkeypatch.setattr(S.ChartScreenshot, "get_screenshot", lambda self, user=None, **k: browser)
    made = T.chart_from_sql(SQL, database=world["logs"])
    r = T.send_email(["ops@example.com"], "State", "Hello ![the chart](x)\n\n| a | b |\n|---|---|\n| x | 12 |\n\n" + "word " * 400, sql=SQL, database=world["logs"], max_table_rows=2,
                     chart_sqls=[{"sql": SQL, "kind": "bar", "title": "Logs", "database": world["logs"]}], image_paths=[made["id"]], chart_ids=[world["chart"]], excel_sql=SQL, excel_name="logs")
    assert r["sent_to"] == ["ops@example.com"] and r["images"] == 3 and r["table_rows"] == 2 and r["excel"]["rows"] == 4, r
    page = mail[0]["page"]
    assert "First 2 rows" in page and page.count("cid:chart") == 3 and "Sent by the Superset assistant" in page and max(map(len, page.split("\n"))) <= 998
    x = T.export_excel(SQL, world["logs"])
    assert "not made again" in T.send_email(["ops@example.com"], "S", "b", excel_sql=SQL, attach_paths=[x["id"]])["excel"]
    monkeypatch.setenv("EMAIL_MAX_ATTACH_MB", "0")
    assert T.send_email(["ops@example.com"], "S", "b", attach_paths=[x["id"]])["attached"] == [] and "too big to attach" in mail[-1]["page"]
    n = len(mail)
    assert "error" in T.send_email(["not an address"], "S", "b") and "error" in T.send_email(["ops@example.com"], "S", "b", attach_paths=["/etc/passwd"]) and len(mail) == n


def test_promql_as_the_agent_asks_it(T, world):
    m = world["metrics"]
    r = T.promql_query("sum by (app) (rate(http_requests_total[5m]))", "now-6h", "now", "5m", m)
    assert r["series_count"] == 4 and r["step"] == "5m" and r["against_usual"] and r["series"][0]["labels"]["app"], r
    assert T.promql_query("node_load1", *DAY, database=m, max_series=3)["truncated"] is True
    whole = T.promql_query("sum(increase(http_requests_total[1h]))", "2026-12-23 08:00", "2026-12-23 09:00", database=m)
    assert whole["step"] == "instant" and whole["note"] == T.WINDOW_NOTE
    assert "names no existing metric" in T.promql_query("http_requests_totals", database=m)["hint"] and T.promql_query('node_load1{instance="nowhere"}', database=m)["hint"]
    for kw, why in (({"expr": "x" * 4001}, "too long"), ({"expr": "up", "start": "2020-01-01", "end": "2026-01-01"}, "longer than"), ({"expr": "up", "start": DAY[0], "end": DAY[1], "step": "1s"}, "too many points"),
                    ({"expr": "sum(("}, ""), ({"expr": "up", "database": world["logs"]}, "")):
        assert why in T.promql_query(**{"database": m, **kw})["error"]


def test_compared_with_its_usual_and_with_the_others(T, world):
    r = T.compare_to_usual("sum(rate(http_requests_total[5m]))", *DAY, weeks=1, database=world["metrics"])
    assert "error" not in r, r
    t = '"logs-shop-*"'.strip('"')
    g = T.compare_groups(t, *DAY, group_by=["app"], database=world["logs"], days=2)
    assert "error" not in g, g
    s = T.what_they_share(t, *DAY, focus="level = 'ERROR'", database=world["logs"])
    assert "error" not in s, s
    logs_ = T.compare_logs(t, *DAY, days=2, database=world["logs"])
    assert isinstance(logs_, dict)
    assert "error" in T.compare_groups("no-such", *DAY, database=world["logs"]) and "error" in T.what_they_share("no-such", *DAY, focus="a = 1", database=world["logs"])


def test_alerts_and_health(T, world, monkeypatch):
    r = T.list_alerts(world["metrics"])
    assert "rules" in r or "error" in r, r
    from promagg.client import PromClient as Client

    monkeypatch.setattr(Client, "alerts", lambda self: [{"labels": {"alertname": "Slow"}, "state": "firing", "activeAt": "x", "value": "1", "annotations": {"summary": "slow"}}], raising=False)
    monkeypatch.setattr(Client, "rules", lambda self: [{"name": "g", "rules": [{"type": "alerting", "name": "Slow", "query": "up", "state": "firing", "health": "ok"}, {"type": "recording", "name": "r"}]}], raising=False)
    r = T.list_alerts(world["metrics"])
    assert r["alerts"][0]["name"] == "Slow" and [x["name"] for x in r["rules"]] == ["Slow"]
    from supagent.knowledge.catalog import delete_entry, import_catalog
    from supagent.models import Entry

    import_catalog("checks:\n  load:\n    description: The load of a server\n    promql: node_load1\n    unit: ''\n    above: 55\n    for: 5m\nmetrics:\n  description: The shop's metrics\n  tables:\n    node_load1:\n"
                   "      description: Load of a server\n      synonyms: [charge]\n      labels: {instance: the server}\n      sql: ['SELECT AVG(value) FROM node_load1']\n"
                   "      saved_metrics: {avg_load: {sql: AVG(value), description: Mean, label: Mean load}}\n", by="test")
    try:
        r = T.check_health(*DAY, database=world["metrics"])
        assert "load" in json.dumps(r), r
        assert "error" not in T.check_health(*DAY, entities=["srv-1"], checks=["load"], database=world["metrics"])
        assert "error" in T.check_health(*DAY, checks=["no-such-check"], database=world["metrics"])
        _set(learn__databases=["played-metrics"])
        T.push_metrics()
        T.push_metrics()
    finally:
        _set(learn__databases=["played-metrics", "played-logs"])
        from superset.extensions import db

        for e in db.session.query(Entry).filter(Entry.deleted_at.is_(None)).all():
            delete_entry(e.id, "test")


def test_the_scheduled_reports(T, world):
    from superset.extensions import db
    from superset.reports.models import ReportSchedule

    R = T.ReportRequest
    who = {"email_recipients": ["ops@example.com"]}
    try:
        a = T.create_report(R(name="Shop every day", dashboard_title="shop in superset", email_subject="Shop", custom_width=1600, **who))
        b = T.create_report(R(name="Errors as a table", chart_name="Errors per hour", report_format="CSV", **who))
        assert a.get("target") == {"dashboard": world["dash"]} and b.get("target") == {"chart": world["chart"]}, (a, b)
        rows = {r["name"]: r for r in T.list_reports()}
        assert rows["Shop every day"]["recipients"] == ["ops@example.com"] and rows["Errors as a table"]["format"] == "CSV"
        assert "not created" in T.create_report(R(name="Shop every day", dashboard_id=world["dash"], **who))["error"]
        for kw, why in (({"dashboard_title": "none like it"}, "no dashboard titled"), ({"chart_name": "none like it"}, "no chart named"), ({}, "missing target"),
                        ({"dashboard_id": 1, "chart_id": 1}, "missing target"), ({"chart_id": 999999}, "not found"), ({"dashboard_id": world["dash"], "email_recipients": ["nobody"]}, "")):
            assert why in T.create_report(R(name="x", **{**who, **kw}))["error"]
    finally:
        for x in db.session.query(ReportSchedule).all():
            db.session.delete(x)
        db.session.commit()


def test_a_charts_time_filters_become_its_time_range(T, world):
    from superset.extensions import db
    from superset.models.slice import Slice

    r = T.fix_chart_time_range(world["chart"])
    assert r == {"chart_id": world["chart"], "time_range": "2026-12-22 : 2026-12-23"}
    kept = json.loads(db.session.get(Slice, world["chart"]).params)["adhoc_filters"]
    assert [f["operator"] for f in kept] == ["==", "TEMPORAL_RANGE"]
    assert "no filter" in T.fix_chart_time_range(world["chart"])["note"] and "not found" in T.fix_chart_time_range(999999)["error"]
    assert T.refresh_query_context(world["chart"]) and T.refresh_query_context(world["number"]) and not T.refresh_query_context(999999)
    q = json.loads(db.session.get(Slice, world["chart"]).query_context)["queries"][0]
    assert q["time_range"] == "2026-12-22 : 2026-12-23" and q["filters"] == [{"col": "level", "op": "==", "val": "ERROR"}]


@pytest.mark.parametrize("params,columns,queries", [
    ({"viz_type": "table", "query_mode": "raw", "all_columns": ["a", "b"]}, ["a", "b"], 1), ({"viz_type": "pie", "metric": "count", "groupby": ["app"], "timeseries_limit_metric": "count"}, ["app"], 1),
    ({"viz_type": "mixed_timeseries", "x_axis": "ts", "time_grain_sqla": "PT1H", "metrics": ["a"], "metrics_b": ["b"]}, None, 2)])
def test_the_query_context_of_a_chart(T, params, columns, queries):
    c = T._query_context(params, 7)
    assert len(c["queries"]) == queries and (columns is None or c["queries"][0]["columns"] == columns)


def test_what_the_data_contains(T, world, monkeypatch):
    from supagent.knowledge import describe as D

    for kw in ({"topic": "requests of the shop"}, {"index": "node_load1"}, {"topic": "errors", "index": "no_such_metric"}, {}):
        assert len(T.describe_data(**kw)) > 50
    monkeypatch.setattr(D, "describe", lambda *a, **k: None)                          # nothing learned yet: read from the sources
    monkeypatch.setattr(T, "_catalog", lambda: {"glossary": {"failed": "level = 'ERROR'"}, "checks": {"load": {}}, "indices": {"logs-shop-2026.12.22": {
        "description": "The shop's logs", "time_field": "@timestamp", "relationships": [{"to": "servers", "keys": {"host": "name"}, "description": "the server"}],
        "fields": {"app": {"description": "the application", "synonyms": ["service"], "unit": ""}, "duration_ms": {"unit": "ms"}}}},
        "metrics": {"description": "all", "label_relationships": [{"label": "instance", "index": "servers", "field": "name"}], "tables": {"node_load1": {"description": "Load", "labels": {"instance": "the server"}, "sql": ["SELECT 1"]}}}})
    a = T.describe_data()
    assert "Business terms:" in a and "failed: level = 'ERROR'" in a, a[:600]
    for kw in ({"topic": "load of servers"}, {"index": "node_load1"}, {"index": "logs-shop-2026.12.22"}, {"index": "wrong_name"}):
        assert isinstance(T.describe_data(**kw), str)


def test_the_changes_and_the_chats(T):
    assert T.data_changes(30)["count"] >= 0 and "knowledge store only" in T.search_my_chats("errors")["error"]
    assert isinstance(T.chart_anomalies(), dict)


def test_the_small_parts_of_a_mail(T):
    assert T._fmt(1_500_000, True) == "1.5M" and T._fmt(0.1234) == "0.123" and T._ticks(0) == [0.0] and T._ticks(100)[-1] >= 100
    assert "text-align:right" in T._html_table(["n", "x"], [(1200, "a<b"), (1.5, None)]) and "a&lt;b" in T._html_table(["x"], [("a<b",)])
    text, rest = T._place_images('<img alt="a" src="x"><img src="lost.png">', ["c1"])
    assert 'src="cid:c1" alt="a"' in text and "lost" not in text and rest == []
    assert T._trim_bottom(b"not an image") == b"not an image" and max(map(len, T._short_lines("x" * 2500).split("\n"))) == 900
