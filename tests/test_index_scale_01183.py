"""(0.11.8.3) The owner's wiki of 8,390 pages (56 MB) read at 19:27 was still "not yet" in the search at 23:00, its
learning's step "search index and embeddings" running for hours with nothing shown: the reading's pass understood every
page first (all of them again whenever the names known changed: a learning adds metrics), and only then wrote the search's
pieces; its embeddings took 2,000 pieces a pass (hourly). Now the pieces of a document read are written first (found by
their words at once), the understanding has its share of the pass's time and goes on where it stopped at the next pass,
saying how far it is, and the embeddings go round after round until the pass's time is up."""
from __future__ import annotations

import time

from test_index_bounded_01111 import embedder  # noqa: F401


def test_embeddings_go_round_after_round_until_the_reading_s_time_is_up(embedder, monkeypatch):  # noqa: F811
    from supagent import settings
    from supagent.knowledge.index import embed_pending

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda k: 8 if k == "embed.per_run" else real(k))
    assert embed_pending(limit=8, deadline=time.time() + 60)["embedded"] == 8        # a round asked: one round
    out = embed_pending(deadline=time.time() + 60)                                   # a reading: every round
    assert out == {"embedded": 32, "left": 0}


