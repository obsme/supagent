"""What the learning reads, at its edges: a source that stops in the middle, fields and labels that go together, Grafana's pages written
from every kind of dashboard and rule, the catalog and the search when a part of them is away."""
from __future__ import annotations

import types

import pytest


N = types.SimpleNamespace


def broken(*a, **k):
    raise RuntimeError("it is away")


# ------------------------------------------------------------------ the logs


def test_small_readings_of_the_logs(ctx):
    from supagent.knowledge import learn_indices as L

    assert L._ms_to_iso(None, None) is None and L.computed_fields(N(), "i") == {} and L.prefer_dataset_time({}, {}, 1, ()) is None
    assert L.dataset_time_now(N(stats={}), None, 1, ()) is False
    conn = N(label_column="labels", label_time_column=None, table_meta=lambda i: None)
    assert L.computed_fields(conn, "i") == {}


# ------------------------------------------------------------------ the metrics
def test_a_metrics_source_that_stops(ctx):
    from supagent.knowledge import learn_metrics as M

    def stop(*a, **k):
        raise M.SourceStopped("the source does not answer any more")
    dead = N(client=N(series=stop, query=stop, label_values=stop), tz=None)
    now = 1_790_000_000_000
    for call in (lambda: M._vector(dead, "up", now), lambda: M._exists(dead, "up", 0, now), lambda: M.label_sample(dead, "up", now), lambda: M.batch_counts(dead, ["up"], now), lambda: M.batch_labels(dead, {"up": 1}, now)):
        with pytest.raises(M.SourceStopped):
            call()
    bad = N(client=N(series=broken, query=broken), tz=None)
    assert M._vector(bad, "up", now) == [] and M._exists(bad, "up", 0, 1) is False and M._first_sample(bad, "up", 0, now) is None
    assert M._iso(None, bad) is None and M.batch_counts(bad, [], now) == {} and M.batch_labels(bad, {"up": 1}, now) == {}


# ------------------------------------------------------------------ the run


# ------------------------------------------------------------------ Grafana's pages


# ------------------------------------------------------------------ the catalog
def test_the_catalog_refuses_what_it_cannot_read(ctx, monkeypatch, tmp_path):
    from superset.extensions import db

    from supagent.knowledge import catalog as C
    from supagent.models import Entry

    with pytest.raises(C.CatalogError):
        C.parse_entry("metrics", "yaml", "tables: 3")
    assert C.parse_entry("glossary", "yaml", "") == {}
    with pytest.raises(C.CatalogError, match="nothing reads these entries since"):
        C.save_entry({"title": "x", "classification": "checks", "content": "a: {expr: b}"}, by="admin")
    for values, more in (({"title": "x", "classification": "zq"}, {}), ({"title": "x", "classification": "glossary"}, {"entry_id": -1})):
        with pytest.raises(C.CatalogError):
            C.save_entry(values, by="admin", **more)
    with pytest.raises(C.CatalogError, match="mapping"):
        C.import_catalog("- 1")
    try:
        assert C.import_catalog("glossary: {ZQT: a word of the tests}", "admin")["added"] == 1
        again = C.import_catalog("glossary: {ZQT: another word}", "admin")
        assert again["updated"] == 1, again
        e = db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.content.like("%another word%")).one()
        with pytest.raises(C.CatalogError, match="changed meanwhile"):
            C.delete_entry(e.id, "admin", expected_version=e.version + 5)
        assert C.import_catalog("indices: {}", "admin", mode="replace")["deleted"] >= 1
    finally:
        db.session.query(Entry).delete()
        db.session.commit()
        C.invalidate()
    f = tmp_path / "catalog.yaml"
    f.write_text("glossary: {A: b}")
    monkeypatch.setenv("SUPAGENT_CATALOG", str(f))
    assert C._from_file() == {"glossary": {"A": "b"}}
    monkeypatch.setattr(db.session, "query", broken)
    monkeypatch.setattr(db.session, "get", broken)
    assert C._from_entries() == (None, [], []) and C._from_document() is None


# ------------------------------------------------------------------ the search, and which database a question is about


# ------------------------------------------------------------------ the days a question and a query name


