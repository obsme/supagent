"""The 0.8 Data dictionary on the server side: a learned answer corrected and checked before it is confirmed, words
put on a table by hand, the system map (who sees what, the places of the boxes, the interactions), the Context and
the map exported, documents and sites without their secret."""

from __future__ import annotations


from conftest import login
from test_knowledge import world  # noqa: F401  (the fixture)


class _As:
    """Requests as a user, each in an app context of its own (as a real server does: the test's own context would
    keep the first request's user in flask.g)."""

    def __init__(self, app, user):
        self.app, self.user = app, user

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _do(self, method, path, **kw):
        with self.app.app_context(), self.app.test_client() as c:
            login(c, self.user)
            r = c.open(path, method=method, **kw)
            r.get_data()
            return r

    def get(self, path, **kw):
        return self._do("GET", path, **kw)

    def post(self, path, **kw):
        return self._do("POST", path, **kw)


def _client(app, user):
    return _As(app, user)


def test_a_sites_secret_never_leaves_the_server(world, app, monkeypatch):
    from superset.extensions import db

    from supagent import tasks
    from supagent.models import Doc

    monkeypatch.setattr(tasks, "dispatch_doc", lambda doc_id: None)
    monkeypatch.setattr("supagent.knowledge.docs.check_url", lambda url: None)
    try:
        with _client(app, "admin") as c:
            r = c.post("/supagent/admin/api/docs", json={"url": "https://wiki.example.com/display/OPS/Home",
                                                         "auth": {"type": "bearer"}, "secret": "s3cr3t-token",
                                                         "max_pages": 30})
            doc = r.get_json()["doc"]
            assert "s3cr3t" not in r.get_data(as_text=True)
            assert doc["auth"] == {"type": "bearer", "user": None, "header": None, "secret_set": True} or \
                doc["auth"]["secret_set"] is True
            assert doc["reads_as"] == "confluence"
            listed = c.get("/supagent/admin/api/docs").get_data(as_text=True)
            assert "s3cr3t" not in listed
            e = c.post(f"/supagent/admin/api/docs/{doc['id']}", json={"category": "Wiki", "auth": {"type": "bearer"}})
            assert e.status_code == 200 and e.get_json()["doc"]["auth"]["secret_set"]      # an empty secret keeps it
            moved = c.post(f"/supagent/admin/api/docs/{doc['id']}", json={"url": "https://other.example.org/wiki/"})
            assert moved.status_code == 400 and "write the token" in moved.get_json()["error"]
            none = c.post(f"/supagent/admin/api/docs/{doc['id']}", json={"auth": {"type": ""}}).get_json()["doc"]
            assert not none["auth"]["secret_set"]
        with app.app_context():
            d = db.session.get(Doc, doc["id"])
            assert d.secret is None and d.category == "Wiki"
    finally:
        with app.app_context():
            db.session.query(Doc).delete()
            db.session.commit()


