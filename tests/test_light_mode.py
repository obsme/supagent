"""(0.13.0) The light mode: finding among many names, reading, saying, reports, learning, the one-page wiki, the page's
settings. The systems and the LLM are played; each value read by the code is checked against figures written here."""
from __future__ import annotations

import datetime as dt
import json
import threading
import time

import pytest

from conftest import login

NOW = dt.datetime(2026, 9, 24, 23, 32)


def _set(**values):
    from superset.extensions import db

    from supagent import settings

    for k, v in values.items():
        settings.set_value(k.replace("__", "."), v, "test")
    db.session.commit()


@pytest.fixture()
def light(ctx, monkeypatch):
    """The light mode on, with two dashboards of a played Grafana and one of Kibana; everything put back after."""
    from superset.extensions import db

    from supagent import agent as classic
    from supagent.light import agent as A
    from supagent.light import finder, reading
    from supagent.models import BoardCard, Chunk, Doc, KObject, Setting, Source

    keys = ("light.enabled", "light.status_boards", "light.max_llm_calls", "light.meaning", "learn.essential_only", "docs.single_page")
    db.session.query(BoardCard).delete()
    _set(light__enabled=True, light__status_boards=["Shop overview"], light__meaning=False, learn__essential_only=True)
    monkeypatch.setattr(A, "systems", lambda user=None: ["superset", "grafana", "osd"])
    monkeypatch.setattr(A.cards, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(classic, "now", lambda: NOW)
    source = db.session.query(Source).filter(Source.database_id == 9001).first() or Source(
        database_id=9001, database_name="light-metrics", backend="promagg")
    db.session.add(source)
    db.session.flush()

    def board(system, ident, title, panels):
        db.session.add(BoardCard(system=system, board=ident, panel="", board_title=title, title=title, uses=[], spec={}, place=0,
                                 link=f"https://{system}.example.com/d/{ident}"))
        for i, (t, uses) in enumerate(panels, 1):
            db.session.add(BoardCard(system=system, board=ident, panel=str(i), board_title=title, title=t, uses=uses, place=i,
                                     type="timeseries", spec={"queries": [{"expr": "x"}], "unit": "short"},
                                     link=f"https://{system}.example.com/d/{ident}?viewPanel={i}"))

    board("grafana", "b1", "Shop overview", [("Orders per hour", ["metric:shop_orders_total"]), ("Payment errors %", ["metric:shop_errors_total"]),
                                             ("Queue length", ["metric:shop_queue"])])
    board("grafana", "b2", "Warehouse robots", [("Battery level", ["metric:robot_battery"])])
    board("osd", "k1", "Delivery delays", [("Late parcels by carrier", ["index:parcels"])])
    db.session.commit()
    sid = source.id
    finder._STATE.update(index=None, checked=0.0)
    reading._READ.clear()
    reading._PAST.clear()
    yield sid
    db.session.rollback()
    db.session.query(BoardCard).delete()
    db.session.query(KObject).filter(KObject.source_id == sid).delete()
    db.session.query(Chunk).filter(Chunk.ref.like("doc:77%")).delete(synchronize_session=False)
    db.session.query(Doc).filter(Doc.id.in_((770, 771))).delete(synchronize_session=False)
    db.session.query(Setting).filter(Setting.key.in_(keys)).delete(synchronize_session=False)
    db.session.commit()
    from supagent import settings

    getattr(settings, "clear", lambda: None)()
    finder._STATE.update(index=None, checked=0.0)


def _readings(cards, odd=True):
    from supagent.light.reading import Line, Reading

    values = {
        "Orders per hour": [Line("web", value=1200.0, usual=1180.0, change=1.7, verdict="normal")],
        "Payment errors %": [Line("CARDPAY", value=2.5, usual=1.0, change=150.0, verdict="high", last=1.0, peak=31.4, peak_at="Thu 04:15"),
                             Line("BANKPAY", value=1.0, usual=1.0, change=0.0, verdict="normal", last=1.0, peak=1.2, peak_at="Thu 12:00")],
        "Queue length": [Line("orders", value=33.0, usual=6.0, change=450.0, verdict="high", last=2.0, peak=402.0, peak_at="Thu 04:30")],
        "Battery level": [Line("robot-07", value=9.0, usual=80.0, change=-88.0, verdict="low", last=8.0, peak=12.0, peak_at="Thu 01:00")],
        "Late parcels by carrier": [Line("FASTSHIP", value=2117.0, usual=2076.0, change=2.0, verdict="normal"),
                                    Line("SLOWSHIP", value=993.0, usual=972.0, change=2.2, verdict="normal")],
    }
    out = []
    for c in cards:
        lines = values[c.title]
        if not odd:
            lines = [Line(x.name, value=x.usual, usual=x.usual, change=0.0, verdict="normal") for x in lines]
        r = Reading(system=c.system, board=c.board, board_title=c.board_title, title=c.title, link=c.link, ident=c.id, lines=lines,
                    unit="percent" if "%" in c.title else None, level=c.title in ("Payment errors %", "Queue length", "Battery level"))
        r.compared = True
        out.append(r)
    return out


class Talk:
    """A played LLM: its answers in turn, what it was asked kept."""

    def __init__(self, *answers):
        self.answers, self.asked, self.last_usage = list(answers), [], {"calls": 1, "prompt_tokens": 10, "completion_tokens": 5}

    def form(self, messages, tool, max_tokens, example=""):
        return self.chat(messages, tools=tool, max_tokens=max_tokens, tool_choice="required")

    def chat(self, messages, **kw):
        self.asked.append((json.loads(json.dumps(messages)), kw))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, dict) else {"content": a}


