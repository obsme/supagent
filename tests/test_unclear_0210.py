"""Which source, which field: asked back when nothing settles it, never when something does; and only the figures of what is asked."""
from __future__ import annotations

import importlib
from types import SimpleNamespace as NS

import pytest


class Lazy:
    """A module of the package, read when a test needs it: they need the application."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, what):
        return getattr(importlib.import_module(f"supagent.light.{self.name}"), what)


asking, finder, several, talk, unclear = (Lazy(x) for x in ("asking", "finder", "several", "talk", "unclear"))
pytestmark = pytest.mark.usefixtures("app")


def card(name, kind="metric", **kw):
    return asking.Card(kw.pop("key", "S"), kind, kw.pop("ident", abs(hash(name)) % 10**6), name, kw.pop("source", 1), **kw)


@pytest.fixture(autouse=True)
def index(app, monkeypatch):
    ix = finder.Index()
    monkeypatch.setattr("supagent.light.finder.index", lambda *a, **k: ix)
    return ix


def queue():
    return [card("grid_queue_tasks"), card("mq_queue_depth"), card("grid_queue_pending_tasks"), card("node_load1")]


def names(got):
    return [c.name for c in got[1]]


def test_two_metrics_say_the_same_word():
    assert names(unclear.sources("how big is the queue?", ["queue"], (1, [], {"agg": "avg"}), queue()[0], queue(), {})) == ["grid_queue_tasks", "mq_queue_depth"]      # one of each family


@pytest.mark.parametrize("words, chosen", [(["queue", "grid"], 0), (["queue", "mq"], 1), (["load"], 3), ([], 0), (["weather"], 0)])
def test_the_question_says_which_one(words, chosen):
    assert names(unclear.sources("x", words, (1, [], {"agg": "avg"}), queue()[chosen], queue(), {})) == []


def test_a_name_written_in_full_is_clear():
    assert names(unclear.sources("how big is the queue in mq_queue_depth?", ["queue"], (1, [], {"agg": "avg"}), queue()[1], queue(), {})) == []


@pytest.mark.parametrize("mine, its, asked", [
    ({"shown": 3}, {}, False), ({}, {"shown": 3}, True), ({"shown": 1}, {"shown": 3}, True),                                    # a dashboard of the team reads it
    ({"said": "Tasks that wait in the queue"}, {}, False), ({"said": "Probably the queue"}, {}, True), ({"said": "The queue"}, {"said": "The other queue"}, True)])
def test_what_settles_it(mine, its, asked):
    a, b = card("grid_queue_tasks", **mine), card("mq_queue_depth", **its)
    got = unclear.sources("the queue?", ["queue"], (1, [], {"agg": "avg"}), a, [a, b], {})
    assert bool(names(got)) is asked
    assert names(unclear.sources("the queue?", ["queue"], (1, [], {"agg": "avg"}), a, [a, b], {}, True)) == ["grid_queue_tasks", "mq_queue_depth"]      # still offered under the answer


def test_the_other_one_must_hold_the_thing():
    a, b = card("web_request_seconds", fields={"app": "word"}), card("sql_request_seconds", fields={"db": "word"})
    where = {"SHOP": [("label", 1, "app", "web_request_seconds", "SHOP")]}
    assert names(unclear.sources("requests of SHOP", ["request"], (1, [], {"agg": "avg"}), a, [a, b], where)) == []
    c = card("sql_request_seconds", fields={"app": "word"}, values={"app": ["SHOP", "BANK"]}, whole={"app": True})
    assert names(unclear.sources("requests of SHOP", ["request"], (1, [], {"agg": "avg"}), a, [a, c], where)) == ["web_request_seconds", "sql_request_seconds"]
    c.values["app"] = ["BANK"]
    assert names(unclear.sources("requests of SHOP", ["request"], (1, [], {"agg": "avg"}), a, [a, c], where)) == []


def test_two_indices_with_the_same_records():
    f = {"fields": {"STATUS": "word"}, "values": {"STATUS": ["FAILED", "OK"]}, "whole": {"STATUS": True}}
    a, b, c = card("prod-paris-jobs", "index", docs=900.0, **f), card("prod-tokyo-jobs", "index", docs=800.0, **f), card("prod-trades", "index", docs=9e6)
    m = (a.ident, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": []})
    assert names(unclear.sources("failed jobs", ["fail", "job"], m, a, [a, b, c], {})) == ["prod-paris-jobs", "prod-tokyo-jobs"]
    b.docs = 3.0                                               # a try of somebody, with three records
    assert names(unclear.sources("failed jobs", ["fail", "job"], m, a, [a, b, c], {})) == []
    b.docs, b.values = 800.0, {"STATUS": ["RED"]}              # it does not say failed
    assert names(unclear.sources("failed jobs", ["fail", "job"], m, a, [a, b, c], {})) == []


def test_two_fields_of_one_index():
    c = card("orders", "index", fields={"AMOUNT_NET": "number", "AMOUNT_GROSS": "number", "ITEMS": "number"}, idents={"AMOUNT_NET": 7, "AMOUNT_GROSS": 8, "ITEMS": 9})
    m = (7, [], {"agg": "avg"})
    assert unclear.fields("the average amount", ["amount"], m, c)[1] == ["AMOUNT_NET", "AMOUNT_GROSS"]
    assert unclear.fields("the average net amount", ["net", "amount"], m, c)[1] == [] and unclear.fields("the average items", ["item"], (9, [], {}), c)[1] == []
    c.notes["AMOUNT_NET"] = "the amount to use"
    assert unclear.fields("the average amount", ["amount"], m, c)[1] == []
    c.notes, c.fields["AMOUNT"], c.idents["AMOUNT"] = {}, "number", 10
    assert unclear.fields("the average amount", ["amount"], (10, [], {}), c)[1] == []                    # the plain one is the one asked


@pytest.mark.parametrize("q, name, french, said", [
    ("how big is the queue?", "mq_queue_depth", False, "how big is the queue in mq_queue_depth?"), ("queue today", "mq_queue_depth", False, "queue today in mq_queue_depth"),
    ("la file ?", "mq_queue_depth", True, "la file dans mq_queue_depth?")])
def test_the_question_of_one_source(q, name, french, said):
    assert unclear.asked_of(q, name, french) == said


def test_the_question_of_one_field():
    assert unclear.with_field("the average amount?", "amount", "AMOUNT_NET", False) == "the average AMOUNT_NET?"
    assert unclear.with_field("how much was paid?", "amount", "AMOUNT_NET", False) == "how much was paid in AMOUNT_NET?"
    assert unclear.written("How long are the Queues?", {"queue"}) == "Queues"


OFFERED = ["cpu usage of app-1.north.example yesterday", "cpu usage of app-1.south.example yesterday"]


@pytest.mark.parametrize("reply, n", [("1", 1), ("2.", 2), ("the first one", 1), ("the second", 2), ("last", 2), ("the north one", 1), ("app-1.south.example", 2), ("south please", 2), (OFFERED[1] + "?", 2),
                                      ("3", 0), ("app-1", 0), ("cpu", 0), ("memory of srv-3?", 0), ("which one is higher?", 0), ("", 0), ("the failed jobs of yesterday in the north region", 0)])
def test_the_reply_that_chooses(reply, n):
    assert talk.picked(reply, OFFERED) == (OFFERED[n - 1] if n else "")


# ---- only the figures of what is asked
def count(ident, *only):
    return (ident, ["CATEGORY"], {"agg": "count", "only": [list(x) for x in only], "part": []})


SHOP, FAILED, OK = ("APP", "=", ["SHOP"]), ("STATUS", "=", ["FAILED"]), ("STATUS", "=", ["OK"])
JOBS, BATCH, ALERTS = NS(kind="index", name="jobs"), NS(kind="index", name="batch-runs"), NS(kind="index", name="alerts")


@pytest.mark.parametrize("q, some, kept", [
    ("jobs of SHOP by category", [("SHOP jobs", count(1, SHOP), JOBS), ("jobs", count(1), JOBS)], ["SHOP jobs"]),                          # of everybody
    ("jobs of SHOP by category", [("SHOP", count(1, SHOP), JOBS), ("batch", count(2), BATCH)], ["SHOP"]),                                   # another source, without the thing
    ("jobs of SHOP and all jobs by category", [("SHOP jobs", count(1, SHOP), JOBS), ("all jobs", count(1), JOBS)], ["SHOP jobs", "all jobs"]),      # it is asked
    ("jobs of SHOP and the alerts", [("SHOP jobs", count(1, SHOP), JOBS), ("alerts", count(3), ALERTS)], ["SHOP jobs", "alerts"]),
    ("the jobs of SHOP", [("total", count(1, SHOP), JOBS), ("failed", count(1, SHOP, FAILED), JOBS), ("ok", count(1, SHOP, OK), JOBS)], ["total"]),      # states that nobody said
    ("the jobs and the failed jobs of SHOP", [("jobs", count(1, SHOP), JOBS), ("failed jobs", count(1, SHOP, FAILED), JOBS)], ["jobs", "failed jobs"]),
    ("anything weird with the jobs of SHOP", [("total", count(1, SHOP), JOBS), ("failed", count(1, SHOP, FAILED), JOBS)], ["total", "failed"]),
    ("status of the jobs of SHOP", [("total", count(1, SHOP), JOBS), ("failed", count(1, SHOP, FAILED), JOBS)], ["total", "failed"]),
    ("jobs yesterday", [("jobs", count(1), JOBS), ("batch jobs", count(2), BATCH)], ["jobs"]),                                               # the same thing in another source
    ("jobs and batch jobs yesterday", [("jobs", count(1), JOBS), ("batch jobs", count(2), BATCH)], ["jobs", "batch jobs"])])
def test_only_the_figures_of_what_is_asked(q, some, kept):
    plan = several.Plan([n for n, _m, _c in some], "CATEGORY")
    measures, plan, _lost = several._of_the_thing(([(m, c) for _n, m, c in some], plan, []), q, ["category"], ["SHOP"] if "SHOP" in q else [])
    assert plan.names == kept and len(measures) == len(kept)


def test_what_is_answered_is_not_said_to_be_missing():
    _m, _p, lost = several._of_the_thing(([(count(1), JOBS)], several.Plan(["failed jobs"]), ["failed job", "tickets"]), "failed jobs and tickets", [], [])
    assert lost == ["tickets"]


def test_a_split_by_the_status_that_nobody_asked():
    m = (1, ["STATUS"], {"agg": "count", "only": [["APP", "=", ["SHOP"]]], "part": []})
    measures, plan, _l = several._of_the_thing(([(m, JOBS)], several.Plan(["jobs"], "STATUS"), []), "the jobs of SHOP", [], ["SHOP"])
    assert plan.by == "" and measures[0][0][1] == []
    assert several._of_the_thing(([(m, JOBS)], several.Plan(["jobs"], "STATUS"), []), "the jobs of SHOP by status", ["status"], ["SHOP"])[1].by == "STATUS"


def test_a_choice_is_kept_and_read_again(ctx, index, monkeypatch):
    from supagent.light import known

    try:
        assert known.keep_word("queue", "mq_queue_depth") and known.keep_word("failed runs", "prod-paris-jobs")
        assert known.word_means("Queues") == known.word_means("queue") == "mq_queue_depth" and known.word_means("runs failed") == "prod-paris-jobs"
        for i, n in enumerate(("grid_queue_tasks", "mq_queue_depth"), 1):
            index.add("metric", i, 1, n, "", finder.name_tokens(n), [])
        index.done()
        assert unclear.kept("how big is the queue?", ["queue"], {1}) == [("queue", "mq_queue_depth")]
        assert unclear.kept("how big is the queue?", ["queue"], {2}) == []                                 # not theirs to read
        assert unclear.kept("the load?", ["load"], {1}) == [] == unclear.kept("the queue in grid_queue_tasks?", ["queue"], {1})
    finally:
        known.forget_word("queue"), known.forget_word("failed runs")


def test_a_source_in_one_line():
    assert several.said_short(NS(said="Probably tasks waiting in the grid. Per pool.")) == "tasks waiting in the grid" and several.said_short(None) == ""
    assert several.said_short(NS(said="word " * 60)).endswith("\u2026")
