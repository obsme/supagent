"""(0.12.0) One code path for deciding a value, a link and a tag: the endpoints and the functions the group decisions
of To review reuse give the same rows and fields."""
from __future__ import annotations

import pytest


@pytest.fixture()
def decide_world(ctx):
    """A proposed value with a proposed part_of link to an approved value, a confident and an unsure proposed tag,
    a proposed link between two values and a proposed tag on an item."""
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    def wipe():
        db.session.rollback()
        ids = [f.id for f in db.session.query(Facet).filter(Facet.value.like("decide-%"))]
        refs = [f"facet:{i}" for i in ids]
        db.session.query(Link).filter(Link.a_ref.in_(refs) | Link.b_ref.in_(refs)).delete(synchronize_session=False)
        db.session.query(Tag).filter(Tag.facet_id.in_(ids or [-1])).delete(synchronize_session=False)
        db.session.query(Facet).filter(Facet.id.in_(ids or [-1])).delete(synchronize_session=False)
        db.session.commit()

    wipe()
    top = Facet(facet="application", value="decide-top", status="approved", source="admin")
    new = Facet(facet="component", value="decide-new", status="proposed", source="llm")
    other = Facet(facet="component", value="decide-other", status="proposed", source="llm")
    db.session.add_all([top, new, other])
    db.session.flush()
    part = Link(a_ref=f"facet:{new.id}", b_ref=f"facet:{top.id}", kind="part_of", status="proposed", source="llm")
    calls = Link(a_ref=f"facet:{new.id}", b_ref=f"facet:{other.id}", kind="calls", status="proposed", source="llm")
    sure = Tag(ref="entry:990001", facet_id=new.id, confidence=0.95, source="llm", status="proposed")
    unsure = Tag(ref="entry:990002", facet_id=new.id, confidence=0.3, source="llm", status="proposed")
    db.session.add_all([part, calls, sure, unsure])
    db.session.commit()
    yield {"top": top.id, "new": new.id, "part": part.id, "calls": calls.id, "sure": sure.id, "unsure": unsure.id}
    wipe()


@pytest.fixture()
def client(ctx):
    from conftest import login
    from flask import current_app

    c = current_app.test_client()
    login(c, "admin")
    return c


@pytest.fixture()
def confident_used(monkeypatch):
    from supagent import settings

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: False if key == "categories.review_all" else real(key))


def _state(w):
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    db.session.expire_all()
    f = db.session.get(Facet, w["new"])
    return {"value": (f.status, f.reviewed_by, f.reviewed_at is not None),
            "part": (lambda x: (x.status, x.reviewed_by))(db.session.get(Link, w["part"])),
            "calls": (lambda x: (x.status, x.reviewed_by))(db.session.get(Link, w["calls"])),
            "sure": (lambda x: (x.status, x.reviewed_by))(db.session.get(Tag, w["sure"])),
            "unsure": (lambda x: (x.status, x.reviewed_by))(db.session.get(Tag, w["unsure"]))}


# --- the endpoints: today's behaviour --------------------------------------------------------------------- #
def test_endpoint_approving_a_value_approves_its_parts(decide_world, client):
    r = client.post(f"/supagent/admin/api/facets/{decide_world['new']}", json={"status": "approved"})
    assert r.status_code == 200 and r.get_json()["status"] == "approved"
    s = _state(decide_world)
    assert s["value"] == ("approved", "admin", True)
    assert s["part"] == ("approved", "admin")                 # what it was proposed to be part of comes with it
    assert s["sure"][0] == "proposed" and s["unsure"][0] == "proposed"   # categories.review_all is on


def test_endpoint_approving_a_value_uses_its_confident_tags(decide_world, client, confident_used):
    client.post(f"/supagent/admin/api/facets/{decide_world['new']}", json={"status": "approved"})
    s = _state(decide_world)
    assert s["sure"][0] == "approved" and s["unsure"][0] == "proposed"


