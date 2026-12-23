"""What the learning proposes on the map, whole: the person's nesting of categories says what a learned value is, a name said once is
another writing of a known one, the devices of a rack are no servers, what no document says any more is proposed for removal."""
from __future__ import annotations

import datetime as dt

import pytest


@pytest.fixture()
def map_(ctx, monkeypatch):
    """value(category, name, ...) and link(a, kind, b) on an empty map, the categories of a team; nothing left at the end."""
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import facets, proposals as P, understand as U
    from supagent.models import Facet, Link, Meta, Tag

    custom = ["platform", "module", "server", "team", "domain", "power supply"]
    about = {"platform": "A platform service: an application of the shop", "module": "A component of a platform service"}
    before = {k: settings.get(k) for k in ("categories.custom", "categories.about")}
    settings.set_value("categories.custom", custom)
    settings.set_value("categories.about", about)
    monkeypatch.setattr(facets, "inside", lambda: {"module": "platform"})
    monkeypatch.setattr(P, "_USES", {})

    def clear():
        db.session.rollback()
        for model in (Tag, Link, Facet):
            db.session.query(model).delete()
        db.session.query(Meta).filter(Meta.key.in_((P.STATE_KEY, U.TEXTS_KEY))).delete(synchronize_session=False)
        db.session.commit()

    class Map:
        graph = {"relations": [], "aliases": [], "data_links": [], "denied": []}

        @staticmethod
        def value(category, name, status="proposed", source="docs", **kw):
            f = Facet(facet=category, value=name, status=status, source=source, **kw)
            db.session.add(f)
            db.session.flush()
            return f

        @staticmethod
        def link(a, kind, b, status="proposed", source="docs", **kw):
            x = Link(a_ref=a if isinstance(a, str) else f"facet:{a.id}", b_ref=b if isinstance(b, str) else f"facet:{b.id}", kind=kind, status=status, source=source, **kw)
            db.session.add(x)
            db.session.commit()
            return x

        @staticmethod
        def said(*rels):
            keys = ("from", "kind", "to", "obj_kind")
            Map.graph["relations"] = [{"sources": ["config"], "where": "Page", "unit_ids": {1, 2}, **dict(zip(keys, r)), "quote": (r[4] if len(r) > 4 else f"{r[0]} {r[1]} {r[2]}")} for r in rels]

        @staticmethod
        def drawn():
            names = {f"facet:{f.id}": f.value for f in db.session.query(Facet)}
            return {(names.get(x.a_ref, x.a_ref), x.kind, names.get(x.b_ref, x.b_ref)) for x in db.session.query(Link).filter(Link.status == "proposed")}

        @staticmethod
        def filed():
            return {f.value: f.facet for f in db.session.query(Facet)}

    clear()
    Map.graph = {"relations": [], "aliases": [], "data_links": [], "denied": []}
    monkeypatch.setattr(U, "export", lambda *a, **k: Map.graph)
    yield Map
    clear()
    for k, v in before.items():
        settings.set_value(k, v)


def test_a_learned_part_goes_where_the_person_nests_such_parts(map_):
    """A module of an approved platform: a module; the platform of learned modules: a platform; what a person filed never moves."""
    from supagent.knowledge import proposals as P

    shop = map_.value("platform", "zqshop", "approved")
    cart, own, twin = map_.value("application", "zqcart"), map_.value("application", "zqown", reviewed_by=1), map_.value("application", "zqtwin")
    map_.value("module", "zqtwin", "approved")
    for x in (cart, own, twin):
        map_.link(x, "part_of", shop)
    map_.link("object:3", "part_of", shop)                                                      # a table is no part of this kind
    assert P._refile_inside() == 1 and cart.facet == "module" and own.facet == "application" and twin.facet == "application"

    pay, a, b = map_.value("application", "zqpay"), map_.value("module", "zqpay-a"), map_.value("module", "zqpay-b")
    known, c = map_.value("platform", "zqknown", "approved"), map_.value("module", "zqk-a")
    for x, whole in ((a, pay), (b, pay), (c, known)):
        map_.link(x, "part_of", whole)
    map_.link("object:3", "part_of", pay)
    assert P._refile_wholes() == 1 and pay.facet == "platform"


