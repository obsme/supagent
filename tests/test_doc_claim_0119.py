"""(0.11.9) A document is read by one process at a time: a reading claims it with one conditional UPDATE (status
"reading", committed) that a reading under way (a "reading" younger than READING_HOURS) refuses, so that a second
Read again, or the hourly tick, never reads it at the same time. A change asking for a new reading during a reading
(a new address, a sign-in) is kept and read right after the running reading instead of being lost."""
from __future__ import annotations

import datetime as dt

import pytest


@pytest.fixture()
def reads(monkeypatch):
    from supagent.knowledge import docs as D

    calls: list[int] = []

    def fake(doc, sign):
        calls.append(doc.id)
        return [], "t", 0

    monkeypatch.setattr(D, "_read_web", fake)
    return calls


def _doc(db, **kw):
    from supagent.models import Doc

    d = Doc(kind="url", url="https://site.example/claim", title="claim", enabled=True, **kw)
    db.session.add(d)
    db.session.commit()
    return d


def _drop(db, doc_id):
    from supagent.knowledge import docs as D
    from supagent.models import Doc, Meta

    db.session.rollback()
    for model, key in ((Doc, doc_id), (Meta, D.AGAIN_KEY.format(doc_id)), (Meta, D.READ_LOG_KEY.format(doc_id))):
        row = db.session.get(model, key)
        if row is not None:
            db.session.delete(row)
    db.session.commit()


def test_a_document_being_read_is_not_read_again(ctx, reads):
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow())
    try:
        out = D.refresh(d)
        assert out == {"id": d.id, "status": "busy", "reader": D.reader_of(d), "pages": 0, "skipped": 0,
                       "changed": False, "error": None}
        assert reads == []
        assert d.status == D.READING                     # the other process's claim left as it is
    finally:
        _drop(db, d.id)


def test_a_dead_reading_is_claimed(ctx, reads):
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow() - dt.timedelta(hours=7))
    try:
        out = D.refresh(d)
        assert reads == [d.id] and out["status"] == "ok" and d.status == "ok"
    finally:
        _drop(db, d.id)


def test_two_claims_one_wins(ctx):
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc(db, status="ok", fetched_at=dt.datetime.utcnow() - dt.timedelta(days=30))
    try:
        assert D.claim(d.id) is True
        assert D.claim(d.id) is False
        db.session.refresh(d)
        assert D.reading_now(d)
    finally:
        _drop(db, d.id)


def test_a_claim_takes_a_reading_without_a_time(ctx):
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc(db, status=D.READING, fetched_at=None)
    try:
        assert D.claim(d.id) is True
    finally:
        _drop(db, d.id)