def _ask(monkeypatch, question, llm=None, odd=True, earlier=(), history=None):
    from supagent.light import agent as A
    from supagent.security import acting_as

    read = []

    def played(username, cards, shared, seconds, usual=True, done=None, **_kw):
        got = _readings(cards, odd)
        read.extend((r.title, shared.window.label) for r in got)
        for r in got:
            if done:
                done(r)
        return got

    monkeypatch.setattr(A, "read_cards", played)
    with acting_as("admin"):
        agent = A.LightAgent("admin", llm=llm or Talk(RuntimeError("no LLM here")), on_step=lambda steps: json.dumps(steps, default=str), should_stop=lambda: False)      # as the chat does
        agent.before(list(earlier))
        answer, trace = agent.ask(question, history or [])
    agent.read = read
    return answer, trace, agent


class Said:
    def __init__(self, trace):
        self.role, self.status = "assistant", "done"
        self.steps = [{"args": json.loads(json.dumps(t.get("args") or {}))} for t in trace]


# ---- say: grouped figures, honest sources
def test_the_peaks_of_one_moment_are_grouped_and_the_others_are_not(light):
    from superset.extensions import db

    from supagent.light import say
    from supagent.light import window as W
    from supagent.models import BoardCard

    rs = _readings(db.session.query(BoardCard).filter(BoardCard.panel != "").order_by(BoardCard.id).all())
    text = say.for_summary(rs, W.default(NOW), 3000)
    same, other = text.split("OTHER UNUSUAL FIGURES")
    assert "SAME TIME, Thu 04:15 to 04:30:" in same
    assert "Payment errors % (CARDPAY): peak 31.4% at Thu 04:15 (its average 2.50%, usual average 1%), now 1%" in same and "Queue length (orders): peak 402" in same
    assert "robot-07" in other and "robot-07" not in same
    assert "NORMAL: Orders per hour, Late parcels by carrier" in other


def test_only_the_dashboards_an_answer_takes_figures_from_are_its_sources(light):
    from superset.extensions import db

    from supagent.light import say
    from supagent.models import BoardCard

    rs = _readings(db.session.query(BoardCard).filter(BoardCard.panel != "").order_by(BoardCard.id).all())
    assert [r.title for r in say.quoted(rs, "FASTSHIP a le plus de retards : 2 117 colis (habituellement 2 076).")] == ["Late parcels by carrier"]
    assert [r.title for r in say.quoted(rs, "CARDPAY peaked at 31.4%.")] == ["Payment errors %"]
    assert len(say.quoted(rs, "Nothing with a figure.")) == len(rs)
    assert "2,50%" in say.point(rs[1], rs[1].lines[0], True) and "1\u202f200" in say.point(rs[0], rs[0].lines[0], True)


def test_what_the_llm_leaves_of_a_tool_call_is_not_shown():
    from supagent.light.agent import tidy

    assert tidy('Check srv-003 first."}') == "Check srv-003 first." and tidy("Peak 31.4%. }}") == "Peak 31.4%."
    assert tidy("Look at the labels {a, b}") == "Look at the labels {a, b}" and tidy("See [the page](http://x)") == "See [the page](http://x)"


# ---- the agent
def test_production_is_answered_with_the_codes_figures_under_the_llms_sentences(light, monkeypatch):
    llm = Talk("Between 04:15 and 04:30, CARDPAY errors peaked at 31.4% while the queue reached 402. Check CARDPAY first.")
    answer, trace, agent = _ask(monkeypatch, "How is production?", llm)
    assert answer.startswith("**2 of 3 panels need attention**, last 24 hours.\n\nBetween 04:15 and 04:30")
    assert "- **Payment errors %, CARDPAY**: 2.50% on average, usually 1% (+150%); peak 31.4% on Thu 04:15, now 1%" in answer
    assert "Normal: Orders per hour" in answer and "[Shop overview](https://grafana.example.com/d/b1)" in answer
    assert "Battery" not in answer and agent.calls == 1 and len(llm.asked) == 1
    asked = llm.asked[0][0][1]["content"]
    assert "ALREADY SHOWN: 2 of 3 panels need attention" in asked and "TASK: these figures are already listed" in asked
    assert [t["tool"] for t in trace] == ["find", "read_dashboard", "explain"]


def test_the_same_question_without_an_llm_still_has_every_figure(light, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "How is production?", Talk(ConnectionError("refused")))
    assert "**2 of 3 panels need attention**" in answer and "peak 402" in answer and "Source:" in answer
    assert "31.4%" in agent.partial


def test_all_normal_needs_no_llm(light, monkeypatch):
    llm = Talk()
    answer, _t, agent = _ask(monkeypatch, "How is production?", llm, odd=False)
    assert "**All normal**: 3 panels read, none unusual" in answer and agent.calls == 0 and not llm.asked


def test_why_is_asked_as_a_why_on_what_was_just_read(light, monkeypatch):
    _a, trace, _g = _ask(monkeypatch, "How is production?", Talk("x peaked."))
    llm = Talk("The errors and the queue rose together at 04:15; the cause is not in the figures.")
    answer, _t, agent = _ask(monkeypatch, "why did it happen?", llm, earlier=[Said(trace)],
                             history=[{"role": "user", "content": "How is production?"}, {"role": "assistant", "content": "x"}])
    assert "TASK: the user asks why" in llm.asked[0][0][1]["content"]
    assert {t for t, _w in agent.read} == {"Orders per hour", "Payment errors %", "Queue length"}
    assert "the cause is not in the figures" in answer and "Shop overview" in answer


