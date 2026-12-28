"""(0.18.0) Teach: one sentence, what was understood of it, one list. Invented names."""
from __future__ import annotations

import datetime as dt
import json

import pytest
from flask import g

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401
from tests.test_tools_api_0170 import FAILED, routes  # noqa: F401


@pytest.fixture()
def lessons(catalog):
    """`lessons(answers)`: the LLM that reads the next sentences, for the user admin."""
    from supagent.security import acting_as

    with acting_as("admin"):
        yield catalog


@pytest.fixture()
def catalog(routes, data, monkeypatch):  # noqa: F811
    """The catalog and the pages as they were, afterwards."""
    from superset.extensions import db

    from supagent import llm
    from supagent.models import Doc, Entry, EntryVersion, Message

    before = {i for (i,) in db.session.query(Entry.id)}
    docs = {i for (i,) in db.session.query(Doc.id)}

    def play(*answers):
        monkeypatch.setattr(llm, "LLM", lambda: Talk(*answers))
    play(RuntimeError("never asked"))
    yield play
    db.session.rollback()
    for e in db.session.query(Entry).filter(Entry.id.notin_(before or {0})):
        db.session.query(EntryVersion).filter(EntryVersion.entry_id == e.id).delete()
        db.session.delete(e)
    db.session.query(Doc).filter(Doc.id.notin_(docs or {0})).delete(synchronize_session=False)
    db.session.query(Message).filter(Message.feedback_reason.isnot(None)).update({"feedback_reason": None}, synchronize_session=False)
    db.session.commit()


# ---- the sentence
@pytest.mark.parametrize("text, words, rest", [
    ("failed jobs = runs of batch-jobs with STATUS=FAILED", ["failed jobs"], "runs of batch-jobs with STATUS=FAILED"),
    ("failed jobs, jobs en échec : ceux avec STATUS=FAILED", ["failed jobs", "jobs en échec"], "ceux avec STATUS=FAILED"),
    ("failed jobs are the runs with STATUS=FAILED", ["failed jobs"], "the runs with STATUS=FAILED"),
    ("late means more than two hours after the plan", ["late"], "more than two hours after the plan"),
    ("“revenue” or “chiffre d'affaires” = sum of AMOUNT", ["revenue", "chiffre d'affaires"], "sum of AMOUNT"),
    ("un colis perdu c'est un colis sans scan depuis 3 jours", ["un colis perdu"], "un colis sans scan depuis 3 jours"),
    ("An abandoned run is ROBOT_STATE = LOST.", ["An abandoned run"], "ROBOT_STATE = LOST."), ("A late run is a run with DELAY_S = 5", ["A late run"], "a run with DELAY_S = 5"), ("a run that is late = more than two hours", ["a run that is late"], "more than two hours"),
    ("Note: the belt = stop it first", ["Note: the belt"], "stop it first"), ("STATUS=FAILED", [], "STATUS=FAILED"), ("the night team restarts the robots at 5", [], "the night team restarts the robots at 5"),
    ("the robots that stop at night for more than an hour are restarted", [], "the robots that stop at night for more than an hour are restarted"),
    ("the = that", [], "the = that")])
def test_what_is_explained_and_what_is_said_of_it(light, text, words, rest):  # noqa: F811
    from supagent.light import teach

    assert teach.cut(text) == (words, rest)


@pytest.mark.parametrize("question, words", [("How many failed jobs yesterday?", "failed jobs"), ("Combien de colis perdus par zone hier ?", "colis perdus"), ("which robot failed the most last week?", "robot failed"),
                                             ("how many orders of 2026-09-21 by country?", "orders")])
def test_the_words_of_a_question_that_could_be_taught(question, words):
    from supagent.light import teach

    assert teach.short(question) == words


