"""(0.12.2) The work plan at the end of the request (agent.task_contexts): the question and everything before it are
sent byte-identical in every request of an answer (0.12.1 wrote the plan into a copy of the question at every plan
update: a local server's prompt cache was lost from the question on), and within one task each request minus its
trailing plan is a prefix of the next. The plan is the last message, or the end of a trailing user message (a nudge):
never two user messages in a row."""

from __future__ import annotations

import copy

from test_agent_loop import agent_with, call, last_calls, say
from test_task_contexts_0121 import (QUESTION, _answer_turn, _back, _no_two_users, _out_of_steps_script, _paired,
                                     _results, _run, _seeded, _sql, _two_calls, _two_tasks)

PLAN_NOW = ("Your work plan now, kept by the system (it replaces any plan written earlier; each finished task with "
            "what it found):\n")


def _scripts():
    return ((_two_tasks, None), (_back, None), (_answer_turn, 3), (_two_calls, None),
            (_out_of_steps_script, 5))


def _views(seen: list[list[dict]]) -> list[list[dict]]:
    return [r for r in seen if PLAN_NOW in str(r[-1].get("content") or "")]


def _without_plan(request: list[dict]) -> list[dict]:
    """The request minus its trailing plan: the plan's own message dropped, or a nudge's text as it was."""
    last = request[-1]
    text = str(last.get("content") or "")
    if text.startswith(PLAN_NOW):
        return request[:-1]
    if PLAN_NOW in text:
        return request[:-1] + [{**last, "content": text.split("\n\n" + PLAN_NOW, 1)[0]}]
    return request


def test_the_question_keeps_its_first_plan(ctx, monkeypatch):
    """A seeded plan written with the question by ask(): the question message of every request is the conversation's
    own (that first plan in it, never replaced); the plan of now comes last and says it replaces it."""
    from supagent.agent import Agent

    _seeded(monkeypatch)
    monkeypatch.setattr(Agent, "_investigating", lambda self, q: False)
    replies = [call("work_plan", {"tasks": [{"id": 1, "status": "in_progress"}]}),
               call("execute_sql", _sql("one")),
               call("work_plan", {"tasks": [{"id": 1, "status": "done", "note": "late on A"},
                                            {"id": 2, "status": "in_progress"}]}),
               call("execute_sql", _sql("two")),
               say("Late on A."), say("Late on A."), say("Late on A.")]
    a = _run(monkeypatch, replies, True, max_steps=4)
    seen, at = a.llm.seen, a._asked_at
    question = seen[0][at - 1]
    assert question["role"] == "user" and a._plan_written in question["content"]
    assert all(r[at - 1] == question for r in seen)                        # byte-identical, every request
    viewed = _views(seen)
    assert viewed and all(PLAN_NOW not in r[at - 1]["content"] for r in seen)
    assert all("".join(str(m.get("content") or "") for m in r).count(PLAN_NOW) == 1 for r in viewed)
    assert "-> late on A" in viewed[-1][-1]["content"]


def test_requests_extend_each_other_within_a_task(ctx, monkeypatch):
    """Inside one task (the same view start), request k minus its trailing plan is a prefix of request k+1."""
    for script, steps in _scripts():
        a = _run(monkeypatch, script(), True, max_steps=steps)
        seen, at = a.llm.seen, a._asked_at
        assert all(r[:at] == seen[0][:at] for r in seen), script          # the question prefix, every request
        pairs = 0
        for r, nxt in zip(seen, seen[1:]):
            if r in _views(seen) and nxt in _views(seen) and r[at] == nxt[at]:     # the same task in progress
                head = _without_plan(r)
                assert nxt[:len(head)] == head, script
                pairs += 1
        assert pairs, script
        monkeypatch.undo()


def test_a_task_switch_keeps_the_question_prefix(ctx, monkeypatch):
    """A task switch: messages[:asked_at] identical in every request; the view goes on from the switching message."""
    a = _run(monkeypatch, _two_tasks(), True)
    seen, at = a.llm.seen, a._asked_at
    assert all(r[:at] == seen[0][:at] for r in seen)
    switch = seen[3]                                                       # the call after task 2 began
    first = switch[at]["tool_calls"][0]
    assert first["function"]["name"] == "work_plan" and '"Orders of the week", "status": "in_progress"' in \
        first["function"]["arguments"]
    assert switch[-1]["role"] == "user" and switch[-1]["content"].startswith(PLAN_NOW)
    assert "[x] 1. Revenue of the week -> revenue found" in switch[-1]["content"]