def test_and_yesterday_reads_the_same_panels_of_yesterday(light, monkeypatch):
    _a, trace, _g = _ask(monkeypatch, "How is production?", Talk("x."))
    _a, _t, agent = _ask(monkeypatch, "and yesterday?", Talk("y."), earlier=[Said(trace)])
    assert {w for _t, w in agent.read} == {"yesterday"} and len(agent.read) == 3


def test_a_figure_that_was_not_given_is_corrected_or_said(light, monkeypatch):
    llm = Talk("CARDPAY errors reached 87.3% at 04:15.", "CARDPAY errors reached 31.4% at 04:15.")
    answer, _t, agent = _ask(monkeypatch, "Payment errors of CARDPAY?", llm)
    assert "87.3" not in answer and "31.4%" in answer and agent.calls == 2
    _set(light__max_llm_calls=1)
    answer, _t, _g = _ask(monkeypatch, "Payment errors of CARDPAY?", Talk("CARDPAY peaked at 31.4% at 04:15. The day before it was 87.3%."))
    text, _, note = answer.partition("*Left out")
    assert "CARDPAY peaked at 31.4% at 04:15." in text and "87.3" not in text and note.startswith(" of the text: 87.3")
    answer, _t, _g = _ask(monkeypatch, "Payment errors of CARDPAY?", Talk("CARDPAY errors reached 87.3%."))
    assert "87.3" not in answer and "peak 31.4%" in answer             # nothing right in it: the code's figures alone


def test_a_whole_title_is_read_alone_and_its_words_are_no_filter(light, monkeypatch):
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    for i, title in enumerate(("Parcels by error category", "Parcels lost by error category and by depot", "Error rate of parcels"), 5):
        db.session.add(BoardCard(system="osd", board="k1", panel=str(i), board_title="Delivery delays", title=title, uses=["index:parcels"],
                                 place=i, spec={}, link=""))
    db.session.commit()
    ix = finder.index(fresh=True)
    ix.values["error"] = [("field", light, "STATUS", "parcels", "ERROR")]
    ix.values["fastship"] = [("field", light, "CARRIER", "parcels", "FASTSHIP")]
    from supagent.light import agent as A
    from supagent.security import acting_as

    with acting_as("admin"):
        a = A.LightAgent("admin", llm=Talk())
        a.now, a.french = NOW, False
        monkeypatch.setattr(a, "sources", lambda: {light})
        t = a._target("parcels by error category yesterday")
        assert [db.session.get(BoardCard, i).title for i in t.cards] == ["Parcels by error category"] and t.where == {}
        assert a._target("late parcels by carrier FASTSHIP").where == {"carrier": "FASTSHIP"}


def test_the_value_asked_is_given_though_normal_and_named_in_the_state(light):
    from superset.extensions import db

    from supagent.light import say
    from supagent.light import window as W
    from supagent.models import BoardCard

    rs = _readings(db.session.query(BoardCard).filter(BoardCard.panel != "").order_by(BoardCard.id).all())
    late = next(r for r in rs if r.title == "Late parcels by carrier")
    text = say.brief(rs, W.default(NOW), False, focus={late.ident}, about="FASTSHIP")
    assert text.startswith("**3 of 5 panels need attention** for FASTSHIP, last 24 hours.")
    assert text.split("- ")[1].startswith("**Late parcels by carrier, FASTSHIP**: 2,117") and "Normal: Orders per hour" in text and "Normal: Orders per hour, Late" not in text


def test_french_is_answered_in_french(light, monkeypatch):
    answer, _t, _g = _ask(monkeypatch, "Comment va la production ?", Talk("Pic d'erreurs à 04:15 : 31.4%."))
    assert answer.startswith("**2 panneaux sur 3 demandent votre attention**, dernières 24 heures.") and "d'habitude" in answer


def test_what_is_not_known_is_said_with_the_closest_names(light, monkeypatch):
    llm = Talk()
    answer, _t, _g = _ask(monkeypatch, "kubernetes pod restarts", llm)
    assert not llm.asked and "kubernetes" in answer.lower() and "Source" not in answer


def test_a_wish_out_of_scope_is_refused_plainly(light, monkeypatch):
    llm = Talk()
    answer, _t, agent = _ask(monkeypatch, "create a dashboard for the failed payments", llm)
    assert not llm.asked and not agent.read and len(answer) < 400


def test_a_dashboard_a_user_may_not_open_is_never_named(light, monkeypatch):
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "may_open", lambda self, system, board: board != "b2")
    for q in ("Analyse Warehouse robots", "battery level", "which dashboards do you know?"):
        answer, _t, agent = _ask(monkeypatch, q, Talk(RuntimeError("off")))
        assert "](https" not in answer.replace("https://grafana.example.com/d/b1", "").replace("https://osd.example.com/d/k1", "")
        assert "robot-07" not in answer and "80" not in answer and not any(t == "Battery level" for t, _w in agent.read)


