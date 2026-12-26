"""The light chat, path by path (light/agent.py): what each kind of question reads, the words it answers with when there is
nothing to read, the LLM's own reads and its slips. Two played dashboards of a shop, a played LLM (tests/test_light_mode)."""
from __future__ import annotations

import datetime as dt
import json
import re

import pytest

from test_light_mode import NOW, Said, Talk, _ask, _set, light  # noqa: F401


def ask(monkeypatch, q, *answers, **kw):
    return _ask(monkeypatch, q, Talk(*answers) if answers else None, **kw)


def tool(name, **args):
    return {"content": "", "tool_calls": [{"id": "c1", "function": {"name": name, "arguments": json.dumps(args)}}]}


def cards(title=None):
    from superset.extensions import db

    from supagent.models import BoardCard

    return {c.title: c.id for c in db.session.query(BoardCard)} if title is None else db.session.query(BoardCard).filter_by(title=title).first().id


def metric(light_source, name="shop_orders_total", **facts):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    o = KObject(source_id=light_source, kind="metric", name=name, parent="", metric_type="counter", stats={"labels": ["app", "le"]}, **facts)
    db.session.add(o)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    return o.id


@pytest.fixture()
def named(light, monkeypatch):  # noqa: F811
    """A metric of the shop, its reads played: what is asked of it is kept."""
    from supagent.light import agent as A
    from supagent.light import measures
    from supagent.light.reading import Line, Reading

    ident, asked = metric(light), []

    def read_named(username, items, shared, seconds):
        asked.append((items, dict(shared.where), shared.window.label))
        r = Reading("metric", "", "light-metrics", "shop_orders_total, total over the period", lines=[Line("web", value=1200.0, usual=1180.0, change=1.7, verdict="normal")], query="q")
        r.compared = True
        return [r]

    monkeypatch.setattr(measures, "read_named", read_named)
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {light})
    return ident, asked


# ---- what is said without reading
@pytest.mark.parametrize("q, said", [
    ("hello", "Ask me for example"), ("Bonjour", "Comment va la production"), ("what can you do?", "How is production?"), ("thanks!", "welcome"), ("???", "Ask me for example"),
    ("Which dashboards do you know?", "3 dashboards"), ("list the kibana dashboards", "1 dashboard"), ("create a dashboard for the pools", "dashboard")])
def test_answers_that_read_nothing(light, monkeypatch, q, said):  # noqa: F811
    answer, _t, agent = ask(monkeypatch, q)
    assert said in answer and not agent.read