def test_plan_joins_a_trailing_nudge(ctx, monkeypatch):
    """A request whose last message is a user nudge (the last calls said): the plan goes at the end of a copy of
    that nudge, never as a second user message; the conversation's own nudge is unchanged."""
    a = _run(monkeypatch, _answer_turn(), True, max_steps=3)
    joined = [r for r in a.llm.seen if last_calls(r[-1])]
    assert joined
    for r in joined:
        assert PLAN_NOW in r[-1]["content"] and not r[-1]["content"].startswith(PLAN_NOW) and _no_two_users(r)
    # directly: the copy carries the plan, the message itself is untouched
    msgs = [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "q"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "function": {"name": "work_plan",
                                                                                          "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "c1", "content": "ok"}, {"role": "user", "content": "NUDGE"}]
    kept = copy.deepcopy(msgs)
    a._task_start = 2
    view = a._task_view(msgs, 2)
    assert msgs == kept and view[:-1] == msgs[:-1] and len(view) == len(msgs)
    assert view[-1] == {"role": "user", "content": "NUDGE\n\n" + PLAN_NOW + a.ledger.render_for_view()}


def test_plan_is_the_last_message(ctx, monkeypatch):
    """Every view: the plan of now once, in the last message only (its own, after a tool result or an answer)."""
    for script, steps in _scripts():
        a = _run(monkeypatch, script(), True, max_steps=steps)
        seen = a.llm.seen
        assert _views(seen), script
        for r in _views(seen):
            assert r[-1]["role"] == "user", script
            assert [k for k, m in enumerate(r) if PLAN_NOW in str(m.get("content") or "")] == [len(r) - 1], script
            text = r[-1]["content"]                                        # its own message, or a nudge's end
            assert text.startswith(PLAN_NOW) or "\n\n" + PLAN_NOW in text, script
        if seen[-1] in _views(seen):                                       # the last one: the plan of the end
            assert seen[-1][-1]["content"].endswith(PLAN_NOW + a.ledger.render_for_view()), script
        monkeypatch.undo()


def test_plan_now_text():
    from supagent import agent

    assert agent.PLAN_NOW == PLAN_NOW


def test_no_two_user_messages_in_a_row(ctx, monkeypatch):
    no_task = [call("execute_sql", _sql("one")), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    for script, steps in (*_scripts(), (lambda: no_task, None)):
        a = _run(monkeypatch, script(), True, max_steps=steps)
        assert all(_no_two_users(r) for r in a.llm.seen), script
        monkeypatch.undo()


def test_pairing_kept(ctx, monkeypatch):
    for script, steps in _scripts():
        a = _run(monkeypatch, script(), True, max_steps=steps)
        assert all(_paired(r) for r in a.llm.seen), script
        monkeypatch.undo()


def test_closing_calls_keep_the_prefix(ctx, monkeypatch):
    """_out_of_steps, _found_now and _write_now (through _plain): the question prefix and the task's messages as
    they are, their request (a user message) carrying the plan at its end."""
    from supagent import settings
    from supagent.agent import OUT_OF_STEPS, WRITE_FOUND, WRITE_NOW

    a = _run(monkeypatch, _out_of_steps_script(), True, max_steps=5)
    seen, at = a.llm.seen, a._asked_at
    last = seen[-1]
    assert OUT_OF_STEPS.strip()[:40] in last[-1]["content"] and PLAN_NOW in last[-1]["content"]
    assert last[:at] == seen[0][:at] and _no_two_users(last) and _paired(last)
    monkeypatch.undo()

    b, _ran = agent_with(monkeypatch, [], results=_results)
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key == "agent.task_contexts" else real(key))
    b.llm.replies = copy.deepcopy(_two_tasks())
    b.ask(QUESTION)
    base = b.llm.seen[-1]
    start = b._asked_at
    convo = base[:start] + [say("Let me look.")]                           # a task in progress from that message
    b._task_start = start
    for run, text in ((lambda m: b._found_now(m), WRITE_FOUND), (lambda m: b._write_now(m, "The answer next."),
                                                                  WRITE_NOW)):
        msgs = copy.deepcopy(convo)
        b.llm.replies = [say("Revenue: 3.")] * 3
        run(msgs)
        sent = b.llm.seen[-1]
        assert sent[:start] == convo[:start] and sent[:-1] == msgs[:len(sent) - 1], text
        assert msgs[len(sent) - 1] == {"role": "user", "content": text}                 # the conversation's own
        assert sent[-1]["content"] == text + "\n\n" + PLAN_NOW + b.ledger.render_for_view()
        assert _no_two_users(sent)


def test_off_is_unchanged(ctx, monkeypatch):
    """Off, no ledger, or no task in progress: the very same list (and off, every request as without the setting)."""
    replies = _two_tasks()
    absent = _run(monkeypatch, replies, None).llm.seen
    monkeypatch.undo()
    a = _run(monkeypatch, replies, False)
    assert a.llm.seen == absent and not _views(a.llm.seen)
    msgs = [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "q"},
            {"role": "assistant", "content": "a"}]
    a._task_start = 2
    assert a.ledger.tasks and a._task_view(msgs, 2) is msgs                # off
    monkeypatch.undo()
    on = _run(monkeypatch, replies, True)
    on._task_start = None
    assert on._task_view(msgs, 2) is msgs                                  # no task in progress
    on._task_start, on.ledger = 2, None
    assert on._task_view(msgs, 2) is msgs                                  # no ledger
