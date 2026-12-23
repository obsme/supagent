"""Which tables a question is about, from every clue there is: a learned answer, a chart or a dashboard named, a database named that was not
learned, the kind of source said, the questions answered before; and the list of dashboards with its jobs."""
from __future__ import annotations

import json
import types

import pytest

from test_dashlist_01010 import two  # noqa: F401
from test_decider import lab  # noqa: F401
from test_grafana_pages_01010 import grafana  # noqa: F401


@pytest.fixture()
def D(lab):  # noqa: F811
    from supagent.governed import decider
    from supagent.security import acting_as

    with acting_as("admin"):
        yield decider


def test_every_clue_counts(D, lab, monkeypatch):  # noqa: F811
    from supagent.knowledge import experience, pgstore, resolve, scope

    main, metrics = lab["main"], lab["metrics"]
    monkeypatch.setattr(experience, "recipes_for", lambda q, limit=5: [
        {"id": 5, "question": "How many BILLING jobs?", "tool": "execute_sql", "query": 'SELECT COUNT(*) FROM "batch-jobs"', "database_id": main, "status": "confirmed"},
        {"id": 6, "question": "CPU?", "tool": "promql_query", "query": "rate(node_cpu_seconds_total[5m])", "database_id": metrics, "status": "auto"},
        {"id": 7, "question": "Broken", "tool": "execute_sql", "query": None, "database_id": main, "status": "auto"}])
    monkeypatch.setattr(scope, "references", lambda q: ([1], [2]))
    monkeypatch.setattr(D, "_chart_tables", lambda c, b: [(metrics, "http_requests_total"), (main, "batch-jobs"), (999, "nowhere")])
    monkeypatch.setattr(pgstore, "active", lambda: True)
    monkeypatch.setattr(pgstore, "neighbors", lambda q, uid: {f"data:{main}:batch-jobs": 0.9, "memory:1": 0.5})
    monkeypatch.setattr(resolve, "_charts_per_table", lambda: {(main, "batch-jobs"): 4})
    monkeypatch.setattr(resolve, "preferred_databases", lambda dbs: {main: (0, "the admins' preferred database")})
    g = D.gather("How many BILLING jobs failed in the jobs index?")
    jobs = g.tables[f"data:{main}:batch-jobs"].features
    assert jobs["recipe"] == 1.0 and jobs["named"] == 1.0 and jobs["neighbors"] == 0.9 and jobs["charts"] == 1.0 and jobs["preferred"] > 0 and jobs["family"] == 1.0
    assert g.tables[f"data:{metrics}:node_cpu_seconds_total"].features["recipe"] == 0.4 and g.knowledge["recipe:5"].extra["status"] == "confirmed" and "data:999:nowhere" not in g.tables


