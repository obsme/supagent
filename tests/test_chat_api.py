"""The pages and the API inside Superset: permissions, ownership, stuck answers, results,
files, table upgrades, answer post-processing."""

from __future__ import annotations

import datetime as dt

from conftest import login


def _conversation(user: str, status: str = "done", age_minutes: int = 0):
    from superset.extensions import db, security_manager as sm

    from supagent.models import Conversation, File, Message

    u = sm.find_user(username=user)
    conv = Conversation(user_id=u.id, title=f"{user}'s question")
    db.session.add(conv)
    db.session.flush()
    db.session.add(Message(conversation_id=conv.id, role="user", content="How many jobs failed?", status="done"))
    when = dt.datetime.utcnow() - dt.timedelta(minutes=age_minutes)
    m = Message(conversation_id=conv.id, role="assistant", status=status, content="12 jobs failed." if status == "done" else "",
                steps=[{"tool": "execute_sql", "status": "done", "args": {"request": {"database_id": 1, "sql": "SELECT 1"}}}],
                results=[{"tool": "execute_sql", "sql": "SELECT app, n FROM t", "columns": ["app", "n"],
                          "rows": [["A", 7], ["B", 5]], "row_count": 2, "truncated": False}],
                created_at=when, updated_at=when)
    db.session.add(m)
    db.session.flush()
    f = File(message_id=m.id, name="chart.png", mime="image/png", size=8, data=b"\x89PNG\r\n\x1a\n")
    db.session.add(f)
    db.session.flush()
    m.files = [{"id": f.id, "name": "chart.png", "mime": "image/png", "size": 8}]
    db.session.commit()
    db.session.query(Message).filter_by(id=m.id).update({"updated_at": when, "created_at": when})   # its last progress
    db.session.commit()
    return conv.id, m.id, f.id


def test_pages_and_admin_permissions(app):
    with app.test_client() as c:
        assert c.get("/supagent/").status_code in (302, 401)             # not logged in
        login(c, "alice")
        assert c.get("/supagent/").status_code == 200
        assert c.get("/supagent/dictionary/").status_code == 200
        assert c.get("/supagent/admin/").status_code in (302, 403)        # admins only
        assert c.get("/supagent/admin/api/settings").status_code in (401, 403)
        assert c.post("/supagent/admin/api/learn", json={}).status_code in (401, 403)
    with app.test_client() as c:
        login(c, "nobody")                                                 # no role AI Agent
        assert c.get("/supagent/api/conversations").status_code in (401, 403)
    with app.test_client() as c:
        login(c, "admin")
        r = c.get("/supagent/admin/api/settings")
        assert r.status_code == 200
        keys = {s["key"]: s for s in r.get_json()["settings"]}
        assert keys["llm.middleware.consumer_secret"]["secret"] is True
        r = c.post("/supagent/admin/api/settings", json={"settings": {"llm.auth": "middleware",
                                                                      "llm.middleware.consumer_secret": "s3cret"}})
        assert r.status_code == 200
        keys = {s["key"]: s for s in r.get_json()["settings"]}
        assert keys["llm.auth"]["value"] == "middleware"
        assert keys["llm.middleware.consumer_secret"]["value"] is True    # never shown back
        c.post("/supagent/admin/api/settings", json={"settings": {"llm.auth": "none"}})


def test_conversations_are_private(app):
    with app.app_context():
        cid, mid, fid = _conversation("alice")
    with app.test_client() as c:
        login(c, "bob")
        assert c.get(f"/supagent/api/conversations/{cid}").status_code == 404
        assert c.get(f"/supagent/api/messages/{mid}").status_code == 404
        assert c.get(f"/supagent/api/files/{fid}").status_code == 404
        assert c.get(f"/supagent/api/messages/{mid}/results/0.xlsx").status_code == 404
        assert c.delete(f"/supagent/api/conversations/{cid}").status_code == 404
    with app.test_client() as c:
        login(c, "alice")
        data = c.get(f"/supagent/api/conversations/{cid}").get_json()
        answer = data["messages"][-1]
        assert answer["results"][0]["rows"] == [["A", 7], ["B", 5]]
        assert answer["files"][0]["url"] == f"api/files/{fid}"
        img = c.get(f"/supagent/api/files/{fid}")
        assert img.status_code == 200 and img.mimetype == "image/png" and "inline" in img.headers["Content-Disposition"]
        dl = c.get(f"/supagent/api/files/{fid}?download=1")
        assert "attachment" in dl.headers["Content-Disposition"]
        xlsx = c.get(f"/supagent/api/messages/{mid}/results/0.xlsx")
        assert xlsx.status_code == 200 and xlsx.data[:2] == b"PK"


