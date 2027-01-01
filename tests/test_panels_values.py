"""The values of the panels (light/reading.py): Grafana's, Kibana's and Superset's, against their usual ones, on played
systems whose figures are known. What a large platform does to them: thousands of series, two weeks of history, series with
the same legend, a server without subqueries, a panel cut by the time limit."""
from __future__ import annotations

import datetime as dt
import threading
import time
import types

import pytest

from played import Grafana, OpenSearch, card

NOW = dt.datetime(2026, 9, 24, 23, 30)                    # a Thursday


@pytest.fixture()
def R(ctx, monkeypatch):
    from supagent.light import reading

    monkeypatch.setattr(reading, "_shared_cache", lambda: None)
    reading._READ.clear()
    reading._PAST.clear()
    yield reading
    reading._READ.clear()
    reading._PAST.clear()


def shared(R, where=None, hours=24, named=False):
    from supagent.light.window import Window

    return R.Shared(Window(NOW - dt.timedelta(hours=hours), NOW, "last 24 hours", named), NOW, where=where or {})


def grafana(R, monkeypatch, values, spec=None, where=None, seconds=20, **more):
    """One panel read on a played Grafana: values(expr, moment) -> [(labels, value)]."""
    R._PAST.clear()
    g = Grafana({}, values, **more).install(monkeypatch)
    spec = {"queries": [{"expr": "m", "datasource": "prom"}], **(spec or {})}
    r = R.read_grafana([card(1, spec=spec, title="CPU")], shared(R, where), time.time() + seconds)[0]
    return r, g


def today(t):
    return t > NOW - dt.timedelta(days=1)


def of_today(d):
    return dt.datetime.fromisoformat(d["ts"]).replace(tzinfo=None) >= NOW - dt.timedelta(days=1)


# ---- Grafana
def test_a_panel_against_its_usual(R, monkeypatch):
    r, _g = grafana(R, monkeypatch, lambda e, t: [({"app": "a"}, 90.0 if today(t) else 30.0), ({"app": "b"}, 20.0)],
                    {"thresholds": ["red from 80"], "base": "green", "unit": "percent"})
    a, b = r.lines
    assert (a.name, a.value, a.usual, a.verdict, a.color, a.step) == ("a", 90.0, 30.0, "high", "bad", "red from 80")
    assert (b.verdict, b.usual, b.color, r.state, r.against, r.level, r.partial) == ("normal", 20.0, "", "alert", "", True, False)


def test_series_with_the_same_legend_stay_apart_and_keep_their_own_history(R, monkeypatch):
    """(They replaced each other before 0.14: the figure of one server beside the usual of another.)"""
    def values(e, t):
        return [({"instance": f"srv-{i}", "job": "node"}, 100.0 * i if not (i == 2 and today(t)) else 900.0) for i in (1, 2, 3)]

    r, _g = grafana(R, monkeypatch, values, {"queries": [{"expr": "m", "datasource": "prom", "legend": "load"}]})
    got = {x.name: (x.value, x.usual, x.verdict) for x in r.lines}
    assert got == {"load (instance=srv-1)": (100, 100, "normal"), "load (instance=srv-2)": (900, 200, "high"), "load (instance=srv-3)": (300, 300, "normal")}


def test_a_pod_replaced_since_is_compared_by_its_legend(R, monkeypatch):
    r, _g = grafana(R, monkeypatch, lambda e, t: [({"app": "web", "pod": f"web-{t:%d}" if not today(t) else "web-now"}, 5.0)],
                    {"queries": [{"expr": "m", "datasource": "prom", "legend": "{{app}}"}]})
    assert len(r.lines) == 1 and r.lines[0].name == "web" and r.compared


def test_thousands_of_series_keep_the_biggest_and_the_red_ones(R, monkeypatch):
    """(The first 500 in the server's order before 0.14: the worst one could be left out, unsaid.)"""
    monkeypatch.setattr(R, "POINTS", 4)
    monkeypatch.setattr(R, "SERIES", 300)
    r, _g = grafana(R, monkeypatch, lambda e, t: [({"pod": f"p{i:04d}"}, float(i)) for i in range(1000)], {"thresholds": ["red from 998"]})
    assert [x.name for x in r.lines[:2]] == ["p0999", "p0998"] and r.lines[0].color == "bad" and r.lines[0].usual == 999.0
    assert len(r.lines) == R.LINES and r.cut == 700 and r.more == 1000 - R.LINES


