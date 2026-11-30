"""(0.12.0) Group decisions in To review: an admin approves or rejects a whole sorted group (one key, one verdict) in
one click, after a preview of what it will change; approving links approves their waiting end values too, rejecting
them leaves those waiting; an item decided before is never touched. Every decision deletes the item's triage row.
Used first: the groups the agent's answers relied on (the map pieces given, the data read) come first."""
from __future__ import annotations

import pytest

from test_triage_0120 import (FakeLLM, _facets, _link, _map_state, _rows, _structure, _wipe_world,  # noqa: F401
                              groups, parked, world)

KEY = "data|objd|FA|FB|kd"


@pytest.fixture()
def ends(parked):  # noqa: F811
    """A saved overview; 4 waiting data links of one pattern into tri-hub: 3 from waiting values (tri-w0..2), one from
    an approved value (tri-a0); none in a project (the LLM sorts them)."""
    from superset.extensions import db

    from supagent.knowledge import overview

    _wipe_world()
    specs = [("application", "tri-shop", "approved"), ("component", "tri-cart", "approved"),
             ("application", "tri-ledger", "approved"), ("component", "tri-books", "approved"),
             ("component", "tri-new", "approved"), ("application", "tri-lone", "approved"),
             ("component", "tri-hub", "approved"), ("component", "tri-a0", "approved")]
    specs += [("component", f"tri-w{i}", "proposed") for i in range(3)]
    f = _facets(*specs)
    links = [_link(f, n, "tri-hub", "kd", source="data", pattern=KEY,
                   evidence=f"objd: FA {n} with FB hub in 3 documents")
             for n in ("tri-w0", "tri-w1", "tri-w2", "tri-a0")]
    db.session.commit()
    overview.save(_structure(f, apart=False, linked=False), "admin")
    yield {"f": {k: v.id for k, v in f.items()}, "links": [x.id for x in links]}
    _wipe_world()


def _state(ids, model):
    from superset.extensions import db

    db.session.expire_all()
    return {i: (db.session.get(model, i).status, db.session.get(model, i).reviewed_by) for i in ids}


def test_approve_group_approves_links_and_their_waiting_ends(ends):
    from supagent.knowledge import triage
    from supagent.models import Facet, Link

    triage.sort(llm=FakeLLM())
    waiting = [ends["f"][f"tri-w{i}"] for i in range(3)]
    assert {g["key"]: g["count"] for g in triage.piles()["piles"]["fits"]}[KEY] == 4
    before, rows = _map_state(), set(_rows())
    said = triage.preview(KEY, "fits", True)                         # "approves 4 links and 3 values"
    assert said == {"links": 4, "values": 3, "tags": 0}
    assert _map_state() == before and set(_rows()) == rows           # a preview changes nothing
    assert triage.preview(KEY, "contradicts", True) == {"links": 0, "values": 0, "tags": 0}
    assert triage.decide(KEY, "fits", True, "admin") == said
    assert set(_state(ends["links"], Link).values()) == {("approved", "admin")}
    assert set(_state(waiting, Facet).values()) == {("approved", "admin")}
    a0 = ends["f"]["tri-a0"]
    assert _state([a0], Facet)[a0] == ("approved", None)             # approved before: as it was
    left = _rows()
    assert not {f"link:{i}" for i in ends["links"]} & set(left)      # their rows deleted
    assert not {f"facet:{i}" for i in waiting} & set(left)           # the ends' rows too (their own value group)
    assert KEY not in {g["key"] for g in triage.piles()["piles"]["fits"]}
    assert triage.preview(KEY, "fits", True) == {"links": 0, "values": 0, "tags": 0}


def test_reject_group_rejects_links_only(ends):
    from supagent.knowledge import triage
    from supagent.models import Facet, Link

    triage.sort(llm=FakeLLM())
    waiting = [ends["f"][f"tri-w{i}"] for i in range(3)]
    said = {"links": 4, "values": 0, "tags": 0, "links_removed": 0, "tags_removed": 0}
    assert triage.preview(KEY, "fits", False) == said
    assert triage.decide(KEY, "fits", False, "admin") == said
    assert set(_state(ends["links"], Link).values()) == {("rejected", "admin")}
    assert set(_state(waiting, Facet).values()) == {("proposed", None)}     # the ends stay waiting
    left = _rows()
    assert not {f"link:{i}" for i in ends["links"]} & set(left)
    assert {f"facet:{i}" for i in waiting} <= set(left)


