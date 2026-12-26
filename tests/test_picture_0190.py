"""(0.19.0) The picture of an answer (light.picture) and the first sentence of a ranking."""
from __future__ import annotations

import datetime as dt

import pytest

from supagent.light import picture
from tests.test_answers_0190 import form, said
from tests.test_asking_0150 import data, light  # noqa: F401
from tests.test_book_0190 import FAILED


@pytest.mark.parametrize("values, unit, out, name", [
    ([0.5, 0.25], "percentunit", [50, 25], "%"), ([50, None], "percent", [50, None], "%"), ([3600, 5400], "s", [60, 90], "min"), ([90, 30], "s", [90, 30], "s"), ([0.2, 0.05], "s", [200, 50], "ms"), ([250], "ms", [250], "ms"),
    ([400000], "s", [4.62963], "days"), ([3 * 1024 ** 3], "bytes", [3], "GiB"), ([1500], "decbytes", [1.5], "kB"), ([12], "currencyEUR", [12], "\u20ac"), ([7], None, [7], ""), ([1], "bool", [1], ""), ([], "s", [], "ms")])
def test_the_values_are_in_the_unit_a_person_reads(values, unit, out, name):
    assert picture.scaled(values, unit) == (out, name)


def test_a_line_needs_moments_that_differ():
    day = [(f"2026-09-2{n}", float(n)) for n in range(1, 6)]
    one = picture.line("Orders", [("orders", day)], None)
    assert one == {"kind": "line", "instead": True, "columns": ["time", "Orders"], "rows": [[t, v] for t, v in day]}
    two = picture.line("CPU", [("srv-1", day), ("srv-2", day)], "percent")
    assert two["columns"] == ["time", "", "CPU (%)"] and len(two["rows"]) == 10 and two["rows"][5][1] == "srv-2"
    assert picture.line("x", [("x", day[:2])], None) is None and picture.line("x", [("x", [(t, 1.0) for t, _v in day])], None) is None
    assert picture.line("x", [(str(n), day) for n in range(picture.SERIES + 1)], None) is None
    long = picture.line("x", [("x", [(f"2026-09-01T{n // 60:02d}:{n % 60:02d}", n) for n in range(1400)])], None)
    assert len(long["rows"]) <= picture.POINTS


def test_bars_only_for_what_can_be_compared():
    assert picture.bars([4, 2, None, 1]) == {"kind": "bars", "parts": [1.0, 0.5, 0, 0.25]}
    assert picture.bars([4, 2]) is None and picture.bars([4, -2, 1]) is None and picture.bars([0, 0, 0]) is None


def shown(trace):
    return next((s["args"]["picture"] for s in trace if isinstance(s.get("args"), dict) and s["args"].get("picture")), None)


def test_each_answer_has_the_picture_that_helps(data, monkeypatch):  # noqa: F811
    text, trace, _a = said(monkeypatch, "failed runs per robot yesterday", form("figures", by="ROBOT", name="failed runs", **FAILED))
    p = shown(trace)
    assert p["kind"] == "bars" and p["parts"][0] == 1.0 and len(p["parts"]) == 3 and "**robot-" in text and " has the most failed runs: **" in text, text
    text, trace, _a = said(monkeypatch, "failed runs per day in the last 7 days")
    p = shown(trace)
    assert p["kind"] == "line" and p["columns"][0] == "time" and len(p["rows"]) >= 5 and dt.datetime.fromisoformat(p["rows"][0][0]), p
    text, trace, _a = said(monkeypatch, "failed runs per hour today compared with yesterday")
    p = shown(trace)
    assert p["kind"] == "line" and p["columns"][1] == "" and len({r[1] for r in p["rows"]}) == 2, p
    _t, trace, _a = said(monkeypatch, "how many failed runs yesterday?")
    assert shown(trace) is None                                 # one number: no picture


def test_the_empty_column_is_not_shown():
    from supagent.light import say
    from supagent.light import window as W
    from supagent.light.reading import Line, Reading

    now = dt.datetime(2026, 9, 24, 12)
    lines = [Line(f"srv-{n}", value=50.0 + n, usual=50.0 + n, change=0.0, verdict="normal") for n in range(4)]
    r = Reading("metric", "", "", "CPU usage", lines=lines, unit="percent", level=True, compared=True, called="CPU usage", by="server")
    rows: list = []
    text = say.asked([r], W.default(now, False), False, shown=rows)
    assert text.startswith("**srv-3** has the highest CPU usage: **53%**") and "| Server | On average | Usually |\n" in text and rows[0].name == "srv-3" and "Nothing unusual" in text
    lines[3].verdict, lines[3].change = "high", 40.0
    assert "| Usually |  |" in say.asked([r], W.default(now, False), False)


