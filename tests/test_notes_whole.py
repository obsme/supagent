"""The notes as the agent writes, reads, changes and deletes them for a user, each refusal in words; the descriptions given to the
datasets; the user's own chats; and the review of a Context page with everything a person may answer."""
from __future__ import annotations

import pytest

from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401
from test_tools_whole import T, world  # noqa: F401


def test_a_note_from_its_first_to_its_last_day(T, monkeypatch):  # noqa: F811
    from supagent import tools, views

    n = T.add_note("Checkout is restarted on Mondays", title="Restart", tags="ops", day="2026-12-22")["saved"]
    i = n["id"]
    try:
        assert T.read_note(i)["note"]["title"] == "Restart" and "no note 999999" in T.read_note(999999)["error"] and "error" in T.read_note("x")
        r = T.change_note(i, text="Checkout is restarted on Tuesdays", tags="ops, shop", day="", title="Restarts")
        assert r["before"]["title"] == "Restart" and "Tuesdays" in str(r["after"])
        assert "Mondays" not in str(T.change_note(i, add_text="At 6:00.")["after"]) and "At 6:00." in str(T.read_note(i))
        assert "error" not in T.change_note(i, undo=True) and "nothing to change" in T.change_note(i)["error"] and "error" in T.change_note(i, day="not a day") and "error" in T.change_note(999999, title="x")
        assert "error" not in T.change_note(i, personal=True) and "error" not in T.change_note(i, personal=False)
        assert "to_confirm" in T.delete_note(i) and "error" in T.delete_note(999999)
        monkeypatch.setattr(views, "_can_share", lambda *a: False)
        assert "writes notes for yourself only" in T.add_note("x y")["error"]
        own = T.add_note("Only mine", personal=True)["saved"]["id"]
        assert "ask an editor to share it" in T.change_note(own, personal=False)["error"]
        T.delete_note(own, confirmed=True)
        monkeypatch.setattr(tools, "_note_user", lambda: (None, "", False))
        assert "a note is written by a user" in T.add_note("x")["error"]
        monkeypatch.setattr(tools, "_note_user", lambda: 1 / 0)
        assert all("ZeroDivisionError" in x["error"] for x in (T.add_note("x"), T.read_note(i), T.change_note(i, title="x"), T.delete_note(i)))
    finally:
        monkeypatch.undo()
        assert T.delete_note(i, confirmed=True)["deleted"]["id"] == i
    assert "error" in T.add_note("")


def test_the_users_own_chats(T, monkeypatch):  # noqa: F811
    from supagent.knowledge import pgstore

    monkeypatch.setattr(pgstore, "active", lambda: True)
    monkeypatch.setattr(pgstore, "chats", lambda q, uid, k, days=None: [{"question": q, "k": k, "days": days}])
    assert T.search_my_chats("errors", days=7, limit=99) == {"query": "errors", "chats": [{"question": "errors", "k": 12, "days": 7}]}
    monkeypatch.setattr(pgstore, "chats", lambda *a, **k: 1 / 0)
    assert "ZeroDivisionError" in T.search_my_chats("errors")["error"]


def test_the_catalogs_words_on_a_dataset(T, world, monkeypatch, capsys):  # noqa: F811
    from superset.connectors.sqla.models import SqlaTable, TableColumn
    from superset.extensions import db

    ds = db.session.get(SqlaTable, world["ds"])
    if not ds.columns:
        ds.columns = [TableColumn(column_name="app"), TableColumn(column_name="level")]
        db.session.commit()
    monkeypatch.setattr(T, "_catalog", lambda: {"indices": {ds.table_name: {"description": " The shop's logs ", "fields": {"app": {"description": "the application", "label": "Application"}}}, "none": None}})
    T.push_descriptions(labels=True)
    ds = db.session.get(SqlaTable, world["ds"])
    col = next(c for c in ds.columns if c.column_name == "app")
    assert (ds.description, col.description, col.verbose_name) == ("The shop's logs", "the application", "Application") and "1 column descriptions" in capsys.readouterr().out


def test_every_answer_to_a_proposal(T):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import context as C
    from supagent.models import ContextPage

    def page(**kw):
        p = ContextPage(**{"section": "functional", "slug": "zz-test", "title": "Shop", "kind": "facts", "content": "The shop sells.", "author": "agent", "version": 1, "input_hash": "h1", **kw})
        db.session.add(p)
        db.session.commit()
        return p

    new = {"section": "functional", "slug": "zz-test", "title": "Shop", "content": "The shop sells and ships."}
    p = page()
    try:
        assert C.save_page(new, "facts", "h2") == "proposed" and C.save_page(new, "facts", "h2") == "unchanged"
        assert C.save_page({**new, "content": "x"}, "facts", "h1") == "unchanged" and p.proposed_content is None           # the evidence came back
        C.save_page(new, "facts", "h2")
        with pytest.raises(ValueError, match="too long"):
            C.review(p.id, "approve", "admin", "x" * 200_001)
        assert C.review(p.id, "approve", "admin", "The shop sells, ships and refunds.")["edited"] is True
        with pytest.raises(ValueError, match="nothing to review"):
            C.review(p.id, "approve", "admin")
        with pytest.raises(ValueError, match="approve or reject"):
            C.review(p.id, "maybe", "admin")
        with pytest.raises(ValueError, match="no such page"):
            C.review(999999, "approve", "admin")
        C.save_page(new, "facts", "h3")
        C.review(p.id, "reject", "admin")
        assert C.save_page(new, "facts", "h3") == "rejected"                                                                # this very version was refused
        p.proposed_drop = True
        db.session.commit()
        C.review(p.id, "reject", "admin")
        assert p.author == "admin" and C.save_page(new, "facts", "h9") == "kept"                                            # a person keeps it: the agent leaves it alone
        p.author, p.proposed_drop = "agent", True
        db.session.commit()
        i = p.id
        assert C.review(i, "approve", "admin") == {"removed": i}
        q = page()
        assert C.review(q.id, "approve", "admin", "Mine.")["edited"] is True and q.content == "Mine."                       # a new page edited
    finally:
        db.session.rollback()
        db.session.query(ContextPage).filter_by(slug="zz-test").delete()
        db.session.commit()
