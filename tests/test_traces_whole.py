"""Who calls whom, and each service's usual day, from the spans of a trace table (the table is a DuckDB one here: the same SQL)."""
from __future__ import annotations

import contextlib
import datetime as dt

import pytest

NOW = dt.datetime(2026, 12, 23, 10, 0)


@pytest.fixture()
def spans(ctx, own_tables, monkeypatch):
    import duckdb
    from superset.extensions import db
    from superset.models.core import Database

    from supagent import tools
    from supagent.models import Facet, KObject, Link, Source

    con = duckdb.connect()
    con.execute('CREATE TABLE "spans-shop" ("spanID" VARCHAR, "parentSpanID" VARCHAR, "serviceName" VARCHAR, "peer.service" VARCHAR, "duration" DOUBLE, "startTimeMillis" TIMESTAMP, "kind" VARCHAR, "tag.error" VARCHAR)')
    rows = []
    for d in range(4):
        for i in range(40):
            at = NOW - dt.timedelta(days=d, minutes=10 * i)
            rows += [(f"a{d}-{i}", None, "shop-front", None, 90000.0, at, "server", "false"), (f"b{d}-{i}", f"a{d}-{i}", "orders-api", "mail-relay" if i % 2 else None, 40000.0, at + dt.timedelta(seconds=1), "server", "true" if i % 10 == 0 else "false")]
    rows.append(("z", "a0-1", "rare-one", None, 1.0, NOW - dt.timedelta(minutes=9), "server", "false"))
    con.executemany('INSERT INTO "spans-shop" VALUES (?,?,?,?,?,?,?,?)', rows)
    held = {"now": NOW, "con": con}

    @contextlib.contextmanager
    def connection(database, extract=True):
        yield con.cursor()

    monkeypatch.setattr(tools, "_db_connection", connection)
    monkeypatch.setattr(tools, "_local_now", lambda conn: held["now"])
    base = Database(database_name="traces", sqlalchemy_uri="sqlite://")
    db.session.add(base)
    db.session.flush()
    src = Source(database_id=base.id, backend="osagg")
    db.session.add(src)
    db.session.flush()
    db.session.add(KObject(source_id=src.id, kind="index", name="spans-shop", stats={"time_field": "startTimeMillis"}))
    for f in ("spanID", "parentSpanID", "serviceName", "peer.service", "duration", "startTimeMillis", "kind", "tag.error"):
        db.session.add(KObject(source_id=src.id, kind="field", parent="spans-shop", name=f))
    db.session.add_all([KObject(source_id=src.id, kind="index", name="no-time", stats={}), *(KObject(source_id=src.id, kind="field", parent="no-time", name=f) for f in ("spanID", "parentSpanID", "serviceName"))])
    vals = {n: Facet(facet="application", value=n, status="approved", source="data") for n in ("shop-front", "orders-api", "rare-one")}
    db.session.add_all(vals.values())
    db.session.commit()
    held.update(src=src.id, ids={n: f.id for n, f in vals.items()})
    from supagent.knowledge import freshness

    freshness.touch()
    freshness._SEEN["at"] = 0
    yield held
    db.session.rollback()
    refs = [f"facet:{i}" for i in held["ids"].values()]
    db.session.query(Link).filter(Link.a_ref.in_(refs)).delete(synchronize_session=False)
    db.session.query(KObject).filter_by(source_id=held["src"]).delete()
    db.session.query(Facet).filter(Facet.id.in_(held["ids"].values())).delete(synchronize_session=False)
    db.session.query(Source).filter_by(id=held["src"]).delete()
    db.session.delete(db.session.merge(base))
    db.session.commit()


def test_a_duration_in_milliseconds(ctx):
    from supagent.knowledge.spans import _ms, _table

    assert _ms("durationInNanos", set()) == 1e-6 and _ms("duration_ms", set()) == 1 and _ms("duration_us", set()) == 1e-3 and _ms("duration", {"startTimeMillis"}) == 1e-3 and _ms("duration", set()) == 1e-6
    assert _table('"spans-*"') == "spans-*"
    with pytest.raises(ValueError):
        _table("spans; DROP")


def test_who_calls_whom(spans):
    from superset.extensions import db

    from supagent.knowledge import spans as S
    from supagent.models import Link

    t = S.layouts()
    assert [x["table"] for x in t] == ["spans-shop"] and t[0]["ms"] == 1e-3 and t[0]["time"] == "startTimeMillis"
    calls = S._calls(t[0], 24)
    one = calls[("shop-front", "orders-api")]
    assert one["how"] == "parent" and 35 <= one["n"] <= 41 and abs(one["ms"] - 40) < 0.1 and calls[("orders-api", "mail-relay")]["how"] == "peer" and calls[("shop-front", "rare-one")]["n"] == 1
    r = S.run()
    ids = spans["ids"]
    x = db.session.query(Link).filter_by(a_ref=f"facet:{ids['shop-front']}", b_ref=f"facet:{ids['orders-api']}").one()
    assert r["written"] == 1 and x.kind == "calls" and x.source == "spans" and "about 40 ms each" in x.note and "spans-shop" in x.evidence, r                  # one call a day is no link
    assert S.run()["written"] == 0
    spans["now"] = NOW + dt.timedelta(days=400)                                                    # an old table: its own last day
    assert S._calls(t[0], 24)[("shop-front", "orders-api")]["n"] > 30
    spans["con"].execute('DELETE FROM "spans-shop"')
    assert S._calls(t[0], 24) == {} and S._calls({**t[0], "database": 999999}, 24) == {}
    spans["con"].execute('DROP TABLE "spans-shop"')
    assert S.run()["not_read"] == ["spans-shop"] and S.run(seconds=-1)["left"] is True


def test_each_services_usual_day(spans, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import behaviour as V
    from supagent.models import KObject

    r = V.run()
    ix = db.session.query(KObject).filter_by(source_id=spans["src"], kind="index", name="spans-shop").one()
    u = ix.stats["usual"]
    assert r["tables"] == 1 and u["server_spans"] and u["days"] >= 3, (r, u)
    s = u["services"]["orders-api"]
    assert s["spans_day"] == 40 and s["avg_ms"] == 40 and s["p95_ms"] == 40 and s["error_pct"] == 10 and s["busiest_hours"], s
    assert "orders-api" in V.line(u)
    assert V.run(seconds=-1)["left"] is True
    spans["con"].execute('DELETE FROM "spans-shop"')
    assert V.run()["tables"] == 0
    spans["con"].execute('DROP TABLE "spans-shop"')
    assert V.run()["not_read"] == ["spans-shop"]
