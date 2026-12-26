"""What an answer leaves for the page: the files its tools wrote, the rows of its queries, a title for each, the last try only; and an
answer whose user is gone, stopped, or whose report cannot be closed."""
from __future__ import annotations

import datetime as dt




def test_an_answer_whose_user_is_gone_and_one_already_taken(ctx):
    from superset.extensions import db

    from supagent import runner as R
    from supagent.models import Conversation, Message

    c = Conversation(user_id=999999, title="x")
    db.session.add(c)
    db.session.flush()
    m = Message(conversation_id=c.id, role="assistant", status="pending", content="")
    db.session.add(m)
    db.session.commit()
    mid = m.id
    assert R.run_answer(mid) is True and R.run_answer(mid) is False and R.run_answer(999999) is False
    db.session.expire_all()
    assert "no longer exists" in db.session.get(Message, mid).content and db.session.get(Message, mid).finished_at <= dt.datetime.utcnow()
    db.session.query(Message).filter_by(id=mid).delete()
    db.session.query(Conversation).filter_by(id=c.id).delete()
    db.session.commit()