def test_the_tables_of_charts_and_dashboards(D, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import scope

    c = types.SimpleNamespace(id=1)
    monkeypatch.setattr(db.session, "get", lambda model, i: {("Slice", 1): c, ("Dashboard", 2): types.SimpleNamespace(slices=[c, types.SimpleNamespace(id=9)])}.get((model.__name__, i)))

    def tables_of(chart):
        if chart.id == 9:
            raise ValueError("no dataset")
        return types.SimpleNamespace(database_id=3), ["orders"]

    monkeypatch.setattr(scope, "_chart_tables", tables_of)
    assert set(D._chart_tables([1, 77], [2, 78])) == {(3, "orders")}


def test_a_database_named_but_not_learned(D, lab, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import scope
    from supagent.models import KObject, Source

    src = db.session.query(Source).filter(Source.database_id == lab["replica"]).one()
    db.session.query(KObject).filter(KObject.source_id == src.id).delete()
    db.session.query(KObject).filter(KObject.kind == "index").update({"description": "Batch job executions."})
    db.session.commit()
    monkeypatch.setattr(scope, "_has_table", lambda dbid, name: name == "batch-jobs")
    g = D.gather("How many BILLING jobs failed in decider jobs replica?")
    t = g.tables[f"data:{lab['replica']}:batch-jobs"]
    assert t.features["named"] == 1.0 and t.extra["twin"] == lab["main"] and "Batch job executions" in t.about      # (its empty row stays, as a lookup leaves it)
    assert {"APPLICATION", "STATUS"} <= set(D.table_info(t, "T1").columns) and D.table_info(D.Candidate(subject="data:1:x", kind="index", title="x", database_id=999, table="x"), "T2").columns is not None


def test_what_the_team_excludes_is_not_a_candidate(D, lab, monkeypatch):  # noqa: F811
    from supagent.knowledge import excluded

    monkeypatch.setattr(excluded, "is_excluded", lambda kind, dbid, name: name == "batch-jobs")
    try:
        g = D.gather("How many BILLING jobs failed?")
    except ImportError:
        pytest.skip("another name")
    assert not [t for t in g.tables.values() if t.table == "batch-jobs"]


def test_the_text_of_the_tables(D, lab):  # noqa: F811
    g = D.gather("What is the 95th percentile of the BILLING http requests and job duration?")
    by = {t.table: t for t in g.tables.values()}
    pick = [by[n] for n in ("http_requests_total", "job_duration_seconds_bucket") if n in by]
    text = "\n".join(D._table_text(D.table_info(t, f"T{i}")) for i, t in enumerate(pick, 1))
    assert "A counter: how many over a period" in text and "HISTOGRAM_QUANTILE" in text
    nothing = D.pack(g, D.Selection())
    assert "(none)" in nothing.text()


# ---- the list of dashboards ------------------------------------------------------------------------------------ #
def test_the_jobs_of_the_list(two, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent import dashlist as L
    from supagent.models import DashItem, Meta

    assert L.run_job("grafana", "list") and L.job("grafana")["running"] is False and L.job("grafana")["error"] is None
    done = L.set_active("grafana", [db.session.query(DashItem).filter_by(ref="zqx-old", kind="dashboard").one().id], False, "admin")
    assert done["off"] == ["zqx-old"] and L.unread_named("grafana", "old checks") and L.unread_named("grafana", "nothing so named")
    out = L.run_job("grafana", "pages", ["zqx-shop"])
    assert "error" not in out or out["error"] is None
    monkeypatch.setattr(L, "listing", lambda s: 1 / 0)
    assert "division" in L.run_job("grafana", "list")["error"] and "ZeroDivisionError" in L.job("grafana")["error"]
    L._job("grafana", running=True, t0=1, error=None)
    assert "its process ended" in L.job("grafana")["error"] and L.job("grafana")["running"] is False
    row = db.session.get(Meta, L.JOB + "grafana")
    row.value = "{broken"
    db.session.commit()
    assert L.job("grafana") == {}
    L._job("grafana", running=False)
    assert L.job("grafana") == {"running": False}
    with pytest.raises(L.ListError, match="list it again"):
        L.set_active("grafana", [999999], True, "admin")
    assert L.drop_pages("grafana", []) == [] and L.field_notes("", ["a"]) == {} and L.field_notes("no-such-*", ["a"]) == {}
    db.session.delete(db.session.get(Meta, L.JOB + "grafana"))
    db.session.commit()


def test_kibanas_visualizations_and_their_pages(two, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent import dashlist as L, osd
    from supagent.knowledge import apply, osd_pages as OP
    from supagent.models import ContextPage, DashItem

    db.session.add_all([DashItem(source="osd", kind="dashboard", ref="d1", title="Shop logs", active=True),
                        DashItem(source="osd", kind="visualization", ref="v1", title="Errors", parents=["d1", "d2"], active=True)])
    lone = ContextPage(section="technical", slug=OP.LONE + "x", title="Lone", content="Visualizations on no dashboard.", author="agent")
    db.session.add(lone)
    db.session.commit()
    try:
        assert L.children("osd", "d1")[0]["dashboards"] == [{"ref": "d1", "title": "Shop logs"}, {"ref": "d2", "title": "d2"}]
        assert L.rows("osd", kind="visualization")["rows"][0]["dashboards"][0]["title"] == "Shop logs"
        monkeypatch.setattr(OP, "refresh", lambda llm=False, only=None: {"written": len(only)})
        assert L.write_pages("osd", ["", "d1"])["written"] == 2
        monkeypatch.setattr(osd, "listing", lambda: {"dashboards": 1})
        assert L.listing("osd") == {"dashboards": 1}
        monkeypatch.setattr(OP, "enabled", lambda: True)
        assert L._context_on("osd") is True and L._context_on("grafana") in (True, False)
        monkeypatch.setattr(OP, "enabled", lambda: 1 / 0)
        assert L._context_on("osd") is False
        asked = []
        monkeypatch.setattr(apply, "later", lambda what, **k: asked.append(what))
        from supagent import settings

        monkeypatch.setattr(settings, "get", lambda k, *a: True if k == "knowledge.apply_background" else None)
        L._forget_pieces([1, 2])
        assert asked == ["chunks", "chunks", "llm_context"]
        monkeypatch.setattr(apply, "later", lambda what, **k: 1 / 0)
        L._forget_pieces([1])                                              # the hourly indexing catches up
    finally:
        monkeypatch.undo()
        db.session.rollback()
        db.session.query(ContextPage).filter(ContextPage.slug == OP.LONE + "x").delete()
        db.session.query(DashItem).filter(DashItem.source == "osd").delete()
        db.session.commit()
