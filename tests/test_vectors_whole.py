"""The embedding API and the Qdrant server as they answer over HTTP (both played): the texts by lots, a token renewed once, the errors
in words, the collection made at first use, the closest pieces among those a user may read."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from test_light_mode import _set


@pytest.fixture()
def server(ctx):
    held = {"seen": [], "say": {}, "points": {}, "made": False}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _do(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.loads(raw or b"{}")
            held["seen"].append((self.command, self.path, body, dict(self.headers)))
            code, out = self._answer(body)
            data = json.dumps(out).encode() if not isinstance(out, bytes) else out
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_PUT = do_POST = _do

        def _answer(self, body):
            for part, (code, out) in list(held["say"].items()):
                if part in self.path:
                    return code, out
            if self.path.endswith("/embeddings"):
                return 200, {"data": [{"index": i, "embedding": [float(len(t)), 1.0, 0.0]} for i, t in reversed(list(enumerate(body["input"])))]}
            if self.path.endswith("/collections/supagent"):
                if self.command == "PUT":
                    held["made"] = body["vectors"]
                return (200, {}) if held["made"] or self.command == "PUT" else (404, {})
            if "points/search" in self.path:
                may = body.get("filter", {}).get("must", [{}])[0].get("has_id")
                got = sorted(((i, sum(a * b for a, b in zip(v, body["vector"]))) for i, v in held["points"].items() if may is None or i in may), key=lambda x: -x[1])
                return (200, {"result": [{"id": i, "score": s} for i, s in got[:body["limit"]]]}) if held["made"] else (404, {})
            if "points/delete" in self.path:
                for i in body["points"]:
                    held["points"].pop(i, None)
            elif "points" in self.path:
                held["points"].update({p["id"]: p["vector"] for p in body["points"]})
            return 200, {}

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    held["url"] = f"http://127.0.0.1:{s.server_port}"
    _set(embed__model="played", embed__base_url=held["url"] + "/v1", embed__batch=2)
    yield held
    s.shutdown()
    _set(**dict.fromkeys(("embed__model", "embed__base_url", "embed__batch", "search__vector_store", "qdrant__url", "qdrant__api_key", "llm__base_url")))


def test_texts_become_vectors_by_lots(server):
    from supagent.knowledge import embeddings as E

    v = E.embed(["a", "bbb", "cc"])
    assert len(v) == 3 and all(abs(float(np.linalg.norm(x)) - 1) < 1e-5 for x in v) and v[1][0] > v[2][0] > v[0][0]     # in their order
    assert [len(x[2]["input"]) for x in server["seen"]] == [2, 1] and server["seen"][0][2]["model"] == "played"
    assert np.allclose(E.from_bytes(E.to_bytes(v[0])), v[0], atol=1e-3)
    server["say"]["/embeddings"] = (500, {"error": "out of memory"})
    with pytest.raises(E.EmbedError) as ex:
        E.embed(["a"])
    assert ex.value.status == 500 and "out of memory" in str(ex.value)
    server["say"]["/embeddings"] = (200, {"data": []})
    with pytest.raises(E.EmbedError, match="0 vectors for 1 texts"):
        E.embed(["a"])
    _set(embed__base_url="http://127.0.0.1:9/v1")
    with pytest.raises(E.EmbedError) as ex:
        E.embed(["a"])
    assert ex.value.status is None
    _set(embed__base_url=None, llm__base_url="")
    with pytest.raises(E.EmbedError, match="set embed.base_url"):
        E.embed(["a"])


def test_a_refused_token_is_asked_again_once(server, monkeypatch):
    from supagent import llm as L
    from supagent.knowledge import embeddings as E

    tokens = []

    class Cfg:
        base_url, extra_headers, auth, timeout = server["url"], {}, "middleware", 5
        verify = staticmethod(lambda: True)

    monkeypatch.setattr(L.LLMConfig, "from_settings", classmethod(lambda cls: Cfg()))
    monkeypatch.setattr(L, "auth_headers", lambda cfg, force=False: tokens.append(force) or {"Authorization": "Bearer t"})
    server["say"]["/embeddings"] = (401, {"error": "expired"})
    with pytest.raises(E.EmbedError):
        E.embed(["a"])
    assert tokens == [False, True]


def test_the_closest_pieces_in_the_database(server):
    from superset.extensions import db

    from supagent.knowledge import embeddings as E
    from supagent.models import Chunk

    kept = db.session.query(Chunk).count()
    rows = [Chunk(ref=f"note:{i}", kind="note", title=str(i), text=str(i), embed_model="played", vector=E.to_bytes(np.array(v, dtype=np.float32))) for i, v in enumerate(([1, 0, 0], [0, 1, 0], [0.9, 0.1, 0]))]
    q = np.array([1, 0, 0], dtype=np.float32)
    assert E.nearest(q, None) == [] or kept
    db.session.add_all(rows)
    db.session.commit()
    ids = [r.id for r in rows]
    try:
        assert [i for i, _s in E.nearest(q, None, 2)] == [ids[0], ids[2]] and [i for i, _s in E.nearest(q, {ids[1], ids[2]})] == [ids[2], ids[1]]
        assert E._matrix()[0] is E._matrix()[0] and E.nearest(np.array([1, 0], dtype=np.float32), None) == []      # another model's dimensions: none
    finally:
        db.session.query(Chunk).filter(Chunk.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()


def test_a_qdrant_server_keeps_them(server):
    from supagent.knowledge import embeddings as E

    q = np.array([1, 0, 0], dtype=np.float32)
    _set(search__vector_store="qdrant")
    with pytest.raises(E.EmbedError, match="qdrant.url is empty"):
        E.nearest(q, None)
    _set(qdrant__url=server["url"], qdrant__api_key="k")
    assert E.nearest(q, None) == []                                                            # no collection yet
    E.qdrant_upsert([])
    E.qdrant_upsert([(1, q), (2, np.array([0, 1, 0], dtype=np.float32)), (3, np.array([0.9, 0.1, 0], dtype=np.float32))])
    assert server["made"] == {"size": 3, "distance": "Cosine"} and server["seen"][-1][3]["api-key"] == "k"
    assert [i for i, _s in E.nearest(q, None, 2)] == [1, 3] and [i for i, _s in E.nearest(q, {2, 3})] == [3, 2]
    E.qdrant_delete([1])
    E.qdrant_delete([])
    assert [i for i, _s in E.nearest(q, None, 1)] == [3]
    for part, call in (("points/search", lambda: E.nearest(q, None)), ("points?wait", lambda: E.qdrant_upsert([(1, q)]))):
        server["say"] = {part: (500, {"status": "full"})}
        with pytest.raises(E.EmbedError, match="full"):
            call()
    server["say"], server["made"] = {"/collections/supagent": (404, {})}, False
    with pytest.raises(E.EmbedError, match="cannot create"):
        E.qdrant_upsert([(1, q)])


def test_the_pieces_wait_for_their_vectors(server):
    """The learning's step: every piece gets its vector, by the API; a server that refuses is said and stops the round."""
    from superset.extensions import db

    from supagent.knowledge import index as I
    from supagent.models import Chunk

    db.session.add_all([Chunk(ref=f"note:t{i}", kind="note", title=f"t{i}", text="word " * i) for i in range(1, 6)])
    db.session.commit()
    try:
        out = I.embed_pending()
        assert out.get("embedded", 0) >= 5 and not db.session.query(Chunk).filter(Chunk.ref.like("note:t%"), Chunk.vector.is_(None)).count(), out
        db.session.query(Chunk).filter(Chunk.ref.like("note:t%")).update({"vector": None, "embed_model": None}, synchronize_session=False)
        db.session.commit()
        server["say"]["/embeddings"] = (500, {"error": "out of memory"})
        from supagent.knowledge.embeddings import EmbedError

        with pytest.raises(EmbedError, match="out of memory"):                                 # (the learning says it and goes on: index.refresh)
            I.embed_pending()
    finally:
        db.session.query(Chunk).filter(Chunk.ref.like("note:t%")).delete(synchronize_session=False)
        db.session.commit()
