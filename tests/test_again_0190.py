"""(0.19.0) An answer whose process died: begun again by itself while it is young, said lost afterwards; never two answers, never a chat that waits for nothing."""
from __future__ import annotations

import datetime as dt
import time

import pytest

from test_endpoints_whole import known, web  # noqa: F401
from test_learning_whole import full  # noqa: F401
from test_pages_whole import rows  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401

C = "/supagent/api/"


def _get(mid):
    from superset import db

    from supagent.models import Message

    db.session.expire_all()
    return db.session.get(Message, mid)


@pytest.fixture
def sent(monkeypatch):
    from supagent import tasks

    out: list[int] = []
    monkeypatch.setattr(tasks, "dispatch_answer", lambda mid: out.append(mid) or "thread")
    return out


def _running(rows, age=20, silent=20, **kw):  # noqa: F811
    from supagent.models import Conversation, Message

    now = dt.datetime.utcnow()
    c = rows(Conversation(user_id=1, title="t"))
    return c, rows(Message(conversation_id=c, role="assistant", status="running", content="half", steps=[{"tool": "plan"}], created_at=now - dt.timedelta(seconds=age), updated_at=now - dt.timedelta(seconds=silent), **kw))


def test_a_young_answer_is_begun_again_once(web, rows, sent, monkeypatch):  # noqa: F811
    from supagent import views

    _c, m = _running(rows)
    assert web("GET", f"{C}messages/{m}")[1]["status"] == "running" and sent == []                  # first seen: nothing says yet that it is dead
    real = time.monotonic
    monkeypatch.setattr(views.time, "monotonic", lambda: real() + 80)
    assert web("GET", f"{C}messages/{m}")[1]["status"] == "pending" and sent == [m]
    assert _get(m).content == "" and _get(m).steps == []
    web("GET", f"{C}messages/{m}")
    assert sent == [m]                                          # (it waits for a process: not given twice)


def test_a_question_that_kills_its_process_is_not_given_to_a_third_one(web, rows, sent, monkeypatch):  # noqa: F811
    from superset import db

    from supagent import views
    from supagent.models import Message

    _c, m = _running(rows)
    now, real = [0.0], time.monotonic
    monkeypatch.setattr(views.time, "monotonic", lambda: real() + now[0])
    web("GET", f"{C}messages/{m}")
    now[0] = 80
    again = web("GET", f"{C}messages/{m}")[1]
    assert again["status"] == "pending" and again["finished_at"] is None and sent == [m]             # (the page never shows an end that is not one)
    db.session.query(Message).filter(Message.id == m).update({"status": "running", "updated_at": dt.datetime.utcnow()})
    db.session.commit()                                         # the second process takes it, and dies too
    web("GET", f"{C}messages/{m}")
    now[0] = 160
    said = web("GET", f"{C}messages/{m}")[1]
    assert said["status"] == "error" and "stopped twice" in said["content"] and said["finished_at"] and sent == [m]


def test_one_that_says_it_is_alive_is_left_alone(web, rows, sent, monkeypatch):  # noqa: F811
    from superset import db

    from supagent import views
    from supagent.models import Message

    _c, m = _running(rows, silent=60)
    web("GET", f"{C}messages/{m}")
    db.session.query(Message).filter(Message.id == m).update({"updated_at": dt.datetime.utcnow()})
    db.session.commit()
    real = time.monotonic
    monkeypatch.setattr(views.time, "monotonic", lambda: real() + 80)
    assert web("GET", f"{C}messages/{m}")[1]["status"] == "running" and sent == []


def test_an_old_one_is_said_lost(web, rows, sent, monkeypatch):  # noqa: F811
    from supagent import views

    _c, m = _running(rows, age=200, silent=100)
    web("GET", f"{C}messages/{m}")
    real = time.monotonic
    monkeypatch.setattr(views.time, "monotonic", lambda: real() + 80)
    said = web("GET", f"{C}messages/{m}")[1]
    assert said["status"] == "error" and "This answer was lost" in said["content"] and sent == []


def test_a_report_nobody_looks_at_is_made_again_by_the_tick(web, rows, sent):  # noqa: F811
    from superset import db

    from supagent.light import reports
    from supagent.models import Message, Report
    from supagent.runner import recover

    c, m = _running(rows, age=400, silent=200)
    r = rows(Report(user_id=1, title="Every morning", hour=8, minute=0, conversation_id=c, last_status="running", last_at=dt.datetime.utcnow()))
    _c2, fresh = _running(rows, age=60, silent=10)
    assert recover() == 1 and sent == [m] and _get(m).status == "pending" and reports.of_message(_get(m)) == r and _get(fresh).status == "running"
    old = dt.datetime.utcnow() - dt.timedelta(minutes=20)
    db.session.query(Message).filter(Message.id == m).update({"status": "running", "created_at": old, "updated_at": old})
    db.session.commit()
    recover()
    assert _get(m).status == "error" and sent == [m]
    row = db.session.get(Report, r)
    db.session.refresh(row)
    assert row.last_status == "error" and "stopped" in row.last_error


def test_the_sign_is_written_while_the_answer_waits(web, rows, monkeypatch):  # noqa: F811
    from supagent import runner

    _c, m = _running(rows, silent=60)
    before = _get(m).updated_at
    monkeypatch.setattr(runner, "SIGN_S", 0.05)
    with runner.alive(m):
        for _ in range(60):
            time.sleep(0.05)
            if _get(m).updated_at != before:
                break
    assert _get(m).updated_at > before