def test_the_previous_five_minutes_are_used_when_they_are_ready(light):
    from superset.extensions import db

    from supagent.light import reading as R
    from supagent.light import window as W
    from supagent.models import BoardCard

    c = db.session.query(BoardCard).filter(BoardCard.title == "Queue length").one()
    now = W.default(NOW)
    before = W.Window(now.start - dt.timedelta(minutes=5), now.end - dt.timedelta(minutes=5), now.label, now.named)
    assert R.ready_window("admin", [c.id], now) == now
    R._keep(R._key("admin", c, R.Shared(before, NOW, where={}), True), _readings([c])[0])
    assert R.ready_window("admin", [c.id], now) == before == R.ready_window("alice", [c.id], now)     # one Grafana account


def test_a_reading_cut_by_the_time_limit_is_said_never_kept_and_finished_after(light, monkeypatch):
    """(Found cold: "2 of 2 panels need attention" with 13 not read, then their half readings used for ten minutes.)"""
    from superset.extensions import db

    from supagent import grafana as G
    from supagent.light import agent as A
    from supagent.light import reading as R
    from supagent.light import say
    from supagent.light import window as W
    from supagent.models import BoardCard

    rows = db.session.query(BoardCard).filter(BoardCard.board == "b1", BoardCard.panel != "").order_by(BoardCard.place).all()
    for i, c in enumerate(rows):
        c.spec = {"queries": [{"expr": f"m{i}", "datasource": "p"}], "unit": "short", "thresholds": ["orange from 100"]}
    db.session.commit()
    ids, w, asked, slow = [c.id for c in rows], W.default(NOW), [], {"on": True}

    def call_many(items, concurrency=4, until=None):
        out = []
        for _tool, a in items:
            asked.append(a["expr"])
            if slow["on"] and "over_time" in a["expr"]:
                time.sleep(0.4)
            t0 = int(w.start.timestamp())
            pts = [[t0 + 900 * i, "150"] for i in range(96)] if a["queryType"] == "range" else [[t0, "150"]]
            out.append({"data": [{"metric": {}, "values": pts}]} if a["queryType"] == "range" else {"data": [{"metric": {}, "value": pts[0]}]})
        return out

    monkeypatch.setattr(G, "call_many", call_many)
    monkeypatch.setattr(R, "_series_of", lambda raw: [(x["metric"], [(p[0], float(p[1])) for p in x.get("values") or [x["value"]]])
                                                       for x in raw["data"]])
    R._READ.clear()
    R._PAST.clear()
    monkeypatch.setattr(R, "_shared_cache", lambda: None)
    got = R.read_cards("admin", rows, R.Shared(w, NOW, where={}), 0.5)
    assert all(r.partial and r.lines for r in got) and not R._READ
    assert {r.state for r in got} == {"normal"}                          # over 100 every week perhaps: no alert before it is known
    text = say.brief(got, w, False)
    assert "Compared only in part, their history was not read in time: Orders per hour" in text and "ask again in a minute" in text
    slow["on"] = False
    got = R.read_cards("admin", rows, R.Shared(w, NOW, where={}), 20)
    assert all(not r.partial and r.compared for r in got) and len(R._READ) == 3
    n = len(asked)
    R.read_cards("alice", rows, R.Shared(w, NOW, where={}), 20)           # one Grafana account for all: nothing asked again
    assert len(asked) == n
    got[0].status, got[0].reason = "late", "not read within 30 seconds"
    assert say.headline(got, w, False).endswith("(1 not read), last 24 hours.")
    later = []
    monkeypatch.setattr(A, "_ahead", lambda u, what, where, seconds, **_kw: later.append((u, what(None)[0], seconds)))
    monkeypatch.setattr(A, "read_cards", lambda *a, **k: got)
    A._PREPARED.clear()
    answer, _t, _g = _ask_as_is("How is production?")
    assert later == [("admin", ids, 90)] and "ask again in a minute" in answer


def test_ready_readings_are_read_again_before_they_expire(light, monkeypatch):
    """(The period of a page left open may not change: what is ready must not run out between two rounds.)"""
    from supagent.light import agent as A
    from supagent.light import reading as R

    class Store(dict):
        def set(self, key, value, timeout=None):
            self[key] = value

    store, clock = Store(), [1000000.0]
    monkeypatch.setattr(R, "_shared_cache", lambda: store)
    monkeypatch.setattr(R.time, "time", lambda: clock[0])
    r = R.Reading("grafana", "b1", "Shop", "Orders", ident=7, lines=[R.Line("web", value=1.0)])
    R._READ.clear()
    R._PAST.clear()
    R._keep(("k",), r)
    for here in (True, False):                                      # in this process, then only in the shared cache
        if not here:
            R._READ.clear()
            R._PAST.clear()
        clock[0] = 1000000.0 + 280
        assert R._kept(("k",), 290) and R._kept(("k",))
        clock[0] += 200                                             # 8 minutes: a question uses it, the page's round reads it again
        assert R._kept(("k",)).lines[0].value == 1.0 and R._kept(("k",), 290) is None
        clock[0] += 121
        assert R._kept(("k",)) is None or not here                  # (the shared cache drops it by itself)
        assert R._kept(("k",), 600) is None
    rounds = []
    monkeypatch.setattr(A, "_ahead", lambda *a, within=600, **k: rounds.append(within))
    A._PREPARED.clear()
    A.prepare("admin")
    assert rounds == [290]


