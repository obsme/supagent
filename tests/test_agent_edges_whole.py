"""The full agent where a part of it does not answer: a check that breaks never loses the answer, a block that cannot be read is left
out of the question, a tool that fails is said to the LLM. And the small notes an answer gets."""
from __future__ import annotations

import datetime as dt
import json
import types

import pytest
from test_agent_loop import SQL_ROWS, ScriptedLLM, agent_with, call, say
from test_knowledge import world  # noqa: F401  (the fixture)


def broken(*a, **k):
    raise RuntimeError("the database is away")


@pytest.fixture()
def bare(ctx, monkeypatch):
    """An agent that has only what a test gives it."""
    from supagent.agent import Agent, ChartGuard

    a = object.__new__(Agent)
    a.username, a.on_step, a.should_stop, a.rich, a.max_steps, a.usage = "alice", None, None, True, 10, {}
    a.llm, a.names, a.local = ScriptedLLM([]), {"execute_sql", "generate_chart"}, {}
    a.superset = types.SimpleNamespace(schema=lambda name: {}, available=True, error=None)
    a.guard = ChartGuard(a)
    return a


@pytest.fixture()
def on(ctx):
    """set(key, value): a setting for one test."""
    from supagent import settings

    before = {}

    def set_(key, value):
        before.setdefault(key, settings.get(key))
        settings.set_value(key, value)

    yield set_
    for k, v in before.items():
        settings.set_value(k, v)


def ran(sql, **kw):
    return {"tool": "execute_sql", "called": "execute_sql", "status": "done", "args": {"request": {"sql": sql}}, "result": SQL_ROWS, **kw}


# ------------------------------------------------------------------ a check that breaks
@pytest.mark.parametrize("breaks, ask", [
    ("supagent.knowledge.brief._graph", lambda a: a._map_named("How is checkout?")),
    ("supagent.knowledge.brief.server_places", lambda a: a._own_logs_unread("Who held the long transaction on the database?", [])),
    ("supagent.knowledge.period.period_window", lambda a: a._period_widened("And yesterday?", [ran("SELECT 1")])),
    ("supagent.knowledge.period.period_window", lambda a: a._claims_period("On 14 September", []) or None),
    ("supagent.knowledge.definitions.computed_terms", lambda a: a._definition_differs("What is the refund rate?", [ran("SELECT 1")])),
    ("supagent.knowledge.rulecheck._queries", lambda a: a._other_reading("BILLING had 3", [ran("SELECT 1")]) or None),
    ("supagent.knowledge.linkfinder.log_tables", lambda a: a._logs_scope_hint({"table": "logs", "where": ""}) or None),
    ("supagent.agent.keep_or_drop", lambda a: a._keep_or_drop([{"role": "user", "content": "errors of shop"}], "Do you want the same period?")),
    ("supagent.agent.needless_ask", lambda a: a._needless_ask("How is ACME?", "Which one?")),
])
def test_a_check_that_breaks_never_loses_the_answer(bare, on, monkeypatch, breaks, ask):
    import importlib

    module, name = breaks.rsplit(".", 1)
    if hasattr(importlib.import_module(module), name):
        monkeypatch.setattr(breaks, broken)
    on("agent.definition_check", True)
    on("agent.period_window_check", True)
    bare.chat_period, bare._period_sent_at, bare.places = "from 14 to 20 September 2026", 0, [("BILLING", "app", ["logs"])]
    assert ask(bare) is None


def test_a_database_that_does_not_answer_the_checks(bare, monkeypatch):
    from superset.extensions import db

    from supagent import agent as mod

    bare.chat_period = "this morning"
    monkeypatch.setattr(db.session, "query", broken)
    trace = [ran('SELECT COUNT(*) FROM "jobs"')]
    assert bare._period_lost(trace) is None and bare._which_one("How many jobs did the team run?", trace) is None and bare._database_of("jobs") is None
    assert mod.zero_by_text("0 errors", [ran("SELECT COUNT(*) AS n FROM \"jobs\" WHERE \"msg\" LIKE '%ACME%'", result='{"rows": [{"n": 0}]}')]) is None


