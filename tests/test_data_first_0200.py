"""(0.20.0) The metrics and the indices answer, and a dashboard only when it is asked for: near titles, charts, an LLM that does not fill in the form, a person without the right
to query, what is said of a word in the conversation, what the catalog says, the ready questions of the opening page, and "Is it ready?"."""
from __future__ import annotations

import ast
import inspect
import json
import re
from types import SimpleNamespace as NS

import pytest

from supagent.light import agreed, drawing, picture
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, _set, light, login  # noqa: F401
from tests.test_llm_servers_0142 import client, said as says, server  # noqa: F401

FAILED = {"source": "S1", "calculate": "count", "only": ["STATUS=FAILED"], "name": "failed runs"}
NOTHING = {"source": "none", "calculate": "count"}


@pytest.fixture()
def near(data):  # noqa: F811
    """Dashboards titled like the questions."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    for n, title in enumerate(("Failed runs", "Runs status", "Running runs", "Number of runs per robot")):
        db.session.add(BoardCard(system="grafana", board=f"n{n}", panel="", board_title=title, title=title, uses=[], spec={}, place=0, link=f"https://grafana.example.com/d/n{n}"))
        db.session.add(BoardCard(system="grafana", board=f"n{n}", panel="1", board_title=title, title="Queue length", uses=["metric:shop_queue"], place=1, type="timeseries",
                                 spec={"queries": [{"expr": "x"}], "unit": "short"}, link=f"https://grafana.example.com/d/n{n}?viewPanel=1"))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    return data


# --------------------------------------------------------------------------- the data, or a dashboard
@pytest.mark.parametrize("q", ["number of runs", "number of failed runs yesterday", "failed runs", "runs status FAILED yesterday", "runs with status FAILED", "failed runs in production", "graph of failed runs", "chart of the failed runs yesterday",
                               "nombre de runs failed hier", "show me the failed runs of yesterday"])
def test_a_title_that_looks_like_the_question_does_not_take_it(near, monkeypatch, q):
    answer, _t, agent = _ask(monkeypatch, q, Talk(form(**FAILED), form(**FAILED)))
    assert not agent.read and "parcel-runs" in answer and "Queue length" not in answer, answer


@pytest.mark.parametrize("q", ["analyse the dashboard Failed runs", "open the Failed runs dashboard", "what does the dashboard Runs status show?", "analyse Failed runs", "tableau de bord Failed runs"])
def test_a_dashboard_that_is_asked_for_is_read(near, monkeypatch, q):
    answer, trace, agent = _ask(monkeypatch, q, Talk("The queue is high.", "The queue is high.", "The queue is high."))
    assert agent.read and not [t for t in trace if t["tool"] == "plan"], answer


@pytest.mark.parametrize("wrong, why", [(RuntimeError("HTTP 401: no"), "HTTP 401"), (TimeoutError("30 s"), "in time"), ("I think it is fine.", "did not fill in the form"), (RuntimeError("Connection refused"), "cannot be reached")])
def test_why_the_data_were_not_asked_is_said_and_the_dashboards_are_one_click_away(near, monkeypatch, wrong, why):
    answer, _t, agent = _ask(monkeypatch, "failed runs of yesterday", Talk(wrong, wrong, wrong))
    assert why in answer and not agent.read and "analyse the dashboard Failed runs" in agent.choices, (answer, agent.choices)
    assert agent.state == "not_found" and "found nothing" not in answer, answer


def test_a_figure_that_was_not_asked_is_not_answered_by_a_page(near, monkeypatch):
    """Seen: "how many losses yesterday?" and an LLM that did not answer: a paragraph of the wiki about the desks, and not a word of the LLM."""
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "_from_pages", lambda self, q, history, only=None: "- Eight robots: robot-1 (Paris)...")
    answer, _t, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(TimeoutError("30 s"), TimeoutError("30 s")))
    assert "did not answer" in answer and "Eight robots" not in answer, answer


def test_how_a_thing_is_does_not_answer_what_was_not_asked(near, monkeypatch):
    """Seen: "is srv-3 slow?" and an LLM that did not answer: "Nothing unusual" of its disks, when its runs took twice as long."""
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "_overview", lambda self, *a, **k: pytest.fail("the state of production, for a question on one thing"))
    for q in ("is the queue of robot-2 slow?", "performance of the queue on robot-2"):
        answer, _t, agent = _ask(monkeypatch, q, Talk(TimeoutError("30 s"), TimeoutError("30 s")))
        assert "did not answer" in answer and "othing unusual" not in answer and not agent.read, answer


def test_two_states_are_the_name_of_one_figure(data, monkeypatch, request):  # noqa: F811
    """Seen: "or KILLED jobs", the first state cut off because a label of another source holds this word too."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    label = db.session.query(KObject).filter_by(kind="label", name="belt").one()
    db.session.add(more := KObject(source_id=label.source_id, kind="label", parent="conveyor_stops_total", name="application", stats={"values": ["FAILED"], "cardinality": 1}))
    db.session.commit()
    request.addfinalizer(lambda: (db.session.delete(more), db.session.commit(), finder._STATE.update(index=None, checked=0.0)))
    finder._STATE.update(index=None, checked=0.0)
    only = {**FAILED, "only": ["STATUS=FAILED|SUCCESS"], "name": "failed or success runs", "by": "ROBOT"}
    answer, _t, _a = _ask(monkeypatch, "runs with STATUS = FAILED or SUCCESS yesterday by robot", Talk(form(**only), form(**only)))
    assert "FAILED or SUCCESS runs" in answer and "most or" not in answer, answer