def test_approve_group_changes_only_what_its_preview_counts(ends, monkeypatch):
    """An end value with another proposed part_of link (in another pile) and a confident tag (categories.review_all
    off): approving the group approves the value alone; that link and that tag still wait."""
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import triage
    from supagent.knowledge.facets import PART_OF
    from supagent.models import Facet, Link, Tag, Triage

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: False if key == "categories.review_all" else real(key))
    w0 = ends["f"]["tri-w0"]
    part = Link(a_ref=f"facet:{w0}", b_ref=f"facet:{ends['f']['tri-shop']}", kind=PART_OF, status="proposed",
                source="llm")
    tag = Tag(ref="entry:987656", facet_id=w0, status="proposed", source="llm", confidence=0.95)
    db.session.add_all([part, tag])
    db.session.commit()
    triage.sort(llm=FakeLLM())
    db.session.query(Triage).filter(Triage.item_ref == f"link:{part.id}").update({"verdict": "contradicts"})
    db.session.commit()
    said = triage.preview(KEY, "fits", True)
    assert said == {"links": 4, "values": 3, "tags": 0}
    assert triage.decide(KEY, "fits", True, "admin") == said
    assert _state([w0], Facet)[w0] == ("approved", "admin")
    assert _state([part.id], Link)[part.id] == ("proposed", None)
    assert _state([tag.id], Tag)[tag.id] == ("proposed", None)
    assert _rows()[f"link:{part.id}"].verdict == "contradicts"        # still in its own pile


def test_rejecting_values_deletes_the_rows_of_what_goes_with_them(ends):
    """A group of waiting values rejected: their links go with them (drop_with_value), and so do those links' rows."""
    from supagent.knowledge import triage
    from supagent.models import Facet

    triage.sort(llm=FakeLLM())
    waiting = [ends["f"][f"tri-w{i}"] for i in range(3)]
    key = _rows()[f"facet:{waiting[0]}"].group_key
    assert {f"link:{i}" for i in ends["links"]} <= set(_rows())
    said = {"links": 0, "values": 3, "tags": 0, "links_removed": 3, "tags_removed": 0}    # the w→hub links go
    assert triage.preview(key, "fits", False) == said
    assert triage.decide(key, "fits", False, "admin") == said
    assert set(_state(waiting, Facet).values()) == {("rejected", "admin")}
    left = set(_rows())
    assert not {f"facet:{i}" for i in waiting} & left
    assert not {f"link:{i}" for i in ends["links"][:3]} & left        # dropped with their values: rows gone
    assert f"link:{ends['links'][3]}" in left                          # tri-a0 → tri-hub stays, waiting


def test_rejecting_values_counts_what_goes_with_them(ends):
    """(0.12.0) A group of waiting values rejected: the preview counts the links and tags drop_with_value removes with
    them (not rejected ones, approved ones included, each once), and the decision removes as many."""
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.knowledge.facets import PART_OF
    from supagent.models import Link, Tag

    w0, w1 = ends["f"]["tri-w0"], ends["f"]["tri-w1"]
    approved = Link(a_ref=f"facet:{w0}", b_ref=f"facet:{ends['f']['tri-shop']}", kind=PART_OF, status="approved",
                    source="admin")
    between = Link(a_ref=f"facet:{w0}", b_ref=f"facet:{w1}", kind="calls", status="approved", source="admin")
    refused = Link(a_ref=f"facet:{w1}", b_ref=f"facet:{ends['f']['tri-cart']}", kind="calls", status="rejected",
                   source="llm")
    db.session.add_all([approved, between, refused,
                        Tag(ref="entry:987657", facet_id=w0, status="approved", source="admin"),
                        Tag(ref="entry:987658", facet_id=w1, status="rejected", source="llm")])
    db.session.commit()
    gone, kept = (approved.id, between.id), refused.id
    triage.sort(llm=FakeLLM())
    key = _rows()[f"facet:{w0}"].group_key
    said = triage.preview(key, "fits", False)
    assert said == {"links": 0, "values": 3, "tags": 0, "links_removed": 5, "tags_removed": 1}
    assert triage.preview(key, "fits", True) == {"links": 0, "values": 3, "tags": 0}      # approving removes nothing
    assert triage.decide(key, "fits", False, "admin") == said
    db.session.expire_all()
    assert db.session.query(Link).filter(Link.id.in_(gone)).count() == 0
    assert db.session.get(Link, kept).status == "rejected"                                # a refusal stays
    assert db.session.query(Tag).filter(Tag.facet_id.in_([w0, w1])).count() == 1          # the rejected tag


