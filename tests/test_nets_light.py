"""The light mode, each of its safety nets failing once (tests/nets.py): a question, the pages, the report, the first learning."""
from __future__ import annotations

import pytest

from conftest import login
from nets import Nets
from test_light_mode import _set
from test_platform_learned import learn, learned, patch, platform  # noqa: F401

QUESTIONS = ["How is production?", "Is anything unusual?", "Shop overview", "What is the load of srv-3?", "Requests of checkout yesterday compared with last week", "errors in the logs of checkout",
             "Which dashboards do you know?", "What does http_requests_total measure?", "What do we know about srv-3?", "Send me the production report every day at 8:00", "hello"]


def _said(lost):
    return "\n".join(f"{a}\n    {b}" for a, b in lost)


@pytest.fixture()
def answers(learned, monkeypatch):  # noqa: F811
    """answer(question): computed as a worker does, its LLM played (it says nothing useful)."""
    from superset.extensions import db, security_manager as sm

    from supagent import llm, runner
    from supagent.models import Conversation, Message

    monkeypatch.setattr(llm.LLM, "chat", lambda self, *a, **k: {"role": "assistant", "content": "Nothing else to say."})
    monkeypatch.setattr(llm.LLM, "model", property(lambda self: "played"))
    uid = sm.find_user(username="admin").id

    def answer(question, chat=None):
        db.session.rollback()
        if chat is None:
            c = Conversation(user_id=uid, title=question[:120])
            db.session.add(c)
            db.session.commit()
            chat = c.id
        db.session.add(Message(conversation_id=chat, role="user", content=question, status="done"))
        a = Message(conversation_id=chat, role="assistant", content="", status="pending")
        db.session.add(a)
        db.session.commit()
        mid = a.id
        runner.run_answer(mid)
        db.session.expire_all()
        m = db.session.get(Message, mid)
        return m.status, m.content or "", chat

    return answer


def test_every_question(answers):
    chats = {}

    def run():
        for q in QUESTIONS:
            status, text, chats[q] = answers(q)
            if (status, text) != ("cancelled", "(stopped)") and (status not in ("done", "error") or not text.strip() or (status == "error" and "on purpose" not in text)):
                raise AssertionError(f"{q}: {status}: {text[:300]}")
        for q in ("and yesterday?", "why?", "only for checkout"):
            status, text, _ = answers(q, chats["Shop overview"])
            if status not in ("done", "error", "cancelled") or not text.strip():
                raise AssertionError(f"{q}: {status}: {text[:300]}")

    with Nets() as n:
        lost = n.trip(run, 8)
    status, text, _ = answers("How is production?")
    assert status == "done" and "panels" in text, text                              # nothing of it remains
    assert len(n.done) > 25 and not lost, _said(lost)


PAGES = ["/supagent/api/now", "/supagent/api/prepare", "/supagent/api/map", "/supagent/api/map/find?q=srv", "/supagent/api/map/find?q=checkout+errors", "/supagent/api/map/doc", "/supagent/api/map/doc?id=board:grafana:shop",
         "/supagent/api/map/doc.md", "/supagent/api/reports", "/supagent/api/conversations", "/supagent/admin/api/status", "/supagent/admin/api/settings", "/supagent/admin/api/boards", "/supagent/admin/api/runs",
         "/supagent/admin/api/check", "/supagent/admin/api/usage", "/supagent/admin/api/dashlist", "/supagent/", "/supagent/map"]


def test_every_page(learned, app):  # noqa: F811
    from flask import g

    for key in ("_login_user", "user"):
        if hasattr(g, key):
            delattr(g, key)
    c = app.test_client()
    login(c, "admin")
    made = {r.rule: "GET" if "GET" in r.methods else "POST" for r in app.url_map.iter_rules() if r.rule.startswith("/supagent")}
    methods = {p: made.get(p.split("?")[0], "GET") for p in PAGES}
    first = {p: c.open(p, method=methods[p], json={} if methods[p] == "POST" else None).status_code for p in PAGES}
    assert set(first.values()) <= {200, 302, 404} and list(first.values()).count(200) >= 14, first

    def run():
        bad = {}
        for p in PAGES:
            r = c.open(p, method=methods[p], json={} if methods[p] == "POST" else None)
            if r.status_code != first[p] and r.status_code != 403:        # (who one is could not be read: refused, never let in)
                bad[p] = (r.status_code, r.get_data(as_text=True)[:300])
        if bad:
            raise AssertionError(str(bad))

    with Nets() as n:
        lost = n.trip(run, 8)
    assert len(n.done) > 40 and not lost, _said(lost)


def test_the_first_learning(learned):  # noqa: F811
    def run():
        row, steps = learn()
        if row.status not in ("done", "partial", "error", "stopped") or not row.finished_at:
            raise AssertionError(f"{row.status}")

    with Nets() as n:
        lost = n.trip(run, 8)
    row, _ = learn()
    assert row.status == "done", [s for s in row.stats["steps"] if s.get("error")]    # and the next one is right again
    assert len(n.done) > 40 and not lost, _said(lost)
    _set(light__status_boards=["Shop overview"])
