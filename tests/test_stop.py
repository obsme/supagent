"""Stop: the answer is stopped at once for the user (the chat takes the next question right
away), and the run that was in the middle of a step never writes over it nor learns from it."""

from __future__ import annotations

import json


from conftest import login


def _running(user: str = "alice"):
    from superset.extensions import db, security_manager as sm

    from supagent.models import Conversation, Message

    conv = Conversation(user_id=sm.find_user(username=user).id, title="How many jobs failed?")
    db.session.add(conv)
    db.session.flush()
    db.session.add(Message(conversation_id=conv.id, role="user", content="How many jobs failed?", status="done"))
    answer = Message(conversation_id=conv.id, role="assistant", status="pending", steps=[])
    db.session.add(answer)
    db.session.commit()
    return conv.id, answer.id


def _press_stop(message_id: int) -> None:
    """What the Stop button does, committed while the agent is in the middle of a step."""
    import datetime as dt

    from superset.extensions import db

    from supagent.models import Message

    (db.session.query(Message).filter(Message.id == message_id)
     .update({"status": "cancelled", "content": "(stopped)", "finished_at": dt.datetime.utcnow()},
             synchronize_session=False))
    db.session.commit()


class FakeAgent:
    """Runs one query, then the user presses Stop during the next step (an LLM call)."""
    checks_again = False
    stop = True

    def __init__(self, username, on_step=None, rich_results=False, should_stop=None, **_kw):
        self.on_step, self.should_stop = on_step, should_stop

    def ask(self, question, history=None):
        from supagent.common import Cancelled

        full = json.dumps({"success": True, "columns": [{"name": "n"}], "rows": [{"n": 7}], "row_count": 1})
        trace = [{"tool": "execute_sql", "called": "execute_sql", "status": "done", "seconds": 0.2, "full": full,
                  "args": {"request": {"database_id": 1, "sql": "SELECT COUNT(*) AS n FROM jobs"}}, "result": full}]
        self.on_step(trace)                                   # progress is saved while it runs
        if self.stop:
            _press_stop(self.message_id)
        if self.checks_again and self.should_stop():          # the next step starts: it stops here
            raise Cancelled("stopped by the user")
        return "7 jobs failed.", trace                        # or the step that was running ends

    def close(self):
        pass


def test_stop_frees_the_chat_at_once(app, monkeypatch):
    from superset.extensions import db

    from supagent import tasks
    from supagent.models import Message

    started = []
    monkeypatch.setattr(tasks, "dispatch_answer", lambda message_id: started.append(message_id) or "thread")
    with app.app_context():
        cid, mid = _running()
        db.session.query(Message).filter(Message.id == mid).update({"status": "running"})
        db.session.commit()
    with app.test_client() as c:
        login(c, "alice")
        assert c.post("/supagent/api/ask", json={"question": "and yesterday?", "conversation_id": cid}).status_code == 409
        assert c.post(f"/supagent/api/messages/{mid}/cancel").get_json()["status"] == "cancelled"
        r = c.post("/supagent/api/ask", json={"question": "and yesterday?", "conversation_id": cid})
        assert r.status_code == 200 and started == [r.get_json()["message_id"]]
        m = c.get(f"/supagent/api/messages/{mid}").get_json()
        assert (m["status"], m["content"]) == ("cancelled", "(stopped)")


def test_stop_on_a_finished_answer_keeps_it(app):
    from superset.extensions import db

    from supagent.models import Message

    with app.app_context():
        _cid, mid = _running()
        db.session.query(Message).filter(Message.id == mid).update({"status": "done", "content": "7 jobs failed."})
        db.session.commit()
    with app.test_client() as c:
        login(c, "alice")
        assert c.post(f"/supagent/api/messages/{mid}/cancel").get_json()["status"] == "done"
        assert c.get(f"/supagent/api/messages/{mid}").get_json()["content"] == "7 jobs failed."


def test_old_chats_go_after_chats_keep_days(app):
    """chats.keep_days: the chats nobody used for that long go, with their messages and usage;
    0 (the default) keeps every chat."""
    import datetime as dt

    from superset.extensions import db

    from supagent import runner, settings
    from supagent.models import Conversation, Message, Usage

    with app.app_context():
        old_cid, old_mid = _running()
        new_cid, _new_mid = _running()
        long_ago = dt.datetime.utcnow() - dt.timedelta(days=40)
        for m in db.session.query(Message).filter(Message.conversation_id == old_cid):
            m.created_at = long_ago
        db.session.get(Conversation, old_cid).created_at = long_ago
        db.session.add(Usage(message_id=old_mid, seconds=1.0))
        db.session.commit()
        assert runner.purge_old_chats() == 0                         # 0: every chat is kept
        settings.set_value("chats.keep_days", 30)
        try:
            assert runner.purge_old_chats() == 1
        finally:
            settings.set_value("chats.keep_days", 0)
        assert db.session.get(Conversation, old_cid) is None and db.session.get(Usage, old_mid) is None
        assert db.session.query(Message).filter(Message.conversation_id == old_cid).count() == 0
        assert db.session.get(Conversation, new_cid) is not None
