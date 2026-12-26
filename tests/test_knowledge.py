"""The learned dictionary: change detection, measured relations, catalog, LLM descriptions,
and what each user may see of it."""

from __future__ import annotations

import datetime as dt

import pytest


def _database(name: str, uri: str):
    from superset.extensions import db
    from superset.models.core import Database

    d = db.session.query(Database).filter_by(database_name=name).one_or_none()
    if d is None:
        d = Database(database_name=name, sqlalchemy_uri=uri)
        db.session.add(d)
        db.session.commit()
    return d


@pytest.fixture()
def world(ctx):
    """An OpenSearch database (jobs index) and a metrics database (node_cpu metric), learned
    once; alice may query only the OpenSearch one."""
    from superset.extensions import db, security_manager as sm

    from supagent.knowledge.store import source_for, upsert
    from supagent.models import Change, KObject, Run, Source

    for model in (Change, KObject, Run, Source):
        db.session.query(model).delete()
    db.session.commit()
    jobs_db = _database("jobs", "osagg://127.0.0.1:9200/?timezone=Europe/Paris")
    prom_db = _database("metrics", "promagg://127.0.0.1:9009/prometheus")
    role = sm.find_role("jobs reader") or sm.add_role("jobs reader")
    pvm = sm.find_permission_view_menu("database_access", jobs_db.perm) or \
        sm.add_permission_view_menu("database_access", jobs_db.perm)
    sm.add_permission_role(role, pvm)
    alice = sm.find_user(username="alice")
    if role not in alice.roles:
        alice.roles.append(role)
    db.session.commit()
    run = Run(kind="learn", reason="test")
    db.session.add(run)
    db.session.commit()
    s_jobs, s_prom = source_for(jobs_db), source_for(prom_db)
    upsert(run, s_jobs, "index", "", "jobs", {"stats": {"docs": 1000, "time_field": "ts",
                                                          "time_range": ["2026-09-01 00:00", "2026-09-24 23:00"]}})
    upsert(run, s_jobs, "field", "jobs", "NODE", {"data_type": "keyword",
                                                   "stats": {"cardinality": 4, "values": ["srv-1", "srv-2", "srv-3", "srv-4"]}})
    upsert(run, s_jobs, "field", "jobs", "STATUS", {"data_type": "keyword",
                                                     "stats": {"cardinality": 2, "values": ["FAILED", "SUCCESS"]}})
    upsert(run, s_prom, "metric", "", "node_cpu_seconds_total", {"metric_type": "counter", "unit": "seconds",
                                                                  "backend_help": "Seconds the CPUs spent in each mode.",
                                                                  "stats": {"series": 32}})
    upsert(run, s_prom, "label", "node_cpu_seconds_total", "node",
           {"data_type": "string", "stats": {"cardinality": 4, "values": ["srv-1", "srv-2", "srv-3", "srv-9"]}})
    upsert(run, s_prom, "label", "node_cpu_seconds_total", "mode",
           {"data_type": "string", "stats": {"cardinality": 2, "values": ["idle", "user"]}})
    for s in (s_jobs, s_prom):
        s.last_learned_at = dt.datetime.utcnow()
    db.session.commit()
    return {"jobs": jobs_db, "metrics": prom_db, "run": run, "s_jobs": s_jobs, "s_prom": s_prom}


def test_first_run_records_no_new_then_changes(world):
    from superset.extensions import db

    from supagent.knowledge.store import mark_gone, upsert
    from supagent.models import Change, KObject, Run

    first = db.session.query(Change).filter_by(run_id=world["run"].id).all()
    assert first == []                                  # a first run finds everything new: nothing recorded
    run2 = Run(kind="learn", reason="test")
    db.session.add(run2)
    db.session.commit()
    s_prom = world["s_prom"]
    upsert(run2, s_prom, "metric", "", "node_cpu_seconds_total", {"metric_type": "gauge", "stats": {"series": 320}})
    upsert(run2, s_prom, "metric", "", "node_load1", {"metric_type": "gauge", "stats": {"series": 4}})
    gone = mark_gone(run2, s_prom, "metric", {("", "node_load1")})
    db.session.commit()
    kinds = sorted(c.change for c in db.session.query(Change).filter_by(run_id=run2.id))
    assert kinds == ["cardinality", "gone", "new", "type"]
    assert gone == 1
    cpu = db.session.query(KObject).filter_by(name="node_cpu_seconds_total").one()
    assert cpu.gone_at is not None
    assert cpu.description == "Seconds the CPUs spent in each mode." and cpu.description_source == "backend"
    run3 = Run(kind="learn", reason="test")
    db.session.add(run3)
    db.session.commit()
    upsert(run3, s_prom, "metric", "", "node_cpu_seconds_total", {"metric_type": "gauge", "stats": {"series": 320}})
    db.session.commit()
    assert [c.change for c in db.session.query(Change).filter_by(run_id=run3.id)] == ["back"]


