"""(0.12.1) A small context per task (agent.task_contexts): each LLM call of a big request carries the question, the
work plan with one line per finished task, and only the messages of the task in progress. Off: every request is the
one of 0.12.0, byte for byte."""

from __future__ import annotations

import copy
import json

from test_agent_loop import agent_with, call, last_calls, say

QUESTION = "Give me the revenue, the orders, the refunds and the returns of the week, and the share of each country."
PLAN_HEAD = ("Your work plan now, kept by the system (it replaces any plan written earlier; each finished task with "
             "what it found):\n")          # (0.12.2) the plan of now, at the end of the request


def _sql(tag: str) -> dict:
    return {"request": {"database_id": 1, "sql": f"SELECT SUM(x) AS {tag} FROM t"}}


def _results(name, args):
    """A result that names its query, padded well past a digest: the raw text is told from the plan's digest line."""
    tag = str(((args or {}).get("request") or {}).get("sql", "")).split(" AS ")[-1].split()[0]
    return json.dumps({"success": True, "rows": [{"v": 3, "pad": f"RAW-{tag}-" + "z" * 400}], "row_count": 1})


def _run(monkeypatch, replies, on, max_steps=None):
    from supagent import settings

    real = settings.get
    if on is not None:
        monkeypatch.setattr(settings, "get", lambda key: on if key == "agent.task_contexts" else real(key))
    a, _ran = agent_with(monkeypatch, copy.deepcopy(replies), results=_results)
    if max_steps:
        a.max_steps = max_steps
    a.ask(QUESTION)
    return a


def _paired(request: list[dict]) -> bool:
    """Every tool message follows (over tool messages only) the assistant message that holds its call."""
    for i, m in enumerate(request):
        if m["role"] != "tool":
            continue
        j = i - 1
        while j >= 0 and request[j]["role"] == "tool":
            j -= 1
        if j < 0 or request[j]["role"] != "assistant" or m["tool_call_id"] not in \
                [c.get("id") for c in request[j].get("tool_calls") or []]:
            return False
    return True


def _text(request: list[dict]) -> str:
    return "\n".join(str(m.get("content") or "") for m in request)


def _plan_msgs(request: list[dict]) -> list[str]:
    """The plan of now: (0.12.2) the last message, or the end of a trailing user message (not in the question: the
    question is sent as it is, for the server's prompt cache); none elsewhere."""
    assert all(PLAN_HEAD not in str(m.get("content") or "") for m in request[:-1])
    return [str(m["content"]).split(PLAN_HEAD, 1)[1] for m in request[-1:]
            if m["role"] == "user" and PLAN_HEAD in str(m["content"])]


def _no_two_users(request: list[dict]) -> bool:
    return all(not (x["role"] == y["role"] == "user") for x, y in zip(request, request[1:]))


def _two_tasks():
    return [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                         {"title": "Orders of the week"}]}),
            call("execute_sql", _sql("one")),
            call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                          "note": "revenue found"},
                                         {"id": 2, "title": "Orders of the week", "status": "in_progress"}]}),
            call("execute_sql", _sql("two")),
            call("work_plan", {"tasks": [{"id": 2, "title": "Orders of the week", "status": "done",
                                          "note": "orders found"}]}),
            say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]


def test_off_is_byte_identical(ctx, monkeypatch):
    from supagent import settings

    assert settings.BY_KEY["agent.task_contexts"].default is False
    replies = _two_tasks()                                             # one script: the same call ids each run
    absent = _run(monkeypatch, replies, None).llm.seen
    monkeypatch.undo()
    off = _run(monkeypatch, replies, False).llm.seen
    monkeypatch.undo()
    on = _run(monkeypatch, replies, True).llm.seen
    assert len(absent) == len(off) and all(x == y for x, y in zip(absent, off))
    assert any(x != y for x, y in zip(absent, on))                     # the test can tell: on, the requests differ
    monkeypatch.undo()
    a = _run(monkeypatch, replies, False)
    msgs = [{"role": "system", "content": "SYSTEM"}, {"role": "user", "content": "q"}, {"role": "assistant",
                                                                                     "content": "a"}]
    a._task_start = 2
    assert a.ledger.tasks and a._task_view(msgs, 2) is msgs              # off: the very same list


