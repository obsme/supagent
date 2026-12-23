"""From a plan's step to its query, for every kind of measure, condition, unit and bucket, on an index and on a metric."""
from __future__ import annotations

import pytest


def _t(kind="index", name="logs-shop-*", **kw):
    from supagent.governed.decider import TableInfo

    base = dict(subject="data:1:x", ref="T1", database_id=1, database="d", backend="osagg" if kind == "index" else "promagg", name=name, kind=kind)
    t = TableInfo(**base)
    for k, v in {"time_field": "@timestamp" if kind == "index" else None, "columns": {"ms": {"unit": "milliseconds"}, "size_bytes": {}}, "metric_type": None, "unit": None, **kw}.items():
        setattr(t, k, v)
    return t


def _step(**kw):
    from supagent.governed.plan import Step

    return Step(**{"id": "q1", "table": "T1", "measures": [{"label": "n", "fn": "count"}], **kw})


@pytest.mark.parametrize("cond,want", [
    ({"field": "a", "op": "is null"}, '"a" IS NULL'), ({"field": "a", "op": "is not null"}, '"a" IS NOT NULL'), ({"field": "a", "op": "in", "value": []}, "FALSE"), ({"field": "a", "op": "not in", "value": []}, "TRUE"),
    ({"field": "a", "op": "=", "value": ["x", 1]}, "\"a\" IN ('x', 1)"), ({"field": "a", "op": "!=", "value": ["x"]}, "\"a\" NOT IN ('x')"), ({"field": "a", "op": "=", "value": True}, '"a" = TRUE'),
    ({"field": "a", "op": ">", "value": 1.5}, '"a" > 1.5'), ({"field": "a", "op": "<>", "value": "it's"}, "\"a\" <> 'it''s'"), ({"field": "a", "op": "=", "value": "-12.5"}, '"a" = -12.5'), ({"field": "a", "op": "=", "value": "Q1.host"}, "\"a\" IN ('h1')")])
def test_a_condition(ctx, cond, want):
    from supagent.governed.compile import cond_sql
    from supagent.governed.plan import Cond

    assert cond_sql(Cond(**cond), "osagg", {"q1.host": ["h1"]}) == want


def test_conditions_that_cannot_be(ctx):
    from supagent.governed.compile import CompileError, cond_sql, query_object
    from supagent.governed.plan import Cond

    with pytest.raises(CompileError, match="one value only"):
        cond_sql(Cond(field="a", op=">", value=[1, 2]), "osagg")
    for f in (lambda: cond_sql(Cond(field="a", value="q1.host"), "osagg"), lambda: query_object(_step(where=[{"field": "a", "value": "q1.host"}]), _t())):
        with pytest.raises(CompileError, match="not known yet"):
            f()


@pytest.mark.parametrize("measure,table,want", [
    ({"fn": "avg", "field": "ms", "unit": "seconds"}, {}, '(AVG("ms")) / 1000'), ({"fn": "max", "field": "size_bytes", "unit": "MiB"}, {}, '(MAX("size_bytes")) / 1048576'), ({"fn": "avg", "field": "ms", "unit": "milliseconds"}, {}, 'AVG("ms")'),
    ({"fn": "share", "where": [{"field": "level", "value": "ERROR"}]}, {}, "100.0 * COUNT(*) FILTER (WHERE \"level\" = 'ERROR') / COUNT(*)"),
    ({"fn": "sum", "field": "x", "unit": "minutes", "source_unit": "hours"}, {}, '(SUM("x")) * 60'),
    ({"fn": "increase"}, {"kind": "metric", "name": "http_requests_total"}, "SUM(increase)"), ({"fn": "avg", "unit": "GiB"}, {"kind": "metric", "name": "node_memory", "unit": "bytes"}, "(AVG(value)) / 1073741824"),
    ({"fn": "avg", "unit": "minutes"}, {"kind": "metric", "name": "job_duration_seconds"}, "(AVG(value)) / 60"),
    ({"fn": "quantile", "q": 0.95}, {"kind": "metric", "name": "http_seconds_bucket"}, "HISTOGRAM_QUANTILE(0.95, SUM(RATE(value)))"),
    ({"fn": "share", "where": [{"field": "code", "op": "like", "value": "5%"}]}, {"kind": "metric", "name": "http_requests_total"}, "100.0 * SUM(increase) FILTER (WHERE code LIKE '5%') / SUM(increase)"),
    ({"fn": "share", "where": [{"field": "job", "value": "a"}]}, {"kind": "metric", "name": "up"}, "100.0 * AVG(value) FILTER (WHERE job = 'a') / AVG(value)")])