def test_endpoint_rejecting_a_value_drops_its_links_and_tags(decide_world, client):
    from superset.extensions import db

    from supagent.models import Link, Tag

    r = client.post(f"/supagent/admin/api/facets/{decide_world['new']}", json={"status": "rejected"})
    assert r.status_code == 200 and r.get_json()["status"] == "rejected"
    db.session.expire_all()
    assert _state_value(decide_world) == ("rejected", "admin", True)
    assert db.session.get(Link, decide_world["part"]) is None or db.session.get(Link, decide_world["part"]).status == "rejected"
    assert db.session.get(Tag, decide_world["sure"]) is None or db.session.get(Tag, decide_world["sure"]).status == "rejected"


def _state_value(w):
    from superset.extensions import db

    from supagent.models import Facet

    db.session.expire_all()
    f = db.session.get(Facet, w["new"])
    return (f.status, f.reviewed_by, f.reviewed_at is not None)


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_endpoint_deciding_a_link(decide_world, client, status):
    r = client.post(f"/supagent/admin/api/links/{decide_world['calls']}", json={"status": status})
    assert r.status_code == 200 and r.get_json()["status"] == status
    assert _state(decide_world)["calls"] == (status, "admin")


@pytest.mark.parametrize("status", ["approved", "rejected"])
def test_endpoint_deciding_a_tag(decide_world, client, status):
    r = client.post(f"/supagent/admin/api/tags/{decide_world['unsure']}", json={"status": status})
    assert r.status_code == 200 and r.get_json()["status"] == status
    assert _state(decide_world)["unsure"] == (status, "admin")


# --- the functions ----------------------------------------------------------------------------------------- #
def _load(w):
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    return (db.session.get(Facet, w["new"]), db.session.get(Link, w["calls"]), db.session.get(Tag, w["unsure"]))


def test_approve_value_is_the_endpoint_result(decide_world):
    from supagent.knowledge.facets import after_decisions, approve_value

    f, _, _ = _load(decide_world)
    approve_value(f, "admin")
    after_decisions()
    s = _state(decide_world)
    assert s["value"] == ("approved", "admin", True) and s["part"] == ("approved", "admin")
    assert s["sure"][0] == "proposed"


def test_approve_value_uses_confident_tags(decide_world, confident_used):
    from supagent.knowledge.facets import after_decisions, approve_value

    f, _, _ = _load(decide_world)
    approve_value(f, "admin")
    after_decisions()
    s = _state(decide_world)
    assert s["sure"][0] == "approved" and s["unsure"][0] == "proposed"


def test_reject_value_is_the_endpoint_result(decide_world):
    from superset.extensions import db

    from supagent.knowledge.facets import after_decisions, reject_value
    from supagent.models import Link, Tag

    f, _, _ = _load(decide_world)
    reject_value(f, "admin")
    after_decisions()
    assert _state_value(decide_world) == ("rejected", "admin", True)
    part, sure = db.session.get(Link, decide_world["part"]), db.session.get(Tag, decide_world["sure"])
    assert part is None or part.status == "rejected"
    assert sure is None or sure.status == "rejected"


@pytest.mark.parametrize("approve,status", [(True, "approved"), (False, "rejected")])
def test_decide_link_and_tag(decide_world, approve, status):
    from supagent.knowledge.facets import after_decisions, decide_link, decide_tag

    _, x, t = _load(decide_world)
    decide_link(x, approve, "admin")
    decide_tag(t, approve, "admin")
    after_decisions()
    s = _state(decide_world)
    assert s["calls"] == (status, "admin") and s["unsure"] == (status, "admin")


def test_after_decisions_touches_the_knowledge(decide_world):
    from supagent.knowledge import freshness
    from supagent.knowledge.facets import after_decisions

    before = freshness.stamp()
    import time

    time.sleep(0.01)
    after_decisions()
    freshness._SEEN.update(at=0.0)
    assert freshness.stamp() != before
