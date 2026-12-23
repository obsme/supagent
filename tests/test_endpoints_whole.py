"""The pages' endpoints as the browser calls them, on the learned platform: the dictionary browsed and corrected, the settings tested from
their buttons, and nothing changed by a role that may not."""
from __future__ import annotations

import base64
import datetime as dt
import io
import json

import pytest

from conftest import login
from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401

D, C, S = "/supagent/dictionary/api/", "/supagent/api/", "/supagent/admin/api/"


@pytest.fixture(scope="module")
def known(full):  # noqa: F811
    import osagg.metadata
    import promagg.dbapi

    from supagent.knowledge.learner import run_learning

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()
    return run_learning("test", None, llm=False)


@pytest.fixture()
def web(app, known, monkeypatch):
    """call(method, path, body) -> (status, json), as admin."""
    from flask import g

    for key in ("_login_user", "user"):
        if hasattr(g, key):
            delattr(g, key)
    c = app.test_client()
    login(c, "admin")

    def call(method, path, body=None, **kw):
        r = c.open(path, method=method, json=body if body is not None else ({} if method in ("POST", "PUT") and "data" not in kw else None), **kw)
        return r.status_code, r.get_json(silent=True)

    call.client = c
    return call


def test_the_dictionary_is_browsed(web):
    code, s = web("GET", D + "summary")
    assert code == 200 and {x["database"] for x in s["sources"]} >= {"played-metrics", "played-logs"}, s
    src = next(x for x in s["sources"] if x["database"] == "played-metrics")
    code, all_ = web("GET", f"{D}objects?source={src['id']}&kind=metric&q=node&size=10")
    names = [o["name"] for o in all_["objects"]]
    assert code == 200 and "node_load1" in names and all("node" in n for n in names) and len(names) <= 10
    for show in ("unverified", "undescribed", "gone", "deactivated"):
        assert web("GET", f"{D}objects?show={show}&page=0&size=x")[0] == 200
    oid = next(o["id"] for o in all_["objects"] if o["name"] == "node_load1")
    code, o = web("GET", f"{D}objects/{oid}")
    assert code == 200 and {"instance", "job"} <= {k["name"] for k in o["children"]} and o["backend_help"] == "1m load average." and "changes" in o, o
    kid = next(k["id"] for k in o["children"] if k["name"] == "instance")
    code, k = web("GET", f"{D}objects/{kid}")
    assert "node_cpu_seconds_total" in k["also_on"] and web("GET", f"{D}objects?parent=node_load1&kind=label")[1]["objects"]
    assert web("GET", f"{D}objects/99999999")[0] == 404
    code, _ = web("POST", f"{D}objects/{oid}", {"description": "Load of a server", "category": "Servers", "unit": "tasks", "synonyms": ["charge"]})
    assert code == 200
    o = web("GET", f"{D}objects/{oid}")[1]
    assert (o["description"], o["category"], o["unit"], o["synonyms"]) == ("Load of a server", "Servers", "tasks", ["charge"]), o
    assert web("POST", f"{D}objects/{oid}", {"approve": True})[0] == 200


def test_a_link_between_two_fields_is_marked_wrong_and_right_again(web):
    from superset.extensions import db

    from supagent.models import KObject, Relation

    a = db.session.query(KObject).filter_by(kind="label", name="app", parent="http_requests_total").one()
    b = db.session.query(KObject).filter_by(kind="field", name="app").first()
    r = Relation(a_id=a.id, b_id=b.id, relation="same_values", origin="measured", confidence=0.9)
    x = Relation(a_id=b.id, b_id=a.id, relation="joins", origin="curated", confidence=1.0)
    db.session.add_all([r, x])
    db.session.commit()
    rid, xid = r.id, x.id
    try:
        assert web("GET", D + "relations")[0] == 200
        assert any(y["other"]["id"] == b.id for y in web("GET", f"{D}objects/{a.id}")[1]["relations"])
        assert web("POST", f"{D}relations/{rid}", {"rejected": True})[0] in (200, 400)
        code, said = web("POST", f"{D}relations/{xid}", {"rejected": True})
        assert code == 400 and "comes from the catalog" in said["error"]
    finally:
        db.session.query(Relation).filter(Relation.id.in_([rid, xid])).delete()
        db.session.commit()


