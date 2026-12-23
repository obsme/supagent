"""The governed pipeline, what a plan may get wrong: every mistake is named in words the model can act on; and what may fail
around it (the server, a query, the text of the answer) ends in an answer all the same."""
from __future__ import annotations

import pytest

from test_agent_loop import call, say
from test_decider import lab  # noqa: F401
from test_governed_pipeline import GOOD, Q, _Replies, choose, driver, governed, jobs_step, plan  # noqa: F401
from test_governed_plan import DAY, TODAY, _jobs_step, _plan, pack  # noqa: F401

ASK = "How many BILLING jobs failed on 23 September?"


def _http(**m):
    return {"id": "q1", "table": "T2", "period": DAY, "where": [], "measures": [{"label": "requests", "fn": "increase", **m}]}


WRONG = [
    (dict(steps=[], kind="cannot"), "needs the reason"),
    (dict(steps=[], kind="explain"), "needs the K refs"),
    (dict(steps=[]), "at least one step"),
    (dict(steps=[_jobs_step(GOOD), _jobs_step(GOOD)]), "is used twice"),
    (dict(steps=[_jobs_step([], table="T99")]), "is not one of the tables given"),
    (dict(steps=[_jobs_step([], measures=[])]), "no measure"),
    (dict(steps=[_jobs_step([], measures=[{"label": "part", "fn": "share"}])]), "is a share"),
    (dict(steps=[_jobs_step([], by=["NO_SUCH_FIELD"])]), "to group by is not a field"),
    (dict(steps=[_jobs_step([], measures=[{"label": "x", "fn": "rate"}])]), "is for metrics"),
    (dict(steps=[_jobs_step([], measures=[{"label": "x", "fn": "sum", "field": "NOPE"}])]), "needs a field of"),
    (dict(steps=[_http(fn="count_distinct")]), "is for an index"),
    (dict(steps=[_http(fn="quantile", q=0.95)]), "needs a histogram"),
    (dict(steps=[_http(fn="formula", formula="no such formula")]), "is unknown"),
    (dict(steps=[_jobs_step([{"field": "STATUS", "op": "=", "value": "q9.STATUS", "source": "q9"}])]), "is not an earlier step"),
    (dict(steps=[_jobs_step([{"field": "STATUS", "op": "=", "value": "FAILED", "source": "question: with green doors"}])]), "is not in the question"),
    (dict(steps=[_jobs_step([{"field": "STATUS", "op": "=", "value": "FAILED", "source": "K99"}])]), "is not one of the knowledge items"),
    (dict(steps=[_jobs_step(GOOD, period={"start": "2026-09-24 00:00", "end": "2026-09-23 00:00", "source": "question: on 23 September"})]), "a start before an end"),
    (dict(steps=[_jobs_step(GOOD, period={"start": "2026-09-23 00:00", "end": "2026-09-24 00:00", "source": "a guess"})]), "the period needs its source"),
    (dict(steps=[_jobs_step([], measures=[{"label": "d", "fn": "avg", "field": "DURATION_S", "unit": "GB", "source_unit": "seconds"}])]), "measure 'd'"),
]


@pytest.mark.parametrize("given, words", WRONG, ids=[w for _g, w in WRONG])
def test_what_is_wrong_in_a_plan_is_named(pack, given, words):
    from supagent.governed.validate import check

    out = check(_plan(given["steps"], given.get("kind", "answer")), pack, ASK, today=TODAY)
    assert not out.ok and any(words in e for e in out.errors), out.errors


def test_what_can_be_put_right_is(pack):
    from supagent.governed.validate import check

    jobs = pack.table("T1")
    clock = {"@timestamp", "time"} & set(jobs.columns) or {jobs.time_field}
    raw = check(_plan([_jobs_step(GOOD, by=[sorted(clock)[0]])]), pack, ASK, today=TODAY)
    assert any("with bucket" in e for e in raw.errors) or raw.ok, raw.errors
    unit = check(_plan([_jobs_step(GOOD, measures=[{"label": "d", "fn": "avg", "field": "DURATION_S", "unit": "hours", "source_unit": "seconds"}])]), pack, ASK, today=TODAY)
    assert any("does not ask for it" in f for f in unit.fixed), (unit.fixed, unit.errors)
    first = check(_plan([_jobs_step(GOOD, by=["NODE"], limit=3, limit_source="question: first 3")]), pack, "The first 3 servers with BILLING jobs failed on 23 September?", today=TODAY)
    assert first.plan.steps[0].limit == 3
    empty = check(_plan([_jobs_step([*GOOD, {"field": "NODE", "op": "is null", "source": "question: without a server"}])]), pack,
                  "How many BILLING jobs failed on 23 September without a server?", today=TODAY)
    assert not any("NODE" in e for e in empty.errors), empty.errors


