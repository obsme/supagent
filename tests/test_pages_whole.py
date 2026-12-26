"""The pages' changes, each with every answer a person may give: the dashboards read or not,
a chat whose worker is gone, a backup that cannot be written."""
from __future__ import annotations

import datetime as dt

import pytest

from test_endpoints_whole import C, S, web  # noqa: F401
from test_learning_whole import full  # noqa: F401
from test_endpoints_whole import known  # noqa: F401
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401


@pytest.fixture()
def rows(web):  # noqa: F811
    """add(obj) -> its id; all of them removed after."""
    from superset.extensions import db

    made = []

    def add(obj):
        db.session.add(obj)
        db.session.commit()
        made.append((type(obj), obj.id))
        return obj.id

    yield add
    db.session.rollback()
    db.session.expire_all()
    for model, i in reversed(made):
        db.session.query(model).filter(model.id == i).delete(synchronize_session=False)
    db.session.commit()


def _get(model, i):
    from superset.extensions import db

    db.session.expire_all()
    return db.session.get(model, i)


def test_the_dashboards_read_or_not(web, rows, monkeypatch):  # noqa: F811
    from supagent import dashlist as L, tasks
    from supagent.models import DashItem

    i = rows(DashItem(source="osd", kind="visualization", ref="zzv", title="Errors", active=True))
    post = lambda how, **b: web("POST", f"{S}dashlist/osd/{how}", b)  # noqa: E731
    monkeypatch.setattr(tasks, "dispatch_dash", lambda *a: "sent")
    assert post("set", ids=["x"], active=True)[0] == 400 and post("set", ids=[i])[0] == 400 and "list it again" in post("set", ids=[999999], active=True)[1]["error"]
    assert post("set", ids=[i], active=False)[0] == 200 and _get(DashItem, i).active is False
    assert post("matching", active=True, q="errors", kind="visualization")[0] == 200 and _get(DashItem, i).active is True
    monkeypatch.setattr(L, "configured", lambda s: True)
    monkeypatch.setattr(L, "job", lambda s: {"running": True})
    assert post("list")[1]["listing"] == "already"
    monkeypatch.setattr(L, "job", lambda s: {})
    assert post("list")[1]["listing"] == "sent"
    monkeypatch.setattr(L, "configured", lambda s: False)
    assert "is not set up" in post("list")[1]["error"]


def test_a_chat_whose_worker_is_gone_is_said_so(web, rows, monkeypatch):  # noqa: F811
    from supagent.models import Conversation, Message

    old = dt.datetime.utcnow() - dt.timedelta(hours=9)
    c = rows(Conversation(user_id=1, title="Old"))
    a = rows(Message(conversation_id=c, role="assistant", status="running", created_at=old, updated_at=old))
    b = rows(Message(conversation_id=c, role="assistant", status="cancelling", created_at=old, updated_at=old))
    said = str(web("GET", f"{C}conversations/{c}")[1])
    assert "This answer was lost" in said and _get(Message, b).status == "cancelled" and _get(Message, a).status == "error"
    m = rows(Message(conversation_id=c, role="assistant", status="running", created_at=old, updated_at=old))
    from supagent import tasks

    monkeypatch.setattr(tasks, "dispatch_answer", lambda mid: "thread")
    code, r = web("POST", C + "ask", {"question": "And now?", "conversation_id": c})                  # a lost answer does not hold the chat
    assert code == 200 and _get(Message, m).status == "error", r
    from superset.extensions import db

    db.session.query(Message).filter(Message.conversation_id == c).delete()
    db.session.commit()


def test_chats_found_by_the_store(web, rows, monkeypatch):  # noqa: F811
    from supagent.knowledge import pgstore
    from supagent.models import Conversation

    c = rows(Conversation(user_id=1, title="Old"))

    monkeypatch.setattr(pgstore, "active", lambda: True)
    monkeypatch.setattr(pgstore, "chats", lambda q, me, k=30, min_cos=0.0: [{"conversation_id": i, "message_id": 5, "question": "Errors?", "at": "2026-12-22"} for i in (c, c, 999999)])
    r = web("GET", C + "chats/search?q=errors")[1]
    assert [(x["title"], x["question"]) for x in r["results"]] == [("Old", "Errors?")] and r["by"] == "store"


def test_a_backup_or_a_restore_that_cannot_run(web, monkeypatch):  # noqa: F811
    from supagent.knowledge import backup

    def full_disk(*a, **k):
        raise OSError("no space left on device")

    monkeypatch.setattr(backup, "save_upload", full_disk)
    import io

    r = web.client.post(S + "backups/upload", data={"file": (io.BytesIO(b"x"), "x.zip")}, content_type="multipart/form-data")
    assert r.status_code in (404, 500) and (r.status_code == 404 or "could not be written" in r.get_json()["error"])
    assert web("POST", S + "entries/999999/restore", {"version": 3})[0] == 404 and web("POST", S + "catalog", {"content": ": not yaml ["})[0] == 400
