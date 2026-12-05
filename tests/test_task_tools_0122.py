"""(0.12.2) The tools a task needs as a line of the plan, not a new tool list (agent.task_tools): every request of an
answer is sent the same tools (0.12.1 sent each task its own list: the tools come first in a request, and a local
server's prompt cache was lost at every task switch); while a task of a known kind is in progress, the plan at the
end of the request says which tools to use first. And a nudge never carries a second plan when the view adds one."""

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
DEEPER = "Deeper: the change or record behind the cause (records_about with the parts you blame: changes, releases, " \
    "alerts before the effect began)"
LINE = "For this task, use first: "
PLAN_NOTE = "Your work plan (kept by the system):"


def _spec(name: str) -> dict:
    return {"type": "function", "function": {"name": name, "description": name, "parameters": {"type": "object"}}}


class ToolsLLM(ScriptedLLM):
    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
        self.tools = [*getattr(self, "tools", []), copy.deepcopy(tools)]
        return super().chat(messages, tools=tools, max_tokens=max_tokens, tool_choice=tool_choice)


def _run(monkeypatch, replies, tools_on=True, contexts_on=True, max_steps=None, llm=None):
    from supagent import settings
    from supagent.agent import Agent

    real = settings.get
    on = {"agent.task_tools": tools_on, "agent.task_contexts": contexts_on}
    monkeypatch.setattr(settings, "get", lambda key: on[key] if key in on else real(key))
    a, _ran = agent_with(monkeypatch, [], results=lambda n, args: json.dumps({"success": True, "rows": []}))
    a.llm = (llm or ToolsLLM)(copy.deepcopy(replies))
    a.names = set(CORE) | set(OTHERS)
    if max_steps:
        a.max_steps = max_steps
    monkeypatch.setattr(Agent, "_specs_for", lambda self, q: [_spec(n) for n in (*CORE, *OTHERS)])
    a.ask(QUESTION)
    return a


def _sql(tag: str) -> dict:
    return {"request": {"database_id": 1, "sql": f"SELECT SUM(x) AS {tag} FROM t"}}


def _script(first: str, second: str = WHERE):
    return [call("work_plan", {"tasks": [{"title": first, "status": "in_progress"}, {"title": second}]}),
            call("compare_groups", {"request": {"scope": "week"}}),
            call("execute_sql", _sql("one")),
            call("work_plan", {"tasks": [{"id": 1, "title": first, "status": "done", "note": "late on A"},
                                         {"id": 2, "title": second, "status": "in_progress"}]}),
            call("execute_sql", _sql("two")),
            call("work_plan", {"tasks": [{"id": 2, "title": second, "status": "done", "note": "on A"}]}),
            say("Late on A."), say("Late on A."), say("Late on A.")]


def _lines(a) -> list[str]:
    """The tool line of each request ("" when none)."""
    out = []
    for r in a.llm.seen:
        text = str(r[-1].get("content") or "")
        out.append(text[text.index(LINE):].split("\n")[0] if LINE in text else "")
    return out


def test_tools_identical_in_every_request(ctx, monkeypatch):
    a = _run(monkeypatch, _script(FACTS))
    tools = a.llm.tools
    assert len(tools) >= 5 and all(t == tools[0] for t in tools)          # the same tools, every request
    assert {s["function"]["name"] for s in tools[0]} == set(CORE) | set(OTHERS) | {"work_plan"}
    assert any(_lines(a))                                                 # (the setting is on: the line is said)


def test_the_line_names_the_kind_s_tools(ctx, monkeypatch):
    a = _run(monkeypatch, _script(DEEPER))
    lines = _lines(a)
    assert lines[1] == (LINE + "compare_logs, records_about, search_notes, system_links "
                        "(every other tool stays available).")            # the "Deeper" task: its kind's tools
    assert lines[4] == LINE + "compare_groups, system_links (every other tool stays available)."   # "Where"
    assert not lines[0]                                                   # no task in progress yet
    assert a._task_tools_line() == ""                                     # every task done: none
    text = str(a.llm.seen[1][-1]["content"])
    assert text.index(LINE) > text.index("Your work plan now")            # after the plan, in the same message


def test_the_line_keeps_the_router_s_intents(ctx, monkeypatch):
    """The tools of the router's intents for the question (0.12.1's source) join the kind's, if offered."""
    from supagent.agent import Agent

    monkeypatch.setattr(Agent, "_route_intents", lambda self: {"charts"})
    a = _run(monkeypatch, _script(FACTS))
    assert _lines(a)[1] == (LINE + "chart_anomalies, compare_groups, compare_to_usual, generate_chart, list_charts "
                            "(every other tool stays available).")


def test_no_kind_no_line(ctx, monkeypatch):
    from supagent.ledger import task_kind

    title = "Revenue of the week"
    assert task_kind(title) is None
    a = _run(monkeypatch, _script(title, "Orders of the week"))
    assert a.llm.seen and not any(_lines(a))
    assert all(t == a.llm.tools[0] for t in a.llm.tools)


def test_off_no_line(ctx, monkeypatch):
    off = _run(monkeypatch, _script(FACTS), tools_on=False)
    assert off.llm.seen and not any(_lines(off)) and off._task_tools_line() == ""
    monkeypatch.undo()
    on = _run(monkeypatch, _script(FACTS))
    assert on.llm.tools == off.llm.tools                                  # the tools: the same either way
    monkeypatch.undo()
    none = _run(monkeypatch, _script(FACTS), tools_on=False, contexts_on=False)
    assert none.llm.tools == off.llm.tools and not any(_lines(none))


