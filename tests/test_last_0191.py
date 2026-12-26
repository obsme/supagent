"""(0.19.1) The number that the last record has, a source that says more than the one named, and a question that was kept: limited as when it was first asked."""
from __future__ import annotations

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, kw, has", [
    ("how long did the last run take?", {}, "The last ones came Thu 24/09/2026 22:32 (60 minutes ago)"), ("how long did the last failed run take?", {"only": FAILED}, "The last ones came Thu 24/09/2026 22:32"),
    ("combien de temps a dur\u00e9 le dernier run ?", {}, "Les derniers sont arriv\u00e9s jeu 24/09/2026 22:32"), ("how long was the last run yesterday?", {}, "The last ones came Wed 23/09/2026 23:32"),
    ("how long did the last run of robot-2 take?", {"only": ["ROBOT=robot-2"]}, "of the last one")])
def test_the_number_of_the_last_one(data, monkeypatch, q, kw, has):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="maximum", field="DURATION_S", name="run duration", **kw)))
    assert has in text and "109 s" in text or "108 s" in text and has in text, text
    assert "usually" not in text and "d'habitude" not in text, text          # (one record has no usual)


@pytest.mark.parametrize("q", ["average duration over the last week", "duration of the runs in the last 3 days", "how long did the runs take last night?", "when was the last long run?"])
def test_the_last_week_is_no_record(data, monkeypatch, q):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="average", field="DURATION_S")))
    assert "of the last one" not in text and "last ones came" not in text, text


def test_its_number_or_its_date():
    from supagent.light import form as F

    assert F.asks_said("when was the last failed run?") == "last_time" and F.asks_said("how long did the last run take?") != "last_time"
    assert F.its_number("how late was the last report?") and F.its_number("combien de temps a pris le dernier batch ?") and not F.its_number("how long ago was the last failure?") and not F.its_number("how long since the last run?")


def test_every_operation_can_say_that_it_cannot():
    """An operation without its sentence broke the answer when the source could not do it."""
    import inspect

    from supagent.light import ops

    names = set(__import__("re").findall(r'"(\w+)": \1\b', inspect.getsource(ops.read)))
    assert "of_last" in names and "at_peak" in names
    assert not [n for n in names if f"cannot {n}" not in ops._SAY]


@pytest.mark.parametrize("w", ["panne", "hs", "dead"])
def test_down_in_everyday_words(light, w):  # noqa: F811
    from supagent.light import resources

    assert resources.about([w, "serveur"], True) == (["down"], False), (w, resources.about([w, "serveur"], True))


def _card(key, name, fields, values):
    from supagent.light import asking

    return asking.Card(key, "index", int(key[1:]), name, 1, fields={f: "word" for f in fields}, values=values)


def test_a_source_that_says_more_of_the_same_things(light):  # noqa: F811
    from supagent.light import several

    orders = _card("S1", "shop-orders", ["ORDER_ID", "CHANNEL"], {"CHANNEL": ["APP", "WEB"]})
    parcels = _card("S2", "shop-shipments", ["SHIPMENT_ID", "ORDER_ID", "LATE"], {"LATE": ["true", "false"]})
    reports = _card("S3", "shop-reports", ["REPORT", "LATE"], {"LATE": ["true", "false"]})
    some = [orders, parcels, reports]
    assert several._another("how many orders were late last month?", [parcels], some) is None          # (each shipment has its ORDER_ID, and only they say LATE)
    assert several._another("how many orders were late last month?", [reports], some) is orders         # (a report is of no order)
    assert several._another("how many orders on the app?", [parcels], some) is orders                   # (the orders say the channel themselves)


def test_two_names_asked_again(data, monkeypatch):  # noqa: F811
    """"The north or the south?" asked a second time was limited to the north, and the south had none."""

    q, two = "did more runs fail in north or in south yesterday?", {"asks": "figures", "figures": [dict(name=f"{z.lower()} failed runs", source="S1", calculate="count", field="", only=["STATUS=FAILED", f"ZONE={z}"]) for z in ("NORTH", "SOUTH")], "by": "", "compute": []}
    first, _t, a = _ask(monkeypatch, q, Talk(two))
    again, _t, b = _ask(monkeypatch, q, Talk(two))
    assert first.split("\n\nSource")[0] == again.split("\n\nSource")[0] and "**0" not in again, (first, again)


