"""The Data dictionary's review and fast saves: a save answers before the agent's search is updated (that runs in
the background of the process that saved, its state in the database for every server), the review lists what
waits for an admin with its real counts, every action takes an item out of it, and only admins reach these APIs."""

from __future__ import annotations


from conftest import login

ENDPOINTS = [("GET", "/supagent/admin/api/dashlist"), ("GET", "/supagent/admin/api/backups"), ("POST", "/supagent/admin/api/entries"), ("GET", "/supagent/admin/api/usage"),
             ("POST", "/supagent/admin/api/learn"), ("POST", "/supagent/admin/api/test-llm"), ("GET", "/supagent/admin/api/apply")]


def _client(app, user):
    c = app.test_client()
    login(c, user)
    return c


def test_only_admins_reach_the_settings(app):
    c = _client(app, "alice")                   # no app context held: each request has its own g (its own user)
    for method, url in ENDPOINTS:
        r = c.open(url, method=method, json={} if method == "POST" else None)
        assert r.status_code in (401, 403), (url, r.status_code)
    c = _client(app, "admin")
    for method, url in ENDPOINTS:
        r = c.open(url, method=method, json={} if method == "POST" else None)
        assert r.status_code in (200, 400, 404), (url, r.status_code)     # allowed (404: no such item)


def test_a_save_answers_at_once_and_the_search_follows_in_the_background(app, monkeypatch):
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import apply
    from supagent.models import Chunk, Note

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key == "knowledge.apply_background" else real(key))
    ran = []
    real_run = apply.run
    monkeypatch.setattr(apply, "run", lambda jobs: ran.append(jobs) or real_run(jobs))
    with app.app_context():
        c = _client(app, "admin")
        try:
            r = c.post("/supagent/api/notes", json={"text": "Desk books close at 18:00 (background test)", "scope": "team"})
            assert r.status_code == 200
            c.post("/supagent/api/notes", json={"text": "Desk limits reset monthly (background test)", "scope": "team"})
            t = apply._WORKER["thread"]
            assert t is not None
            t.join(timeout=30)
            assert not t.is_alive()
            assert len(ran) == 1 and ran[0]["prefixes"] == {"note:"}        # two saves in a row: one run
            texts = [x.text for x in db.session.query(Chunk).filter(Chunk.ref.like("note:%"))]
            assert any("Desk books close at 18:00" in x for x in texts)
            assert any("Desk limits reset monthly" in x for x in texts)
            st = c.get("/supagent/admin/api/apply").get_json()
            assert st["pending"] is False and st["done_at"] and not st["error"] and not st.get("stale")
        finally:
            t = apply._WORKER["thread"]
            if t is not None:
                t.join(timeout=30)
            db.session.query(Note).filter(Note.text.like("%(background test)")).delete(synchronize_session=False)
            db.session.commit()
            real_run({"prefixes": {"note:"}})


def test_a_pending_state_nobody_works_on_is_shown_stale(ctx):
    import datetime as dt
    import json

    from superset.extensions import db

    from supagent.knowledge import apply
    from supagent.models import Meta

    old = (dt.datetime.utcnow() - dt.timedelta(minutes=20)).isoformat(timespec="seconds")
    row = db.session.get(Meta, apply.KEY)
    if row is None:
        row = Meta(key=apply.KEY)
        db.session.add(row)
    row.value = json.dumps({"pending": True, "queued_at": old})
    db.session.commit()
    assert apply.status()["stale"] is True
    row.value = json.dumps({"pending": False, "done_at": old})
    db.session.commit()
    assert "stale" not in apply.status()