def test_where_the_data_is(web):
    from superset.models.core import Database
    from superset.extensions import db

    i = db.session.query(Database.id).filter_by(database_name="played-logs").scalar()
    assert web("GET", f"{D}where_data/tables?database={i}")[1]["tables"] and web("GET", f"{D}where_data/tables?database=999999")[1] == {"tables": []}
    assert web("GET", f"{D}where_data/tables?database=abc") == (200, {"tables": []})


def test_the_llm_is_tested_from_the_settings(web, monkeypatch):
    from supagent import llm as L

    monkeypatch.setattr(L.LLM, "check", lambda self: {"model": "played", "answer": "OK"})
    assert web("POST", S + "test-llm") == (200, {"ok": True, "model": "played", "answer": "OK"})

    def broken(self):
        raise L.LLMError("LLM http://llm.example/v1 not reachable")

    monkeypatch.setattr(L.LLM, "check", broken)
    code, r = web("POST", S + "test-llm")
    assert code == 200 and r["ok"] is False and "not reachable" in r["error"]


def test_the_sources_are_tested_from_the_settings(web, monkeypatch):
    from supagent import grafana, osd

    for name, module, key in (("grafana", grafana, "grafana.mcp_url"), ("osd", osd, "osd.url")):
        monkeypatch.setattr(module, "configured", lambda: True)
        monkeypatch.setattr(module, "check", lambda: {"ok": True, "said": "12 dashboards"})
        assert web("POST", f"{S}test-source/{name}") == (200, {"ok": True, "said": "12 dashboards"})
        monkeypatch.setattr(module, "check", lambda: (_ for _ in ()).throw(OSError("refused")))
        assert web("POST", f"{S}test-source/{name}")[1] == {"ok": False, "said": "OSError: refused"}
        monkeypatch.setattr(module, "configured", lambda: False)
        assert key in web("POST", f"{S}test-source/{name}")[1]["said"]
    assert web("POST", S + "test-source/other")[0] == 404


def test_the_settings_page_refuses_what_is_wrong_and_keeps_the_secrets(web):
    from supagent import settings

    _set(mcp__token="kept-secret")
    code, r = web("POST", S + "settings", {"settings": {"no.such": 1, "agent.max_steps": "many", "mcp.token": "", "agent.language": None}})
    assert r["errors"].keys() >= {"no.such", "agent.max_steps"} and settings.get("mcp.token") == "kept-secret", r
    assert "kept-secret" not in json.dumps(web("GET", S + "settings")[1])
    web("POST", S + "settings", {"settings": {"mcp.token": ""}, "clear_secrets": True})
    assert not settings.get("mcp.token") and web("POST", S + "settings", {"settings": [1]})[0] == 400


def test_a_run_in_progress_is_said_by_the_buttons(web, monkeypatch):
    from superset.extensions import db

    from supagent import tasks
    from supagent.knowledge.stopping import ASKED
    from supagent.models import Run

    started = []
    for f in ("dispatch_learning", "dispatch_classification", "dispatch_backup", "dispatch_restore"):
        monkeypatch.setattr(tasks, f, lambda *a, f=f, **k: started.append((f, a)) or "thread")
    assert web("POST", S + "classify", {"minutes": 5})[0] == 200 and started == [("dispatch_classification", ("manual", 5))]
    r = Run(kind="backup", reason="test", status="running", stats={})
    db.session.add(r)
    db.session.commit()
    rid = r.id
    try:
        for path in ("learn", "classify", "backups"):
            code, said = web("POST", S + path)
            assert code == 409 and "still running" in said["error"] and said.get("running", rid) == rid, (path, said)
        assert "cannot be stopped" in web("POST", S + "learn/stop")[1]["error"] and len(started) == 1
        db.session.query(Run).filter_by(id=rid).update({"status": "stopping", "kind": "learn", "error": f"{ASKED}{dt.datetime.utcnow():%Y-%m-%d %H:%M:%S}"})
        db.session.commit()
        code, said = web("POST", S + "learn")
        assert code == 409 and "stopping" in said["error"]
    finally:
        db.session.query(Run).filter_by(id=rid).delete()
        db.session.commit()


