"""(0.19.0) The operations of light.ops on sources that are played: a forecast, the last time of a metric, the causes, the names that are missing. What each one
says when all goes well, and when its source has nothing, is late or refuses."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data  # noqa: F401
from tests.test_light_mode import NOW, light  # noqa: F401

DAY = dt.timedelta(days=1)


def plan_(asks, name="failed runs", french=False, **kw):
    from supagent.light import several

    p = several.Plan([name], "", [], asks=asks, **kw)
    p.french = french
    return p


def reading(every=None, status="ok", unit=None, **kw):
    from supagent.light.reading import Line, Reading

    r = Reading(system="metric", board="", board_title="", title="runs", status=status, unit=unit, every=dict(every or {}), full=True, **kw)
    r.lines = [Line(name=k, value=v) for k, v in r.every.items()]
    return r


def shared(w=None, **kw):
    from supagent.light.reading import Shared
    from supagent.light.window import Window

    return Shared(w or Window(NOW - DAY, NOW, "last 24 hours"), NOW, **kw)


@pytest.fixture()
def play(data, monkeypatch):  # noqa: F811
    """read(asks, ...) with what the sources give: `each`: of measures.read_each, in turn; `works`: of measures.together, in turn."""
    from supagent.light import measures as M
    from supagent.light import ops

    def go(asks, q="", each=(), works=(), measure=None, w=None, **kw):
        each, works, asked = list(each), list(works), []

        def read_each(_user, items, _seconds):
            asked.append(items)
            return [each.pop(0) if each else reading(status="empty") for _x in items]
        monkeypatch.setattr(M, "read_each", read_each)
        monkeypatch.setattr(M, "together", lambda _user, items, _seconds: [works.pop(0) if works else ("runs", None, None) for _x in items])
        found = ops.read("admin", [measure or (data.index.id, ["ROBOT"], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]]})], plan_(asks, **kw), shared(w), 20.0, q)
        return found, asked
    return go


def days(*values, back=0):
    """{"2026-09-24": v...}: the last one is of today less `back` days."""
    return {f"{NOW.date() - (len(values) - 1 - i + back) * DAY:%Y-%m-%d}": float(v) for i, v in enumerate(values)}


# ---- the last time
def test_the_last_time_of_a_metric_is_its_last_hour(play, data):  # noqa: F811
    some, every = reading(days(5, 0, 7, 0)), reading(days(9, 9, 9, 9))
    at = NOW.date() - DAY
    hours = reading({f"{at:%Y-%m-%d} 04:00": 3.0, f"{at:%Y-%m-%d} 09:00": 0.0})
    hours.every = {f"{at:%Y-%m-%d}T04:00:00": 3.0, f"{at:%Y-%m-%d}T09:00:00": 0.0}
    found, _a = play("last_time", each=[some, every, hours], measure=(data.metric.id, [], {"agg": "sum", "only": []}))
    assert f"**The last time: {at:%a %d/%m/%Y}, between 04:00 and 05:00**. 7 that day." == found.text
    found, _a = play("last_time", each=[some, every, reading(status="late")], measure=(data.metric.id, [], {"agg": "sum", "only": []}), french=True)
    assert "La derni\u00e8re fois" in found.text and "entre 00:00 et 00:00" in found.text      # (its hours did not come: the day alone)


def test_the_last_time_when_there_is_none_or_it_was_not_read(play, data):  # noqa: F811
    how = (data.metric.id, [], {"agg": "sum", "only": []})
    found, _a = play("last_time", each=[reading({}, status="empty"), reading(days(9, 9, 9))], measure=how)
    assert found.text.startswith("**None**: no failed runs in what is kept, since")
    found, _a = play("last_time", each=[reading({}, status="late", reason="its server did not answer in time"), reading(days(9, 9))], measure=how)
    assert "its server did not answer in time" in found.text


def test_the_last_time_of_each_name_leaves_out_the_records_without_one(play):
    got = {"None": (NOW - 3 * DAY, NOW, 4), "robot-1": (NOW - 3 * DAY, NOW - dt.timedelta(minutes=50), 2), "robot-2": (NOW - 3 * DAY, NOW - dt.timedelta(hours=5), 1)}
    found, _a = play("last_time", works=[("parcel-runs", got, None)])
    assert "The last one is of robot-1" in found.text and "50 minutes ago" in found.text and "None" not in found.text and "| robot-2 |" in found.text


# ---- since when
def test_since_when_was_not_read_or_never(play):
    found, _a = play("since_when", each=[reading({}, status="late", reason="its server did not answer in time"), reading(days(9, 9))])
    assert "its server did not answer in time" in found.text
    found, _a = play("since_when", each=[reading({}, status="empty"), reading(days(9, 9, 9))], french=True)
    assert found.text.startswith("**Aucun** : pas de failed runs")


def test_a_longer_time_that_does_not_come_leaves_the_month(play):
    whole = days(*[3] * 40)
    found, asked = play("since_when", each=[reading(whole), reading(whole), reading(status="late"), reading(status="late")])
    assert "Since the oldest record that is kept" in found.text and len(asked) == 2 and "The level has not changed" in found.text


# ---- several times, missing
def test_nothing_that_names_them(play, data):  # noqa: F811
    for asks in ("repeated", "stopped"):
        assert play(asks, measure=(data.index.id, [], {"agg": "count", "only": []}))[0] is None
    assert play("figures")[0] is None


def test_several_times_was_not_read_or_none(play):
    found, _a = play("repeated", each=[reading({}, status="late", reason="its server did not answer in time")])
    assert "its server did not answer in time" in found.text
    found, _a = play("repeated", each=[reading({}, status="empty")])
    assert found.text == "**None**: no failed runs, last 24 hours."
    found, _a = play("repeated", each=[reading({"None": 9.0})])
    assert found.text == "**None**: no failed runs, last 24 hours."
    found, _a = play("repeated", each=[reading({f"robot-{n}": 3.0 + n for n in range(30)})], times=3)
    assert found.text.startswith("**30** of 30 robots with failed runs, last 24 hours, have **at least 3**.") and " more." in found.text and len(found.table["rows"]) == 30


@pytest.mark.parametrize("word, n, said", [("robot", 2, "robots"), ("robot", 1, "robot"), ("application", 0, "applications"), ("category", 3, "categories"), ("day", 2, "days"), ("status", 2, "statuses"), ("class", 2, "classes"),
                                           ("box", 2, "boxes"), ("batch", 2, "batches"), ("servers", 2, "servers"), ("", 2, "")])
def test_the_things_in_the_plural(word, n, said):
    from supagent.light.ops import _many

    assert _many(word, n) == said


def test_the_names_that_are_missing(play):
    now = reading({"robot-1": 4.0})
    week = [reading({"robot-1": 4.0, "robot-2": 3.0, "None": 8.0, **({"robot-9": 1.0} if n == 0 else {})}) for n in range(7)]
    found, asked = play("stopped", each=[now, *week])
    assert found.text.startswith("**1** robot with no failed runs, last 24 hours") and "**robot-2**" in found.text and "None" not in found.text, found.text
    assert "robot-9" in found.text and len(asked[0]) == 8                 # (seen one day of seven: said apart)
    found, _a = play("stopped", each=[reading({}, status="late", reason="its server did not answer in time"), *week])
    assert "its server did not answer in time" in found.text
    found, _a = play("stopped", each=[now, *[reading({}, status="empty") for _n in range(7)]])
    assert found.text == "**None**: no failed runs, last 24 hours."


def test_missing_over_a_week_and_against_another_date(play):
    from supagent.light.window import Window

    week = Window(NOW - 7 * DAY, NOW, "last 7 days")
    found, asked = play("stopped", each=[reading({"robot-1": 4.0}), reading({"robot-1": 4.0, "robot-2": 1.0}), reading({"robot-2": 1.0}), reading({"robot-2": 1.0})], w=week)
    assert "**robot-2**" in found.text and [x[3].window.start for x in asked[0]][1] == NOW - 14 * DAY
    before = Window(NOW - 2 * DAY, NOW - DAY, "Tuesday")
    found, asked = play("stopped", each=[reading({"robot-1": 4.0}), reading({"robot-1": 4.0, "robot-2": 1.0})], other=before)
    assert "though they had some Tuesday: **robot-2**" in found.text and len(asked[0]) == 2


# ---- the forecast
def level(some, unit="percent", ends=None):
    return ("disk", (reading({}, unit=unit), some, ends or {}), None)


DISK = {"agg": "avg", "only": []}


def test_when_it_is_full(play, data):  # noqa: F811
    how = (data.metric.id, ["host"], DISK)
    found, _a = play("forecast", "when will the disks be full?", works=[level({"srv-1": (90.0, 2.0), "srv-2": (100.0, 0.0), "srv-3": (20.0, -0.1), "srv-4": (50.0, 0.2)})], measure=how, name="disk usage")
    text = found.text
    assert "**srv-2**" in text.split("\n")[0] and "**srv-1**" in text and "in about **5 days**" in text and text.index("| srv-2 |") < text.index("| srv-1 |") < text.index("| srv-4 |") < text.index("| srv-3 |"), text
    assert "+2.00 pts" in text and "-0.10 pts" in text
    found, _a = play("forecast", "quand le disque sera-t-il plein ?", works=[level({"srv-1": (0.99, 0.01)}, "percentunit")], measure=how, name="disque", french=True)
    assert "dans environ **1 jour**" in found.text, found.text


def test_it_is_not_full_soon(play, data):  # noqa: F811
    how = (data.metric.id, [], DISK)
    found, _a = play("forecast", "will the disk be full this week?", works=[level({"srv-1": (40.0, 0.0), "srv-2": (30.0, -1.0)})], measure=how, name="disk usage")
    assert "this week" in found.text and "**srv-1**" in found.text and "40%" in found.text, found.text
    found, _a = play("forecast", "when will the queue reach 1000?", works=[level({"q1": (400.0, 100.0)}, None)], measure=how, name="queue")
    assert "in about **6 days**" in found.text and "+100" in found.text, found.text
    found, _a = play("forecast", "how will the queue evolve?", works=[level({"q1": (400.0, 100.0), "q2": (5.0, 0.0)}, None)], measure=how, name="queue")
    assert "**q1**" in found.text and "400" in found.text, found.text      # (nothing says how much is full: the highest one)


def test_what_is_left_ends_at_zero(play, data):  # noqa: F811
    """Free space has no maximum to know: it is empty at zero, the first one to be is the one that falls the fastest for what it has."""
    how = (data.metric.id, [], {"agg": "min", "only": []})
    found, _a = play("forecast", "which disks will be full?", works=[level({"srv-1": (100.0, -10.0), "srv-2": (500.0, -1.0), "srv-3": (50.0, 2.0)}, "bytes")], measure=how, name="free disk")
    assert "**1 will reach 0" in found.text and "**srv-1**" in found.text and "10 days" in found.text and "\u221210" in found.text, found.text
    found, _a = play("forecast", "which disks will be full?", works=[level({"srv-1": (100.0, 0.0), "srv-3": (50.0, 2.0)}, "bytes")], measure=how, name="free disk")
    assert "None falls fast enough" in found.text and "The lowest now: **srv-3**" in found.text, found.text


def test_a_disk_that_was_nearly_full_one_night(play, data):  # noqa: F811
    """Seen: 3 GiB left for six hours of the last night, and "None will reach 0 B" said nothing of it."""
    left = (data.metric.id, [], {"agg": "min", "only": []})
    found, _a = play("forecast", "when will the disk be full?", works=[level({"total": (50.0, 0.0)}, "bytes", {"total": (3.0, 90.0)})], measure=left, name="free disk")
    assert "**None will reach 0" in found.text and "already close to it in these 7 days: **free disk** 3" in found.text and "total" not in found.text, found.text
    used = (data.metric.id, [], DISK)
    found, _a = play("forecast", "quand le disque sera-t-il plein ?", works=[level({"srv-1": (75.0, 0.0)}, ends={"srv-1": (60.0, 98.5)})], measure=used, name="disque", french=True)
    assert "d\u00e9j\u00e0 \u00e9t\u00e9 proche" in found.text and "98,5" in found.text, found.text
    found, _a = play("forecast", "when will the disk be full?", works=[level({"srv-1": (75.0, 0.0)}, ends={"srv-1": (60.0, 80.0)})], measure=used, name="disk usage")
    assert "already close" not in found.text, found.text


def test_a_forecast_that_was_not_read(play, data):  # noqa: F811
    how = (data.metric.id, [], DISK)
    for work, said in ((("disk", None, None), "its server did not answer in time"), (("disk", None, ValueError("bad gateway")), "bad gateway")):
        found, _a = play("forecast", "when is the disk full?", works=[work], measure=how, name="disk usage")
        assert said in found.text
    found, _a = play("forecast", "when is the disk full?", works=[level({})], measure=how, name="disk usage")
    assert "No data in this period" in found.text or "no data" in found.text.lower()
    assert play("forecast", "when is it full?", measure=(987654321, [], DISK))[0] is None


def test_the_forecast_of_a_resource_reads_each_disk(play, data, monkeypatch):  # noqa: F811
    from supagent.light import measures as M

    monkeypatch.setattr(M, "_labels_of", lambda o: ["instance", "mountpoint", "host"])
    found, _a = play("forecast", "when will the disk of srv-1 be full?", works=[level({"srv-1, /data": (0.80, 0.02), "srv-1, /": (0.30, 0.0)}, "percentunit")],
                     measure=(data.metric.id, [], {"agg": "resource", "resource": "disk", "way": 0, "free": True, "only": []}), name="Disk usage")
    assert "**srv-1, /data**" in found.text and "in about **10 days**" in found.text, found.text


def test_the_records_of_an_index_follow_a_line(play):
    up = days(*range(10, 130, 10), back=1)
    found, _a = play("forecast", "when will the failed runs reach 200?", each=[reading(up), reading(up)])
    assert "in about **8 days**" in found.text and "+10" in found.text, found.text
    found, _a = play("forecast", "when will the failed runs reach 100?", each=[reading(up), reading(up)])
    assert "**failed runs**, 120" in found.text
    flat = days(*[10] * 9, back=1)
    found, _a = play("forecast", "will the failed runs exceed 500?", each=[reading(flat), reading(flat)])
    assert "500" in found.text and "Now: 10" in found.text, found.text
    found, _a = play("forecast", "how will the failed runs evolve?", each=[reading(up), reading(up)])
    assert "120" in found.text
    few = days(1, 2, back=1)
    assert play("forecast", "when will they reach 5?", each=[reading(few), reading(few)])[0] is None


@pytest.mark.parametrize("q, said, days_", [("full today?", "today", 1), ("full tomorrow?", "tomorrow", 2), ("full this week?", "this week", 7), ("full next week?", "next week", 14), ("full this month?", "this month", 31), ("full in 10 days?", "", 10),
                                            ("full within 2 weeks?", "", 14), ("plein d'ici 2 mois ?", "", 61), ("when is it full?", None, 0)])
def test_until_when_the_question_looks(q, said, days_):
    from supagent.light.ops import horizon

    n, told = horizon(q, NOW, False)
    assert (n, told) == (0.0, "") if said is None else 0 < n <= days_ + 1 and said in told, (n, told)


# ---- why
def test_the_fields_that_say_a_cause(play, data):  # noqa: F811
    from supagent.light import ops

    causes, _places, _message = ops.fields_of(data.index.id, {"status"})
    assert causes == ["ERROR_CATEGORY"] and not ops.fields_of(data.index.id, {"status", "error_category"})[0]


def test_how_long_ago():
    from supagent.light.ops import ago

    assert [ago(dt.timedelta(minutes=m), False) for m in (5, 300, 5 * 1440)] == ["5 minutes", "5 hours", "5 days"]
    assert ago(dt.timedelta(minutes=300), True) == "5 heures" and ago(dt.timedelta(minutes=-3), False) == "0 minutes"


# ---- why: what stands out in what was read, in the order of what it explains
def against(every, usual, **kw):
    r = reading(every, **kw)
    for x in r.lines:
        x.usual = usual.get(x.name)
    return r


@pytest.fixture()
def play_why(play, monkeypatch):
    from supagent.light import ops

    monkeypatch.setattr(ops, "fields_of", lambda ident, taken: (["ERROR_CATEGORY"], ["ZONE", "ROBOT"], ""))
    return play


def _why(play, whole=(100, 100), cause=None, zone=None, robot=None, rates=(None, None, None), message=None, french=False):
    """The readings in the order they are asked: the total, the cause, the places, the rate of each place and of all, the messages."""
    even = {"a": 50.0, "b": 50.0}
    r = against({"total": float(whole[0])}, {"total": float(whole[1])})
    each = [r, against(cause or even, {}), against(*(zone or (even, {}))), against(*(robot or (even, {}))), *(reading(x or {"": 10.0}) for x in rates), *([reading(message)] if message else [])]
    return play("why", each=each, french=french)[0].text


def test_why_a_name_that_rose_while_the_total_did_not(play_why):
    text = _why(play_why, robot=({"robot-3": 60.0, "robot-1": 40.0}, {"robot-3": 10.0, "robot-1": 90.0}))
    assert text.startswith("**100** failed runs, last 24 hours; usually 100: nothing unusual.") and "**What stands out**: robot **robot-3**, 60 instead of about 10" in text, text


def test_why_most_of_them_have_one_cause(play_why):
    text = _why(play_why, cause={"JAM": 80.0, "BATTERY": 20.0})
    assert "**What stands out**: error category **JAM** has 80% of them" in text and "- **Error category**: JAM 80 (80%), BATTERY 20 (20%)" in text, text


def test_why_one_place_fails_more_often_than_the_others(play_why):
    text = _why(play_why, zone=({"NORTH": 50.0, "SOUTH": 50.0}, {}), rates=({"NORTH": 40.0, "SOUTH": 6.0}, None, {"": 10.0}))
    assert "**What stands out**" in text and "**NORTH**" in text and "40%" in text and "10%" in text, text


def test_why_nothing_stands_out_is_said(play_why):
    text = _why(play_why)
    assert "**What stands out**" not in text and "- **Error category**: a 50 (50%), b 50 (50%)" in text and "spread" in text, text


def test_why_with_the_messages_that_come_back(play, data, monkeypatch):  # noqa: F811
    from supagent.light import ops

    monkeypatch.setattr(ops, "fields_of", lambda ident, taken: (["ERROR_CATEGORY"], ["ZONE", "ROBOT"], "ERROR_MESSAGE"))
    text = _why(play, message={"Disk full on /data": 40.0, "Time out": 30.0, "None": 20.0, "x": 1.0})
    assert "- **Error message**: \u201cDisk full on /data\u201d 40; \u201cTime out\u201d 30" in text and "None" not in text, text


def test_the_fields_that_say_a_cause_a_place_and_the_messages(data):  # noqa: F811
    from superset.extensions import db

    from supagent.light import ops
    from supagent.models import KObject

    more = [KObject(source_id=data.source, kind="field", parent="parcel-runs", name=n, data_type="keyword", stats={"cardinality": many}) for n, many in (
        ("ERROR_MESSAGE", 4000), ("SERVER", 3), ("HOST", 9), ("FAILURE_CODE", 12), ("EXIT_REASON", 900))]      # (SERVER and HOST: one kind, one of them)
    db.session.add_all(more)
    db.session.commit()
    try:
        causes, places, message = ops.fields_of(data.index.id, {"status"})
        assert causes == ["ERROR_CATEGORY", "FAILURE_CODE"] and places == ["SERVER"] and message in ("ERROR_MESSAGE", "EXIT_REASON") and ops.fields_of(-1, set()) == ([], [], "")
        assert ops.fields_of(data.index.id, {"server"})[1] == ["HOST"]
    finally:
        for o in more:
            db.session.delete(o)
        db.session.commit()


@pytest.mark.parametrize("name,only,called", [("robot errors", [], "robot errors"), ("error category", [], "error category"), ("", [], "records"),
                                              ("error category", [["STATUS", "=", ["FAILED"]]], "failed parcel-runs"), ("reason", [["DURATION_S", ">", ["100"]]], "DURATION_S > 100")])
def test_records_are_called_by_what_they_are(data, name, only, called):  # noqa: F811
    from supagent.light import ops

    assert ops._called(name, (data.index.id, [], {"agg": "count", "only": only})) == called


# ---- how two things are linked
def test_two_things_never_seen_together_but_with_a_third(monkeypatch):
    from supagent.light import entities as E

    def one(title, ref, *names):
        return {"type": "value", "title": title, "ref": ref, "kind_ref": "k", "groups": [{"kind": "servers", "label": "Servers", "items": [{"ref": f"servers/{n}", "name": n} for n in names]}]}
    page = {"a": one("JOB_A", "jobs/a", "srv-1", "srv-2"), "b": one("JOB_B", "jobs/b", "srv-2"), "c": one("JOB_C", "jobs/c", "srv-9")}
    monkeypatch.setattr(E, "about", lambda x, user: page.get(x))
    got = E.between("a", "b", "admin")
    assert got["found"] and not got["direct"] and got["text"] == "JOB_A and JOB_B are not seen together in one source; both go with servers srv-2."
    assert E.between("a", "c", "admin")["text"] == "Nothing read links JOB_A and JOB_C." and "not a value the map knows" in E.between("a", "zz", "admin")["text"]


# ---- figures of a metric, as Prometheus is asked
class Metrics:
    """A Prometheus that answers each query with `give(expr, moment)`: {labels as "k=v": value}."""
    def __init__(self, give):
        import types

        self.asked, self.give, self.client, self.closed = [], give, self, 0
        self.zone = types.SimpleNamespace(utc_ms=lambda d: int(d.timestamp() * 1000))

    def query(self, expr, ms):
        import types

        self.asked.append(expr)
        return [types.SimpleNamespace(labels=dict(x.split("=") for x in k.split(",") if x), points=[(ms, v)]) for k, v in self.give(expr, ms).items()]

    def query_range(self, expr, a, b, step):
        import types

        self.asked.append(f"RANGE {expr}")
        by = {}
        for ms in range(a, b + 1, step):
            for k, v in self.give(expr, ms).items():
                by.setdefault(k, []).append((ms, v))
        return [types.SimpleNamespace(labels=dict(x.split("=") for x in k.split(",") if x), points=p) for k, p in by.items()]

    def close(self):
        self.closed += 1


@pytest.fixture()
def pool(data, monkeypatch):  # noqa: F811
    """Two levels of the same thing: what a pool uses and what it may use."""
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.models import KObject

    made = [KObject(source_id=data.source, kind="metric", name=n, metric_type="gauge", stats={"series": 2}) for n in ("zq_pool_used_bytes", "zq_pool_max_bytes")]
    made += [KObject(source_id=data.source, kind="label", parent=m.name, name="pool", stats={"values": ["p1", "p2"], "cardinality": 2}) for m in made]
    db.session.add_all(made)
    db.session.commit()

    def use(give):
        conn = Metrics(give)
        monkeypatch.setattr(tools, "_promagg_connection", lambda d: conn)
        return conn
    yield made[0], use
    for o in made:
        db.session.delete(o)
    db.session.commit()


def test_when_it_runs_out_the_metric_beside_it_says_how_many_there_are(pool):
    """Seen: "will we run out of licences?": "I do not know the limit of tokens in use", the limit was the answer before."""
    from superset.extensions import db

    from supagent.light import ops, several
    from supagent.models import KObject

    used, use = pool
    conn = use(lambda expr, ms: {"pool=p1": 90.0 - 2.0 * (NOW.timestamp() * 1000 - ms) / 86400000} if "/" in expr else {"pool=p1": 500.0})
    plan = lambda french=False: several.Plan(["pool in use"], asks="forecast", french=french)  # noqa: E731
    found = ops.forecast("admin", (used.id, ["pool"], {"agg": "avg", "only": []}), plan(), shared(), 20, "will we run out?")
    assert "**p1**" in found.text and "5 days" in found.text and "I do not know the limit" not in found.text, found.text
    assert any("zq_pool_used_bytes) / sum by (pool) (zq_pool_max_bytes)" in x for x in conn.asked)
    assert ops.capacity_of(used).name == "zq_pool_max_bytes" and ops.capacity_of(ops.capacity_of(used)) is None
    peak = KObject(source_id=used.source_id, kind="metric", name="zq_pool_max_usage_bytes", metric_type="gauge", stats={"series": 2})      # a peak is no limit
    twice = KObject(source_id=used.source_id, kind="metric", name="zq_pool_limit_bytes", metric_type="gauge", stats={"series": 2})
    db.session.add(peak)
    db.session.commit()
    assert ops.capacity_of(used).name == "zq_pool_max_bytes"
    db.session.add(twice)
    db.session.commit()
    try:
        assert ops.capacity_of(used) is None                   # which of the two, nobody says
        said = ops.forecast("admin", (used.id, ["pool"], {"agg": "avg", "only": []}), plan(), shared(), 20, "will we run out?")
        assert "I do not know the limit" in said.text
    finally:
        db.session.delete(peak)
        db.session.delete(twice)
        db.session.commit()


def test_as_many_of_the_first_figure_are_ordered_by_the_next(app):
    from supagent.light import several

    c = [several.Column("batch failures", None, True, {"a": 3.0, "b": 0.0, "c": 0.0}, None, {}), several.Column("errors", None, True, {"a": 1.0, "b": 2.0, "c": 9.0}, None, {})]
    names = {k: k.upper() for k in "abc"}
    assert several.ranked(c, names, several.Plan(["batch failures", "errors"], by="DESK"), "compare") == ["a", "c", "b"]
    assert several.ranked(c, names, several.Plan(["batch failures", "errors"], by="DESK", lowest=True), "the least")[-1] == "a"


def test_what_is_used_of_a_capacity_is_one_figure(pool):
    from supagent.light import measures as M

    used, use = pool
    conn = use(lambda expr, ms: {"pool=p1": 92.0, "pool=p2": 40.0})
    how = {"agg": "usage", "of": "zq_pool_max_bytes", "labels": ["pool"], "title": "pool in use", "only": []}
    r = M.read_metric(used, shared(), ["pool"], how, usual=False)
    assert r.every == {"p1": 92.0, "p2": 40.0} and r.unit == "percent" and r.title.startswith("pool in use") and conn.closed == 1
    assert any("100 * sum by (pool) (zq_pool_used_bytes) / sum by (pool) (zq_pool_max_bytes)" in x for x in conn.asked), conn.asked


def test_a_level_and_its_pace(pool):
    from supagent.light import measures as M

    used, use = pool
    ago = lambda ms: (NOW.timestamp() * 1000 - ms) / 86400000  # noqa: E731
    conn = use(lambda expr, ms: {"pool=p1": 480.0 - 86.4 * ago(ms), "pool=p2": float("nan")} if expr.startswith("avg_over_time(") else
               {"pool=p1": 990.0 if expr.startswith("max") else 100.0} if "_over_time(" in expr else {"pool=p1": 500.0, "pool=p2": 40.0})
    r, got, ends = M.ahead(used, shared(), ["pool"], {"agg": "avg", "only": []})
    assert got == {"p1": (500.0, pytest.approx(86.4)), "p2": (40.0, 0.0)} and ends == {"p1": (100.0, 990.0)}
    assert r.query.startswith("avg_over_time((") and r.query.endswith("[1d:1h])") and conn.closed == 1


@pytest.mark.parametrize("days,slope,level_", [
    ([5, 5, 5, 5, 5, 5, 20], 0, 5),                            # one bad night is no trend
    ([5, 5, 20, 5, 5, 5, 5], 0, 5), ([1, 2, 3, 4, 5, 6, 7], 1, 7), ([7, 6, 5, 4], -1, 4), ([3], 0, 3), ([], 0, 0)])
def test_the_pace_of_some_days(days, slope, level_):
    from supagent.light import measures as M

    assert M.pace([float(x) for x in days]) == (slope, level_)


def test_a_metric_day_by_day_is_one_query_and_one_for_each_cut_day(pool):
    from supagent.light import measures as M
    from supagent.light.window import Window

    used, use = pool
    conn = use(lambda expr, ms: {"": 5.0})
    midnight = dt.datetime.combine(NOW.date(), dt.time())
    r = M.read_metric(used, shared(Window(midnight - 5 * DAY + dt.timedelta(hours=6), NOW, "since then")), ["@day"], {"agg": "avg", "only": []}, usual=False)
    assert len(r.lines) == 6 and {x.value for x in r.lines} == {5.0}
    assert sum(x.startswith("RANGE ") for x in conn.asked) == 1 and len(conn.asked) == 3, conn.asked            # four whole days at once; the first and today, cut, one each


@pytest.mark.parametrize("may", [True, False])
def test_a_metric_of_a_database_one_may_not_query(pool, monkeypatch, may):
    from supagent.light import measures as M

    used, use = pool
    conn = use(lambda expr, ms: {"": 5.0})
    monkeypatch.setattr("supagent.security.can_use_database", lambda d: may)
    r = M.read_metric(used, shared(), [], {"agg": "avg", "only": []}, usual=False)
    level, got, _ends = M.ahead(used, shared(), [], {"agg": "avg", "only": []})
    assert (r.status, bool(conn.asked), bool(got)) == (("ok", True, True) if may else ("skipped", False, False)) and (may or r.reason == level.reason == "you may not query its database")


@pytest.mark.parametrize("q,formulas,used_of", [
    ("the peak of the pool usage yesterday", [("pool usage", "A / B * 100")], True),       # the peak of the share: one figure, true at each moment
    ("pool usage in % yesterday", [], True),
    ("used and total bytes of the pool in % yesterday", [("share", "A / B * 100")], False),   # a plain share keeps its columns
    ("bytes of the pools yesterday", [], False)])                                          # no share asked
def test_used_and_capacity_become_one_figure(pool, q, formulas, used_of):
    from superset.extensions import db

    from supagent.light import asking, several
    from supagent.models import KObject

    used, _use = pool
    most = db.session.query(KObject).filter_by(kind="metric", name="zq_pool_max_bytes").one()
    a, b = (asking._card(k, o, set(), [], set(), set()) for k, o in (("S1", used), ("S2", most)))
    plan = several.Plan(names=["pool used", "pool max"], formulas=list(formulas))
    measures = [((used.id, ["pool"], {"agg": "avg", "only": [], "part": []}), a), ((most.id, ["pool"], {"agg": "avg", "only": [], "part": []}), b)]
    got, plan = several._used_of(measures, plan, q)
    if not used_of:
        assert got == measures and plan.formulas == formulas
        return
    (ident, by, how), card = got[0]
    assert len(got) == 1 and ident == used.id and by == ["pool"] and card is a
    assert how["agg"] == "usage" and how["of"] == "zq_pool_max_bytes" and how["labels"] == ["pool"] and not plan.formulas
    assert plan.names == ["pool usage" if formulas else "pool used"]


def test_no_failed_one_is_zero_not_silence(data, monkeypatch):  # noqa: F811
    """A counter that exists, with no series of the failed ones: 0, said as such; a metric that is not there at all is no 0."""
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.light import measures as M
    from supagent.models import KObject

    made = [KObject(source_id=data.source, kind="metric", name="zq_jobs_total", metric_type="counter", stats={"series": 4}),
            KObject(source_id=data.source, kind="label", parent="zq_jobs_total", name="status", stats={"values": ["ok", "failed"], "cardinality": 2})]
    db.session.add_all(made)
    db.session.commit()
    there = [True]
    conn = Metrics(lambda expr, ms: {"": 4.0} if expr.startswith("count(") and there[0] else {})
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: conn)
    how = {"agg": "count", "only": [["status", "=", ["failed"]]], "part": []}
    r = M.read_metric(made[0], shared(), [], how, usual=False)
    assert r.zero and r.every == {"": 0.0} and [x.value for x in r.lines] == [0.0], (r.status, r.reason, conn.asked)
    there[0] = False
    r = M.read_metric(made[0], shared(), [], how, usual=False)
    assert not r.zero and not r.every, (r.status, r.reason)


# ---- (0.19.0) since when, of a level: it is there every day, it left its usual at a moment
def hours(level, odd=None, days_=14):
    """{hour: value} up to NOW: `level(at)`, and `odd` {hours before now: value}."""
    now = NOW.replace(minute=0, second=0, microsecond=0)
    out = {}
    for n in range(days_ * 24, -1, -1):
        at = now - n * dt.timedelta(hours=1)
        out[f"{at:%Y-%m-%dT%H:%M:%S}"] = float((odd or {}).get(n, level(at)))
    return out


def test_since_when_of_a_level_is_when_it_left_its_usual(play, data):  # noqa: F811
    from supagent.light.ops import day_of

    how = (data.metric.id, [], {"agg": "max", "only": []})
    usual = lambda at: 90.0 if at.hour == 5 else 6.0 + at.hour % 3 * 0.1      # noqa: E731   (a peak every night at 05:00 is usual)
    at = lambda n: day_of(NOW.replace(minute=0, second=0, microsecond=0) - n * dt.timedelta(hours=1), False, True)      # noqa: E731
    now = NOW.replace(minute=0, second=0, microsecond=0)
    calm = [n for n in range(3, 20) if (now - n * dt.timedelta(hours=1)).hour not in (4, 5, 6)]
    found, _a = play("since_when", each=[reading(hours(usual, {n: 60.0 for n in range(0, 3)})), reading(days(7, 7, 7, 7, 12))], measure=how)
    assert found.text.startswith(f"**Since {at(2)}**: failed runs left its usual level. 60 at the most, usually 6"), found.text
    assert "every day" not in found.text and len(found.table["rows"]) == 5
    n = calm[-1]
    found, _a = play("since_when", each=[reading(hours(usual, {n: 410.0, n - 2: 80.0})), reading(days(7, 7, 7, 7, 12))], measure=how)
    assert found.text.startswith("**Not at the moment**: failed runs is back at its usual level, ") and f"from **{at(n)}** to **{at(n - 3)}**, 410 at the most" in found.text, found.text
    found, _a = play("last_time", each=[reading(hours(usual)), reading(days(7, 7, 7.1, 7, 7))], measure=how)
    assert found.text.startswith("**It has not changed**: failed runs is at its usual level, about **7**, since "), found.text
    found, _a = play("since_when", each=[reading(hours(usual)), reading(days(7, 7, 7, 21, 21, 22, 21))], measure=how)
    assert "**The level changed on " in found.text and "about 7 a day before, about **21.3**" in found.text, found.text
    found, _a = play("since_when", each=[reading(hours(lambda _at: 50.0, {0: 1.0, 1: 1.0})), reading(days(50, 50, 50, 50, 48))], measure=how, french=True)
    assert "n\u2019est plus \u00e0 son niveau habituel. 1 au moins, d\u2019habitude 50" in found.text, found.text


def test_since_when_of_a_level_without_its_history(play, data):  # noqa: F811
    how = (data.metric.id, [], {"agg": "avg", "only": []})
    assert play("since_when", each=[reading(hours(lambda _at: 5.0, days_=1)), reading(days(5, 5))], measure=how)[0] is None
    assert play("since_when", each=[reading(status="empty"), reading(status="empty")], measure=how)[0] is None
    found, _a = play("since_when", each=[reading(status="late", reason="its server did not answer in time"), reading()], measure=how)
    assert "did not answer in time" in found.text


def test_why_never_adds_up_levels(play, data):  # noqa: F811
    """Seen: "why is it down?" after "None is down: the 200 all answered": "20,000% Servers that answer"."""
    how = (data.metric.id, [], {"agg": "avg", "only": []})
    assert play("why", each=[reading({"srv-1": 100.0, "srv-2": 100.0}, unit="percent")], measure=how)[0] is None
    one = (data.index.id, [], {"agg": "avg", "field": "DURATION_S", "only": []})
    parts = reading({"robot-1": 200.0, "robot-2": 90.0}, unit="s")
    found, _a = play("why", each=[reading({"": 100.0}, unit="s"), *[parts] * 9], measure=one)
    assert "3.33 min" in found.text and "(200%)" not in found.text and "spread over" not in found.text, found.text


# ---- (0.19.0) how often, the oldest one
def test_how_often(play, data):  # noqa: F811
    found, asked = play("how_often", each=[reading(days(2, 0, 0, 3, 0)), reading(days(20, 20, 20, 20, 20))])
    assert found.text.startswith("**5.0% of the time**: 5 of 100, on 2 of 5 days, last 30 days. The last time: ") and ", 3 that day." in found.text, found.text
    assert asked[0][1][2]["only"] == [] and len(found.table["rows"]) == 2
    found, _a = play("how_often", each=[reading(days(1, 0, 1)), reading(days(1, 1, 1))], french=True)
    assert "**67 % du temps** : 2 sur 3, 2 jours sur 3, 30 derniers jours." in found.text
    found, _a = play("how_often", each=[reading(days(1, 0, 1)), reading(days(1, 0, 1))])
    assert found.text.startswith("**On 2 of 2 days**, last 30 days: 2 in all.")
    found, _a = play("how_often", each=[reading(status="empty"), reading(days(4, 4))])
    assert found.text == "**Never**, last 30 days: none on the 2 days that have records."
    assert play("how_often", each=[reading(status="empty"), reading(status="empty")])[0] is None
    assert "in time" in play("how_often", each=[reading(status="late", reason="its server did not answer in time"), reading()])[0].text
    assert play("how_often", measure=(data.metric.id, [], {"agg": "avg", "only": []}))[0] is None


def test_how_often_is_of_the_dates_that_are_named(play):
    from supagent.light.window import Window

    week = Window(NOW - 7 * DAY, NOW, "last 7 days", True)
    found, asked = play("how_often", each=[reading(days(1)), reading(days(5))], w=week)
    assert "last 7 days" in found.text and asked[0][0][3].window.start == week.start


def test_the_runs_of_a_name_whatever_became_of_them():
    from supagent.light.ops import _whole

    assert _whole({"agg": "count", "only": [["JOB_NAME", "=", ["NIGHT_LOAD"]], ["STATUS", "=", ["FAILED"]], ["application", "=", ["SHOP"]]]})["only"] == [["JOB_NAME", "=", ["NIGHT_LOAD"]], ["application", "=", ["SHOP"]]]


def test_the_oldest_one(play, data):  # noqa: F811
    first = NOW - dt.timedelta(days=3, hours=2)
    found, _a = play("first_time", works=[("parcel-runs", {"": (first, NOW, 12)}, None)])
    assert found.readings[0].title.startswith("parcel-runs where STATUS = FAILED")
    assert found.text.startswith("**The oldest one: ") and "(3 days ago). 12 in all." in found.text and found.window.start == first
    assert "**None**: no failed runs, last 24 hours." in play("first_time", works=[("parcel-runs", {}, None)])[0].text      # (0.19.1: of the dates that are named)
    assert play("first_time", works=[("parcel-runs", None, RuntimeError("x"))])[0] is None and play("first_time", works=[("parcel-runs", None, None)])[0] is None
    assert play("first_time", measure=(data.metric.id, [], {"agg": "count", "only": []}))[0] is None


@pytest.mark.parametrize("q, op", [
    ("how often does NIGHT_LOAD fail?", "how_often"), ("\u00e0 quelle fr\u00e9quence NIGHT_LOAD \u00e9choue ?", "how_often"), ("is it often late?", "how_often"), ("how many times did it fail today?", ""), ("does it fail often?", "")])
def test_the_words_of_how_often(q, op):
    from supagent.light import form

    assert form.asks_said(q) == op


@pytest.mark.parametrize("q, op", [
    ("the oldest open ticket?", "first_time"), ("latest failed job of SHOP?", "last_time"), ("the last one?", "last_time"), ("failed jobs last night", ""), ("errors of the last 3 days", ""), ("last week", ""),
    ("le plus ancien ticket ouvert", "first_time"), ("show me the first one", ""), ("what runs on the first?", ""), ("le dernier job en erreur", "last_time"), ("les derni\u00e8res 24 heures", ""), ("la semaine derni\u00e8re", ""), ("failed jobs", "")])
def test_the_words_of_the_oldest_and_the_latest(q, op):
    from supagent.light import form

    assert form.end_said(q) == op


@pytest.mark.parametrize("q, agg, field, asks, counted", [
    ("the oldest open ticket?", "min", "HOURS_WAITED", "first_time", True), ("the latest closed ticket", "max", "HOURS_WAITED", "last_time", True), ("the oldest open ticket?", "count", "", "first_time", True),
    ("the highest hours waited of the latest tickets", "max", "HOURS_WAITED", "", False), ("how many tickets are open?", "count", "", "", True), ("average hours of the latest tickets", "avg", "HOURS_WAITED", "", False)])
def test_the_oldest_record_is_no_minimum_of_a_field(app, q, agg, field, asks, counted):
    """Seen: "the oldest open ticket?" was the shortest FIRST_RESPONSE_HOURS, 5.65 h."""
    from supagent.light import asking, several

    c = asking.Card(key="S1", kind="index", ident=1, name="desk-tickets", source=1, text="", fields={"HOURS_WAITED": "number", "STATUS": "word"}, values={}, idents={"HOURS_WAITED": 5, "STATUS": 6})
    new = ([((5 if field else 1, [], {"agg": agg, "only": [["STATUS", "=", ["OPEN"]]], "part": []}), c)], several.Plan(["tickets"]), [])
    several._ends(new, q)
    (ident, _by, how), _c = new[0][0]
    assert new[1].asks == asks and (ident == 1 and how["agg"] == "count") is counted and how["only"] == [["STATUS", "=", ["OPEN"]]]


def test_one_number_of_a_metric_with_many_series_is_of_all_of_them(app):
    """Seen (in 0.18.0 too): "is the grid saturated?": "Running tasks: 95.0", the ones of one pool of twenty."""
    from types import SimpleNamespace as NS

    from supagent.light import measures, several
    from supagent.light.reading import Reading, Shared

    w = several.Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday")
    conn = NS(zone=NS(utc_ms=lambda t: 0), client=NS(label_names=lambda *a: ["pool"], label_values=lambda *a: []))
    with app.app_context():
        for how, split in (({"agg": "sum", "only": [], "part": [], "whole": True}, False), ({"agg": "sum", "only": [], "part": []}, True)):
            r = Reading(system="metric", board="", board_title="", title="x")
            m = measures.on_metric(conn, r, ("grid_tasks_running", "gauge", None, 20), {"pool": 20}, Shared(w, w.end), [], how)
            assert (" by (pool)" in m.expr) is split and "sum" in m.expr, m.expr
        two = [Reading(system="metric", board="", board_title="", title=n, called=n, every={"P1": 90.0, "P2": 110.0}, adds=adds) for n, adds in (("done", True), ("level", False))]
        columns, _shown, _alone = several.side_by_side(two, several.Plan(["done", "level"]))
        assert [c.value("") for c in columns] == [200.0, 100.0]
        # the disks of a server: the one nearest to its end, by its name, and the same one on the other date
        disks = lambda a, b, called="Free disk space": Reading(system="metric", board="", board_title="", title="x", called=called, unit="percent", every={"/": a, "/data": b})  # noqa: E731
        columns, _shown, _alone = several.side_by_side([disks(32.0, 25.0), disks(20.0, 28.0)], several.Plan(["free disk space"]))
        assert (columns[0].name, columns[0].value(""), columns[0].value("", True)) == ("Free disk space (/data, the worst of 2)", 25.0, 28.0)
        columns, _shown, _alone = several.side_by_side([disks(68.0, 75.0, "Disk usage")], several.Plan(["disk usage"]))
        assert (columns[0].name, columns[0].value("")) == ("Disk usage (/data, the worst of 2)", 75.0)
