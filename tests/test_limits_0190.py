"""0.19.0: what a question limits, and what it asks to calculate: applied, or said. Never a figure that looks like the answer and is another one."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401
from tests.test_ops_0190 import DAY, pool, shared  # noqa: F401


@pytest.mark.parametrize("q, limit, rest", [
    ("servers whose cpu went above 90% yesterday", "above 90%", "servers whose cpu yesterday"),
    ("serveurs pass\u00e9s au-dessus de 90 % hier", "au-dessus de 90 %", "serveurs hier"), ("disques en dessous de 10 % hier", "en dessous de 10 %", "disques hier"),
    ("tickets older than 3 days", "older than 3 days", "tickets"), ("which jobs went over 2 hours", "over 2 hours", "which jobs"),
    ("failed jobs over 2 hours", "", "failed jobs over 2 hours"), ("les serveurs sous Linux", "", "les serveurs sous Linux")])      # (a period, a system)
def test_what_a_question_limits(q, limit, rest):
    from supagent.light import asking

    assert (asking.limits_said(q), asking.without_limit(q)) == (limit, rest)


@pytest.mark.parametrize("said, unit, n", [("5 GB", "bytes", 5 * 1024.0 ** 3), ("500 Mo", "bytes", 500 * 1024.0 ** 2), ("2 GB", "mb", 2048.0), ("3 KiB", "bytes", 3072.0), ("5 M", "EUR", 5e6)])
def test_a_size_is_in_the_unit_of_its_figure(said, unit, n):
    """"less than 5 GB free" was compared with 5 bytes."""
    from supagent.light import asking

    assert asking.amount(said, unit) == n


def test_a_size_of_a_field_whose_unit_nobody_said():
    from supagent.light import asking

    with pytest.raises(asking.NoUnit):
        asking.amount("5 GB", "")
    with pytest.raises(asking.NoUnit):                         # (0.21.0) (and "1 Go" was more than 1 byte)
        asking.amount("5 go", "")
    assert asking.amount("5 to", "") == 5.0


YESTERDAY = (NOW - DAY).replace(hour=0, minute=0), NOW.replace(hour=0, minute=0)


@pytest.mark.parametrize("q, hours, most", [
    ("which pools went above 90 bytes yesterday?", 24, "max"), ("pools below 90 bytes yesterday", 24, "min"), ("pools above 90 bytes on average yesterday", 24, None),
    ("pools above 90 bytes now", 1, None), ("bytes of the pools yesterday", 24, None), ("pools above 90 failures yesterday", 24, "max")])
def test_a_limit_is_of_the_highest_moment(pool, q, hours, most):  # noqa: F811
    from supagent.light import several
    from supagent.light.window import Window

    used, _use = pool
    asked = several.at_their_worst(q, [(used.id, ["pool"], {"agg": "avg", "only": []})], Window(NOW - dt.timedelta(hours=hours), NOW, "then"))
    assert asked[0][2].get("most") == most


def test_a_level_at_its_highest_and_at_its_lowest_moment(pool):  # noqa: F811
    """Seen: a server at 92% for a part of the day was "not above 90%": its average was."""
    from supagent.light import measures as M
    from supagent.light import say

    used, use = pool
    at = int(NOW.timestamp() * 1000)
    use(lambda expr, ms: {"pool=p1": 95.0 if at - 7200000 < ms <= at - 3600000 else 40.0, "pool=p2": 50.0})
    high, low = (M.read_metric(used, shared(), ["pool"], {"agg": "avg", "only": [], "most": m}, usual=False) for m in ("max", "min"))
    assert high.every == {"p1": 95.0, "p2": 50.0} and low.every == {"p1": 40.0, "p2": 50.0} and high.most == "max" and all(x.peak is None for x in high.lines)
    w = shared().window
    text = say.asked([high], w, False, limit=(">", 90.0, "90 bytes"))
    assert text.startswith("**1 of the 2** is above 90 bytes at the highest moment: **p1**, **95 B**."), text
    assert "**None of the 2** is above 99 bytes at the highest moment: the highest is **p1**" in say.asked([high], w, False, limit=(">", 99.0, "99 bytes"))
    assert "au moment le plus haut" in say.asked([high], w, True, limit=(">", 90.0, "90 octets")) and "| Highest moment |" in say.asked([high], w, False)


def test_a_level_of_many_series_is_asked_to_the_server_at_its_highest(pool):  # noqa: F811
    from supagent.light import measures as M

    m = M.OnMetric("max_over_time((sum by (x) (rate(y[__STEP__])))[__WINDOW__:__EACH__])", wide=True, most="max")
    assert m.filled(86400, 60) == "max_over_time((sum by (x) (rate(y[900s])))[86400s:900s])"
    assert M.OnMetric("avg_over_time((sum by (x) (rate(y[__STEP__])))[__WINDOW__:__EACH__])", wide=True).filled(86400, 60).endswith("[300s])))[86400s:3600s])")


def test_a_line_per_day_of_a_limit_is_its_highest(pool):  # noqa: F811
    from supagent.light import measures as M
    from supagent.light.window import Window

    used, use = pool
    conn = use(lambda expr, ms: {"": 5.0})
    midnight = dt.datetime.combine(NOW.date(), dt.time())
    M.read_metric(used, shared(Window(midnight - 3 * DAY, midnight, "then")), ["@day"], {"agg": "avg", "only": [], "most": "max"}, usual=False)
    assert conn.asked and all("max_over_time((" in x for x in conn.asked), conn.asked


def test_a_line_per_day_of_a_server_is_of_its_fullest_disk(data):  # noqa: F811
    """Seen: 67.4% every day: the last of the server's disks was written over the others, and the one that was full was not shown."""
    from supagent.light import resources

    how = {"resource": "disk", "way": 0}
    assert "by (mountpoint)" in resources.written(how, [], [], True)[0].split("(1 -")[0]
    one = resources.written(how, [], [], False)
    assert one[2] == [] and one[0].startswith("max (") and "by (mountpoint)" in one[0]