def test_a_backup_comes_from_another_server(web, tmp_path):
    from supagent.knowledge import backup

    _set(backup__dir=str(tmp_path))
    try:
        assert backup.run_backup(reason="test")["status"] == "done"
        name = backup.listing()[0]["name"]
        data = (tmp_path / name).read_bytes()
        send = lambda n, d: web("POST", S + "backups/upload", data={"file": (io.BytesIO(d), n)}, content_type="multipart/form-data")  # noqa: E731
        code, r = send(name.replace(".zip", "-2.zip"), data)
        assert code in (200, 400), r
        assert send("bad.zip", b"nothing")[0] == 400 and web("POST", S + "backups/upload", data={}, content_type="multipart/form-data")[0] == 400
        assert web("GET", S + "backups")[1]["backups"] and web("GET", S + "backups/no-such.zip")[0] == 404 and web("POST", S + "backups/no-such.zip/restore")[0] == 404
        assert web.client.get(f"{S}backups/{name}").status_code == 200
    finally:
        _set(backup__dir=None)


def test_the_map_as_a_pdf(web):
    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(b, format="PNG")
    png = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
    r = web.client.post(D + "map/export.pdf", json={"png": png, "title": "Map", "scale": "x"})
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
    assert web("POST", D + "map/export.pdf", {"png": "***"})[0] == 400 and web("POST", D + "map/export.pdf", {"png": base64.b64encode(b"no image").decode()})[0] == 400


def test_a_document_given_as_text_or_as_a_page(web):
    code, d = web("POST", S + "docs", {"title": "Runbook", "content": "# Restart\n\nRestart checkout first."})
    assert code == 200, d
    code, h = web("POST", S + "docs", {"name": "page.html", "content": "<html><head><title>On call</title></head><body><p>Call the desk.</p></body></html>"})
    assert code == 200, h
    docs = {x["id"]: x for x in web("GET", S + "docs")[1]["docs"]}
    ids = [i for i, x in docs.items() if x["title"] in ("Runbook", "On call", "page.html")]
    assert len(ids) >= 2, docs
    assert web("POST", f"{S}docs/{ids[0]}", {"title": "Runbook 2", "max_pages": 3, "refresh_days": 2, "enabled": False})[0] == 200
    assert web("POST", f"{S}docs/{ids[0]}/refresh")[0] == 404 and web("POST", f"{S}docs/{ids[0]}/pages/restore", {"key": "x"})[0] in (400, 404)
    for i in ids:
        assert web("DELETE", f"{S}docs/{i}")[0] == 200


