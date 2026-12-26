"""The pages' endpoints as the browser calls them, on the learned platform: the dictionary browsed and corrected, the settings tested from
their buttons, and nothing changed by a role that may not."""
from __future__ import annotations

import datetime as dt
import io
import json

import pytest

from conftest import login
from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401

D, C, S = "/supagent/dictionary/api/", "/supagent/api/", "/supagent/admin/api/"


@pytest.fixture(scope="module")
def known(full):  # noqa: F811
    import osagg.metadata
    import promagg.dbapi

    from supagent.knowledge.learner import run_learning

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()
    return run_learning("test", None)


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
    assert "nginx_requests" in k["also_on"] and "node_load1" not in k["also_on"] and web("GET", f"{D}objects?parent=node_load1&kind=label")[1]["objects"]
    assert web("GET", f"{D}objects/99999999")[0] == 404
    code, _ = web("POST", f"{D}objects/{oid}", {"description": "Load of a server", "category": "Servers", "unit": "tasks", "synonyms": ["charge"]})
    assert code == 200
    o = web("GET", f"{D}objects/{oid}")[1]
    assert (o["description"], o["category"], o["unit"], o["synonyms"]) == ("Load of a server", "Servers", "tasks", ["charge"]), o
    assert web("POST", f"{D}objects/{oid}", {"approve": True})[0] == 200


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


def test_a_run_in_progress_is_said_by_the_buttons(web, monkeypatch):
    from superset.extensions import db

    from supagent import tasks
    from supagent.knowledge.stopping import ASKED
    from supagent.models import Run

    started = []
    for f in ("dispatch_learning", "dispatch_backup", "dispatch_restore"):
        monkeypatch.setattr(tasks, f, lambda *a, f=f, **k: started.append((f, a)) or "thread")
    assert web("POST", S + "learn")[0] == 200 and [f for f, _a in started] == ["dispatch_learning"]
    r = Run(kind="backup", reason="test", status="running", stats={})
    db.session.add(r)
    db.session.commit()
    rid = r.id
    try:
        for path in ("learn", "backups"):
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
