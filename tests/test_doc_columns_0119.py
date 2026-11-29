"""(0.11.9) The hourly tick and a reading load only the columns they need: due_docs() no longer loads every web
document's text and pages, _read_by_another reads only the other documents' addresses, and a deleted document's
pieces mark (and its read-again mark) goes with it."""
from __future__ import annotations

import sqlalchemy as sa


def _drop(db, ids):
    from supagent.knowledge import docs as D
    from supagent.knowledge import index as I
    from supagent.models import Doc, Meta

    db.session.rollback()
    for i in ids:
        for key in (D.AGAIN_KEY.format(i), D.READ_LOG_KEY.format(i), I.DOC_PIECES.format(i)):
            row = db.session.get(Meta, key)
            if row is not None:
                db.session.delete(row)
        row = db.session.get(Doc, i)
        if row is not None:
            db.session.delete(row)
    db.session.commit()


def test_due_docs_does_not_load_the_texts(ctx):
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    docs = [Doc(kind="url", url=f"https://site.example/due{i}", title=f"d{i}", enabled=True,
                content="x" * 100_000, pages=[{"url": f"https://site.example/due{i}", "title": "t", "chars": 1}])
            for i in range(2)]
    db.session.add_all(docs)
    db.session.commit()
    ids = [d.id for d in docs]
    try:
        db.session.expunge_all()
        due = [d for d in D.due_docs() if d.id in ids]
        assert len(due) == 2
        for d in due:
            unloaded = sa.inspect(d).unloaded
            assert "content" in unloaded and "pages" in unloaded
    finally:
        _drop(db, ids)


def test_read_by_another_reads_only_addresses(ctx):
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    def pg(*n):
        return [{"url": f"https://site.example/p{i}", "title": "t", "chars": 1} for i in n]

    docs = [Doc(kind="url", url="https://site.example/a", title="a", enabled=True, content="x" * 5000, pages=pg(1, 2)),
            Doc(kind="url", url="https://site.example/b", title="b", enabled=True, content="x" * 5000, pages=pg(2, 3)),
            Doc(kind="url", url="https://site.example/c", title="c", enabled=True, content="x" * 5000, pages=[])]
    db.session.add_all(docs)
    db.session.commit()
    ids = [d.id for d in docs]
    doc3 = docs[2]
    found = [(f"https://site.example/p{i}", f"t{i}", "text") for i in (1, 2, 3, 4, 5)]
    seen: list[str] = []

    def spy(conn, cursor, statement, *a):
        seen.append(statement)

    try:
        sa.event.listen(db.engine, "before_cursor_execute", spy)
        try:
            kept, left = D._read_by_another(doc3, "web", found)
        finally:
            sa.event.remove(db.engine, "before_cursor_execute", spy)
        assert [f[0] for f in kept] == ["https://site.example/p4", "https://site.example/p5"]
        assert left == 3
        docs_selects = [s for s in seen if s.lstrip().upper().startswith("SELECT") and "FROM supagent_doc" in s]
        assert docs_selects
        assert not [s for s in docs_selects if "content" in s.lower()]
    finally:
        _drop(db, ids)


def test_read_by_another_keeps_the_first_page_of_a_wholly_held_document(ctx):
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    one = Doc(kind="url", url="https://site.example/a", title="a", enabled=True,
              pages=[{"url": "https://site.example/p1"}, {"url": "https://site.example/p2"}])
    two = Doc(kind="url", url="https://site.example/b", title="b", enabled=True)
    db.session.add_all([one, two])
    db.session.commit()
    ids = [one.id, two.id]
    try:
        found = [("https://site.example/p1", "t", "x"), ("https://site.example/p2", "t", "y")]
        kept, left = D._read_by_another(two, "web", found)
        assert kept == found[:1] and left == 1
    finally:
        _drop(db, ids)


def test_delete_takes_the_pieces_mark(app):
    from superset.extensions import db

    from conftest import login
    from supagent.knowledge import docs as D
    from supagent.knowledge import index as I
    from supagent.models import Doc, Meta

    with app.app_context():
        d = Doc(kind="url", url="https://site.example/del", title="del", enabled=True)
        db.session.add(d)
        db.session.commit()
        did = d.id
        db.session.add_all([Meta(key=I.DOC_PIECES.format(did), value="h"),
                            Meta(key=D.AGAIN_KEY.format(did), value="1")])
        db.session.commit()
        db.session.remove()
    try:
        c = app.test_client()
        login(c, "admin")
        r = c.delete(f"/supagent/admin/api/docs/{did}")
        assert r.status_code == 200
        with app.app_context():
            assert db.session.get(Doc, did) is None
            assert db.session.get(Meta, I.DOC_PIECES.format(did)) is None
            assert db.session.get(Meta, D.AGAIN_KEY.format(did)) is None
            db.session.remove()
    finally:
        with app.app_context():
            _drop(db, [did])
            db.session.remove()