def test_two_weeks_of_history_are_compared_with_the_days_before(R, monkeypatch):
    """(Prometheus keeps 15 days unless told otherwise: nothing was ever unusual there before 0.14.)"""
    kept = NOW - dt.timedelta(days=15)
    r, _g = grafana(R, monkeypatch, lambda e, t: [] if t < kept else [({"app": "a"}, 90.0 if today(t) else 30.0 if t.weekday() < 5 else 3.0)])
    assert (r.lines[0].verdict, r.lines[0].usual, r.against, r.compared) == ("high", 30.0, "days", True)      # working days with working days
    r, _g = grafana(R, monkeypatch, lambda e, t: [({"app": "a"}, 90.0)] if today(t) else [])
    assert (r.lines[0].verdict, r.against, r.compared) == ("", "", False)                                    # a panel born today


def test_a_server_without_subqueries_is_read_point_by_point(R, monkeypatch):
    r, g = grafana(R, monkeypatch, lambda e, t: [({"app": "a"}, 90.0 if today(t) else 30.0)], subqueries=False)
    assert r.lines[0].verdict == "high" and r.lines[0].usual == 30.0
    assert sum(a["queryType"] == "range" for a in g.asked) == 5


def test_a_peak_the_average_hides(R, monkeypatch):
    def values(e, t, odd=True):
        return [({"pool": "p"}, 95.0 if today(t) and t.hour == 4 and odd else 60.0 if t.hour == 4 else 10.0)]

    r, _g = grafana(R, monkeypatch, values)
    x = r.lines[0]
    assert (x.verdict, x.peak, x.usual_peak, x.peak_at[:7]) == ("spike", 95.0, 60.0, "Thu 04:") and r.state == "unusual"
    r, _g = grafana(R, monkeypatch, lambda e, t: values(e, t, False), {"thresholds": ["orange from 50"]})
    assert r.lines[0].verdict == "normal" and not r.lines[0].color and r.state == "normal"      # over it at 4:00 every week: no news


def test_a_total_over_the_period(R, monkeypatch):
    r, g = grafana(R, monkeypatch, lambda e, t: [({}, 70.0 if today(t) else 700.0)], {"queries": [{"expr": f"increase(x[{R.RANGE}]) / {R.RANGE_S}", "datasource": "prom"}]})
    assert not r.level and r.lines[0].verdict == "low" and r.lines[0].name == "CPU" and r.lines[0].peak is None
    assert all(a["queryType"] == "instant" and a["expr"] == "increase(x[86400s]) / 86400" for a in g.asked)


def test_the_value_a_question_names(R, monkeypatch):
    held = [({"app": "RISK", "env": "p"}, 1.0), ({"app": "PAY", "env": "p"}, 2.0)]
    r, g = grafana(R, monkeypatch, lambda e, t: held[:1] if "risk" in e else held, {"queries": [{"expr": 'm{app=~".*"}', "datasource": "prom"}]}, {"app": "risk"})
    assert g.asked[0]["expr"] == 'm{app=~".*", app=~"(?i)risk(:[0-9]+)?"}' and len(r.lines) == 1 and r.lines[0].value == 1.0 and not r.note
    r, _g = grafana(R, monkeypatch, lambda e, t: [({"env": "p"}, 1.0)], None, {"app": "risk"})
    assert "for every app" in r.note


def test_queries_without_a_source_an_expression_or_data(R, monkeypatch):
    g = Grafana({}, lambda e, t: []).install(monkeypatch)
    monkeypatch.setattr(R, "setting", lambda k, d=None: "" if k == "grafana.datasource" else d)
    cards = [card(1, spec={"queries": [{"expr": "m"}]}), card(2, spec={"why": "its datasource is loki"}), card(3, spec={}), card(4, spec={"queries": [{"expr": "m", "datasource": "p"}]})]
    told = []
    got = R.read_grafana(cards, shared(R), time.time() + 10, done=told.append)
    assert [(r.status, r.reason) for r in got] == [("skipped", "its datasource is not known (setting grafana.datasource)"), ("skipped", "its datasource is loki"),
                                                   ("skipped", "it has no query"), ("empty", "no data in this period")] and len(told) == 4 and len(g.asked) == 1


