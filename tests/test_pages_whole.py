"""The pages' changes, each with every answer a person may give: a value renamed onto another, a tag moved, a category taken away, a note
shared with a group, a learned answer rewritten, the dashboards read or not, a chat whose worker is gone."""
from __future__ import annotations

import datetime as dt

import pytest

from test_endpoints_whole import C, D, S, known, web  # noqa: F401
from test_learning_whole import full  # noqa: F401
from test_platform_learned import patch, platform  # noqa: F401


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


def test_a_value_renamed_onto_another_becomes_that_one(web, rows, monkeypatch):  # noqa: F811
    from supagent import views as V
    from supagent.models import Facet, Tag

    f = lambda value, **kw: rows(Facet(**{"facet": "application", "value": value, "status": "approved", "source": "admin", **kw}))  # noqa: E731
    a, b, c, d = f("zz one"), f("zz two", status="rejected"), f("zz three"), f("zz four")
    t1, t2 = rows(Tag(ref="table:1:zz", facet_id=a, status="proposed")), rows(Tag(ref="table:1:zz", facet_id=c, status="proposed"))
    post = lambda i, body: web("POST", f"{S}facets/{i}", body)  # noqa: E731
    with monkeypatch.context() as m:
        m.setattr(V, "_can_delete", lambda: False)
        assert post(a, {"value": "zz three"})[0] == 403 and post(a, {"merge_into": c})[0] == 403 and post(a, {"status": "rejected"})[0] == 403
        assert web("POST", S + "facets/categories", {"name": "zz cat", "remove": True})[0] == 403
    assert post(999999, {})[0] == 404 and post(a, {"merge_into": 999999})[0] == 400 and post(a, {"facet": "aspect"})[0] == 400
    assert web("POST", f"{S}tags/999999", {})[0] == 404 and web("POST", f"{S}tags/{t1}", {"facet_id": 999999})[0] == 400
    assert web("POST", f"{S}tags/{t1}", {"facet_id": c})[1] == {"id": t2, "status": "approved", "facet_id": c} and _get(Tag, t1) is None
    assert web("POST", f"{S}tags/{t2}", {"facet_id": d})[1]["id"] == t2 and web("POST", f"{S}tags/{t2}", {"status": "rejected"})[0] == 200
    code, r = post(a, {"value": "ZZ TWO", "description": "the second", "synonyms": "deux, zz two", "status": "approved", "parents": [d, b]})
    assert code == 200 and r["merged_into"] == b and r["status"] == "approved", r
    kept = _get(Facet, b)
    assert kept.description == "the second" and "deux" in kept.synonyms
    assert post(c, {"synonyms": ["trois"], "description": "", "parents": [d]})[1]["parents"] == [d] and post(c, {"status": "proposed"})[1]["status"] == "proposed" and post(c, {"status": "rejected"})[1]["status"] == "rejected"
    e = f("ZZ Three")
    code, r = post(c, {"status": "approved"})
    assert code == 409 and r["id"] == e
    assert post(e, {"merge_into": d})[1] == {"merged_into": d}
    assert "status" in post(d, {"retire": False})[1]


def test_categories_made_renamed_and_removed(web, monkeypatch):  # noqa: F811
    post = lambda **b: web("POST", S + "facets/categories", b)  # noqa: E731
    assert post(name="x")[0] == 400 and post(name="zz cat", fields="(")[0] == 400
    assert post(name="zz cat", fields="^zz$", about="A test")[0] == 200 and post(name="zz cat", fields="")[0] == 200
    assert post(name="zz cat", inside="no such")[0] == 400 and post(name="zz cat", rename="aspect")[0] == 400
    assert any(c["name"] == "zz dog" for c in post(name="zz cat", rename="zz dog")[1]["categories"])
    assert post(name="zz dog", remove=True)[0] == 200 and post(name="application", remove=True)[0] in (200, 400) and web("GET", S + "facets/categories")[0] == 200


