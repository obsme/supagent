"""(0.22.0) "Notices closed this week": the week in which they were closed, not the one in which they were opened."""
from __future__ import annotations

from types import SimpleNamespace as NS

from supagent.light import proof

NOTICES = NS(kind="index", name="notices", fields={"ref": "word", "severity": "word", "created_on": "date", "closed_on": "date", "due_on": "date"})
RUNS = NS(kind="index", name="runs", fields={"STATUS": "word", "START_TIME": "date", "END_TIME": "date", "RESOLVED_AT": "date"})


def test_the_word_says_which_date():
    for q in ("notices closed this week", "how many notices were closed yesterday, by team", "notices ferm\u00e9es cette semaine", "notices cl\u00f4tur\u00e9es hier", "notices closed on monday", "notices closed or reopened since friday"):
        assert proof.its_date("notices", NOTICES, q, True)[1] == "closed_on", q
    assert proof.its_date("notices", NOTICES, "notices opened yesterday", True) == ("opened", "created_on")
    assert proof.its_date("runs", RUNS, "runs started today", True) == ("started", "START_TIME")
    assert proof.its_date("runs", RUNS, "tickets resolved last week", True) == ("resolved", "RESOLVED_AT")      # (its own name before what it means)


def test_a_state_and_a_plain_period_are_no_such_date():
    for q in ("the closed notices of this week", "notices of this week", "closed notices", "notices this week"):
        assert proof.its_date("notices", NOTICES, q, True) == ("", ""), q
    assert proof.its_date("runs", RUNS, "runs finished today", True) == ("", "")      # (two dates can say it: END_TIME, RESOLVED_AT)
    assert proof.its_date("notices", NS(kind="metric"), "notices closed today", True) == ("", "")
    assert proof.its_date("opened notices", NOTICES, "notices opened today, and those closed today", False)[0] == "opened"
    assert proof.its_date("closed notices", NOTICES, "notices opened today, and those closed today", False)[0] == "closed"


def test_the_state_that_the_date_says_is_not_asked_too():
    assert proof.without_state(["STATUS=CLOSED", "team=grid"], "closed") == ["team=grid"]
    assert proof.without_state("STATUS=CLOSED", "fermees") == [] and proof.without_state(None, "closed") == []
    assert proof._of_its_date({"dated_by": "closed_on"}, ["notices", "fermees"]) >= {"clos", "ferm"} or proof._of_its_date({"dated_by": "closed_on"}, ["fermees"])
    assert proof._of_its_date({}, ["closed"]) == set()


def test_the_name_of_the_figure_stays(ctx):
    """The words were made short twice (closed, clos, clo): "notices closed" was called "records"."""
    from supagent.light import several

    assert several.own_name("notices closed this week", "notices closed", {"agg": "count", "only": [], "part": []}, [], "", "notices") == "notices closed"
