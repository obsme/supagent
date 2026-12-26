"""Knowledge search: pieces that follow their origin, words and vectors, what each user may find,
memories (personal / team, approval), documents and sites."""

from __future__ import annotations


import numpy as np
import pytest

from test_knowledge import world  # noqa: F401  (the fixture)


@pytest.fixture()
def clean_knowledge(world):
    from superset.extensions import db

    from supagent.knowledge.catalog import invalidate
    from supagent.models import Chunk, Doc, Entry, EntryVersion

    for model in (Chunk, Doc, EntryVersion, Entry):
        db.session.query(model).delete()
    db.session.commit()
    invalidate()
    yield world


def test_pieces_follow_their_origin(clean_knowledge):
    from superset.extensions import db

    from supagent.knowledge.catalog import delete_entry, save_entry
    from supagent.knowledge.index import sync
    from supagent.models import Chunk

    rule = save_entry({"title": "No UAT", "classification": "rule", "content": "Exclude UAT unless asked."}, by="t")
    first = sync()
    assert first["added"] >= 3                                   # the jobs index, the cpu metric, the rule
    refs = {c.ref: c for c in db.session.query(Chunk)}
    assert any(r.startswith("object:") for r in refs) and f"entry:{rule.id}#0" in refs
    assert sync() == {"added": 0, "changed": 0, "removed": 0, "unchanged": len(refs)}
    save_entry({"title": "No UAT", "classification": "rule", "content": "Exclude UAT and DEV."}, by="t",
               entry_id=rule.id)
    assert sync()["changed"] == 1
    delete_entry(rule.id, by="t")
    assert sync()["removed"] == 1


def test_vectors_rank_by_meaning(clean_knowledge, monkeypatch):
    from supagent import settings
    from supagent.knowledge import embeddings as E
    from supagent.knowledge.index import embed_pending, sync
    from supagent.knowledge.search import search
    from supagent.models import Chunk
    from supagent.security import acting_as
    from superset.extensions import db

    vocab = ["cpu", "processor", "server", "jobs", "failed", "temperature"]

    def fake_embed(texts):                       # a meaning: processor ~ cpu
        out = []
        for t in texts:
            low = t.lower()
            v = np.array([low.count(w) + (low.count("processor") if w == "cpu" else 0) for w in vocab], dtype=np.float32)
            out.append(v / (np.linalg.norm(v) or 1.0))
        return out

    monkeypatch.setattr(E, "embed", fake_embed)
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k: "fake-model" if k == "embed.model" else real_get(k))
    sync()
    done = embed_pending()
    assert done["embedded"] >= 2 and done["left"] == 0
    c = db.session.query(Chunk).filter(Chunk.vector.isnot(None)).first()
    assert len(c.vector) == 2 * len(vocab)                       # float16
    with acting_as("admin"):
        found = search("processor load", k=3)                     # no word in common with "cpu"
    assert found and found[0]["title"].startswith("metric node_cpu")
    with acting_as("alice"):
        assert all(not f["title"].startswith("metric") for f in search("processor load", k=5))