@pytest.mark.their_databases
def test_who_may_not_query_the_data_is_told_so(near, monkeypatch):
    from supagent.knowledge import curated
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: set())
    monkeypatch.setattr(curated, "databases_here", lambda: [("asking lab", True), ("empty one", False)])
    answer, _t, agent = _ask(monkeypatch, "number of failed runs yesterday", Talk())
    assert "asking lab" in answer and "empty one" not in answer and not agent.read and agent.choices, answer
    monkeypatch.setattr(curated, "databases_here", lambda: [("empty one", False)])
    answer, _t, agent = _ask(monkeypatch, "number of failed runs yesterday", Talk())
    assert "Nothing is learned yet of empty one" in answer and "Learn now" in answer, answer
    monkeypatch.setattr(curated, "databases_here", lambda: [])                             # (a platform with dashboards alone: they are the answer, as before)
    _a, _t, agent = _ask(monkeypatch, "failed runs", Talk())
    assert agent.read


@pytest.mark.their_databases
def test_the_databases_of_this_platform(ctx):
    from superset.extensions import db
    from superset.models.core import Database

    from supagent.knowledge import curated
    from supagent.models import Source

    base = Database(database_name="new metrics", sqlalchemy_uri="promagg://x")
    db.session.add(base)
    db.session.flush()
    db.session.add(src := Source(database_id=base.id, database_name="new metrics", backend="promagg"))
    db.session.commit()
    try:
        assert dict(curated.databases_here())["new metrics"] is False                      # (there, and nothing is learned of it yet)
    finally:
        db.session.delete(src)
        db.session.delete(base)
        db.session.commit()


def test_a_name_and_what_nothing_says_of_it(near, monkeypatch):
    nothing = form(**NOTHING)
    answer, _t, agent = _ask(monkeypatch, "how many licences does robot-3 use?", Talk(nothing, nothing))
    assert not agent.read and agent.choices and "robot-3" in agent.choices[0], (answer, agent.choices)


def test_no_method_is_hidden_by_a_value():
    """A value kept under the name of a method takes its place: the next call of it fails."""
    from supagent.light import agent as A

    for c in [n for n in ast.parse(inspect.getsource(A)).body if isinstance(n, ast.ClassDef)]:
        methods = {f.name for f in c.body if isinstance(f, ast.FunctionDef)}
        values = {x.attr for x in ast.walk(c) if isinstance(x, ast.Attribute) and isinstance(x.ctx, ast.Store) and isinstance(x.value, ast.Name) and x.value.id == "self"}
        assert not methods & values, (c.name, methods & values)


# --------------------------------------------------------------------------- charts in the conversation
@pytest.mark.parametrize("q, kind, rest", [
    ("show me a chart of the failed jobs", "", "the failed jobs"), ("graph of failed jobs per hour yesterday", "", "failed jobs per hour yesterday"), ("plot the memory of the 5 busiest servers", "", "the memory of the 5 busiest servers"),
    ("compare the cpu of srv-1 and srv-2 in a chart", "", "compare the cpu of srv-1 and srv-2"), ("bar chart of jobs by application", "bars", "jobs by application"), ("draw the queue of POOL_03 today against yesterday", "", "the queue of POOL_03 today against yesterday"),
    ("failed jobs yesterday and make a graph of it", "", "failed jobs yesterday"), ("trace la courbe du CPU de srv-3", "line", "CPU de srv-3"), ("fais-moi un graphique des jobs en \u00e9chec par application", "", "jobs en \u00e9chec par application"),
    ("make a chart of it", "", ""), ("en graphique", "", ""), ("as a line chart", "line", ""), ("show it in a bar chart", "bars", "")])
def test_a_chart_is_how_to_show_not_where_to_read(q, kind, rest):
    got = drawing.asked(q)
    assert got is not None and got[0] == kind and got[1].lower() == rest.lower(), got


@pytest.mark.parametrize("q", ["failed jobs yesterday", "show me the chart of the dashboard Shop", "which charts do you know?", "analyse the chart Failed runs", "list the graphs", "the grafana graph of the queue", "how many jobs are in the queue?"])
def test_no_chart_is_asked_for(q):
    assert drawing.asked(q) is None


def _picture(trace):
    return next((t["args"]["picture"] for t in reversed(trace) if (t.get("args") or {}).get("picture")), None)


def test_a_chart_is_drawn_from_the_data(near, monkeypatch):
    answer, trace, agent = _ask(monkeypatch, "chart of failed runs by robot yesterday", Talk(form(by="ROBOT", **FAILED), form(by="ROBOT", **FAILED)))
    p = _picture(trace) or agent.picture
    assert p["kind"] == "bar" and [r[0] for r in p["rows"]][0] == "robot-3" and len(p["rows"]) == 3 and not agent.read, (p, answer)
    answer, trace, agent = _ask(monkeypatch, "graph of failed runs per hour yesterday", Talk(form(by="@hour", **FAILED), form(by="@hour", **FAILED)))
    p = agent.picture
    assert p["kind"] == "line" and not agent.read, (p, answer)


def test_a_chart_that_breaks_takes_nothing_from_the_answer(near, monkeypatch):
    def broken(*_a, **_k):
        raise ValueError("a chart nobody foresaw")
    monkeypatch.setattr(drawing, "draw", broken)
    answer, _t, agent = _ask(monkeypatch, "chart of failed runs by robot yesterday", Talk(form(by="ROBOT", **FAILED), form(by="ROBOT", **FAILED)))
    assert (agent.picture or {}).get("kind") != "bar" and "robot-3" in answer and "nobody foresaw" not in answer and "could not be drawn" in answer and "not enough values" not in answer, answer


def test_one_number_is_drawn_over_its_period(near, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "chart of the failed runs yesterday", Talk(form(**FAILED), form(**FAILED)))
    assert agent.picture and agent.picture["kind"] == "line" and "failed runs" in answer.lower(), answer