def test_a_change_during_a_reading_is_read_after_it(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Meta

    d = _doc(db, status="ok", fetched_at=dt.datetime.utcnow() - dt.timedelta(days=30))
    calls: list[int] = []

    def fake(doc, sign):
        calls.append(doc.id)
        if len(calls) == 1:
            assert D.reading_now(doc)
            D.ask_again(doc.id)                          # a save with a new address while it is read
        return [], "t", 0

    monkeypatch.setattr(D, "_read_web", fake)
    try:
        out = D.refresh(d)
        assert calls == [d.id, d.id] and out["status"] == "ok"
        assert db.session.get(Meta, D.AGAIN_KEY.format(d.id)) is None
    finally:
        _drop(db, d.id)


def test_an_ask_during_the_second_reading_makes_the_document_due(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc(db, status="ok", fetched_at=dt.datetime.utcnow() - dt.timedelta(days=30))
    other = _doc(db, status="ok", fetched_at=dt.datetime.utcnow())
    calls: list[int] = []

    def fake(doc, sign):
        calls.append(doc.id)
        D.ask_again(doc.id)                              # a change during the first reading, another during the second
        return [], "t", 0

    monkeypatch.setattr(D, "_read_web", fake)
    try:
        D.refresh(d)
        assert calls == [d.id, d.id]                     # one more reading per call, no more
        assert d.fetched_at > dt.datetime.utcnow() - dt.timedelta(minutes=1)   # just read: due only by its ask
        due = [x.id for x in D.due_docs()]
        assert d.id in due and other.id not in due
        D.claim(d.id)
        assert d.id not in [x.id for x in D.due_docs()]  # being read now: left to that reading
    finally:
        _drop(db, d.id)
        _drop(db, other.id)


def test_a_reading_asked_again_before_it_starts_is_read_once(ctx, reads):
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Meta

    d = _doc(db, status="ok", fetched_at=dt.datetime.utcnow() - dt.timedelta(days=30))
    try:
        D.ask_again(d.id)                                # asked while another reading was ending: this one reads it
        D.refresh(d)
        assert reads == [d.id] and db.session.get(Meta, D.AGAIN_KEY.format(d.id)) is None
    finally:
        _drop(db, d.id)


def test_a_document_deleted_before_its_claim_is_said_deleted(ctx, reads, monkeypatch):
    """The claim changed no row because the document was deleted (a Delete between the tick's query and its claim):
    said deleted, as a reading that met the deletion says it."""
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    d = _doc(db, status="ok", fetched_at=dt.datetime.utcnow() - dt.timedelta(days=30))
    doc_id, reader = d.id, D.reader_of(d)

    def deleted(i):
        db.session.execute(Doc.__table__.delete().where(Doc.__table__.c.id == i))
        db.session.commit()
        return False

    monkeypatch.setattr(D, "claim", deleted)
    try:
        assert D.refresh(d) == {"id": doc_id, "status": "deleted", "reader": reader, "pages": 0, "skipped": 0,
                                "changed": False, "error": None}
        assert reads == []
    finally:
        _drop(db, doc_id)


def test_two_asks_at_once_are_one_ask(ctx, monkeypatch):
    """Two requests ask at the same moment: the second one's insert meets the first one's row (IntegrityError):
    asked all the same, the session usable after."""
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc, Meta

    doc_id = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow()).id
    key = D.AGAIN_KEY.format(doc_id)
    try:
        db.session.add(Meta(key=key, value="first"))       # the other request's row, committed first
        db.session.commit()
        db.session.expunge_all()
        real_get = db.session.get
        monkeypatch.setattr(db.session, "get", lambda m, k, *a, **kw: None if (m, k) == (Meta, key)
                            else real_get(m, k, *a, **kw))   # looked at before the other request's row was there
        D.ask_again(doc_id)
        monkeypatch.undo()
        assert db.session.get(Meta, key) is not None
        assert db.session.get(Doc, doc_id) is not None   # the session rolled back, usable
    finally:
        monkeypatch.undo()
        _drop(db, doc_id)


@pytest.fixture()
def dispatched(monkeypatch):
    from supagent import tasks

    calls: list[int] = []
    monkeypatch.setattr(tasks, "dispatch_doc", lambda i: (calls.append(i), "thread")[1])
    return calls


def test_read_again_answers_busy(app, dispatched):
    from superset.extensions import db

    from conftest import login
    from supagent.knowledge import docs as D
    from supagent.models import Meta

    with app.app_context():
        busy = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow()).id
        idle = _doc(db, status="ok", fetched_at=dt.datetime.utcnow()).id
        db.session.remove()
    try:
        c = app.test_client()
        login(c, "admin")
        r = c.post(f"/supagent/admin/api/docs/{busy}/refresh")
        assert r.status_code == 409 and r.get_json()["busy"] is True
        assert r.get_json()["error"] == "this document is being read now: that reading reads its pages as they are now"
        assert dispatched == []
        with app.app_context():                          # nothing changed: no reading asked after that one
            assert db.session.get(Meta, D.AGAIN_KEY.format(busy)) is None
            db.session.remove()
        r = c.post(f"/supagent/admin/api/docs/{idle}/refresh")
        assert r.status_code == 200 and r.get_json() == {"refreshing": idle} and dispatched == [idle]
    finally:
        with app.app_context():
            _drop(db, busy)
            _drop(db, idle)
            db.session.remove()


def test_a_save_during_a_reading_is_read_after_it(app, dispatched, monkeypatch):
    from superset.extensions import db

    from conftest import login
    from supagent.knowledge import docs as D
    from supagent.models import Meta

    monkeypatch.setattr(D, "check_url", lambda url: None)
    with app.app_context():
        busy = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow()).id
        db.session.remove()
    try:
        c = app.test_client()
        login(c, "admin")
        r = c.post(f"/supagent/admin/api/docs/{busy}", json={"url": "https://site.example/claim/moved"})
        assert r.status_code == 200 and r.get_json()["read_after_current"] is True
        assert dispatched == []
        with app.app_context():
            assert db.session.get(Meta, D.AGAIN_KEY.format(busy)) is not None
            db.session.remove()
    finally:
        with app.app_context():
            _drop(db, busy)
            db.session.remove()


def test_delete_during_a_reading_still_deletes(app):
    from superset.extensions import db

    from conftest import login
    from supagent.knowledge import docs as D
    from supagent.models import Doc

    with app.app_context():
        busy = _doc(db, status=D.READING, fetched_at=dt.datetime.utcnow()).id
        db.session.remove()
    try:
        c = app.test_client()
        login(c, "admin")
        r = c.delete(f"/supagent/admin/api/docs/{busy}")
        assert r.status_code == 200 and r.get_json() == {"deleted": busy}
        with app.app_context():
            assert db.session.get(Doc, busy) is None
            db.session.remove()
    finally:
        with app.app_context():
            _drop(db, busy)
            db.session.remove()
