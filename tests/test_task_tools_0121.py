"""(0.12.1) The tools a task needs (agent.task_tools): while a work-plan task of a known kind is in progress, the LLM
is offered the core tools, work_plan and that kind's tools, not every tool (an investigation was offered 25 tools at
every call). A tool the set lacks still runs, and that task gets every tool from then on. Off: the tools of 0.12.0.
(0.12.2) No list per task any more (every tool offered, the task's said in the plan: test_task_tools_0122); the
filtering and widening tests are gone, the kinds and their tools stay."""

from __future__ import annotations

import copy
import json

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
    assert on.llm.tools == off.llm.tools                               # (0.12.2) on: the same tools too (a line)


# ---------------------------------------------------------------- (0.12.1) final review fixes

DEEPER = "Deeper: the change or record behind the cause (records_about with the parts you blame: changes, releases, " \
    "alerts before the effect began)"


def test_records_about_while_deeper_is_in_progress():
    """(I5) The seeded step "Deeper" names records_about: it is one of that kind's tools (and of the "why" and "check"
    kinds). (0.12.2) Said in the plan's line, every tool offered: test_task_tools_0122."""
    from supagent.ledger import TASK_TOOLS, task_kind

    assert {"changed", "why", "check"} == {k for k, v in TASK_TOOLS.items() if "records_about" in v}
    assert task_kind(DEEPER, by="system") == "changed"


def test_a_finding_task_is_a_check():
    """(I5) The findings the system adds ("Explain or rule out: ...") are checks."""
    from supagent.ledger import task_kind

    title = "Explain or rule out: late on desk A"
    assert task_kind(title, by="system") == "check"
    assert task_kind(title) is None                              # the model's own words: by its words, as before
    assert task_kind(FACTS, by="system") == "facts"


def test_a_finding_task_in_progress_gets_the_check_tools(ctx, monkeypatch):
    """(0.12.2) Said in the plan's line (every tool offered)."""
    from supagent import settings
    from supagent.ledger import Ledger

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key == "agent.task_tools" else real(key))
    a, _ran = agent_with(monkeypatch, [])
    a.ledger = Ledger("q")
    t = a.ledger.add("Explain or rule out: late on desk A", by="system", keys=["A"])
    t.status = "in_progress"
    a._specs = [_spec(n) for n in (*CORE, *OTHERS)]
    assert a._task_tools_line() == ("For this task, use first: compare_groups, compare_to_usual, records_about "
                                    "(every other tool stays available).")