def test_a_chart_of_the_answer_before(near, monkeypatch):
    _a, trace, _agent = _ask(monkeypatch, "failed runs by robot yesterday", Talk(form(by="ROBOT", **FAILED)))
    history = [{"role": "user", "content": "failed runs by robot yesterday"}, {"role": "assistant", "content": _a}]
    answer, trace2, agent = _ask(monkeypatch, "make a chart of it", Talk(), earlier=[Said(trace)], history=history)
    assert agent.picture and agent.picture["kind"] == "bar" and "robot-3" in answer and not agent.read, answer
    _a2, _t, agent = _ask(monkeypatch, "and the day before?", Talk(), earlier=[Said(trace), Said(trace2)], history=[*history, {"role": "user", "content": "make a chart of it"}, {"role": "assistant", "content": answer}])
    assert agent.picture and agent.picture["kind"] == "bar", _a2                         # (it goes on as a chart)
    answer, _t, agent = _ask(monkeypatch, "make a chart of it", Talk())                      # nothing was read before
    assert agent.state == "unclear" and agent.choices and not agent.read, answer


def test_as_many_bars_as_were_asked_for():
    lines = [NS(name=f"srv-{n}", value=100.0 - n) for n in range(30)]
    r = NS(lines=lines, state="ok", lowest=False, called="memory", title="memory", by="node", unit="%")
    assert len(drawing._ranking([r], None, None, "the memory of the 5 busiest servers", False)["rows"]) == 5
    assert drawing._ranking([r], None, None, "the memory of the 5 busiest servers", False)["more"] == 0 and drawing._ranking([r], None, None, "memory by server", False)["more"] == 30 - drawing.BARS
    assert len(drawing._ranking([r], None, None, "memory by server", False)["rows"]) == drawing.BARS


def _drawn(monkeypatch, q, figures=None, **given):
    said = form(**given)
    if figures:
        call = said["tool_calls"][0]["function"]
        call["arguments"] = json.dumps({**json.loads(call["arguments"]), "figures": figures})
    _a, _t, agent = _ask(monkeypatch, q, Talk(*[said] * 3))
    return _a, agent.picture


def test_bars_of_two_dates_and_of_two_figures(near, monkeypatch):
    answer, p = _drawn(monkeypatch, "chart of failed runs by robot yesterday compared with the day before", by="ROBOT", **FAILED)
    assert p and p["kind"] == "bar" and len(p["columns"]) == 3 and p["columns"][1] == "yesterday" and all(len(r) == 3 for r in p["rows"]), answer
    answer, p = _drawn(monkeypatch, "bar chart of the runs and the failed runs by robot yesterday", by="ROBOT", figures=[
        {"name": "runs", "source": "S1", "calculate": "count", "field": "", "only": []}, {"name": "failed runs", "source": "S1", "calculate": "count", "field": "", "only": ["STATUS=FAILED"]}])
    assert p and p["kind"] == "bar" and p["columns"][1:] == ["runs", "failed runs"] and all(r[1] >= r[2] for r in p["rows"]), (answer, p)


def test_a_line_for_each_of_the_first_names(near, monkeypatch):
    answer, p = _drawn(monkeypatch, "line chart of failed runs by robot yesterday", by="ROBOT", **FAILED)
    assert p and p["kind"] == "lines" and [x["columns"][1] for x in p["lines"]][0] == "robot-3" and len(p["lines"]) >= 2, (answer, p)      # (78 and 6: not the same scale, a small chart each)


def test_two_dates_are_two_bars():
    p = picture.bar("Failed runs", "ROBOT", [("robot-3", [9.0, 3.0]), ("robot-1", [1.0, None])], ["today", "yesterday"], None, 5)
    assert p["kind"] == "bar" and p["columns"] == ["ROBOT", "today", "yesterday"] and p["rows"][0] == ["robot-3", 9.0, 3.0] and p["more"] == 3
    assert not picture.bar("x", "", [], ["x"], None, 0)


def test_the_page_gets_the_whole_chart():
    """Seen: "compare the cpu of srv-3 and srv-4 today in a chart": one server, until 10:00. The steps of an answer are cut for the page, 40 items of a list, and the points of the chart with them."""
    from supagent import pagekeep

    rows = [[f"2026-09-24T{h:02d}:{m:02d}", s, 50.5] for s in ("srv-3", "srv-4") for h in range(24) for m in (0, 15, 30, 45)]
    chart = {"kind": "line", "columns": ["time", "", "CPU usage (%)"], "rows": rows}
    args = {"understood": "CPU", "state": {"x": ["y" * 50] * 200}, "choices": ["Memory of srv-3"], "picture": chart}
    step = pagekeep.fit_steps([{"tool": "find", "status": "done", "args": args}])[0]
    assert step["args"]["picture"] == chart and step["args"]["choices"] == ["Memory of srv-3"] and len(step["args"]["state"]["x"]) == 40
    assert len(args["state"]["x"]) == 200 and args["picture"] is chart                                    # (what is kept in the database is not touched)
    huge = {**chart, "rows": rows * 200}
    assert "picture" not in pagekeep.fit_steps([{"tool": "find", "args": {"picture": huge}}])[0]["args"]      # (whole, or not at all)
    assert pagekeep.fit_steps([{"tool": "find", "args": {"a": 1}}, {"tool": "x", "args": None}, {"tool": "y"}]) == [{"tool": "find", "args": {"a": 1}}, {"tool": "x", "args": None}, {"tool": "y"}]


# --------------------------------------------------------------------------- what is said of a word in the conversation
@pytest.mark.parametrize("q, term, text", [
    ("for us a bad job is a job FAILED or KILLED", "bad job", "a job FAILED or KILLED"), ("a bad run means STATUS = FAILED", "bad run", "STATUS = FAILED"), ("by long jobs I mean more than 2 hours", "long jobs", "more than 2 hours"),
    ("note: night batch = jobs between 22:00 and 06:00", "night batch", "jobs between 22:00 and 06:00"), ("a late job is one that ended after 08:00", "late job", "one that ended after 08:00"), ("chez nous, un job rouge est un job FAILED", "job rouge", "un job FAILED"),
    ("par job critique j'entends TIER = 1", "job critique", "TIER = 1"), ("no, by bad I mean FAILED or KILLED", "bad", "FAILED or KILLED")])