def test_a_measure(ctx, measure, table, want):
    from supagent.governed.compile import measure_sql
    from supagent.governed.plan import Measure

    assert measure_sql(Measure(label="m", **measure), _t(**table)) == want


def test_measures_that_cannot_be(ctx):
    from supagent.governed.compile import CompileError, _formula_sql, factor, measure_sql
    from supagent.governed.plan import Measure
    from supagent.governed.validate import BUILTIN_FORMULAS

    up = _t(kind="metric", name="up")
    for m, t, why in (({"fn": "formula", "formula": "no_such"}, up, "is unknown"), ({"fn": "count_distinct", "field": "x"}, up, "cannot be computed"), ({"fn": "avg", "field": "odd", "unit": "minutes"}, _t(), "unit of the value is not known"),
                      ({"fn": "avg", "field": "ms", "unit": "GiB"}, _t(), "cannot be converted")):
        with pytest.raises(CompileError, match=why):
            measure_sql(Measure(label="m", **m), t)
    name = next(iter(BUILTIN_FORMULAS))
    assert measure_sql(Measure(label="m", fn="formula", formula=name), up)
    assert _formula_sql("error rate % = 100 * SUM(a) / SUM(b);") == "100 * SUM(a) / SUM(b)" and _formula_sql("SUM(a)") == "SUM(a)" and factor("bytes", None) == 1.0


def test_a_whole_step(ctx):
    from supagent.governed.compile import CompileError, _parse, bucket_sql, compile_step, query_object

    p = {"start": "2026-12-22 00:00", "end": "2026-12-23 00:00"}
    s = _step(bucket="hour", by=["app"], where=[{"field": "level", "value": "ERROR"}], period=p, order=[{"by": "N"}, {"by": "app", "desc": False}], limit=5)
    sql = compile_step(s, _t())
    assert sql == ("SELECT DATE_TRUNC('hour', \"@timestamp\") AS \"time\", \"app\", COUNT(*) AS \"n\" FROM \"logs-shop-*\" WHERE \"@timestamp\" >= '2026-12-22 00:00' AND \"@timestamp\" < '2026-12-23 00:00' AND \"level\" = 'ERROR' "
                   "GROUP BY DATE_TRUNC('hour', \"@timestamp\"), \"app\" ORDER BY \"n\" DESC, \"app\" ASC LIMIT 5")
    assert "ORDER BY time ASC LIMIT 1000" in compile_step(_step(bucket="5 minutes", measures=[{"label": "v", "fn": "avg"}], period=p), _t(kind="metric", name="up")) and "ts >= TIMESTAMP" in compile_step(_step(measures=[{"label": "v", "fn": "avg"}], period=p), _t(kind="metric", name="up"))
    assert bucket_sql("5 minutes", _t(kind="metric", name="up")) == "TIME_BUCKET(INTERVAL '5 minutes', ts)"
    with pytest.raises(CompileError, match="no time field"):
        compile_step(_step(period=p), _t(time_field=None))
    with pytest.raises(CompileError, match="does not parse"):
        _parse("SELECT FROM WHERE (")
    q = query_object(_step(bucket="day", by=["app"], where=[{"field": "level", "value": ["A", "B"]}, {"field": "x", "op": "is null"}, {"field": "host", "op": "!=", "value": "Q1.host"}], period=p, order=[{"by": "n"}, {"by": "no"}]), _t(), {"q1.host": ["h"]})
    assert [f["op"] for f in q["filters"]] == ["IN", "IS NULL", "NOT IN", "TEMPORAL_RANGE"] and q["columns"][0]["label"] == "time" and q["orderby"][0][1] is False and len(q["orderby"]) == 1
