"""The sources as Superset knows them: a connection to OpenSearch (osagg) or to Prometheus / Mimir (promagg), a SELECT run on it
as the user who asks, and what this user may read there. Everything that queries a source goes through here: Superset's own checks
(database access, row-level security) are made at one place."""
from __future__ import annotations

import logging
import math
import re
import statistics
from contextlib import contextmanager
from typing import Any, Iterator

from flask import has_app_context

from supagent.common import let_go, lets_go

log = logging.getLogger(__name__)


class ToolError(Exception):
    pass


# --------------------------------------------------------------------------------------------- #
# the databases and their connections
# --------------------------------------------------------------------------------------------- #
def agent_databases(rows: list[Any]) -> list[Any]:
    """The databases the agent may use: setting agent.databases (names or ids), by default the
    OpenSearch (osagg) and Prometheus / Mimir (promagg) ones. Superset's access rules still apply."""
    from supagent import settings

    try:
        wanted = [str(x).strip() for x in settings.get("agent.databases") or [] if str(x).strip()]
    except Exception:  # pylint: disable=broad-except
        wanted = []
    if not wanted:
        return [d for d in rows if d.backend in ("osagg", "promagg")]
    low = {w.lower() for w in wanted}
    return [d for d in rows if str(d.id) in wanted or (d.database_name or "").lower() in low]


def _connection(database: Any, extract: bool, max_rows: int = 0, agent_query: bool = False) -> Any:
    """osagg DB-API connection of a Superset database. An agent's query (`agent_query`) that
    cannot be pushed down may read at most agent.osagg_max_scan_rows raw documents (or the
    connection's own cap if lower): osagg counts them first and refuses at once, with the reason,
    instead of reading them for minutes."""
    import osagg
    from osagg.sqla import OpenSearchAggDialect
    from sqlalchemy.engine.url import make_url

    _args, kwargs = OpenSearchAggDialect().create_connect_args(make_url(database.sqlalchemy_uri_decrypted))
    extra = database.get_extra() or {}
    kwargs.update((extra.get("engine_params") or {}).get("connect_args") or {})
    if extract:
        kwargs.update(lookup_joins=True, max_rows=0,
                      max_scan_rows=max(int(kwargs.get("max_scan_rows", 500_000)), max_rows + 1))
    elif agent_query:
        from supagent import settings

        cap = int(settings.get("agent.osagg_max_scan_rows") or 0)
        if cap > 0:
            kwargs["max_scan_rows"] = min(int(kwargs.get("max_scan_rows", 500_000)), cap)
    conn = osagg.connect(**kwargs)
    lets_go(getattr(conn, "transport", None), "_call", "_query", "trino_query")      # (0.19.0) no connection of Superset's pool is held while it is waited for
    return conn


def _promagg_connection(database: Any) -> Any:
    import promagg
    from promagg.sqla import PromAggDialect
    from sqlalchemy.engine.url import make_url

    _args, kwargs = PromAggDialect().create_connect_args(make_url(database.sqlalchemy_uri_decrypted))
    extra = database.get_extra() or {}
    kwargs.update((extra.get("engine_params") or {}).get("connect_args") or {})
    conn = promagg.connect(**kwargs)
    lets_go(getattr(conn, "client", None), "_call")
    if has_app_context() and (names := sorted({n for _schema, n in _rls_datasets(database)})):
        _within_rules(conn.client, names)                                            # (0.19.0) PromQL knows nothing of Superset's row-level security
    from supagent import settings

    try:
        pinned = str(settings.get("agent.now") or "").strip()
    except Exception:  # pylint: disable=broad-except   (outside an app)
        pinned = ""
    if pinned and not getattr(conn, "fixed_now", None):       # (0.14.0) data that ends in the past: the learning too reads it at its own now
        conn.fixed_now = pinned
    return conn


@contextmanager
def _db_connection(database: Any, extract: bool, max_rows: int = 0) -> Iterator[Any]:
    """DB-API connection of a Superset database. osagg: for extracts, the bounded row joins
    (lookup_joins) are allowed and up to max_rows raw documents are read."""
    if database.backend != "osagg":
        with database.get_raw_connection(catalog=None, schema=None) as conn:
            yield conn
        return
    conn = _connection(database, extract, max_rows, agent_query=not extract)
    try:
        yield conn
    finally:
        conn.close()