def test_a_meaning_is_read(q, term, text):
    got = agreed.meaning(q)
    assert got is not None and (got.term, got.text) == (term, text), got


@pytest.mark.parametrize("q", ["how many failed jobs?", "what is a bad job?", "jobs where STATUS = FAILED yesterday", "is it normal?", "the batch is late", "status = FAILED", "failed jobs by application", "it is slow", "and yesterday?", "srv-3 is down", ""])
def test_what_is_no_meaning(q):
    assert agreed.meaning(q) is None


@pytest.mark.parametrize("q, cond", [("only PROD from now on", "for PROD"), ("from now on, ignore UAT", "without UAT"), ("use only the SOUTH zone for the next questions", "for SOUTH zone"), ("d\u00e9sormais, uniquement PROD", "for PROD"), ("only PROD", ""), ("jobs from now on?", "")])
def test_a_condition_for_all_that_follows(q, cond):
    assert agreed.condition(q) == cond


def test_a_message_can_say_and_ask():
    got, cond, rest = agreed.said("for us a bad job is FAILED or KILLED, how many yesterday?")
    assert got.term == "bad job" and not cond and rest == "how many yesterday?"
    assert agreed.said("only PROD from now on. How many failed jobs today?")[1:] == ("for PROD", "How many failed jobs today?")
    assert agreed.said("how many jobs, by application?") == (None, "", "how many jobs, by application?")
    both = agreed.of_chat([{"role": "user", "content": x} for x in ("a bad run means FAILED", "only PROD from now on", "a bad run means JAM", "only UAT from now on")] + [{"role": "assistant", "content": "a bad run means nothing"}])
    assert [m.text for m in both.meanings] == ["JAM"] and both.always == ["for UAT"]


def test_a_meaning_said_in_the_chat_is_used_and_kept_for_nobody_else(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import Known

    answer, trace, agent = _ask(monkeypatch, "for us a shaky run is a run that ended with STATUS = FAILED", Talk())
    assert "Noted" in answer and "shaky run" in answer and "Teach" in answer and not agent.readings, answer
    history = [{"role": "user", "content": "for us a shaky run is a run that ended with STATUS = FAILED"}, {"role": "assistant", "content": answer}]
    llm = Talk(form(**{**FAILED, "name": "shaky runs"}))
    answer, _t, agent = _ask(monkeypatch, "how many shaky runs yesterday?", llm, earlier=[Said(trace)], history=history)
    assert "shaky run = a run that ended with STATUS = FAILED" in llm.asked[0][0][-1]["content"], llm.asked[0][0][-1]["content"]
    assert "Read as you said" in answer and "parcel-runs" in answer, answer
    assert not db.session.query(Known).filter(Known.words.like("%shaky%")).count()


def test_a_condition_said_once_limits_the_next_questions(data, monkeypatch):  # noqa: F811
    _a, trace, _agent = _ask(monkeypatch, "only SOUTH from now on", Talk())
    assert "for SOUTH" in _a, _a
    history = [{"role": "user", "content": "only SOUTH from now on"}, {"role": "assistant", "content": _a}]
    answer, _t, agent = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED), form(**FAILED)), earlier=[Said(trace)], history=history)
    assert "SOUTH" in answer and any("SOUTH" in sql for sql in data.asked[-2:]), (answer, data.asked[-2:])
    answer, _t, agent = _ask(monkeypatch, "how many failed runs in NORTH yesterday?", Talk(form(**FAILED), form(**FAILED)), earlier=[Said(trace)], history=history)
    assert "NORTH" in answer and "SOUTH" not in answer, answer                                  # (what the question says itself comes first)


def test_another_state_takes_the_place_of_the_first_whatever_the_field_is_called(ctx, monkeypatch):
    """Seen (0.19.1 too): "failed jobs in EMEA", then "and killed in EMEA?": 0, those that are failed and killed: the field is STATUS_CODE, and what is said is a status."""
    from supagent.light import measures
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(measures, "field_of", lambda ident, k, v: {"status": ("STATUS_CODE", "KILLED"), "region": ("SALES_REGION", "SOUTH")}.get(k))
    how = {"agg": "count", "only": [["STATUS_CODE", "=", ["FAILED"]], ["SALES_REGION", "=", ["SOUTH"]], ["CHANNEL", "!=", ["TEST"]]], "part": []}
    assert LightAgent._instead(how, {"status": "KILLED", "region": "south"}, 7)["only"] == [["CHANNEL", "!=", ["TEST"]]]
    assert LightAgent._instead(how, {"pool": "P1"}, 7)["only"] == how["only"]
    assert LightAgent._instead({**how, "called": "failed jobs (SALES_REGION = SOUTH)"}, {"status": "KILLED", "region": "south"}, 0)["called"] == "failed jobs (SALES_REGION = SOUTH)"      # (no source: nothing to replace)
    assert LightAgent._instead({**how, "called": "failed records (SALES_REGION = SOUTH)"}, {"STATUS_CODE": "KILLED", "SALES_REGION": "SOUTH"})["called"] == "records"
    assert "called" not in LightAgent._instead({**how, "called": "bad jobs"}, {"STATUS_CODE": "KILLED"})


