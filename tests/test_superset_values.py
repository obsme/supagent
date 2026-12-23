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

    def do(name, where=None, user="admin", end=NOW, hours=24, usual=True, deadline=None, named=False):
        s = R.Shared(Window(end - dt.timedelta(hours=hours), end, "last 24 hours", named), NOW, deadline=deadline, where=where or {})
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
