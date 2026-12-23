"""What the data says of names that are one thing, run whole on tables with known rows: the services told by their pods (podnames),
an inventory's other names (aliases), the same events in two log tables (duplicates)."""
from __future__ import annotations

import datetime as dt

import pytest

import sqlbox
from test_knowledge import world  # noqa: F401  (the fixture)

NOW = dt.datetime(2026, 9, 27, 11, 0)
DAY = dt.datetime(2026, 9, 26, 10, 0, 14)
RANGE = ["2026-09-23 22:00", "2026-09-27 08:59"]
OTEL = {"kind": "logs", "message": "body", "service": "resource.service.name", "pod": "resource.k8s.pod.name"}
FLUENT = {"kind": "logs", "message": "log", "service": "kubernetes.labels.app", "pod": "kubernetes.pod_name"}


@pytest.fixture()
def clean(world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent import settings
    from supagent.models import Facet, KObject, Link

    db.session.query(Link).delete()
    db.session.query(Facet).filter(Facet.facet == "application").delete()
    for ix in db.session.query(KObject).filter(KObject.kind == "index"):
        ix.stats = {k: v for k, v in (ix.stats or {}).items() if k != "kind"}
    db.session.commit()
    monkeypatch.setattr("supagent.agent.now", lambda: NOW)
    settings.set_value("categories.review_all", False)
    yield world
    settings.set_value("categories.review_all", None)
    for ix in db.session.query(KObject).filter(KObject.kind == "index", KObject.name.like("same-%")):
        db.session.delete(ix)
    db.session.commit()


def table(world, name, stats, fields=()):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge.store import upsert
    from supagent.models import Run

    run = db.session.query(Run).first()
    ix = upsert(run, world["s_jobs"], "index", "", name, {"stats": stats})
    for f, held in fields:
        upsert(run, world["s_jobs"], "field", name, f, {"data_type": "keyword", "stats": {"values": held}})
    db.session.commit()
    return ix


def values(*names, **more):
    from superset.extensions import db

    from supagent.models import Facet

    out = [Facet(facet="application", value=n, status="approved", source="data", **more) for n in names]
    db.session.add_all(out)
    db.session.commit()
    return out


def test_one_service_told_by_its_pods_in_two_tables(clean, monkeypatch):
    """Kubernetes says "orders", OpenTelemetry "shop-orders": the same pods. The table that cannot be read hides nothing."""
    from superset.extensions import db

    from supagent.knowledge import podnames
    from supagent.models import Facet

    for name in ("same-pods", "same-traces", "same-broken"):
        table(clean, name, {"kind": {"service": "svc", "pod": "pod"}, "time_field": "t", "time_range": RANGE})
    table(clean, "same-timeless", {"kind": {"service": "svc", "pod": "pod"}})
    names = ("svc", "pod", "t")
    rows = lambda *svcs: [(s, f"{p}-{i}", DAY) for s, p in svcs for i in range(3)]  # noqa: E731
    asked = sqlbox.install(monkeypatch, {"same-pods": (names, rows(("orders", "o"), ("billing", "b")) + [(None, "x", DAY), ("late", "l", DAY + dt.timedelta(days=1))]),
                                         "same-traces": (names, rows(("shop-orders", "o"), ("search", "s")))}, refuse=["same-broken"])
    keep, _old, _other = values("orders", "shop-orders", "billing")
    out = podnames.run()
    assert out["tables"] == 2 and out["names"] == ["orders = shop-orders"] and out["merged"] == ["shop-orders -> orders"]
    assert db.session.get(Facet, keep.id).synonyms == ["shop-orders"]
    assert not any("same-timeless" in q for q in asked) and any("same-broken" in q for q in asked)
    assert podnames.run(seconds=-1)["left"] is True                                      # its time over: said


@pytest.mark.parametrize("written, names", [('["shop-orders", "", null, "ord"]', ["shop-orders", "ord"]), ("[not json", ["[not json"]), ("shop-orders", ["shop-orders"]), ("  ", []), (None, []),
                                            (["a", None], ["a"])])
def test_the_other_names_as_a_database_writes_them(written, names):
    from supagent.knowledge.aliases import _names

    assert _names(written) == names


def test_an_inventory_read_and_its_names_made_one(clean, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import aliases
    from supagent.models import Facet, Link

    for name in ("same-cmdb", "same-broken"):
        table(clean, name, {"docs": 3}, [("name", []), ("aliases", [])])
    sqlbox.install(monkeypatch, {"same-cmdb": (("name", "aliases"), [("orders", '["shop-orders"]'), ("billing", "billing"), ("alone", None), ("stock", "warehouse")])}, refuse=["same-broken"])
    orders, shop, billing = values("orders", "shop-orders", "billing")
    # an interaction of the name that goes: moved; one the kept name has already: not drawn twice
    db.session.add_all([Link(a_ref=f"facet:{a.id}", b_ref=f"facet:{b.id}", kind=k, status="approved", source="data") for a, b, k in
                        ((shop, billing, "calls"), (orders, billing, "calls"), (billing, shop, "reads"), (shop, orders, "feeds"))])
    db.session.commit()
    kept, moved_to = orders.id, billing.id
    out = aliases.run()
    assert out["not_read"] == ["same-broken"] and out["tables"] == 1 and out["merged"] == ["shop-orders -> orders"]
    assert db.session.get(Facet, kept).synonyms == ["shop-orders"]
    assert sorted((x.a_ref, x.b_ref, x.kind) for x in db.session.query(Link)) == sorted([(f"facet:{kept}", f"facet:{moved_to}", "calls"), (f"facet:{moved_to}", f"facet:{kept}", "reads")])
    assert aliases.run(seconds=-1)["left"] is True
    assert aliases.groups({"database": 10 ** 9, "table": "x", "name": "name", "aliases": "aliases"}) == []          # its database is gone


def test_the_same_events_in_two_tables_run_whole(clean, monkeypatch):
    """The application's lines shipped by its SDK and again from its stdout: found both ways, kept with both tables, and taken back
    when they are no longer the same; tables whose pods never meet are not asked about."""
    from superset.extensions import db

    from supagent.knowledge import duplicates as D
    from supagent.models import KObject

    lines = [(DAY + dt.timedelta(minutes=7 * i), f"order {93180 + i} placed in {383 + i} ms", f"checkout-{i % 2}") for i in range(24)]
    pods = ("resource.k8s.pod.name", ["checkout-0", "checkout-1"])
    a = table(clean, "same-otel", {"kind": OTEL, "time_field": "@timestamp", "time_range": RANGE}, [pods, ("resource.service.name", ["shop-checkout"])])
    b = table(clean, "same-fluent", {"kind": FLUENT, "time_field": "@timestamp", "time_range": RANGE},
              [("kubernetes.pod_name", ["checkout-0", "checkout-1"]), ("kubernetes.labels.app", ["checkout"])])
    table(clean, "same-elsewhere", {"kind": FLUENT, "time_field": "@timestamp", "time_range": RANGE}, [("kubernetes.pod_name", ["payroll-0"])])
    table(clean, "same-plain", {"kind": {"kind": "logs", "message": "log"}, "time_field": "@timestamp", "time_range": RANGE})
    tables = {"same-otel": (("@timestamp", "body", "resource.k8s.pod.name", "resource.service.name"), [(*x, "shop-checkout") for x in lines]),
              "same-fluent": (("@timestamp", "log", "kubernetes.pod_name", "kubernetes.labels.app"), [(*x, "checkout") for x in lines])}
    asked = sqlbox.install(monkeypatch, tables, refuse=["same-plain"])
    out = D.run()
    assert out["same"] == 2 and out["tables"] == 4
    said = lambda ix: (db.session.get(KObject, ix).stats or {}).get("same_events")  # noqa: E731
    first, second = said(a.id), said(b.id)
    assert any('its lines of "resource.service.name" = shop-checkout are also in "same-fluent" ("kubernetes.labels.app" = checkout there): 8 of 8 found there (the same pod, within' in x for x in first)
    assert any('its lines of "kubernetes.labels.app" = checkout are also in "same-otel"' in x for x in second)
    assert not any("same-elsewhere" in q and "same-otel" in q for q in asked)
    tables["same-fluent"] = (tables["same-fluent"][0], [(t, "another text altogether " * 3, p, s) for t, _x, p, s in tables["same-fluent"][1]])
    sqlbox.install(monkeypatch, tables, refuse=["same-plain"])
    assert D.run()["same"] == 0 and said(a.id) is None and said(b.id) is None
    assert D.run(seconds=-1)["left"] is True
    sqlbox.install(monkeypatch, {**tables, "same-otel": (tables["same-otel"][0], tables["same-otel"][1][:3])}, refuse=["same-plain"])
    assert D.run()["same"] == 0                                                          # three lines say nothing


def test_a_table_without_pods_or_hosts_has_no_identity():
    import types

    from supagent.knowledge import duplicates as D

    assert D._identity_values(types.SimpleNamespace(stats={"kind": {"kind": "logs"}})) == (None, set())
    assert D._services(None, None) == [None]
