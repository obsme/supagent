"""What the agent is told of the data: everything the learning can know of an index, a field, a metric and a label, said in lines; the
relations with their evidence; and a text longer than its room cut where a line ends."""
from __future__ import annotations

import datetime as dt

import pytest

from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401
from test_tools_whole import T, world  # noqa: F401


@pytest.fixture()
def rich(T, world):  # noqa: F811
    """The learned platform, with everything a longer life teaches it."""
    from superset.extensions import db

    from supagent.models import KObject, Relation

    q = lambda **kw: db.session.query(KObject).filter_by(**kw).first()  # noqa: E731
    ix = db.session.query(KObject).filter(KObject.kind == "index", KObject.name.like("logs-shop%")).first()
    app, level = q(kind="field", parent=ix.name, name="app"), q(kind="field", parent=ix.name, name="level")
    m = q(kind="metric", name="node_load1")
    lb = q(kind="label", parent="node_load1", name="instance")
    changed = [ix, app, level, m, lb]
    kept = [(o, dict(o.stats or {}), o.description, o.description_source, o.synonyms, o.unit) for o in changed]
    ix.stats = {**(ix.stats or {}), "kind": {"kind": "spans", "layout": "Jaeger", "duration": "duration_ms", "duration_unit": "microseconds", "start": "startTime"}, "same_events": [f"{ix.name} and logs-copy"], "timezone": "Europe/Paris",
                "usual": {"from": "2026-12-01", "to": "2026-12-14", "days": 14, "server_spans": True, "services": {"checkout": {"spans_day": 100, "avg_ms": 20, "p95_ms": 90, "error_pct": 1, "days": 14, "busiest_hours": [9, 10]}}},
                "usual_logs": {"day": "2026-12-14", "services": {"checkout": [{"pattern": "payment <n> done", "level": "INFO", "lines": 1200, "from": "08:00", "to": "20:00"}]}}, "container": None}
    app.stats, app.description, app.description_source, app.synonyms = {"cardinality": 1234, "filled_pct": 80, "computed": "from the host"}, "the application", "llm", ["service"]
    level.stats = {"values": [f"L{i}" for i in range(40)], "partial": True}
    m.stats = {**(m.stats or {}), "series": 12, "data_from": "2026-12-01", "data_to": "2026-12-23", "rate_total": 3.5, "rate_max_series": 1.5, "window": "24 h", "min": 0.1, "max": 9, "avg": 2, "p50": 1, "p95": 8, "note": "read on a sample",
               "data_says": {"increases_only": 5000, "goes_down": 12}}
    lb.stats, lb.description, lb.description_source = {"values": [f"srv-{i}" for i in range(20)]}, "the server", "llm"
    rels = [Relation(a_id=app.id, b_id=lb.id, relation="same_values", origin="measured", confidence=0.9, evidence={"common": 7, "coverage": 0.9, "examples": ["a"], "port_stripped": True}),
            Relation(a_id=level.id, b_id=lb.id, relation="curated", origin="curated", confidence=1, evidence={"description": "the same thing"})]
    db.session.add_all(rels)
    db.session.commit()
    yield {"index": ix.name, "world": world}
    db.session.rollback()
    for r in rels:
        db.session.delete(r)
    for o, st, d, src, syn, unit in kept:
        o.stats, o.description, o.description_source, o.synonyms, o.unit = st, d, src, syn, unit
    db.session.commit()


def test_an_index_with_all_that_is_known(T, rich):  # noqa: F811
    text = T.describe_data(index=rich["index"])
    for part in ("kind: ", "microseconds", "the same events shipped twice", "checkout", "payment <n> done", "Europe/Paris time", '"app"', "(AI-written, unverified)", "[also: service]", "1,234 distinct values", "(filled in 80% of documents)", "(from the host)",
                 "values seen in a sample (others may exist)", "(40)", "same values as metric labels", "its host: instance is host:port", "the same thing"):
        assert part in text, (part, text)


def test_a_metric_with_all_that_is_known(T, rich):  # noqa: F811
    text = T.describe_data(index="node_load1")
    for part in ("12 series", "data from about 2026-12-01 to 2026-12-23", "rate over 24 h", "values over 24 h: 0.1 .. 9", "p50 1, p95 8", "read on a sample", "only increased over a day", "a level, not a count", "instance (the server", "srv-0", "...",
                 "labels with the same values as index fields", "relationship: "):
        assert part in text, (part, text)


def test_words_guides_formulas_and_what_is_not_there(T, rich, monkeypatch):  # noqa: F811
    from supagent.knowledge import catalog, describe as D

    monkeypatch.setattr(catalog, "guides", lambda: [{"title": "Checkout errors", "category": "ops", "text": "Look at the payment first. " * 50}])
    monkeypatch.setattr(catalog, "formulas", lambda: [{"title": "checkout rate", "text": "checkout rate = SUM(a) / SUM(b)", "database_id": None}])
    text = T.describe_data("errors of checkout payment")
    assert "Guide \u201cCheckout errors\u201d (ops):" in text and "Formulas of the team" in text
    text = T.describe_data(index="node_nothing")
    assert "there is no index or metric named 'node_nothing'" in text and "the metrics whose name begins with node_" in text
    monkeypatch.setattr(D, "SECTION_CHARS", 300)
    assert "... (more: describe_data(index=<name>))" in T.describe_data("errors of checkout")
    monkeypatch.setattr(D, "MAX_CHARS", 1300)
    assert len(T.describe_data("errors of checkout")) <= 1300
    monkeypatch.setattr(catalog, "guides", lambda: 1 / 0)
    monkeypatch.setattr(catalog, "formulas", lambda: 1 / 0)
    assert "Metrics (Prometheus / Mimir)" in T.describe_data(index="node_load1")


def test_a_field_that_holds_days(T, rich, monkeypatch):  # noqa: F811
    from supagent.knowledge import describe as D, period
    from supagent.models import KObject

    monkeypatch.setattr(period, "day_stats", lambda st: True)
    monkeypatch.setattr(period, "osagg_reads_days", lambda: True)
    f = KObject(kind="field", name="day", data_type="date", stats={"min": "2026-12-01T00:00:00Z", "max": "2026-12-23T00:00:00Z"})
    assert "(days: compare it with dates alone)" in D._field_line(f)
    assert "days: compare it with dates alone" in T.describe_data(index=rich["index"])
    assert D._field_line(KObject(kind="field", name="n", data_type="long", unit="ms", stats={"min": 1, "max": 5, "avg": 2.5})).endswith("range 1 .. 5, avg 2.5") and dt
