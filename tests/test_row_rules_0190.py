"""(0.19.0) Row-level security: what a dataset hides from a user, no figure reads around it, whatever asks (chat, tools API, MCP server, reports): metrics
are asked in PromQL and indices in SQL on the database's own connection, which knows nothing of Superset's rules."""
from __future__ import annotations

import types

import pytest


@pytest.fixture()
def ruled(ctx, monkeypatch):
    """alice (role Gamma) may read the rows of France only of three datasets: a metric, a query on a metric, a family of indices."""
    from superset import security_manager as sm
    from superset.connectors.sqla.models import RowLevelSecurityFilter, SqlaTable
    from superset.extensions import db
    from superset.models.core import Database

    def empty():
        db.session.rollback()
        for r in db.session.query(RowLevelSecurityFilter).filter_by(name="zq own country"):
            r.tables, r.roles = [], []
            db.session.flush()
            db.session.delete(r)
        for d in db.session.query(Database).filter(Database.database_name.like("zq-%")).all():
            for t in db.session.query(SqlaTable).filter_by(database_id=d.id).all():
                db.session.delete(t)
            db.session.flush()
            db.session.delete(d)
        db.session.commit()
        db.session.expunge_all()

    empty()
    bases = {n: Database(database_name=f"zq-{n}", sqlalchemy_uri=f"{n}://h:9090/") for n in ("promagg", "osagg")}
    db.session.add_all(bases.values())
    db.session.commit()
    rows = [SqlaTable(table_name="zq_orders_total", database=bases["promagg"]), SqlaTable(table_name="by hand", database=bases["promagg"], sql="SELECT * FROM zq_paid_total WHERE {{ x }} > 1"),
            SqlaTable(table_name="zq_free_total", database=bases["promagg"]), SqlaTable(table_name="zqjobs-*", database=bases["osagg"])]
    db.session.add_all(rows)
    db.session.commit()
    db.session.add(RowLevelSecurityFilter(name="zq own country", filter_type="Regular", clause="country = 'FR'", tables=[rows[0], rows[1], rows[3]], roles=[sm.find_role("Gamma")]))
    db.session.commit()
    bases = {n: types.SimpleNamespace(id=d.id, sqlalchemy_uri_decrypted=d.sqlalchemy_uri, get_extra=lambda: {}, backend=n) for n, d in bases.items()}
    asked = []

    class Client:
        def _call(self, method, path, fields=None, *a, **k):
            asked.append(dict(fields or {}).get("query") or dict(fields or {}).get("match[]") or path)
            return []

    import promagg

    monkeypatch.setattr(promagg, "connect", lambda **k: types.SimpleNamespace(client=Client(), fixed_now="x"))
    yield bases, asked
    empty()


def _ask(bases, *exprs, key="query"):
    from supagent.sources import _promagg_connection

    conn = _promagg_connection(bases["promagg"])
    for e in exprs:
        conn.client._call("POST", "/api/v1/query", [(key, e), ("time", "1")])


@pytest.mark.parametrize("expr", ["sum(rate(zq_orders_total[5m]))", 'sum by (app) (zq_orders_total{app="x"})', 'count(last_over_time({__name__="zq_orders_total"}[60s]))',
                                  "100 * zq_free_total / zq_orders_total", "sum(zq_paid_total)"])
def test_a_metric_with_rules_is_never_read_around_them(ruled, expr):
    from supagent.security import acting_as
    from supagent.sources import ToolError

    bases, asked = ruled
    with acting_as("alice"), pytest.raises(ToolError, match="row-level security rules apply to you on .*zq_(orders|paid)_total.*open it in Superset"):
        _ask(bases, expr)
    assert not asked
    with acting_as("admin"):                                  # no rule for this role: as before
        _ask(bases, expr)
    assert asked == [expr]


def test_the_other_metrics_are_read_as_before(ruled):
    from supagent.security import acting_as

    bases, asked = ruled
    same = ["sum(zq_free_total)", "vector(1)", "sum(zq_orders_total_other)", 'zq_free_total{app="a{b"}']
    with acting_as("alice"):
        _ask(bases, *same)
        assert asked == same
        asked.clear()
        _ask(bases, 'count by (__name__, host) ({host=~"(?i:srv-1)"})', '{__name__=~"zq_.*"}')         # whatever has this server: the metrics with rules left out
        _ask(bases, '{host="srv-1"}', key="match[]")
        from supagent.sources import _promagg_connection

        _promagg_connection(bases["promagg"]).client._call("GET", "/api/v1/label/host/values", None)       # every value of a label
    left = '{__name__!~"zq_orders_total|zq_paid_total",'
    assert asked == [f'count by (__name__, host) ({left}host=~"(?i:srv-1)"}})', f'{left}__name__=~"zq_.*"}}', f'{left}host="srv-1"}}', f'{left}__name__=~".+"}}']


@pytest.mark.parametrize("sql,read", [('SELECT COUNT(*) FROM "zqjobs-*"', False), ('SELECT COUNT(*) FROM "zqjobs-2026.09"', False), ('SELECT 1 FROM "zqother"', True),
                                      ('WITH zqother AS (SELECT * FROM "zqjobs-*") SELECT * FROM zqother', False)])
def test_an_index_of_the_family_is_not_read_around_the_rules(ruled, sql, read):
    from supagent.security import acting_as
    from supagent.sources import ToolError, _rls_refusal

    bases, _asked = ruled
    with acting_as("admin"):
        _rls_refusal(bases["osagg"], sql)
    with acting_as("alice"):
        if read:
            _rls_refusal(bases["osagg"], sql)
        else:
            with pytest.raises(ToolError, match="row-level security rules apply to you on"):
                _rls_refusal(bases["osagg"], sql)