def test_a_sentence_becomes_a_figure_and_answers_the_question(lessons, data, monkeypatch):  # noqa: F811
    from supagent.light import routing, teach

    lessons(form(source="S1", calculate="count", only=["STATUS=FAILED"]))
    got = teach.read("lost parcels, colis perdus = the runs of parcel-runs with STATUS=FAILED", "admin")
    assert got["kind"] == "figure" and got["means"] == "how many in parcel-runs where STATUS=FAILED" and got["where"] and got["instead"] == [] and routing.current()[1] == []       # nothing is kept yet
    assert teach.keep(got["keep"], "alice") == {"id": "route:lost parcels"}
    answer, _t, agent = _ask(monkeypatch, "how many lost parcels per zone yesterday?", Talk(RuntimeError("never asked")))
    assert agent.calls == 0 and "Lost parcels by zone, yesterday:" in answer and "STATUS = FAILED" in answer.split("Source")[1] and "by ZONE" in answer      # in the team's words; the source says what they are
    answer, trace, _a = _ask(monkeypatch, "how many lost parcels of robot-3 yesterday?", Talk(RuntimeError("never asked")))
    assert answer.startswith("Lost parcels (robot-3), yesterday: **"), answer
    answer, _t, _a = _ask(monkeypatch, "and today?", Talk(RuntimeError("never asked")), earlier=[Said(trace)])
    assert answer.startswith("Lost parcels (robot-3), today: **"), answer
    line = teach.listed()["taught"][0]
    assert line["id"] == "route:lost parcels" and line["who"] == "alice" and line["edit"] == "lost parcels, colis perdus = how many in parcel-runs where STATUS=FAILED"
    # the list's own words are read again without the LLM; a line changed takes the place of the old one
    again = teach.read(line["edit"].replace("FAILED", "SUCCESS"), "admin")
    assert again["keep"]["route"]["only"] == ["STATUS=SUCCESS"] and again["instead"] == [line["edit"]]
    teach.keep(again["keep"], "bob", line["id"])
    assert [(r.words, r.only, r.who) for r in routing.current()[1]] == [(["lost parcels", "colis perdus"], ["STATUS=SUCCESS"], "bob")]
    # one of its words means something else now: the other keeps its meaning
    teach.keep(teach.read("colis perdus = how many in parcel-runs where ZONE=NORTH", "admin")["keep"], "bob")
    assert [r.words for r in routing.current()[1]] == [["lost parcels"], ["colis perdus"]]
    back = teach.take_out("route:colis perdus", "bob")
    assert [r.words for r in routing.current()[1]] == [["lost parcels"]] and teach.keep(back, "bob")["id"] == "route:colis perdus"
    with pytest.raises(teach.Refused):
        teach.take_out("route:nothing", "bob")


@pytest.mark.parametrize("said, means", [
    ("average DURATION_S in parcel-runs by ROBOT", "average DURATION_S in parcel-runs by ROBOT"), ("how many different ROBOT in parcel-runs", "how many different ROBOT in parcel-runs"),
    ("index parcel-runs", "index parcel-runs"), ("index PARCEL-runs where STATUS=FAILED and ZONE=NORTH", "index parcel-runs where STATUS=FAILED and ZONE=NORTH")])
def test_the_words_of_the_list_are_read_as_they_are(lessons, said, means):
    from supagent.light import teach

    got = teach.read(f"run time = {said}", "admin")
    assert got["kind"] == "figure" and got["means"] == means
    assert teach.read(f"run time = {got['means']}", "admin")["keep"] == got["keep"]


@pytest.mark.parametrize("sentence, only, asked, shown", [
    ("An abandoned run is STATUS = FAILED.", ["STATUS=FAILED"], "how many abandoned runs yesterday?", "STATUS = FAILED"),
    ("A heavy run is a run with DURATION_S > 60.", ["DURATION_S>60"], "number of heavy runs yesterday", "DURATION_S > 60")])
def test_a_filter_written_as_people_write_it(lessons, data, monkeypatch, sentence, only, asked, shown):  # noqa: F811
    """(0.20.0) "An abandoned run is STATUS = FAILED" was kept as the meaning of "An abandoned run is STATUS"."""
    from supagent.light import teach

    lessons(form(source="S1", calculate="count", only=only))
    got = teach.read(sentence, "admin")
    assert got["words"] == [sentence.split(" is ")[0]] and got["kind"] == "figure", got
    teach.keep(got["keep"], "alice")
    answer, _t, agent = _ask(monkeypatch, asked, Talk(RuntimeError("never asked")))
    assert agent.calls == 0 and shown in answer, answer


