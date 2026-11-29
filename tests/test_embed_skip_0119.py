"""(0.11.9) A text the embedding server rejects is skipped; it never blocks the vectors of the others."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest


@pytest.fixture
def world(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import embeddings as E
    from supagent.models import Chunk

    state = {"fail": None}

    def fake_embed(texts):
        if state["fail"] is not None:
            raise E.EmbedError("embeddings: down", status=state["fail"] or None)
        if any("POISON" in t for t in texts):
            raise E.EmbedError("embeddings: HTTP 400: input too long", status=400)
        return [np.ones(4, dtype=np.float32) / 2 for _ in texts]

    conf = {"embed.model": "fake", "embed.batch": 2}
    real_get = settings.get
    monkeypatch.setattr(E, "embed", fake_embed)
    monkeypatch.setattr(settings, "get", lambda k: conf.get(k, real_get(k)))
    now = dt.datetime.utcnow()
    db.session.query(Chunk).delete(synchronize_session=False)
    for i in range(20):
        db.session.add(Chunk(ref=f"skip:{i}", kind="doc", title=f"t{i}", text="POISON" if i == 19 else f"piece {i}",
                             content_hash=f"h{i}", scope="team", updated_at=now + dt.timedelta(seconds=i)))
    db.session.commit()
    yield state, conf
    db.session.rollback()
    db.session.query(Chunk).filter(Chunk.ref.like("skip:%")).delete(synchronize_session=False)
    db.session.commit()


def _poison():
    from superset.extensions import db

    from supagent.models import Chunk
    return db.session.query(Chunk).filter_by(ref="skip:19").one()


def test_a_rejected_text_never_blocks_the_others(world):
    from superset.extensions import db

    from supagent.knowledge.index import embed_pending
    from supagent.models import Chunk

    out = embed_pending(limit=100)
    assert out["skipped"] == 1
    assert db.session.query(Chunk).filter(Chunk.ref.like("skip:%"), Chunk.vector.isnot(None)).count() == 19
    p = _poison()
    assert p.vector is None and p.embed_model == "!fake"
    again = embed_pending(limit=100)
    assert again["embedded"] == 0 and "skipped" not in again


@pytest.mark.parametrize("status", [503, 429, 401, 0])      # 0: no answer (connection error)
def test_an_outage_marks_nothing_skipped(world, status):
    from superset.extensions import db

    from supagent.knowledge import embeddings as E
    from supagent.knowledge.index import embed_pending
    from supagent.models import Chunk

    world[0]["fail"] = status
    with pytest.raises(E.EmbedError):
        embed_pending(limit=100)
    db.session.rollback()
    assert db.session.query(Chunk).filter(Chunk.embed_model.like("!%")).count() == 0


def test_a_skipped_piece_changed_is_embedded_again(world):
    from superset.extensions import db

    from supagent.knowledge.index import embed_pending

    embed_pending(limit=100)
    p = _poison()
    p.text, p.vector, p.embed_model = "fixed text", None, None      # what index._write does for a changed text
    db.session.commit()
    assert embed_pending(limit=100)["embedded"] == 1
    assert _poison().vector is not None and _poison().embed_model == "fake"


def test_a_new_model_tries_the_skipped_pieces(world):
    from superset.extensions import db

    from supagent.knowledge.index import embed_pending, pending
    from supagent.models import Chunk

    embed_pending(limit=100)
    ids = lambda m: {c.id for c in db.session.query(Chunk).filter(pending(m), Chunk.ref.like("skip:%"))}  # noqa: E731
    assert ids("fake") == set()
    assert ids("other") == {c.id for c in db.session.query(Chunk).filter(Chunk.ref.like("skip:%"))}
    world[1]["embed.model"] = "other"
    assert embed_pending(limit=100)["skipped"] == 1       # tried again with the new model, rejected again


def test_the_audit_does_not_count_skipped_pieces(world):
    from supagent.knowledge.audit import audit
    from supagent.knowledge.index import embed_pending

    embed_pending(limit=100)
    assert _poison().embed_model == "!fake"
    assert audit()["vectors"]["missing"] == 0