def test_learning_gone_from_listing_even_when_profiling_stops(world, monkeypatch):
    """A time limit stops the profiling, not the knowledge of which metrics disappeared."""
    import time as _time

    from superset.extensions import db

    from supagent.knowledge import learn_metrics as lm
    from supagent.models import KObject, Run

    class Meta:
        kind, labels, unit, help, is_counter = "gauge", ["node"], "", "", False

    class Client:
        def metadata(self):
            return {}

    class Conn:
        client = Client()

        class schema:  # noqa: N801
            @staticmethod
            def meta(name):
                return Meta()

        def list_tables(self):
            return ["node_load1"]                      # node_cpu_seconds_total disappeared

        def close(self):
            pass

    monkeypatch.setattr("supagent.sources._promagg_connection", lambda database: Conn())
    run = Run(kind="learn", reason="test")
    db.session.add(run)
    db.session.commit()
    out = lm.learn_metrics(run, world["s_prom"], world["metrics"], deadline=_time.time() - 1)   # no time at all
    assert out["complete"] is False and out["gone"] >= 1
    cpu = db.session.query(KObject).filter_by(kind="metric", name="node_cpu_seconds_total").one()
    assert cpu.gone_at is not None


def test_admins_curate_the_dictionary(app):
    """Requests run outside any test context: each has its own g, as in production."""
    from conftest import login

    with app.app_context():
        from superset.extensions import db

        from supagent.knowledge.store import source_for, upsert
        from supagent.models import KObject

        src = source_for(_database("jobs", "osagg://127.0.0.1:9200/?timezone=Europe/Paris"))
        obj = upsert(None, src, "field", "jobs", "RESULT", {"data_type": "keyword", "stats": {}})
        db.session.commit()
        oid = obj.id
    with app.test_client() as c:
        login(c, "alice")                                   # may read the dictionary, not change it
        assert c.post(f"/supagent/dictionary/api/objects/{oid}", json={"description": "x"}).status_code in (401, 403)
    with app.test_client() as c:
        login(c, "admin")
        r = c.post(f"/supagent/dictionary/api/objects/{oid}", json={"description": "Final status of the run",
                                                                   "synonyms": "state, outcome"})
        row = r.get_json()
        assert r.status_code == 200, row
        assert (row["description"], row["description_source"], row["verified"]) == \
            ("Final status of the run", "curated", True)
    with app.app_context():
        from superset.extensions import db

        from supagent.models import KObject

        assert db.session.get(KObject, oid).synonyms == ["state", "outcome"]


def test_what_the_catalog_gives_is_not_peoples_work(world, monkeypatch):
    """A description the catalog gives an object is written again by the next run: forgetting does
    not keep the object for it; a description an admin wrote in the dictionary page differs."""
    from superset.extensions import db

    from supagent.knowledge import curated
    from supagent.knowledge.forget import _people
    from supagent.models import KObject

    status = db.session.query(KObject).filter_by(kind="field", name="STATUS").one()
    status.description, status.description_source, status.verified = "Job status", "curated", True
    db.session.commit()
    monkeypatch.setattr(curated, "load_catalog", lambda: {"indices": {"jobs": {"fields": {"STATUS": "Job status"}}}})
    catalog = curated.catalog_texts()
    assert not _people(status, catalog)                        # from the catalog: applied again
    status.description = "The status of the run, as an admin explained it"
    assert _people(status, catalog)                            # written in the dictionary page