def test_what_is_no_figure_is_an_explanation(lessons, data, monkeypatch):  # noqa: F811
    from supagent.light import teach

    lessons(form(source="none"), form(source="none"))
    got = teach.read("stuck = no scan for three hours, call the hall", "admin")
    assert got["kind"] == "meaning" and "no metric and no index" in got["why"] and got["keep"] == {"title": "stuck", "text": "no scan for three hours, call the hall"}
    assert teach.keep(got["keep"], "alice")["id"].startswith("entry:")
    llm = Talk(form(source="S1", calculate="count"))
    _ask(monkeypatch, "how many stuck parcels yesterday?", llm)
    assert "stuck: no scan for three hours, call the hall" in llm.asked[0][0][-1]["content"]                                      # the LLM reads it
    lessons(form(source="S1", calculate="share", part=["STATUS=FAILED"]))
    assert "a part of a whole" in teach.read("failure rate = part of the parcel-runs with STATUS=FAILED", "admin")["why"]
    lessons(RuntimeError("away"))
    assert teach.read("jam = the belt of the parcel-runs stops", "admin")["why"] == "the LLM did not answer"
    # its own words whatever it could be, and the same words said twice: one line
    again = teach.read("stuck = how many in parcel-runs where STATUS=FAILED", "admin", as_said=True)
    assert again["kind"] == "meaning" and again["instead"] == ["stuck = no scan for three hours, call the hall"]
    ident = teach.keep(again["keep"], "bob")["id"]
    lines = [x for x in teach.listed()["taught"] if x["words"] == ["stuck"]]
    assert [(x["id"], x["who"]) for x in lines] == [(ident, "bob")] and lines[0]["edit"].startswith("stuck = how many")
    assert teach.read("stuck = no scan at all", "admin", instead_of=ident)["why"] == ""                                              # changed: still an explanation, the LLM is not asked
    # an explanation that becomes a figure, and back
    teach.keep(teach.read(lines[0]["edit"], "admin")["keep"], "bob", ident)
    assert [x["kind"] for x in teach.listed()["taught"] if x["words"] == ["stuck"]] == ["figure"]
    teach.keep({"title": "stuck", "text": "no scan"}, "bob", "route:stuck")
    line = next(x for x in teach.listed()["taught"] if x["words"] == ["stuck"])
    assert line["kind"] == "meaning" and teach.take_out(line["id"], "bob") == {"title": "stuck", "text": "no scan"}
    assert teach.read("the night team restarts the robots at five", "admin")["words"] == ["the night team restarts the robots at five"]


@pytest.mark.parametrize("text, said", [("", "write one sentence"), ("failed jobs", "failed jobs = …"), ("x" * 1600, "a page of the wiki"), ("lost = how many in parcel-runs where COLOUR=RED", "COLOUR")])
def test_a_sentence_that_teaches_nothing_is_said(lessons, text, said):
    from supagent.light import teach

    with pytest.raises(teach.Refused, match=None) as ex:
        teach.read(text, "admin")
    assert said in str(ex.value)


def test_nothing_is_kept_without_its_words(lessons):
    from supagent.light import teach

    for what in ({}, {"title": "x"}, {"text": "y"}):
        with pytest.raises(teach.Refused):
            teach.keep(what, "bob")
    with pytest.raises(teach.Refused):
        teach.keep({"route": {"words": ["a b"], "ask": "index:nowhere"}}, "bob")
    for ident in ("entry:999999", "said:999999", "what", ""):
        with pytest.raises(teach.Refused):
            teach.take_out(ident, "bob")


def test_two_people_at_the_same_moment(lessons, monkeypatch):
    from supagent.light import routing, teach

    real, n = routing.save, []

    def busy(*a, **k):
        n.append(1)
        if len(n) == 1:
            raise routing.Refused("somebody changed the routing meanwhile: reload the page")
        return real(*a, **k)
    monkeypatch.setattr(routing, "save", busy)
    teach.keep({"route": {k: v for k, v in FAILED.items()}}, "bob")
    assert len(n) == 2 and routing.current()[1][0].words == FAILED["words"]


