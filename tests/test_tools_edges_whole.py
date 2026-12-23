"""The agent's tools at their edges: a table that cannot be read, a day that does not answer, nothing to compare, a value nobody measured,
a file of another user. Each says so or goes on with the rest; none loses the answer."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import time
import types

import pytest
import sqlbox
from test_health_usual import _Conn, _Series
from test_knowledge import world  # noqa: F401  (the fixture)

AT = dt.datetime(2026, 9, 23, 6, 0)


@pytest.fixture()
def T(world, monkeypatch, tmp_path):  # noqa: F811
    from superset.extensions import security_manager

    from supagent import tools

    monkeypatch.setattr(tools, "_export_dir", lambda: str(tmp_path))
    monkeypatch.setattr(tools, "_table_database", lambda table, ref: world["jobs"])
    monkeypatch.setattr(security_manager, "raise_for_access", lambda **kw: None)
    return tools


def known(world, table, time_field="ts", kind=None, **fields):  # noqa: F811
    """A table of the dictionary: its fields, {name: (type, values)}."""
    from superset.extensions import db

    from supagent.knowledge.store import upsert

    upsert(world["run"], world["s_jobs"], "index", "", table, {"stats": {"time_field": time_field, **({"kind": kind} if kind else {})}})
    for f, (data_type, values) in fields.items():
        upsert(world["run"], world["s_jobs"], "field", table, f, {"data_type": data_type, "stats": {"cardinality": len(values), "values": values}})
    db.session.commit()


def as_admin(f, *a, **k):
    from supagent.security import acting_as

    with acting_as("admin"):
        return f(*a, **k)


# ------------------------------------------------------------------ what some rows share
def spans(world, monkeypatch, **kw):  # noqa: F811
    known(world, "zqspans", kind={"kind": "spans", "host": "pod"}, svc=("keyword", ["a", "b"]), pod=("keyword", ["p1", "p2", "p3"]), err=("keyword", ["false", "true"]))
    rows = [(AT + dt.timedelta(seconds=i), "ab"[i % 2], f"p{i % 3 + 1}", "true" if i % 3 == 0 and i % 2 == 0 else "false") for i in range(240)]
    return sqlbox.install(monkeypatch, {"zqspans": (["ts", "svc", "pod", "err"], rows), **kw.pop("more", {})}, **kw)


def test_what_they_share_down_to_the_switch_port(T, world, monkeypatch):  # noqa: F811
    from supagent.knowledge import inventory

    known(world, "zqpodlogs", kind={"kind": "logs", "pod": "pod", "node": "node"})
    known(world, "zqother", kind={"kind": "logs", "pod": "pod", "node": "node"})
    spans(world, monkeypatch, more={"zqpodlogs": (["pod", "node"], [("p1", "n1"), ("p2", "n2"), ("p3", "n9")])}, refuse=["zqother"])
    monkeypatch.setattr(inventory, "load", lambda: {"rows": {"n1": 1}, "index": {
        "n1": {"facts": {"rack": "R1"}, "rel": [("connected_to", "sw", "sw-1", "port 4"), ("runs_on", "x", "y", "")]},
        "n2": {"facts": {"rack": "R2"}, "rel": [("connected_to", "sw", "sw-2", "port 9")]}}})
    monkeypatch.setattr(inventory, "walk", lambda names, depth=2: {"p1": "on n1"})
    ask = ("zqspans", "2026-09-23 06:00", "2026-09-23 07:00")
    out = as_admin(T.what_they_share, *ask, "\"err\" = 'true'")
    by = {x["field"]: x for x in out["what_they_share"]}
    assert by["switch port (inventory)"]["all_of_them"] == "sw-1 port 4" and by["rack (inventory)"]["all_of_them"] == "R1"
    assert out["what_they_stand_on"] == {"p1": "on n1"} and by["pod"]["all_of_them"] == "p1" and out["of_interest"] == 40
    # nothing keeps the focus; no focus; a window upside down; no field of few values
    assert as_admin(T.what_they_share, *ask, "\"err\" = 'maybe'", fields=["svc"])["note"].startswith("no row of the window keeps")
    assert "focus:" in as_admin(T.what_they_share, *ask, "")["error"] and "end must" in as_admin(T.what_they_share, "zqspans", ask[2], ask[1], "\"err\" = 'true'")["error"]
    monkeypatch.setattr(T, "_group_fields", lambda *a, **k: [])
    assert "no field of few values" in as_admin(T.what_they_share, *ask, "\"err\" = 'true'")["error"]
    monkeypatch.setattr(T, "GROUP_SECONDS", -1)
    assert as_admin(T.what_they_share, *ask, "\"err\" = 'true'", fields=["svc"])["what_they_share"] == []


def test_what_is_below_the_rows_may_be_out_of_reach(T, world, monkeypatch):  # noqa: F811
    from supagent.knowledge import inventory

    spans(world, monkeypatch)
    monkeypatch.setattr(inventory, "load", lambda: {"rows": {"p1": 1}, "index": {"p1": {"facts": {"zone": "Z1"}, "rel": []}}})
    ask = ("zqspans", "2026-09-23 06:00", "2026-09-23 07:00", "\"err\" = 'true'")
    by = {x["field"]: x for x in as_admin(T.what_they_share, *ask)["what_they_share"]}              # the identity is itself the host
    assert by["rack (inventory)"]["all_of_them"] == "Z1"
    monkeypatch.setattr(T, "_shared_below", lambda *a: 1 / 0)
    assert as_admin(T.what_they_share, *ask)["what_they_share"]
    with T._rls_connection(world["jobs"]):
        monkeypatch.undo()


def test_the_nodes_of_no_row(T, world, monkeypatch):  # noqa: F811
    spans(world, monkeypatch)
    assert T._shared_below(world["jobs"], "zqspans", "pod", "\"ts\" < '2000-01-01'", "\"err\" = 'true'") == []


# ------------------------------------------------------------------ the records, and the related tables
def test_records_of_named_parts(T, world, monkeypatch):  # noqa: F811
    known(world, "zqchanges", target=("keyword", ["srv-1"]), started=("date", []), what=("text", []))
    known(world, "zqdeploys", target=("keyword", ["srv-1"]))
    rows = [(AT - dt.timedelta(hours=h), "srv-1", AT - dt.timedelta(hours=h), "", "_x", f"patch {h}") for h in (1, 30, -1)]
    sqlbox.install(monkeypatch, {"zqchanges": (["ts", "target", "started", "empty", "_id", "what"], rows)})
    monkeypatch.setattr(T, "_record_tables", lambda: [("zqchanges", ["target"], ["what"]), ("zqdeploys", [], []), ("zqdeploys", ["target"], [])])
    monkeypatch.setattr(T, "_table_database", lambda table, ref: 1 / 0 if table == "zqdeploys" else world["jobs"])
    out = as_admin(T.records_about, ["srv-1"], "2026-09-23 06:00")
    assert len(out["tables"]) == 1 and out["tables"][0]["records"] == 2 and out["tables"][0]["latest"][0] == {"target": "srv-1", "started": "2026-09-23 05:00", "what": "patch 1"}
    assert out["tables"][0]["just_after"][0]["what"] == "patch -1"
    monkeypatch.setattr(T, "_record_tables", lambda: [("zqdeploys", ["target"], [])])
    assert "no record table" in as_admin(T.records_about, ["srv-1"], "2026-09-23 06:00")["note"]


def test_related_tables(T, world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import KObject

    known(world, "zqchanges", app=("keyword", ["shop"]), note=("text", []))
    known(world, "zqlost", note=("text", []))
    join = {"to": "zqjobs", "keys": {"app": "APP"}, "description": "the changes of an application"}
    cat = {"indices": {"zqchanges": {"relationships": [join, {"to": "zqjobs", "keys": {"a": "b", "c": "d"}}]}, "zqgone": {"relationships": [{"to": "zqjobs", "keys": {"x": "APP"}}]}}}
    monkeypatch.setattr(T, "_catalog", lambda: cat)
    asked = sqlbox.install(monkeypatch, {"zqchanges": (["ts", "app", "note"], [(AT, "shop", "shop 2.0")])}, refuse=["zqgone"])

    def run(sql, described=False):
        with T._db_connection(None) as conn:
            cur = conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
            return (rows, [c[0] for c in cur.description]) if described else rows

    until = AT + dt.timedelta(hours=1)
    found = T._related(run, "zqjobs", world["jobs"], "APP", ["shop", "(none)"], until)
    assert [x["records"] for x in found] == [1] and found[0]["what"] == "the changes of an application" and asked
    assert T._related(run, "zqjobs", world["jobs"], "APP", ["(none)"], until) == []
    # a field nothing joins: who mentions the value; a value too short to be looked for, a table that cannot be read
    monkeypatch.setattr(T, "_neighbours", lambda table: {"zqlost": "", "zqchanges": "its changes"})
    found = T._related(run, "zqjobs", world["jobs"], "TEAM", ["shop"], until)
    assert [x["what"] for x in found] == ["its changes"] and T._related(run, "zqjobs", world["jobs"], "TEAM", ["ab"], until) == []
    monkeypatch.setattr(T, "_table_database", lambda table, ref: types.SimpleNamespace(id=-1))
    assert T._records(run, "zqchanges", world["jobs"], "1 = 1", until) is None                       # in another database
    assert db.session.query(KObject).filter_by(name="zqlost").count() == 1


# ------------------------------------------------------------------ metrics: health, the usual, the describing
def test_health_of_a_window(T, world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(T, "_metrics_database", lambda ref: world["metrics"])
    checks = {"memory_low": {"promql": "mem", "below": 12, "for": "10m"}, "broken": {"promql": "bad", "above": 1}}
    monkeypatch.setattr(T, "_catalog", lambda: {"checks": checks})
    conn = _Conn(no_data_days=())
    real = conn.query_range

    def query(expr, start, end, step):
        if expr == "bad" or len(conn.calls) > 3:
            raise RuntimeError("many-to-many matching not allowed")
        return real(expr, start, end, step)

    conn.client.query_range = query
    monkeypatch.setattr(T, "_promagg_connection", lambda d: conn)
    out = as_admin(T.check_health, "2026-09-24 02:00", "2026-09-24 05:00")
    assert out["errors"] == {"broken": "many-to-many matching not allowed"} and out["breach_count"] == 2
    monkeypatch.setattr(T, "HEALTH_USUAL_SECONDS", -1)
    conn.calls.clear()
    assert all("usual" not in b for b in as_admin(T.check_health, "2026-09-24 02:00", "2026-09-24 05:00")["breaches"])
    assert "end must" in as_admin(T.check_health, "2026-09-24 05:00", "2026-09-24 02:00")["error"]
    assert "longer than" in as_admin(T.check_health, "2020-09-24 05:00", "2026-09-24 02:00")["error"]
    assert "end must" in as_admin(T.compare_to_usual, "mem", "2026-09-24 05:00", "2026-09-24 02:00")["error"]
    assert "too long" in as_admin(T.compare_to_usual, "m" * 4001, "2026-09-24 02:00", "2026-09-24 05:00")["error"]


def test_a_time_with_its_zone(T):
    assert T._time_arg(_Conn(), "2026-09-24T02:00:00Z", 0) == T._time_arg(_Conn(), "2026-09-24 02:00", 0)


def test_the_levels_of_the_days_before(T, monkeypatch):
    conn = _Conn()
    day = 86_400_000
    conn.client.query_range = lambda expr, a, b, step: [_Series("n1", [0.0, 0.0], a, step), _Series("n2", [math.nan], a, step)]
    items = [{"labels": {"node": "n1"}, "avg": 0.0}, {"labels": {"node": "n1"}, "avg": 4.0}, {"labels": {"node": "n9"}, "avg": 1.0}, {"labels": {}}]
    said = T._levels_usual(conn, "x", 10 * day, 10 * day + 3_600_000, 60_000, items)
    assert said and items[0]["against_usual"] == "as on the previous days" and "no usual" in items[2]["against_usual"] and items[1]["against_usual"] != items[0]["against_usual"]
    assert T._levels_usual(conn, "x", 10 * day, 10 * day + 3_600_000, 60_000, [{"labels": {}}, {"labels": {"node": "n9"}, "avg": 1.0}]) is None
    monkeypatch.setattr(T, "USUAL_SECONDS", -1)
    assert T._levels_usual(conn, "x", 10 * day, 10 * day + 3_600_000, 60_000, items) is None            # one day read: no usual


def test_brief_crossings_of_the_named_only(T):
    s = [_Series("n1", [1.0, 99.0, 1.0], 0, 60_000), _Series("n2", [99.0], 0, 60_000), _Series("n3", [1.0], 0, 60_000)]
    out = T._excursions(_Conn(), s, "above", 90, 60_000, {"n1", "n3"})
    assert [x["labels"]["node"] for x in out] == ["n1"] and out[0]["minutes_beyond"] == 1


def test_the_metrics_described_of_two_tenants(T, world, monkeypatch, tmp_path):  # noqa: F811
    hour = 3_600_000
    first, last = 40 * hour, 100 * hour                                              # the data of the metric: from, to
    client = types.SimpleNamespace(tenants=lambda: ["red", "blue"], label_values=lambda lb, sel, a, b, limit: ["n1", "n2"],
                                   series=lambda sel, a, b, limit: ["s"] if a <= last and b >= first else [])
    metas = {"zq_up": types.SimpleNamespace(kind="gauge", unit="", help="Is it up", labels=["node"])}
    conn = types.SimpleNamespace(client=client, zone=_Conn.zone, now_ms=lambda: 168 * hour, schema_window_ms=0, list_tables=lambda: ["zq_up", "zq_lost"], table_meta=metas.get, close=lambda: None)
    monkeypatch.setattr(T, "_promagg_connection", lambda d: conn)
    monkeypatch.setattr(T, "_metrics_database", lambda ref: world["metrics"])
    cat = {"metrics": {"tables": {"zq_up": {"labels": {"node": "a server"}, "sql": ["SELECT 1"]}, "zq_lost": {}}}}
    text = "\n".join(T._describe_metrics(cat, set(), None))
    assert "tenants: red, blue" in text and "zq_up (gauge): Is it up" in text and "data from about 1970-01-02 1" in text and "node (a server): n1, n2" in text and "- zq_lost" not in text
    assert T._describe_metrics(cat, set(), "zq_no") == [] and "zq_up" in "\n".join(T._describe_metrics(cat, {"zq"}, "zq_up"))
    lo, hi = T._metric_range(conn, "x", 0, 168 * hour)
    assert abs(lo - first) <= hour and abs(hi - last) <= hour
    # what its data holds and its text does not say
    monkeypatch.setattr(T, "_label_values_of", lambda name: {name: {"result": ["ok", "error"], "pod": [str(i) for i in range(40)]}})
    assert "error" in T._live_label_note({"title": "metric zq_up", "text": "result: ok"}) and T._live_label_note({"title": "index x"}) == ""

    def none(ref):
        raise T.ToolError("no metrics database")
    monkeypatch.setattr(T, "_metrics_database", none)
    assert T._describe_metrics(cat, set(), None) == []


def test_the_metrics_database_of_the_catalog(T, world, monkeypatch):  # noqa: F811
    """A catalog nobody can read: the first metrics database; one that does not answer is passed over."""
    from supagent.security import acting_as

    monkeypatch.setattr(T, "_catalog", lambda: 1 / 0)
    monkeypatch.setattr(T, "_promagg_connection", lambda d: 1 / 0)
    rows = [world["jobs"], world["metrics"]]
    assert T._sql_database("SELECT 1 FROM zq_up", rows) is None and T._sql_database("SELECT * FROM promql('up')", rows) is world["metrics"]
    monkeypatch.setattr(T, "agent_databases", lambda found: [world["metrics"], world["metrics"], world["jobs"]])
    with acting_as("admin"):
        assert T._database(None, "promagg") is world["metrics"]
        monkeypatch.setenv("EXPORT_DATABASES", "metrics")
        with pytest.raises(T.ToolError, match="not found or not allowed"):
            T._database("jobs")
        with pytest.raises(T.ToolError, match="not a Prometheus"):
            monkeypatch.setattr(T, "_catalog", lambda: {})
            monkeypatch.setattr(T, "_database", lambda *a, **k: world["jobs"])
            T._metrics_database("jobs")


# ------------------------------------------------------------------ files, rights, small answers
def test_the_files_of_the_exports(T, tmp_path, monkeypatch):
    old, kept, alone = (tmp_path / n for n in ("old.csv", "new.csv", "alone.csv"))
    for p in (old, kept, alone):
        p.write_text("x")
    T._own(str(old))
    long_ago = time.time() - (T.EXPORT_KEEP_DAYS + 1) * 86400
    os.utime(old, (long_ago, long_ago))
    os.utime(alone, (long_ago, long_ago))
    T._cleanup()
    assert sorted(p.name for p in tmp_path.iterdir()) == ["new.csv"] and not T._mine(str(kept))
    assert T._kept_file("", "", (".csv",), str(tmp_path)) is None
    with pytest.raises(T.ToolError, match="no recipient"):
        T._check_recipients([])


def test_an_excel_of_every_kind_of_value(T, tmp_path):
    import openpyxl

    path = str(tmp_path / "x.xlsx")
    T._write_xlsx(path, ["a", "b", "c", "d", "e"], [(None, True, dt.datetime(2026, 1, 2, 3, 4), dt.date(2026, 1, 5), math.inf), ("=1+1", 1, 2.5, None, "x")], {"SQL": "SELECT 1"})
    ws = openpyxl.load_workbook(path)["data"]
    assert [c.value for c in ws[2]] == [None, True, dt.datetime(2026, 1, 2, 3, 4), dt.datetime(2026, 1, 5), "inf"] and ws["A3"].value == "=1+1" and ws["A3"].data_type == "s"


def test_a_picture_with_nothing_to_cut(T):
    import io

    from PIL import Image

    def png(paint):
        im = Image.new("RGB", (40, 200), "white")
        if paint:
            im.paste("black", paint)
        out = io.BytesIO()
        im.save(out, format="PNG")
        return out.getvalue()

    blank, full, short = png(None), png((0, 0, 40, 190)), png((0, 0, 40, 50))
    assert T._trim_bottom(blank) == blank and T._trim_bottom(full) == full
    assert Image.open(io.BytesIO(T._trim_bottom(short))).height == 74


def test_the_statements_the_tools_accept(T, world):  # noqa: F811
    assert T._check_select('SELECT \\"a\\"\\nFROM t', 10)[0].startswith('SELECT "a"')
    with pytest.raises(T.ToolError, match="SQL syntax error"):
        T._check_select("SELECT FROM WHERE (", 10)
    assert T.unknown_tables(types.SimpleNamespace(backend="postgresql"), "SELECT 1 FROM x") == "" and T.unknown_tables(world["jobs"], "SELECT 1") == ""
    assert T._rls_refusal(world["jobs"], "SELECT 1") is None
    assert T._plain("x") == "x" and T._plain(1234.5) == "1,234" and T._plain(0.123456) == "0.123"


def test_a_chart_of_filters_and_its_query(T, world, monkeypatch):  # noqa: F811
    f = lambda **k: {"clause": "WHERE", "expressionType": "SIMPLE", "subject": "ts", **k}  # noqa: E731
    params = {"x_axis": "ts", "viz_type": "table", "metrics": ["count"], "adhoc_filters": [f(operator=">=", comparator="2026-01-01"), f(operator="TEMPORAL_RANGE", comparator="No filter"), {"expressionType": "SQL", "sqlExpression": "1 = 1"}]}
    fixed = T._time_range_fix(params)
    assert fixed["time_range"] == "2026-01-01 : " and [x.get("comparator") for x in fixed["adhoc_filters"]] == ["2026-01-01 : ", None]
    assert T._query_context(fixed, 1)["queries"][0]["filters"] == [] and T._ensure_query_context(-1) is None


def test_what_another_user_may_not_see(T, world, monkeypatch):  # noqa: F811
    from superset.extensions import db, security_manager as sm
    from superset.models.slice import Slice
    from superset.reports.models import ReportSchedule

    from supagent.security import acting_as

    admin = sm.find_user(username="admin")
    chart = Slice(slice_name="Zq only admin", datasource_id=1, datasource_type="table", viz_type="table", params="{}")
    report = ReportSchedule(type="Report", name="zq report", crontab="0 8 * * *", timezone="UTC", owners=[admin], recipients=[])
    db.session.add_all([chart, report])
    db.session.commit()
    ids = chart.id, report.id
    try:
        with acting_as("alice"):
            assert "zq report" not in [r["name"] for r in T.list_reports()]
            monkeypatch.setattr(sm, "can_access", lambda *a, **k: False)
            assert "may not create reports" in T.create_report(T.ReportRequest(name="x", email_recipients=["a@example.com"]))["error"]
            monkeypatch.setattr(sm, "raise_for_access", lambda **kw: 1 / 0)
            assert T._find_id("chart", "Zq only admin") is None
        assert "zq report" in [r["name"] for r in as_admin(T.list_reports)]
    finally:
        monkeypatch.undo()
        db.session.delete(db.session.get(Slice, ids[0]))
        db.session.delete(db.session.get(ReportSchedule, ids[1]))
        db.session.commit()


def test_eleven_charts_looked_at_now(T, monkeypatch):
    from supagent.knowledge import charts as K

    monkeypatch.setattr(K, "charts_to_scan", lambda n: [types.SimpleNamespace(id=-i, slice_name=f"c{i}", dashboards=[]) for i in range(1, 13)])
    monkeypatch.setattr(K, "scans_of", lambda ids: {})
    monkeypatch.setattr(K, "may_see", lambda s: (s.id != -1, True))
    monkeypatch.setattr(K, "look", lambda s, now: {"status": "ok", "findings": []})
    out = as_admin(T.chart_anomalies, look_now=True)
    said = json.dumps(out)
    assert said.count('"not looked at"') == 1 and '"c1"' not in said and '"c12"' in said


def test_labels_of_business_dates(T):
    cal = pytest.importorskip("osagg.calendar")
    conn = types.SimpleNamespace(label_cutoff=dt.time(0, 0), label_date_format="%Y%m%d", label_now=dt.datetime(2026, 9, 24, 12, 0), label_source="POSITION_DATE")
    assert cal and T._labels_of_dates(conn, ["20260923"], conn.label_now) and T._labels_of_dates(conn, ["soon"], conn.label_now) == []
    assert T._earlier_dates(types.SimpleNamespace(), ["D-1"], dt.timedelta(1)) is None and "POSITION_DATE" in T._earlier_dates(conn, ["D-1"], dt.timedelta(1), conn.label_now)


def test_the_profile_of_an_index(T, tmp_path, monkeypatch):
    (tmp_path / ".profile.json").write_text("{cut")
    assert T._profile(types.SimpleNamespace(table_meta=lambda n: None), "zq", None) == {}
    assert T._spellings("zq-none", "f", ["a"]) == []


# ------------------------------------------------------------------ the logs
def test_a_pattern_read_where_it_is(T):
    from supagent.knowledge import logs as L

    key = L.shape("timeout after 30 ms on srv-1").key

    def run(sql):
        if "GROUP BY" in sql:
            if '"bad"' in sql:
                raise RuntimeError("fielddata is disabled")
            return [("shop", 4), (None, 2)]
        if "part-2" in sql:
            raise RuntimeError("closed")
        return [("timeout after 31 ms on srv-2", AT), ("another line", AT)]

    p = {"where": {}}
    T._own_lines(p, key, run, "TRUE", "logs", "msg", "ts", ["app", "bad"], ["part-1"], "")
    assert p["where_counted"] == {"app"} and dict(p["where"]["app"]) == {"shop": 4} and p["read"] == 1
    q = {"where": {}}
    T._own_lines(q, key, run, "TRUE", "logs", "msg", "ts", [], ["part-1", "part-2"], "")
    assert "read" not in q


def test_logs_that_do_not_fit(T):
    pats = [{"verdict": "as usual" if i % 2 else "new", "wordings": ["w" * 50] * 3, "example": "e" * 80, "where": {"app": "a" * 60}} for i in range(12)]
    out = T._fitted_logs({"patterns": [dict(p) for p in pats]}, 900)
    assert len(out["patterns"]) == 4 and all(p["verdict"] == "new" and "example" not in p for p in out["patterns"])
    usual = T._fitted_logs({"patterns": [dict(p) for p in pats if p["verdict"] == "as usual"]}, 100)["patterns"]
    assert "where" not in usual[0]