def test_an_empty_panel_was_read_and_the_server_named_is_the_one_listed(light):
    from supagent.light import say
    from supagent.light import window as W
    from supagent.light.reading import Line, Reading

    cpu = Reading("grafana", "b", "Servers", "CPU busy", ident=1, unit="percent", level=True, lines=[
        Line("srv-9", value=42.0, usual=39.0, verdict="spike", last=41.0, peak=92.0, peak_at="Thu 00:45", usual_peak=59.0),
        Line("srv-2", value=36.0, usual=26.0, verdict="high", last=28.0, peak=97.0, peak_at="Thu 02:15")])
    none = Reading("superset", "3", "Jobs", "Jobs by label", ident=2, status="empty", reason="nothing matches its conditions in this period")
    late = Reading("grafana", "b", "Servers", "Memory", ident=3, status="late", reason="not read within 30 seconds")
    w = W.default(NOW)
    assert say.headline([cpu, none], w, False) == "**Unusual**, last 24 hours."
    assert "(1 not read)" in say.headline([cpu, none, late], w, False)
    assert say.headline([none], w, True).startswith("**Aucune donnée sur cette période**")
    text = say.brief([cpu, none], w, False)
    assert "No data in this period: Jobs by label." in text and "Not read" not in text and "CPU busy, srv-9**" in text
    assert "Not read: Memory" in say.brief([cpu, none, late], w, False)
    said = say.brief([cpu, none], w, False, said="The CPU of srv-2 peaked at 97%.")
    assert "CPU busy, srv-2**" in said and said.index("srv-2**") < (said.index("srv-9**") if "srv-9**" in said else len(said))
    for told in (say.for_llm([cpu, none], w, 2000), say.for_summary([cpu, none], w, 2000)):
        assert "NOT READ" not in told and "NO VALUE" not in told


def _ask_as_is(question):
    from supagent.light import agent as A
    from supagent.security import acting_as

    with acting_as("admin"):
        agent = A.LightAgent("admin", llm=Talk(RuntimeError("off")))
        agent.before([])
        answer, trace = agent.ask(question, [])
    return answer, trace, agent


def test_a_list_right_under_a_sentence_is_a_list_on_the_page_and_in_a_file():
    """(LLMs write no blank line before a list: the page showed one paragraph with dashes in it.)"""
    from supagent.export import list_breaks
    from supagent.light.agent import tidy
    from supagent.views import render_markdown

    html = render_markdown("The cause is not in them.\n- Queue: 410\n- Licences: 100%\n\nCheck the pool.")
    assert html.count("<li>") == 2 and "<p>The cause is not in them.</p>" in html
    assert render_markdown("First:\n1. one\n2. two").count("<li>") == 2
    after = render_markdown(tidy("The cause is not in them.\n- Queue: 410\n- Licences: 100%\nCheck the pool.\n**Then** the rest."))
    assert after.count("<li>") == 2 and "<li>Licences: 100%</li>" in after and "<p>Check the pool." in after
    assert tidy("- a\n  more of a\n- b") == "- a\n  more of a\n- b"
    for same in ("- a\n- b\nmore of b\n- c", "a - b\n-5 is a number\n--- x", "```\nx\n- not a list\n```", "a\n\n- b", "", "| a |\n|---|\n| - b |"):
        assert list_breaks(same) == same


# ---- the team's pages
def test_the_page_added_is_used_when_it_names_the_thing(light, monkeypatch):
    from superset.extensions import db

    from supagent.light import pages
    from supagent.models import Chunk, Doc

    db.session.add(Doc(id=770, kind="url", url="https://wiki.example.com/pay", title="Payments runbook", enabled=True, content="x", status="ok"))
    db.session.add(Chunk(ref="doc:770#0", kind="doc", scope="team", title="Payments runbook",
                         text="CARDPAY is the card provider of the web shop. When its errors rise, switch to BANKPAY and call the payments desk."))
    db.session.commit()
    found = pages.find(["CARDPAY"], [])
    assert found[0].title == "Payments runbook" and "payments desk" in found[0].text and not pages.find(["ROBOTIX"], ["unknown", "thing"])
    llm = Talk("CARDPAY errors peaked at 31.4% at 04:15. Switch to BANKPAY and call the payments desk.")
    answer, _t, _g = _ask(monkeypatch, "How is production?", llm)
    assert "TEAM DOCUMENTS" in llm.asked[0][0][1]["content"] and "Team pages: [Payments runbook](https://wiki.example.com/pay)" in answer
    answer, _t, _g = _ask(monkeypatch, "How is production?", Talk("A peak at 04:15."))
    assert "Team pages" not in answer                               # given, not used: no source


# ---- the runner and the page
def test_the_chat_shows_the_figures_before_the_llm_answers(light, monkeypatch, app):
    from superset.extensions import db
    from superset.extensions import security_manager as sm

    from supagent import runner
    from supagent.light import agent as A
    from supagent.models import Conversation, Message, Usage

    seen = []

    class Slow(Talk):
        def chat(self, messages, **kw):
            m = db.session.query(Message).filter(Message.id == mid).one()
            db.session.refresh(m)
            seen.append(m.content)
            return super().chat(messages, **kw)

    monkeypatch.setattr(A, "read_cards", lambda u, cards, shared, seconds, usual=True, done=None, **_kw: _readings(cards))
    monkeypatch.setattr("supagent.llm.LLM", lambda *a, **k: Slow("A peak at 04:15."))
    conv = Conversation(user_id=sm.find_user(username="admin").id, title="How is production?")
    db.session.add(conv)
    db.session.flush()
    db.session.add(Message(conversation_id=conv.id, role="user", content="How is production?", status="done"))
    m = Message(conversation_id=conv.id, role="assistant", status="pending", steps=[])
    db.session.add(m)
    db.session.commit()
    mid = m.id
    assert runner.run_answer(mid)
    m = db.session.get(Message, mid)
    assert m.status == "done" and "A peak at 04:15." in m.content, m.content
    assert seen and "2 of 3 panels need attention" in (seen[0] or "") and "peak 402" in seen[0]
    table = m.results[0]
    assert table["row_count"] == 4 and any("CARDPAY" in map(str, row) for row in table["rows"])
    assert db.session.get(Usage, mid).llm_calls >= 0


