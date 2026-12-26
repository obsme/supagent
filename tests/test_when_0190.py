"""(0.19.0) The periods people say, read as dates in one place; what is not read is said."""

from __future__ import annotations

import datetime as dt

import pytest

from supagent.light import when
from supagent.light import window as W
from tests.test_answers_0190 import FAILED, asked_by_a_program, form
from tests.test_asking_0150 import data, light  # noqa: F401

NOW = dt.datetime(2026, 9, 24, 23, 30)                       # a Thursday


def _read(q, now=NOW, french=False):
    text, said = when.dates(q, now, french)
    w = W.read(text, now, french)
    return (f"{w.start:%Y-%m-%d}", f"{(w.end - dt.timedelta(seconds=1)):%Y-%m-%d}") if w else None, said, when.lost(text, now, french)


@pytest.mark.parametrize("q, first, last", [
    ("from 01/09 to 15/09", "2026-09-01", "2026-09-15"), ("failed jobs du 01/09 au 15/09", "2026-09-01", "2026-09-15"), ("between 01/09 and 15/09", "2026-09-01", "2026-09-15"),
    ("01/09/2026 - 15/09/2026", "2026-09-01", "2026-09-15"), ("from 20/12 to 05/01", "2025-12-20", "2026-01-05"), ("from 01/12/25 to 15/12/25", "2025-12-01", "2025-12-15"),
    ("jobs from Monday to Wednesday", "2026-09-21", "2026-09-23"), ("du lundi au mercredi", "2026-09-21", "2026-09-23"), ("between Friday and Monday", "2026-09-18", "2026-09-21"),
    ("Monday to Friday last week", "2026-09-14", "2026-09-18"), ("last business day", "2026-09-23", "2026-09-23"), ("the last 3 working days", "2026-09-21", "2026-09-24"),
    ("le dernier jour ouvr\u00e9", "2026-09-23", "2026-09-23"), ("in Q3", "2026-07-01", "2026-09-24"), ("last quarter", "2026-04-01", "2026-06-30"), ("this quarter", "2026-07-01", "2026-09-24"),
    ("au trimestre dernier", "2026-04-01", "2026-06-30"), ("the second quarter of 2026", "2026-04-01", "2026-06-30"), ("Q4 2025", "2025-10-01", "2025-12-31"), ("in September", "2026-09-01", "2026-09-24"),
    ("in December", "2025-12-01", "2025-12-31"), ("en ao\u00fbt", "2026-08-01", "2026-08-31"), ("since August", "2026-08-01", "2026-09-24"), ("the first week of September", "2026-09-01", "2026-09-07"),
    ("the last week of August", "2026-08-25", "2026-08-31"), ("month to date", "2026-09-01", "2026-09-24"), ("since the beginning of the week", "2026-09-21", "2026-09-24"),
    ("depuis le d\u00e9but du mois", "2026-09-01", "2026-09-24"), ("week 38", "2026-09-14", "2026-09-20"), ("errors on the 12th", "2026-09-12", "2026-09-12"), ("errors on the 28th", "2026-08-28", "2026-08-28"),
    ("the same day last week", "2026-09-17", "2026-09-17"), ("lately", "2026-09-17", "2026-09-24"), ("last fortnight", "2026-09-10", "2026-09-24"), ("the last twelve hours", "2026-09-24", "2026-09-24"),
    ("last couple of days", "2026-09-22", "2026-09-24"), ("at noon", "2026-09-24", "2026-09-24"), ("at 3 in the morning", "2026-09-24", "2026-09-24")])
def test_a_period_as_people_say_it(q, first, last):
    got, _said, lost = _read(q)
    assert got == (first, last) and lost == ""


def test_on_a_monday_the_last_business_day_is_friday():
    assert _read("last business day", dt.datetime(2026, 9, 21, 9))[0] == ("2026-09-18", "2026-09-18")
    assert _read("last quarter", dt.datetime(2026, 2, 3, 9))[0] == ("2025-10-01", "2025-12-31")
    assert _read("on the 31st", dt.datetime(2026, 9, 24, 9))[0] == ("2026-08-31", "2026-08-31")


@pytest.mark.parametrize("q, said", [("this year", "25/06 to 24/09 (92 days at most)"), ("last 6 months", "last 92 days (the most that is read)"), ("since March", "25/06 to 24/09 (92 days at most)")])
def test_a_period_too_long_is_cut_and_said(q, said):
    got, told, _lost = _read(q)
    assert got == ("2026-06-25" if "days at most" in said else "2026-06-24", "2026-09-24") and list(told.values()) == [said]