@pytest.mark.parametrize("q, unit, has", [
    ("were servers overloaded this week?", "percent", (">=", 90.0, "90%")), ("des serveurs ont-ils \u00e9t\u00e9 surcharg\u00e9s hier ?", "percentunit", (">=", 0.9, "90%")), ("are the disks full?", "percent", (">=", 90.0, "90%")),
    ("did we run out of licences last month?", "percentunit", (">=", 0.99, "99%")), ("on est proches de la limite ?", "percent", (">=", 90.0, "90%")),
    ("which server is the most overloaded?", "percent", None), ("how full are the disks?", "percent", None), ("servers above 80% cpu, overloaded", "percent", None), ("were servers overloaded?", "s", None),
    ("give me the full list of servers", "percent", None), ("cpu of the servers", "percent", None)])
def test_a_limit_that_is_meant(light, q, unit, has):  # noqa: F811
    from supagent.light import asking

    assert asking.meant_limit(q, unit) == has


@pytest.mark.parametrize("q", ["les serveurs sont surcharg\u00e9s ?", "des serveurs ont-ils \u00e9t\u00e9 surcharg\u00e9s hier ?", "y a-t-il des serveurs satur\u00e9s ?", "were the servers overloaded this week?"])
def test_too_busy_is_the_cpu_and_the_memory(light, q):  # noqa: F811
    from supagent.light import finder, resources

    assert resources.about(finder.words_of(q), False) == (["cpu", "memory"], False)


@pytest.mark.parametrize("a, b", [("price", "pricing"), ("trades", "trading"), ("ship", "shipping"), ("invoice", "invoicing"), ("deliver", "deliveries"), ("schedule", "scheduling"), ("connect", "connections"), ("hedge", "hedging")])
def test_the_family_of_a_word(light, a, b):  # noqa: F811
    from supagent.light import finder

    a, b = finder.stem(a), finder.stem(b)
    assert finder.meaning(a) & finder.meaning(b) and (a == b or b in finder.meaning(a) and a in finder.meaning(b))
    assert not {a, b} <= finder.others(a) or a == b                         # (to compare, never to search)


def test_a_name_after_how_it_went(data, monkeypatch):  # noqa: F811
    from tests.test_conversation_0190 import _then

    _text, trace, _a = _ask(monkeypatch, "did the runs finish yesterday?", Talk())
    text, _t, a = _then(monkeypatch, trace, "robot-2 especially")
    assert "of the 240 in parcel-runs" in text and "robot-2" in text and a.calls == 0, text


@pytest.mark.parametrize("q", ["how long did it take?", "il a mis combien de temps ?", "and how long did they run on average?"])
def test_how_long_it_took_is_of_the_records_just_read(data, monkeypatch, q):  # noqa: F811
    """Seen: after "did the batch finish?", the latency of another index."""
    from tests.test_conversation_0190 import Said

    _x, trace, _a = _ask(monkeypatch, "did the runs finish yesterday?", Talk())
    text, _t, a = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])
    assert "DURATION_S in parcel-runs" in text and "STATUS" not in text and a.calls == 0, text
    _x, trace, _a = _ask(monkeypatch, "for which robot?", Talk(), earlier=[Said(trace)])
    text, _t, a = _ask(monkeypatch, q, Talk(), earlier=[Said(trace)])
    assert "robot-3" in text and "robot-1" in text and "DURATION_S in parcel-runs" in text and a.calls == 0, text


def test_how_long_with_another_name_or_no_length_is_a_question_of_its_own(data, monkeypatch):  # noqa: F811
    from supagent.light import proof, steps
    from tests.test_conversation_0190 import Said

    assert steps.how_long("how long did it take?") and steps.how_long("combien de temps ça a duré ?") and steps.how_long("how long did it take yesterday?")
    assert not steps.how_long("how long did the payments take?") and not steps.how_long("since when?") and not steps.how_long("how many did it take?")
    monkeypatch.setattr(proof, "length_of", lambda card: "")
    _x, trace, _a = _ask(monkeypatch, "did the runs finish yesterday?", Talk())
    _x, trace, _a = _ask(monkeypatch, "how long did it take?", Talk(form(source="S1", calculate="count")), earlier=[Said(trace)])
    assert not any(s["tool"] == "error" for s in trace)