def test_a_learned_system_of_learned_parts(map_, monkeypatch):
    from supagent.knowledge import facets, proposals as P

    whole = map_.value("application", "zqsys")
    parts = [map_.value("component", f"zqsys-{x}") for x in "ab"] + [map_.value("component", "zqsys-kept", "approved")]
    batch = map_.value("job", "zqsys-batch")
    lone, only = map_.value("application", "zqlone"), map_.value("component", "zqlone-a")
    for x in parts + [batch]:
        map_.link(x, "part_of", whole)
    map_.link(only, "part_of", lone)
    P._SHAPED.add("zqsys-batch")
    assert P._system_pair() == ("platform", "module") and P._refile_structure() == 4
    assert whole.facet == "platform" and {x.facet for x in (*parts[:2], batch)} == {"module"} and parts[2].facet == "component" and lone.facet == "application" and not P._SHAPED
    monkeypatch.setattr(facets, "inside", lambda: {})
    assert P._refile_structure() == P._refile_inside() == P._refile_wholes() == 0


def test_the_whole_reading_files_and_links(map_):
    """One reading of a small platform: its power, its owners, its parts; each value where the person files such things."""
    from superset.extensions import db

    from supagent.knowledge.proposals import propose
    from supagent.models import Facet

    approved = lambda c, n: map_.value(c, n, "approved", "admin")  # noqa: E731
    shop = approved("platform", "zqshop")
    approved("domain", "zqpayments")
    approved("server", "zqpay")
    twin = approved("application", "zq-ledger-service")
    map_.said(("zqcart", "part_of", "zqshop", "part"), ("zqcheckout", "part_of", "zqshop", "part"), ("zqcart", "calls", "zqcheckout", "part"), ("zqcart", "calls", "zqpayments", "part"),
              ("zqpdu-1", "powered_by", "zqups-1", "power"), ("srv-zq1", "powered_by", "zqpdu-1", "power"), ("srv-zq1", "owned_by", "zq-core team", "team"), ("srv-zq1", "connects_to", "zqsw-1 port 4", "port"),
              ("zqcart", "runs_on", "srv-zq1", "host"), ("zqrates", "is_a", "database", "kind"), ("zqcart", "reads_from", "zqrates", "part"))
    out = propose()
    drawn, filed = map_.drawn(), map_.filed()
    assert {("zqcart", "part_of", "zqshop"), ("zqcheckout", "part_of", "zqshop"), ("zqcart", "calls", "zqcheckout"), ("zqcart", "runs_on", "srv-zq1"), ("zqcart", "reads_from", "zqrates")} <= drawn
    assert not any(b == "zqpayments" for _a, _k, b in drawn) and filed["zqcart"] == filed["zqcheckout"] == "module" and filed["srv-zq1"] == "server"      # a domain takes no call
    assert out["links"] == len(drawn) and shop.facet == "platform"
    # the same reading again: nothing new, all confirmed
    again = propose()
    assert again["links"] == again["values"] == again["withdrawn"] == 0 and again["confirmed"] >= out["links"]
    # a name one page says once, another writing of an approved one: no new value
    map_.graph["relations"] = [{"from": "zqcart", "kind": "calls", "to": "zq ledger service", "obj_kind": "part", "sources": ["wiki"], "where": "Page", "unit_ids": {1}, "quote": "zqcart calls the zq ledger service"},
                               {"from": "zqcart", "kind": "calls", "to": "zqghost", "obj_kind": "part", "sources": ["wiki"], "where": "Page", "unit_ids": {1}, "quote": "zqcart calls zqghost"}]
    propose()
    assert "zqghost" not in map_.filed() and db.session.query(Facet).filter(Facet.value.ilike("%ledger%")).all() == [twin]