def test_a_star_is_no_value(data, monkeypatch):  # noqa: F811
    """Seen: ORDER_ID = * kept no order at all, and "0 customers" was the answer."""
    from supagent.light import asking
    from supagent.models import KObject

    from superset.extensions import db

    o = db.session.query(KObject).filter_by(kind="index", name="parcel-runs").first()
    with pytest.raises(asking.Wrong, match="is no value"):
        asking.checked({"source": "S1", "calculate": "count", "only": ["ROBOT=*"]}, [asking.card_of(o)], q="runs")


def test_words_that_were_not_calculated_are_said(data, monkeypatch):  # noqa: F811
    def told(q, french=False, **how):
        return _ask(monkeypatch, q, Talk(form(source="S1", **{"calculate": "count", **how})))[0]

    text = told("runs at the peak yesterday", name="peak runs")
    assert text.startswith("**\u201cat the peak\u201d was not calculated**: this is the number over the whole period.") and "Peak runs" not in text and "**720**" in text, text
    text = told("failed runs by zone yesterday, on average per operator", only=["STATUS=FAILED"], by="ZONE", name="failed runs on average")
    assert text.startswith("**\u201con average\u201d was not calculated**: this is the figure of each one.") and "**SOUTH**" in text, text
    text = told("open runs older than 3 days", name="open runs")
    assert "**Not limited to \u201copen\u201d**" in text and "Not limited to \u201colder" not in text and "Open runs" not in text, text      # (0.19.1: the age is applied)
    text = told("average duration of the runs older than 3 days", calculate="average", field="DURATION_S", name="average duration")
    assert "older than 3 days: **104.5 s**" in text and "Not limited" not in text, text
    text = told("were the failed runs of yesterday above the average?", only=["STATUS=FAILED"], name="failed runs")
    assert "was not calculated" not in text, text
    text = told("median, p95 and max duration of the runs by zone yesterday", calculate="median", field="DURATION_S", by="ZONE", name="median duration")
    assert "\u201cp95 duration\u201d" in text and "\u201cmax duration\u201d" in text, text
    text = told("p95 duration of the runs by zone yesterday", calculate="p95", field="DURATION_S", by="ZONE", name="p95 duration")
    assert "no field of" not in text and "p95 duration" in text.lower(), text


@pytest.mark.parametrize("q", ["successful runs yesterday", "runs that succeeded yesterday"])
def test_a_successful_run_is_a_success(data, monkeypatch, q):  # noqa: F811
    """Seen: "the last successful run" read the runs of any status."""
    text = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="successful runs")))[0]
    assert "STATUS = SUCCESS" in text and "**570**" in text, text


def test_what_no_condition_says_beside_a_date(data):  # noqa: F811
    from supagent.light import asking, proof

    card = asking.Card("S1", "index", 1, "shop-tickets", 1, fields={"OPENED_AT": "date", "STATE": "word"}, values={"STATE": ["NEW", "CLOSED"]})
    count = lambda *only: (1, [], {"agg": "count", "only": [list(c) for c in only], "part": []})  # noqa: E731
    assert proof.not_applied("tickets opened this week", count(), card, []) == []
    assert proof.not_applied("closed tickets", count(), card, []) == ["closed"] and proof.not_applied("open tickets", count(("STATE", "!=", ["CLOSED"])), card, []) == []


@pytest.mark.parametrize("q, by, asks, computed, agg, said", [
    ("orders per minute", "", "", False, "count", ("per minute", "count")), ("revenue per second", "", "", False, "sum", ("per second", "sum")),
    ("orders per minute", "@hour", "", False, "count", None), ("orders per minute", "", "since_when", False, "count", None), ("orders per minute", "", "", True, "count", None),
    ("orders per minute", "", "", False, "avg", None), ("commandes par client en moyenne", "CUSTOMER", "", False, "count", ("en moyenne", "each")),
    ("orders compared with the average", "", "", False, "count", None), ("more orders than on average", "", "", False, "count", None), ("orders yesterday", "", "", False, "count", None)])
def test_what_is_calculated_of_a_count(q, by, asks, computed, agg, said):
    from supagent.light import asking, proof

    card = asking.Card("S1", "index", 1, "shop-orders", 1, fields={"AMOUNT": "number"}, idents={"AMOUNT": 1})
    assert proof.not_calculated(q, [((1, [by] if by else [], {"agg": agg, "only": [], "part": []}), card)], by, asks, computed) == said
    assert proof.not_calculated(q, [((1, [], {"agg": agg}), None)], by, asks, computed) is None      # (a figure of the team: known to be right)