# ---- reports
@pytest.mark.parametrize("text,at,days", [
    ("send me the production report every day at 8", (8, 0), []), ("daily report at 8:30am", (8, 30), []),
    ("rapport quotidien a 7h30 du lundi au vendredi", (7, 30), [0, 1, 2, 3, 4]), ("every monday at 18h", (18, 0), [0]),
    ("at 5pm please a daily report", (17, 0), []), ("report at 12.15 on tuesday and friday", (12, 15), [1, 4]), ("weekly report", None, [0]), ("envoie-moi mon rapport chaque jour a 9h", (9, 0), []), ("a report", None, [])])
def test_times_and_days_of_a_report(text, at, days):
    from supagent.light import reports as R

    assert R.time_of(text) == at and R.days_of(text) == days


@pytest.mark.parametrize("text,wish", [
    ("send me the production status every day at 8:15", "schedule"), ("Send me a daily production report at 8:00", "schedule"),
    ("every morning at 8 send me the state of production", "schedule"), ("daily report", "schedule"), ("weekly production report", "schedule"),
    ("I want a report on production every weekday at 7:30", "schedule"), ("can you email me the production report every monday?", "schedule"),
    ("envoie-moi l'état de la production chaque matin à 8h", "schedule"), ("rapport de production tous les jours à 7h30", "schedule"),
    ("Envoie-moi un rapport de production chaque jour à 8h", "schedule"), ("schedule the production report at 9am", "schedule"),
    ("which reports do I have?", "list"), ("my reports", "list"), ("quels rapports ai-je ?", "list"), ("list my daily reports", "list"),
    ("stop the daily report", "stop"), ("arrête le rapport quotidien", "stop"), ("cancel my report", "stop"),
    ("production report", "now"), ("give me the production report now", "now"), ("send me the production report", "now"),
    ("fais-moi un rapport de production", "now"), ("report", "now"), ("daily report now", "now"), ("make a report on Shop servers", "now"),
    ("send me the production status every hour", "too often"), ("hourly report", "too often"), ("un rapport chaque heure", "too often"),
    ("How is production?", None), ("failed jobs every day last week", None), ("failed jobs per day", None), ("daily failed jobs", None),
    ("duration of the CARD report jobs yesterday", None), ("how many report jobs failed at 8:00?", None), ("status of CARD_REPORT", None),
    ("which application fails every day?", None), ("why does the report job fail every day at 4:00 last week", None),
    ("why does the report job fail every day at 4:00?", None), ("every weekday a report at 8", "schedule"),
    ("failed report jobs", None), ("report on Shop servers yesterday", "now"), ("production report of yesterday", "now"),
    ("production status", None), ("give me the status of production", None)])
def test_what_a_sentence_wants_of_the_reports(text, wish):
    from supagent.knowledge.resolve import norm
    from supagent.light import reports as R

    assert R.intent(norm(text)) == wish


@pytest.fixture()
def no_reports(light):
    from superset.extensions import db

    from supagent.models import Report

    db.session.query(Report).delete()
    db.session.commit()
    yield
    db.session.rollback()
    db.session.query(Report).delete()
    db.session.commit()


def test_a_report_asked_in_the_chat_runs_once_a_day_and_says_what_changed(no_reports, monkeypatch):
    from superset.extensions import db

    from supagent.light import agent as A
    from supagent.light import reports as R
    from supagent.models import Conversation, Message, Report

    answer, _t, _g = _ask(monkeypatch, "send me the production report every day at 8:00")
    r = db.session.query(Report).one()
    assert "every day at 08:00" in answer and "Shop overview" in answer and (r.hour, r.minute, r.days) == (8, 0, [])
    answer, _t, _g = _ask(monkeypatch, "send me the production report every day at 8:00")
    assert "It was already set like this." in answer and "was changed" not in answer
    answer, _t, _g = _ask(monkeypatch, "send me the production report every weekday at 7:30")
    r = db.session.query(Report).one()                              # changed, not a second one
    rid = r.id
    assert (r.hour, r.minute, r.days) == (7, 30, [0, 1, 2, 3, 4]) and "changed" in answer
    r.last_day = None
    db.session.commit()
    monday = dt.datetime(2026, 12, 21, 7, 31)
    assert R.tick(monday - dt.timedelta(minutes=5)) == [] and R.tick(monday) == [r.id] and R.tick(monday + dt.timedelta(minutes=5)) == []
    assert R.tick(dt.datetime(2026, 12, 26, 8, 0)) == []            # a Saturday
    assert R.tick(dt.datetime(2026, 12, 22, 19, 0)) == []           # too late to be made up
    assert R.running()
    monkeypatch.setattr(A, "read_cards", lambda u, cards, shared, seconds, usual=True, done=None, **_kw: _readings(cards))
    monkeypatch.setattr("supagent.llm.LLM", lambda *a, **k: Talk("Errors of CARDPAY peaked at 31.4% at 04:15."))
    first = db.session.get(Message, R.run(rid))
    talk = first.conversation_id
    assert first.status == "done" and "**Production report, Thursday 24 September 2026**" in first.content, first.content
    assert "| [Shop overview](https://grafana.example.com/d/b1) (Grafana) | 2 unusual of 3 |" in first.content
    assert "Errors of CARDPAY" in first.content and "Since the last report" not in first.content
    monkeypatch.setattr(A, "read_cards", lambda u, cards, shared, seconds, usual=True, done=None, **_kw: _readings(cards, odd=False))
    second = db.session.get(Message, R.run(rid))
    r = db.session.get(Report, rid)
    assert "All normal" in second.content and "over: Payment errors %: CARDPAY" in second.content
    assert r.last_status == "done" and second.conversation_id == talk == r.conversation_id
    assert db.session.get(Conversation, r.conversation_id).title == r.title


