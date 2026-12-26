"""The jobs world of the store's tests: two databases of batch jobs, one of metrics, a rule and a word of the team."""

from __future__ import annotations

import pytest

from test_knowledge import _database


@pytest.fixture()
def lab(ctx):
    """A jobs index in two databases (main and replica), a metrics database with look-alike metrics, a team
    rule and a glossary term."""
    from superset.extensions import db

    from supagent.knowledge.store import source_for, upsert
    from supagent.models import Change, Chunk, Entry, KObject, Run, Source

    for model in (Change, KObject, Run, Source, Chunk):
        db.session.query(model).delete()
    db.session.query(Entry).filter(Entry.title.in_(["Decider rule", "Decider words"])).delete(synchronize_session=False)
    db.session.commit()
    main = _database("decider jobs", "osagg://127.0.0.1:9200/?timezone=Europe/Paris")
    replica = _database("decider jobs replica", "osagg://127.0.0.2:9200/?timezone=Europe/Paris")
    metrics = _database("decider metrics", "promagg://127.0.0.1:9009/prometheus")
    main, replica, metrics = (db.session.merge(d) for d in (main, replica, metrics))
    run = Run(kind="learn", reason="test")
    db.session.add(run)
    db.session.commit()
    fields = {"APPLICATION": ("keyword", ["BILLING", "PAYROLL", "ORDERS"]), "STATUS": ("keyword", ["FAILED", "SUCCESS"]),
              "ENV": ("keyword", ["PROD", "UAT"]), "NODE": ("keyword", ["srv-a-1", "srv-a-2"]),
              "DURATION_S": ("double", None)}
    for d in (main, replica):
        s = source_for(d)
        upsert(run, s, "index", "", "batch-jobs", {"description": "Batch job executions, one document per job run.",
                                                   "stats": {"docs": 1000, "time_field": "ts",
                                                             "time_range": ["2026-06-01", "2026-09-25"]}})
        for name, (dtype, values) in fields.items():
            upsert(run, s, "field", "batch-jobs", name, {"data_type": dtype, "stats": {"values": values or [],
                                                                                         "cardinality": len(values or [])}})
    s = source_for(metrics)
    for name, mtype, labels, help_ in (
            ("http_requests_total", "counter", {"application": ["BILLING", "ORDERS"], "code": ["200", "500"]},
             "HTTP requests served, by application and status code."),
            ("node_cpu_seconds_total", "counter", {"node": ["srv-a-1", "srv-a-2"], "mode": ["idle", "user"]},
             "Seconds the CPUs spent in each mode."),
            ("node_cpu_guest_seconds_total", "counter", {"node": ["srv-a-1"], "mode": ["user"]},
             "Seconds the CPUs spent running guests."),
            ("process_cpu_seconds_total", "counter", {"job": ["exporter"]}, "CPU time of the exporter process."),
            ("job_duration_seconds_bucket", "histogram", {"application": ["BILLING"], "le": ["60", "3600", "+Inf"]},
             "Job duration histogram.")):
        upsert(run, s, "metric", "", name, {"metric_type": mtype, "backend_help": help_,
                                            "stats": {"series": 4, "labels": list(labels)}})
        for label, values in labels.items():
            upsert(run, s, "label", name, label, {"data_type": "string", "stats": {"values": values,
                                                                                   "cardinality": len(values)}})
    db.session.add(Entry(title="Decider rule", classification="rule", content="Exclude the UAT environment "
                                                                              "(ENV = 'UAT') unless asked.",
                         enabled=True, version=1))
    db.session.add(Entry(title="Decider words", classification="glossary", content="night batch window: 00:00 "
                                                                                   "to 06:00 local time.",
                         enabled=True, version=1))
    db.session.commit()
    from supagent.knowledge.freshness import touch
    from supagent.knowledge.index import sync

    touch()
    sync()
    ids = [main.id, replica.id, metrics.id]
    yield {"main": main.id, "replica": replica.id, "metrics": metrics.id}
    db.session.rollback()                              # what this world made goes: the next tests start clean
    from superset.models.core import Database

    for model in (Change, KObject, Run, Source, Chunk):
        db.session.query(model).delete()
    db.session.query(Entry).filter(Entry.title.in_(["Decider rule", "Decider words"])).delete(synchronize_session=False)
    db.session.query(Database).filter(Database.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()
    touch()