def test_one_query_of_two_fails_and_the_other_is_shown(R, monkeypatch):
    from supagent.grafana import GrafanaError

    def values(e, t):
        if e == "bad":
            raise GrafanaError("bad_data: parse error at char 3")
        return [({}, 4.0)]

    r, _g = grafana(R, monkeypatch, values, {"queries": [{"expr": "bad", "datasource": "prom"}, {"expr": "good", "datasource": "prom"}]})
    assert r.status == "ok" and [x.name for x in r.lines] == ["query 2"]
    r, _g = grafana(R, monkeypatch, values, {"queries": [{"expr": "good", "datasource": "prom"}, {"expr": "good", "datasource": "prom"}]})
    assert [x.name for x in r.lines] == ["query 1", "query 2"]
    r, _g = grafana(R, monkeypatch, values, {"queries": [{"expr": "bad", "datasource": "prom"}]})
    assert (r.status, r.state) == ("error", "unknown") and "parse error" in r.reason


def test_a_busy_server_is_asked_again(R, monkeypatch):
    from supagent.grafana import GrafanaError

    n = []

    def values(e, t):
        if today(t) and len(n) < 1:
            n.append(1)
            raise GrafanaError("429 too many outstanding requests")
        return [({}, 4.0)]

    r, _g = grafana(R, monkeypatch, values)
    assert r.status == "ok" and r.lines[0].verdict == "normal"


def test_a_panel_cut_by_the_time_limit(R, monkeypatch):
    early = []
    Grafana({}, lambda e, t: [({}, 90.0)], slow=0.3).install(monkeypatch)
    r = R.read_grafana([card(1, spec={"queries": [{"expr": "m", "datasource": "p"}], "thresholds": ["orange from 50"]})], shared(R), time.time() + 0.4, early=early.append)[0]
    assert r.partial and r.lines[0].value == 90 and not r.lines[0].color and not r.compared and early[0].reason == "its history was not read in time"
    Grafana({}, lambda e, t: [({}, 90.0)], slow=0.2).install(monkeypatch)
    r = R.read_grafana([card(1, spec={"queries": [{"expr": "m", "datasource": "p"}]})], shared(R), time.time() + 0.05)[0]
    assert r.status == "late"


# ---- Kibana
def documents(days=36, app="RISK", odd=1, per_hour=2, since=None):
    out, t = [], NOW - dt.timedelta(days=days)
    while t < NOW:
        now = t >= NOW - dt.timedelta(days=1)
        for _i in range(per_hour * (odd if now else 1)):
            out.append({"ts": t.replace(tzinfo=dt.timezone.utc).isoformat(), "app": app, "ms": 1000 if now and odd > 1 else 100})
        t += dt.timedelta(hours=1)
    return [d for d in out if since is None or dt.datetime.fromisoformat(d["ts"]).replace(tzinfo=None) >= since]


COUNT = {"index": "jobs-*", "time": "ts", "parts": [{"metrics": [{"type": "count", "name": "documents"}], "buckets": [{"type": "terms", "field": "app", "size": 5}]}]}


@pytest.fixture()
def kibana(R, monkeypatch):
    from superset.extensions import db

    from supagent import sources as tools

    class Base:
        id = 7

    def read(docs, spec=None, where=None, usual=True, named=False, hours=24):
        es = OpenSearch({"jobs-2026.09": docs})
        monkeypatch.setattr(R, "_index_database", lambda pattern: Base())
        monkeypatch.setattr(tools, "refuse_ruled", lambda d, named: None)
        monkeypatch.setattr(tools, "_connection", lambda d, extract=False: es)
        monkeypatch.setattr(db.session, "get", lambda model, ident: Base())
        r = R.read_osd(card(2, "osd", "Jobs", spec or COUNT), shared(R, where, hours, named), usual)
        assert es.closed == 1 or r.status == "skipped"
        return r, es

    return read


def test_a_count_of_documents_against_its_usual(kibana):
    r, _es = kibana(documents(odd=5))
    x = r.lines[0]
    assert (x.name, x.value, x.usual, x.verdict, r.against) == ("documents, RISK", 240.0, 48.0, "high", "")
    r, _es = kibana(documents())
    assert r.state == "normal"


def test_logs_kept_two_weeks_are_compared_with_the_days_before(kibana):
    r, _es = kibana(documents(odd=5, since=NOW - dt.timedelta(days=14)))
    assert (r.lines[0].verdict, r.lines[0].usual, r.against) == ("high", 48.0, "days")