def test_a_report_asked_now_covers_the_period_asked(no_reports, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "production report of yesterday", Talk("CARDPAY errors peaked at 31.4% at 04:15."))
    assert {w for _t, w in agent.read} == {"yesterday"} and "· yesterday (23/09 00:00 to 24/09 00:00)" in answer
    assert "send me this report every day" in answer


def test_a_report_comes_out_when_the_llm_is_down(no_reports, monkeypatch):
    from superset.extensions import db

    from supagent.light import agent as A
    from supagent.light import reports as R
    from supagent.models import Message, Report

    _ask(monkeypatch, "daily report at 8:00")
    monkeypatch.setattr(A, "read_cards", lambda u, cards, shared, seconds, usual=True, done=None, **_kw: _readings(cards))
    monkeypatch.setattr("supagent.llm.LLM", lambda *a, **k: Talk(ConnectionError("refused")))
    m = db.session.get(Message, R.run(db.session.query(Report).one().id))
    assert m.status == "done" and "2 of 3 panels need attention" in m.content and "peak 402" in m.content


def test_the_worker_looks_for_the_reports_at_the_marks_of_the_clock_when_no_beat_does():
    from supagent.workers import tick_due

    eight = 1_798_000_200 - 1_798_000_200 % 300
    assert not tick_due(eight + 20, eight - 290)                 # beat's turn first
    assert tick_due(eight + 50, eight - 290) and tick_due(eight + 50, 0)
    assert not tick_due(eight + 50, eight + 3)                   # beat did it
    assert not tick_due(eight + 200, eight + 50) and tick_due(eight + 350, eight + 50)


def test_reports_are_each_users_own(app):
    """(No context held open: each request has its own user.)"""
    c, other = app.test_client(), app.test_client()
    login(c, "alice")
    login(other, "bob")
    r = c.post("/supagent/api/reports", json={"time": "06:45", "days": [0, 1], "email": False}).get_json()["report"]
    assert r["when"] == "every Monday, Tuesday at 06:45" and c.post("/supagent/api/reports", json={"time": "later"}).status_code == 400
    assert other.get("/supagent/api/reports").get_json()["reports"] == []
    assert other.delete(f"/supagent/api/reports/{r['id']}").status_code == 404 == other.post(f"/supagent/api/reports/{r['id']}/run").status_code
    assert c.post(f"/supagent/api/reports/{r['id']}", json={"enabled": False}).get_json()["report"]["enabled"] is False
    assert c.delete(f"/supagent/api/reports/{r['id']}").status_code == 200 and c.get("/supagent/api/reports").get_json()["reports"] == []


# ---- the learning
def test_a_hundred_thousand_names_are_written_at_once_and_found(light):
    from superset.extensions import db

    from supagent.light import finder
    from supagent.light import learning as L
    from supagent.models import KObject

    words = ["http", "disk", "queue", "cache", "order", "batch", "node", "stock", "mail", "login"]
    rows = {("", f"app{i % 400}_{words[i % 10]}_{words[i // 10 % 10]}_{i}_total"): {"metric_type": "counter", "unit": None, "backend_help": None}
            for i in range(99_999)}
    rows[("", "robot_gripper_pressure_bar")] = {"metric_type": "gauge", "unit": "bar", "backend_help": "Pressure of the gripper of a robot"}
    t0 = time.time()
    out = L.write_names(light, "metric", rows, True)
    assert out["new"] == 100_000 and time.time() - t0 < 60
    ix = finder.index(fresh=True)
    t0 = time.time()
    hits = ix.search(finder.words_of("gripper pressure of the robots"), ["metric"], None, 5)
    assert hits[0].name == "robot_gripper_pressure_bar" and time.time() - t0 < 0.5
    keep = dict(list(rows.items())[:99_990])
    again = L.write_names(light, "metric", {**keep, ("", "robot_gripper_pressure_bar"): {"metric_type": "gauge", "unit": "bar",
                                                                                              "backend_help": "Grip force"}}, True)
    assert (again["new"], again["changed"], again["gone"]) == (0, 1, 9)
    broken = L.write_names(light, "metric", dict(list(rows.items())[:10]), True)
    assert broken["gone"] == 0                                        # a broken listing takes nothing away
    db.session.query(KObject).filter(KObject.source_id == light).delete()
    db.session.commit()


