"""The nightly look at the team's Superset charts (0.7): each chart's metrics per day over five weeks with its own
dimensions and conditions (a chart data query), the last full day against the same weekday of the four weeks before
per series (high, low, normal; data stopped: stale, never "low"); charts left out with their reason; the agent's
tool gives the findings to the users who may see the chart (a look now, as them, with row-level security, written
nowhere); the knowledge pieces and the dashboard pages carry no figure; what a chart shows is written once per input."""

from __future__ import annotations

import datetime as dt
import json

import pytest


@pytest.fixture()
def lab(app):
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable, SqlMetric, TableColumn
        from superset.extensions import db, security_manager as sm
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        base = Database(database_name="charts lab", sqlalchemy_uri="sqlite://")
        db.session.add(base)
        db.session.flush()
        jobs = SqlaTable(table_name="chart_jobs", database_id=base.id, main_dttm_col="ts",
                         columns=[TableColumn(column_name="ts", is_dttm=True, type="TIMESTAMP"),
                                  TableColumn(column_name="APPLICATION", type="VARCHAR", description="the application"),
                                  TableColumn(column_name="STATUS", type="VARCHAR")],
                         metrics=[SqlMetric(metric_name="count", expression="COUNT(*)", description="jobs")])
        flat = SqlaTable(table_name="chart_flat", database_id=base.id,
                         columns=[TableColumn(column_name="APPLICATION", type="VARCHAR")])
        db.session.add_all([jobs, flat])
        db.session.flush()

        def chart(name, viz, ds, params):
            return Slice(slice_name=name, viz_type=viz, datasource_id=ds.id, datasource_type="table",
                         params=json.dumps(params))
        failed = {"label": "failed", "expressionType": "SQL", "sqlExpression": "COUNT(*)"}
        line = chart("Failed jobs per application", "echarts_timeseries_line", jobs, {
            "x_axis": "ts", "metrics": [failed], "groupby": ["APPLICATION"], "time_range": "Last week",
            "adhoc_filters": [{"expressionType": "SIMPLE", "clause": "WHERE", "subject": "STATUS", "operator": "==",
                               "comparator": "FAILED"},
                              {"expressionType": "SIMPLE", "clause": "WHERE", "subject": "ts",
                               "operator": "TEMPORAL_RANGE", "comparator": "Last week"},
                              {"expressionType": "SQL", "clause": "WHERE", "sqlExpression": "ENV <> 'UAT'"}]})
        raw = chart("Last failures", "table", jobs, {"query_mode": "raw", "all_columns": ["ts", "STATUS"]})
        pie = chart("Jobs per app (no time)", "pie", flat, {"metric": "count", "groupby": ["APPLICATION"]})
        board = Dashboard(dashboard_title="Night batch health", slices=[line, raw, pie])
        db.session.add_all([line, raw, pie, board])
        db.session.commit()
        role = sm.find_role("chart readers") or sm.add_role("chart readers")
        pvm = sm.find_permission_view_menu("datasource_access", jobs.perm) or \
            sm.add_permission_view_menu("datasource_access", jobs.perm)
        sm.add_permission_role(role, pvm)
        alice = sm.find_user(username="alice")
        alice.roles.append(role)
        db.session.commit()
        ids = {"line": line.id, "raw": raw.id, "pie": pie.id, "board": board.id, "jobs": jobs.id, "flat": flat.id,
               "base": base.id}
        db.session.remove()
    yield ids
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable
        from superset.extensions import db, security_manager as sm
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        pass

        alice = sm.find_user(username="alice")
        alice.roles = [r for r in alice.roles if r.name != "chart readers"]
        pass
        for model, key in ((Dashboard, "board"), (Slice, "line"), (Slice, "raw"), (Slice, "pie"),
                           (SqlaTable, "jobs"), (SqlaTable, "flat"), (Database, "base")):
            obj = db.session.get(model, ids[key])
            if obj is not None:
                db.session.delete(obj)
        db.session.commit()
        db.session.remove()


def test_a_chart_is_read_as_its_metrics_per_day_with_its_own_conditions(app, lab):
    with app.app_context():
        from superset.connectors.sqla.models import SqlaTable
        from superset.extensions import db
        from superset.models.slice import Slice

        from supagent.knowledge import charts as K

        line, jobs = db.session.get(Slice, lab["line"]), db.session.get(SqlaTable, lab["jobs"])
        start, end = dt.datetime(2026, 8, 26), dt.datetime(2026, 9, 24)
        body, tc, dims, metrics = K.query_body(line, jobs, start, end)
        q = body["queries"][0]
        assert (tc, dims, metrics) == ("ts", ["APPLICATION"], ["failed"])
        assert q["columns"][0] == {"timeGrain": "P1D", "columnType": "BASE_AXIS", "sqlExpression": "ts", "label": "ts",
                                   "expressionType": "SQL"} and q["columns"][1:] == ["APPLICATION"]
        assert {"col": "STATUS", "op": "==", "val": "FAILED"} in q["filters"]
        assert {"col": "ts", "op": "TEMPORAL_RANGE", "val": "2026-08-26T00:00:00 : 2026-09-24T00:00:00"} in q["filters"]
        assert len([f for f in q["filters"] if f["op"] == "TEMPORAL_RANGE"]) == 1      # its own range left out
        assert q["extras"] == {"where": "(ENV <> 'UAT')"} and body["datasource"] == {"id": jobs.id, "type": "table"}
        from superset.charts.schemas import ChartDataQueryContextSchema

        ctx = ChartDataQueryContextSchema().load(body)                  # what Superset's chart data API accepts
        (qo,) = ctx.queries
        assert qo.metrics == [q["metrics"][0]] and qo.columns[0]["timeGrain"] == "P1D" and qo.row_limit == K.ROW_LIMIT
        params = json.loads(line.params)
        line.params = json.dumps({**params, "adhoc_filters": params["adhoc_filters"] + [
            {"expressionType": "SIMPLE", "clause": "WHERE", "subject": "ts", "operator": ">=", "comparator": "2026-09-01"}]})
        q = K.query_body(line, jobs, start, end)[0]["queries"][0]                       # open-ended: compared
        assert not [f for f in q["filters"] if f["col"] == "ts" and f["op"] != "TEMPORAL_RANGE"]
        line.params = json.dumps({**params, "adhoc_filters": params["adhoc_filters"] + [
            {"expressionType": "SIMPLE", "clause": "WHERE", "subject": "ts", "operator": "<", "comparator": "2026-09-01"}]})
        with pytest.raises(K.ChartSkip, match="fixed period that ended on 2026-08-31"):
            K.query_body(line, jobs, start, end)
        line.params = json.dumps({**params, "time_range": "2026-09-01 : 2026-09-24"})
        assert K.query_body(line, jobs, start, end)                                      # its period has the day
        line.params = json.dumps({**params, "time_range": "2026-08-01T00:00:00 : 2026-09-01T00:00:00"})
        with pytest.raises(K.ChartSkip, match="ended on 2026-08-31"):
            K.query_body(line, jobs, start, end)
        db.session.rollback()
        for key, why in (("raw", "raw records"), ("pie", "no time column")):
            slc = db.session.get(Slice, lab[key])
            with pytest.raises(K.ChartSkip, match=why):
                K.query_body(slc, slc.datasource, start, end)