def test_a_week_half_kept_does_not_make_today_look_high(kibana):
    """The logs begin in the middle of the window of four weeks ago: that one is left out."""
    r, es = kibana(documents(since=NOW - dt.timedelta(days=28, hours=6)))
    assert r.lines[0].usual == 48.0 and len(es.asked[-1][1]["aggs"]["p0"]["filters"]["filters"]) == 4


def test_a_name_that_stopped_and_one_never_seen(kibana):
    docs = documents() + [d for d in documents(app="PAY") if not of_today(d)] + [
        d for d in documents(app="NEW", per_hour=9) if of_today(d)]
    r, _es = kibana(docs)
    got = {x.name.split(", ")[1]: (x.value, x.verdict) for x in r.lines}
    assert got == {"RISK": (48.0, "normal"), "PAY": (0.0, "low"), "NEW": (216.0, "new")}


def test_a_source_loaded_late_is_compared_over_the_same_hours(kibana):
    end = NOW - dt.timedelta(hours=6)
    r, _es = kibana([d for d in documents() if dt.datetime.fromisoformat(d["ts"]).replace(tzinfo=None) < end])
    assert r.until == "2026-09-24 16:30" and r.lines[0].value == 48.0 and r.state == "normal"
    r, _es = kibana([d for d in documents() if dt.datetime.fromisoformat(d["ts"]).replace(tzinfo=None) < end], named=True)
    assert r.until and 30 < r.lines[0].value < 40 and r.state == "normal"             # a period the question names keeps its start


def test_a_source_that_stopped_and_one_that_is_quiet(kibana):
    old = [d for d in documents() if not of_today(d)]
    r, _es = kibana(old)
    assert (r.status, r.state) == ("stale", "stale") and "last record" in r.reason
    sundays = [d for d in documents(days=33) if dt.datetime.fromisoformat(d["ts"]).weekday() == 6]
    r, _es = kibana(sundays)
    assert r.status == "quiet" and "as in the same period" in r.reason
    r, _es = kibana([])
    assert r.status == "quiet"


def test_the_threshold_line_the_least_and_the_value_named(kibana):
    r, _es = kibana(documents(odd=5), {**COUNT, "levels": [[200, None], [0, 5]]})
    assert r.lines[0].color == "bad" and r.lines[0].step == "its threshold line, 200" and r.state == "alert"
    many = [d for i in range(12) for d in documents(app=f"A{i:02d}", per_hour=i + 1)]
    low = {**COUNT, "parts": [{"metrics": [{"type": "count", "name": "documents"}], "buckets": [{"type": "terms", "field": "app", "size": 3, "asc": True}]}]}
    r, _es = kibana(many, low)
    assert r.lowest and [x.name for x in r.lines] == ["documents, A00", "documents, A01", "documents, A02"]
    r, _es = kibana(documents() + documents(app="PAY"), None, {"app": "PAY"})
    assert [x.name for x in r.lines] == ["documents, PAY"]
    r, _es = kibana(documents(), {**COUNT, "filter": [{"match": {"app": "NOBODY"}}]})
    assert r.status == "empty" and "nothing matches" in r.reason
    r, _es = kibana(documents(), usual=False)
    assert not r.compared and r.lines[0].value == 48


def test_kibana_panels_without_a_way_to_read_them(R, monkeypatch, kibana):
    r, _es = kibana([], {"why": "a Vega specification: no value computed"})
    assert (r.status, r.reason) == ("skipped", "a Vega specification: no value computed")
    monkeypatch.setattr(R, "_index_database", lambda p: None)
    r = R.read_osd(card(3, "osd", "Jobs", COUNT), shared(R))
    assert "no OpenSearch database of Superset you may use has the indices jobs-*" in r.reason


def test_the_database_that_has_the_indices(R, monkeypatch):
    from supagent import security, sources as tools

    class Base:
        backend = "osagg"

        def __init__(self, name, names):
            self.database_name, self.names, self.id = name, names, 1

    class Conn:
        def __init__(self, names):
            self.names = names

        def list_tables(self):
            if isinstance(self.names, Exception):
                raise self.names
            return self.names

        def close(self):
            pass

    down, a, b = Base("down", OSError("refused")), Base("a", ["users"]), Base("b", ["logs-app-2026.09.24"])
    monkeypatch.setattr(tools, "agent_databases", lambda rows: [down, a, b])
    monkeypatch.setattr(security, "can_use_database", lambda d: True)
    monkeypatch.setattr(tools, "_connection", lambda d, extract=False: Conn(d.names))
    assert R._index_database("logs-*,-logs-test") is b and R._index_database("nothing-*") is None
    monkeypatch.setattr(tools, "agent_databases", lambda rows: [down])
    with pytest.raises(RuntimeError, match="does not answer"):
        R._index_database("logs-*")
    monkeypatch.setattr(tools, "_rls_datasets", lambda d: [("s", "logs-app-*")])
    tools.refuse_ruled(b, [("", "users"), ("t", "logs-*")])
    with pytest.raises(tools.ToolError):
        tools.refuse_ruled(b, [("", "logs-*")])