def test_a_new_task_drops_the_earlier_results(ctx, monkeypatch):
    a = _run(monkeypatch, _two_tasks(), True)
    seen = a.llm.seen
    raw_one = [m["content"] for r in seen for m in r if m["role"] == "tool" and "RAW-one-" in m["content"]][0]
    after = seen[3:]                                                   # from the call after task 2 began
    assert after and all(raw_one not in _text(r) for r in after)
    assert all("[x] 1. Revenue of the week -> revenue found" in _plan_msgs(r)[0] for r in after)
    assert any(raw_one in _text(r) for r in seen[:3])             # task 1's own calls saw it
    question = seen[0][1]["content"]
    assert all(r[0] == seen[0][0] and r[1] == seen[0][1] for r in seen)   # the question, always, as it is (0.12.2)
    assert PLAN_HEAD not in question and all(PLAN_HEAD in r[-1]["content"] for r in after)  # the plan last
    assert all(_paired(r) for r in seen)


def test_no_task_in_progress_is_the_full_conversation(ctx, monkeypatch):
    replies = [call("execute_sql", _sql("one")), call("execute_sql", _sql("two")),
               say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    on = _run(monkeypatch, replies, True)
    assert on._task_start is None
    monkeypatch.undo()
    off = _run(monkeypatch, replies, False)
    assert on.llm.seen == off.llm.seen and not any(_plan_msgs(r) for r in on.llm.seen)


def _back():
    return _two_tasks()[:4] + [
        call("work_plan", {"tasks": [{"id": 2, "title": "Orders of the week", "status": "done", "note": "orders found"},
                                     {"id": 1, "title": "Revenue of the week", "status": "in_progress"}]}),
        call("execute_sql", _sql("three")),
        call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                      "note": "revenue found again"}]}),
        say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]


def test_back_to_an_earlier_task(ctx, monkeypatch):
    a = _run(monkeypatch, _back(), True)
    seen = a.llm.seen
    back = seen[5]                                                     # the call after task 1 was taken up again
    assert back[1]["role"] == "user" and "[x] 2. Orders of the week -> orders found" in _plan_msgs(back)[0]
    assert back[2]["tool_calls"][0]["function"]["name"] == "work_plan" and \
        '"Revenue of the week", "status": "in_progress"' in back[2]["tool_calls"][0]["function"]["arguments"]
    raw_two = [m["content"] for r in seen for m in r if m["role"] == "tool" and "RAW-two-" in m["content"]][0]
    assert raw_two not in _text(back) and all(_paired(r) for r in seen)


def _answer_turn():
    return [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                            {"title": "Orders of the week"}]}),
               call("execute_sql", _sql("one")),
               call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                             "note": "revenue found"},
                                            {"id": 2, "title": "Orders of the week", "status": "in_progress"}]}),
               call("execute_sql", _sql("two")),
               call("work_plan", {"tasks": [{"id": 2, "title": "Orders of the week", "status": "done",
                                             "note": "orders found"},
                                            {"id": 1, "title": "Revenue of the week", "status": "in_progress"}]}),
               say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]


def test_the_answer_turn_has_every_task(ctx, monkeypatch):
    a = _run(monkeypatch, _answer_turn(), True, max_steps=3)   # LAST_CALLS before the last switch
    seen = a.llm.seen
    said = [k for k, r in enumerate(seen) if any(last_calls(m) for m in r)]
    assert said                                                        # the last calls were said
    last = seen[-1]
    assert any(last_calls(m) for m in last)                            # and stay in view to the end
    plan = _plan_msgs(last)[0]
    assert "-> revenue found" in plan and "-> orders found" in plan
    assert "result: execute_sql: 1 row(s): v=3" in plan                 # each task's results digest
    assert all(_paired(r) for r in seen)


def _two_calls():
    two = call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done", "note": "found"},
                                       {"id": 2, "title": "Orders of the week", "status": "in_progress"}]})
    two["tool_calls"].append(call("execute_sql", _sql("two"))["tool_calls"][0])
    replies = [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                            {"title": "Orders of the week"}]}),
               call("execute_sql", _sql("one")), two,
               call("work_plan", {"tasks": [{"id": 2, "title": "Orders of the week", "status": "done",
                                             "note": "orders found"}]}),
               say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    return replies


def test_pairing_kept(ctx, monkeypatch):
    """Two calls in the message that switches task: the view starts at that message, its results follow it."""
    a = _run(monkeypatch, _two_calls(), True)
    seen = a.llm.seen
    assert any(_plan_msgs(r) for r in seen)
    assert all(_paired(r) for r in seen)
    view = seen[3]
    assert [m["role"] for m in view[1:5]] == ["user", "assistant", "tool", "tool"] and _plan_msgs(view)