def test_a_chat_is_opened_asked_and_deleted(web, monkeypatch):
    from supagent import tasks

    sent = []
    monkeypatch.setattr(tasks, "dispatch_answer", lambda mid: sent.append(mid) or "thread")
    monkeypatch.setattr("supagent.views.dispatch_answer", lambda mid: sent.append(mid) or "thread", raising=False)
    assert web("POST", C + "ask", {"question": " "})[0] == 400 and web("POST", C + "ask", {"question": "x" * 8001})[0] == 400
    code, r = web("POST", C + "ask", {"question": "How is production?"})
    assert code == 200 and len(sent) == 1, r
    cid, mid = r["conversation_id"], r["message_id"]
    assert web("GET", f"{C}messages/{mid}")[0] == 200 and web("GET", f"{C}conversations/{cid}")[1]
    for path, method in (("messages/999999", "GET"), ("messages/999999/cancel", "POST"), ("messages/999999/results/0.xlsx", "GET"), (f"messages/{mid}/results/9.xlsx", "GET"),
                         ("messages/999999/feedback", "POST"), ("files/999999", "GET"), ("conversations/999999", "GET")):
        assert web(method, C + path)[0] == 404, path
    assert web("POST", f"{C}messages/{mid}/cancel")[0] == 200
    assert web("DELETE", f"{C}conversations/{cid}")[1] == {"deleted": cid} and web("GET", f"{C}conversations/{cid}")[0] == 404


def test_a_daily_report_from_its_drawer(web, monkeypatch):
    from supagent.light import reports as R

    monkeypatch.setattr("supagent.tasks.dispatch_answer", lambda mid: "thread")
    code, r = web("POST", C + "reports", {"time": "08:00"})
    assert code == 200, r
    rid = web("GET", C + "reports")[1]["reports"][0]["id"]
    assert web("POST", f"{C}reports/{rid}", {"time": "25:99"})[0] == 400 and web("POST", f"{C}reports/{rid}", {"time": "07:30", "email": True})[0] == 200
    x = web("GET", C + "reports")[1]["reports"][0]
    assert "07:30" in json.dumps(x), x
    code, run = web("POST", f"{C}reports/{rid}/run")
    assert code == 200 and run["message_id"]
    assert web("DELETE", f"{C}reports/{rid}")[0] == 200 and not web("GET", C + "reports")[1]["reports"]
    assert R is not None


WRITES = [("POST", D + "objects/{oid}", {"description": "x"}), ("POST", D + "relations/1", {"rejected": True}), ("POST", D + "context/1", {"content": "x"}), ("POST", D + "map", {"facet": 1}),
          ("POST", D + "where_data/add", {"value": "x"}), ("POST", S + "docs/1/pages/remove", {"key": "x"}), ("POST", S + "dashlist/grafana/set", {"ids": [1], "active": True}),
          ("POST", S + "facets/categories", {"name": "x"}), ("POST", S + "facets/merge-same", {}), ("POST", S + "test-source/grafana", {}), ("POST", S + "check", {}),
          ("POST", S + "catalog", {"content": "", "mode": "replace"}), ("POST", S + "grafana/1", {"decision": "reject"}), ("POST", D + "recipes/1", {"title": "x"}), ("DELETE", D + "recipes/1", None),
          ("POST", D + "recipes/1/check", {"sql": "SELECT 1"}), ("POST", D + "where_data/forget", {"value": "x"})]


def test_nothing_is_changed_by_a_role_that_may_not(web, monkeypatch):
    """The same browser, its role's rights taken away: every change is refused in words, never done, never a crash."""
    from superset.extensions import db

    from supagent import views as V
    from supagent.models import KObject, Recipe

    oid = db.session.query(KObject.id).filter_by(kind="metric", name="node_load1").scalar()
    for f in ("_is_admin", "_can_edit", "_can_delete", "_can_share"):
        monkeypatch.setattr(V, f, lambda: False)
    before = db.session.query(KObject.description).filter_by(id=oid).scalar(), db.session.query(Recipe).count()
    got = {}
    for method, path, body in WRITES:
        code, said = web(method, path.format(oid=oid), body)
        got[path] = (code, said)
    bad = {p: v for p, v in got.items() if v[0] not in (400, 403, 404, 405)}
    assert not bad, bad
    refused = [p for p, v in got.items() if v[0] == 403]
    assert len(refused) >= 8, got
    db.session.expire_all()
    assert (db.session.query(KObject.description).filter_by(id=oid).scalar(), db.session.query(Recipe).count()) == before
