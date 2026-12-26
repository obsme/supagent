"""The readers and the map at their edges: a document whose worker's time ran out or that cannot be saved, Grafana's answers in every
shape, the agent's own catalog switched off, an explanation the LLM did not give, a part of the map nobody knows."""
from __future__ import annotations


import pytest

from test_docs_readers import HTML, _doc, env, servers  # noqa: F401
from test_light_mode import _set


def broken(*a, **k):
    raise RuntimeError("the database is away")


class SoftTimeLimitExceeded(Exception):
    """As Celery's (its name is what the readers look at)."""


# ------------------------------------------------------------------ the documents
def test_a_reading_the_worker_stopped(env, monkeypatch):  # noqa: F811
    """Not the document's fault: due again at the next tick, and the tick goes on with the others."""
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc("https://wiki.example.com/zq")

    def stopped(*a):
        raise SoftTimeLimitExceeded()
    monkeypatch.setattr(D, "_read_web", stopped)
    with pytest.raises(SoftTimeLimitExceeded):
        D.refresh(d)
    db.session.refresh(d)
    assert d.fetched_at is None and "read again at the next hourly tick" in d.error
    monkeypatch.setattr(D, "due_docs", lambda: [d, d])
    asked = []
    monkeypatch.setattr(D, "refresh", lambda x: asked.append(1) or (broken() if len(asked) == 1 else {"id": x.id}))
    assert D.refresh_due() == [{"id": d.id}]
    monkeypatch.setattr(D, "refresh", stopped)
    with pytest.raises(SoftTimeLimitExceeded):
        D.refresh_due()
    monkeypatch.setattr(db.session, "get", broken)
    assert D._unclaim(d) is None and D._take_again(1) is False and D.read_log(1) == {}
    monkeypatch.undo()
    monkeypatch.setattr(db.session, "query", broken)
    assert D._gone(d.id) is False
    monkeypatch.undo()


def test_what_was_read_cannot_be_saved(env, servers, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    s = servers(lambda path, q, h: (200, HTML, "<html><title>Zq</title><body><p>The shop restarts each night at two.</p></body></html>"))
    d = _doc(s.base + "/a")
    monkeypatch.setattr(D, "_keep_read_log", broken)
    assert D.refresh(d)["error"].startswith("read but not saved: RuntimeError")
    e = _doc(s.base + "/b")
    gone_id = e.id

    def deleted(*a):
        db.session.rollback()
        db.session.query(Doc).filter(Doc.id == gone_id).delete()
        db.session.commit()
        broken()
    monkeypatch.setattr(D, "_keep_read_log", deleted)
    assert D.refresh(e)["status"] != "ok" and db.session.get(Doc, gone_id) is None


def test_small_readings_of_the_documents(env):  # noqa: F811
    from supagent.knowledge import docs as D

    assert D._header_day({"Last-Modified": "2026-09-01", "Date": "never"}) is None
    _set(docs__skip_titles="")
    assert D._skip_title() is None
    _set(docs__skip_titles="[")
    assert D._skip_title() is None
    _set(docs__skip_titles=None)
    d = _doc("https://wiki.example.com/x", content="a\n\nb", pages=[{"url": "u1", "title": "a", "chars": 1}, {"url": "u2", "title": "b", "chars": 1}])
    assert D.include_page(d, "no such") is False
    assert D.exclude_pages(d, "admin", [{"url": "u1"}])["pages"] == 1 and [p["url"] for p in d.pages] == ["u2"] and d.content == "a\n\nb"
    assert D._href_target("/unknown/place", "https://w.example.com/a", "https://w.example.com") is None
    file = lambda p: (f"u/{p}", p, "text", {"path": p})  # noqa: E731
    assert [x[1] for x in D._with_rest([file("a.md")], {"a.md": file("a.md"), "b.md": file("b.md"), "c.md": file("c.md")}, {"a.md", "b.md"}, None)] == ["a.md", "b.md"]


# ------------------------------------------------------------------ Grafana
@pytest.fixture()
def G(ctx, monkeypatch):
    """Grafana's reader with the answers of a test: says[tool] = a value, or a function of the arguments."""
    from supagent import grafana

    grafana._CACHE.clear()
    says = {}

    def call(tool, args=None, cached=True, **k):
        x = says.get(tool)
        x = x(args or {}) if callable(x) else x
        if isinstance(x, Exception):
            raise x
        return x

    def many(calls, *a, **k):
        out = []
        for tool, args in calls:
            try:
                out.append(call(tool, args))
            except grafana.GrafanaError as ex:
                out.append(ex)
        return out
    monkeypatch.setattr(grafana, "call", call)
    monkeypatch.setattr(grafana, "call_many", many)
    grafana.says = says
    yield grafana
    del grafana.says


def test_grafana_folders_and_colours(G):
    G.says["search_folders"] = [{"uid": "f1", "title": "Shop"}]
    assert G.folder_titles() == {"f1": "Shop"}
    G.says["search_folders"] = G.GrafanaError("away")
    assert G.folder_titles() == {}
    assert G._color(1, []) == (None, None) and G._color(0.2, ["red from 0.1"]) == ("red", "red from 0.1")


# ------------------------------------------------------------------ the page's calls
def test_a_change_saved_when_the_search_is_away(ctx, monkeypatch):
    from supagent import views as V

    monkeypatch.setattr(V, "_apply", broken)
    assert V._sync_chunks("doc:") is None and V._catalog_changed({}) == {}