def test_decide_never_touches_an_item_decided_before(groups):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Link

    triage.sort(llm=FakeLLM())
    key = "data|objg1|FA|FB|kg1"
    ids = sorted(int(ref.split(":")[1]) for ref, r in _rows().items() if r.group_key == key)
    one = db.session.get(Link, ids[0])                   # decided by another path: its row is still there
    one.status, one.reviewed_by = "rejected", "bob"
    db.session.commit()
    assert f"link:{ids[0]}" in _rows()
    assert triage.preview(key, "fits", True) == {"links": 9, "values": 0, "tags": 0}
    assert triage.decide(key, "fits", True, "admin") == {"links": 9, "values": 0, "tags": 0}
    got = _state(ids, Link)
    assert got[ids[0]] == ("rejected", "bob")
    assert {got[i] for i in ids[1:]} == {("approved", "admin")}
    assert {g["key"] for g in triage.piles()["piles"]["fits"]} == {"data|objg2|FA|FB|kg2", "data|objg3|FA|FB|kg3"}


def test_deciding_a_card_deletes_its_row(world):  # noqa: F811
    """R2: a link, a value and a tag decided by their own cards: their rows go at once (not at the next sort)."""
    from conftest import login
    from flask import current_app

    from supagent.knowledge import triage

    triage.sort(llm=FakeLLM())
    rows = set(_rows())
    link, value, tag = f"link:{world['links']['none']}", f"facet:{world['f']['tri-new']}", f"tag:{world['tag']}"
    assert {link, value, tag} <= rows
    c = current_app.test_client()
    login(c, "admin")
    assert c.post(f"/supagent/admin/api/links/{world['links']['none']}", json={"status": "rejected"}).status_code == 200
    assert c.post(f"/supagent/admin/api/tags/{world['tag']}", json={"status": "approved"}).status_code == 200
    assert c.post(f"/supagent/admin/api/facets/{world['f']['tri-new']}", json={"status": "approved"}).status_code == 200
    left = set(_rows())
    assert not {link, value, tag} & left and len(left) == len(rows) - 3


def _clear(app_ctx=None):
    from superset.extensions import db

    from supagent.models import ItemUse, KObject, Source

    db.session.rollback()
    db.session.query(ItemUse).filter(ItemUse.message_id >= 987600, ItemUse.message_id < 987700).delete(
        synchronize_session=False)
    src = [i for (i,) in db.session.query(Source.id).filter(Source.database_id == 987001)]
    if src:
        db.session.query(KObject).filter(KObject.source_id.in_(src)).delete(synchronize_session=False)
        db.session.query(Source).filter(Source.id.in_(src)).delete(synchronize_session=False)
    db.session.commit()


def test_map_refs_are_recorded_as_given(ctx):
    from superset.extensions import db

    from supagent.knowledge import ranking
    from supagent.models import ItemUse

    _clear()
    try:
        assert ranking.RANKED == ("recipe:", "entry:", "memory:", "doc:", "context:")
        assert ranking.MAP_GIVEN == "map:"
        ranking.record(987601, None, {"map:12", "map:13#2", "map:category:application", "map:x", "entry:5",
                                      "note:4"}, [])
        got = {(u.ref, u.how) for u in db.session.query(ItemUse).filter(ItemUse.message_id == 987601)}
        assert got == {("map:12", "given"), ("map:13", "given"), ("entry:5", "given")}
        assert ranking.usefulness(["map:12"])["map:12"]["given"] == 1
    finally:
        _clear()