# ---------------------------------------------------------------- (0.12.2) Task 1 review: one plan per request

def _out_of_steps_script():
    return [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                         {"title": "Orders of the week"}]}),
            call("execute_sql", _sql("one")),
            call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                          "note": "revenue found"},
                                         {"id": 2, "title": "Orders of the week", "status": "in_progress"}]}),
            *[call("execute_sql", _sql(f"more{k}")) for k in range(10)],
            say("Revenue: 3. Orders: 3.")]


def test_nudge_carries_one_plan(ctx, monkeypatch):
    """A nudge (the last calls, out of steps) sent while the view adds the plan of now carries no plan of its own: the
    model never reads two plans back to back. Off: the nudge carries it, as in 0.12.1."""
    from supagent.agent import LAST_CALLS, OUT_OF_STEPS

    a = _run(monkeypatch, _out_of_steps_script(), tools_on=False, max_steps=6)
    seen, at = a.llm.seen, a._asked_at
    nudged = [r for r in seen if any(LAST_CALLS.split("}", 1)[1][:30] in str(m.get("content") or "") or
                                     OUT_OF_STEPS[:40] in str(m.get("content") or "") for m in r[at:])]
    assert len(nudged) >= 2                                               # the last calls, then out of steps
    for r in nudged:
        text = "".join(str(m.get("content") or "") for m in r[at:])
        assert "Your work plan now" in text and PLAN_NOTE not in text
    monkeypatch.undo()
    off = _run(monkeypatch, _out_of_steps_script(), tools_on=False, contexts_on=False, max_steps=6)
    assert any(PLAN_NOTE in str(m.get("content") or "") and LAST_CALLS.split("}", 1)[1][:30] in str(m.get("content") or "")
               for r in off.llm.seen for m in r)                         # off: unchanged, the nudge has its plan


# ---------------------------------------------------------------- (0.12.2) final review: the closing calls

class ReasoningLLM(ToolsLLM):
    def reasons(self):
        return True


def _deeper_out_of_steps_script():
    return [call("work_plan", {"tasks": [{"title": DEEPER, "status": "in_progress"}, {"title": WHERE}]}),
            *[call("execute_sql", _sql(f"more{k}")) for k in range(10)],
            say("Late on A."), say("Late on A."), say("Late on A.")]


def test_no_tools_line_where_no_tool_is_called(ctx, monkeypatch):
    """The tools line is never sent where the model is told to stop calling tools: from the last calls on (LAST_CALLS)
    and in the closing calls through _plain (out of steps, WRITE_FOUND, WRITE_NOW), which offer no tool to call."""
    from supagent.agent import LAST_CALLS, OUT_OF_STEPS, WRITE_FOUND, WRITE_NOW

    a = _run(monkeypatch, _deeper_out_of_steps_script(), max_steps=5)
    seen, lines = a.llm.seen, _lines(a)
    assert any(lines)                                                     # said while tools may be called
    said = next(k for k, r in enumerate(seen) if LAST_CALLS.split("}", 1)[1][:30] in str(r[-1].get("content") or ""))
    assert OUT_OF_STEPS.strip()[:40] in str(seen[-1][-1]["content"])      # the closing call was reached
    assert "Your work plan now" in str(seen[-1][-1]["content"])           # the plan stays
    assert not any(lines[said:])                                          # the last calls, the closing call: none
    for run, text in ((lambda m: a._found_now(m), WRITE_FOUND), (lambda m: a._write_now(m, "The answer next."),
                                                                  WRITE_NOW)):
        a._task_start, a.ledger.tasks[0].status = a._asked_at, "in_progress"   # the "Deeper" task in progress
        assert a._task_tools_line()
        a.llm.replies = [say("Late on A.")] * 3
        run(copy.deepcopy(seen[-1][:a._asked_at] + [say("Let me look.")]))
        last = str(a.llm.seen[-1][-1]["content"])
        assert last.startswith(text) and "Your work plan now" in last and LINE not in last, text


def test_closing_call_keeps_the_tools(ctx, monkeypatch):
    """A model that reasons keeps its tools declared in the closing call (tool_choice "none"): with the settings on,
    the very list of the loop (work_plan included), so the request's start stays the cached one. Off: as in 0.12.1."""
    from supagent.agent import OUT_OF_STEPS

    a = _run(monkeypatch, _deeper_out_of_steps_script(), max_steps=5, llm=ReasoningLLM)
    assert OUT_OF_STEPS.strip()[:40] in str(a.llm.seen[-1][-1]["content"]) and a.llm.choices[-1] == "none"
    assert len(a.llm.tools) >= 5 and all(t == a.llm.tools[0] for t in a.llm.tools)
    assert "work_plan" in {s["function"]["name"] for s in a.llm.tools[-1]}
    monkeypatch.undo()
    off = _run(monkeypatch, _deeper_out_of_steps_script(), tools_on=False, contexts_on=False, max_steps=5,
               llm=ReasoningLLM)
    assert off.llm.choices[-1] == "none"
    assert off.llm.tools[-1] == [_spec(n) for n in (*CORE, *OTHERS)]     # off: the list of 0.12.1, no work_plan