def test_a_step_that_hangs_or_fails_never_holds_the_run(light, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge.learner import run_learning
    from supagent.light import cards
    from supagent.light import learning as L
    from supagent.models import Run

    db.session.query(Run).filter(Run.finished_at.is_(None)).delete()      # another test's
    db.session.commit()
    stuck = threading.Event()

    def sync(systems=None, seconds=0, progress=None):
        if systems == ["superset"]:
            stuck.wait(30)
        return {systems[0]: {"dashboards": 1, "panels": 2}}

    real = L.isolated
    monkeypatch.setattr(cards, "sync", sync)
    monkeypatch.setattr(L, "configured", lambda s: True)
    monkeypatch.setattr(L, "isolated", lambda run_id, user, work, seconds: real(run_id, user, work, 1.5))
    monkeypatch.setattr("supagent.knowledge.learner.databases_to_learn", lambda only=None, why=None: [])
    monkeypatch.setattr("supagent.knowledge.curated.apply_catalog", lambda: (_ for _ in ()).throw(ValueError("a broken catalog")))
    t0 = time.time()
    out = run_learning("manual")
    stuck.set()
    row = db.session.get(Run, out["run"])
    steps = {s["step"]: s for s in row.stats["steps"]}
    assert time.time() - t0 < 20 and row.status == "partial" and row.finished_at is not None
    assert "left after" in steps["dashboards of Superset"]["error"] and steps["dashboards of Grafana"]["panels"] == 2
    assert "a broken catalog" in steps["documents, catalog and search index"]["error"] and "error" not in steps["the chat's finder"]
    assert "dashboards of Superset" in row.error


# ---- one page of the wiki
def _doc(url):
    from supagent.models import Doc

    return Doc(kind="url", url=url, max_pages=2000, refresh_days=7)


def test_a_web_page_is_read_without_the_ones_it_links_to(light, monkeypatch):
    from supagent.knowledge import docs as D

    _set(docs__single_page=True)
    asked = []

    def fetch(url, sign=None):
        asked.append(url)
        return "Runbook", "" if url.endswith("empty") else "Call the payments desk.", ["https://wiki.example.com/a/2", "https://wiki.example.com/a/3"]

    monkeypatch.setattr(D, "fetch", fetch)
    out = D.refresh(_doc("https://wiki.example.com/a/1"))
    assert out["status"] == "ok" and out["pages"] == 1 and asked == ["https://wiki.example.com/a/1"]
    out = D.refresh(_doc("https://wiki.example.com/a/empty"))
    assert out["status"] == "error" and "no text" in out["error"] and len(asked) == 2
    _set(docs__single_page=False)
    assert D.refresh(_doc("https://wiki.example.com/a/1"))["pages"] == 3


def test_a_confluence_page_is_read_without_its_children_and_a_space_is_refused(light, monkeypatch):
    from supagent.knowledge import docs as D

    _set(docs__single_page=True)
    asked = []

    def answer(url, sign, what):
        asked.append(url)
        return {"id": "42", "title": "Payments runbook", "space": {"key": "OPS"}, "version": {"number": 3},
                "body": {"storage": {"value": "<p>Call the payments desk.</p><ac:link><ri:page ri:content-title=\"Other\"/></ac:link>"}}}

    monkeypatch.setattr(D, "_json", answer)
    d = _doc("https://wiki.example.com/spaces/OPS/pages/42/Payments")
    out = D.refresh(d)
    assert out["status"] == "ok" and out["pages"] == 1 and len(asked) == 1 and "payments desk" in d.content
    with pytest.raises(D.DocError, match="whole Confluence space"):
        D.refuse_space("https://wiki.example.com/display/OPS")
    D.refuse_space("https://wiki.example.com/display/OPS/Payments")


# ---- the settings
def test_the_settings_page_shows_few_basics_and_marks_what_is_not_used(light, app):
    from supagent import settings

    keys = {s.key for s in settings.SPECS}
    assert settings.BASIC <= keys and settings.LIGHT_KEYS <= keys and len(settings.BASIC) <= 30
    c = app.test_client()
    login(c, "admin")
    d = c.get("/supagent/admin/api/settings").get_json()
    basics = [s for s in d["settings"] if s["basic"]]
    assert {s["key"] for s in basics} == settings.BASIC and all(s["light"] for s in basics)
    assert "Shop overview" in d["boards"]["titles"] and {x["name"] for x in d["boards"]["systems"]} == {"Superset", "Grafana", "Kibana"}
    page = c.get("/supagent/admin/").get_data(as_text=True)
    assert 'id="more-settings"' in page and "What the chat does" in page
    words = c.get("/supagent/dictionary/").get_data(as_text=True)
    assert '<div class="dict light">' in words and 'data-sub="map" class="full-only"' in words
    _set(light__enabled=False)
    assert '<div class="dict">' in c.get("/supagent/dictionary/").get_data(as_text=True)
    _set(light__enabled=True)
    chat = c.get("/supagent/").get_data(as_text=True)
    assert "Daily reports" in chat and "Analyse Shop overview" in chat


def test_the_page_keeps_the_dashboards_ready_for_any_user_of_the_chat(app, monkeypatch):
    from supagent.light import agent as A

    asked = []
    with app.app_context():
        _set(light__enabled=True)
    try:
        monkeypatch.setattr(A, "prepare", lambda username: asked.append(username))
        c, out = app.test_client(), app.test_client()
        login(c, "alice")
        login(out, "nobody")
        assert c.post("/supagent/api/prepare", json={}).status_code == 200 and asked == ["alice"]
        assert out.post("/supagent/api/prepare", json={}).status_code in (401, 403, 404) and asked == ["alice"]
    finally:
        with app.app_context():
            from superset.extensions import db

            from supagent.models import Setting

            db.session.query(Setting).filter(Setting.key == "light.enabled").delete()
            db.session.commit()