# ---- numbers, verdicts
@pytest.mark.parametrize("value, unit, said", [
    (None, None, "no value"), (0.123, "percentunit", "12.3%"), (45, "percent", "45%"), (1536, "bytes", "1.50 KiB"), (1536, "decbytes", "1.54 kB"),
    (2_000_000, "bps", "2 Mb/s"), (2_000_000, "Bps", "2 MB/s"), (2048, "binBps", "2 KiB/s"), (3, "KBs", "3 kB/s"), (3, "Mbits", "3 Mb/s"), (5, "gbytes", "5 GiB"), (1, "decmbytes", "1 MB"),
    (0.25, "s", "250 ms"), (90, "s", "90 s"), (600, "seconds", "10 min"), (7200, "s", "2 h"), (864000, "s", "10 days"), (1500, "ms", "1.50 s"), (3, "ns", "3 ns"), (0.0002, "s", "200 µs"), (0, "s", "0 ms"), (3, "h", "3 h"),
    (12, "reqps", "12/s"), (12, "pps", "12/s"), (12, "opm", "12/min"), (1, "bool_yes_no", "yes"), (0, "bool_on_off", "off"), (0.4, "bool", "0.4"), (1, "bool", "true"),
    (1790000000000, "dateTimeAsIso", f"{dt.datetime.fromtimestamp(1790000000):%Y-%m-%d %H:%M}"), (4, "suffix: jobs", "4 jobs"), (4, "suffix:u", "4 u"), (4, "prefix:EUR ", "EUR 4"),
    (21.5, "celsius", "21.5 °C"), (7, "widgets", "7 widgets"), (7, "short", "7"), (1234567, None, "1,234,567"), (2.999, None, "3"), (1e16, None, "1.00e+16"), (float("inf"), None, "inf"),
    (1234.5, None, "1,234"), (12.34, None, "12.3"), (0.1234, None, "0.123")])
def test_a_number_as_a_person_reads_it(R, value, unit, said):
    assert R.human(value, unit) == said


def test_what_is_called_unusual(R):
    def verdict(value, before, count=False):
        x = R.Line("x", value=value)
        R.judge(x, before, count)
        return x.verdict

    assert verdict(100, [10, 11, 9, 10]) == "high" and verdict(1, [10, 11, 9, 10]) == "low" and verdict(10, [10, 10, 10, 10]) == "normal"
    assert verdict(13, [10, 10, 10, 10], True) == "normal"            # three events more: noise
    assert verdict(50, [0, 0, 0, 0], True) == "new" and verdict(5, [1, 2]) == "" and verdict(None, [1, 2, 3]) == ""


def test_names_that_change_every_day_are_no_news(R):
    r = R.Reading("osd", "b", "B", "Runs")
    R._settle(r, {("n", f"run-{i}"): R.Line(f"run-{i}", value=50.0) for i in range(9)}, [{("n", f"old-{w}"): 1.0} for w in range(4)], lambda k: True)
    assert not any(x.verdict for x in r.lines)
    assert R._series_name("x") == "x" and R._series_name(("n", "", "None", "a")) == "n, a"


def test_the_state_of_a_reading(R):
    def state(**kw):
        return R.Reading("grafana", "b", "B", "T", lines=[R.Line("x", value=1.0, **kw)]).state

    assert [state(color="bad"), state(verdict="low"), state(color="warn"), state()] == ["alert", "unusual", "warning", "normal"]


def test_colors_of_each_age_of_grafana(R):
    for color, kind in (("rgba(245,54,54,0.9)", "bad"), ("rgba(237,129,40,0.89)", "warn"), ("dark-red", "bad"), ("#EAB839", "warn"), ("green", ""), ("semi-dark-orange", "warn")):
        x = R.Line("x", value=95.0, last=95.0)
        R._colored(x, [f"{color} from 90"], None)
        assert x.color == kind, color
    x = R.Line("x", value=5.0, last=5.0)
    R._colored(x, ["green from 20"], "red")                           # red below: little room left
    assert (x.color, x.step) == ("bad", "red below its first threshold")
    x = R.Line("x", value=5.0, last=5.0, peak=95.0)
    R._colored(x, ["red from 90"], "green")
    assert (x.color, x.step) == ("warn", "red from 90 (its peak)")


