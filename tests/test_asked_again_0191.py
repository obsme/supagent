"""0.19.1: what the 48 questions of the release before showed, asked again: a forecast is no "is it full?", an average over the records is one number, "on the same day" is said when it is not applied, and
"are there late reports?" begins with yes or no."""
import datetime as dt
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, said", [
    ("which jobs failed twice or more on the same day this week?", "on the same day"), ("which servers were down 3 times in a row?", "in a row"), ("quels jobs ont échoué deux fois le même jour ?", "le meme jour"),
    ("2 days consecutively", "days consecutively"), ("échecs trois jours de suite", "jours de suite"), ("failed jobs on the same day last week", ""), ("orders on the same day as the outage", ""), ("same time yesterday", ""),
    ("failed jobs yesterday", "")])
def test_how_the_records_come_together_is_heard(q, said):
    from supagent.light import asking

    assert asking.together_said(q) == said


def test_and_it_is_said_when_it_is_not_applied(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "which robots failed twice or more on the same day this week?", Talk(form(asks="repeated", by="ROBOT", source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert "Not limited to **on the same day**" in text.replace("\u201c", "**").replace("\u201d", "**").replace("Not limited to ****", "Not limited to **") or "on the same day" in text.split("\n")[0], text


def _reading(n):
    return NS(every={"": float(n)} if n else {}, zero=not n)


LATE = [(1, [], {"agg": "count", "only": [["STATUS", "=", ["LATE"]]]})]


@pytest.mark.parametrize("q, n, says", [
    ("are there late reports?", 3, "**Yes.** "), ("are there any late reports today?", 0, "**No.** "), ("are the regulatory reports late today?", 0, "**No.** "), ("is the report late?", 1, "**Yes.** "), ("did any report come late?", 2, "**Yes.** "),
    ("y a-t-il des rapports en retard ?", 2, "**Oui.** "), ("how many reports are late?", 3, ""), ("which reports are late?", 3, ""), ("are the late reports sent?", 3, ""), ("are more reports late than usual?", 3, ""), ("late reports", 3, ""),
    ("are all the reports late?", 3, ""), ("are there reports?", 3, ""), ("did the late reports arrive?", 3, "")])
def test_yes_or_no_when_a_state_is_asked(q, n, says):
    from supagent.light import say

    french = q.startswith("y a")
    assert say.any_there(q, [_reading(n)], LATE, french) == says


def test_one_figure_of_a_state_only():
    from supagent.light import say

    assert say.any_there("are there late reports?", [_reading(1)] * 2, LATE * 2, False) == ""
    assert say.any_there("are there late reports?", [_reading(1)], [(1, [], {"agg": "avg", "only": [["STATUS", "=", ["LATE"]]]})], False) == ""
    assert say.any_there("are there failed reports?", [_reading(1)], LATE, False) == ""      # (read as the late ones: no yes)


def test_the_average_over_the_records_is_one_number(data, monkeypatch):  # noqa: F811
    """Seen: "average number of items per order last month": forty orders with 3 items each."""
    from supagent.light import derived
    from supagent.light import several as V

    t = NS(cards=[], measures=[(data.index.id, ["ROBOT", "STATUS"], {"agg": "avg", "only": [], "part": []})], plan=V.Plan(["average duration"], "ROBOT"))
    monkeypatch.setattr(derived, "_card", lambda _i: (None, NS(kind="index", keys=set(), name="robots")))
    derived._of_each_record(t, "average duration per robot")
    assert t.measures[0][1] == ["ROBOT", "STATUS"]           # (a robot comes back: a line for each)
    monkeypatch.setattr(derived, "_card", lambda _i: (None, NS(kind="index", keys={"ROBOT"}, name="parcel-runs")))
    derived._of_each_record(t, "average duration per robot run")
    assert t.measures[0][1] == ["STATUS"] and t.plan.by == "STATUS"
    derived._of_each_record(t, "duration per status")
    assert t.measures[0][1] == ["STATUS"]


def test_when_it_will_be_full_is_no_question_whether_it_is():
    from supagent.light import form as F
    from supagent.light import resources

    for q in ("when will /data be full on srv-3?", "when will srv-3 be full?", "quand est-ce que srv-3 sera plein ?"):
        assert F.asks_said(q) == "forecast", q
    assert not any("full" in r.words for r in resources.RESOURCES.values())


@pytest.mark.parametrize("q, asks", [
    ("servers whose cpu went above 90% yesterday", False), ("which pools are above 80 %?", False), ("share of failed jobs above 10%", True), ("did more than 5% of the orders fail?", True), ("failed jobs in % of all", True),
    ("failure rate by pool", True), ("quels serveurs dépassent 90 % ?", False), ("failed jobs yesterday", False)])
def test_the_percent_of_a_limit_asks_for_no_share(q, asks):
    from supagent.light import several

    assert several.a_result(q) is asks


@pytest.mark.parametrize("q, lost", [("jobs still running since more than 5 hours", ""), ("jobs en cours depuis plus de 5 heures", ""), ("failed jobs since the outage", "since the outage")])
def test_an_age_is_no_period_that_was_not_understood(q, lost):
    from supagent.light import when

    assert when.lost(q, dt.datetime(2026, 9, 24, 23, 30)) == lost


def test_the_open_ones_are_counted_whatever_the_llm_reads(monkeypatch):
    """Seen: "jobs still running since more than 5 hours": the longest duration of the ones that run, which have none yet: "no data"."""
    from supagent.light import asking, derived, proof
    from supagent.light.window import Window

    now = dt.datetime(2026, 9, 24, 23, 30)
    card = NS(kind="index", ident=7, name="parcel-runs", keys=set())
    monkeypatch.setattr(derived, "_card", lambda _i: (NS(kind="field", name="DURATION_S", unit="seconds"), card))
    monkeypatch.setattr(proof, "plain", lambda *_a: "running jobs")
    q = "jobs still running since more than 5 hours"
    assert asking.age_said(q).long == dt.timedelta(hours=5)
    t = NS(cards=[], measures=[(3, [], {"agg": "max", "only": [["STATUS", "=", ["RUNNING"]]], "part": [], "called": "max duration"})], plan=NS(names=["max duration"], asks="", other=None),
           window=Window(now - dt.timedelta(days=1), now, "", False))
    derived.count_the_open(t, q, False)
    assert t.measures == [(7, [], {"agg": "count", "only": [["STATUS", "=", ["RUNNING"]]], "part": [], "called": "running jobs"})] and t.plan.names == ["running jobs"]
    assert derived.stays(t, q) == ""
    t.measures = [(7, [], {**t.measures[0][2], "stays": True})]      # (one line for each change of status: its RUNNING lines are no running jobs)
    assert derived.stays(t, q) == "RUNNING" and derived.older(t, q, now, False) is False
    assert derived.stays(t, "how many jobs are running?") == "RUNNING"      # (0.20.0) no date: those that run now, and these lines do not say it
    t.window = Window(now - dt.timedelta(days=2), now - dt.timedelta(days=1), "yesterday", True)
    assert derived.stays(t, "how many jobs were running yesterday?") == ""
    t = NS(cards=[], measures=[(3, [], {"agg": "max", "only": [["STATUS", "=", ["FAILED"]]], "part": []})], plan=None)
    derived.count_the_open(t, q, False)
    assert t.measures[0][2]["agg"] == "max"


def test_the_mean_time_in_french_is_a_time_from_one_date_to_the_other():
    from supagent.light import derived

    for q in ("temps moyen de resolution des tickets par equipe", "delai moyen de livraison", "duree mediane de traitement", "temps de resolution"):
        assert derived._TIME_TO.search(q), q


@pytest.mark.parametrize("q, op", [
    ("which metrics talk about the network?", "what_exists"), ("what indices are about the orders?", "what_exists"), ("quelles métriques parlent du réseau ?", "what_exists"), ("quels champs concernent les clients ?", "what_exists"),
    ("which index has the most errors?", ""), ("what metrics changed?", "")])
def test_which_metrics_talk_about_something(q, op):
    from supagent.light import form as F

    assert F.asks_said(q) == op


def test_all_the_failures_are_the_failures(light):  # noqa: F811
    from supagent.light import kpis

    for q, words in (("failures yesterday, everything included", ["fail", "everyth"]), ("failures yesterday", ["fail"])):
        assert kpis.asked(q, words, {}, []) == "went_wrong", q
    assert kpis.asked("failed orders, everything included", ["fail", "order", "everyth"], {}, []) == ""


@pytest.mark.parametrize("q, held, out", [
    ("did we sell more on the app or the website this week?", None, {"sell"}), ("how much did we sell?", ("DIRECTION", "SELL"), set()), ("SELL trades yesterday", None, set()), ("the sell trades yesterday", None, set())])
def test_what_we_did_is_no_value_that_the_source_lacks(monkeypatch, q, held, out):
    """Seen: "not limited to SELL", of the orders: "did we sell more on the app?"."""
    from supagent.light import measures
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(measures, "field_of", lambda *_a: held)
    places = {"SELL" if "SELL" in q else "sell": [("field", 1, "DIRECTION", "trades", "SELL")]}
    assert LightAgent._verbs([(1, [], {})], q, places) == out


@pytest.mark.parametrize("q, by", [
    ("quelle part des commandes a été renvoyée hier ?", []), ("which share of the orders came back yesterday?", []), ("which percentage of jobs failed?", []), ("quelle part d'échecs hier ?", []),
    ("which part failed the most?", ["part"]), ("quelle part de marché par region ?", ["region"]), ("which region sold the most?", ["region"])])
def test_which_part_of_them_is_a_result_and_no_field(light, monkeypatch, q, by):  # noqa: F811
    """Seen: "all together (nothing in it says which part)", of "quelle part des commandes a été renvoyée ?"."""
    from supagent.light import asking, finder
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(finder, "index", lambda: NS(values={}, by_name={}))
    assert LightAgent._split(q, []) == by
    if not by:
        assert asking.split_in(q, NS(fields={"PART_NO": "word", "SHARE": "word"}, records="", name="x")) == ""


def test_none_is_said_when_no_record_passes_the_limit():
    """Seen: "no data in this period" for the books above 90 %, of 203 records whose highest is 89.6 %."""
    from supagent.light import say
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday", True)
    r = Reading(system="prometheus", board="", board_title="", title="maximum of USED_PCT in tanks where USED_PCT > 90 by TANK", status="quiet", reason="none of the records of this period", zero=True, near=("USED_PCT", 89.58), adds=False)
    assert r.state == "normal"
    said = say.asked([r], w, False)
    assert "**none**. The source has records of this period, none of them is one. The nearest value of USED_PCT is **89.6**." in said and "No data" not in said
    r.adds = True
    assert "**0**. The source has records" in say.asked([r], w, False) and "**aucun**" not in say.asked([r], w, True)
    assert say.checked(r, w)["text"] == "none of the records of this period"


@pytest.mark.parametrize("q, short", [
    ("which reason came back the most?", "and by reason?"), ("and which reason came up the most", "and by reason?"), ("which reason occurs most often?", "and by reason?"),
    ("which reason was the most frequent?", "and by reason?"), ("what was the main reason?", "and by reason?"), ("the most common reason?", "and by reason?"), ("which reason did appear the most?", "and by reason?"),
    ("which reason is up the most?", ""), ("which reason went up the most?", ""), ("which reason grew the most?", ""), ("which reason is down the most?", ""), ("which reason moved the most?", ""),
    ("which reason cost the most?", ""), ("which colour came back the most?", ""), ("why did it come back the most?", "")])
def test_what_came_the_most_is_by_it(q, short):
    """Seen: the total again (16 returns), without a word, for "which reason came back the most?"."""
    from supagent.light import steps

    last = {"measures": [[1, [], {}]], "french": False}
    assert steps.in_short(q, last, lambda w: w == "reason", lambda: False) == (short or q)


@pytest.mark.parametrize("q", ["quelle raison revenait le plus ?", "quelle raison est revenue le plus souvent ?", "la raison principale ?", "quelle est la raison principale ?", "quelle raison revient le plus ?", "quelle est la raison la plus fréquente ?"])
def test_what_came_the_most_in_french(q):
    from supagent.light import steps

    assert steps.in_short(q, {"measures": [[1, [], {}]], "french": True}, lambda w: w == "raison", lambda: False) == "et par raison ?"


@pytest.mark.parametrize("q, word, field", [
    ("failed runs on emea", "emea", "SALES_REGION"), ("orders on srv-3", "srv-3", "SERVER"), ("errors on shop yesterday", "shop", "APPLICATION"), ("did you emea yesterday?", "emea", "REGION"),
    ("combien de ventes on emea ?", "emea", "ZONE"), ("do they eur more?", "eur", "CURRENCY"), ("alerts on sell", "sell", "DIRECTION")])
def test_a_name_that_the_source_lacks_is_never_taken_for_what_we_did(monkeypatch, q, word, field):
    """("on" is a French pronoun and an English preposition; a thing, a place, a currency are names after any word.)"""
    from supagent.light import measures
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(measures, "field_of", lambda *_a: None)
    assert LightAgent._verbs([(1, [], {})], q, {word: [("field", 1, field, "x", word.upper())]}) == set()


def test_no_value_yet_is_not_none():
    """The time to resolve the open tickets: 63 are open, none has an end: "none of them is one" would be false."""
    from supagent.light import say
    from supagent.light.reading import Reading
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday", True)
    r = Reading(system="osagg", board="", board_title="", title="average time from OPENED to CLOSED in tickets where STATE = OPEN", status="quiet", reason="63 records, none has this value yet", blank=63)
    said = say.asked([r], w, False)
    assert "**no value yet**. 63 records are what is asked, none of them has this value." in said and "none of them is one" not in said and "**0**" not in said
    assert "pas encore de valeur" in say.asked([r], w, True) and say.checked(r, w)["text"] == "63 records, none has this value yet"


def test_none_and_no_value_yet_read_from_the_records(data):  # noqa: F811
    """The same average, highest and count, of what no record is, of what has no value yet, and of what has one."""
    from supagent.light import measures as M
    from tests.test_asking_0150 import NOW

    data.con.execute(f"""INSERT INTO "parcel-runs" SELECT TIMESTAMP '{NOW - dt.timedelta(hours=3)}', 'RUNNING', 'robot-1', 'NORTH', NULL, NULL FROM range(4)""")
    w = M.Window(NOW - dt.timedelta(days=1), NOW, "last 24 hours")

    def read(only, agg="avg", by=(), what=None):
        with_ = {"agg": agg, "only": only, "part": []}
        return M.read_field(what or data.fields["DURATION_S"], M.Shared(w, NOW), list(by), with_)

    for by in ((), ("ROBOT",)):
        for agg in ("avg", "max", "sum"):
            none, blank = read([["DURATION_S", ">", ["1000"]]], agg, by), read([["STATUS", "=", ["RUNNING"]]], agg, by)
            assert none.zero and not none.blank and none.near == ("DURATION_S", 109.0) and none.state != "unknown", (by, agg, none.status, none.reason)
            assert blank.blank == 4 and not blank.zero and not blank.lines and blank.state == "normal", (by, agg, blank.status, blank.reason)
        assert read([["STATUS", "=", ["RUNNING"]]], "count", by, data.index).every and read([["STATUS", "=", ["FAILED"]]], "avg", by).lines
        gone = read([["DURATION_S", ">", ["1000"]]], "count", by, data.index)
        assert gone.zero and not gone.blank and gone.near == ("DURATION_S", 109.0)