def test_what_no_document_says_any_more(map_, monkeypatch):
    """Its removal is proposed; not when its words are still in a document, nor when the documents cannot be read."""
    from superset.extensions import db

    from supagent.knowledge import proposals as P, understand as U
    from supagent.models import Doc, Link, Meta

    a, b, c, d = (map_.value("platform", f"zq{x}", "approved", "admin") for x in ("one", "two", "three", "four"))
    gone = map_.link(a, "calls", b, "approved", evidence="zqone always calls zqtwo for each order (Page; wiki)")
    still = map_.link(a, "calls", c, "approved", evidence="zqone also calls zqthree for the stock (Page (old); wiki)")
    seen = map_.link(a, "calls", d, "approved", evidence="zqone calls zqfour every night (Page; wiki)", seen_at=dt.datetime.utcnow())
    theirs = map_.link(b, "calls", c, "proposed", explained_by="admin")
    odd = map_.link("facet:x", "calls", c, "proposed")
    waits = map_.link(b, "calls", d, "proposed")
    doc = Doc(kind="url", title="Zq", enabled=True, status="ok", content="Since May ZQONE also calls\nzqthree for the stock, twice a day.")
    db.session.add_all([doc, Meta(key=U.TEXTS_KEY, value="2020-01-01T00:00:00")])
    db.session.commit()
    ids = {k: x.id for k, x in {"gone": gone, "still": still, "seen": seen, "theirs": theirs, "odd": odd, "waits": waits}.items()}
    try:
        assert P.still_written_all([gone.evidence, still.evidence, "two words", None]) == [False, True, False, False]
        monkeypatch.setattr(P, "STILL_WRITTEN_SECONDS", -1)
        assert P.still_written_all([gone.evidence]) == [True]                                    # not looked for in time: kept as written
        monkeypatch.setattr(P, "STILL_WRITTEN_SECONDS", 60)
        out = P.propose()
        row = {k: db.session.get(Link, i) for k, i in ids.items()}
        assert row["gone"].proposed_drop and not row["still"].proposed_drop and not row["seen"].proposed_drop and row["waits"] is None and row["theirs"] is not None and row["odd"] is not None
        assert out["removals"] == 1 and out["still written"] == 2 and out["withdrawn"] == 1
        real = db.session.query
        monkeypatch.setattr(db.session, "query", lambda *a: 1 / 0 if a and a[0] is Doc.content else real(*a))
        assert P.still_written_all([gone.evidence, "x"]) == [True, False]
    finally:
        monkeypatch.undo()
        db.session.delete(doc)
        db.session.commit()


def test_two_things_of_one_name(map_):
    """A namespace and a platform called the same: a part runs on the first and is part of the second; two spellings of one value."""
    from supagent.knowledge.proposals import propose

    space, plat = map_.value("server", "zqcore", "approved", "admin"), map_.value("platform", "zqcore", "approved", "admin")
    group = map_.value("server", "zqpool", "approved", "admin")
    learned = map_.value("server", "zqpool (group)", "proposed", "docs")
    map_.said(("zqx", "runs_on", "zqcore", "host"), ("zqx", "part_of", "zqcore", "part"), ("zqy", "runs_on", "zqpool (group)", "group"), ("zqy", "calls", "zqx", "part"), ("zqpool", "sends_to", "zqx", "part"))
    propose()
    from superset.extensions import db

    from supagent.models import Link

    at = {(x.kind, x.b_ref) for x in db.session.query(Link)}
    assert ("runs_on", f"facet:{space.id}") in at and ("part_of", f"facet:{plat.id}") in at and ("runs_on", f"facet:{group.id}") in at
    db.session.refresh(learned)
    assert (learned.suggested or {}).get("same_as") == group.id


def test_a_state_nobody_can_read_and_data_links(map_):
    from superset.extensions import db

    from supagent.knowledge.proposals import STATE_KEY, propose
    from supagent.models import Meta

    map_.value("platform", "zqshop", "approved", "admin")
    db.session.add(Meta(key=STATE_KEY, value="{cut"))
    db.session.commit()
    map_.graph["data_links"] = [{"part": "zqshop", "object_kind": "index", "object": "no-such-index", "sources": ["config"]}]
    out = propose()
    assert out["items"] == 0 and db.session.get(Meta, STATE_KEY).value == '{"facts": 1}'
    map_.said(("zqshop", "calls", "zqnew-1", "part"))
    assert propose(dry_run=True)["values"] == 1 and "zqnew-1" not in map_.filed()
