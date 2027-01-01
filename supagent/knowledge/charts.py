"""A Superset chart read as what it asks for: its metrics, its time column, its dimensions and filters, and the query that computes
them over another period (light.reading compares a day with the usual ones). The query goes through Superset's own chart data API: the
dataset's permissions and row-level security apply. A chart that cannot be computed day by day (raw records, no metric, no time
column) says why (ChartSkip)."""

from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Any

log = logging.getLogger(__name__)
ROW_LIMIT = 20_000


class ChartSkip(Exception):
    """The chart cannot be compared day by day (said, not an error)."""


# --------------------------------------------------------------------------------------------- #
# reading a chart
# --------------------------------------------------------------------------------------------- #
def _params(slc: Any) -> dict[str, Any]:
    try:
        p = json.loads(slc.params or "{}")
    except ValueError:
        return {}
    return p if isinstance(p, dict) else {}


def _columns(ds: Any) -> dict[str, Any]:
    return {c.column_name: c for c in (ds.columns or [])}


def time_column(params: dict[str, Any], ds: Any) -> str | None:
    """The calendar the chart is compared on: the dataset's main time column (the records' own time: a chart's x
    axis may be another time, e.g. a position time that puts D-1 and D-6 on the same day), else the chart's time
    axis, else its time column, else the first time column."""
    cols = _columns(ds)
    if (learned := learned_time(ds)) in cols:
        return learned
    if ds.main_dttm_col and ds.main_dttm_col in cols:
        return ds.main_dttm_col
    x = params.get("x_axis")
    if isinstance(x, str) and x in cols and cols[x].is_dttm:
        return x
    g = params.get("granularity_sqla")
    if isinstance(g, str) and g in cols:
        return g
    return next((n for n, c in cols.items() if c.is_dttm), None)


def learned_time(ds: Any) -> str:
    """(0.22.0) The time field that was learned of the index of this dataset, when the catalog or the team's panels say it, or when the dataset has no main time column: a chart and a figure of
    the chat are then read by the same date. "": the dataset's own."""
    from superset import db

    from supagent.models import KObject, Source

    if getattr(ds, "sql", None) or not getattr(ds, "database_id", None):
        return ""
    st = db.session.query(KObject.stats).join(Source, Source.id == KObject.source_id).filter(
        Source.database_id == ds.database_id, KObject.kind == "index", KObject.name == ds.table_name, KObject.gone_at.is_(None)).limit(1).scalar() or {}
    sure = str(st.get("time_field_from") or "").startswith(("catalog", "dashboards"))
    return str(st.get("time_field") or "") if sure or not ds.main_dttm_col else ""


def time_said(params: dict[str, Any]) -> str:
    """(0.22.0) The time column that the chart itself is read by: the one of its period, else of its time axis. "": it says none."""
    ranges = [f.get("subject") for f in params.get("adhoc_filters") or [] if isinstance(f, dict) and f.get("operator") == "TEMPORAL_RANGE"]
    return next((x for x in (*ranges, params.get("granularity_sqla")) if isinstance(x, str) and x), "")


def metrics_of(params: dict[str, Any]) -> list[Any]:
    m = params.get("metrics")
    if not m and params.get("metric"):
        m = [params["metric"]]
    return [x for x in (m if isinstance(m, list) else [m]) if x]


def label_of(x: Any) -> str:
    if isinstance(x, str):
        return x
    if not isinstance(x, dict):
        return str(x)
    if x.get("label"):
        return str(x["label"])
    if x.get("sqlExpression"):
        return str(x["sqlExpression"])
    col = x.get("column") or {}
    return f"{x.get('aggregate') or ''}({col.get('column_name') if isinstance(col, dict) else col})"


def dims_of(params: dict[str, Any], tc: str | None) -> list[Any]:
    dims = [d for d in (params.get("groupby") or []) if d]
    x = params.get("x_axis")
    if x and x != tc and x not in dims:                  # a category on the x axis is a dimension
        dims.insert(0, x)
    return dims


TIME_OPS = ("TEMPORAL_RANGE", ">", ">=", "<", "<=", "==")


def _last_day(value: Any, exclusive: bool) -> dt.date | None:
    """The last day a date bound keeps: an exclusive bound at midnight keeps the day before."""
    try:
        t = dt.datetime.fromisoformat(str(value).strip().replace("T", " ")[:19])
    except ValueError:                                   # "Last week", "No filter", DATEADD(...): follows the time
        return None
    return (t - dt.timedelta(days=1)).date() if exclusive and t.time() == dt.time() else t.date()


def period_end(params: dict[str, Any], ds: Any | None) -> dt.date | None:
    """The last day of the fixed period a chart shows (its own dates: "2026-09-01 : 2026-09-26", "timestamp_date <
    2026-09-01"), None when it follows the time ("Last week", no date)."""
    times = {n for n, c in _columns(ds).items() if c.is_dttm} if ds is not None else set()
    ends: list[dt.date] = []
    ranges = [params.get("time_range")] + [f.get("comparator") for f in params.get("adhoc_filters") or []
                                            if isinstance(f, dict) and f.get("operator") == "TEMPORAL_RANGE"]
    for r in ranges:
        if isinstance(r, str) and " : " in r:
            end = _last_day(r.split(" : ", 1)[1], exclusive=True)
            if end is not None:
                ends.append(end)
    for f in params.get("adhoc_filters") or []:
        if isinstance(f, dict) and f.get("expressionType") == "SIMPLE" and f.get("subject") in times \
                and f.get("operator") in ("<", "<=", "=="):
            end = _last_day(f.get("comparator"), exclusive=f.get("operator") == "<")
            if end is not None:
                ends.append(end)
    return min(ends) if ends else None


