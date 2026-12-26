"""(0.17.0) The team's routing, and the tools given to other programs over HTTP. Invented names."""
from __future__ import annotations

import json

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401
from tests.test_chat_data_first_0161 import exporters, quiet, servers, steps  # noqa: F401

FAILED = {"words": ["failed parcels", "parcel failures"], "ask": "index:parcel-runs", "calculate": "count", "only": ["STATUS=FAILED"], "why": "one document for each run"}


@pytest.fixture()
def routes(data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import routing
    from supagent.models import Entry, EntryVersion

    def clean():
        db.session.rollback()
        for e in db.session.query(Entry).filter(Entry.classification == "routing"):
            db.session.query(EntryVersion).filter(EntryVersion.entry_id == e.id).delete()
            db.session.delete(e)
        db.session.commit()
        routing._KEPT.clear()

    def keep(*some):
        return routing.save(list(some), "alice", routing.current()[0])
    clean()
    yield keep
    clean()


# ---- the routing
def test_a_route_answers_without_the_llm(routes, data, monkeypatch):  # noqa: F811
    routes(FAILED)
    answer, trace, agent = _ask(monkeypatch, "how many failed parcels yesterday?", quiet())
    assert agent.calls == 0 and steps(trace) == ["find", "read_metric"] and "STATUS = FAILED" in answer, answer
    assert agent.route["by"] == "routing" and "said by alice" in next(t["args"]["routed"] for t in trace if "routed" in t["args"])
    # in another order, by a field, of one thing
    answer, trace, agent = _ask(monkeypatch, "which robot has the most parcel failures yesterday?", quiet())
    assert agent.calls == 0 and "by ROBOT" in answer, answer
    answer, _t, agent = _ask(monkeypatch, "failed parcels of robot-3 yesterday", quiet())
    assert agent.calls == 0 and "ROBOT = robot-3" in answer, answer


def test_a_question_that_asks_more_is_read_by_the_llm_with_the_route(routes, data, monkeypatch):  # noqa: F811
    routes(FAILED)
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED", "ZONE=NORTH"]))
    answer, _t, agent = _ask(monkeypatch, "how many failed parcels with a broken label yesterday?", llm)
    said = llm.asked[0][0][-1]["content"]
    assert agent.calls == 1 and agent.route["by"] == "routing and the LLM" and "ZONE = NORTH" in answer
    assert "The team's routing: questions about \"failed parcels\" are asked of the index parcel-runs, calculate = count, where STATUS=FAILED. one document for each run" in said


def test_a_part_in_percent_and_another_calculation_are_left_to_the_llm(ctx):
    from supagent.light import routing

    r = routing.route(FAILED)
    assert routing.form(r, "how many failed parcels", ["fail", "parcel"], "failed parcels", [], None) == {"source": "S1", "calculate": "count", "field": "", "only": ["STATUS=FAILED"], "by": ""}
    assert routing.form(r, "total of failed parcels per zone", ["fail", "parcel"], "failed parcels", ["zone"], "sum")["by"] == "zone"
    assert routing.form(r, "rate of failed parcels", ["fail", "parcel"], "failed parcels", [], None) is None and routing.form(r, "average of failed parcels", ["fail", "parcel"], "failed parcels", [], "avg") is None
    long = routing.route({"words": "run time", "ask": "index:parcel-runs", "calculate": "average", "field": "DURATION_S"})
    assert routing.form(long, "highest run time", ["run", "time"], "run time", [], "max")["calculate"] == "maximum"
    assert routing.form(routing.route({"words": "run time", "ask": "index:parcel-runs"}), "run time", ["run", "time"], "run time", [], None) is None


def test_a_route_to_a_metric_wins_over_the_usual_formula(routes, servers, monkeypatch):  # noqa: F811
    q = "cpu usage of srv-002"
    _a, _t, agent = _ask(monkeypatch, q, quiet())
    assert agent.route["by"] == "code" and "formula" in agent.route["said"]
    routes({"words": ["cpu usage", "processor"], "ask": "metric:node_load5", "why": "our CPUs are followed by their load"})
    answer, _t, agent = _ask(monkeypatch, q, quiet())
    assert agent.route["by"] == "routing" and "node_load5" in answer and "srv-002" in answer and agent.calls == 0
    _a, _t, agent = _ask(monkeypatch, "how is production?", quiet())
    assert not agent.route.get("route")


def test_the_longest_phrase_wins_and_a_route_that_is_off_is_passed_over(routes, data):  # noqa: F811
    from supagent.light import routing

    routes(FAILED, {"words": ["parcels"], "ask": "metric:conveyor_stops_total"}, {"words": ["late parcels"], "ask": "index:parcel-runs", "off": True})
    assert routing.match("the failed parcels of yesterday")[0].ask == "index:parcel-runs" and routing.match("late parcels")[0].ask == "metric:conveyor_stops_total"
    assert routing.match("palettes en \u00e9chec") is None and routing.match("colis en \u00e9chec")[1] == "failed parcels" and routing.match("parcels en \u00e9chec")[1] == "failed parcels" and routing.match("weather") is None


@pytest.mark.parametrize("wrong, said", [
    ({"ask": "index:parcel-runs"}, "write the words"), ({"words": ["production status"], "ask": "index:parcel-runs"}, "the general state of production"), ({"words": ["the of"], "ask": "index:parcel-runs"}, "no word that says"), ({"words": ["x parcels"], "ask": "parcel-runs"}, "ask is index:name"),
    ({"words": ["parcels"], "ask": "index:nothing-like-it"}, "no index is named"), ({"words": ["parcels"], "ask": "metric:nope"}, "no metric is named"), ({"words": ["parcels"], "ask": "dashboard:Nope"}, "no dashboard is named"),
    ({"words": ["parcels"], "ask": "index:parcel-runs", "calculate": "guess"}, "calculate is one of"), ({"words": ["parcels"], "ask": "index:parcel-runs", "calculate": "share"}, "left to the LLM"),
    ({"words": ["parcels"], "ask": "index:parcel-runs", "only": ["failed"]}, "NAME=value"), ({"words": ["parcels"], "ask": "index:parcel-runs", "only": ["STATUS=LOST"]}, "STATUS has no value LOST"),
    ({"words": ["parcels"], "ask": "index:parcel-runs", "by": "COLOUR"}, "has no field COLOUR"), ({"words": ["parcels"], "ask": "dashboard:Grid", "calculate": "count"}, "read as it is"),
    ("parcels", "words and ask are expected")])
def test_a_route_that_cannot_work_is_refused_when_it_is_saved(routes, wrong, said):
    from supagent.light import routing

    with pytest.raises(routing.Refused, match=said):
        routes(wrong)
    assert routing.current() == (0, [])


def test_two_people_and_the_same_words(routes):
    from supagent.light import routing

    routes(FAILED)
    with pytest.raises(routing.Refused, match="meanwhile"):
        routing.save([], "bob", 0)
    with pytest.raises(routing.Refused, match="is in route 1 already"):
        routes(FAILED, {"words": ["parcels failed"], "ask": "metric:conveyor_stops_total"})
    routing.save([FAILED, {"words": ["stops"], "ask": "metric:conveyor_stops_total"}], "bob", 1)
    assert [(r.who, r.ask) for r in routing.current()[1]] == [("alice", "index:parcel-runs"), ("bob", "metric:conveyor_stops_total")]
    with pytest.raises(ValueError, match="not known"):
        routing.check({"routes": [{"words": ["x parcels"], "ask": "index:a", "colour": "red"}]})
    with pytest.raises(ValueError, match="a YAML mapping"):
        routing.check([1])
    assert routing.check(None) == {"routes": []}
    with pytest.raises(ValueError, match="at most"):
        routing.check({"routes": [FAILED] * 501})


def test_a_broken_entry_or_a_source_that_is_gone_stops_nothing(routes, data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import routing
    from supagent.models import Entry

    routes(FAILED)
    routing._KEPT.clear()
    db.session.query(Entry).filter(Entry.classification == "routing").update({"content": "routes: [{words: [x], ask: nowhere}]"})
    db.session.commit()
    assert routing.current()[1] == []
    db.session.query(Entry).filter(Entry.classification == "routing").update({"content": "routes: [{words: [failed parcels], ask: 'index:gone', calculate: count}]"})
    db.session.commit()
    routing._KEPT.clear()
    answer, _t, agent = _ask(monkeypatch, "how many failed parcels yesterday?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert "STATUS = FAILED" in answer and agent.route["by"] == "the LLM"


def test_a_question_is_tried_before_anything_is_read(routes, data, servers, monkeypatch):  # noqa: F811
    from supagent.light import routing
    from supagent.security import acting_as

    routes(FAILED)
    data.asked.clear()
    with acting_as("admin"):
        got = routing.explain("how many failed parcels per zone yesterday?", "admin")
        assert got["goes_to"] == "OpenSearch (osagg)" and got["decided_by"] == "routing" and got["sources"][0]["calculates"] == "count where STATUS = FAILED by ZONE" and got["llm_calls"] == 0
        assert "Period: yesterday." in got["text"] and got["route"]["who"] == "alice" and not data.asked
        cpu = routing.explain("cpu usage of srv-001", "admin", use_llm=False)
        assert cpu["sources"][0]["kind"] == "metric" and cpu["limited_to"] == {"node": "srv-001"} and "CPU usage" in cpu["sources"][0]["calculates"]
        none = routing.explain("flux capacitor temperature", "admin", use_llm=False)
        assert none["goes_to"] == "" and none["text"].startswith("No source")
        assert routing.explain("send me the production report every day at 8:00", "admin", use_llm=False)["goes_to"] == ""      # and no report is made


# ---- the tools over HTTP
URL = "/supagent/api/tools"


@pytest.fixture()
def caller(routes, app):
    from superset.extensions import db

    from supagent.light import api
    from supagent.models import Setting

    api._CAN.clear()
    key = api.add_caller("mcp", "admin", "test")
    client = app.test_client()

    def call(path="", body=None, key=key, head=None):
        head = head if head is not None else {"X-Supagent-Key": key}
        return client.post(f"{URL}/{path}", json=body, headers=head) if path else client.get(URL, headers=head)
    call.key, call.client = key, client
    yield call
    db.session.rollback()
    db.session.query(Setting).filter(Setting.key.like("api.%")).delete(synchronize_session=False)
    db.session.commit()


def test_without_a_caller_the_address_is_closed(ctx, app):
    r = app.test_client().get(URL)
    assert r.status_code == 404 and "is off" in r.get_json()["error"]


def test_every_request_needs_a_key(caller):
    from supagent.light import api

    for head in ({}, {"X-Supagent-Key": "sup_wrong"}, {"Authorization": "Bearer something"}, {"Authorization": f"Basic {caller.key}"}, {"X-Supagent-Key": caller.key[:-1]}):
        r = caller(head=head)
        assert r.status_code == 401 and r.headers["WWW-Authenticate"] == "Bearer", head
        assert caller("find", {"words": "x"}, head=head).status_code == 401
    assert caller().status_code == caller(head={"Authorization": f"Bearer {caller.key}"}).status_code == 200
    assert caller(head={"Authorization": "Bearer the-gateway-s", "X-Supagent-Key": caller.key}).status_code == 200      # a gateway keeps Authorization for itself
    kept = api.callers()["mcp"]
    assert caller.key not in json.dumps(api.callers()) and kept["user"] == "admin"
    api.add_caller("mcp", "admin")                                # a new key: the old one stops
    assert caller().status_code == 401
    assert api.remove_caller("mcp") and not api.remove_caller("mcp") and caller().status_code == 404


def test_a_session_of_the_browser_opens_nothing_and_the_post_needs_no_csrf(caller, app):
    from conftest import login

    other = app.test_client()
    login(other, "admin")
    assert other.get(URL).status_code == 401
    before, app.config["WTF_CSRF_ENABLED"] = app.config.get("WTF_CSRF_ENABLED"), True
    try:
        assert caller("find", {"words": "zz"}).status_code == 200
    finally:
        app.config["WTF_CSRF_ENABLED"] = before


def test_the_tools_say_what_they_take_and_what_is_here(caller, routes, data, monkeypatch):  # noqa: F811
    from supagent.light import entities

    routes(FAILED)
    monkeypatch.setattr(entities.Viewer, "__init__", lambda self, u: self.__dict__.update(username=u, sources={data.source, 0}, agent=None, _part={}))
    got = caller().get_json()
    by = {t["name"]: t for t in got["tools"]}
    assert set(by) == {"ask", "system_map", "find", "describe", "how_linked"} and got["version"]      # (0.19.0) "route" is for who sets it up: it runs, and no AI is offered it
    assert "route" in {t["name"] for t in caller.client.get(URL + "?all=1", headers={"X-Supagent-Key": caller.key}).get_json()["tools"]}
    assert by["ask"]["parameters"]["required"] == ["question"] and by["how_linked"]["parameters"]["required"] == ["a", "b"] and by["system_map"]["parameters"]["properties"] == {}
    said = by["ask"]["description"]
    assert "parcel-runs: " in said and "KNOWN SUBJECTS: failed parcels" in said and "Nothing is remembered" in said and "no_data" in said and len(said) <= 2400


def test_a_question_is_answered_with_its_figures(caller, routes, data):  # noqa: F811
    routes(FAILED)
    r = caller("ask", {"question": "which robot has the most failed parcels yesterday?"})
    got = r.get_json()
    assert r.status_code == 200 and got["tool"] == "ask" and "by ROBOT" in got["text"] and r.headers["Cache-Control"] == "no-store"
    d = got["data"]
    assert d["sources"][0]["engine"] == "OpenSearch (osagg)" and d["decided_by"] == "routing" and d["llm_calls"] == 0 and d["period"]["said"] == "yesterday"
    assert d["rows"] and {"name", "value", "shown"} <= set(d["rows"][0]) and "SELECT" not in json.dumps(got).upper().replace("SELECTED", "")
    got = caller("route", {"question": "which robot has the most failed parcels yesterday?"}).get_json()
    assert got["data"]["goes_to"] == "OpenSearch (osagg)" and got["text"].startswith("Goes to OpenSearch")
    got = caller("ask", {"question": "send me the production report every day at 8:00"}).get_json()
    assert "read" in got["text"].lower() and not got["data"]["sources"]


def test_what_is_wrong_is_said(caller, monkeypatch):
    from superset.extensions import security_manager

    from supagent.light import api
    from supagent.runner import Cancelled

    assert caller("nope", {}).status_code == 404 and "ask, route" in caller("nope", {}).get_json()["error"]
    assert caller("ask", {}).get_json()["error"].startswith("question: missing") and caller("ask", [1]).status_code == 400
    assert "sql: not a parameter" in caller("ask", {"question": "x", "sql": "DROP"}).get_json()["error"]
    find = api.TOOLS["find"]
    monkeypatch.setattr(find, "run", lambda user, words: 1 / 0)
    assert caller("find", {"words": "x"}).status_code == 500 and "an error of supagent itself (ZeroDivisionError), not of the request" in caller("find", {"words": "x"}).get_json()["error"]

    def late(user, words):
        raise Cancelled("stopped")
    monkeypatch.setattr(find, "run", late)
    assert caller("find", {"words": "x"}).status_code == 504
    monkeypatch.setattr(find, "heavy", True)
    monkeypatch.setitem(api._BUSY, "n", 2)
    monkeypatch.setattr(api, "QUEUE_S", 0.05)                  # (0.19.0) it waits for its turn, a few seconds
    r = caller("find", {"words": "x"})
    assert r.status_code == 429 and r.headers["Retry-After"] == "5"
    monkeypatch.setattr(security_manager, "can_access", lambda *a: False)
    assert caller().status_code == 403


def test_a_user_who_is_switched_off_reads_nothing_more(caller, app):
    from superset.extensions import db, security_manager

    from supagent.light import api

    security_manager.add_user("tools-guest", "Tools", "Guest", "guest@example.com", security_manager.find_role("Admin"), password="x1!" * 5)
    user = security_manager.find_user("tools-guest")
    try:
        key = api.add_caller("guest", "tools-guest")
        assert caller(key=key).status_code == 200
        db.session.query(type(user)).filter_by(username="tools-guest").update({"active": False})
        db.session.commit()
        r = caller("ask", {"question": "cpu usage of srv-1"}, key=key)
        assert r.status_code == caller(key=key).status_code == 403 and "inactive" in r.get_json()["error"]
    finally:
        db.session.delete(security_manager.find_user("tools-guest"))
        db.session.commit()


def test_what_the_user_may_not_read_is_not_even_named(caller, routes, data, monkeypatch):  # noqa: F811
    from supagent.light import agent as A
    from supagent.light import api, entities

    routes(FAILED)
    monkeypatch.setattr(entities.Viewer, "__init__", lambda self, u: self.__dict__.update(username=u, sources=set(), agent=None, _part={}))
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: set())
    api._CAN.clear()
    data.asked.clear()
    assert "failed parcels" not in caller().get_data(as_text=True) and "parcel-runs" not in caller().get_data(as_text=True)
    for q in ("how many failed parcels yesterday?", "failed parcels in the parcel-runs index"):
        got = caller("ask", {"question": q}).get_json()
        assert not got["data"]["rows"] and not [s for s in got["data"]["sources"] if s["kind"] != "dashboard"] and not data.asked and "parcel-runs" not in json.dumps(got), got
    assert "parcel-runs" not in json.dumps(caller("route", {"question": "failed parcels yesterday"}).get_json())


def test_no_colleague_is_named_to_another_program(caller, routes, data):  # noqa: F811
    routes(FAILED)
    for tool in ("ask", "route"):
        assert "alice" not in json.dumps(caller(tool, {"question": "failed parcels yesterday"}).get_json())


def test_a_panel_with_the_same_words_does_not_hide_the_data(light, data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    import tests.test_light_mode as played
    from supagent.light.reading import Line, Reading

    monkeypatch.setattr(played, "_readings", lambda cards, odd=True: [Reading(system=c.system, board=c.board, board_title=c.board_title, title=c.title, link=c.link, ident=c.id, compared=True,
                                                                              lines=[Line("robot-3", value=9.0, usual=9.0, change=0.0, verdict="normal")]) for c in cards])
    db.session.add(BoardCard(system="osd", board="k9", panel="1", board_title="Parcels of the day", title="Failed runs by robot", uses=["index:parcel-runs"], spec={}, place=1, type="table", link="https://osd.example.com/k9"))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ROBOT"))
    answer, _t, agent = _ask(monkeypatch, "how many failed runs by robot yesterday?", llm)
    assert "S1: index parcel-runs" in llm.asked[0][0][-1]["content"] and "A panel of the team named \"Failed runs by robot\" reads the index parcel-runs" in llm.asked[0][0][-1]["content"]
    assert "Failed runs by robot" in answer and not agent.read, answer
    _a, _t, agent = _ask(monkeypatch, "Analyse Failed runs by robot", quiet())             # as the page of production asks it: the panel, no LLM
    assert agent.read == [("Failed runs by robot", "last 24 hours")] and agent.calls == 0
    from supagent.models import Known

    db.session.query(Known).delete()
    db.session.commit()
    _a, _t, agent = _ask(monkeypatch, "how many failed runs by robot yesterday?")          # the LLM is away, and nobody asked it before: the panel answers
    assert agent.read == [("Failed runs by robot", "yesterday")]


def test_a_caller_is_made_for_a_real_user_only(caller):
    from supagent.light import api

    for name, user, why in (("a b", "admin", "a caller's name"), ("ok", "nobody-like-this", "no active Superset user")):
        with pytest.raises(ValueError, match=why):
            api.add_caller(name, user)


def test_the_commands(caller, app):
    from supagent.cli import supagent

    run = app.test_cli_runner().invoke
    got = run(supagent, ["api", "add", "bi", "--user", "admin"])
    key = next(x for x in got.output.splitlines() if x.startswith("sup_"))
    assert caller(key=key).status_code == 200 and "bi: reads as admin" in run(supagent, ["api", "list"]).output
    assert "no active" in run(supagent, ["api", "add", "bi2", "--user", "zz"]).output
    assert "removed" in run(supagent, ["api", "remove", "bi"]).output and "no caller is named" in run(supagent, ["api", "remove", "bi"]).output
    run(supagent, ["api", "remove", "mcp"])
    assert "No caller" in run(supagent, ["api", "list"]).output


# ---- suggested by the LLM
def told(*some):
    return {"tool_calls": [{"function": {"name": "suggest_routes", "arguments": json.dumps({"routes": list(some)})}}]}


def test_the_llm_suggests_and_what_cannot_work_is_left_out(routes, data, monkeypatch):  # noqa: F811
    from supagent.light import entities, routing

    monkeypatch.setattr(entities.Viewer, "__init__", lambda self, u: self.__dict__.update(username=u, sources={data.source}, agent=None, _part={}))
    assert [s["ask"] for s in routing.unrouted("alice")] == ["index:parcel-runs"]
    llm = Talk(told({"words": ["failed parcels", "colis en \u00e9chec"], "calculate": "count", "field": "RUN_ID", "only": ["status=failed"], "why": "runs"},
                    {"words": ["lost parcels"], "calculate": "count", "only": ["STATUS=LOST"], "why": "x"}, {"words": ["failed parcels"], "calculate": "count", "only": [], "why": "twice"},
                    {"words": ["run time"], "calculate": "average", "field": "DURATION_S", "only": [], "why": "how long"}, "nonsense"))
    got = routing.suggest("index:parcel-runs", "alice", llm)
    assert [r["words"][0] for r in got["routes"]] == ["failed parcels", "run time"] and got["left_out"] == 2 and "field" not in got["routes"][0]
    assert "STATUS (word, 2 values): FAILED" in llm.asked[0][0][1]["content"] and routing.current()[0] == 0      # nothing is saved
    routes(*got["routes"])
    assert routing.unrouted("alice") == []
    for wrong in ("index:nothing", "dashboard:Grid"):
        with pytest.raises(routing.Refused, match="among what you may read"):
            routing.suggest(wrong, "alice", llm)


def test_the_page_asks_for_suggestions(caller, app, monkeypatch):
    from conftest import login

    from supagent import views
    from supagent.light import routing

    c = app.test_client()
    login(c, "admin")
    post = lambda **b: c.post("/supagent/api/routing/suggest", json=b)  # noqa: E731
    assert isinstance(post().get_json()["sources"], list) and post(ask="index:nothing").status_code == 400
    monkeypatch.setattr(routing, "suggest", lambda ask, user: 1 / 0)
    assert post(ask="index:x").status_code == 502 and "did not answer" in post(ask="index:x").get_json()["error"]
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    assert post().status_code == 403


# ---- a route to a dashboard, and what a route cannot say
def test_a_route_to_a_dashboard_reads_it(routes, light, monkeypatch):  # noqa: F811
    from supagent.light import routing
    from supagent.security import acting_as

    routes({"words": ["shop health", "sant\u00e9 du magasin"], "ask": "dashboard:shop OVERVIEW", "why": "the three panels the shop team looks at"})
    assert routing.current()[1][0].ask == "dashboard:Shop overview"
    answer, _t, agent = _ask(monkeypatch, "shop health yesterday")
    assert agent.route["by"] == "routing" and {t for t, _w in agent.read} == {"Orders per hour", "Payment errors %", "Queue length"}, answer
    with acting_as("admin"):
        got = routing.explain("what is the shop health?", "admin", use_llm=False)
        assert routing.explain("analyse the shop health", "admin", use_llm=False)["decided_by"] == "routing"
    assert got["goes_to"] == "a dashboard (Grafana)" and got["sources"][0]["calculates"] == "3 panels" and got["decided_by"] == "routing"
    # a person who may not open it: passed over, and nothing said of it
    monkeypatch.setattr("supagent.light.agent.LightAgent.may_open", lambda self, system, board: board != "b1")
    answer, _t, agent = _ask(monkeypatch, "shop health yesterday")
    assert not agent.read and "Shop overview" not in answer


def test_a_dashboard_named_in_whole_and_the_state_of_production_are_read_as_before(routes, light, data, monkeypatch):  # noqa: F811
    routes({"words": ["robots"], "ask": "index:parcel-runs", "calculate": "count"}, {"words": ["incidents"], "ask": "index:parcel-runs", "calculate": "count", "only": ["STATUS=FAILED"]})
    for q, boards in (("Warehouse robots", {"Battery level"}), ("analyse the warehouse robots", {"Battery level"}), ("how is production?", None), ("is production healthy?", None)):
        _a, _t, agent = _ask(monkeypatch, q)
        assert not agent.route.get("route") and agent.read and (boards is None or {t for t, _w in agent.read} == boards), q
    answer, _t, agent = _ask(monkeypatch, "any incidents yesterday?", quiet())      # a word of the general state, but the team said what it means
    assert agent.route["by"] == "routing" and "STATUS = FAILED" in answer, answer


def test_a_split_the_source_has_not_is_read_by_the_llm(routes, data, monkeypatch):  # noqa: F811
    routes({"words": ["failed parcels"], "ask": "index:parcel-runs", "calculate": "average", "field": "DURATION_S", "only": ["STATUS=FAILED"]})
    from superset.extensions import db

    data.fields["DURATION_S"].gone_at = __import__("datetime").datetime.utcnow()      # the field left the index since the route was kept
    db.session.commit()
    answer, _t, agent = _ask(monkeypatch, "failed parcels yesterday", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert agent.calls == 1 and agent.route["by"] == "routing and the LLM" and "STATUS = FAILED" in answer


def test_the_entry_written_as_text_in_the_catalog_is_checked(routes):
    from supagent.knowledge.catalog import CatalogError, save_entry
    from supagent.light import routing

    routes(FAILED)
    e = {"title": routing.TITLE, "classification": "routing", "category": "Routing", "fmt": "yaml"}
    from superset.extensions import db

    from supagent.models import Entry

    row = db.session.query(Entry).filter(Entry.classification == "routing").one()
    for wrong in ("routes: [{words: [x parcels]}]", "- a", "routes: [{words: [x parcels], ask: 'index:a', calculate: guess}]"):
        with pytest.raises(CatalogError):
            save_entry({**e, "content": wrong}, "alice", row.id, row.version)
        db.session.rollback()
    save_entry({**e, "content": "routes:\n- words: [late parcels]\n  ask: metric:conveyor_stops_total\n"}, "alice", row.id, row.version)
    assert [r.words for r in routing.current()[1]] == [["late parcels"]]


def test_a_question_about_links_goes_to_the_map(routes, monkeypatch, light):  # noqa: F811
    from supagent.light import routing
    from supagent.security import acting_as

    monkeypatch.setattr("supagent.light.agent.LightAgent._linked", lambda self, q: "linked")
    with acting_as("admin"):
        assert routing.explain("what is linked to srv-1?", "admin")["goes_to"] == "the map"


# ---- what a question limits by a number, and a split by a field of several words
def test_a_limit_on_a_number_is_asked(data, monkeypatch):  # noqa: F811
    from supagent.light import measures

    q = "how many failed runs longer than 2 hours yesterday?"
    data.asked.clear()
    answer, _t, agent = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", only=["STATUS=FAILED", "DURATION_S > 2h"])))
    assert "DURATION_S > 7200" in answer and "Not limited" not in answer and any('"DURATION_S" > 7200' in s for s in data.asked), data.asked
    answer, _t, agent = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert "**Not limited to \u201clonger than 2 hours\u201d**" in answer                 # left out by the LLM: said, never lost
    assert measures._condition("A", "<=", ["1.5"]).endswith("<= 1.5") and measures.told_of([["A", ">=", ["3"]]]) == "A >= 3"
    with pytest.raises(ValueError):
        measures._condition("A", ">", ["1 OR 1=1"])


@pytest.mark.parametrize("written, unit, wants", [("DURATION_S > 2", "seconds", "> 7200"), ("DURATION_S > 120", "seconds", "> 7200"), ("DURATION_S > 2h", "minutes", "> 120"), ("DURATION_S > 7200", None, None), ("DURATION_S > 2h", None, None)])
def test_the_number_is_the_questions_never_the_llms(data, monkeypatch, written, unit, wants):  # noqa: F811
    from superset.extensions import db

    data.fields["DURATION_S"].unit = unit
    db.session.commit()
    data.asked.clear()
    answer, _t, _a = _ask(monkeypatch, "how many failed runs longer than 2 hours yesterday?", Talk(*[form(source="S1", calculate="count", only=["STATUS=FAILED", written])] * 2))
    if wants:
        assert f"DURATION_S {wants}" in answer and "Not limited" not in answer
    else:                                                     # its unit is not known: never a guess, and it is said
        assert "Not limited to \u201clonger than 2 hours\u201d" in answer and not any("DURATION_S" in s for s in data.asked)


def test_two_limits_are_each_their_own(data):  # noqa: F811
    from supagent.light import asking

    some = [asking._card("S1", data.index, set(), [], set(), set())]
    q = "failed runs of more than 1 hour and less than 3 hours"
    got = asking.checked({"source": "S1", "calculate": "count", "only": ["DURATION_S>3600", "DURATION_S<3h"]}, some, q=q)
    assert got["only"] == [["DURATION_S", ">", ["3600"]], ["DURATION_S", "<", ["10800"]]] and asking.limits_said(q) == "more than 1 hour, less than 3 hours"
    assert asking.without_limit(q) == "failed runs of and"
    with pytest.raises(asking.Wrong, match="is not in the question"):
        asking.checked({"source": "S1", "calculate": "count", "only": ["DURATION_S>500"]}, some, q=q)


@pytest.mark.parametrize("text, unit, n", [("1h", "seconds", 3600), ("an hour", "minutes", 60), ("90 min", "s", 5400), ("250ms", "seconds", 0.25), ("2 days", "CPU hours", 48), ("5,000", "EUR", 5000), ("1.5", "", 1.5),
                                           ("1,5", "", 1.5), ("80%", "percent", 80), ("2M", "EUR", 2e6), ("12 tasks", "", 12), ("3 hours", "", None), ("many", "", None), ("1.2.3", "", None), ("half an hour", "seconds", 1800), ("une demi-heure", "minutes", 30), ("two hours", "s", 7200), ("80%", "ratio", 0.8), ("80%", "", None),
                                           ("3 tasks", "seconds", None), ("30m", "", None), ("5k", "", 5000)])
def test_an_amount_is_put_in_the_unit_of_its_field(ctx, text, unit, n):
    from supagent.light import asking

    if n is None:
        with pytest.raises(asking.Wrong):
            asking.amount(text, unit)
    else:
        assert asking.amount(text, unit) == pytest.approx(n)


@pytest.mark.parametrize("q, said", [("jobs that ran more than one hour", "more than one hour"), ("trades above 5,000 EUR", "above 5,000 eur"), ("servers over 80% cpu", "over 80%"), ("jobs de plus de 30 minutes", "plus de 30 minutes"),
                                     ("jobs of at least 2h", "at least 2h"), ("failed jobs over the last 24 hours", ""), ("failed jobs over 24 hours", ""), ("more failed jobs than usual", ""), ("cpu of srv-1", ""),
                                     ("jobs that failed more than 3 days ago", "")])
def test_what_is_a_limit_and_what_is_a_period(ctx, q, said):
    from supagent.light import asking

    assert asking.limits_said(q) == said


def test_a_split_by_a_name_of_several_words(routes, data, monkeypatch):  # noqa: F811
    routes(FAILED)
    answer, _t, agent = _ask(monkeypatch, "failed parcels by error category yesterday", quiet())
    assert agent.calls == 0 and "by ERROR_CATEGORY" in answer, answer
    answer, _t, agent = _ask(monkeypatch, "how many runs of the robots per error category yesterday?", Talk(form(source="S1", calculate="count", by="STATUS")))
    assert "by ERROR_CATEGORY" in answer and "by STATUS" not in answer                      # what the question writes wins over the LLM


def test_a_limit_is_refused_where_it_means_nothing(data):  # noqa: F811
    from supagent.light import asking

    some = [asking._card("S1", data.index, set(), [], set(), set()), asking._card("S2", data.metric, set(), [], set(), set())]
    for form_, why in (({"source": "S1", "only": ["STATUS>3"]}, "no number field"), ({"source": "S2", "only": ["belt>3"]}, "no number field")):
        with pytest.raises(asking.Wrong, match=why):
            asking.checked({"calculate": "count", **form_}, some)


def test_the_words_of_a_limit_do_not_choose_the_source(data):  # noqa: F811
    from supagent.light import asking

    assert asking.without_limit("trades above 5,000 EUR yesterday") == "trades yesterday" and asking.without_limit("cpu of srv-1") == "cpu of srv-1"
    assert asking.without_limit("\u00c9checs de plus de 30 minutes hier").lower().endswith("checs de hier")


def test_a_title_with_a_colon_is_not_cut(ctx):
    from supagent.light import say

    assert say._beside("**Runs (for all, not only EUR: it has no currency)**: 581, usually 633") == "581, usually 633" and say._beside("**File** : 3") == "3"


def test_the_words_of_a_split_are_no_values(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder

    data.fields["ZONE"].stats = {"values": ["ERROR", "NORTH", "SOUTH"], "cardinality": 3}
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    split = lambda: Talk(form(source="S1", calculate="count", by="ERROR_CATEGORY"))  # noqa: E731
    answer, _t, _a = _ask(monkeypatch, "how many runs per error category yesterday?", split())
    assert "by ERROR_CATEGORY" in answer and "= ERROR" not in answer and "ot limited" not in answer, answer
    answer, _t, _a = _ask(monkeypatch, "how many runs of ERROR per error category yesterday?", split())      # written as the value is: the value
    assert "ZONE = ERROR" in answer, answer


def test_a_panels_source_joins_the_others(data, monkeypatch):  # noqa: F811
    """A counter behind a panel hid the index that has the durations."""
    from supagent.light import asking, finder

    q = "average duration of the failed runs"
    ix = finder.index()
    near = [ix.hit(d, 100.0, 1.0, True) for d in ix.by_name["conveyor_stops_total"]][:1]
    some = asking.cards(q, finder.words_of(q), {data.source}, lambda d: True, near=near)
    assert [c.name for c in some] == ["conveyor_stops_total", "parcel-runs"] and [c.key for c in some] == ["S1", "S2"]


@pytest.mark.parametrize("q, by", [("which robot has the most failed runs?", "ROBOT"), ("failed runs by zone", "ZONE"), ("failed runs by error category and zone", "ERROR_CATEGORY"), ("which robot fails most by zone?", "ZONE"),
                                   ("quel robot a le plus d'\u00e9checs ?", "ROBOT"), ("failed runs by the hour", ""), ("failed runs", ""), ("which one is higher?", "")])
def test_the_split_is_the_questions_when_the_program_knows_it(data, q, by):  # noqa: F811
    from supagent.light import asking

    assert asking.split_in(q, asking._card("S1", data.index, set(), [], set(), set())) == by


def test_a_name_that_one_field_alone_holds_is_that_field(data):  # noqa: F811
    from supagent.light import asking

    some = [asking._card("S1", data.index, set(), [], set(), set())]
    got = asking.checked({"source": "S1", "calculate": "average", "field": "duration", "only": ["DURATION>1h", "CATEGORY=JAM"]}, some)
    assert got["measure"][0] == data.fields["DURATION_S"].id and got["only"] == [["DURATION_S", ">", ["3600"]], ["ERROR_CATEGORY", "=", ["JAM"]]]
    some[0].fields["DURATION_MAX_S"] = "number"
    with pytest.raises(asking.Wrong, match="has no field duration"):                         # two hold it: said, never guessed
        asking.checked({"source": "S1", "calculate": "average", "field": "duration"}, some)


def test_a_route_opens_no_source_to_who_may_not_read_it(caller, routes, data, monkeypatch):  # noqa: F811
    """The team's route is for everybody, the figures are not: neither a figure, nor the name of the source, nor what the team wrote of it."""
    from supagent.light.agent import LightAgent

    routes({"words": ["blue heron"], "ask": "index:parcel-runs", "calculate": "count", "only": ["STATUS=FAILED"], "why": "one document for each run"})
    got = caller("ask", {"question": "blue heron yesterday"}).get_json()
    assert got["data"]["decided_by"] == "routing" and "parcel-runs" in got["text"] and got["data"]["rows"]
    monkeypatch.setattr(LightAgent, "sources", lambda self: set())
    for tool in ("ask", "route"):
        got = caller(tool, {"question": "blue heron yesterday"}).get_json()
        assert not got["data"].get("rows") and not got["data"].get("sources"), got
        assert "parcel-runs" not in str(got) and "one document" not in str(got), got


def test_an_llm_that_is_late_is_said_never_the_datas_fault(caller, data, monkeypatch):  # noqa: F811
    """It said "the indices have nothing that fits" when they had not been asked, and counted all the runs for "failed runs"."""
    late = lambda: Talk(TimeoutError("30 s"))  # noqa: E731
    answer, _t, agent = _ask(monkeypatch, "how many broken runs by zone yesterday?", late())
    assert answer.startswith("**The LLM did not answer in time**") and "480" not in answer and "did not answer in time" in agent.route["said"], answer
    answer, _t, _a = _ask(monkeypatch, "combien de runs broken par zone hier ?", late())
    assert "**Le LLM n'a pas r\u00e9pondu \u00e0 temps**" in answer and "480" not in answer, answer
    answer, _t, _a = _ask(monkeypatch, "how many runs by zone yesterday?", late())                              # every word is used: the figure is right without it
    assert "**SOUTH** has the highest value: **480**" in answer and "ot limited" not in answer, answer


def test_a_word_that_was_not_used_is_said(caller, data, monkeypatch):  # noqa: F811
    """The LLM said that no source fits: the code reads the nearest one, and says what it left out."""
    none = Talk(form(source="none", calculate="count"))
    answer, _t, _a = _ask(monkeypatch, "how many broken runs by zone yesterday?", none)
    assert "**Not limited to \u201cbroken\u201d**" in answer and "480" in answer, answer
    assert _a.notes and _a.notes[0].startswith("Not limited to \u201cbroken\u201d"), _a.notes


def test_other_programs_get_what_the_answer_says_of_its_figures(caller, data, monkeypatch):  # noqa: F811
    from supagent import llm

    monkeypatch.setattr(llm, "LLM", lambda *a, **k: Talk(form(source="none", calculate="count"), form(source="none", calculate="count")))
    got = caller("ask", {"question": "how many broken runs by zone yesterday?"}).get_json()["data"]
    assert got["notes"] and got["notes"][0].startswith("Not limited to \u201cbroken\u201d"), got
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: Talk(TimeoutError("30 s"), TimeoutError("30 s")))
    for tool in ("ask", "route"):
        got = caller(tool, {"question": "how many broken runs by zone yesterday?"}).get_json()
        assert "The LLM did not answer in time" in got["text"] and not got["data"].get("rows") and not got["data"].get("sources"), got


def test_the_dashboards_say_that_the_llm_was_late(caller, data, monkeypatch):  # noqa: F811
    from supagent.light.agent import LightAgent

    real = LightAgent._of_panels
    seen = []
    monkeypatch.setattr(LightAgent, "_of_panels", lambda self, *a, **k: seen.append(1) or real(self, *a, **k))
    talk = Talk(TimeoutError("30 s"), "The parcels were late at 10:00.")
    answer, _t, agent = _ask(monkeypatch, "longest queue length by shop yesterday?", talk)
    assert agent._silent and seen and answer.startswith("**The LLM did not answer in time**") and "What the dashboards show of it" in answer and "usually 6" in answer, answer
    assert len(talk.asked) == 1 and "at 10:00" not in answer, answer      # silent once: its explanation is not waited for


def test_a_text_is_cut_between_two_words(app):
    from supagent.light.cards import cut

    assert cut("one record for each run of a job, with its duration", 34) == "one record for each run of a job\u2026"
    assert cut("one record for each run", 23) == "one record for each run" and cut("a" * 50, 20) == "a" * 19 + "\u2026" and cut("", 5) is None


def test_the_figures_that_are_ready_here_are_named(data, monkeypatch):  # noqa: F811
    from supagent.light import resources

    monkeypatch.setattr(resources, "find", lambda keys, where, sources, first=(): [(1, k, 0) for k in ("cpu", "oracle connections", "down")])
    assert resources.readable({1}) == ["CPU usage", "servers down", "Oracle connections"]