# --------------------------------------------------------------------------------------------- #
# what the user may read
# --------------------------------------------------------------------------------------------- #
def _may_open_board(dash: Any) -> bool:
    from superset.extensions import security_manager

    try:
        security_manager.raise_for_access(dashboard=dash)
        return True
    except Exception:  # pylint: disable=broad-except   (not the user's to see)
        return False


def _tables_read(sql: str) -> set[tuple[str, str]]:
    """(schema or "", table name), in lower case, of the tables the SQL reads (its CTEs left out)."""
    import sqlglot
    from sqlglot import exp

    tree = sqlglot.parse_one(sql, read="duckdb")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    return {((t.db or "").lower(), t.name.lower()) for t in tree.find_all(exp.Table)
            if t.name and t.name.lower() not in ctes}


def _read_by(sql: str) -> set[tuple[str, str]]:
    """The tables the query of a dataset reads: its Jinja left out; one that cannot be parsed, whatever follows FROM and JOIN."""
    sql = re.sub(r"\{%.*?%\}|\{#.*?#\}", " ", re.sub(r"\{\{.*?\}\}", "1", sql, flags=re.S), flags=re.S)
    try:
        found = _tables_read(sql)
    except Exception:  # pylint: disable=broad-except   (another dialect)
        found = set()
    return found or {("", m.group(1).strip('"`[]').lower()) for m in re.finditer(r"\b(?:from|join)\s+([^\s,()]+)", sql, re.I)}


def _rls_datasets(database: Any) -> list[tuple[str, str]]:
    """(schema or "", table) of what this user reads under rules only: the datasets of this database with row-level security filters for them (most
    have none: one query), and for a dataset made of a query the tables it reads. Plain values: a commit of the session expires its objects, a thread
    could not load them again."""
    from superset.connectors.sqla.models import RLSFilterTables, SqlaTable
    from superset.extensions import db, security_manager

    ruled = db.session.query(RLSFilterTables.c.table_id)
    out: list[tuple[str, str]] = []
    for ds in db.session.query(SqlaTable).filter(SqlaTable.database_id == database.id, SqlaTable.id.in_(ruled)).all():
        if security_manager.get_rls_filters(ds):
            out += sorted(_read_by(ds.sql)) if ds.sql else [((ds.schema or "").lower(), ds.table_name)]
    return out


def _rls_said(name: str) -> ToolError:
    return ToolError(f'row-level security rules apply to you on "{name}": open it in Superset')


def refuse_ruled(database: Any, named: Any) -> None:
    """ToolError when one of these (schema or "", table or family of indices) is read by this user under rules only: the database's own connection
    applies none. A rule on a family of indices is one on each of its indices, and the other way round."""
    from supagent.light.indices import fits

    for ruled_schema, ruled in _rls_datasets(database):
        for schema, name in named:
            if (not schema or not ruled_schema or schema.lower() == ruled_schema) and (fits(name, ruled) or fits(ruled, name)):
                raise _rls_said(ruled)


def _rls_refusal(database: Any, sql: str) -> None:
    refuse_ruled(database, _tables_read(sql))


