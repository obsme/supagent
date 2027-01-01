"""(0.22.0) What the first sealed set of questions showed: the number that is asked, the split that is asked, reasons that a person can read."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest


@pytest.fixture(autouse=True)
def _loaded(ctx):
    global several      # pylint: disable=global-statement
    from supagent.light import several


def card(**kw):
    return NS(**{"kind": "index", "name": "notices", "key": "S1", "fields": {"severity": "word", "team": "word"}, "idents": {}, "roles": {}, "keys": [], "whole": {"severity": True}, "values": {"severity": ["critical", "major", "minor"]}, **kw})


def how(*only, **kw):
    return {"agg": "count", "only": [list(c) for c in only], "part": [], **kw}


def plan(*names, by="severity"):
    return several.Plan(names=list(names), by=by)


CRITICAL = ("severity", "=", ["critical"])


def test_a_value_beside_its_split_is_one_of_its_lines(ctx):
    c, p = card(), plan("notices", "critical")
    got = several._all_of_the_split([((1, ["severity"], how()), c), ((1, ["severity"], how(CRITICAL)), c)], p, "notices by severity this week, how many critical")
    assert [m[2]["only"] for m, _c in got] == [[]] and p.names == ["notices"]


def test_a_value_is_kept_when_it_is_no_line_of_the_split(ctx):
    text, c = "notices by severity this week, how many critical", card()
    other = [((1, ["severity"], how(("team", "=", ["grid"]))), c), ((1, ["severity"], how(CRITICAL)), c)]
    assert len(several._all_of_the_split(other, plan("grid notices", "critical"), text)) == 2      # (the whole is of one team only)
    many = card(whole={"severity": False})
    assert len(several._all_of_the_split([((1, ["severity"], how()), many), ((1, ["severity"], how(CRITICAL)), many)], plan("notices", "critical"), text)) == 2      # (its line may be cut)
    assert several._its_lines([((1, [], how()), c), ((1, [], how(CRITICAL)), c)]) == set()


def test_one_line_for_the_second_part_of_the_question_is_not_the_split(ctx):
    one = lambda: [((1, ["severity"], how(CRITICAL)), card())]      # noqa: E731
    assert several._all_of_the_split(one(), plan("notices"), "notices by severity this week, how many critical")[0][0][2]["only"] == []
    assert several._all_of_the_split(one(), plan("notices"), "critical notices by severity")[0][0][2]["only"] == [list(CRITICAL)]


@pytest.mark.parametrize("text, split", [("how many jobs had errors on thursday", []), ("combien de jobs ont eu des erreurs hier", []), ("the number of failed jobs", [])])
def test_how_many_is_a_number(ctx, text, split):
    p = plan("jobs", by="JOB_NAME")
    got = several._a_number([((1, ["JOB_NAME"], how()), card(name="job-events"))], p, text, split)
    assert got[0][0][1] == [] and p.by == ""


@pytest.mark.parametrize("text", ["how many jobs failed by application", "which jobs had how many errors", "how many errors for each job", "failed jobs", "combien d'erreurs par application"])
def test_a_split_that_is_asked_stays(ctx, text):
    assert several._a_number([((1, ["JOB_NAME"], how()), card())], plan("jobs", by="JOB_NAME"), text, [])[0][0][1] == ["JOB_NAME"]


def test_why_a_condition_was_left_out_is_for_a_person():
    raw = "notices has no field STATUS (in only); it has ref, severity, team, title"
    assert several.why_left(raw, False) == "notices has no field STATUS" and several.why_left(raw, True) == "notices n\u2019a pas de champ STATUS"
    assert several.why_left("STATUS has no value like OPEN; it has A, B, C, D, E, F, G, H", False) == "STATUS has no value OPEN, it has A, B, C, D, E, F"
    assert several.why_left("one condition is about one field", True) == "cette condition n\u2019existe pas dans ces donn\u00e9es"
    assert "STATUS=X" in several.told("left out", True, what="STATUS=X", why=raw) and "in only" not in several.told("left out", True, what="STATUS=X", why=raw)


def test_a_number_that_is_a_condition_is_answered():
    c = card()
    held = [((1, [], how(("EXIT_CODE", "=", ["1"]))), c), ((1, [], how(("EXIT_CODE", "=", ["137"]))), c)]
    assert several.unanswered("how many 1s and 137s", ["1s", "137s"], held, plan("exit code 1", "exit code 137", by=""), set(), "count") is False
    assert several.unanswered("how many 7s", ["7s"], held, plan("exit code 1", "exit code 137", by=""), set(), "count") is True


def test_everyday_words_for_a_failure(ctx):
    from supagent.light import spelled

    assert spelled.in_plain_words("ORCHID est en rouge ce matin ?", True) == "ORCHID est en \u00e9chec ce matin ?"
    assert spelled.in_plain_words("ORCHID is in the red", False) == "ORCHID failed"
    assert spelled.in_plain_words("the red team", False) == "the red team"


def test_the_unit_behind_a_type_ending():
    from supagent.light.measures import unit_of

    assert unit_of("MEMORY_USED_BYTES_l", None) == "bytes" and unit_of("WAIT_SECONDS_d", None) == "s" and unit_of("RUNS_l", None) is None and unit_of("PRICE_EUR_d", None) == "EUR"


def test_a_value_that_has_its_line_is_no_condition_that_was_lost():
    from supagent.light import proof
    from supagent.light.agent import LightAgent

    m = (1, ["severity"], how(lines=["critical"]))
    c = card(said="", notes={}, idents={}, values={"severity": ["critical", "minor"]}, units={}, ident=1)
    assert LightAgent._held_in_all([m], {"critical": [], "ORCHID": []}) == {"critical"}
    assert proof.not_applied("notices critical", m, c, []) == []


def test_by_host_and_nothing_before_asks_what(monkeypatch):
    """Seen: "no, by host", first question of a conversation: a metric chosen among thousands."""
    from supagent.light import agent, kpis, measures

    for q, by in (("no, by host", "host"), ("non, par hote", "hote"), ("by application please", "application"), ("ok, and by the team ?", "team")):
        assert agent._ONLY_BY.match(q).group("by") == by, q
    for q in ("failed jobs by host", "by host yesterday", "no", "by"):
        assert agent._ONLY_BY.match(q) is None, q
    some = [kpis.Kpi(n, (i, (), {}), "", "", 1.0) for i, n in enumerate(("runs", "runs: FAILED", "orders", "tickets", "returns"))]
    monkeypatch.setattr(kpis, "book", lambda *_a: some)
    monkeypatch.setattr(measures, "splits_of", lambda i, _n=5: ["country"] if i == 2 else ["exec host", "status"])
    a = NS(french=True, question="Non, par h\u00f4te", now=None, sources=lambda: {1}, _say=lambda k, **kw: (k, kw))
    assert agent.LightAgent._by_what(a, "hote") == ("by_what", {"by": "h\u00f4te"})
    assert a.state == "unclear" and a.choices == ["runs par h\u00f4te", "runs: FAILED par h\u00f4te", "tickets par h\u00f4te"]


@pytest.mark.parametrize("text, by, kept", [
    ("how many applications had errors yesterday", "APPLICATION", True), ("combien d'applications ont eu des erreurs", "APPLICATION", True), ("how many teams have notices", "team", True),
    ("how many jobs had errors", "JOB_NAME", False), ("how many jobs had errors", "APPLICATION", False)])
def test_how_many_of_what_is_counted(text, by, kept):
    got = several._a_number([((1, [by], how()), card(name="job-events"))], plan("x", by=by), text, [])
    assert bool(got[0][0][1]) is kept
