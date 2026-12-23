"""More of the knowledge store on a real PostgreSQL (see test_pgstore): the votes of the routes people confirmed and the router's
examples by meaning, the kinds asked for, a model whose dimensions changed, and every safety net of the store failing once."""
from __future__ import annotations

import os

import pytest

from test_decider import lab  # noqa: F401
from test_pgstore import SCHEMA, _fake_embed, store  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("SUPAGENT_TEST_PG"), reason="SUPAGENT_TEST_PG (a PostgreSQL with the extensions) is not set")
Q = "How many BILLING jobs failed on 23 September?"


@pytest.fixture()
def routed(store):  # noqa: F811
    """A route people confirmed, its question in the store."""
    from superset.extensions import db

    from supagent.knowledge import pgstore
    from supagent.models import Route

    subject = f"data:{store['main']}:batch-jobs"
    r = Route(question=Q, terms="billing job failed", chosen=[subject], used=[subject], signal="confirmed", moa="metrics", moa_followed=True, moa_by="llm")
    db.session.add(r)
    db.session.commit()
    pgstore.rebuild()
    yield subject
    db.session.delete(db.session.merge(r))
    db.session.commit()


def test_confirmed_questions_vote_and_give_examples(routed, store, monkeypatch):  # noqa: F811
    from supagent.knowledge import embeddings as E, pgstore

    votes = pgstore.neighbors(Q, None)
    assert votes == {routed: 1.0}, votes
    said = pgstore.route_examples(Q)
    assert all(x["similarity"] > 0.9 and x["route"] for x in said)
    monkeypatch.setattr(E, "embed", lambda texts: 1 / 0)                      # the model is down: by the words
    pgstore._QVEC.clear()
    assert pgstore.neighbors(Q, None) in ({routed: 1.0}, {}) and pgstore.route_examples(Q) == []


def test_searched_by_kind_and_by_user(store):  # noqa: F811
    from supagent.knowledge import pgstore
    from supagent.security import acting_as

    with acting_as("admin"):
        every = pgstore.search("jobs that failed", 10)
        kind = every[0]["kind"]
        only = pgstore.search("jobs that failed", 10, kinds=[kind])
        assert only and {h["kind"] for h in only} == {kind} and pgstore.search("", 5) == []
        assert pgstore.search("why did the BILLING jobs of the night fail so often, and what changed before", 10)
    assert pgstore.chats("jobs", None) == []


def test_another_model_of_other_dimensions_is_said_not_mixed(store, monkeypatch):  # noqa: F811
    from supagent.knowledge import embeddings as E, pgstore
    from supagent.security import acting_as

    monkeypatch.setattr(E, "embed", _fake_embed(32))
    pgstore._QVEC.clear()
    with acting_as("admin"):
        hits = pgstore.search("Seconds the CPUs spent in each mode", 3)
    assert hits and "meaning" not in hits[0]["via"]                           # the words still answer


def test_the_store_that_is_off_or_wrong(store, monkeypatch):  # noqa: F811
    from supagent.knowledge import pgstore

    store["conf"]["search.store_schema"] = "Bad-Name"
    pgstore.forget_state()
    with pytest.raises(pgstore.StoreError):
        pgstore.schema() if hasattr(pgstore, "schema") else pgstore._q("doc")
    store["conf"]["search.store_schema"] = SCHEMA
    store["conf"]["search.store"] = "off"
    pgstore.forget_state()
    assert not pgstore.active() and pgstore.neighbors(Q, None) == {} and pgstore.route_examples(Q) == []
    store["conf"]["search.store"] = "auto"
    pgstore.forget_state()
    assert pgstore.active()


def test_every_net_of_the_store(routed, store):  # noqa: F811
    from nets import Nets

    from superset.extensions import db

    from supagent.knowledge import pgstore
    from supagent.security import acting_as

    def run():
        with acting_as("admin"):
            pgstore.search(Q, 5)
            pgstore.neighbors(Q, 1)
            pgstore.route_examples(Q)
            pgstore.chats("jobs", 1)
            pgstore.status()
        db.session.rollback()

    def build():
        try:
            pgstore.rebuild()
        except pgstore.StoreError:
            pass
        pgstore.forget_state()

    with Nets(only=("knowledge/pgstore.py", "knowledge/embeddings.py")) as n:
        lost = n.trip(run, 8) + n.trip(build, 5)
    pgstore.forget_state()
    pgstore.rebuild()
    assert pgstore.active() and n.done and not lost, lost