def test_a_long_list_of_dashboards_is_cut_and_said(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import BoardCard

    db.session.add_all([BoardCard(system="grafana", board=f"n{i}", panel="", board_title=f"Team {i:02d}", title=f"Team {i:02d}", uses=[], spec={}, place=0) for i in range(50)])
    db.session.commit()
    answer, _t, _a = ask(monkeypatch, "Which dashboards do you know?")
    assert "**Grafana** (52)" in answer and answer.count("Team ") < 20 and "more" in answer.splitlines()[-1]


def test_no_dashboard_at_all(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    db.session.query(BoardCard).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    for q in ("Which dashboards do you know?", "How is production?"):
        assert "dashboard" in ask(monkeypatch, q)[0]


def test_production_without_a_chosen_dashboard(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import BoardCard

    _set(light__status_boards=[])
    assert {t for t, _w in ask(monkeypatch, "How is production?")[2].read} == {"Orders per hour", "Payment errors %", "Queue length"}      # "overview" in its title
    db.session.query(BoardCard).filter(BoardCard.board == "b1").update({"board_title": "Shop"})
    db.session.commit()
    assert {t for t, _w in ask(monkeypatch, "How is production?")[2].read} >= {"Orders per hour", "Battery level"}                          # three dashboards: all of them
    db.session.add_all([BoardCard(system="grafana", board=f"n{i}", panel="", board_title=f"Team {i}", title=f"Team {i}", uses=[], spec={}, place=0) for i in range(4)])
    db.session.commit()
    answer = ask(monkeypatch, "How is production?")[0]
    assert "- Team 0 (Grafana)" in answer


def test_panels_past_the_most_are_a_part_of_each_dashboard_and_said(light, monkeypatch):  # noqa: F811
    _set(light__status_boards=["Shop overview", "Warehouse robots"], light__max_panels=2)
    try:
        answer, _t, agent = ask(monkeypatch, "How is production?")
        assert {t for t, _w in agent.read} == {"Orders per hour", "Battery level"} and "2 more panels of Shop overview, Warehouse robots were not read" in answer
    finally:
        _set(light__max_panels=None)


# ---- a choice between dashboards
def test_two_dashboards_of_the_same_words_are_a_choice(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    db.session.add(BoardCard(system="grafana", board="b3", panel="", board_title="Warehouse trucks", title="Warehouse trucks", uses=[], spec={}, place=0))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    answer, trace, _a = ask(monkeypatch, "warehouse dashboard")
    assert "1. Warehouse" in answer and "2. Warehouse" in answer
    pick = 1 if "1. Warehouse robots" in answer else 2
    for reply in (str(pick), "the first" if pick == 1 else "the second one", "Warehouse robots"):
        _answer, _t, agent = ask(monkeypatch, reply, earlier=[Said(trace)])
        assert [t for t, _w in agent.read] == ["Battery level"], reply
    assert not ask(monkeypatch, "9", earlier=[Said(trace)])[2].read
    db.session.query(BoardCard).filter(BoardCard.board == "b2").delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    gone, _t, agent = ask(monkeypatch, str(pick), earlier=[Said(trace)])
    assert gone.startswith("I found nothing here about") and not agent.read             # the one chosen is there no more


# ---- a metric by its name
def test_a_metric_its_split_its_aggregate_and_the_follow_up(named, monkeypatch):
    ident, asked = named
    answer, trace, _a = ask(monkeypatch, "shop_orders_total by app yesterday")
    assert asked[-1] == ([(ident, ["app"], None)], {}, "yesterday") and "1,200" in answer
    ask(monkeypatch, "maximum of shop_orders_total")
    assert asked[-1][0] == [(ident, [], "max")]
    for q, agg in (("p95 of shop_orders_total", "p95"), ("lowest shop_orders_total", "min"), ("average shop_orders_total", "avg"), ("total shop_orders_total", "sum"), ("distinct shop_orders_total", "distinct")):
        ask(monkeypatch, q)
        assert asked[-1][0][0][2] == agg, q
    ask(monkeypatch, "and last 3 hours?", earlier=[Said(trace)])
    assert asked[-1] == ([(ident, ["app"], None)], {}, "last 3 hours")
    ask(monkeypatch, "et la même chose ?", earlier=[Said(trace)])
    assert asked[-1][2] == "same period" or asked[-1][2] == "même période"


# ---- the LLM reads more by itself
def test_the_llm_reads_a_metric_and_a_panel_by_their_ids(named, monkeypatch):
    ident, asked = named
    _set(light__max_llm_calls=4)
    robots = cards("Battery level")
    answer, trace, agent = ask(monkeypatch, "Which queue is the highest on Shop overview?", tool("read_metric", id=f"M{ident}", by="app", only="app=RISK", aggregate="sum", period="yesterday"),
                               tool("read_dashboard", id=f"P{robots}"), tool("search", words="orders of the shop"), "Queue length: orders at 33, usual 6.")
    told = [m["content"] for m in agent._llm.asked[-1][0] if m["role"] == "tool"]
    assert asked == [([(ident, ["app"], "sum")], {"app": "RISK"}, "yesterday")] and "1,200" in told[0] and "robot-07" in told[1] and f"M{ident}" in told[2]
    assert "33" in answer and ("Battery level", "last 24 hours") in agent.read


def test_what_the_llm_reads_again_is_not_counted_twice(named, monkeypatch):
    """(Seen with a small model: "6 of 10 figures need attention" on a dashboard of 5, read a second time at its request.)"""
    from supagent.light import agent as A
    from supagent.models import BoardCard
    from superset.extensions import db

    board = db.session.query(BoardCard).filter(BoardCard.board_title == "Shop overview", BoardCard.panel == "").first()
    a = A.LightAgent("admin")
    one = cards("Queue length")
    t = A.Target(cards=[p.id for p in a._panels([(board.system, board.board)])], window=A.W.default(NOW))
    assert f"D{board.id}" not in "".join(a._available("shop overview", t)) and f"D{board.id}" in "".join(a._available("shop overview", A.Target(cards=[])))
    _set(light__max_llm_calls=4)
    answer, _trace, agent = ask(monkeypatch, "Analyse Shop overview", tool("read_dashboard", id=f"D{board.id}"), tool("read_dashboard", id=f"P{one}", period="yesterday"),
                                tool("read_dashboard", id=f"P{cards('Battery level')}"), "Queue length: orders at 33, usual 6.")
    told = [m["content"] for m in agent._llm.asked[-1][0] if m["role"] == "tool"]
    assert told[0] == "It is what you were given above: answer from it." and len(told) == 3
    first = ask(monkeypatch, "Analyse Shop overview", "Queue length: orders at 33, usual 6.")[0].split("\n")[0]
    count = lambda x: int(re.search(r"of (\d+) figures", x).group(1))  # noqa: E731
    assert count(answer.split("\n")[0]) == count(first) + 1, (answer, first)            # the panel of another dashboard, not the one of yesterday


@pytest.mark.parametrize("call, said", [
    (tool("read_metric", id="M999999"), "no metric or field M999999"), (tool("read_dashboard", id="P999999"), "no dashboard or panel P999999"), (tool("read_dashboard", id="Shop"), "give an id"),
    (tool("delete_all"), "There is no tool delete_all"), (tool("search", words="zzz"), "Nothing has these words"),
    ({"content": "", "tool_calls": [{"function": {"name": "search", "arguments": "{"}}]}, "not JSON")])
def test_a_wrong_call_of_the_llm_is_answered_in_words(light, monkeypatch, call, said):  # noqa: F811
    _set(light__max_llm_calls=3)
    _answer, _t, agent = ask(monkeypatch, "Which queue is the highest on Shop overview?", call, "Queue length: orders at 33.")
    assert said in [m["content"] for m in agent._llm.asked[-1][0] if m["role"] == "tool"][0]


def test_an_llm_that_says_nothing_or_only_false_figures_leaves_the_figures(light, monkeypatch):  # noqa: F811
    for answers in ((RuntimeError("HTTP 500 from the gateway"),), (RuntimeError("llm.base_url is not configured"),), (RuntimeError("connection refused"),), (RuntimeError("timed out"),),
                    ({"content": ""},), ("The queue is at 98765.", "It is at 98765.")):
        answer = ask(monkeypatch, "Which queue is the highest on Shop overview?", *answers)[0]
        assert "33" in answer and "98765" not in answer


def test_stopped_by_the_user_while_the_llm_writes(light, monkeypatch):  # noqa: F811
    from supagent.runner import Cancelled

    with pytest.raises(Cancelled):
        ask(monkeypatch, "Which queue is the highest on Shop overview?", Cancelled("stopped by the user"))
    from supagent.light import agent as A

    a = A.LightAgent("admin", on_step=lambda s: None, should_stop=lambda: True)
    with pytest.raises(Cancelled):
        a._step("find")
    a.close()


# ---- pages of the team, map, values
def test_answered_from_the_teams_pages_alone(light, monkeypatch):  # noqa: F811
    from supagent.light import pages

    page = pages.Passage(title="On call", text="For the grid, call the grid desk: 4242.", link="https://wiki.example/oncall", names=["grid"]) if "names" in pages.Passage.__dataclass_fields__ else None
    if page is None:
        fields = {n: "" for n in pages.Passage.__dataclass_fields__}
        fields.update(text="For the grid, call the grid desk: 4242.", **({"title": "On call"} if "title" in fields else {}))
        page = pages.Passage(**fields)
    monkeypatch.setattr(pages, "find", lambda names, words, own=False: [page])
    monkeypatch.setattr(pages, "sources", lambda found: "On call")
    q = "whom do I call for the zorgblatt?"
    assert "4242" in ask(monkeypatch, q, "Call the grid desk: 4242.")[0]
    assert "4242" in ask(monkeypatch, q, RuntimeError("no LLM"))[0]                      # the passage itself
    _set(light__max_llm_calls=0)
    assert "4242" not in ask(monkeypatch, q)[0]
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "code_only", True)
    assert "- For the grid" in ask(monkeypatch, q)[0]


def test_a_map_that_fails_does_not_stop_the_dashboards(light, monkeypatch):  # noqa: F811
    from supagent.light import linked

    monkeypatch.setattr(linked, "answer", lambda *a: (_ for _ in ()).throw(RuntimeError("no map")))
    assert "Queue length" in ask(monkeypatch, "How is production?")[0]


def test_a_value_of_the_data_finds_the_panels_that_can_show_it(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import agent as A
    from supagent.light import finder
    from supagent.models import BoardCard, KObject

    db.session.add_all([KObject(source_id=light, kind="index", name="parcels", parent="", stats={}),
                        KObject(source_id=light, kind="field", name="CARRIER", parent="parcels", data_type="keyword", stats={"values": ["FASTSHIP"]})])
    db.session.query(BoardCard).filter(BoardCard.title == "Battery level").update({"spec": {"queries": [{"expr": 'robot_battery{carrier=~".*"}'}]}}, synchronize_session=False)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {light})
    _answer, _t, agent = ask(monkeypatch, "FASTSHIP")
    assert {t for t, _w in agent.read} == {"Late parcels by carrier", "Battery level"}


def test_what_only_meaning_finds_is_shown_to_the_llm_and_never_proposed(light, monkeypatch):  # noqa: F811
    from supagent.light import agent as A
    from supagent.light import finder

    ident = metric(light, "voltage_of_the_grid")
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {light})
    monkeypatch.setattr(finder, "by_meaning", lambda q, n: [ident, 999999])
    from tests.test_asking_0150 import form

    answer, _t, agent = ask(monkeypatch, "electricity zorg", form(source="none", calculate="count"))      # (its card is shown to the LLM, which says that it is not that)
    assert answer.startswith("I found nothing here about") and "voltage" not in answer and "Teach" in answer and not agent.read


# ---- made ready in the background
def test_the_page_makes_the_production_panels_ready_and_a_cut_reading_is_finished(light, monkeypatch, app):  # noqa: F811
    from supagent.light import agent as A

    got, started = [], []

    class Now:
        def __init__(self, target=None, **kw):
            started.append(kw.get("name"))
            self.run = target

        def start(self):
            pass

    monkeypatch.setattr(A, "read_cards", lambda user, some, shared, seconds: got.append((user, [c.title for c in some], shared.within, seconds)))
    monkeypatch.setattr(A.threading, "Thread", Now)
    monkeypatch.setattr(Now, "start", lambda self: self.run())
    monkeypatch.setattr(A.db.session, "remove", lambda: None)
    A._PREPARED.clear()
    A.prepare("admin")
    A.prepare("admin")                                                                  # once in four minutes
    assert got == [("admin", ["Orders per hour", "Payment errors %", "Queue length"], 290, 60)]
    w = A.W.default(NOW)
    A._PREPARED[("old",)] = 0.0
    A._finish("admin", [cards("Queue length")], w, {})
    A._finish("admin", [cards("Queue length")], w, {})
    assert got[1][1:] == (["Queue length"], 600, 90) and len(got) == 2 and ("old",) not in A._PREPARED
    A._ahead("admin", lambda agent: (_ for _ in ()).throw(RuntimeError("x")), {}, 1)       # logged, never raised
    A._PREPARED.clear()
    _set(light__status_boards=["No such title"], light__prepare=False)
    A.prepare("admin")
    assert len(got) == 2                                                                # switched off
    _set(light__prepare=None)
    monkeypatch.setattr(A.LightAgent, "_overview", lambda self, q, w, only=None: "which one?")
    A.prepare("admin")
    assert len(got) == 2                                                                # no dashboard says the state: nothing to read


@pytest.mark.parametrize("text, shown", [
    ("## Title\nThe queue is full (P12, M3).\nSource: Grafana", "The queue is full."), ("<tool_call>{}</tool_call>It is 3.", "It is 3."), ("It is 3.\"}}", "It is 3."), ("a\n## Part\nb", "a\n**Part**\nb")])
def test_what_the_page_shows_of_the_llms_text(app, text, shown):
    from supagent.light.agent import tidy

    assert tidy(text) == shown


def test_the_window_of_a_follow_up_in_another_language(named, monkeypatch):
    _ident, asked = named
    _answer, trace, _a = ask(monkeypatch, "shop_orders_total yesterday")
    trace[0]["args"]["state"]["french"] = True
    ask(monkeypatch, "and by app what is it?", earlier=[Said(trace)])
    assert asked[-1][2] in ("same period", "même période") and isinstance(NOW, dt.datetime)


@pytest.mark.parametrize("q, period", [("What happened at 04:15?", "around 04:15"), ("How was the weekend?", "19/09 to 20/09"), ("Que s'est-il passé hier soir ?", "hier soir"), ("Since midnight?", "since midnight")])
def test_a_period_alone_asks_for_production_at_that_time(light, monkeypatch, q, period):  # noqa: F811
    from supagent.light import agent as A

    asked = []
    monkeypatch.setattr(A.LightAgent, "_overview", lambda self, q_, window, only=None: asked.append(window) or "the overview")
    assert ask(monkeypatch, q)[0] == "the overview" and asked[0].label == period


def test_what_the_llm_adds_does_not_hold_the_answer(light, monkeypatch):  # noqa: F811
    """(0.14.1) An analysis waited 50 s: the LLM read a second dashboard, slow, for as long as the first one may take."""
    from supagent.light import agent as A
    from supagent.security import acting_as
    from test_light_mode import _readings

    asked = []

    def read_cards(username, some, shared, seconds, **kw):
        asked.append(([c.title for c in some], seconds))
        return _readings(some, True)

    monkeypatch.setattr(A, "read_cards", read_cards)
    for most, extra in ((30, A.EXTRA_S), (5, 5.0)):
        _set(light__read_seconds=most)
        asked.clear()
        with acting_as("admin"):
            agent = A.LightAgent("admin", llm=Talk(tool("read_dashboard", id=f"P{cards('Battery level')}"), "Queue length: orders at 33, usual 6."))
            agent.before([])
            agent.ask("Analyse Shop overview", [])
        assert [s for _t, s in asked] == [float(most), extra] and asked[1][0] == ["Battery level"]


@pytest.mark.parametrize("french", [False, True])
def test_what_the_llm_asked_for_and_did_not_get_is_said(light, monkeypatch, french):  # noqa: F811
    """(0.14.2) The analysis said nothing of the second dashboard it had wanted, slow that day."""
    from supagent.light import agent as A
    from supagent.security import acting_as
    from test_light_mode import _readings

    finished = []
    monkeypatch.setattr(A, "_finish", lambda *a: finished.append(a[1]))

    def read_cards(username, some, shared, seconds, **kw):
        got = _readings(some, True)
        if some[0].title == "Battery level":
            got[0].status, got[0].reason, got[0].lines = state, "not read in the time given" if state == "late" else "its server cannot be reached", []
        return got

    monkeypatch.setattr(A, "read_cards", read_cards)
    for state, reason, soon in (("late", ("not read in the time given", "pas lu dans le temps imparti"), True), ("error", ("its server cannot be reached", "son serveur est injoignable"), False)):
        finished.clear()
        with acting_as("admin"):
            agent = A.LightAgent("admin", llm=Talk(tool("read_dashboard", id=f"P{cards('Battery level')}"), "Queue length: orders at 33, usual 6."))
            agent.before([])
            answer, _trace = agent.ask("Analyse le tableau de bord Shop overview" if french else "Analyse Shop overview", [])
        wanted = next(x for x in answer.split("\n") if x.startswith(("Also wanted", "Cherché aussi")))
        assert wanted.startswith("Cherché aussi" if french else "Also wanted") and reason[french] in wanted and "Warehouse" in wanted
        assert (("redemandez" if french else "ask again") in wanted) is soon and bool(finished) is soon


@pytest.mark.parametrize("period, counted", [("", True), ("last 24 hours", True), ("the last 24h", True), ("yesterday", False)])
def test_the_headline_counts_what_the_llm_read_for_the_same_period(light, monkeypatch, period, counted):  # noqa: F811
    """(0.14.2) "All normal: 4 panels read" stood above "the web services had a problem"."""
    first = ask(monkeypatch, "Analyse Shop overview", "Queue length: orders at 33, usual 6.")[0].split("\n")[0]
    then = ask(monkeypatch, "Analyse Shop overview", tool("read_dashboard", id=f"P{cards('Battery level')}", **({"period": period} if period else {})), "Queue length: orders at 33, usual 6.")[0].split("\n")[0]
    count = lambda x: int(re.search(r"of (\d+) figures", x).group(1))  # noqa: E731
    assert count(then) == count(first) + counted
    again = ask(monkeypatch, "Analyse Shop overview", tool("read_dashboard", id=f"P{cards('Queue length')}", **({"period": period} if period else {})), "Queue length: orders at 33, usual 6.")[2]
    told = [m["content"] for m in again._llm.asked[-1][0] if m["role"] == "tool"][0]
    assert (told == "It is what you were given above: answer from it.") is counted


def test_a_panel_not_read_is_said_once():
    """(0.14.2) The LLM made a point of "Runs in PPL: no value available", and the page says it under the answer with its reason."""
    from types import SimpleNamespace as N

    from supagent.light.agent import said_once

    text = "Durations are up.\n\n- **Runs in PPL**: no value available; its query is written in PPL.\n- **Runs**: 12 failed, usually 3.\n- Runs in PPL: 7 failed."
    assert said_once(text, [N(title="Runs in PPL"), N(title="Runs")]) == "Durations are up.\n\n- **Runs**: 12 failed, usually 3.\n- Runs in PPL: 7 failed."
    assert said_once("- Runs in PPL: no value.", [N(title="Runs in PPL")]) == "- Runs in PPL: no value." and said_once(text, []) == text     # never an empty answer
