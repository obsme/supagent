"""(0.19.0) "How many tickets are still open?": those that are open now, whatever the day they came. Seen: 10 (of the last 24 hours), then "63 in all" for the oldest one."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import NOW, _then
from tests.test_light_mode import Talk, _ask, light  # noqa: F401

OPEN = dict(source="S1", calculate="count", name="open tickets", only=["STATE=OPEN"])


@pytest.fixture()
def tickets(data):  # noqa: F811
    """Three tickets each 12 hours for 120 days: those of the last 5 days are still open; and one line PENDING beside them that nobody takes away."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    data.con.execute(f"""CREATE TABLE "help-tickets" AS SELECT t AS "AT", CASE WHEN k = 9 THEN 'PENDING' WHEN t >= TIMESTAMP '{NOW}' - INTERVAL 5 DAY THEN 'OPEN' ELSE 'DONE' END AS "STATE",
                         CASE WHEN k = 1 THEN 'DESK_A' ELSE 'DESK_B' END AS "TEAM", CASE WHEN k = 0 THEN 'HIGH' ELSE 'LOW' END AS "PRIORITY"
                         FROM generate_series(TIMESTAMP '{NOW}' - INTERVAL 120 DAY, TIMESTAMP '{NOW}' - INTERVAL 1 HOUR, INTERVAL 11 HOUR) a(t), (VALUES (0), (1), (2), (9)) b(k)""")
    made = [KObject(source_id=data.source, kind="index", name="help-tickets", description="The tickets of the help desk", stats={"time_field": "AT", "docs": 480})]
    made += [KObject(source_id=data.source, kind="field", parent="help-tickets", name=n, data_type=t, stats=s) for n, t, s in (
        ("AT", "date", {}), ("STATE", "keyword", {"values": ["OPEN", "DONE", "PENDING"], "cardinality": 3}), ("TEAM", "keyword", {"values": ["DESK_A", "DESK_B"], "cardinality": 2}),
        ("PRIORITY", "keyword", {"values": ["HIGH", "LOW"], "cardinality": 2}))]
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    yield made
    for o in made:
        db.session.delete(o)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def test_what_is_open_is_open_now_whatever_its_day(tickets, monkeypatch):
    text, trace, a = _ask(monkeypatch, "how many tickets are still open?", Talk(form(**OPEN)))
    assert ", now: **33**" in text and "last 24 hours" not in text, text
    assert text.count("compared") == 1 and "not enough history" not in text, text      # (one reason, once)
    period = trace[0]["args"]["state"]["period"]
    assert period[2] == "now" and period[3] and period[0].startswith("2026-09-20T00:00"), period
    text, _t, a = _then(monkeypatch, trace, "how many of them are high?")
    assert a.calls == 0 and "**33.3%**" in text and "**11**" in text and "**33**" in text, text
    text, _t, a = _then(monkeypatch, trace, "by team")
    assert a.calls == 0 and "| DESK_B | 22" in text and "| DESK_A | 11" in text, text


def test_a_date_that_is_said_is_kept(tickets, monkeypatch):
    text, _t, _a = _ask(monkeypatch, "how many open tickets came yesterday?", Talk(form(**OPEN)))
    assert "yesterday" in text and "**6**" in text, text


def test_a_status_that_no_record_leaves_is_a_count_like_any_other(tickets, monkeypatch):
    """An index with one line for each change of status: its lines PENDING of last month wait for nothing."""
    text, trace, _a = _ask(monkeypatch, "how many tickets are pending?", Talk(form(**{**OPEN, "name": "pending tickets", "only": ["STATE=PENDING"]})))
    assert "last 24 hours: **3**" in text and "only for a while" not in text, text
    assert trace[0]["args"]["state"]["measures"][0][2].get("stays"), trace[0]["args"]["state"]


def test_nothing_is_ever_an_empty_answer(tickets, monkeypatch):
    first = _ask(monkeypatch, "how many tickets are still open?", Talk(form(**OPEN)))[1]
    state = first[0]["args"]["state"]
    how = {"agg": "count", "only": [["STATE", "=", ["LOST"]]], "part": []}
    state.update(measures=[[state["measures"][0][0], [], how]] * 2, plan={"names": ["open tickets", "urgent ones"], "formulas": []})
    text, _t, _a = _then(monkeypatch, first, "by team")
    assert text.startswith("Open tickets, Urgent ones, last 24 hours: **0**."), text


def test_what_cannot_be_read_in_time_keeps_its_day(tickets, monkeypatch):
    from supagent.light import ops

    monkeypatch.setattr(ops.M, "together", lambda user, works, seconds: [("help-tickets", None, None)] * len(works))
    assert ops.still("admin", [(tickets[0].id, [], {"agg": "count", "only": [["STATE", "=", ["OPEN"]]], "part": []})], {}, NOW, 5.0, False) is None


def test_a_source_that_stopped_is_no_calm(data, monkeypatch):  # noqa: F811
    """"Is the database fine?" read the log of a database that writes nothing since two weeks: "errors: 0"."""
    first = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))[1]
    state = first[0]["args"]["state"]
    ident = state["measures"][0][0]
    state.update(measures=[[ident, [], {"agg": "count", "only": [], "part": []}], [ident, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": []}]], plan={"names": ["runs", "failed runs"], "formulas": []})
    text, _t, _a = _then(monkeypatch, first, "and in the last 24 hours?")
    assert "No record" not in text, text
    data.con.execute("""DELETE FROM "parcel-runs" WHERE "STARTED_AT" >= TIMESTAMP '2026-09-20'""")
    text, _t, _a = _then(monkeypatch, first, "and in the last 24 hours?")
    assert text.startswith("**No record at all in this period** in parcel-runs: a 0 here is silence, not calm. The last record known there is of 19/09/2026"), text
    text, _t, _a = _then(monkeypatch, first, "et sur les dernières 24 heures ?")
    assert "un 0 ici est un silence" in text and text.count("silence") == 1, text
    text, _t, _a = _ask(monkeypatch, "how many parcel runs in the last 24 hours?", Talk(form(source="S1", calculate="count", name="runs", only=[])))
    assert "The last record known there is of 19/09/2026" in text, text


def test_none_is_open_now(tickets, monkeypatch):
    """(0.21.0) "No data in this period, last 24 hours" was the answer when nothing is open: none is, now."""
    text, trace, _a = _ask(monkeypatch, "how many open tickets of DESK_A are high?", Talk(form(**{**OPEN, "only": ["STATE=OPEN", "TEAM=DESK_A", "PRIORITY=HIGH"]})))
    assert "now" in text and "last 24 hours" not in text and "No data" not in text and ("none" in text.lower() or "**0**" in text), text
    assert trace[0]["args"]["state"]["period"][2] == "now"