@pytest.mark.parametrize("then", ["and success?", "and SUCCESS in SOUTH?", "and success in SOUTH?"])
def test_the_share_of_another_state(data, monkeypatch, then):  # noqa: F811
    """Seen: "what percentage failed in EMEA?", then "and killed in EMEA?": 100 %, the killed among the killed; "and killed?": a count."""
    given = form(source="S1", calculate="share", part=["STATUS=FAILED"], only=["ZONE=SOUTH"])
    q = "what percentage of the runs failed yesterday in SOUTH?"
    first, trace, _g = _ask(monkeypatch, q, Talk(given, given))
    answer, _t, _g = _ask(monkeypatch, then, Talk(), earlier=[Said(trace)], history=[{"role": "user", "content": q}, {"role": "assistant", "content": first}])
    one, two = (float(re.search(r"\*\*([\d.]+)%\*\*", a).group(1)) for a in (first, answer))
    assert 0 < two < 100 and abs(one + two - 100) < 0.2, (first, answer)


def test_what_a_measure_holds_by_any_of_its_names(monkeypatch):
    from supagent.light import measures
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(measures, "field_of", lambda ident, k, v: {"status": ("STATUS_CODE", "KILLED")}.get(k))
    share = (7, [], {"agg": "share", "only": [], "part": [["STATUS_CODE", "=", ["FAILED"]]]})
    assert LightAgent._holds(share, "status", "KILLED") and LightAgent._holds(share, "STATUS_CODE", "KILLED") and not LightAgent._holds(share, "region", "SOUTH")
    assert not LightAgent._holds((7, [], "avg"), "status", "KILLED") and LightAgent._as_here({"status": "killed"}, 7) == {"status": "killed", "status_code": "KILLED"}


@pytest.mark.parametrize("q", ["forget that", "Forget it.", "remove the filter", "not only SOUTH any more", "all again", "oublie \u00e7a", "plus seulement SOUTH", "enl\u00e8ve le filtre"])
def test_what_was_said_is_forgotten_when_asked(data, monkeypatch, q):  # noqa: F811
    first, trace, _agent = _ask(monkeypatch, "only SOUTH from now on", Talk())
    history = [{"role": "user", "content": "only SOUTH from now on"}, {"role": "assistant", "content": first}]
    answer, more, _agent = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)], history=history)
    assert answer.startswith(("Forgotten", "Oubli")), answer
    history += [{"role": "user", "content": q}, {"role": "assistant", "content": answer}]
    answer, _t, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED), form(**FAILED)), earlier=[Said(trace), Said(more)], history=history)
    assert "SOUTH" not in answer and "Read as you said" not in answer, answer


@pytest.mark.parametrize("q", ["not only the failed ones?", "how many are not only failed?", "what is dropped?", "all the runs again, by robot", "remove robot-3", "without robot-3"])
def test_what_does_not_forget(q):
    assert not agreed.stops(q)


def test_a_question_is_read_again_with_what_its_word_means(data, monkeypatch):  # noqa: F811
    first, trace, _agent = _ask(monkeypatch, "how many shaky runs yesterday?", Talk(form(source="S1", calculate="count", name="shaky runs"), form(source="S1", calculate="count", name="shaky runs")))
    history = [{"role": "user", "content": "how many shaky runs yesterday?"}, {"role": "assistant", "content": first}]
    llm = Talk(form(**{**FAILED, "name": "shaky runs"}), form(**{**FAILED, "name": "shaky runs"}))
    answer, _t, agent = _ask(monkeypatch, "no, by shaky I mean STATUS = FAILED", llm, earlier=[Said(trace)], history=history)
    assert agent.readings and "FAILED" in answer, answer


# --------------------------------------------------------------------------- what the catalog says
def _entry(kind, title, content, fmt="markdown"):
    from superset.extensions import db

    from supagent.knowledge import catalog
    from supagent.models import Entry

    db.session.add(e := Entry(classification=kind, category="t", title=title, content=content, fmt=fmt, enabled=True))
    db.session.commit()
    catalog.invalidate()
    return e


@pytest.fixture()
def catalog_of(data):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import catalog

    made = []
    yield lambda *a, **k: made.append(_entry(*a, **k))
    for e in made:
        db.session.delete(e)
    db.session.commit()
    catalog.invalidate()


def test_a_condition_written_late_in_a_long_rule_is_given(data, catalog_of):  # noqa: F811
    from supagent.light import asking

    filler = " ".join(f"This page says number {n} of what the team does each morning before the opening." for n in range(12))
    catalog_of("rule", "Rule: stuck runs", f"{filler} A stuck run is a run with ERROR_CATEGORY = 'JAM'. {filler}")
    from tests.test_asking_0150 import cards_of

    some = cards_of("how many stuck runs yesterday?", data)
    got = "\n".join(asking.definitions(["stuck", "run"], some))
    assert "ERROR_CATEGORY = 'JAM'" in got and len(got) < 1400, got


def test_a_long_text_gives_its_beginning_and_what_it_says_of_the_question(app):
    """Seen: a text written on several lines, cut at the end of a line in the middle of its list of servers."""
    from supagent.light import asking

    begin = "The night batch runs on these servers: " + ", ".join(f"srv-{n}" for n in range(1, 30)) + ". "
    lines = begin.replace("srv-9,", "srv-9,\n") + "Its log is kept 30 days.\nThe orders are read from the shop. " + "Nothing else is written here. " * 6 + "A stuck run has STATE = 'HUNG'."
    assert asking._sentences(lines, {"zebra"}, None) == " ".join(lines.split())[:asking.TOLD]                      # (nothing more of the question: as before)
    got = asking._sentences(lines, {"stuck"}, None)
    assert got.startswith(begin.strip()[:asking.TOLD - 10]) and got.endswith("A stuck run has STATE = 'HUNG'.") and "Nothing else" not in got[asking.TOLD:] and len(got) < 2 * asking.TOLD + 2, got
    assert asking._sentences("short, whole", {"zebra"}, None) == "short, whole"