def test_no_two_user_messages_in_a_row(ctx, monkeypatch):
    """The plan never a second user message (0.12.2: at the end, joined to a trailing nudge): no request of any
    scenario has two user messages in a row (chat templates that want the roles to alternate refuse that)."""
    no_task = [call("execute_sql", _sql("one")), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    for script, steps in ((_two_tasks, None), (_back, None), (_answer_turn, 3), (_two_calls, None),
                          (lambda: no_task, None)):
        a = _run(monkeypatch, script(), True, max_steps=steps)
        assert all(_no_two_users(r) for r in a.llm.seen), script
        assert all(_text(r).count(PLAN_HEAD) <= 1 for r in a.llm.seen)    # one plan per request
        monkeypatch.undo()


# ---------------------------------------------------------------- (0.12.1) final review fixes

FINDING_TITLES = ("late on desk A", "late on desk B", "slow on pool P", "waits on input I")


def _nine_tasks():
    """A seeded investigation of 9 tasks: its 5 steps and 4 findings (by the system, as seed_findings makes them)."""
    from supagent.ledger import Ledger

    led = Ledger(QUESTION)
    led.seed_investigation()
    for title in FINDING_TITLES:
        led.add(f"Explain or rule out: {title}", by="system", keys=[title.split()[-1]])
    assert len(led.tasks) == 9
    return led


def _seeded(monkeypatch):
    from supagent.agent import Agent

    monkeypatch.setattr(Agent, "_new_ledger", lambda self, q, h, b: _nine_tasks())


def test_render_for_view_keeps_every_note_whole():
    """(I1) The view's plan of a real investigation (9 tasks, every note at its longest, 4 long digests each): every
    task's line and note whole, the digests of the task in progress and of the latest finished tasks kept, the oldest
    finished ones' dropped first, within the budget."""
    from supagent.ledger import NOTE_CHARS

    led = _nine_tasks()
    for t in led.tasks:
        led.plan([{"id": t.id, "title": t.title, "status": "in_progress"}])
        for k in range(4):
            led.attach("execute_sql", f"T{t.id}-D{k} " + "x" * 400)
        if t.id < 9:
            led.plan([{"id": t.id, "title": t.title, "status": "done", "note": f"N{t.id} " + "n" * NOTE_CHARS}])
    text = led.render_for_view()
    assert len(text) <= 6000
    whole = {t.line(False) for t in led.tasks} | {f"      result: {r}" for t in led.tasks for r in t.results}
    assert all(line in whole for line in text.split("\n"))                  # no line cut
    assert all(t.line(False) in text.split("\n") for t in led.tasks)        # every task's line and note
    assert all(f"T9-D{k} " in text for k in range(4))                       # the task in progress: every digest
    assert "T8-D3 " in text                                                 # the latest finished: its newest
    assert "T1-D" not in text                                               # the oldest finished: dropped first
    kept = [t.id for t in led.tasks if f"T{t.id}-D" in text]
    assert kept == sorted(kept) and kept[-1] == 9 and kept == list(range(kept[0], 10))   # newest finished first
    assert "T8-D" not in led.render() and len(led.render()) <= 2500         # render itself unchanged (it cuts)
    small = led.render_for_view(max_chars=10)                               # a budget below the lines: lines whole
    assert small.split("\n") == [t.line(False) for t in led.tasks]


def test_render_for_view_by_finish_order():
    """(I1) "the latest finished" is by when it finished, not by its number: task 1 done again last keeps its digest."""
    from supagent.ledger import Ledger

    led = Ledger("q")
    for title in ("one", "two", "three"):
        led.add(title)
    for i in (2, 3, 1):
        led.plan([{"id": i, "status": "in_progress"}])
        led.attach("execute_sql", f"T{i}-D " + "x" * 400)
        led.plan([{"id": i, "status": "done", "note": f"N{i}"}])
    budget = len("\n".join(t.line(False) for t in led.tasks)) + 300           # room for one digest
    text = led.render_for_view(max_chars=budget)
    assert "T1-D" in text and "T2-D" not in text and "T3-D" not in text


def test_one_plan_of_now_per_request(ctx, monkeypatch):
    """(M1) A seeded plan: ask() wrote it with the question; (0.12.2) the question keeps it as it was (the server's
    prompt cache) and the plan of now comes once, at the end of the request, saying it replaces that one."""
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
    stale = "Your work plan so far (kept by the system):"
    seen = a.llm.seen
    assert stale in seen[0][1]["content"] and PLAN_HEAD not in seen[0][1]["content"]   # before any view
    viewed = [r for r in seen if _plan_msgs(r)]
    assert viewed
    for r in viewed:
        assert r[1] == seen[0][1] and PLAN_HEAD not in r[1]["content"]     # the question as it was
        assert _text(r).count(PLAN_HEAD) == 1 and stale not in _plan_msgs(r)[0]   # one plan of now
        assert _paired(r)
    assert "-> late on A" in _plan_msgs(viewed[-1])[0]



def _out_of_steps_script():
    return [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                         {"title": "Orders of the week"}]}),
            call("execute_sql", _sql("one")),
            call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                          "note": "revenue found"},
                                         {"id": 2, "title": "Orders of the week", "status": "in_progress"}]}),
            call("execute_sql", _sql("two")), call("execute_sql", _sql("three")), call("execute_sql", _sql("four")),
            *[call("execute_sql", _sql(f"more{k}")) for k in range(8)],
            say("Revenue: 3. Orders: 3.")]