def filters_of(params: dict[str, Any], times: set[str] | None = None) -> tuple[list[dict[str, Any]], list[str],
                                                                              list[str]]:
    """The chart's own conditions without its time conditions (the look sets its own period): query filters, WHERE
    and HAVING expressions. `times`: the dataset's time columns."""
    filters, where, having = [], [], []
    for f in params.get("adhoc_filters") or []:
        if not isinstance(f, dict) or f.get("operator") == "TEMPORAL_RANGE" or f.get("comparator") == "No filter":
            continue
        if f.get("expressionType") == "SIMPLE" and f.get("subject") in (times or set()) and f.get("operator") in TIME_OPS:
            continue
        clause = (f.get("clause") or "WHERE").upper()
        if f.get("expressionType") == "SQL" and f.get("sqlExpression"):
            (having if clause == "HAVING" else where).append(f"({f['sqlExpression']})")
        elif f.get("expressionType") == "SIMPLE" and f.get("subject") and clause == "WHERE":
            q: dict[str, Any] = {"col": f["subject"], "op": f.get("operator")}
            if f.get("operator") not in ("IS NULL", "IS NOT NULL"):
                q["val"] = f.get("comparator")
            filters.append(q)
    return filters, where, having


def query_body(slc: Any, ds: Any, start: dt.datetime, end: dt.datetime, tc: str | None = None) -> tuple[dict[str, Any], str, list[str],
                                                                                   list[str]]:
    """The chart's metrics per day from start to end with its dimensions and conditions, as a chart data query:
    (body, time column, dimension labels, metric labels). `tc`: another time column than the dataset's main one."""
    params = _params(slc)
    if params.get("query_mode") == "raw":
        raise ChartSkip("it lists raw records: no metric to compare")
    metrics = metrics_of(params)
    if not metrics:
        raise ChartSkip("no metric")
    tc = tc or time_column(params, ds)
    if not tc:
        raise ChartSkip("its dataset has no time column")
    dims = dims_of(params, tc)
    ended = period_end(params, ds)
    last_day = (end - dt.timedelta(days=1)).date()
    if ended is not None and ended < last_day:
        raise ChartSkip(f"it shows a fixed period that ended on {ended.isoformat()}")
    filters, where, having = filters_of(params, {n for n, c in _columns(ds).items() if c.is_dttm})
    filters.append({"col": tc, "op": "TEMPORAL_RANGE", "val": f"{start.isoformat()} : {end.isoformat()}"})
    axis = {"timeGrain": "P1D", "columnType": "BASE_AXIS", "sqlExpression": tc, "label": tc, "expressionType": "SQL"}
    extras = {k: " AND ".join(v) for k, v in (("where", where), ("having", having)) if v}
    query = {"columns": [axis] + dims, "metrics": metrics, "filters": filters, "extras": extras,
             "row_limit": ROW_LIMIT, "series_columns": dims, "orderby": []}
    body = {"datasource": {"id": ds.id, "type": "table"}, "queries": [query], "result_type": "full",
            "result_format": "json", "force": True}
    return body, tc, [label_of(d) for d in dims], [label_of(m) for m in metrics]


def run_query(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The rows of a chart data query, as the current user (validate: their access to the dataset)."""
    from superset.charts.schemas import ChartDataQueryContextSchema
    from superset.commands.chart.data.get_data_command import ChartDataCommand

    command = ChartDataCommand(ChartDataQueryContextSchema().load(body))
    command.validate()
    out = command.run()
    q = (out.get("queries") or [{}])[0]
    if q.get("error"):
        raise RuntimeError(str(q["error"])[:800])
    return list(q.get("data") or [])


def extent_body(ds: Any, tc: str, start: dt.datetime, end: dt.datetime) -> dict[str, Any]:
    """The first and last day of the dataset's records from start to end (none of a chart's conditions)."""
    metrics = [{"expressionType": "SIMPLE", "column": {"column_name": tc}, "aggregate": agg, "label": label}
               for agg, label in (("MIN", "first"), ("MAX", "last"))]
    query = {"columns": [], "metrics": metrics, "row_limit": 1, "orderby": [],
             "filters": [{"col": tc, "op": "TEMPORAL_RANGE", "val": f"{start.isoformat()} : {end.isoformat()}"}]}
    return {"datasource": {"id": ds.id, "type": "table"}, "queries": [query], "result_type": "full",
            "result_format": "json", "force": True}


# --------------------------------------------------------------------------------------------- #
# comparing the last day with the weeks before
# --------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------- #
# what each chart shows, in words (LLM, cached)
# --------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------- #
# what the agent and the pages read
# --------------------------------------------------------------------------------------------- #


def may_see(slc: Any) -> tuple[bool, bool]:
    """(the current user may see this chart, the night's figures may be shown to them: no row-level security
    of theirs on its dataset)."""
    from superset.extensions import security_manager as sm

    ds = getattr(slc, "datasource", None)
    if ds is None:
        return False, False
    try:
        if not sm.can_access_datasource(ds):
            return False, False
    except Exception:  # pylint: disable=broad-except
        return False, False
    try:
        rls = sm.get_rls_filters(ds)
    except Exception:  # pylint: disable=broad-except
        rls = [True]                                      # not known: a look now, as them
    return True, not rls