@pytest.mark.parametrize("args, out", [
    (("**A**", "failed jobs", False, False, True), "**A** has the most failed jobs"), (("**A**, **B**", "Failed jobs", False, False, True, True), "**A**, **B** have the most failed jobs"),
    (("**A**", "CPU usage", False), "**A** has the highest CPU usage"), (("**A**", "Memory used (srv-1)", False, True), "**A** has the lowest memory used"), (("**A**", "jobs", True, True, True), "**A** a le moins de jobs"),
    (("**A**", "", False, False, True), "**A** has the highest value"), (("**A**", "", True), "**A** est en t\u00eate pour la valeur"), (("**A**", "P&L", False), "**A** has the highest P&L")])
def test_who_comes_first_is_said_as_a_person_says_it(args, out):
    from supagent.light import say

    assert say.leads(*args) == out


def test_a_level_shows_what_it_did(monkeypatch):
    from supagent.light.reading import Line, Reading

    pts = [[f"2026-09-23T{h:02d}:00", 40.0 + h] for h in range(24)]
    r = Reading("metric", "", "", "CPU usage", lines=[Line("srv-1", value=51.0)], unit="percent", level=True, called="CPU usage", trend={"srv-1": pts})
    p = picture.of_readings([r], r.lines)
    assert p["kind"] == "line" and not p["instead"] and p["columns"] == ["time", "CPU usage (%)"] and picture.of_readings([r, r], r.lines) is None and picture.of_readings([r], r.lines, True) is None


@pytest.mark.parametrize("q, words", [
    ("analyse the shop dashboard", ["shop"]), ("Can you please summarize the shop dashboard?", ["shop"]), ("analyse shop returns", ["shop", "return"]), ("describe the returns index", ["return"]), ("peux-tu analyser les retours ?", ["retour"]),
    ("open tickets by priority", ["open", "ticket", "priority"]), ("open the shop dashboard", ["shop"]), ("read latency of disks", ["read", "latency", "disk"]), ("I want to analyse the errors", ["error"]), ("review score per product", ["review", "score", "product"]),
    ("r\u00e9sume le tableau de bord ventes", ["vente"]), ("analyse", ["analyse"]), ("investigate srv-7", ["srv"]), ("list of failed jobs", ["fail", "job"])])
def test_what_is_asked_to_do_is_no_part_of_a_name(q, words):
    from supagent.light import finder

    assert [w for w in finder.words_of(q) if w != "list"] == words, finder.words_of(q)


def test_the_empty_chat_offers_what_can_be_answered(data):  # noqa: F811
    from supagent.light.agent import LightAgent
    from supagent.security import acting_as

    with acting_as("admin"):
        got = LightAgent("admin").first_questions()
        assert "Errors last night?" in got and len(got) <= 4 and len(set(got)) == len(got), got
        a = LightAgent("admin")
        a.sources, a._status_boards, a._boards = lambda: set(), lambda: [], lambda most=1: []      # (a user without any right)
        assert a.first_questions() == ["Which dashboards do you know?"]


def test_two_scales_are_two_small_pictures():
    """Never two scales on one picture: the CPU in % and the number of failed jobs have a picture each, over the same hours."""
    day = [(f"2026-09-23T{h:02d}:00", float(h % 5)) for h in range(24)]
    a, b = picture.line("CPU", [("CPU", day)], "percent"), picture.line("Failed jobs", [("Failed jobs", day)], None)
    two = picture.each([a, b])
    assert two == {"kind": "lines", "instead": True, "lines": [a, b]}
    assert picture.each([a, None]) is None and picture.each([a, b, None]) == {**two, "instead": False} and picture.each([a, a, a, a]) is None


def test_what_ranks_is_read_first_with_its_bars(data, monkeypatch):  # noqa: F811
    from tests.test_answers_0190 import said

    answer, trace, a = said(monkeypatch, "what is the best zone?")
    heads = next(x for x in answer.splitlines() if x.startswith("| ")).split("|")
    assert "part of all" in heads[2], answer
    p = shown(trace)
    assert p is None or p["kind"] == "bars" and p["parts"][0] <= p["parts"][-1]
    answer, trace, a = said(monkeypatch, "which zone got worse since yesterday?")
    assert shown(trace) is None, answer                          # (ranked by the change: bars of the values of today would say something else)
