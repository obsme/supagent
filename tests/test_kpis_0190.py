"""(0.19.0) The book of what goes wrong (light.kpis): the figures that the learned names give by themselves, and what is said of them when all is well, when one is
above its usual, when some were not read."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data  # noqa: F401
from tests.test_light_mode import NOW, light  # noqa: F401
from tests.test_ops_0190 import plan_, reading, shared

DAY = dt.timedelta(days=1)


@pytest.fixture()
def more(data):  # noqa: F811
    """Beside the runs: a counter of requests by HTTP code and one of jobs by result, both on a dashboard; one that nobody shows; an index that has ended."""
    from superset.extensions import db

    from supagent.light import finder, kpis
    from supagent.models import KObject

    made = []

    def keep(**kw):
        o = KObject(source_id=data.source, **kw)
        db.session.add(o)
        db.session.flush()
        made.append(o.id)
        return o
    http = keep(kind="metric", name="portal_requests_total", metric_type="counter", stats={"series": 9})
    keep(kind="label", parent=http.name, name="code", stats={"values": ["200", "404", "500", "503"], "cardinality": 4})
    keep(kind="label", parent=http.name, name="application", stats={"values": ["A1", "A2"], "cardinality": 2})
    grid = keep(kind="metric", name="grid_tasks_total", metric_type="counter", stats={"series": 9})
    keep(kind="label", parent=grid.name, name="status", stats={"values": ["ok", "failed", "late"], "cardinality": 3})
    hidden = keep(kind="metric", name="exporter_scrapes_total", metric_type="counter", stats={"series": 9})
    keep(kind="label", parent=hidden.name, name="status", stats={"values": ["ok", "failed"], "cardinality": 2})
    level = keep(kind="metric", name="portal_sessions", metric_type="gauge", stats={"series": 9})
    keep(kind="label", parent=level.name, name="state", stats={"values": ["ok", "failed"], "cardinality": 2})
    twin = keep(kind="metric", name="parcel_runs_total", metric_type="counter", stats={"series": 9})
    keep(kind="label", parent=twin.name, name="status", stats={"values": ["ok", "failed"], "cardinality": 2})
    old = keep(kind="index", name="parcel-archive", stats={"time_field": "AT", "docs": 90, "time_range": ["2020-01-01T00:00", "2021-01-01T00:00"]})
    keep(kind="field", parent=old.name, name="STATUS", data_type="keyword", stats={"values": ["FAILED"], "cardinality": 1})
    alarm = keep(kind="index", name="parcel-alarms", stats={"time_field": "AT", "docs": 900, "time_range": ["not a date", "not a date"]})
    keep(kind="field", parent=alarm.name, name="DELAYED", data_type="boolean", stats={})
    keep(kind="field", parent=alarm.name, name="CRASHED", data_type="keyword", stats={"values": ["Y", "N"], "cardinality": 2})
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    kpis._BOOK.clear()
    ix = finder.index()
    for name in (http.name, grid.name, level.name, twin.name):
        ix.place_boost[ix.place_at[(data.source, "metric", name)]] = 1.5
    yield data
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(made)).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    kpis._BOOK.clear()


def test_the_book_holds_what_says_by_itself_that_it_went_wrong(more):
    from supagent.light import kpis

    some = {k.name: k for k in kpis.book({more.source}, NOW)}
    assert {"parcel-runs: FAILED", "portal_requests_total: code 500 / 503", "grid_tasks_total: status failed", "grid_tasks_total: status late"} <= set(some), sorted(some)
    assert some["portal_requests_total: code 500 / 503"].measure[2]["only"] == [["code", "=", ["500", "503"]]] and some["portal_requests_total: code 500 / 503"].split == "application"
    assert some["grid_tasks_total: status late"].kind == "late" and some["parcel-alarms: CRASHED"].measure[2]["only"] == [["CRASHED", "=", ["Y"]]] and some["parcel-alarms: DELAYED"].kind == "late"
    text = " ".join(some)
    assert "exporter_scrapes" not in text and "portal_sessions" not in text and "parcel_runs_total" not in text and "archive" not in text      # not shown, a level, said by the index, ended
    assert [k.kind for k in kpis.chosen({more.source}, NOW, "wrong", "what is late?")] and {k.kind for k in kpis.chosen({more.source}, NOW, "wrong", "what is late?")} == {"late"}
    assert {k.kind for k in kpis.chosen({more.source}, NOW, "wrong", "what failed?")} == {"failed"} and "" in {k.kind for k in kpis.chosen({more.source}, NOW, "changed")}


def test_the_book_is_kept_and_does_not_grow(more):
    from supagent.light import kpis

    for n in range(25):
        kpis.book({more.source}, NOW + n * DAY)
    assert len(kpis._BOOK) <= 21 and kpis.book({more.source}, NOW) is kpis.book({more.source}, NOW)


@pytest.fixture()
def play(data, monkeypatch):  # noqa: F811
    from supagent.light import kpis
    from supagent.light import measures as M

    def go(asks, names, each, hows=None, french=False, **kw):
        left = list(each)
        monkeypatch.setattr(M, "read_each", lambda _u, items, _s: [left.pop(0) if left else reading(status="empty") for _x in items])
        p = plan_(asks, french=french, **kw)
        p.names = list(names)
        hows = hows or [{"split": "ROBOT"} for _n in names]
        return kpis.read("admin", [(data.index.id, [], {"agg": "count", "only": [], **h}) for h in hows], p, shared(), 20.0)
    return go


def line(r, *usual):
    for x, u in zip(r.lines, usual):
        x.usual = u
    return r


def test_what_is_above_its_usual_comes_first(play):
    found = play("wrong", ["runs: FAILED", "alarms: CRASHED", "tickets: LATE"], [line(reading({"robot-1": 60.0, "robot-2": 40.0, "None": 5.0}), 20.0, 10.0, 0.0), line(reading({"a": 10.0}), 10.0), reading({}, zero=True)])
    assert found.text.startswith("**runs: FAILED 105 (usually 30)** is above its usual") and "the other 2 figures are not" in found.text and "robot-1 60, robot-2 40" in found.text, found.text
    assert "None 5" not in found.text and "None: tickets: LATE." in found.text and not found.partly
    found = play("wrong", ["a", "b"], [line(reading({"x": 60.0}), 2.0), line(reading({"y": 50.0}), 2.0)], french=True)
    assert found.text.startswith("**2 chiffres sur 2 sont au-dessus de l\u2019habituel**"), found.text
    found = play("wrong", ["a"], [line(reading({"x": 60.0}), 2.0)])
    assert "the other" not in found.text


def test_nothing_went_wrong_is_of_what_was_read(play):
    found = play("wrong", ["a", "b", "c"], [reading({}, zero=True), reading({}, status="late", reason="its server did not answer in time"), reading({}, status="stale", reason="its records end on 2026-09-01")])
    first, _empty, second = found.text.split("\n")[:3]
    assert first.startswith("**Nothing went wrong** in the 1 figures") and second.startswith("**2 of 3 figures could not be read**") and "its server did not answer in time" in second and found.partly, found.text
    found = play("wrong", ["a", "b"], [line(reading({"x": 10.0}), 10.0), reading({}, status="empty")])
    assert found.text.startswith("**Nothing is above its usual**") and not found.partly


def test_the_servers_that_do_not_answer_are_counted(play):
    found = play("wrong", ["down"], [reading({"srv-1": 0.0, "srv-2": 1.0, "srv-3": 0.4})], hows=[{"split": "", "limit": ["<", 1.0, "@down"]}])
    assert "servers that did not answer" in found.text and "srv-1, srv-3" in found.text and "| 2 |" in found.text, found.text
    found = play("wrong", ["down"], [reading({}, status="late", reason="its server did not answer in time")], hows=[{"split": "", "limit": ["<", 1.0, "@down"]}], french=True)
    assert "n\u2019ont pas pu \u00eatre lus" in found.text


def test_what_changed_since_another_day(play):
    from supagent.light.window import Window

    other = Window(NOW - 2 * DAY, NOW - DAY, "Wednesday")
    found = play("changed", ["runs", "tickets", "alarms", "gone"], [reading({"": 200.0}), reading({"": 50.0}), reading({"": 12.0}), reading({"": 3.0}), reading({"": 100.0}), reading({"": 50.0}), reading({}, zero=True), reading(status="late")], other=other)
    assert found.text.startswith("**2 of the 3 figures moved** between Wednesday and last 24 hours."), found.text
    assert "| runs | 200 | 100 | +100% |" in found.text and "| alarms | 12 | 0 | +12 |" in found.text and "About the same: tickets 50 (=)" in found.text, found.text


def test_the_usual_of_a_count_is_of_the_weeks_that_were_kept(ctx):
    from supagent.light import kpis
    from supagent.light.window import Window

    w = Window(NOW - DAY, NOW, "last 24 hours")
    weeks = reading({f"{(NOW - dt.timedelta(days=7 * k, hours=3)):%Y-%m-%d %H:%M}": 10.0 * k for k in (1, 2, 3, 4)})
    assert kpis._usual(weeks, w, "") == 25.0
    assert kpis._usual(weeks, w, f"{NOW - 10 * DAY:%Y-%m-%d %H:%M}") is None and kpis._usual(reading(status="late"), w, "") is None
    assert kpis._few(0.6667, False) == "0.7" and kpis._few(41.8, False) == "42" and kpis._change(110.0, 100.0, True) == "+10%"
