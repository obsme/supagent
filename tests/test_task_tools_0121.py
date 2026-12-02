"""(0.12.1) The tools a task needs (agent.task_tools): while a work-plan task of a known kind is in progress, the LLM
is offered the core tools, work_plan and that kind's tools, not every tool (an investigation was offered 25 tools at
every call). A tool the set lacks still runs, and that task gets every tool from then on. Off: the tools of 0.12.0."""

from __future__ import annotations

import copy
import json
import logging

from test_agent_loop import ScriptedLLM, agent_with, call, say

QUESTION = "Give me the revenue, the orders, the refunds and the returns of the week, and the share of each country."
CORE = ("execute_sql", "get_dataset_info")
OTHERS = ("generate_chart", "list_charts", "export_excel", "send_email", "compare_groups", "compare_to_usual",
          "chart_anomalies", "compare_logs", "system_links", "search_notes", "records_about")
FACTS = "The facts: compare_groups on the question's scope (what is off against the usual, the stages)"
WHERE = "Where: the field and the values that hold the change"


def _spec(name: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": name, "parameters": {"type": "object"}}}


class ToolsLLM(ScriptedLLM):
    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
        self.tools = [*getattr(self, "tools", []), copy.deepcopy(tools)]
        return super().chat(messages, tools=tools, max_tokens=max_tokens, tool_choice=tool_choice)


def _run(monkeypatch, replies, on):
    from supagent import settings
    from supagent.agent import Agent

    real = settings.get
    if on is not None:
        monkeypatch.setattr(settings, "get", lambda key: on if key == "agent.task_tools" else real(key))
    a, ran = agent_with(monkeypatch, [], results=lambda n, args: json.dumps({"success": True, "rows": []}))
    a.llm = ToolsLLM(copy.deepcopy(replies))
    a.names = set(CORE) | set(OTHERS)
    monkeypatch.setattr(Agent, "_specs_for", lambda self, q: [_spec(n) for n in (*CORE, *OTHERS)])
    a.ask(QUESTION)
    return a, ran


def _names(tools) -> set[str]:
    return {s["function"]["name"] for s in tools or []}


def _sql(tag: str) -> dict:
    return {"request": {"database_id": 1, "sql": f"SELECT SUM(x) AS {tag} FROM t"}}


ALL = set(CORE) | set(OTHERS) | {"work_plan"}


def _facts_script():
    return [call("work_plan", {"tasks": [{"title": FACTS, "status": "in_progress"}, {"title": WHERE}]}),
            call("compare_groups", {"request": {"scope": "week"}}),
            call("execute_sql", _sql("one")),
            call("work_plan", {"tasks": [{"id": 1, "title": FACTS, "status": "done", "note": "late on A"},
                                         {"id": 2, "title": WHERE, "status": "done", "note": "on A"}]}),
            say("Late on A."), say("Late on A."), say("Late on A.")]


def test_task_kind_of_the_seeded_steps():
    from supagent.agent import INTENT_TOOLS
    from supagent.ledger import INVESTIGATION_TASKS, TASK_TOOLS, task_kind

    assert [task_kind(t) for t in INVESTIGATION_TASKS] == ["facts", "where", "why", "check", "changed"]
    assert [task_kind(t.upper()) for t in INVESTIGATION_TASKS] == ["facts", "where", "why", "check", "changed"]
    assert task_kind("How many orders were late last week") == "facts"
    assert task_kind("Which desks hold the delay") == "where"
    assert task_kind("Why the batch waits") == "why"
    assert task_kind("Verify the count on the same rows") == "check"
    assert task_kind("The release before the effect began") == "changed"
    assert task_kind("Revenue of the week") is None              # no word of a kind
    assert task_kind("The deploy before the slowdown: why") is None       # two kinds: unsure
    assert task_kind("") is None
    assert set(TASK_TOOLS) == {"facts", "where", "why", "check", "changed"}
    assert set().union(*TASK_TOOLS.values()) <= INTENT_TOOLS     # only names of TOOLS_OF


def test_a_facts_task_gets_its_tools(ctx, monkeypatch):
    a, _ran = _run(monkeypatch, _facts_script(), True)
    tools = a.llm.tools
    assert _names(tools[0]) == ALL                               # no task in progress yet: every tool
    facts = set(CORE) | {"work_plan", "compare_groups", "compare_to_usual", "chart_anomalies"}
    assert _names(tools[1]) == facts and _names(tools[2]) == facts   # while the facts are in progress
    assert not _names(tools[1]) & {"generate_chart", "list_charts", "export_excel", "send_email"}
    assert _names(tools[4]) == ALL                               # every task done: every tool again
    assert [s["function"]["name"] for s in tools[1]] == [n for n in (*CORE, *OTHERS, "work_plan") if n in facts]


def test_a_missing_tool_runs_and_widens_the_set(ctx, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="supagent.agent")
    monkeypatch.setattr(logging.getLogger("supagent.agent"), "disabled", False)   # (an app's logging config turns
    #                                                                                  the existing loggers off)
    replies = [call("work_plan", {"tasks": [{"title": FACTS, "status": "in_progress"}, {"title": WHERE}]}),
               call("compare_logs", {"request": {"scope": "week"}}),        # not in the facts' set
               call("export_excel", {"request": {"sql": "SELECT 1"}}),      # another one: logged once
               call("work_plan", {"tasks": [{"id": 1, "title": FACTS, "status": "done", "note": "late on A"},
                                            {"id": 2, "title": WHERE, "status": "in_progress"}]}),
               call("execute_sql", _sql("two")),
               call("work_plan", {"tasks": [{"id": 2, "title": WHERE, "status": "done", "note": "on A"}]}),
               say("Late on A."), say("Late on A."), say("Late on A.")]
    a, ran = _run(monkeypatch, replies, True)
    tools = a.llm.tools
    assert [n for n, _ in ran][:2] == ["compare_logs", "export_excel"]          # it ran, as today
    assert "compare_logs" not in _names(tools[1])                              # it was not offered
    assert _names(tools[2]) == ALL and _names(tools[3]) == ALL                 # the facts widened from then on
    where = set(CORE) | {"work_plan", "compare_groups", "system_links"}
    assert _names(tools[4]) == where                                           # another task: its own set
    widened = [r for r in caplog.records if "every tool" in r.getMessage()]
    assert len(widened) == 1 and "task 1 " in widened[0].getMessage()
    assert "compare_logs" in widened[0].getMessage()


def test_off_offers_today_s_tools(ctx, monkeypatch):
    from supagent import settings

    assert settings.BY_KEY["agent.task_tools"].default is False
    replies = _facts_script()                                          # one script: the same call ids each run
    absent, _ = _run(monkeypatch, replies, None)
    monkeypatch.undo()
    off, _ = _run(monkeypatch, replies, False)
    monkeypatch.undo()
    on, _ = _run(monkeypatch, replies, True)
    assert absent.llm.tools == off.llm.tools and all(_names(t) == ALL for t in off.llm.tools)
    assert absent.llm.seen == off.llm.seen                             # the messages too
    assert any(x != y for x, y in zip(absent.llm.tools, on.llm.tools))     # the test can tell: on, they differ
    specs = [_spec("execute_sql"), _spec("compare_logs")]
    assert off._task_specs(specs) is specs                                  # off: the very same list


def test_unknown_kind_offers_today_s_tools(ctx, monkeypatch):
    from supagent.ledger import task_kind

    title = "Revenue of the week"
    assert task_kind(title) is None
    replies = [call("work_plan", {"tasks": [{"title": title, "status": "in_progress"},
                                            {"title": "Orders of the week"}]}),
               call("execute_sql", _sql("one")),
               call("work_plan", {"tasks": [{"id": 1, "title": title, "status": "done", "note": "3"},
                                            {"id": 2, "title": "Orders of the week", "status": "done", "note": "3"}]}),
               say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    a, _ = _run(monkeypatch, replies, True)
    assert a.llm.tools and all(_names(t) == ALL for t in a.llm.tools)


# ---------------------------------------------------------------- (0.12.1) final review fixes

DEEPER = "Deeper: the change or record behind the cause (records_about with the parts you blame: changes, releases, " \
    "alerts before the effect began)"


def test_records_about_while_deeper_is_in_progress(ctx, monkeypatch):
    """(I5) The seeded step "Deeper" names records_about: it is offered while that step is in progress (and to the
    "why" and "check" kinds)."""
    from supagent.ledger import TASK_TOOLS

    assert {"changed", "why", "check"} == {k for k, v in TASK_TOOLS.items() if "records_about" in v}
    replies = [call("work_plan", {"tasks": [{"title": DEEPER, "status": "in_progress"}, {"title": WHERE}]}),
               call("records_about", {"request": {"names": ["A"]}}),
               call("work_plan", {"tasks": [{"id": 1, "title": DEEPER, "status": "done", "note": "a release"},
                                            {"id": 2, "title": WHERE, "status": "done", "note": "on A"}]}),
               say("A release."), say("A release."), say("A release.")]
    a, _ran = _run(monkeypatch, replies, True)
    assert "records_about" in _names(a.llm.tools[1]) and "export_excel" not in _names(a.llm.tools[1])
    assert not a._widened


def test_the_router_s_intents_stay_offered(ctx, monkeypatch):
    """(I5) The tools of the router's intents for the question (the ones _specs_for offered) stay in the task's set."""
    from supagent.agent import Agent

    monkeypatch.setattr(Agent, "_route_intents", lambda self: {"charts"})
    a, _ran = _run(monkeypatch, _facts_script(), True)
    facts = set(CORE) | {"work_plan", "compare_groups", "compare_to_usual", "chart_anomalies"}
    assert _names(a.llm.tools[1]) == facts | {"generate_chart", "list_charts"}   # the offered ones of "charts"


def test_a_finding_task_is_a_check():
    """(I5) The findings the system adds ("Explain or rule out: ...") are checks."""
    from supagent.ledger import task_kind

    title = "Explain or rule out: late on desk A"
    assert task_kind(title, by="system") == "check"
    assert task_kind(title) is None                              # the model's own words: by its words, as before
    assert task_kind(FACTS, by="system") == "facts"


def test_a_finding_task_in_progress_gets_the_check_tools(ctx, monkeypatch):
    from supagent import settings
    from supagent.ledger import Ledger

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key == "agent.task_tools" else real(key))
    a, _ran = agent_with(monkeypatch, [])
    a.ledger = Ledger("q")
    t = a.ledger.add("Explain or rule out: late on desk A", by="system", keys=["A"])
    t.status = "in_progress"
    specs = [_spec(n) for n in (*CORE, *OTHERS, "work_plan")]
    assert _names(a._task_specs(specs)) == set(CORE) | {"work_plan", "compare_to_usual", "compare_groups",
                                                        "records_about"}


def test_widen_checks_the_tools_offered_in_that_request(ctx, monkeypatch, caplog):
    """(M2) A message that switches task and calls a tool the request offered (the earlier task's): no widening (the
    set after the switch lacks it, but the model was offered it)."""
    caplog.set_level(logging.INFO, logger="supagent.agent")
    monkeypatch.setattr(logging.getLogger("supagent.agent"), "disabled", False)
    switch = call("work_plan", {"tasks": [{"id": 1, "title": FACTS, "status": "done", "note": "late on A"},
                                          {"id": 2, "title": WHERE, "status": "in_progress"}]})
    switch["tool_calls"].append(call("chart_anomalies", {"request": {"scope": "week"}})["tool_calls"][0])
    replies = [call("work_plan", {"tasks": [{"title": FACTS, "status": "in_progress"}, {"title": WHERE}]}),
               switch,
               call("execute_sql", _sql("two")),
               call("work_plan", {"tasks": [{"id": 2, "title": WHERE, "status": "done", "note": "on A"}]}),
               say("Late on A."), say("Late on A."), say("Late on A.")]
    a, ran = _run(monkeypatch, replies, True)
    assert "chart_anomalies" in [n for n, _ in ran]                 # it ran
    assert "chart_anomalies" in _names(a.llm.tools[1])              # it was offered in that request
    where = set(CORE) | {"work_plan", "compare_groups", "system_links"}
    assert _names(a.llm.tools[2]) == where and not a._widened       # the next task: its own set, not widened
    assert not [r for r in caplog.records if "every tool" in r.getMessage()]