def test_piles_used_first(groups):  # noqa: F811
    """Three groups of 10 (no use) and a group of 2 whose end tri-new the answers were given (5 answers); objg3's
    data read by 2 answers: tri-new's group first, then objg3's, then the others by count."""
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import ItemUse, KObject, Source

    _clear()
    try:
        for i in range(2):
            _link(groups, "tri-new", f"tri-u{i}", "kg4", source="data", pattern="data|objg4|FA|FB|kg4")
        src = Source(database_id=987001, database_name="tri-db", backend="osagg")
        db.session.add(src)
        db.session.flush()
        db.session.add(KObject(source_id=src.id, kind="index", parent="", name="objg3"))
        for m in range(5):
            db.session.add(ItemUse(ref=f"map:{groups['tri-new'].id}", how="given", message_id=987610 + m))
        for m in range(2):
            db.session.add(ItemUse(ref="data:987001:objg3", how="used", message_id=987620 + m))
        db.session.add(ItemUse(ref="data:987001:objg2", how="given", message_id=987630))   # given: not "used"
        db.session.commit()
        triage.sort(llm=FakeLLM())
        pile = triage.piles()["piles"]["fits"]
        assert [(g["key"], g["use"], g["count"]) for g in pile] == [
            ("data|objg4|FA|FB|kg4", 5, 2), ("data|objg3|FA|FB|kg3", 2, 10),
            ("data|objg1|FA|FB|kg1", 0, 10), ("data|objg2|FA|FB|kg2", 0, 10)]
        assert [g["key"] for g in triage.piles(limit_groups=1)["piles"]["fits"]] == ["data|objg4|FA|FB|kg4"]
    finally:
        _clear()


def test_decide_endpoint(groups):  # noqa: F811
    """An admin: the piles with has_overview; a preview changes nothing; the decision; a wrong body is refused."""
    from conftest import login
    from flask import current_app

    from supagent.knowledge import triage
    from supagent.models import Link

    triage.sort(llm=FakeLLM())
    key = "data|objg1|FA|FB|kg1"
    ids = sorted(int(ref.split(":")[1]) for ref, r in _rows().items() if r.group_key == key)
    before = _map_state()
    body = {"group": key, "verdict": "fits", "approve": True}
    c = current_app.test_client()
    login(c, "admin")
    r = c.get("/supagent/admin/api/triage")
    got = r.get_json()
    assert r.status_code == 200 and got["has_overview"] is True and got["stale"] is False
    assert {g["key"] for g in got["piles"]["fits"]} == {key, "data|objg2|FA|FB|kg2", "data|objg3|FA|FB|kg3"}
    assert c.post("/supagent/admin/api/triage/decide", json={**body, "verdict": "maybe"}).status_code == 400
    assert c.post("/supagent/admin/api/triage/decide", json={**body, "group": ""}).status_code == 400
    assert c.post("/supagent/admin/api/triage/decide", json={**body, "approve": "yes"}).status_code == 400
    assert c.post("/supagent/admin/api/triage/decide", json={**body, "preview": "false"}).status_code == 400
    assert c.post("/supagent/admin/api/triage/decide", json={**body, "preview": "true"}).status_code == 400
    assert _map_state() == before
    r = c.post("/supagent/admin/api/triage/decide", json={**body, "preview": True})
    assert r.status_code == 200 and r.get_json() == {"preview": True, "links": 10, "values": 0, "tags": 0}
    assert _map_state() == before
    r = c.post("/supagent/admin/api/triage/decide", json=body)
    assert r.status_code == 200 and r.get_json() == {"preview": False, "links": 10, "values": 0, "tags": 0}
    assert set(_state(ids, Link).values()) == {("approved", "admin")}


def test_decide_admins_only(app, monkeypatch):
    """Each request in its own context (its own g): alice, and a non-admin past the permission, are refused the
    piles and the decision (a preview too); nothing is decided."""
    from conftest import login

    from supagent import views
    from supagent.knowledge import triage

    asked = []
    for name in ("piles", "preview", "decide"):
        monkeypatch.setattr(triage, name, lambda *a, _n=name, **k: asked.append(_n) or {})
    body = {"group": "data|objg1|FA|FB|kg1", "verdict": "fits", "approve": True}
    alice = app.test_client()
    login(alice, "alice")
    assert alice.get("/supagent/admin/api/triage").status_code == 403
    assert alice.post("/supagent/admin/api/triage/decide", json=body).status_code == 403
    assert alice.post("/supagent/admin/api/triage/decide", json={**body, "preview": True}).status_code == 403
    c = app.test_client()
    login(c, "admin")
    monkeypatch.setattr(views, "_is_admin", lambda: False)
    assert c.get("/supagent/admin/api/triage").status_code == 403
    assert c.post("/supagent/admin/api/triage/decide", json=body).status_code == 403
    assert asked == []