@pytest.mark.parametrize("text, said", [
    ("HTTP 429", "too many requests"), ("503 Service Unavailable", "too busy"), ("context deadline exceeded", "in time"), ("Connection refused", "cannot be reached"),
    ("403 Forbidden", "refuses the access"), ("{'message': 'field [x] is not aggregatable'}", "field [x] is not aggregatable"), ("", "ValueError")])
def test_errors_in_plain_words(R, text, said):
    assert said in R._short(ValueError(text))


def test_series_of_every_form_of_answer(R):
    assert R._series_of({"data": {"result": [{"metric": {"__name__": "up", "a": "b"}, "value": [1, "2"]}]}}) == [({"a": "b"}, [(1.0, 2.0)])]
    assert R._series_of([{"metric": None, "values": [[1, "NaN"], [2, "x"], [3, "+Inf"], [4, "5"]]}, "x", {"values": []}, {"value": "7"}]) == [({}, [(4.0, 5.0)]), ({}, [(0.0, 7.0)])]
    assert R._series_of("no data") == [] and R._legend({"a": "1", "job": "x"}, None, True) == "1" and R._legend({"a": "1", "b": "2"}, "{{c}}", True) == "a=1, b=2"


# ---- many at the same time
def test_many_panels_of_three_systems_at_the_same_time(R, monkeypatch, ctx):
    Grafana({}, lambda e, t: [({}, 1.0)]).install(monkeypatch)
    monkeypatch.setattr(R, "read_chart", lambda c, s, u: R._of(c) if c.id != 12 else (_ for _ in ()).throw(ValueError("timed out")))

    def slow(c, s, u):
        time.sleep(2.6 if c.id == 22 else 0)
        return R._of(c)

    monkeypatch.setattr(R, "read_osd", slow)
    cards = [card(i, spec={"queries": [{"expr": "m", "datasource": "p"}]}, board=f"b{i % 2}") for i in (1, 2, 3)] + [
        card(i, "superset") for i in (11, 12)] + [card(i, "osd") for i in (21, 22)]
    told = []
    got = R.read_cards("admin", cards, shared(R), 1.0, done=told.append)
    assert [r.ident for r in got] == [c.id for c in cards]
    assert {r.ident: r.status for r in got} == {1: "ok", 2: "ok", 3: "ok", 11: "ok", 12: "error", 21: "ok", 22: "late"} and len(told) >= 6
    assert got[4].reason == "its server did not answer in time" and "not read within 1 seconds" in got[6].reason
    from supagent import grafana as G

    monkeypatch.setattr(G, "call_many", lambda *a, **k: (_ for _ in ()).throw(OSError("connection refused")))
    r = R.read_cards("admin", [card(9, spec={"queries": [{"expr": "m", "datasource": "p"}]})], shared(R), 3)[0]
    assert (r.status, r.reason) == ("error", "its server cannot be reached")


def test_what_was_read_is_kept_ten_minutes_in_the_shared_cache_too(R, monkeypatch):
    class Store(dict):
        def set(self, key, value, timeout=None):
            self[key] = value

    store = Store()
    monkeypatch.setattr(R, "_shared_cache", lambda: store)
    r = R.Reading("grafana", "b", "B", "T", lines=[R.Line("x", value=1.0)])
    R._keep(("a",), r)
    R._READ.clear()
    R._PAST.clear()
    assert R._kept(("a",)) == r and R._kept(("b",)) is None
    days = R.Window(dt.datetime(2026, 9, 21), dt.datetime(2026, 9, 25), "this week", False)      # (0.22.0) (days without hours: its dates are kept too)
    by_day = R.Reading("superset", "b", "B", "T", lines=[R.Line("x", value=1.0)], whole=days, window=days)
    R._keep(("days",), by_day)
    R._READ.clear()
    assert R._kept(("days",)) == by_day
    R._keep(("late",), R.Reading("grafana", "b", "B", "T", status="late"))
    assert R._kept(("late",)) is None
    monkeypatch.setattr(R, "KEEP_MAX", 4)
    for i in range(6):
        R._keep((i,), r)
    assert len(R._READ) <= 4

    class Down:
        def get(self, key):
            raise OSError("redis is down")

        def set(self, *a, **k):
            raise OSError("redis is down")

    monkeypatch.setattr(R, "_shared_cache", lambda: Down())
    R._READ.clear()
    R._PAST.clear()
    assert R._kept(("a",)) is None
    R._keep(("a",), r)
    assert R._kept(("a",)) == r