def test_the_server_does_not_read_the_plan_then_does(lab, monkeypatch, driver):  # noqa: F811
    from supagent.llm import LLMError
    from supagent.security import acting_as

    a, ran = governed(monkeypatch, [])

    class Flaky(_Replies):
        def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
            if self.replies and isinstance(self.replies[0], Exception):
                self.seen.append(messages)
                raise self.replies.pop(0)
            return super().chat(messages, tools, max_tokens, tool_choice)

    bad = LLMError("LLM HTTP 500: Failed to parse tool call arguments as JSON")
    a.llm = Flaky([choose(), bad, plan([jobs_step(GOOD)]), LLMError("down")])
    with acting_as("admin"):
        answer, trace = a.ask(Q)
    assert len(ran) == 1 and "42" in answer, answer                    # the text could not be written: the figures are given
    b, ran = governed(monkeypatch, [])
    b.llm = Flaky([choose(), LLMError("down"), say("I could not read the jobs.") , say("I could not read the jobs."), say("I could not read the jobs.")])
    with acting_as("admin"):
        answer, trace = b.ask(Q)
    assert answer and any(t["tool"] == "plan" and t["status"] == "error" for t in trace)


def test_what_cannot_be_answered_says_why(lab, monkeypatch, driver):  # noqa: F811
    from supagent.security import acting_as

    a, ran = governed(monkeypatch, [])
    a.llm = _Replies([choose(), plan([], kind="cannot", reason="The jobs do not say who started them.")])
    with acting_as("admin"):
        answer, _ = a.ask("Who started the BILLING jobs on 23 September?")
    assert "do not say who started them" in answer and ran == [] and a.way == "governed"


def test_the_decider_that_fails_leaves_the_question_to_the_classic_agent(lab, monkeypatch, driver):  # noqa: F811
    from supagent.governed import decider
    from supagent.security import acting_as

    def broken(*a, **k):
        raise RuntimeError("the store is gone")

    monkeypatch.setattr(decider, "decide", broken)
    a, _ran = governed(monkeypatch, [])
    a.llm = _Replies([call("execute_sql", {"request": {"database_id": 1, "sql": "SELECT 1"}}), *[say("42 jobs failed.") for _ in range(5)]])
    with acting_as("admin"):
        answer, trace = a.ask(Q)
    assert "42" in answer and any(t["status"] == "error" and "the store is gone" in str(t.get("result") or t.get("error")) for t in trace), trace
    assert a.way.startswith("classic")


def test_the_end_of_a_choice(lab):
    """What the LLM's choice may be, and the gate's own when there is none."""
    from supagent.governed import decider as D
    from supagent.security import acting_as

    class Says:
        last_usage = None

        def __init__(self, reply):
            self.reply = reply

        def chat(self, messages, tools=None, **k):
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

    with acting_as("admin"):
        g = D.gather("How many BILLING jobs failed on 23 September?")
        for reply in (RuntimeError("down"), say("no idea"), say("{broken"), say('{"kind": "data", "needs": []}')):
            sel = D.choose(g, Says(reply))
            assert sel.tables(), reply
        nothing = D.gather("zzz qqq")
        nothing.tables.clear()
        assert D.gate_selection(nothing).confidence == "low"
        text = D.pack(g, D.gate_selection(g)).text()
        assert "batch-jobs" in text
        assert D._recipe_tables({"tool": "promql_query", "query": "sum(rate(http_requests_total[5m]))"}) == ["http_requests_total"]
        assert "batch-jobs" in str(D._recipe_tables({"tool": "execute_sql", "query": 'SELECT COUNT(*) FROM "batch-jobs"'})) and D._recipe_tables({"tool": "execute_sql", "query": None}) in ([], [None])