def test_the_glossary_and_the_saved_metrics_are_given(data, catalog_of):  # noqa: F811
    from supagent.light import asking
    from tests.test_asking_0150 import cards_of

    catalog_of("glossary", "Words", "night shift / late shift: STATUS = FAILED between 22:00 and 06:00\nunrelated thing: nothing\n", fmt="yaml")
    catalog_of("index", "Runs", "parcel-runs:\n  saved_metrics:\n    sick robots: {sql: \"COUNT(DISTINCT ROBOT) FILTER (WHERE STATUS = 'FAILED')\", description: robots with a failure}\n", fmt="yaml")
    some = cards_of("how many failed runs by robot?", data)
    got = asking.definitions(["night", "shift"], some)
    assert any("night shift" in x and "22:00" in x for x in got) and not any("unrelated" in x for x in got), got
    from supagent.knowledge import catalog

    assert any(t["title"] == "sick robots" and t["of"] == "parcel-runs" for t in catalog.terms()), catalog.terms()


def test_a_word_explained_for_another_source_explains_nothing_here(data, catalog_of, monkeypatch):  # noqa: F811
    """Seen: "orders by country", then "which ones are late?": the glossary explains a late report (STATUS = LATE), which no order can be, and a dashboard of the reports was read."""
    from supagent.light import asking
    from tests.test_asking_0150 import cards_of

    catalog_of("glossary", "Words", "late report: a report delivered after its deadline (STATUS=LATE, LATE_MINUTES > 0)\nbad run: a run that ended with STATUS=FAILED\n", fmt="yaml")
    some = cards_of("how many failed runs by robot?", data)
    assert not [x for x in asking.definitions(["late"], some) if "deadline" in x] and [x for x in asking.definitions(["bad", "run"], some) if "ended with" in x]
    first, trace, _a = _ask(monkeypatch, "runs by robot yesterday", Talk(form(source="S1", calculate="count", name="runs", by="ROBOT")))
    answer, more, agent = _ask(monkeypatch, "which ones are late?", Talk(), earlier=[Said(trace)], history=[{"role": "user", "content": "runs by robot yesterday"}, {"role": "assistant", "content": first}])
    assert "Nothing is \u201clate\u201d in parcel-runs" in answer and not agent.read, answer


@pytest.mark.parametrize("q", ["which ones are failed?", "the failed ones?", "failed?"])
def test_a_state_alone_is_asked_of_the_data(near, monkeypatch, q):
    answer, trace, agent = _ask(monkeypatch, q, Talk(form(**FAILED), form(**FAILED)))
    assert not agent.read, (answer, [t["tool"] for t in trace])


def test_what_the_codes_of_a_field_mean_is_given(data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import asking
    from tests.test_asking_0150 import cards_of

    f = data.fields["ERROR_CATEGORY"]
    f.description, f.description_source = "J = jam of the belt, B = battery empty", "curated"
    db.session.commit()
    some = cards_of("runs by error category", data)
    assert some[0].codes == {"ERROR_CATEGORY": "J = jam of the belt, B = battery empty"}
    assert any("ERROR_CATEGORY of parcel-runs" in x for x in asking.definitions(["battery"], some))
    f.description_source = "llm"
    db.session.commit()
    assert not cards_of("runs by error category", data)[0].codes                            # (a sentence that nobody checked is no condition)


@pytest.fixture()
def told(data):  # noqa: F811
    """told(the text of the index, by whom): written as the catalog writes it, the search made again."""
    from superset.extensions import db

    from supagent.light import finder

    def write(text, by="curated"):
        data.index.description, data.index.description_source = text, by
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)
    return write


LONG = "Runs of the sorting robots, one document per run, written by the hall controller a few seconds after the end of the run and kept for thirteen months in the archive of the hall. " \
       "The zone is the one of the last attempt. "


def test_the_rule_that_explains_the_rare_word_comes_first(data, catalog_of):  # noqa: F811
    """Seen: "how many heavy jobs": two rules on the jobs came before the only one that says what a heavy job is, and the LLM made a limit up."""
    from supagent.light import asking
    from tests.test_asking_0150 import cards_of

    catalog_of("rule", "Failed runs", "The failed runs are the runs with STATUS = 'FAILED'.")
    catalog_of("rule", "Runs of the night", "The runs of the night have ZONE = 'NORTH'.")
    catalog_of("rule", "How the hall is followed", LONG + "A heavy run is a run with DURATION_S > 7200.")
    some = cards_of("how many heavy runs yesterday?", data)
    got = asking.definitions(["heavy", "run"], some)
    assert "DURATION_S > 7200" in got[0] and any("STATUS = 'FAILED'" in x or "ZONE = 'NORTH'" in x for x in got[1:]), got
    assert asking._strange(["heavy", "run"], some) >= {"heavy"} and not asking._strange(["run", "robot", "fail"], some) and not asking._strange(["heavy"], [])
    known = asking.definitions(["fail", "run"], some)
    assert "STATUS" in known[0] and not any("7200" in x for x in known[:1]), known                 # (every word is known by the source: the order is as before)


def test_a_filter_written_in_the_text_of_the_index_reaches_the_llm(data, told):  # noqa: F811
    """Seen: only the first characters of the text of an index were shown, and its last sentence said what an abandoned job is."""
    from supagent.light import asking
    from tests.test_asking_0150 import cards_of, fill

    told(LONG + "An abandoned run is STATUS = FAILED. The archive is closed on Sundays.")
    q = "number of abandoned runs yesterday"
    some = cards_of(q, data)
    assert "abandoned" not in some[0].text and "abandoned" in some[0].said
    got = asking.definitions(["abandon", "run"], some)
    assert got[0].startswith("- parcel-runs: ") and "An abandoned run is STATUS = FAILED." in got[0] and "Sundays" not in got[0] and "last attempt" not in got[0], got
    llm = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"]))
    fill(llm, q, some, got)
    assert "An abandoned run is STATUS = FAILED" in llm.asked[0][0][1]["content"]
    told("Runs of the sorting robots. An abandoned run is STATUS = FAILED.")
    some = cards_of(q, data)
    assert "abandoned" in some[0].text and not asking._own_texts({"run"}, {"abandon"}, some)        # (short: it is shown whole beside the name, once is enough)


