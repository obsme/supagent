"""A chart of Superset read by the light mode (light/reading.py, read_chart), by Superset itself on a database file: its own
measures and conditions, the usual periods on one connection, the access of who asks."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3

import pytest

from played import card

NOW = dt.datetime(2026, 9, 24, 23, 30)
DAY = dt.timedelta(days=1)


@pytest.fixture(scope="module")
def lab(app, tmp_path_factory):
    """A table of jobs, one a quarter of an hour for 40 days (RISK), four times more today; its charts."""
    path = tmp_path_factory.mktemp("jobs") / "jobs.db"
    base = sqlite3.connect(path)
    base.execute("create table jobs (ts timestamp, app text, status text, ms integer)")
    base.execute("create table names (app text)")
    t, rows = NOW - 40 * DAY, []
    while t < NOW:
        rows += [(f"{t:%Y-%m-%d %H:%M:%S}", "RISK", "OK", 100)] * (4 if t >= NOW - DAY else 1)
        rows.append((f"{t:%Y-%m-%d %H:%M:%S}", "PAY", "FAILED" if t.hour == 3 and t.minute == 30 else "OK", 200))
        t += dt.timedelta(minutes=15)
    base.executemany("insert into jobs values (?, ?, ?, ?)", rows)
    base.commit()
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable, SqlMetric, TableColumn
        from superset.extensions import db
        from superset.models.core import Database
        from superset.models.slice import Slice

        d = Database(database_name="values lab", sqlalchemy_uri=f"sqlite:///{path}")
        db.session.add(d)
        db.session.flush()
        jobs = SqlaTable(table_name="jobs", database_id=d.id, main_dttm_col="ts", columns=[
            TableColumn(column_name="ts", is_dttm=True, type="TIMESTAMP"), *[TableColumn(column_name=c, type="VARCHAR") for c in ("app", "status")],
            TableColumn(column_name="ms", type="INTEGER")], metrics=[SqlMetric(metric_name="runs", expression="COUNT(*)")])
        names = SqlaTable(table_name="names", database_id=d.id, columns=[TableColumn(column_name="app", type="VARCHAR")])
        db.session.add_all([jobs, names])
        db.session.flush()

        def chart(name, ds=None, **params):
            s = Slice(slice_name=name, viz_type="echarts_timeseries_line", datasource_id=(ds or jobs).id, datasource_type="table", params=json.dumps(params))
            db.session.add(s)
            db.session.flush()
            return s.id

        failed = [{"expressionType": "SIMPLE", "clause": "WHERE", "subject": "status", "operator": "==", "comparator": "FAILED"}]
        mean = {"expressionType": "SIMPLE", "aggregate": "AVG", "column": {"column_name": "ms"}, "label": "mean ms"}
        ids = {"runs": chart("Runs per app", x_axis="ts", metrics=["runs"], groupby=["app"]), "failed": chart("Failed", metrics=["runs"], adhoc_filters=failed),
               "mean": chart("Mean time", x_axis="ts", metrics=[mean], y_axis_format="DURATION"), "none": chart("Nothing", metrics=["runs"], adhoc_filters=[{**failed[0], "comparator": "LOST"}]),
               "level none": chart("No level", metrics=[mean], adhoc_filters=[{**failed[0], "comparator": "LOST"}]), "raw": chart("Last failures", query_mode="raw", all_columns=["ts"], adhoc_filters=failed),
               "no time": chart("No time", names, metrics=["count"]), "ratio": chart("Rate", metrics=[mean], number_format=".1%"), "lost": chart("Lost", metrics=["runs"])}
        db.session.get(Slice, ids["lost"]).datasource_id = 987654
        db.session.commit()
        ids.update(jobs=jobs.id, names=names.id, base=d.id)
        db.session.remove()
    yield ids, base
    with app.app_context():
        for key, x in ids.items():
            model = {"jobs": SqlaTable, "names": SqlaTable, "base": Database}.get(key, Slice)
            if key != "base":
                db.session.delete(db.session.get(model, x))
        db.session.flush()
        db.session.delete(db.session.get(Database, ids["base"]))
        db.session.commit()
        db.session.remove()


@pytest.fixture()
def read(ctx, lab):
    from supagent.light import reading as R
    from supagent.light.window import Window
    from supagent.security import acting_as

    def do(name, where=None, user="admin", end=NOW, hours=24, usual=True, deadline=None, named=False, back=False, now=NOW):
        s = R.Shared(Window(end - dt.timedelta(hours=hours), end, "last 24 hours", named), now, deadline=deadline, where=where or {}, back=back)
        with acting_as(user):
            return R.read_chart(card(5, "superset", name, panel_id=str(lab[0].get(name, name))), s, usual)

    return do


def test_a_count_per_application_against_the_weeks_before(read):
    r = read("runs")
    got = {x.name: (x.value, x.usual, x.verdict) for x in r.lines}
    assert got == {"RISK": (384.0, 96.0, "high"), "PAY": (96.0, 96.0, "normal")} and r.compared and r.lines[0].name == "RISK"


def test_the_charts_own_conditions_and_the_value_named(read):
    assert [(x.value, x.usual) for x in read("failed").lines] == [(1.0, 1.0)]
    r = read("runs", {"app": "PAY"})
    assert [x.name for x in r.lines] == ["PAY"] and not r.note
    r = read("failed", {"server": "srv-1"})
    assert "for every server" in r.note


def test_a_mean_its_unit_and_nothing_that_matches(read):
    r = read("mean")
    assert r.unit == "ms" and r.lines[0].value == pytest.approx(120.0) and r.lines[0].usual == 150.0
    assert read("ratio").unit == "percentunit"
    r = read("none")
    assert r.status == "ok" and [(x.name, x.value) for x in r.lines] == [("runs", 0.0)]              # no event: 0, not "no data"
    assert (read("level none").status, read("level none").reason) == ("empty", "nothing matches its conditions in this period")


def test_a_list_of_records_is_the_number_it_lists(read):
    assert [(x.name, x.value) for x in read("raw").lines] == [("records listed", 1.0)]


def test_charts_that_cannot_be_read_say_why(read, monkeypatch):
    assert "no time column" in read("no time").reason and read("999999").reason == "the chart is gone"
    assert read("lost").status == "skipped"
    assert read("runs", user="alice").reason == "you may not see this chart"


def test_a_source_late_and_one_that_stopped(read):
    r = read("runs", end=NOW + dt.timedelta(hours=6))
    assert r.until == "2026-09-24 23:15" and {x.name: x.value for x in r.lines}["RISK"] == 384.0
    r = read("runs", end=NOW + 3 * DAY)
    assert r.status == "stale" and "last record: 2026-09-24 23:15" in r.reason


def test_the_periods_read_before_the_time_is_over(read):
    r = read("runs", deadline=0.0)
    assert not r.compared and r.lines[0].value == 384.0


def test_more_names_than_read_are_said(read, monkeypatch):
    from supagent.light import reading as R

    monkeypatch.setattr(R, "ROWS", 2)
    r = read("runs")
    assert "more than 2 names" in r.reason and not r.compared


def test_a_chart_whose_dates_are_not_found_is_asked_again_for_each_period(read, monkeypatch):
    from supagent.light import reading as R

    monkeypatch.setattr(R, "moved", lambda sql, w, to: None)
    assert read("runs").lines[0].usual == 96.0
    r = read("runs", deadline=0.0)
    assert not r.compared


def test_the_same_sql_for_another_period(ctx):
    from supagent.light import reading as R
    from supagent.light.window import Window

    a, b = Window(NOW - DAY, NOW, ""), Window(NOW - 8 * DAY, NOW - 7 * DAY, "")
    sql = "where ts >= '2026-09-23 23:30:00' and ts < '2026-09-24 23:30:00'"
    assert R.moved(sql, a, b) == "where ts >= '2026-09-16 23:30:00' and ts < '2026-09-17 23:30:00'"
    assert R.moved(sql + " or d = '2026-09-24 23:30:00'", a, b) is None and R.moved(sql, Window(NOW, NOW, ""), b) is None


def test_moments_and_counts_as_the_databases_write_them(ctx):
    from supagent.light import reading as R

    assert R._moment(1790000000000) == dt.datetime(2026, 9, 21, 14, 13, 20) and R._moment("2026-09-24T10:00:00Z") == dt.datetime(2026, 9, 24, 10)
    assert R._moment(True) is None and R._moment(1e30) is None and R._moment("soon") is None and R._moment(NOW) == NOW
    assert R._is_count({"aggregate": "COUNT"}) and R._is_count("Nombre de jobs") and not R._is_count({"sqlExpression": "SUM(a)/COUNT(*)"}) and not R._is_count("mean")
    assert R._plain([__import__("decimal").Decimal("1.5"), "a"]) == [1.5, "a"]


def metrics_by_sql(monkeypatch):
    """The table is taken for a Prometheus metric, and no Prometheus answers."""
    from supagent import sources as tools
    from supagent.light import reading as R

    def none(_database):
        raise RuntimeError("no Prometheus here")
    monkeypatch.setattr(R, "_of_metrics", lambda ds: True)
    monkeypatch.setattr(tools, "_promagg_connection", none)


def test_a_metric_is_dated_from_short_moments_never_from_five_weeks(read, monkeypatch):
    """(0.14.3) The first and last sample of five weeks took a minute on Prometheus, and every panel waited for it."""
    from supagent.light import reading as R

    plain, asked, real = read("runs"), [], R._extent

    def extent(ds, tc, start, end):
        asked.append((start, end))
        return real(ds, tc, start, end)
    metrics_by_sql(monkeypatch)
    monkeypatch.setattr(R, "_extent", extent)
    r = read("runs")                                                                     # (no Prometheus behind this table: asked by SQL)
    assert [(x.name, x.value, x.usual, x.verdict) for x in r.lines] == [(x.name, x.value, x.usual, x.verdict) for x in plain.lines]
    assert len(asked) == 3 and max(e - s for s, e in asked) <= DAY                        # its end (nothing in 14 minutes), its period, the oldest usual one
    late = read("runs", end=NOW + dt.timedelta(hours=6))
    assert late.until == "2026-09-24 23:15" and {x.name: x.value for x in late.lines}["RISK"] == 384.0


def test_a_metric_that_stopped_and_one_with_nothing(read, monkeypatch):
    from supagent.light import reading as R

    real = R._extent
    metrics_by_sql(monkeypatch)
    monkeypatch.setattr(R, "_extent", lambda ds, tc, a, b: (None, None) if b > NOW - DAY else real(ds, tc, a, b))
    r = read("level none")
    assert r.status == "stale" and "some in the same period of the weeks before" in r.reason
    monkeypatch.setattr(R, "_extent", lambda *a: (None, None))
    r = read("level none")
    assert r.status == "empty" and "nor in the same period of the two weeks before" in r.reason


def test_a_young_metric_is_compared_with_the_periods_it_has(read, monkeypatch):
    from supagent.light import reading as R

    real, born = R._extent, [NOW - 9 * DAY]

    def extent(ds, tc, start, end):
        return real(ds, tc, max(start, born[0]), end) if end > born[0] else (None, None)
    metrics_by_sql(monkeypatch)
    monkeypatch.setattr(R, "_extent", extent)
    r = read("mean")
    assert r.against == "days" and r.compared                                            # one week only: the days before
    born[0] = NOW - dt.timedelta(hours=3)
    r = read("mean")
    assert r.lines and r.lines[0].value == pytest.approx(120.0)                          # its first sample is not known: nothing is invented


def test_a_metric_born_in_the_period_is_compared_with_nothing(read, monkeypatch):
    """A count reads an empty past as 0: every figure of a metric three hours old was "new, usually 0"."""
    from supagent.light import reading as R

    real, born = R._extent, [NOW - dt.timedelta(hours=3)]

    def extent(ds, tc, start, end):
        return real(ds, tc, max(start, born[0]), end) if end > born[0] else (None, None)
    metrics_by_sql(monkeypatch)
    monkeypatch.setattr(R, "_extent", extent)
    for hours in (3, 30):
        born[0] = NOW - dt.timedelta(hours=hours)
        r = read("runs")
        assert r.lines and not r.compared and {x.verdict for x in r.lines} == {""}
    # a metric of some hours of the day, none at the start of a usual period: known since the end of the oldest one that has it
    monkeypatch.setattr(R, "_extent", lambda ds, tc, a, b: (a, b) if b - a > dt.timedelta(hours=1) or b == NOW else (None, None))
    r = read("runs")
    assert r.compared and {x.name: x.verdict for x in r.lines}["RISK"] == "high"


def test_prometheus_is_asked_itself_unless_rules_apply(ctx, lab, monkeypatch):
    from types import SimpleNamespace as NS

    from superset import security_manager
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.light import reading as R
    from supagent.light.window import Window
    from supagent.security import acting_as

    said, closed = [], []

    def query(text, ms):
        said.append((text, ms))
        if fail:
            raise RuntimeError("away")
        return [NS(points=[(ms, "12")])] if ms > int((NOW - 15 * DAY).timestamp() * 1000) else []
    fail = False
    conn = NS(client=NS(query=query), zone=NS(utc_ms=lambda m: int(m.timestamp() * 1000)), close=lambda: closed.append(1))
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: conn)
    monkeypatch.setattr(security_manager, "get_rls_filters", lambda ds: [])
    ds, w = db.session.get(SqlaTable, lab[0]["jobs"]), Window(NOW - DAY, NOW, "last 24 hours")
    with acting_as("admin"):
        first, last = R._edges(ds, "ts", w, NOW)
        assert last == NOW and first == R.on_the_hour(w.before(1), w).start and closed == [1]
        assert said[0][0] == 'count(last_over_time({__name__="jobs"}[864s]))' and len(said) == 5   # the end, then four weeks, the oldest first
        fail = True
        said.clear()
        first, last = R._edges(ds, "ts", w, NOW)                                         # it does not answer: SQL, and not waited for again
        assert (first, last) == (R.on_the_hour(w.before(4), w).start, NOW - dt.timedelta(minutes=15)) and len(said) == 1
        said.clear()
        monkeypatch.setattr(security_manager, "get_rls_filters", lambda ds: [NS(id=1, group_key=None, clause="app = 'RISK'")])
        assert R._edges(ds, "ts", w, NOW)[1] == NOW - dt.timedelta(minutes=15) and not said      # rules: read as this user, by SQL


# ---- (0.15.0) a table of business dates: a date and no hour
@pytest.fixture()
def by_day(lab):
    """The same jobs, dated by their day; asked at 14:00, today holds 14 of its 24 hours."""
    base = lab[1]
    base.execute("create table kept as select * from jobs")
    base.execute("delete from jobs where ts >= '2026-09-24 14:00:00'")
    base.execute("update jobs set ts = substr(ts, 1, 10) || ' 00:00:00'")
    base.commit()
    yield
    base.execute("delete from jobs")
    base.execute("insert into jobs select * from kept")
    base.execute("drop table kept")
    base.commit()


def test_a_chart_on_dates_without_hours_is_read_by_whole_days(read, by_day):
    r = read("runs", {"app": "PAY"}, end=dt.datetime(2026, 9, 24, 14))
    assert [(x.name, x.value, x.usual, x.verdict) for x in r.lines] == [("PAY", 96.0, 96.0, "normal")] and (r.days, r.open, r.until) == ("23/09", False, "")
    r = read("runs", {"app": "PAY"}, end=dt.datetime(2026, 9, 24, 14), hours=14, named=True)      # "today"
    assert [(x.value, x.usual) for x in r.lines] == [(56.0, None)] and r.open and not r.compared


# ---- (0.19.0) a dashboard opened by its name shows something, whatever the period of the question
@pytest.fixture()
def chart(lab, ctx):
    """name(params) -> its id: a chart added to the lab for one test."""
    import json

    from superset.extensions import db
    from superset.models.slice import Slice

    made = []

    def make(**params):
        s = Slice(slice_name="Zq runs", viz_type="echarts_timeseries_line", datasource_id=lab[0]["jobs"], datasource_type="table", params=json.dumps({"metrics": ["runs"], "groupby": ["app"], **params}))
        db.session.add(s)
        db.session.commit()
        made.append(s.id)
        return s.id
    yield make
    for i in made:
        db.session.delete(db.session.get(Slice, i))
    db.session.commit()


def test_a_chart_without_a_record_in_the_period_shows_its_last_ones(read):
    rare = NOW + 20 * DAY                                                                  # (nothing the weeks before either: not a source that stopped)
    r = read("runs", end=rare, back=True)
    assert r.own == "its last records, up to 2026-09-24 23:15", (r.status, r.reason)
    assert r.status == "ok" and {x.name: x.value for x in r.lines}["RISK"] == 384.0 and {x.verdict for x in r.lines} == {""}
    r = read("runs", end=rare, back=True, named=True)                                      # a period the person wrote is never changed
    assert not r.own and r.status == "quiet"
    assert read("runs", end=NOW + 3 * DAY, back=True).status == "stale"                    # one that stopped is said, not hidden behind older values


def test_a_chart_of_older_records_shows_its_own_period(read, chart):
    far = NOW + 400 * DAY
    r = read(chart(time_range="Last 500 days"), end=far, now=far, back=True)
    assert r.own == "the dashboard's own period, Last 500 days", (r.status, r.reason)
    assert {x.name.split(", ")[-1] for x in r.lines} == {"RISK", "PAY"}
    assert read(chart(time_range="No filter"), end=far, now=far, back=True).own == "all its records"
    r = read(chart(time_range="Last 10 days"), end=far, now=far, back=True)
    assert not r.own and r.status == "empty" and r.reason.endswith("nor over the dashboard's own period, Last 10 days")
    assert "it shows a fixed period that ended on" in read(chart(time_range="2026-09-01 : 2026-09-08"), end=far, now=far, back=True).reason


def test_its_own_period_is_not_read_when_it_fails_or_the_time_is_over(read, chart, monkeypatch):
    import time

    from supagent.light import reading as R

    far, one = NOW + 400 * DAY, chart(time_range="Last 500 days")
    assert not read(one, end=far, now=far, back=True, deadline=time.time() + 1).own
    real = R._chart_body

    def body(slc, ds, w, *a):
        if (w.end - w.start).days > 100:
            raise RuntimeError("the database is away")
        return real(slc, ds, w, *a)
    monkeypatch.setattr(R, "_chart_body", body)
    r = read(one, end=far, now=far, back=True)
    assert not r.own and r.status == "empty" and "no record in the last" in r.reason