def test_stuck_answers_never_lock_a_conversation(app):
    with app.app_context():
        cid, mid, _ = _conversation("alice", status="running", age_minutes=60)
    with app.test_client() as c:
        login(c, "alice")
        m = c.get(f"/supagent/api/messages/{mid}").get_json()
        assert m["status"] == "error" and "was lost" in m["content"]
    with app.app_context():
        cid2, mid2, _ = _conversation("alice", status="running", age_minutes=1)
    with app.test_client() as c:
        login(c, "alice")
        r = c.post("/supagent/api/ask", json={"question": "and yesterday?", "conversation_id": cid2})
        assert r.status_code == 409                                          # a live answer: wait
        assert c.post(f"/supagent/api/messages/{mid2}/cancel").get_json()["status"] == "cancelled"


def _background_done(seconds: float = 30.0) -> None:
    """The background threads of earlier tests (Helpful, memory) must not read a table changed here."""
    import threading
    import time

    end = time.time() + seconds
    for t in threading.enumerate():
        if t.name.startswith("supagent-") and t is not threading.current_thread():
            t.join(max(0.0, end - time.time()))


def test_missing_columns_are_added(ctx):
    import sqlalchemy as sa
    from superset.extensions import db

    from supagent.models import _add_missing_columns

    _background_done()
    with db.engine.begin() as conn:
        conn.execute(sa.text("ALTER TABLE supagent_message DROP COLUMN results"))
    assert "supagent_message.results" in _add_missing_columns(db.engine)
    cols = {c["name"] for c in sa.inspect(db.engine).get_columns("supagent_message")}
    assert "results" in cols


def test_pages_follow_supersets_theme(app, monkeypatch):
    """Dark mode as Superset has it: available only when Superset has a dark theme; the mode
    itself is chosen in the browser (theme.js reads Superset's saved choice)."""
    from conftest import login

    from supagent.theme import superset_theme

    with app.app_context():
        t = superset_theme()
        assert t["dark"] is True and t["primary"] in (None, "#2893B3")  # 6.1's default color; 6.0 sets none
        monkeypatch.setitem(app.config, "THEME_DARK", None)
        monkeypatch.setitem(app.config, "ENABLE_UI_THEME_ADMINISTRATION", False)
        assert superset_theme()["dark"] is False                         # dark mode turned off by the admin
    with app.test_client() as c:
        login(c, "alice")
        page = c.get("/supagent/").get_data(as_text=True)
    assert 'data-superset-dark="no"' in page and "theme.js" in page
    assert page.index("theme.js") < page.index("supagent.css")          # before the styles: no flash


def test_pages_show_the_supagent_version(app):
    """The top bar says which supagent runs (a small label next to the user)."""
    from conftest import login

    from supagent import __version__

    with app.test_client() as c:
        login(c, "alice")
        for path in ("/supagent/", "/supagent/dictionary/"):
            page = c.get(path).get_data(as_text=True)
            assert f'<span class="ver" title="supagent version">supagent {__version__}</span>' in page


def test_page_files_carry_their_content_hash(app):
    """Superset lets browsers keep static files for a year: after an upgrade, only a new URL makes
    them load the new CSS and JavaScript (a stale stylesheet gave half-dark pages)."""
    import re

    from supagent import _file_hash

    with app.test_client() as c:
        login(c, "admin")
        for page in ("/supagent/", "/supagent/dictionary/", "/supagent/admin/"):
            html = c.get(page).get_data(as_text=True)
            urls = re.findall(r'(?:src|href)="(/supagent-static/[^"]+)"', html)
            assert urls, page
            for url in urls:
                name = url.split("/supagent-static/")[1].split("?")[0]
                assert url.endswith(f"?v={_file_hash(name)}"), url