def test_out_of_steps_sends_the_view(ctx, monkeypatch):
    """(I2) The summary when the calls ran out (_out_of_steps, through _plain) is given the task's view, not the whole
    conversation: no earlier task's raw result in it."""
    from supagent.agent import OUT_OF_STEPS

    a = _run(monkeypatch, _out_of_steps_script(), True, max_steps=5)
    last = a.llm.seen[-1]
    raw_one = [m["content"] for r in a.llm.seen for m in r if m["role"] == "tool" and "RAW-one-" in m["content"]][0]
    assert OUT_OF_STEPS.strip()[:40] in _text(last)                     # the summary's request
    assert raw_one not in _text(last) and _plan_msgs(last)             # the view: task 1 by its plan only
    assert "-> revenue found" in _plan_msgs(last)[0]
    assert _paired(last) and _no_two_users(last)
    monkeypatch.undo()
    off = _run(monkeypatch, _out_of_steps_script(), False, max_steps=5)
    assert raw_one in _text(off.llm.seen[-1])                          # off: the conversation, as before


def test_a_repeat_outside_the_view_gets_its_result_again(ctx, monkeypatch):
    """(I3) The same call made in an earlier task, whose result the view no longer shows: its result is given again
    (not run again, not "the result is above", not counted as a repeat); inside the view: the repeat note, as before."""
    from supagent.agent import REPEAT_NOTE

    replies = [call("work_plan", {"tasks": [{"title": "Revenue of the week", "status": "in_progress"},
                                            {"title": "Orders of the week"}]}),
               call("execute_sql", _sql("one")),
               call("work_plan", {"tasks": [{"id": 1, "title": "Revenue of the week", "status": "done",
                                             "note": "revenue found"},
                                            {"id": 2, "title": "Orders of the week", "status": "in_progress"}]}),
               call("execute_sql", _sql("one")),                       # task 1's call again: outside the view
               call("execute_sql", _sql("one")),                       # and again: now inside it
               call("work_plan", {"tasks": [{"id": 2, "title": "Orders of the week", "status": "done",
                                            "note": "orders found"}]}),
               say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3."), say("Revenue: 3. Orders: 3.")]
    a, ran = agent_with(monkeypatch, [], results=_results)
    from supagent import settings

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key == "agent.task_contexts" else real(key))
    a.llm.replies = copy.deepcopy(replies)
    a.ask(QUESTION)
    seen = a.llm.seen
    assert len([n for n, _ in ran]) == 1                                 # run once
    first = [m["content"] for m in seen[2] if m["role"] == "tool"][-1]
    again = [m["content"] for m in seen[4] if m["role"] == "tool"][-1]
    assert "RAW-one-" in first and again == first                        # its result again, whole
    assert all(_paired(r) for r in seen)
    third = [m["content"] for m in seen[5] if m["role"] == "tool"][-1]
    assert third == REPEAT_NOTE and not a._repeat_stopped               # inside the view: the note, as before
    assert any("execute_sql" in r for r in a.ledger.tasks[1].results)  # the task in progress got it
    monkeypatch.undo()
    b, ran_b = agent_with(monkeypatch, copy.deepcopy(replies), results=_results)
    b.ask(QUESTION)                                                      # off: the repeat note, as before
    assert [m["content"] for m in b.llm.seen[4] if m["role"] == "tool"][-1] == REPEAT_NOTE and len(ran_b) == 1