def test_the_period_an_answer_claims(bare, on, monkeypatch):
    from supagent.knowledge import period

    a = bare
    assert a._claims_period("On 14 September", []) is False                                     # not sent back for it
    a.chat_period, a._period_sent_at = "from 14 to 20 September 2026", 0
    monkeypatch.setattr(period, "period_window", lambda *x: None)
    assert a._claims_period("On 14 September", []) is False
    monkeypatch.setattr(period, "period_window", lambda *x: (dt.date(2026, 9, 14), dt.date(2026, 9, 21)))
    assert a._claims_period("Between 14 September and 20 September", []) and not a._claims_period("In all", []) and not a._claims_period("On 14 September", [ran("SELECT 1")])


def test_checks_switched_off_and_without_query(bare, on):
    a = bare
    on("agent.definition_links", False)
    on("agent.definition_check", True)
    on("agent.check_numbers", False)
    assert a._definition_unlinked("the share of refunds", []) is None and a._definition_differs("x", [{"tool": "list_charts"}]) is None and a._invented("12 errors", []) == []
    a._names_refused, a.names_only = None, True
    assert "names asked" in a._names_only("execute_sql", {"sql": "SELECT 1"}) and a._names_only("execute_sql", {"sql": "SELECT 1"}) is None
    a._shapes = None
    assert a._day_by_day("execute_sql", {"sql": "SELECT COUNT(*) FROM t WHERE d = '2026-09-01'"}) is None and a._shapes
    a.reach = None
    a._keep_reach("not json")
    assert a.reach is None


def test_the_team_when_there_are_two(bare, world):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge.store import upsert

    upsert(world["run"], world["s_jobs"], "field", "jobs", "TEAM", {"data_type": "keyword", "stats": {"cardinality": 2, "values": ["red", "blue"]}})
    db.session.commit()
    trace = [ran('SELECT COUNT(*) FROM "jobs"')]
    assert bare._which_one("How many jobs did the team run?", trace) == ("team", "TEAM", ["red", "blue"])
    assert bare._which_one("How many jobs did the team red run?", trace) is None


def test_the_notes_of_an_answer(bare, monkeypatch):
    from supagent import agent as mod

    monkeypatch.setattr(bare, "_unapplied", lambda *a: ["Leave the test servers out"])
    monkeypatch.setattr(mod, "limit_as_count", lambda *a: 100)
    said = bare._marks("There are 100 jobs", [])
    assert "Leave the test servers out" in said and "100" in said


# ------------------------------------------------------------------ the tools called
def test_the_tool_really_called(bare, monkeypatch):
    from supagent import mcp_sources

    a = bare
    a.wants_saved_chart, a.redirected_chart, a.registry = True, False, None
    assert "generate_chart with save_chart=true" in a._call("chart_from_sql", {"sql": "SELECT 1"})[1] and a.redirected_chart
    assert "█" in a._call("show_chart", {"title": "n", "labels": ["A"], "values": [3]})[1] and "tool error" in a._call("show_chart", {"nothing": 1})[1]
    a.mcp_tools = {"wiki__search"}
    monkeypatch.setattr(mcp_sources, "call", lambda user, name, args: f"{user} {name}")
    assert a._call("wiki__search", {}) == ("wiki__search", "alice wiki__search")
    a.superset.call = lambda name, args: "saved"
    a.guard = types.SimpleNamespace(before=lambda n, x: ("update_chart", x, None), after=lambda n, x, c: c)
    assert a._call("generate_chart", {}) == ("update_chart", "(a chart with this name was already saved: update_chart was used)\nsaved")
    a.guard = types.SimpleNamespace(before=lambda n, x: (n, x, "refused"))
    assert a._call("generate_chart", {}) == ("generate_chart", "refused")


def test_a_note_that_cannot_be_saved(bare, monkeypatch):
    from supagent import tools

    monkeypatch.setattr(tools, "add_note", lambda text, personal: {"error": "the notes are switched off"})
    said, steps = bare._quick_note("Note for the team: the backup runs at 02:00")
    assert said == "The note was not saved: the notes are switched off" and steps[0]["status"] == "error"


