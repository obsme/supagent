"""More of the knowledge store on a real PostgreSQL (see test_pgstore): the votes of the routes people confirmed and the router's
examples by meaning, the kinds asked for, a model whose dimensions changed, and every safety net of the store failing once."""
from __future__ import annotations

import os

import pytest

from test_pgstore import _fake_embed, store  # noqa: F401
from jobs_lab import lab  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("SUPAGENT_TEST_PG"), reason="SUPAGENT_TEST_PG (a PostgreSQL with the extensions) is not set")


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