E2E_TOOLS = ("compare_groups", "system_links", "compare_logs", "compare_to_usual", "records_about",
             "execute_sql", "execute_sql", "execute_sql", "execute_sql")       # one per task, by its kind


def test_end_to_end_seeded_investigation_both_settings(ctx, monkeypatch):
    """(0.12.1) A seeded investigation of 9 tasks, agent.task_contexts and agent.task_tools on, to the end of its
    calls (_out_of_steps): every request paired, never two user messages in a row, no request with an earlier task's
    raw result, records_about offered while "Deeper" is in progress ((0.12.2) named in the plan's line), and the last request with every task's note."""
    from test_task_tools_0121 import CORE, OTHERS, ToolsLLM, _names, _spec

    from supagent import settings
    from supagent.agent import OUT_OF_STEPS, Agent

    _seeded(monkeypatch)
    monkeypatch.setattr(Agent, "_investigating", lambda self, q: False)
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: True if key in ("agent.task_contexts", "agent.task_tools")
                        else real(key))

    def results(name, args):
        return json.dumps({"success": True, "rows": [{"v": 3, "pad": f"RAW-{args['request']['tag']}-" + "z" * 400}],
                           "row_count": 1})

    def step(prev, nxt, tool, tag):
        tasks = ([{"id": prev, "status": "done", "note": f"N{prev} found"}] if prev else []) + \
            ([{"id": nxt, "status": "in_progress"}] if nxt else [])
        m = call("work_plan", {"tasks": tasks})
        m["tool_calls"].append(call(tool, {"request": {"tag": tag, "sql": f"SELECT 1 AS {tag}"}})["tool_calls"][0])
        return m

    replies = [step(t - 1, t, E2E_TOOLS[t - 1], f"t{t}-0") for t in range(1, 10)]
    replies += [call("execute_sql", {"request": {"tag": f"t9-{k}", "sql": f"SELECT {k}"}}) for k in (1, 2)]
    replies += [step(9, None, "execute_sql", "t9-3")]
    replies += [say("Late on A: a release.")] * 3
    a, ran = agent_with(monkeypatch, [], results=results)
    a.llm = ToolsLLM(copy.deepcopy(replies))
    a.names = set(CORE) | set(OTHERS)
    a.max_steps = 8                                                    # 12 calls for a question of many parts
    monkeypatch.setattr(Agent, "_specs_for", lambda self, q: [_spec(n) for n in (*CORE, *OTHERS)])
    a.ask(QUESTION)
    seen, tools = a.llm.seen, a.llm.tools
    assert len(ran) == 12 and OUT_OF_STEPS.strip()[:40] in _text(seen[-1])   # it reached _out_of_steps
    raw = {m["content"].split('"pad": "RAW-')[1].split("-")[0]: m["content"] for r in seen for m in r
           if m["role"] == "tool" and '"pad": "RAW-' in m["content"]}
    assert set(raw) == {f"t{t}" for t in range(1, 10)}
    for k, r in enumerate(seen):
        assert _paired(r) and _no_two_users(r), k
        assert len([t for t, text in raw.items() if text in _text(r)]) <= 1, k     # one task's raw results at most
        assert _text(r).count(PLAN_HEAD) <= 1 and \
            "Your work plan so far (kept by the system):" not in "".join(_plan_msgs(r))
    # (0.12.2) every tool in every request; "Deeper" in progress: its tools said in the plan's line
    # (the closing summary, _plain, is sent no tools for a model that does not reason: as in 0.12.1)
    assert all(t == tools[0] for t in tools[:-1]) and "records_about" in _names(tools[0])
    assert "use first: compare_logs, records_about, search_notes, system_links " in _text(seen[5])
    assert [n for n, _ in ran][4] == "records_about"
    plan = _plan_msgs(seen[-1])[0]
    assert all(f"-> N{t} found" in plan for t in range(1, 10))           # every task's note in the last request
    assert all(line in plan.split("\n") for line in (t.line(False) for t in a.ledger.tasks))   # whole lines