# ---- what is past is read once an hour
def test_the_usual_of_a_day_is_read_once_an_hour(R, monkeypatch):
    from supagent.light.window import Window

    _r, g = grafana(R, monkeypatch, lambda e, t: [({"app": "a"}, 90.0 if today(t) else 30.0)])
    first = len(g.asked)

    def later(minutes):
        end = NOW + dt.timedelta(minutes=minutes)
        g.asked.clear()
        r = R.read_grafana([card(1, spec={"queries": [{"expr": "m", "datasource": "prom"}]}, title="CPU")],
                           R.Shared(Window(end - dt.timedelta(days=1), end, "last 24 hours", False), end, where={}), time.time() + 20)[0]
        return r.lines[0].verdict, r.lines[0].usual, len(g.asked)

    assert first == 5 and later(10) == ("high", 30.0, 1)                       # ten minutes later: the period itself, nothing else
    assert later(35) == ("high", 30.0, 5)                                       # another hour has begun


def test_the_past_goes_through_the_shared_cache_and_makes_room(R, monkeypatch):
    class Store(dict):
        def set(self, key, value, timeout=None):
            self[key] = value

    store = Store()
    monkeypatch.setattr(R, "_shared_cache", lambda: store)
    R.keep_past("a", {("n", "x"): 1.0})
    R._PAST.clear()
    assert R.past("a") == {("n", "x"): 1.0} and R.past("b") is None            # (read by another process)
    monkeypatch.setattr(R, "PAST_BYTES", 400)
    for i in range(8):
        R.keep_past(i, "v" * 100)
    assert len(R._PAST) < 5 and sum(n for _t, n, _v in R._PAST.values()) <= 400

    class Down:
        def get(self, key):
            raise OSError("redis is down")

        def set(self, *a, **k):
            raise OSError("redis is down")

    monkeypatch.setattr(R, "_shared_cache", lambda: Down())
    R.keep_past("c", 1)
    assert R.past("c") == 1 and R.past("not read") is None


def test_whose_answer_a_database_gives(R):
    from flask import g

    g.user = types.SimpleNamespace(username="alice")
    try:
        assert R._who(types.SimpleNamespace(impersonate_user=True)) == "alice" and R._who(types.SimpleNamespace(impersonate_user=False)) == ""
    finally:
        del g.user


def test_a_few_slow_panels_do_not_hold_the_answer(R, monkeypatch, app):
    """Three quarters read: the others have a little longer, then the answer comes without them and says so."""
    from supagent.light import say

    go = __import__("threading").Event()

    def read(c, shared_, usual=True):
        if c.panel == "slow":
            go.wait(20)
        r = R._of(c)
        r.lines = [R.Line("x", value=1.0, verdict="normal")]
        return r

    monkeypatch.setattr(R, "read_osd", read)
    monkeypatch.setattr(R, "PATIENCE", 0.5)
    some = [card(i, "osd", f"P{i}") for i in range(1, 8)] + [card(9, "osd", "Late one")]
    some[-1].panel = "slow"
    t0 = time.time()
    try:
        got = R.read_cards("admin", some, shared(R), 15, hurry=True)
        assert time.time() - t0 < 5 and [r.status for r in got] == ["ok"] * 7 + ["late"]
        assert "Late one: slower than the others: it is still being read" in say.unread(got[-1:], False)
        assert "Late one: plus lent que les autres, encore en lecture" in say.unread(got[-1:], True) and say.why("not read within 30 seconds", True) == "pas lu en 30 secondes"
    finally:
        go.set()
    assert say.why("its own words", True) == "its own words"


def test_a_short_limit_makes_no_panel_a_slow_one(R, monkeypatch, app):
    """(0.14.1) Not read in the 1 s given, it was left out of every answer of the hour as one that takes more than 28 s."""
    go = threading.Event()

    def read(c, shared_, usual=True):
        go.wait(8)
        return R._of(c)

    monkeypatch.setattr(R, "read_osd", read)
    R._READ.clear()
    try:
        got = R.read_cards("admin", [card(61, "osd", "Slow today")], shared(R), 1)
        assert [(r.status, r.reason) for r in got] == [("late", "not read within 1 seconds")] and R.slowness(61) == 0
    finally:
        go.set()