_IN_PROMQL = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z_:][\w:]*\s*\{|\{')


def _promql_within(expr: str, names: list[str]) -> str:
    """This PromQL without the metrics `names`: ToolError when it names one; a selector that names no metric (whatever has this server) leaves them out."""
    words = {w.lower() for w in re.findall(r"[A-Za-z_:][\w:]*", expr)}
    for n in names:
        if n.lower() in words:
            raise _rls_said(n)
    left = "|".join(re.escape(n) for n in names).replace("\\", "\\\\")
    return _IN_PROMQL.sub(lambda m: f'{{__name__!~"{left}",' if m.group(0) == "{" else m.group(0), expr)


def _within_rules(client: Any, names: list[str]) -> None:
    """Every request of this client keeps to them, whoever writes it: a figure, an operation, a name looked for."""
    ask = client._call

    def go(method: str, path: str, fields: Any = None, *a: Any, **k: Any) -> Any:
        fields = [(key, _promql_within(v, names) if key in ("query", "match[]") else v) for key, v in fields or []]
        if re.search(r"/label/(?!__name__/).+/values$", path) and not any(key == "match[]" for key, _v in fields):
            fields.append(("match[]", _promql_within('{__name__=~".+"}', names)))        # (every value of a label, whatever metric has it)
        return ask(method, path, fields, *a, **k)
    client._call = go


# --------------------------------------------------------------------------------------------- #
# one SELECT
# --------------------------------------------------------------------------------------------- #
def _check_select(sql: str, max_rows: int) -> tuple[str, int]:
    """One SELECT only; returns it with a LIMIT of at most max_rows + 1 (to see truncation)."""
    import sqlglot
    from sqlglot import exp

    try:
        stmts = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.ParseError as ex:
        if "\\n" not in sql and '\\"' not in sql:
            said = re.sub(r"\x1b\[[0-9;]*m", "", str(ex))     # (0.14.1) without the terminal's underline codes
            raise ToolError(f"SQL syntax error: {said}") from ex
        return _check_select(sql.replace("\\n", "\n").replace('\\"', '"'), max_rows)
    if len(stmts) != 1 or not isinstance(stmts[0], (exp.Select, exp.Union)):
        raise ToolError("give exactly one SELECT statement")
    stmt = stmts[0]
    # SELECT ... INTO creates a table (written again as CREATE TABLE ... AS SELECT)
    if any(isinstance(n, (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
                          exp.Merge, exp.Command, exp.Into)) for n in stmt.walk()):
        raise ToolError("only SELECT is allowed")
    limit = stmt.args.get("limit")
    value = limit.expression if isinstance(limit, exp.Limit) else None
    try:
        current = int(value.this) if isinstance(value, exp.Literal) and not value.is_string else None
    except ValueError as ex:
        raise ToolError(f"LIMIT {value.this}: give a whole number of rows") from ex
    if current is None or current > max_rows:
        stmt.set("limit", exp.Limit(expression=exp.Literal.number(max_rows + 1)))
        current = max_rows + 1
    return stmt.sql(dialect="duckdb"), current


def _run(database: Any, sql: str, max_rows: int, extract: bool) -> tuple[list[str], list[tuple], bool]:
    from superset.extensions import db, security_manager

    limited, _ = _check_select(sql, max_rows)
    security_manager.raise_for_access(database=database, sql=limited, schema="default")
    _rls_refusal(database, limited)
    with _db_connection(database, extract, max_rows) as conn:
        let_go()
        cur = conn.cursor()
        cur.execute(limited)
        columns = [d[0] for d in cur.description or []]
        rows = cur.fetchall()
    truncated = len(rows) > max_rows
    return columns, rows[:max_rows], truncated


# --------------------------------------------------------------------------------------------- #
# usual or not
# --------------------------------------------------------------------------------------------- #
USUAL_MIN_WEEKS = 3              # below this many earlier weeks with data: no verdict
USUAL_SENSITIVITY = 3.5          # median absolute deviations from the median that count as unusual
USUAL_MIN_CHANGE = 0.2           # and at least this relative change (a flat series moves little)


def _usual(now: float | None, before: list[float]) -> dict[str, Any]:
    """Verdict of one series: normal, high, low or unknown, from the same window on earlier weeks
    (median and median absolute deviation: one bad week does not widen the band)."""
    out: dict[str, Any] = {"now": None if now is None else round(now, 6),
                           "previous_weeks": [round(v, 6) for v in before]}
    if now is None or len(before) < USUAL_MIN_WEEKS:
        out.update(verdict="unknown", reason=f"{len(before)} earlier week(s) with data, {USUAL_MIN_WEEKS} needed")
        return out
    med = statistics.median(before)
    mad = statistics.median([abs(v - med) for v in before])
    scale = max(mad, abs(med) * 0.05, 1e-9)
    dev = (now - med) / scale
    change = abs(now - med) / abs(med) if med else (math.inf if now else 0.0)
    verdict = "normal"
    if abs(dev) >= USUAL_SENSITIVITY and change >= USUAL_MIN_CHANGE:
        verdict = "high" if dev > 0 else "low"
    out.update(median=round(med, 6), deviations=round(dev, 1), change_pct=None if math.isinf(change) else
               round(100 * (now - med) / abs(med), 1) if med else None, verdict=verdict)
    if verdict == "normal" and change >= 0.5 and not math.isinf(change):
        # far from the median, yet no more than the earlier weeks differ from each other: said, not hidden
        out["note"] = (f"{out['change_pct']:+g}% against the median, but the earlier weeks vary as much "
                       f"({min(before):g} to {max(before):g}): not unusual for this series")
    return out