def test_documents_are_read_safely(clean_knowledge, monkeypatch):
    from supagent import settings
    from supagent.knowledge import docs as D
    from supagent.knowledge.index import split_text, sync
    from supagent.models import Chunk, Doc
    from superset.extensions import db

    title, text, links = D.html_to_text("<html><head><title>Runbook</title><style>x{}</style></head><body>"
                                        "<h1>Failed jobs</h1><p>Check the <a href='/pool'>pool</a> first.</p>"
                                        "<script>alert(1)</script></body></html>")
    assert title == "Runbook" and "Failed jobs\nCheck the pool first." in text and "alert" not in text
    assert links == ["/pool"]
    with pytest.raises(D.DocError, match="private"):
        D.check_url("http://127.0.0.1:8088/secret")
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k: ["wiki.example.com"] if k == "docs.allowed_domains" else real_get(k))
    D.check_url("https://wiki.example.com/ops/runbook")          # an allowed domain, even if private
    with pytest.raises(D.DocError, match="not in docs.allowed_domains"):
        D.check_url("https://evil.example.org/")
    pages = {"https://wiki.example.com/ops/a": ("A", "Page A. " * 400, ["https://wiki.example.com/ops/b",
                                                                        "https://other.example.com/x"]),
             "https://wiki.example.com/ops/b": ("B", "Page B about POOL_07 saturation.", [])}
    monkeypatch.setattr(D, "fetch", lambda url: pages[url])
    doc = Doc(kind="url", url="https://wiki.example.com/ops/a", max_pages=5)
    db.session.add(doc)
    db.session.commit()
    out = D.refresh(doc)
    assert out["status"] == "ok" and out["pages"] == 2 and "POOL_07" in doc.content    # same site, not the other
    assert len(split_text(doc.content)) >= 2
    sync()
    assert db.session.query(Chunk).filter(Chunk.kind == "doc").count() >= 2


def test_notes_and_documents_api(app):
    from conftest import login

    with app.test_client() as c:
        login(c, "alice")
        r = c.post("/supagent/api/notes", json={"text": "Numbers with two decimals", "scope": "user"})
        assert r.status_code == 200
        mid = r.get_json()["note"]["id"]
        assert any(m["id"] == mid for m in c.get("/supagent/api/notes").get_json()["notes"])
        assert c.get("/supagent/admin/api/docs").status_code in (401, 403)
        assert c.get("/supagent/dictionary/api/search?q=numbers").status_code == 200
    with app.test_client() as c:
        login(c, "bob")
        assert c.delete(f"/supagent/api/notes/{mid}").status_code in (403, 404)        # not bob's
    with app.test_client() as c:
        login(c, "admin")
        r = c.post("/supagent/admin/api/docs", json={"name": "runbook.md", "content": "# Runbook\nRestart pool 7."})
        assert r.status_code == 200 and r.get_json()["doc"]["status"] == "ok"
        from superset.extensions import db

        from supagent.models import Doc

        up = db.session.get(Doc, r.get_json()["doc"]["id"])
        assert up.content_hash and up.fetched_at                       # read for definitions like a site
        bad = c.post("/supagent/admin/api/docs", json={"url": "http://127.0.0.1/secret"})
        assert bad.status_code == 400 and "private" in bad.get_json()["error"]


def test_weak_neighbours_found_by_meaning_only_are_left_out(clean_knowledge, monkeypatch):
    """A piece found by meaning only must be close enough (cosine floor, and not far behind the
    closest one); each result says which search found it."""
    from supagent import settings
    from supagent.knowledge import embeddings as E
    from supagent.knowledge import search as S
    from supagent.knowledge.index import sync
    from supagent.models import Chunk
    from supagent.security import acting_as
    from superset.extensions import db

    sync()
    chunks = {c.title: c.id for c in db.session.query(Chunk)}
    cpu = next(i for t, i in chunks.items() if t.startswith("metric node_cpu"))
    others = [i for t, i in chunks.items() if i != cpu]
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k: "fake-model" if k == "embed.model" else real_get(k))
    monkeypatch.setattr(E, "embed", lambda texts: [np.ones(4, dtype=np.float32)] * len(texts))
    monkeypatch.setattr(E, "nearest", lambda qv, allowed, k: [(cpu, 0.82)] + [(i, 0.30) for i in others])
    with acting_as("admin"):
        found = S.search("processor load", k=8)
        meaning_only = [f["title"] for f in found if f["via"] == "meaning"]
        assert len(meaning_only) == 1 and meaning_only[0].startswith("metric node_cpu")     # 0.30: left out
        assert all(f["via"] in ("words", "meaning", "words and meaning") for f in found)
        monkeypatch.setattr(E, "nearest", lambda qv, allowed, k: [(i, 0.30) for i in [cpu] + others])
        assert all(f["via"] != "meaning" for f in S.search("processor load", k=8))     # nothing close enough


