"""Every check of the loop that sends an answer back: what it tells the LLM is complete (each name in its place), it is told
once, and the next answer is the one given. What each check looks for is tested in its own file; here, that it is wired."""
from __future__ import annotations

import pytest

from test_agent_loop import agent_with, call, say

A = "supagent.agent."
FIRST = "Checkout wrote 120 errors between 08:00 and 09:00 on srv-1."
# what fires it (a function of the module, or a method of the agent) -> what it returns, a piece of the text sent
CASES = {
    "premise_denied_coarse": (("08:00", "1 hour"), "08:00"),
    "crash_unread": (("CrashLoopBackOff", "played-events"), "CrashLoopBackOff"),
    "unfound_zero": (("ACME", "app", "logs-app"), "ACME"),
    "zero_by_text": (("ACME", "%ACME%", "ACME-1", "app", "logs-app"), "ACME-1"),
    "zero_called_empty": (("no data", "n"), "no data"),
    "absent_zero": (True, "0"),
    "binary_misread": ("Write the size in GB.", "Write the size in GB."),
    "time_unsaid": (True, "time"),
    "Agent._own_date": (("refunds", "refund_date", "order_id", "orders", "order_date"), "refund_date"),
    "Agent._unnamed": (("checkout", "app", "logs-app"), "checkout"),
    "Agent._future": ("2026-09-25", "2026-09-25"),
    "Agent._period_widened": ("2026-09-20", "2026-09-20"),
    "Agent._which_one": (("team", "team", ["a", "b"]), "a, b"),
    "Agent._own_logs_unread": (("checkout", "logs-app"), "checkout"),
    "Agent._blamed_logs_unread": (("db-1", "logs-db", "message"), "db-1"),
    "Agent._change_unrefused": (("Grafana", "a dashboard"), "Grafana"),
    "Agent._grafana_unlooked": (True, "Grafana"),
    "Agent._where_unread": (("logs-app", "app, level"), "logs-app"),
    "changes_unsaid": ("payment 2.4 at 08:05", "payment 2.4 at 08:05"),
    "suspect_confirmed": (True, ""),
    "no_data_buried": (True, ""),
    "verdict_missing": (True, ""),
    "missing_count": (True, "count"),
    "figure_from_buckets": (True, ""),
}


@pytest.mark.parametrize("name", CASES)
def test_the_answer_goes_back_once(ctx, monkeypatch, name):
    import supagent.agent as mod
    from supagent import settings

    value, words = CASES[name]
    if not hasattr(mod.Agent if name.startswith("Agent.") else mod, name.split(".")[-1]):
        pytest.fail(f"{name} is not in the agent any more")
    settings.set_value("agent.force_tool", True)
    fired = []
    monkeypatch.setattr(A + name, lambda *a, **k: fired.append(1) or value)
    a, _ran = agent_with(monkeypatch, [call("execute_sql", {"sql": "SELECT 1"}), say(FIRST), *[say(FIRST + " Checked again.") for _ in range(8)]])
    monkeypatch.setattr(mod, "chat_period", lambda *a, **k: "from 24 September 08:00 to 09:00")
    try:
        answer, _trace = a.ask("How many errors did checkout write on srv-1 this morning?")
    finally:
        settings.set_value("agent.force_tool", None)
    sent = [m["content"] for m in a.llm.seen[-1] if m["role"] == "user"][1:]
    assert fired and answer.startswith("Checkout wrote 120 errors"), (name, answer)
    assert a.usage.get("nudges", 0) >= 1 and any(words in str(s) for s in sent), (name, sent)
    assert not [s for s in sent if "{" in str(s) and "}" in str(s) and "None" in str(s)]


@pytest.mark.parametrize("name, value, words", [("Agent._needless_ask", ("ACME", "app", "logs-app"), "ACME"), ("Agent._map_named", ("Checkout", "Applications"), "Checkout")])
def test_a_question_back_that_was_not_needed(ctx, monkeypatch, name, value, words):
    monkeypatch.setattr(A + name, lambda *a, **k: value)
    a, _ran = agent_with(monkeypatch, [say("Which source should I look at: the logs or the metrics?"), call("execute_sql", {"sql": "SELECT 1"}), *[say(FIRST) for _ in range(6)]])
    answer, _ = a.ask("How is ACME?")
    assert "120 errors" in answer and any(words in str(m["content"]) for m in a.llm.seen[1] if m["role"] == "user")


def test_a_tool_call_written_as_text_is_never_shown(ctx, monkeypatch):
    from supagent.agent import TOOL_MARKUP

    bad = f"{TOOL_MARKUP[0]} broken"
    a, _ran = agent_with(monkeypatch, [say(bad), call("execute_sql", {"sql": "SELECT 1"}), *[say(FIRST) for _ in range(6)]])
    answer, _ = a.ask("How many errors?")
    assert "120 errors" in answer and TOOL_MARKUP[0] not in answer
    a, _ran = agent_with(monkeypatch, [say(bad) for _ in range(9)])
    answer, _ = a.ask("How many errors?")
    assert TOOL_MARKUP[0] not in answer


def test_arguments_that_are_no_json(ctx, monkeypatch):
    broken = call("execute_sql")
    broken["tool_calls"][0]["function"]["arguments"] = "{not json"
    listed = call("execute_sql")
    listed["tool_calls"][0]["function"]["arguments"] = "[1]"
    a, ran = agent_with(monkeypatch, [broken, listed, *[say(FIRST) for _ in range(6)]])
    answer, trace = a.ask("How many errors?")
    assert "120 errors" in answer and all(isinstance(x[1], dict) for x in ran)


def test_one_mail_for_one_request(ctx, monkeypatch):
    sent = '{"sent_to": ["a@example.com"], "images": 1, "attached": []}'
    mail = lambda s: call("send_email", {"to": ["a@example.com"], "subject": s})  # noqa: E731
    a, ran = agent_with(monkeypatch, [mail("one"), mail("two"), *[say("The report was sent to a@example.com.") for _ in range(6)]], results=lambda n, x: sent)
    a.names.add("send_email")
    answer, _ = a.ask("Send the report to a@example.com")
    assert len(ran) == 1 and "sent" in answer


def test_a_chart_of_the_command_line_is_added_to_the_answer(ctx, monkeypatch):
    from supagent.agent import show_chart

    drawn = show_chart("n", ["A"], [3])
    a, _ran = agent_with(monkeypatch, [call("show_chart", {"title": "n", "labels": ["A"], "values": [3]}), *[say("A wrote 3.") for _ in range(6)]], results=lambda n, x: drawn, rich=False)
    a.names.add("show_chart")
    answer, _ = a.ask("Draw the errors per application")
    assert "█" in answer