def test_what_a_field_is_said_to_be_is_given_when_it_explains_a_word(data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import asking
    from tests.test_asking_0150 import cards_of

    f = data.fields["ZONE"]
    f.description, f.description_source = "The part of the hall. The dock is ZONE = SOUTH.", "curated"
    db.session.commit()
    some = cards_of("runs by zone", data)
    assert some[0].notes["ZONE"].endswith("SOUTH.") and any(x.startswith("- ZONE of parcel-runs: The dock is") for x in asking.definitions(["dock", "run"], some))
    assert not any("ZONE of parcel-runs" in x for x in asking.definitions(["run"], some))           # (nothing of the question: not said)


@pytest.mark.parametrize("sentence, limits", [("An abandoned run is STATUS = FAILED.", True), ("A slow run has DURATION_S > 60.", True), ("The late ones: STATUS is LATE.", True),
                                              ("The zone is the one of the last attempt.", False), ("Nothing = here.", False)])
def test_a_sentence_that_writes_a_condition(sentence, limits):
    from supagent.light import asking

    assert asking._writes_a_limit(sentence, {"STATUS": "word", "DURATION_S": "number", "ZONE": "word"}) is limits


def test_a_word_the_text_explains_by_a_filter_is_not_all_the_records(data, told, monkeypatch):  # noqa: F811
    """Without the LLM: "abandoned runs" is in the text of the index, and all its records were counted under that name."""
    from supagent.light import asking

    told(LONG + "An abandoned run is STATUS = FAILED.")
    assert "abandon" in asking.filter_words(data.index) and "run" not in asking.filter_words(data.index) and not asking.filter_words(data.metric) and not asking.filter_words(None)

    class Silent(Talk):
        def __call__(self, *a, **k):
            raise RuntimeError("no answer")
    answer, _t, _a = _ask(monkeypatch, "number of abandoned runs yesterday", Silent())
    assert "documents in parcel-runs" not in answer.lower() and not re.search(r"\*\*\d", answer), answer
    answer, _t, _a = _ask(monkeypatch, "number of abandoned runs yesterday", Talk(form(source="S1", calculate="count", name="abandoned runs", only=["STATUS=FAILED"])))
    assert "not limited to" not in answer.lower() and "STATUS = FAILED" in answer, answer
    told(LONG)
    assert not asking.filter_words(data.index)


def test_a_text_written_by_a_person_is_searched_whole_and_the_synonyms_too(data, told):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from tests.test_asking_0150 import cards_of

    late = " ".join(f"word{chr(97 + n)}{chr(97 + n)}" for n in range(26)) + " zeppelin"
    data.index.synonyms = ["dirigible"]
    told(late)
    assert [c.name for c in cards_of("zeppelin yesterday", data)] == ["parcel-runs"] and [c.name for c in cards_of("dirigible yesterday", data)] == ["parcel-runs"]
    told(late, "llm")
    assert not cards_of("zeppelin yesterday", data) and [c.name for c in cards_of("dirigible yesterday", data)] == ["parcel-runs"]      # (of a text that nobody checked: its beginning)
    data.index.synonyms = None
    told(late + " conveyor stops")
    ix = finder.index()
    docs = {ix.names[d] for d in ix.in_text.get("conveyor", ())}
    assert "parcel-runs" not in docs and not ix.late, docs                                          # (a word that something else has ranks as before: no source moves)
    assert len(finder.text_tokens(late)) == finder.TEXT_WORDS and "zeppelin" in finder.every_token(late)


@pytest.mark.parametrize("q", ["analyse {}", "analyze {}", "check {}", "diagnose {}", "describe {}", "health of {}", "overview of {}", "review {}", "summary of {}", "bilan de {}", "controle {}"])
def test_the_verbs_that_ask_how_one_thing_goes(data, q):  # noqa: F811
    """Seen: "check srv-3" was looked at, "analyse srv-3:9100" was a question on the data called "analyse"."""
    from supagent.light.agent import LightAgent

    for name in ("srv-3", "srv-3:9100"):
        assert LightAgent._own_words(q.format(name), [name]) == []
    assert LightAgent._own_words("cpu of srv-3", ["srv-3"]) == ["cpu"]


# --------------------------------------------------------------------------- the opening page
def test_the_opening_page_has_the_questions_that_were_set(light):  # noqa: F811
    from supagent.light.agent import LightAgent
    from supagent.security import acting_as

    with acting_as("admin"):
        assert LightAgent("admin").first_questions() == ["How is production?"]
        _set(light__questions={"How are the robots?": ["Warehouse robots"], "Lost one": ["No such dashboard"], "": ["Warehouse robots"]})
        try:
            assert LightAgent("admin").first_questions() == ["How is production?", "How are the robots?"]
            _set(light__status_boards=[])
            assert LightAgent("admin").first_questions() == ["How are the robots?"]
        finally:
            _set(light__questions=None, light__status_boards=["Shop overview"])


@pytest.mark.parametrize("q", ["How are the robots?", "how are the robots", "How are the robots yesterday?"])
def test_a_question_that_was_set_reads_its_own_dashboards(light, monkeypatch, q):  # noqa: F811
    _set(light__questions={"How are the robots?": ["Warehouse robots"]})
    try:
        answer, _t, agent = _ask(monkeypatch, q, Talk("The battery is low.", "The battery is low."))
        assert {t for t, _w in agent.read} == {"Battery level"}, answer
        _a, _t, agent = _ask(monkeypatch, "how is production?", Talk("fine", "fine"))
        assert "Battery level" not in {t for t, _w in agent.read}
    finally:
        _set(light__questions=None)


# --------------------------------------------------------------------------- the servers of LLM
TOOL = [{"type": "function", "function": {"name": "ask_figures", "parameters": {"type": "object", "properties": {"figures": {"type": "array"}}}}}]


@pytest.fixture()
def fresh(monkeypatch):
    from supagent import llm as L

    for name in ("_FORMS", "_CALLS"):
        monkeypatch.setattr(L, name, {})
    return L


@pytest.mark.parametrize("refuses", [True, False])
def test_a_server_without_schema_nor_tools_fills_in_the_form_as_text(server, fresh, refuses):  # noqa: F811
    def answer(path, body):
        if "response_format" in body or "tools" in body:
            return (400, "unknown field response_format, tools") if refuses else (200, says("There are many failed jobs."))
        return 200, says('{"figures":[]}')
    server.answer = answer
    c = client(server)
    asked = [{"role": "system", "content": "fill in"}, {"role": "user", "content": "q"}]
    assert c.form(asked, TOOL, 100, "{}")["content"] == '{"figures":[]}' and "as JSON on one line" in server.asked[-1][1]["messages"][0]["content"]
    n = len(server.asked)
    c.form(asked, TOOL, 100, "{}")
    assert len(server.asked) == n + 1 and server.kept.get("form_as_tool") is False           # (known from then on: one call)


def test_a_server_that_is_away_is_not_asked_three_times(server, fresh):  # noqa: F811
    server.answer = lambda path, body: (401, "no")
    with pytest.raises(fresh.LLMError):
        client(server).form([{"role": "system", "content": "x"}, {"role": "user", "content": "q"}], TOOL, 100)
    assert len(server.asked) <= 2 and not fresh._CALLS


# --------------------------------------------------------------------------- is it ready?
def _client(*answers):
    llm = Talk(*answers)
    llm.base, llm.model, llm.reasons = "http://x", "m", lambda: False
    return llm


def test_the_form_is_really_tried(ctx):
    from supagent.light import ready

    how, why, _s = ready._form(_client(form(source="S1", calculate="count", only=["STATUS=FAILED"], name="failed jobs")))
    assert how and not why
    assert "writes a text" in ready._form(_client("OK", "OK"))[1]
    assert "HTTP 503" in ready._form(_client(RuntimeError("HTTP 503: busy")))[1]
    other = form(source="S1", calculate="count", name="jobs")
    assert "something else" in ready._form(_client(other, other))[1]


def test_an_llm_that_says_ok_and_fills_in_no_form_is_not_ready(ctx, monkeypatch):
    from supagent import llm as L
    from supagent.light import ready

    monkeypatch.setattr(L, "LLM", lambda *a, **k: _client("OK", "I think it is fine.", "Really fine."))
    got = ready._llm()
    assert got.state == "bad" and "no question can be asked" in got.said and "response_format" in got.do, got
    asked = form(source="S1", calculate="count", only=["STATUS=FAILED"], name="failed jobs")
    monkeypatch.setattr(L, "LLM", lambda *a, **k: _client("OK", asked))
    got = ready._llm()
    assert got.state == "ok" and "it chooses a source and its conditions" in got.said and "busy" not in got.said, got
    monkeypatch.setattr(ready, "SLOW_LLM", -1.0)
    monkeypatch.setattr(L, "LLM", lambda *a, **k: _client("OK", asked))
    assert (got := ready._llm()).state == "warn" and "busy or slow" in got.said, got


def test_who_has_the_chat_and_not_the_data(ctx, monkeypatch):
    from superset.extensions import db, security_manager as sm
    from superset.models.core import Database

    from supagent.light import ready
    from supagent.models import Source
    from supagent.security import acting_as

    base = Database(database_name="rights lab", sqlalchemy_uri="sqlite://")
    db.session.add(base)
    db.session.flush()
    db.session.add(src := Source(database_id=base.id, database_name="rights lab", backend="osagg"))
    role = sm.add_role("Chat only")
    pvm = sm.find_permission_view_menu("can_read", "AIAgent") or sm.add_permission_view_menu("can_read", "AIAgent")
    sm.add_permission_role(role, pvm)
    db.session.commit()
    try:
        with acting_as("admin"):
            got = ready._rights()
        assert got.state == "warn" and "Chat only" in got.said and "database access on" in got.do, got
        with acting_as("nobody"):
            got = ready._rights()
        assert got.state == "bad" and "rights lab" in got.said, got
        sm.add_permission_role(role, sm.find_permission_view_menu("all_database_access", "all_database_access") or sm.add_permission_view_menu("all_database_access", "all_database_access"))
        with acting_as("admin"):
            got = ready._rights()
        assert got.state == "ok" or "Chat only" not in got.said, got
    finally:
        db.session.delete(sm.find_role("Chat only"))
        db.session.delete(src)
        db.session.delete(base)
        db.session.commit()


def test_a_real_query_of_each_database(data, monkeypatch):  # noqa: F811
    from supagent.light import ready
    from supagent.models import Source
    from supagent.security import acting_as
    from superset.extensions import db

    monkeypatch.setattr(ready, "_mine", lambda: [NS(id=data.source)])
    src = db.session.get(Source, data.source)
    with acting_as("admin"):
        ok, text = ready._one_query(src, "index")
        assert ok and "parcel-runs read: 7" in text, text
        monkeypatch.setattr(ready, "_mine", lambda: [])
        assert ready._one_query(src, "index") == (False, "this person may not query it")


def test_the_answers_are_json(near, monkeypatch):
    """What the page is given of a chart is plain JSON."""
    _a, trace, agent = _ask(monkeypatch, "chart of failed runs by robot yesterday", Talk(form(by="ROBOT", **FAILED), form(by="ROBOT", **FAILED)))
    assert json.loads(json.dumps(agent.picture)) == agent.picture
