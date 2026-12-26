"""(0.19.1) "Did the returns go up last month?": yes or no, against the period before; never a percentage against a period that the source holds only in part."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED
from tests.test_light_mode import Talk, _ask, light  # noqa: F401

NOW = dt.datetime(2026, 9, 24, 23, 30)


@pytest.mark.parametrize("q, first, other", [
    ("returns up last month?", "last month", "01/07 to 31/07"), ("did sales increase this month?", "this month", "last month until 24/08 23:30"), ("are orders down this week?", "this week", "last week until Thursday 23:30"),
    ("les ventes ont baiss\u00e9 ce mois-ci ?", "this month", "last month until 24/08 23:30"), ("parcel runs up this week?", "this week", "last week until Thursday 23:30")])
def test_the_period_before(light, q, first, other):  # noqa: F811
    from supagent.light import several

    d = several.dates(q, NOW)
    assert (d.window.label, d.other.label) == (first, other)


@pytest.mark.parametrize("q", ["servers up last week?", "is srv-3 down this week?", "why did the errors increase last week?", "did cpu go up yesterday?", "everything up this week?", "orders last month"])
def test_no_comparison_nobody_asked(light, q):  # noqa: F811
    from supagent.light import several

    assert several.dates(q, NOW) is None


def _runs(only=()):
    return Talk(form(source="S1", calculate="count", name="runs", only=list(only), by=""))


@pytest.mark.parametrize("q, only, has", [
    ("did the failed runs increase this week?", FAILED, "**Yes.** **Runs**: **714** (this week), 570 (last week until Thursday 23:32): **+25%**."), ("did the parcel runs go down this week?", (), "**No.** **Runs**: **2,850**"),
    ("les runs ont augment\u00e9 cette semaine ?", (), "**Non.** **Runs**: **2"), ("parcel runs up this week?", (), "**No.** **Runs**: **2,850**"), ("parcel runs this week compared to last week", (), "**Runs**: **2,850**")])
def test_yes_or_no_first(data, monkeypatch, q, only, has):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, _runs(only))
    assert text.startswith(has), text


@pytest.mark.parametrize("q, has", [("did the parcel runs go up this month?", "**Not compared**: the first record is of 18/08/2026, so last month until 24/08 23:32 is not whole."),
                                    ("les runs ce mois-ci par rapport au mois dernier", "**Pas de comparaison** : le premier enregistrement est du 18/08/2026")])
def test_a_period_that_is_held_in_part_is_not_compared(data, monkeypatch, q, has):  # noqa: F811
    from supagent.light import several

    monkeypatch.setattr(several, "_first_day", lambda _o: dt.date(2026, 8, 18))
    text, _t, _a = _ask(monkeypatch, q, _runs())
    assert has in text and "%" not in text and "Yes" not in text and "17" in text, text


def test_the_first_day_of_an_index_or_of_its_field(light):  # noqa: F811
    from types import SimpleNamespace

    from supagent.light import several

    o = SimpleNamespace(kind="index", stats={"time_range": ["2026-08-18T00:10:00", "2026-09-24T22:32:00"]})
    assert several._first_day(o) == dt.date(2026, 8, 18) and several._first_day(SimpleNamespace(kind="metric", stats={})) is None and several._first_day(None) is None
    assert several._first_day(SimpleNamespace(kind="index", stats=None)) is None


@pytest.mark.parametrize("had, short", [(True, ""), (False, "?")])
def test_a_metric_without_points_then(light, monkeypatch, had, short):  # noqa: F811
    from types import SimpleNamespace

    from supagent.light import measures, several
    from supagent.light.window import Window

    w = Window(NOW - dt.timedelta(days=7), NOW, "this week")
    monkeypatch.setattr(several.db.session, "get", lambda _m, _i: SimpleNamespace(kind="metric", name="stops_total", stats={}))
    monkeypatch.setattr(measures, "had_then", lambda _o, _w: had)
    plan = several.Plan(names=["stops"], other=Window(w.start - dt.timedelta(days=7), w.start, "last week"))
    several.half_known([(1, [], {})], plan)
    assert plan.short == short and plan.even is (not short)


def test_a_metric_is_asked_whether_it_had_points(light, monkeypatch):  # noqa: F811
    from contextlib import contextmanager
    from types import SimpleNamespace

    from supagent.light import measures
    from supagent.light.window import Window

    asked = []

    @contextmanager
    def source(_o, conn, status="ok"):
        yield conn, SimpleNamespace(status=status), (), {}, ()

    conn = SimpleNamespace(zone=SimpleNamespace(utc_ms=lambda d: d), client=SimpleNamespace(query=lambda e, at: asked.append((e, at)) or []))
    w, o = Window(NOW - dt.timedelta(days=10), NOW, ""), SimpleNamespace(name="stops_total")
    monkeypatch.setattr(measures, "on_source", lambda x: source(x, conn))
    assert measures.had_then(o, w) is False and asked == [("count(last_over_time(stops_total[86400s]))", NOW - dt.timedelta(days=9))]
    monkeypatch.setattr(measures, "on_source", lambda x: source(x, None, "skipped"))
    assert measures.had_then(o, w) is True
    monkeypatch.setattr(measures, "on_source", lambda x: 1 / 0)
    assert measures.had_then(o, w) is True


@pytest.mark.parametrize("q, has", [("parcel runs this month", "The first record is of 18/09/2026: nothing is known of the days before."), ("les runs ce mois-ci", "Le premier enregistrement est du 18/09/2026"),
                                    ("parcel runs this month by robot", "The first record is of 18/09/2026")])
def test_a_period_that_began_before_the_data(data, monkeypatch, q, has):  # noqa: F811
    from supagent.light import several

    monkeypatch.setattr(several, "_first_day", lambda _o: dt.date(2026, 9, 18))
    text, _t, a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="runs", only=[], by="ROBOT" if "robot" in q else "")))
    assert text.count(has) == 1 and "not enough history" not in text and a.partly and any(has[:24] in n for n in a.notes) and text.index(has) < text.index("Source"), text


@pytest.mark.parametrize("q, first", [("parcel runs yesterday", dt.date(2026, 9, 18)), ("parcel runs this month", None), ("parcel runs yesterday", dt.date(2026, 10, 2))])
def test_a_whole_period_says_nothing_of_it(data, monkeypatch, q, first):  # noqa: F811
    from supagent.light import several

    monkeypatch.setattr(several, "_first_day", lambda _o: first)
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="runs", only=[], by="")))
    assert "first record" not in text, text


def _then_nothing(short):
    from supagent.light import several
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(NOW - dt.timedelta(days=24), NOW, "this month")
    plan = several.Plan(names=["pending tasks"], by="pool", other=Window(w.start - dt.timedelta(days=31), w.start, "last month"), short=short)
    now, then = (Reading(system="metric", board="", board_title="", title="q", called="pending tasks", level=True, every=x) for x in ({"p1": 7.1, "p2": 5.6}, {}))
    return several.answer([now, then], plan, w, "has the queue grown this month?", False)[0]


def test_nothing_before_is_no_increase(light):  # noqa: F811
    """Seen: "p3 has the biggest increase: +7.12, from - to 7.12": the metric had no point the month before."""
    text = _then_nothing("?")
    assert text.startswith("**Not compared**: the data do not go back to the beginning of last month.") and "increase" not in text and "7.1" in text, text
    text = _then_nothing("")
    assert "increase" not in text and "7.1" in text, text


def test_a_form_with_a_word_that_nothing_says_keeps_its_figure(data, monkeypatch):  # noqa: F811
    """The check of the words of a name had taken the place of the parts of the question: an error in the place of the answer."""
    text, _t, _a = _ask(monkeypatch, "the oldest purple run, when was it?", Talk(form(source="S1", calculate="count", name="purple runs")))
    assert text.count("**The oldest one: ") == 1 and "purple" in text, text
    text, _t, _a = _ask(monkeypatch, "the oldest run, what is its date?", Talk(form(source="S1", calculate="count", name="date oldest run")))
    assert "**The oldest one: " in text and "date" not in text.split("Source")[0], text


@pytest.mark.parametrize("q, down", [("servers up this week?", True), ("are all the servers up?", True), ("how many servers are up?", True), ("les serveurs sont-ils tous debout ?", True), ("are the servers online?", True), ("is any server down?", True),
                                     ("server uptime", False), ("failed runs are up on the servers", False)])
def test_servers_that_are_up(light, q, down):  # noqa: F811
    from supagent.light import kpis, resources
    from supagent.light.agent import LightAgent

    words = LightAgent("admin")._own_words(q)
    assert (resources.about(words, False) == (["down"], False)) is down and (not down or kpis.asked(q, words, {}, []) == "")
    assert kpis.asked("what's up with the servers?", ["up", "server"], {}, []) == "went_wrong"


@pytest.mark.parametrize("q, keys", [("is mimir down?", ["mimir"]), ("is loki up?", ["loki"]), ("is mimir ok?", ["mimir"])])
def test_a_service_that_is_down_is_not_a_server(light, q, keys):  # noqa: F811
    from supagent.light import resources
    from supagent.light.agent import LightAgent

    assert resources.about(LightAgent("admin")._own_words(q), False)[0] == [f"{k} {x}" for k in keys for x in ("errors", "latency", "refused")]


@pytest.mark.parametrize("q", ["what is full?", "is anything full?", "qu'est-ce qui est plein ?", "is something overloaded?"])
def test_what_is_full_is_asked_of_the_servers(light, monkeypatch, q):  # noqa: F811
    from supagent.light import agent as A

    asked = []
    monkeypatch.setattr(A.LightAgent, "_ways", lambda self, got, where, by, first: asked.append((got[0], by)) or [])
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {1})
    a = A.LightAgent("admin")
    a._figures(q, a._own_words(q), {}, None, {})
    assert asked and asked[0][1] == ["server"] and asked[0][0][-1] == "memory", asked