def test_values_found_in_the_data_are_approved_together(web, rows, monkeypatch):  # noqa: F811
    from supagent.knowledge import facets as F
    from supagent.models import Facet, Tag

    i = rows(Facet(facet="application", value="zz-env", status="proposed", source="data"))
    t = rows(Tag(ref="table:1:zz", facet_id=i, status="proposed", confidence=1.0))
    monkeypatch.setattr(F, "review_all", lambda: False)
    assert web("POST", S + "facets/approve-found", {"facet": "aspect"})[0] == 400 and web("POST", S + "facets/approve-found", {"facet": "application"})[1]["approved"] >= 1
    assert _get(Facet, i).status == "approved" and _get(Tag, t).status == "approved"


def test_a_note_for_everyone_then_for_a_group(web, rows, monkeypatch):  # noqa: F811
    from supagent import views as V
    from supagent.models import Memory, Note

    n = rows(Note(scope="user", user_id=1, title="Mine", text="Restart on Mondays"))
    post = lambda **b: web("POST", f"{C}notes/{n}", b)  # noqa: E731
    with monkeypatch.context() as m:
        m.setattr(V, "_can_share", lambda: False)
        assert post(scope="team")[0] == 403
    assert "no group" in post(scope="group", group="nobody")[1]["error"] and "one of yours" in post(scope="group")[1]["error"]
    assert post(text="")[0] in (200, 400) and post(scope="team", pinned=True)[0] == 200 and _get(Note, n).scope == "team"
    assert web("POST", f"{C}notes/999999", {})[0] == 404 and web("POST", f"{C}notes/{n}/promote")[0] in (200, 400)
    assert "no group" in web("POST", C + "memory", {"text": "x y", "scope": "group", "group": "nobody"})[1]["error"]
    x = rows(Memory(text="Sales are paid orders", scope="user", user_id=1, kind="rule", status="active"))
    assert web("PUT", f"{C}memory/{x}", {"text": " "})[0] == 400 and web("PUT", f"{C}memory/{x}", {"text": "Sales are PAID orders", "kind": "fact", "category": "sales"})[1]["memory"]["text"] == "Sales are PAID orders"
    assert _get(Memory, x).category == "sales" and web("POST", f"{S}memory/{x}", {"text": "Paid", "category": "", "status": "disabled"})[1]["status"] == "disabled" and _get(Memory, x).category is None
    assert web("POST", f"{S}memory/999999", {})[0] == 404


def test_a_learned_answer_rewritten_checked_and_deleted(web, rows, monkeypatch):  # noqa: F811
    from supagent.knowledge import experience as E
    from supagent.models import Recipe

    r = rows(Recipe(question="How many errors?", tool="execute_sql", query="SELECT 1", signature="zz1", status="helpful", database_id=1))
    post = lambda **b: web("POST", f"{D}recipes/{r}", b)  # noqa: E731
    assert post(status="maybe")[0] == 400 and web("POST", f"{D}recipes/999999", {})[0] == 404
    assert post(title="Errors", description="The errors of a day", how="open the logs\ncount them", tasks=["daily"])[0] == 200 and _get(Recipe, r).title == "Errors"

    def refused(recipe, query):
        raise E.RecipeError("the query does not run: no such table")

    monkeypatch.setattr(E, "check_recipe_query", refused)
    assert "does not run" in post(status="confirmed", query="SELECT nothing")[1]["error"] and "does not run" in web("POST", f"{D}recipes/{r}/check", {"query": "x"})[1]["error"]
    assert web("DELETE", f"{D}recipes/{r}")[1] == {"deleted": r} and _get(Recipe, r) is None


def test_the_context_page_given_back_or_corrected(web, rows):  # noqa: F811
    from supagent.models import ContextPage

    p = rows(ContextPage(section="technical", slug="zz-page", title="Night", kind="facts", content="The batch.", author="agent", version=1, input_hash="h"))
    post = lambda **b: web("POST", f"{D}context/{p}", b)  # noqa: E731
    assert post(content=" ")[0] == 400 and post(content="The night batch.")[1]["version"] == 2 and _get(ContextPage, p).author == "admin"
    assert post(reset=True)[1]["author"] == "agent" and web("POST", f"{D}context/999999", {})[0] == 404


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
    assert "the answer was lost" in said and _get(Message, b).status == "cancelled" and _get(Message, a).status == "error"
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