def test_a_panel_known_to_be_slow_is_read_apart(R, monkeypatch, app):
    """It held a thread and loaded its source at each question; asked alone it has all the time there is."""
    from supagent.light import say

    asked = []

    def read(c, shared_, usual=True):
        asked.append(c.id)
        r = R._of(c)
        r.lines = [R.Line("x", value=1.0, verdict="normal")]
        return r

    monkeypatch.setattr(R, "read_osd", read)
    R._READ.clear()
    some = [card(i, "osd", f"P{i}") for i in range(1, 6)]
    R._took(5, 40.0)
    got = R.read_cards("admin", some, shared(R), 15, hurry=True)
    assert 5 not in asked and got[-1].status == "late" and got[-1].reason == "it takes more than 40 seconds, it is read apart"
    assert say.why(got[-1].reason, True) == "il lui faut plus de 40 secondes, il est lu à part"
    R._took(5, 90.0, at_least=True)                                       # not even in the second reading: nothing promises it
    got = R.read_cards("admin", some, shared(R), 15, hurry=True)
    assert got[-1].reason.endswith("ask for it alone or open it") and "ask again in a minute" not in say.brief(got, shared(R).window, False)
    assert R.read_cards("admin", some[-1:], shared(R), 15, hurry=True)[0].status == "ok" and 5 in asked and R.slowness(5) == 0      # read, quick again
    assert R.read_cards("admin", some, shared(R), 15, hurry=True)[-1].status == "ok"
    R._SLOW[7] = (time.time() - 4000, 40.0)
    assert R.slowness(7) == 0


def test_the_measure_its_title_says_is_not_repeated_in_each_name(R):
    def names(title, *keys):
        table = {k: R.Line(name=R._series_name(k)) for k in keys}
        R._short_names(title, table)
        return [x.name for x in table.values()]

    assert names("Job duration p95 by type (s)", ("p95 SHOP_DURATION_d", "T1"), ("p95 SHOP_DURATION_d", "T2")) == ["T1", "T2"]
    assert names("Grid queue (max) by pool", ("queue_max", "POOL_1")) == ["POOL_1"] and names("By status", ("count", "FAILED")) == ["FAILED"]
    assert names("Top servers", ("AVG(cpu)", "srv-1")) == ["AVG(cpu), srv-1"]                       # the title does not say it: kept
    assert names("Duration", ("p50 duration", "a"), ("p95 duration", "a")) == ["p50 duration, a", "p95 duration, a"]
    assert names("Jobs", ("jobs",)) == ["jobs"] and names("Jobs", ("jobs", "")) == ["jobs"]


def test_events_counted_by_prometheus_are_whole_numbers(R):
    x = R.Line("srv-3", value=2.03, usual=0.0, last=5.98, peak=117.4, usual_peak=0.4)
    R._counted(x)
    assert (x.value, x.usual, x.last, x.peak, x.usual_peak) == (2.0, 0.0, 6.0, 117.4, 0.4)       # near a whole number only
    assert R.COUNTED.search("sum by (pod) (increase(kills_total[1h]))") and not R.COUNTED.search("rate(x[5m])")


# ---- (0.15.0) documents of a business date: a date and no hour
@pytest.mark.parametrize("hour", [0, 1, 23])
def test_a_kibana_panel_on_dates_without_hours_is_read_by_whole_days(R, kibana, hour, monkeypatch):
    """At 14:00, today has 14 documents of its 24: read alone against whole days, it was 42 % too low."""
    from supagent.light.window import Window

    now, first = dt.datetime(2026, 9, 24, 14), dt.datetime(2026, 8, 18, hour) - dt.timedelta(days=hour == 23)
    docs = [{"ts": f"{first + dt.timedelta(days=k):%Y-%m-%dT%H:%M:%S}Z", "app": "RISK"} for k in range(38) for _ in range(24 if k < 37 else 14)]
    monkeypatch.setitem(globals(), "shared", lambda R_, where=None, hours=24, named=False: R_.Shared(Window(now - dt.timedelta(hours=hours), now, "last 24 hours", named), now, where=where or {}))
    r, _es = kibana(docs)
    assert [(x.value, x.usual, x.verdict) for x in r.lines] == [(24.0, 24.0, "normal")] and (r.days, r.open) == ("23/09", False)