# ------------------------------------------------------------------ a general question
def test_a_general_question(bare, on, monkeypatch):
    from supagent.knowledge import brief, resolve

    a = bare
    on("agent.general_answers", True)
    a.moa = types.SimpleNamespace(general=True, active=False, route=None)
    monkeypatch.setattr(brief, "named_line", lambda q: "checkout: a service")
    assert a._general("Write a script for checkout", "") is False
    monkeypatch.setattr(brief, "named_line", broken)
    assert a._general("Write a script", "") is False
    monkeypatch.setattr(brief, "named_line", lambda q: "")
    monkeypatch.setattr(resolve, "where_block", lambda q, shown: "")
    assert a._general("Write a script", "") is True
    messages = a._general_messages("Write a script", [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": ""}])
    assert [m["role"] for m in messages] == ["system", "user", "user"]
    a.usage = {}
    a.llm = ScriptedLLM([RuntimeError("away"), say("NEEDS_DATA"), say("#!/bin/sh")])
    assert a._general_answer(messages) is None and a._general_answer(messages) is None and a._general_answer(messages).startswith("#!/bin/sh")


# ------------------------------------------------------------------ what is given with the question
def test_a_weak_question_and_its_reading(bare, on, monkeypatch):
    """The ways found by the question and by its reading, a path, what the team kept; a block that cannot be read is left out."""
    from supagent import roles
    from supagent.knowledge import brief, experience, overview

    a = bare
    recipe = lambda i, **k: {"id": i, "question": f"question {i}", "query": f"SELECT {i}", "tool": "execute_sql", "status": "helpful", "uses": 2, **k}  # noqa: E731
    ways = {"slow?": [recipe(1, tool="path", query="1. the logs  2. the pods")], "is checkout slow?": [recipe(1), recipe(2, brief="by hour", seconds=1.5, database_id=7), recipe(3), recipe(4)]}
    monkeypatch.setattr(experience, "recipes_for", lambda q: list(ways.get(q, [])))
    monkeypatch.setattr(roles, "is_ai_admin", broken)
    monkeypatch.setattr(brief, "server_places", broken)
    monkeypatch.setattr(overview, "saved_content", lambda: "x")
    on("agent.overview_block", True)
    on("search.enabled", False)
    a.understood = {"as": "is checkout slow?"}
    a.moa = None
    text = a._question_blocks("slow?")
    assert "the way it was answered (helpful, used 2 time(s)): 1. the logs 2. the pods" in text and "kept of it: by hour" in text and "SELECT 3" in text and "SELECT 4" not in text
    assert "on database id 7 (helpful, used 2 time(s), 1.5 s)" in text and [s["question"] for s in a.understood["similar"]] == ["question 1", "question 2", "question 3"]
    a.understood = None
    assert a._question_blocks("Who restarted the database?") is not None


def test_the_rules_said_again(bare, monkeypatch):
    from supagent.knowledge import catalog

    monkeypatch.setattr(catalog, "rules", lambda: [{"title": f"rule {i}", "text": "x" * 9000, "body": "x" * 9000} for i in range(8)])
    assert "Apply the team's rules" in bare._rules_reminder()
    monkeypatch.setattr(catalog, "rules", broken)
    assert bare._rules_reminder() == ""


# ------------------------------------------------------------------ the logs of a late input
def test_the_logs_of_the_late_inputs(bare, on, monkeypatch):
    from supagent import agent as mod, tools
    from supagent.knowledge import linkfinder

    on("agent.inputs_logs", True)
    tables = [{"table": "metrics-x", "owners": {"other": "team"}}, {"table": "logs-a", "owners": {"feed": "feed", "pool": "pool"}}, {"table": "logs-b", "owners": {"feed": "feed"}}]
    monkeypatch.setattr(linkfinder, "log_tables", lambda: tables)
    asked = []
    says = {"logs-a": "Nothing new over the window.", "logs-b": "New: still waiting for its inputs. As every day: x"}
    monkeypatch.setattr(tools, "compare_logs", lambda **k: asked.append(k["where"]) or {"conclusion": says[k["table"]]})
    req = {"start": "2026-09-01 06:00", "end": "2026-09-01 07:00"}
    found = [("rates", "feed", "")]
    monkeypatch.setattr(mod, "UPSTREAM_LOG_CALLS", 3)
    said = mod.Agent._upstream_logs(found, req, [("pool", "P1, P2")])
    assert "still waiting for its inputs" in said and "As every day" not in said and asked[0] == "\"feed\" IN ('rates') AND \"pool\" IN ('P1', 'P2')"
    monkeypatch.setattr(mod, "UPSTREAM_LOG_CALLS", 1)
    assert "nothing new over the window" in mod.Agent._upstream_logs(found, req)


# ------------------------------------------------------------------ the end of an answer
def test_the_last_words_written_twice(bare, monkeypatch):
    from supagent import agent as mod

    a = bare
    a.usage = {}
    block = "The checkout service was slow between 08:00 and 09:00 because its database waited on a lock held by the export.\n"
    many = say("Checkout was slow this morning.\n\n" + block * 12)
    monkeypatch.setattr(a, "_plain", lambda messages, cap: many)
    a.llm.last_usage = {}
    text = a._out_of_steps([{"role": "user", "content": "x"}], [])
    assert text.count("held by the export") < 6 and text.startswith("Checkout was slow")
    monkeypatch.setattr(a, "_plain", lambda messages, cap: say("Let me check the logs now."))
    assert a._found_now([]) == ""
    monkeypatch.setattr(a, "_plain", broken)
    assert a._found_now([]) == ""
    assert mod.repeating("a\nb") is None


def test_a_model_that_reasons_asked_without_its_tools(bare):
    from supagent.llm import EmptyAnswer

    a = bare
    a.llm = ScriptedLLM([EmptyAnswer("no text"), say("Done.")])
    a.llm.reasons = lambda: True
    a._specs = [{"type": "function", "function": {"name": "execute_sql"}}]
    assert a._plain([{"role": "user", "content": "x"}], 100)["content"] == "Done." and a.llm.choices[0] == "none"


def test_a_step_sent_on_by_the_page(bare):
    from supagent.agent import Cancelled

    a = bare

    def stop(trace):
        raise Cancelled("stopped by the user")
    a.on_step, a.should_stop = stop, lambda: True
    for f in (lambda: a._report([]), a._check_stop):
        with pytest.raises(Cancelled):
            f()


def test_a_cause_blamed_and_never_looked_up(ctx, on, monkeypatch):
    """Sent back once, and the next step must call a tool."""
    from supagent import agent as mod

    on("agent.force_tool", True)
    monkeypatch.setattr(mod.Agent, "_unlooked", lambda self, answer, trace: ["srv-1"])
    a, done = agent_with(monkeypatch, [call("execute_sql", {"sql": "SELECT 1"}), *[say("The restart of srv-1 caused the errors.") for _ in range(9)]])
    a.names.add("records_about")
    answer, _trace = a.ask("Why did checkout fail this morning?")
    sent = [str(m["content"]) for m in a.llm.seen[-1] if m["role"] == "user"]
    assert "srv-1" in answer and done and any(mod.UNLOOKED_NUDGE.format(names="srv-1") == x for x in sent)


# ------------------------------------------------------------------ small readings of a text
def test_the_small_readings(ctx):
    from supagent import agent as mod

    assert mod.categories([]) == (None, 0) and mod.categories([1]) == (None, 0) and mod.logs_lead("nothing") is None
    assert mod.knowledge_read('x "spelling": [cut] y') == [] and mod.knowledge_read('x "spelling": [{"typed": "chekout", "read": "checkout"}] y') == [{"typed": "chekout", "read": "checkout"}]
    assert mod.announced_plan("") is None and mod.announced_plan("I will do this in two steps:\n1. Read the logs\n2. Read the pods\n")
    long = "\n".join(f"line {i} says something else, {i * i}" for i in range(12))
    assert mod.repeating(long) is None