def test_a_dashboard_and_a_question(lessons, data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder, teach
    from supagent.models import BoardCard

    db.session.add(BoardCard(system="osd", board="k7", panel="", board_title="Hall of parcels", title="Hall of parcels", uses=[], spec={}, place=0, type="board"))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    try:
        got = teach.read("stock = dashboard hall of parcels", "admin")
        assert got["kind"] == "dashboard" and got["means"] == "dashboard Hall of parcels" and got["keep"]["route"]["ask"] == "dashboard:Hall of parcels"
        assert teach.read("stock = Hall of Parcels", "admin")["kind"] == "dashboard"
        with pytest.raises(teach.Refused, match="no dashboard is named “Parcels”; near it: Hall of parcels"):
            teach.read("stock = dashboard Parcels", "admin")
        teach.keep({"route": FAILED}, "bob")
        got = teach.read("how many failed parcels yesterday?", "admin")
        assert got["kind"] == "question" and got["goes_to"] == "OpenSearch (osagg)" and got["words"] == ["failed parcels"] and not data.asked
    finally:
        db.session.query(BoardCard).filter_by(board="k7").delete()
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_an_answer_says_the_sentence_that_would_keep_it(lessons, data, monkeypatch):  # noqa: F811
    from supagent.light import teach

    q = "how many failed runs yesterday?"
    _a, trace, _agent = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert teach.from_answer(q, trace) == "failed runs = how many in parcel-runs where STATUS=FAILED"
    teach.keep(teach.read(teach.from_answer(q, trace), "admin")["keep"], "bob")
    assert teach.from_answer(q, trace) == ""                                                                       # taught already
    assert teach.from_answer("how many?", trace) == "" and teach.from_answer("how many lost parcels?", []) == ""
    bad = [{"args": {"state": {"measures": [["x", [], {}]]}}}]
    assert teach.from_answer("how many lost parcels?", bad) == ""
    share = [{"args": {"state": {"measures": [[data.index, [], {"agg": "share", "only": [], "part": [["STATUS", "=", ["FAILED"]]]}]]}}}]
    assert teach.from_answer("how many lost parcels?", share) == ""


# ---- the page
@pytest.fixture()
def page(catalog, app, monkeypatch):
    from conftest import login

    from supagent import tasks

    c = app.test_client()
    login(c, "admin")
    c.read_pages = []
    monkeypatch.setattr(tasks, "dispatch_doc", lambda i: c.read_pages.append(i))
    return c


def test_the_page_teach(page, monkeypatch):
    from supagent import views

    html = page.get("/supagent/teach").data
    assert b"teach.js" in html and b">Teach</a>" in html and b"LLM usage" not in html and b">Data dictionary</a>" not in html and b">Routing</a>" not in html      # four entries in the menu
    old = page.get("/supagent/routing")
    assert old.status_code == 302 and old.headers["Location"].endswith("/supagent/teach")                                      # an old link still opens
    got = page.get("/supagent/api/teach").get_json()
    assert got["can_edit"] and all(x["kind"] == "meaning" for x in got["taught"])
    r = page.post("/supagent/api/teach/read", json={"text": "failed parcels = how many in parcel-runs where STATUS=FAILED"}).get_json()
    assert page.post("/supagent/api/teach", json={"keep": r["keep"]}).get_json() == {"id": "route:failed parcels"}
    assert page.post("/supagent/api/teach/read", json={"text": "?"}).status_code in (200, 400) and page.post("/supagent/api/teach/read", json={}).status_code == 400
    assert page.post("/supagent/api/teach", json={"keep": "x"}).status_code == 400
    gone = page.post("/supagent/api/teach/remove", json={"id": "route:failed parcels"}).get_json()
    assert gone["back"]["route"]["words"] == ["failed parcels"] and page.post("/supagent/api/teach/remove", json={"id": "route:failed parcels"}).status_code == 400
    # who may not edit asks, and reads the list
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    assert b">Teach</a>" not in page.get("/supagent/teach").data and page.get("/supagent/api/teach").get_json()["can_edit"] is False
    assert page.post("/supagent/api/teach/read", json={"text": "a = b"}).status_code == 403 and page.post("/supagent/api/teach", json={}).status_code == 403
    assert page.post("/supagent/api/teach/remove", json={"id": "x"}).status_code == 403


def test_a_page_of_the_wiki(page, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import docs
    from supagent.models import Doc

    monkeypatch.setattr(docs, "check_url", lambda u: (_ for _ in ()).throw(docs.DocError("this address is not allowed")) if "bad" in u else None)
    r = page.post("/supagent/api/teach/read", json={"text": "https://wiki.example.com/runbook"}).get_json()
    assert r["kind"] == "page" and r["words"] == [] and r["repository"] is False
    assert page.post("/supagent/api/teach/read", json={"text": "https://git.example.com/projects/OPS/repos/deploy"}).get_json()["repository"] is True
    one = page.post("/supagent/api/teach", json={"keep": r["keep"]}).get_json()["id"]
    d = db.session.get(Doc, int(one[5:]))
    assert d.max_pages == 1 and page.read_pages == [d.id]                                                       # this page only
    assert "already" in page.post("/supagent/api/teach", json={"keep": r["keep"]}).get_json()["error"]
    r = page.post("/supagent/api/teach/read", json={"text": "the runbook = https://wiki.example.com/runbook2"}).get_json()
    assert r["kind"] == "page" and page.post("/supagent/api/teach", json={"keep": r["keep"], "instead_of": one}).get_json()["id"] == one
    db.session.expire_all()
    assert (d.url, d.title) == ("https://wiki.example.com/runbook2", "the runbook")
    line = next(x for x in page.get("/supagent/api/teach").get_json()["taught"] if x["id"] == one)
    assert line["kind"] == "page" and line["waits"] and line["means"] == d.url and line["bad"] == "" and d.status == "new"      # being read: not a failure
    assert page.post("/supagent/api/teach", json={"keep": {"page": "https://bad.example.com"}}).status_code == 400
    assert page.post("/supagent/api/teach/remove", json={"id": one}).get_json() == {"deleted": d.id}


def test_not_right_and_helpful_lead_to_teach(page, data, monkeypatch):  # noqa: F811
    from superset.extensions import db, security_manager

    from supagent import views
    from supagent.models import Conversation, Message

    _a, trace, _agent = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    conv = Conversation(user_id=security_manager.find_user("admin").id, title="t")
    db.session.add(conv)
    db.session.flush()
    db.session.add(Message(conversation_id=conv.id, role="user", content="how many failed runs yesterday?"))
    db.session.flush()
    m = Message(conversation_id=conv.id, role="assistant", content="6", status="done", steps=json.loads(json.dumps(trace, default=str)))
    db.session.add(m)
    db.session.commit()
    mid, cid = m.id, conv.id
    for kept in ("user", "_login_user"):
        g.pop(kept, None)                                     # (this process answers the requests too: it finds its user again)
    say = lambda **b: page.post(f"/supagent/api/messages/{mid}/feedback", json=b).get_json()  # noqa: E731
    assert say(value=1)["teach"] == "failed runs = how many in parcel-runs where STATUS=FAILED"
    assert say(value=-1)["teach"] == "failed runs = how many in parcel-runs where STATUS=FAILED" and say(value=0)["teach"] == ""
    say(value=-1)
    # a reader's word waits in the same list, and goes away
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    assert say(value=-1, reason="the killed ones too")["feedback_reason"] == "the killed ones too" and page.get("/supagent/api/teach").get_json()["said"] == []
    monkeypatch.setattr(views, "_can_edit", lambda: True)
    said = page.get("/supagent/api/teach").get_json()["said"]
    assert [(x["id"], x["edit"]) for x in said] == [(f"said:{mid}", "failed runs = the killed ones too")]
    assert page.post("/supagent/api/teach/remove", json={"id": f"said:{mid}"}).get_json()["back"] is None and page.get("/supagent/api/teach").get_json()["said"] == []
    db.session.query(Message).filter_by(conversation_id=cid).delete()
    db.session.query(Conversation).filter_by(id=cid).delete()
    db.session.commit()


def test_what_was_taught_in_an_older_version_is_in_the_list(lessons):
    from superset.extensions import db

    from supagent.knowledge.catalog import save_entry
    from supagent.light import teach
    from supagent.models import Doc

    save_entry({"title": "Guide: the belt", "classification": "guide", "fmt": "markdown", "content": "Stop it first.\n\nThen call. " + "x " * 400}, "carol")
    save_entry({"title": "Rule: off", "classification": "rule", "fmt": "text", "content": "old", "enabled": False}, "carol")
    save_entry({"title": "Terms of the hall", "classification": "glossary", "fmt": "yaml", "content": "hub: a big hall\n"}, "carol")
    db.session.add(Doc(kind="url", url="https://wiki.example.com/x", title="x", status="error", error="401", fetched_at=dt.datetime(2026, 9, 1)))
    db.session.commit()
    got = teach.listed()
    by = {x["words"][0]: x for x in got["taught"]}
    assert by["Guide: the belt"]["means"].endswith("…") and by["Rule: off"]["off"] and by["x"]["bad"] == "401" and got["elsewhere"]["terms"] >= 1
    assert teach.keep({"title": "Guide: the belt", "text": "Call."}, "dave", by["Guide: the belt"]["id"])["id"] == by["Guide: the belt"]["id"]      # still a guide, in its place


def test_every_address_of_the_pages_has_a_permission_that_the_roles_have():
    """(A page whose name is not in the list asks a permission nobody was given: it sent people back to the login page.)"""
    from supagent.views import AdminView, ChatView, KnowledgeView

    for view in (ChatView, KnowledgeView, AdminView):
        exposed = {n for n in dir(view) if hasattr(getattr(view, n), "_urls")}
        assert exposed and not exposed - set(view.method_permission_name), (view.__name__, exposed - set(view.method_permission_name))
        gone = {n for n in view.method_permission_name if not hasattr(view, n)}
        assert not gone, (view.__name__, gone)


def test_what_the_catalog_refuses_is_said(lessons, monkeypatch):
    from supagent.knowledge import catalog
    from supagent.light import routing, teach

    ident = teach.keep({"title": "belt", "text": "stop it first"}, "bob")["id"]

    def refuse(*_a, **_k):
        raise catalog.CatalogError("changed meanwhile")
    monkeypatch.setattr(catalog, "save_entry", refuse)
    monkeypatch.setattr(catalog, "delete_entry", refuse)
    for go in (lambda: teach.keep({"title": "belt", "text": "y"}, "bob"), lambda: teach.take_out(ident, "bob")):
        with pytest.raises(teach.Refused, match="changed meanwhile"):
            go()
    monkeypatch.setattr(routing, "save", lambda *a, **k: (_ for _ in ()).throw(routing.Refused("no index is named x")))
    with pytest.raises(teach.Refused, match="no index is named x"):
        teach.keep({"route": FAILED}, "bob")


def test_a_sentence_with_two_figures_is_an_explanation(lessons, data):  # noqa: F811
    from supagent.light import teach

    two = [{"function": {"name": "ask_data", "arguments": json.dumps(f)}} for f in ({"source": "S1", "calculate": "count", "only": ["STATUS=FAILED"]}, {"source": "S1", "calculate": "average", "field": "DURATION_S"})]
    lessons({"content": "", "tool_calls": two}, {"content": "", "tool_calls": two})
    got = teach.read("robot health = failures of the parcel-runs and how long they take", "admin")
    assert got["kind"] == "meaning" and "several figures" in got["why"], got
    assert teach.route_of(["x y"], (999999, [], {"agg": "count"})) is None and teach.route_of(["x y"], (data.index.id, [], {"agg": "count", "only": [["COLOUR", "=", ["RED"]]]})) is None


def test_an_intranet_page_that_nobody_allowed_is_said_before_it_is_kept(lessons):
    from supagent.light import teach

    with pytest.raises(teach.Refused, match="Settings, Wiki page and documents, Allowed domains for documents"):
        teach.read("http://127.0.0.1:8399/night.html", "admin")


def test_what_is_corrected_is_the_whole_sentence(routes, data):  # noqa: F811
    from supagent.light import teach

    routes({**FAILED, "words": ["failed parcels", "colis en échec"]})
    assert teach.to_correct("how many failed parcels yesterday?", []) == "failed parcels, colis en échec = how many in parcel-runs where STATUS=FAILED"      # its other words are not lost
    assert teach.to_correct("how many late vans yesterday?", []) == "late vans = "
    assert [teach.named(q) for q in ("How many failed ETL jobs yesterday?", "and last week?", "Combien de commandes d\u2019hier ?")] == ["failed ETL jobs", "", "commandes"]


def test_a_figure_whose_source_is_gone_is_said_everywhere(lessons, data, monkeypatch):  # noqa: F811
    """(0.19.0) The index is renamed after the team taught a figure on it: the check, the list and the answer say it."""
    from superset.extensions import db

    from supagent.light import ready, teach
    from supagent.models import KObject

    assert ready._taught() is None                             # nothing taught, no line
    teach.keep(teach.read("lost parcels = how many in parcel-runs where STATUS=FAILED", "admin")["keep"], "alice")
    assert ready._taught().state == "ok" and "1 figure" in ready._taught().said and not teach.listed()["taught"][0]["bad"]

    def gone(name, at):
        db.session.query(KObject).filter_by(name=name).update({"gone_at": at})
        db.session.commit()
    for name, why in (("STATUS", "parcel-runs has no field STATUS"), ("parcel-runs", "no index is named")):
        gone(name, dt.datetime.utcnow())
        try:
            line = ready._taught()
            assert line.state == "warn" and "1 of 1 figure" in line.said and "lost parcels" in line.said and why in line.said and "it has" not in line.said, line
            assert why in teach.listed()["taught"][0]["bad"]
            answer, _t, _a = _ask(monkeypatch, "how many lost parcels yesterday?", Talk(RuntimeError("never asked")))
            assert "What the team taught for \u201clost parcels\u201d was not used" in answer and why in answer, answer
        finally:
            gone(name, None)
    answer, _t, _a = _ask(monkeypatch, "how many lost parcels yesterday?", Talk(RuntimeError("never asked")))
    assert answer.startswith("Lost parcels, yesterday: **") and "was not used" not in answer, answer


# ---- (0.19.0) what the chat chose by itself is said, and a person has the last word
def test_what_the_chat_chose_is_listed_kept_or_forgotten(app, monkeypatch):
    from supagent.light import known, routing, teach

    one = routing.Chosen(["fail job"], ask="index:jobs", calculate="count", only=["STATUS=FAILED"], when="2026-12-24", called={"en": "failed jobs"})
    gone = []
    with app.app_context():
        monkeypatch.setattr(known, "figures", lambda *_a: [one])
        monkeypatch.setattr(known, "forget_figure", lambda w: gone.append(w) or w == "fail job")
        got = teach.listed()["chosen"]
        assert [(x["id"], x["words"], x["kind"]) for x in got] == [("chosen:fail job", ["failed jobs"], "chosen")] and got[0]["edit"].startswith("failed jobs = how many in jobs where")
        assert got[0]["keep"]["route"]["words"] == ["failed jobs"] and got[0]["keep"]["route"]["ask"] == "index:jobs"
        assert teach.take_out("chosen:fail job", "admin") == {} and gone == ["fail job"]
        with pytest.raises(teach.Refused):
            teach.take_out("chosen:another", "admin")
        monkeypatch.setattr(routing, "current", lambda: (1, [routing.route({"words": ["failed jobs"], "ask": "index:jobs", "calculate": "count"})]))
        assert teach._chosen() == []                          # (taught by a person since: said once, in the list)