@pytest.mark.parametrize("q", ["failed jobs", "jobs may fail", "failed jobs by month", "jobs per week", "since when are the jobs failing?", "jobs of queue Q3", "the version 2026", "top 5 markets", "every Monday",
                               "Monday and Tuesday", "12 September", "between 8 and 10 servers", "week 99", "on the 99th", "from 31/02 to 01/03", "the start of the job"])
def test_what_is_no_such_period_stays_as_it_is(q):
    assert when.dates(q, NOW) == (q, {}) and when.lost(q, NOW) == ""


@pytest.mark.parametrize("q, lost", [("errors last year", "last year"), ("since the release", "since the release"), ("end of the month", "end of the month"), ("in 2025", "in 2025"), ("a year ago", "a year ago"),
                                     ("l'ann\u00e9e derni\u00e8re", "l'ann\u00e9e derni\u00e8re"), ("last summer", "last summer"), ("the day before", "the day before")])
def test_a_period_that_is_not_read_is_known(q, lost):
    assert when.lost(q, NOW) == lost


def test_the_answer_says_the_dates_that_were_read(data, monkeypatch):  # noqa: F811
    one = form(name="failed runs", **FAILED)
    got = asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", one)
    from supagent.light import api
    from supagent.security import acting_as

    with acting_as("admin"):
        got = api.ask("admin", "how many failed parcel runs on the last business day?")
        assert got["data"]["period"]["said"] == "yesterday" and "Read as: the last business day = Wednesday 23 September" in got["text"] or "last business day = " in got["text"], got["text"]
        assert got["data"]["llm_calls"] == 0                   # (the dates change nothing in what is asked: the same figure as yesterday's)


def test_a_period_that_is_not_read_is_said_first(data, monkeypatch):  # noqa: F811
    from supagent.light import api
    from supagent.security import acting_as

    asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", form(name="failed runs", **FAILED))
    with acting_as("admin"):
        got = api.ask("admin", "how many failed parcel runs last year?")
    assert got["text"].startswith("**The period \u201clast year\u201d was not understood: this is of the last 24 hours.**") and got["data"]["status"] == "partly", got


@pytest.mark.parametrize("q, rest, why, what", [
    ("failed jobs on 31/02/2026 by region", "failed jobs by region", "no_such_day", "31/02/2026"), ("jobs on 2026-02-31", "jobs", "no_such_day", "2026-02-31"), ("jobs on 31 February", "jobs", "no_such_day", "31 February"),
    ("jobs at 25:00", "jobs", "no_such_day", "25:00"), ("how many jobs will fail next week?", "how many jobs will fail?", "ahead", "next week"), ("jobs tomorrow", "jobs", "ahead", "tomorrow"),
    ("les jobs de la semaine prochaine", "les jobs", "ahead", "la semaine prochaine"), ("les commandes de demain", "les commandes", "ahead", "demain"), ("jobs in the next 3 hours", "jobs", "ahead", "next 3 hours"),
    ("jobs on 25/12/2026", "jobs", "ahead", "25/12/2026"), ("jobs on 12/25/2026", "jobs", "ahead", "12/25/2026"), ("jobs on 30/09", "jobs", "ahead", "30/09"), ("jobs on 2027-01-01", "jobs", "ahead", "2027-01-01")])
def test_a_period_that_cannot_be_is_never_silent(q, rest, why, what):
    assert when.cannot(q, NOW) == (rest, why, what)


@pytest.mark.parametrize("q", ["failed jobs yesterday", "jobs on 25/12", "jobs of 12 May", "pool 3/48", "jobs on 10.0.0.1", "version 12.4", "the next run", "and the next day?", "failed jobs next to each other", "upcoming batches",
                               "from 01/09 to 15/09", "jobs on 22/09 vs 15/09", "1/2 of the jobs", "port 9100", "jobs on friday", "srv-12:9100"])
def test_what_can_be_read_is_left_as_it_is(q):
    assert when.cannot(q, NOW) == (q, "", "")


def test_a_period_of_another_year_says_its_year():
    assert W.read("jobs on 25/12", NOW).label == "Thursday 25 December 2025" and W.read("on 22/09", NOW).label == "Tuesday 22 September"
    assert list(when.dates("jobs in December", NOW)[1].values()) == ["01/12 to 31/12 (2025)"] and "2025" not in list(when.dates("jobs in August", NOW)[1].values())[0]
    assert W.read("jobs on 09/15/2026", NOW) is None and when.dates("jobs on 09/15/2026", NOW)[0] == "jobs on 2026-09-15"      # (the month first, when the other one is no month)
    assert when.dates("jobs on 10.0.0.1", NOW) == ("jobs on 10.0.0.1", {})
