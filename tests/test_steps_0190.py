"""(0.19.0) What is done to the answer before (light.steps): a name taken out, the other end of the list, what moved most, when the peak was. Read by the program: the LLM is never asked."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, _then
from tests.test_light_mode import Talk, _ask, light  # noqa: F401
from tests.test_ops_0190 import pool  # noqa: F401

COUNT = dict(source="S1", calculate="count", name="failed runs", only=FAILED)


@pytest.fixture()
def by_robot(data, monkeypatch):  # noqa: F811
    first = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(**COUNT)))[1]
    return _then(monkeypatch, first, "by robot")[1]


@pytest.mark.parametrize("q", ["remove robot-3", "without robot-3", "all except robot-3", "not robot-3", "sans robot-3", "but not the robot-3", "et sans robot-3 ?", "exclude robot-3 please", "everything but robot-3", "tout sauf robot-3"])
def test_a_name_taken_out_is_out(by_robot, monkeypatch, q):
    """Seen: "remove SHOP" after a list: the figures of SHOP alone, kept as the choice for the next time."""
    text, _t, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and "ROBOT is not robot-3" in text and "| robot-2 | 48 |" in text and "| robot-3" not in text, text


def test_two_names_and_then_another_period(by_robot, monkeypatch):
    text, trace, _a = _then(monkeypatch, by_robot, "without robot-3 and robot-1")
    assert "ROBOT is not robot-3 or robot-1" in text and "**48**" in text, text
    text, _t, _a = _then(monkeypatch, trace, "and the day before?")
    assert "ROBOT is not robot-3 or robot-1" in text and "22/09" in text, text


def test_a_name_taken_out_of_a_whole_question(data, monkeypatch):  # noqa: F811
    first = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(**COUNT, by="ROBOT")))[1]
    text, _t, _a = _ask(monkeypatch, "failed parcel runs by robot yesterday without robot-3", Talk(form(**COUNT, by="ROBOT")), earlier=[])
    assert "ROBOT is not robot-3" in text or "I do not know **robot-3**" in text, text      # (a name that nothing learned holds is said)
    text, trace, _a = _then(monkeypatch, first, "remove robot-1")
    text, _t, _a = _then(monkeypatch, trace, "remove robot-3")
    assert "ROBOT is not robot-1 or robot-3" in text, text


def test_nothing_to_take_it_out_of(data, monkeypatch):  # noqa: F811
    first = [{"tool": "find", "args": {"state": {"question": "what runs on srv-1?", "things": [{"node": "srv-1"}], "first": ["SHOP"], "french": False}}}]
    text, _t, a = _then(monkeypatch, first, "remove SHOP")
    assert a.calls == 0 and "what runs on srv-1" in text, text


@pytest.mark.parametrize("q, first", [("and the least?", "**robot-1** has the fewest"), ("the lowest?", "**robot-1** has the fewest"), ("le moins ?", "**robot-1** a le moins"), ("the highest one?", "**robot-3** has the most")])
def test_the_other_end_of_the_list(by_robot, monkeypatch, q, first):
    text, _t, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and text.startswith(first), text


@pytest.mark.parametrize("q", ["which one is getting worse?", "which one increased the most?", "the biggest increase", "which robot got worse?", "quel robot a le plus augment\u00e9 ?"])
def test_what_moved_is_of_what_was_read(by_robot, monkeypatch, q):
    """Seen: the latency by desk, then "which one is getting worse?": the number of errors of each desk."""
    text, trace, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and "**robot-3**" in text.split("\n")[0] and "+6" in text and "72" in text and "parcel-runs where STATUS = FAILED by ROBOT" in text, text


@pytest.mark.parametrize("q", ["when was the peak?", "when was it the highest?", "at what time was it the worst?", "which hour was the busiest?", "quand \u00e9tait le pic ?"])
def test_when_the_peak_was(by_robot, monkeypatch, q):
    text, _t, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and "23/09 23:00** (12)" in text and "150" in text, text


def test_the_peak_of_a_level_is_said_with_its_hour(pool, monkeypatch):  # noqa: F811
    from supagent.light import agent, steps
    from supagent.light.window import Window

    used, _use = pool
    a = agent.LightAgent("admin")
    a.now, a.french = dt.datetime(2026, 9, 24, 23, 32), False
    w = Window(dt.datetime(2026, 9, 1), dt.datetime(2026, 9, 20), "then", True)
    a.last = {"question": "pool in use", "measures": [[used.id, ["pool"], {"agg": "avg", "only": [], "part": []}]], "period": [w.start.isoformat(), w.end.isoformat(), "then", True], "french": False}
    target = a._aimed("when was the peak?")
    assert target.measures[0][1] == [] and target.plan is None
    a.last["measures"][0][2] = "count"
    used.metric_type = "counter"
    assert a._aimed("when was the peak?").measures[0][1] == ["@day"]
    used.metric_type = "gauge"
    assert steps.before(w.start, w.end) == dt.timedelta(days=19) and steps.before(w.start, w.start + dt.timedelta(hours=3)).days == 1 and steps.before(w.start, w.start + dt.timedelta(days=5)).days == 7


KNOWN = {"shop": ("APPLICATION", "SHOP"), "stock": ("APPLICATION", "STOCK"), "srv-1": ("node", "srv-1")}


@pytest.mark.parametrize("q, rest, out", [
    ("remove SHOP", "", ["SHOP"]), ("failed jobs by application without SHOP and STOCK", "failed jobs by application", ["SHOP", "STOCK"]), ("cpu of all servers except srv-1 yesterday", "cpu of all servers yesterday", ["srv-1"]),
    ("all servers except the server srv-1 yesterday", "all servers yesterday", ["srv-1"]), ("sans l'application SHOP", "", ["SHOP"]), ("errors of STOCK but not SHOP", "errors of STOCK", ["SHOP"]), ("jobs that are not from SHOP", "jobs", ["SHOP"]),
    ("failed jobs, exclude SHOP", "failed jobs", ["SHOP"]), ("drop SHOP please", "", ["SHOP"]), ("errors of SHOP", "errors of SHOP", []), ("orders not delivered", "orders not delivered", []), ("why is SHOP not working?", "why is SHOP not working?", []), ("les erreurs sauf SHOP", "les erreurs", ["SHOP"]),
    ("and without the SHOP application?", "", ["SHOP"]), ("SHOP, not STOCK", "SHOP", ["STOCK"]), ("jobs without srv-10", "jobs without srv-10", [])])
def test_what_is_taken_out_of_a_question(q, rest, out):
    from supagent.light import steps

    got = steps.taken_out(q, KNOWN)
    assert got[0].strip(" ?") == rest.strip(" ?") and [v for _f, v in got[1]] == out


def test_words_that_do_nothing_to_the_answer_before():
    from supagent.light import steps

    for q in ("when was the last peak of orders by country?", "when does it start?", "the peak of cpu yesterday", "when is the highest number of orders expected in France?"):
        assert not steps.asks_peak(q), q
    for q in ("did the errors increase?", "why did it increase?", "what changed for SHOP?", "what changed since yesterday?", "the increase of orders by country", "is it worse than yesterday?"):
        assert not steps.asks_moved(q), q
    last = {"measures": [[1, ["region"], {}]], "french": False}
    assert [steps.end_asked(q) for q in ("and the least loaded server?", "the least", "the highest one?", "et le moins ?", "at least")] == ["", "low", "high", "low", ""]
    assert steps.in_short("for what reason?", last, lambda w: w == "reason", lambda: False) == "by reason" and steps.in_short("for what reason?", last, lambda w: False, lambda: False) == "for what reason?"
    assert steps.in_short("pour quelle raison ?", {**last, "french": True}, lambda w: True, lambda: False) == "par raison"


def test_a_field_is_found_by_its_french_name_and_a_region_in_its_long_one(data, monkeypatch):  # noqa: F811
    """Seen: "par priorit\u00e9": "it has no priorit\u00e9 to split by", of an index with PRIORITY; "only in emea": "it has no region", of one with SALES_REGION."""
    from supagent.light import finder
    from supagent.light import measures as M

    assert [finder.english(w) for w in ("priorit\u00e9", "cat\u00e9gorie", "statistique", "secteur", "note")] == [("priority",), ("category",), ("statistic",), ("sector",), ()]
    assert M._splits("priorit\u00e9", ["ID", "PRIORITY"]) == "PRIORITY" and M._splits("cat\u00e9gorie", ["CATEGORY"]) == "CATEGORY"


@pytest.mark.parametrize("q, asks", [("will it last until next week?", "forecast"), ("how long will it last?", "forecast"), ("est-ce que \u00e7a va tenir jusqu'\u00e0 lundi ?", "forecast"), ("will it be there last week?", None),
                                     ("which exporters do not answer?", None), ("which exporters do you have?", "what_exists"), ("which exporters have no data?", None)])
def test_the_kind_of_a_question_is_in_its_words(q, asks):
    from supagent.light import form as F

    assert (F.asks_said(q) or None) == asks


def test_the_cpu_that_two_prometheus_have_is_one_figure():
    from supagent.light import several

    cpu = {"agg": "resource", "resource": "cpu", "way": 0, "only": [], "part": []}
    measures, names = several._one_each([((1, [], cpu), None), ((5, [], {"agg": "count", "only": []}), None), ((2, [], dict(cpu)), None)], ["CPU usage", "jobs", "CPU usage"])
    assert names == ["CPU usage", "jobs"] and [m[0] for m, _c in measures] == [1, 5]


@pytest.mark.parametrize("q, of_it", [("what is the most serious one?", True), ("what should I do about it?", True), ("anything else?", True), ("where should I start?", True), ("que faire ?", True), ("c'est grave ?", True), ("par quoi commencer ?", True),
                                      ("what is the most used pool?", False), ("what do you know about the orders?", False), ("what else runs on srv-1?", False), ("which one is the slowest?", False)])
def test_what_is_asked_of_the_state_that_was_told(q, of_it):
    """Seen: "is production healthy?", then "what is the most serious one?": the failed jobs of one index, "nothing unusual"."""
    from supagent.light import agent, steps

    assert steps.asks_of_it(q) is of_it
    a = agent.LightAgent("admin")
    a.last = {"question": "how is production?", "cards": [1, 2], "measures": []}
    assert a._step_of(q) == ("of it" if of_it else "")
    a.last = {"question": "failed jobs", "cards": [], "measures": [[1, [], "count"]]}
    assert a._step_of(q) == ("right" if "grave" in q else "")


def test_the_best_of_the_failures_is_the_lowest_and_of_the_orders_the_highest(by_robot, data, monkeypatch):  # noqa: F811
    for q, first in (("the best one?", "**robot-1** has the fewest"), ("and the worst?", "**robot-3** has the most"), ("le pire ?", "**robot-3** a le plus")):
        text, _t, a = _then(monkeypatch, by_robot, q)
        assert a.calls == 0 and text.startswith(first), text
    runs = _ask(monkeypatch, "parcel runs by robot yesterday", Talk(form(source="S1", calculate="count", name="runs", by="ROBOT")))[1]
    for q, end in (("the best one?", "have the most runs"), ("the worst one?", "have the fewest runs")):      # (the three are equal)
        text, _t, _a = _then(monkeypatch, runs, q)
        assert end in text.split("\n")[0], text


@pytest.mark.parametrize("q", ["just the first two", "only the top 2", "the first two only", "les deux premiers seulement"])
def test_only_the_first_ones_with_their_usual(by_robot, monkeypatch, q):
    text, _t, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and "| robot-3 | 78 | 72 |" in text and "| robot-2 | 48 | 48 |" in text and "| robot-1 |" not in text, text


def test_a_number_that_asks_for_another_list_is_no_step():
    from supagent.light import steps

    assert [steps.few_asked(q) for q in ("the top 5 customers", "the first two days", "top 3", "the 2 biggest", "just the first one")] == [0, 0, 3, 2, 0]


@pytest.mark.parametrize("q, other", [("and compared to the week before?", "Wednesday 16 September"), ("compared to the month before", "Wednesday 26 August"), ("versus the previous period", "Tuesday 22 September")])
def test_the_week_before_is_beside_the_period_of_the_answer(by_robot, monkeypatch, q, other):
    """Seen: "and compared to the week before?": the figures of that week alone, beside nothing."""
    text, _t, _a = _then(monkeypatch, by_robot, q)
    assert other in text and "Change" in text and "| robot-3 | 78 |" in text, text


def test_the_one_before_a_period():
    from supagent.light import several
    from supagent.light.window import Window

    now = dt.datetime(2026, 9, 24, 23, 30)

    def before(q, a, b):
        two = several.against(Window(a, b, "then", True), several.dates(q, now), now, False)
        return two.other.start, two.other.end, two.even
    d = dt.datetime
    assert before("compared to the week before", d(2026, 9, 21), now) == (d(2026, 9, 14), d(2026, 9, 17, 23, 30), True)
    assert before("compared to the week before", d(2026, 9, 14), d(2026, 9, 24)) == (d(2026, 8, 31), d(2026, 9, 10), True)
    assert before("compared to the month before", d(2026, 8, 1), d(2026, 9, 1)) == (d(2026, 7, 1), d(2026, 8, 1), True)
    assert before("compared to the month before", d(2026, 7, 1), d(2026, 8, 1)) == (d(2026, 6, 1), d(2026, 7, 1), False)
    assert before("compared to the month before", d(2026, 9, 1), now) == (d(2026, 8, 1), d(2026, 8, 24, 23, 30), True)
    assert before("versus the previous period", d(2026, 9, 24, 8), d(2026, 9, 24, 12)) == (d(2026, 9, 24, 4), d(2026, 9, 24, 8), True)
    alone = several.dates("orders compared to the month before", now)
    assert (alone.window.start, alone.other.start, alone.other.end) == (d(2026, 9, 1), d(2026, 8, 1), d(2026, 8, 24, 23, 30))
    assert several.dates("orders of the week before", now) is None


def test_the_records_of_two_conditions_have_a_name():
    """Seen: "are they late?": "Records by carrier: 0"."""
    from supagent.light import proof
    from supagent.light.asking import Card

    card = Card("S1", "index", 1, "parcels", 1)

    def named(*only, french=False):
        return proof.plain((1, ["CARRIER"], {"agg": "count", "only": [list(c) for c in only], "part": []}), card, french)
    assert named(("STATUS", "=", ["IN_TRANSIT"]), ("LATE", "=", ["true"])) == "late IN_TRANSIT records"
    assert named(("LATE", "=", ["true"])) == "late records" and named(("STATUS", "=", ["LOST", "DAMAGED"])) == "LOST / DAMAGED records"
    assert named(("STATUS", "=", ["IN_TRANSIT"]), ("LATE", "=", ["true"]), french=True) == "enregistrements late IN_TRANSIT"


def test_a_number_of_days_has_its_unit():
    from supagent.light import say
    from supagent.light.measures import unit_of

    assert unit_of("DELIVERY_DAYS", None) == "d" and say.fig(2.7, "d", False) == "2.70 days", say.fig(2.7, "d", False)


@pytest.mark.parametrize("q, first", [("is that a problem?", "**No, this is as usual.**"), ("should I be worried?", "**No, this is as usual.**"), ("is there a problem with them?", "**No, this is as usual.**")])
def test_a_problem_is_told_yes_or_no(by_robot, monkeypatch, q, first):
    text, _t, _a = _then(monkeypatch, by_robot, q)
    assert text.startswith(first), text


@pytest.mark.parametrize("q", ["are they failed?", "did they fail?", "how many of them failed?", "how many failed?", "any of them failed?", "and how many are failed?"])
def test_they_are_the_records_just_read(data, monkeypatch, q):  # noqa: F811
    """Seen: "how many shipments are on their way?", then "are they late?": the late reports of another index."""
    first = _ask(monkeypatch, "how many parcel runs yesterday?", Talk(form(source="S1", calculate="count", name="parcel runs", only=[])))[1]
    text, _t, a = _then(monkeypatch, first, q)
    assert a.calls == 0 and "**20.8%**" in text and "**Failed parcel runs**: **150**" in text and "**Parcel runs**: **720**" in text, text


def test_they_are_what_the_index_does_not_say(data, monkeypatch):  # noqa: F811
    from supagent.light import steps

    assert [steps.they_are(q) for q in ("are they late?", "combien sont en retard ?", "sont-ils tous en retard ?", "are the servers down?", "how many jobs are late?", "are you sure?")] == ["late", "retard", "retard", "", "", ""]
    first = _ask(monkeypatch, "how many parcel runs yesterday?", Talk(form(source="S1", calculate="count", name="parcel runs", only=[])))[1]
    text, part, _a = _then(monkeypatch, first, "are they failed?")
    text, _t, a = _then(monkeypatch, part, "and how many are success?")
    assert a.calls == 0 and "**Success parcel runs**: **570**" in text and "**Parcel runs**: **720**" in text, text      # (still of all of them)
    text, _t, a = _then(monkeypatch, first, "are they purple?")
    assert a.calls == 1 and "part of all" not in text, text
    long = _ask(monkeypatch, "average duration of the parcel runs yesterday", Talk(form(source="S1", calculate="average", field="DURATION_S", name="duration of the parcel runs", only=[])))[1]
    text, _t, a = _then(monkeypatch, long, "how many of them failed?")
    assert a.calls == 0 and "**Failed records**: **150**" in text, text


def test_a_yes_or_no_field_has_its_two_values(data):  # noqa: F811
    """Seen: LATE, a boolean: nothing is learned of its values, so no word found it and the LLM wrote YES, true or 1."""
    from superset.extensions import db

    from supagent.light import asking, proof
    from supagent.models import KObject

    o = db.session.query(KObject).filter(KObject.kind == "index", KObject.name == "parcel-runs").one()
    db.session.add(KObject(source_id=o.source_id, kind="field", parent=o.name, name="LATE", data_type="boolean", stats={}, **{k: getattr(data.fields["DURATION_S"], k) for k in ("first_seen", "last_seen") if hasattr(data.fields["DURATION_S"], k)}))
    db.session.commit()
    card = asking.card_of(o)
    assert card.values["LATE"] == ["true", "false"] and card.whole["LATE"] and "LATE (word, 2 values): true, false" in card.text
    assert proof.values_said("late", card) == {"LATE": ["true"]}


@pytest.mark.parametrize("q", ["did the orders drop for SHOP?", "\u00e7a ne marche pas pour SHOP", "the drop of SHOP", "all is fine but SHOP is slow", "is it not SHOP?", "is SHOP down but STOCK up?", "why is SHOP without data?", "does SHOP not work?",
                               "orders drop SHOP", "is anything but SHOP down?", "why did SHOP skip STOCK?"])
def test_a_word_that_says_something_else_takes_nothing_out(q):
    """The opposite of what is asked must never come by itself: "drop", "but", "not" and "pas" mean "without" only in some places."""
    from supagent.light import steps

    assert steps.taken_out(q, KNOWN) == (q, [])


# ---- a short question after an answer is of this answer, before any rule for questions that name no source
@pytest.mark.parametrize("q, first", [("best robot?", "**robot-1** has the fewest"), ("and the worst zone?", "**SOUTH** has the most"), ("which is the best zone?", "**NORTH** has the fewest"), ("top robot?", "**robot-3** has the most")])
def test_the_best_of_something_is_of_the_figure_just_read(data, monkeypatch, q, first):  # noqa: F811
    """Seen: the orders in euros, then "best country?": the part of the failed payments."""
    before = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(**COUNT)))[1]
    text, _t, a = _then(monkeypatch, before, q)
    assert a.calls == 0 and text.startswith(first) and "part of all" not in text, text


def test_the_worst_is_judged_by_the_column_that_ranks(data, monkeypatch):  # noqa: F811
    """Seen: "best country?" and "and the worst?" gave the same one: the orders were judged, the part of the failed ones was ranked."""
    from supagent.light import agent

    a = agent.LightAgent("admin")
    a.last = {"question": "q", "measures": [[data.index.id, ["ROBOT"], {"agg": "count", "only": [], "part": []}]] * 2, "plan": {"names": ["runs", "failed runs"], "formulas": [["failed runs, part of all", "100 * B / A"]]}}
    assert a._low_is_good()
    a.last["plan"] = {"names": ["runs"], "formulas": []}
    assert not a._low_is_good()
    a.last["measures"][0][2] = {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": []}
    assert a._low_is_good()


def test_which_ones_were_late_is_written_whole_when_the_source_has_no_such_word(data, monkeypatch):  # noqa: F811
    """Seen: "did the batches finish on time?", then "which ones were late?": everything that is late in every source."""
    from supagent.light import whole

    seen = []
    monkeypatch.setattr(whole, "write", lambda llm, q, last, known, seconds: seen.append((q, known)) or "")
    before = _ask(monkeypatch, "how many parcel runs yesterday?", Talk(form(source="S1", calculate="count", name="parcel runs", only=[])))[1]
    text, _t, a = _then(monkeypatch, before, "which ones were stuck?")
    assert text.startswith("**Nothing is \u201cstuck\u201d in parcel-runs**") and a.state == "unclear" and not seen, (seen, text)      # (0.19.1: asked back with the states that there are)
    text, _t, _a = _then(monkeypatch, before, "which ones were heavy?")
    assert seen and "figures are above their usual" not in text, (seen, text)
    text, _t, _a = _then(monkeypatch, before, "by how much?")
    assert len(seen) == 2 and "it has no how" not in text, text


@pytest.mark.parametrize("q, thanks", [("ok thanks", True), ("thank you very much!", True), ("ok", True), ("merci beaucoup", True), ("great, that's all for now", True), ("ok and the grid?", False), ("ok and yesterday?", False), ("thanks, and the cpu?", False), ("super, et hier ?", False)])
def test_thanks_are_the_whole_message(q, thanks):
    """Seen: "ok and the grid?": "You're welcome."."""
    from supagent.light.agent import THANKS

    assert (THANKS.match(q) is not None) is thanks


def test_it_is_the_first_of_the_list():
    from supagent.light import whole

    last = {"question": "which region is the slowest?", "names": ["AMER", "EMEA", "APAC"]}
    assert whole.first_meant("when did APAC start to be slow?", "when did it start to be slow?", last) == "when did AMER start to be slow?"
    assert whole.first_meant("when did APAC start to be slow?", "when did apac start to be slow?", last) == "when did APAC start to be slow?"
    assert whole.first_meant("errors of EMEA and APAC", "their errors?", last) == "errors of EMEA and APAC"
    assert whole.first_meant("is AMER like APAC?", "is it like APAC?", last) == "is AMER like APAC?"


def test_since_when_is_it_slow_is_never_an_hour_that_was_fast(data, monkeypatch):  # noqa: F811
    from supagent.light import ops

    assert ops._ABOVE.search("since when is it slow") and not ops._BELOW.search("since when is it slow") and ops._BELOW.search("since when is it so low")
    data.con.execute("""UPDATE "parcel-runs" SET "DURATION_S" = 10 WHERE "STARTED_AT" >= TIMESTAMP '2026-09-24 20:00'""")
    from supagent.light.reading import Shared
    from supagent.light.several import Plan
    from supagent.light.window import Window
    from tests.test_conversation_0190 import NOW

    measure = (data.fields["DURATION_S"].id, [], {"agg": "avg", "only": [], "part": []})
    shared = Shared(Window(NOW - dt.timedelta(days=1), NOW, ""), NOW)
    said = {q: ops._level("admin", measure, Plan(["duration"], asks="since_when"), shared, 20.0, q).text for q in ("since when is it slow?", "since when is it so low?", "since when?")}
    assert "has not changed" in said["since when is it slow?"] and all("**: duration left its usual level. 10 s at the least" in said[q] for q in ("since when is it so low?", "since when?")), said


# ---- the name of a figure says how it was calculated, and a number of jobs is no time
@pytest.mark.parametrize("name, agg, q, french, said", [
    ("Revenue", "avg", "what is the average revenue by country?", False, "average revenue"), ("revenue", "sum", "average revenue per order", False, "revenue"), ("average basket", "avg", "average basket", False, "average basket"),
    ("panier", "avg", "quel est le panier moyen ?", True, "panier moyen"), ("latency", "avg", "how is the latency?", False, "latency"), ("CPU usage", "median", "median CPU usage", False, "median CPU usage"), ("mean time", "avg", "average time", False, "mean time")])
def test_an_average_is_called_one(name, agg, q, french, said):
    """Seen: "what is the average?" after the revenue: "ES has the highest revenue: 131.5 EUR"."""
    from supagent.light import proof

    assert proof.calculated(name, (1, [], {"agg": agg}), q, french) == said


def test_how_long_is_answered_by_a_time_or_says_that_it_is_none(data, monkeypatch):  # noqa: F811
    """Seen: "how long do jobs wait there?": the number of tasks that wait."""
    text, _t, _a = _ask(monkeypatch, "how long do the parcel runs take?", Talk(form(source="S1", calculate="average", field="DURATION_S", name="run time", only=[])))
    assert "Not a time" not in text and "104.5 s" in text, text
    text, _t, _a = _ask(monkeypatch, "how long are the parcel runs of robot-1 blocked?", Talk(form(source="S1", calculate="count", name="blocked runs", only=["ROBOT=robot-1"])))
    assert "**Not a time**: nothing read here says how long; this is parcel-runs, the nearest." in text, text


@pytest.mark.parametrize("q, asked", [("how long do jobs wait?", True), ("how long did it take?", True), ("combien de temps durent les jobs ?", True), ("what is the average duration of the jobs?", True),
                                      ("how long has PRICE been failing?", False), ("depuis combien de temps SHOP échoue ?", False), ("how many jobs wait?", False)])
def test_a_time_is_asked(q, asked):
    from supagent.knowledge.words import norm
    from supagent.light import proof

    assert (proof._HOW_LONG.search(norm(q)) is not None) is asked


def test_the_period_of_what_is_open_is_not_the_one_of_the_next_question(data, monkeypatch):  # noqa: F811
    """Seen: "how many shipments are on their way?" (now), then "what is the average delivery time?": "now: 2.70 days"."""
    first = _ask(monkeypatch, "how many failed parcel runs?", Talk(form(**COUNT)))[1]
    state = first[0]["args"]["state"]
    state["period"] = ["2026-09-10T00:00:00", "2026-09-24T23:30:00", "now", True]
    text, trace, _a = _then(monkeypatch, first, "by robot")
    assert "last 24 hours" in text and ", now" not in text, text


def test_the_lowest_of_an_amount_is_no_number_of_things():
    from supagent.light import say

    assert say.leads("**BE**", "Total amount", False, True, True) == "**BE** has the lowest total amount" and say.leads("**BE**", "Failed jobs", False, True, True) == "**BE** has the fewest failed jobs"


@pytest.mark.parametrize("w, means", [("tâches", "task"), ("factures", "invoice"), ("journaux", "log"), ("revenus", "revenue"), ("réseaux", "network"), ("fournisseurs", "supplier"), ("dépassements", "breach"), ("agences", "branch"), ("canaux", "channel"), ("disques", "disk"), ("lots", "batch")])
def test_a_french_word_is_found_in_the_plural(w, means):
    """Seen: "tâches" found no task, and "revenu moyen" counted the orders that nobody paid: the team's rule is on the revenue."""
    from supagent.knowledge.words import norm
    from supagent.light import finder

    assert means in finder.english(w) and finder.stem(means) in finder.others(finder.stem(norm(w)))


def test_a_french_word_is_not_the_start_of_an_english_one():
    """Seen: "factures impayées": the documents of the risk by RISK_FACTOR."""
    from supagent.light import finder

    ix = finder.Index()
    ix.vocab = sorted(["factor", "memory", "payment", "temperature", "filesystem"])
    assert not {"factor", "temperature"} & {t for w in ("fact", "temp") for t, _w in ix._expansions(w)}
    assert "memory" in {t for t, _w in ix._expansions("mem")} and "payment" in {t for t, _w in ix._expansions("pay")}


# ---- another calculation of what was just read
@pytest.mark.parametrize("q, agg", [
    ("and the total?", "sum"), ("what is the average?", "avg"), ("and the maximum?", "max"), ("the median value", "median"), ("et la moyenne ?", "avg"), ("quel est le total ?", "sum"), ("and yesterday's total?", "sum"), ("total for the last 7 days?", "sum"),
    ("how many in all?", "all"), ("add them up", "all"), ("sum it up", "all"), ("en tout ?", "all"), ("combien au total ?", "all"), ("total of all of them", "sum"),
    ("total orders", ""), ("average cpu", ""), ("what is the maximum of connections?", ""), ("in all regions", ""), ("the highest?", ""), ("add a chart", ""), ("maximum by server", "")])
def test_a_calculation_is_asked(q, agg):
    from supagent.light import steps

    assert steps.calculation(q) == agg


def test_the_total_and_the_average_are_of_what_was_just_read(data, monkeypatch):  # noqa: F811
    """Seen: "average revenue by country", then "and the total?": the same averages, without a word."""
    time = dict(source="S1", calculate="average", field="DURATION_S", name="average duration", only=[], by="ROBOT")
    before = _ask(monkeypatch, "average duration by robot yesterday", Talk(form(**time)))[1]
    text, trace, a = _then(monkeypatch, before, "and the total?")
    assert a.calls == 0 and "highest total duration: **6.97 h**" in text and "sum of DURATION_S" in text and "yesterday" in text, text
    text, trace, a = _then(monkeypatch, trace, "and the maximum?")
    assert a.calls == 0 and "Maximum duration by robot" in text and "total" not in text and "109 s" in text, text
    text, _t, a = _then(monkeypatch, before, "what is the median?")
    assert a.calls == 0 and "Median duration by robot, yesterday" in text and "same hours over" not in text, text
    text, _t, a = _then(monkeypatch, before, "et la médiane ?")
    assert "Durée" in text or "duration, médiane" in text.lower(), text


def test_a_list_is_added_up(data, monkeypatch):  # noqa: F811
    before = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(**{**COUNT, "by": "ROBOT"})))[1]
    for q in ("and the total?", "how many in all?", "add them up", "sum it up"):
        text, _t, a = _then(monkeypatch, before, q)
        assert a.calls == 0 and "yesterday: **150**, usually 144" in text and "robot-3" not in text, (q, text)
    text, _t, a = _then(monkeypatch, before, "total for the last 7 days?")
    assert a.calls == 0 and "last 7 days: **1,152**" in text, text


def test_a_calculation_that_the_figure_does_not_have_is_written_whole(data, monkeypatch):  # noqa: F811
    from supagent.light import whole

    seen = []
    monkeypatch.setattr(whole, "write", lambda llm, q, last, known, seconds: seen.append(q) or "")
    before = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(**COUNT)))[1]
    _then(monkeypatch, before, "and the average?")
    assert seen == ["and the average?"]


def test_the_average_of_a_list_of_numbers(data, monkeypatch):  # noqa: F811
    before = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(**{**COUNT, "by": "ROBOT"})))[1]
    text, _t, a = _then(monkeypatch, before, "and the average?")
    assert a.calls == 0 and "average per robot**: **50" in text and "**150**" in text and "**3**" in text, text


@pytest.mark.parametrize("q, before, french", [("average revenue by country this month", True, False), ("revenu moyen par pays ce mois-ci", False, True), ("failed jobs by pool", True, False), ("jobs en erreur", False, True),
                                               ("SHOP", True, True), ("cpu srv-1", False, False), ("worst country?", True, False), ("et sans SHOP ?", False, True)])
def test_the_language_is_the_one_of_the_question(q, before, french):
    from supagent.light import say

    assert say.is_french(q, before) is french


# ---- what people type in two or three words, and chains of them

@pytest.fixture()
def one(data, monkeypatch):
    """After "failed parcel runs yesterday": 150, of 720 runs."""
    return _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))


def _chain(monkeypatch, first, *questions):
    """The last answer after these follow-ups, none of them asked of the LLM."""
    text, trace = first[0], first[1]
    for q in questions:
        text, trace, a = _then(monkeypatch, trace, q)
        assert a.calls == 0, (q, text)
    return text


def test_a_part_says_what_it_is_of(data, by_robot, monkeypatch):
    """Seen: "only A and B", then "in %": "A has the highest part of all failed jobs: 55%", where it is 12% of all of them."""
    first = ("", by_robot)
    text = _chain(monkeypatch, first, "only robot-2 and robot-3", "in %")
    assert "of these 2: **61.9%**" in text and "part of all" not in text.lower(), text          # 78 of 126
    text = _chain(monkeypatch, first, "remove robot-1", "in %")
    assert "without robot-1: **61.9%**" in text, text
    text = _chain(monkeypatch, first, "in %")
    assert "part of all" in text and "**52%**" in text and "of these" not in text, text         # 78 of 150
    text = _chain(monkeypatch, first, "only robot-2 and robot-3", "en pourcentage")
    assert "61" in text and "part of all" not in text.lower(), text


@pytest.mark.parametrize("q", ("and the trend?", "show me the trend", "is it going up?", "is it still increasing?", "how does it evolve?", "over time", "as a chart", "draw it", "per day", "day by day", "daily"))
def test_the_trend_of_the_figure(one, monkeypatch, q):
    text = _chain(monkeypatch, one, q)
    assert text.startswith("**Failed runs: stable**. 144.9 a day over the last 7 days, 144 over the 7 days before.") and "| Wed 23/09 | 150 |" in text, text


@pytest.mark.parametrize("q", ("et la tendance ?", "\u00e7a monte ?", "c'est en hausse ?", "\u00e7a \u00e9volue comment ?", "comment \u00e7a \u00e9volue ?", "par jour", "en graphique"))
def test_the_trend_in_french(one, monkeypatch, q):
    text = _chain(monkeypatch, one, q)
    assert "stable**. 144,9 par jour sur les 7 derniers jours, 144 sur les 7 jours d\u2019avant" in text and "| mer 23/09 | 150 |" in text, text


def test_a_trend_says_which_way():
    from supagent.light import several

    days = [f"2026-09-{n:02d}" for n in range(1, 15)]
    up = several.Column("jobs", "", True, dict(zip(days, [10] * 7 + [20] * 7)), {})
    slow = several.Column("duration", "s", False, dict(zip(days, [30] * 7 + [20] * 7)), {})
    assert several.trends([up], days, False) == ["**Jobs: up**. 20 a day over the last 7 days, 10 over the 7 days before (**+100%**)."]
    assert several.trends([up, slow], days, True)[1].startswith("- **Duration : en baisse**. 20 s en moyenne sur les 7 derniers jours, 30 s sur les 7 jours d\u2019avant (**-33%**)")
    assert several.trends([up], days[:6], False) == ["Not enough days here to say whether it goes up or down."]


@pytest.mark.parametrize("q", ("in %", "as a percentage", "what percentage?", "what share?", "which part is that?", "what percentage is that?", "en pourcentage", "quelle part ?", "\u00e7a fait quel pourcentage ?"))
def test_in_percent(one, monkeypatch, q):
    text = _chain(monkeypatch, one, q)
    assert text.startswith(("**Percentage of failed runs**: **20.8%**, yesterday.", "**Pourcentage de failed runs**: **20,8%**")) and "**720**" in text, text


def test_in_percent_of_a_list_and_of_an_average(data, one, monkeypatch):
    text = _chain(monkeypatch, one, "by robot", "in %")
    assert "| robot-3 | 52% | 78 |" in text and "| robot-1 | 16% | 24 |" in text, text
    mean = _ask(monkeypatch, "average duration by robot yesterday", Talk(form(source="S1", calculate="average", field="DURATION_S", name="average duration", only=[], by="ROBOT")))
    text, _trace, _a = _then(monkeypatch, mean[1], "what share?")
    assert "has no part in %: only one count or one total has" in text, text


@pytest.mark.parametrize("q, said", (("is it normal?", "**Yes, this is normal.**"), ("c'est normal ?", "**Oui, c\u2019est normal.**"), ("is it a lot?", "**No, this is as usual.**"), ("a lot?", "**No, this is as usual.**"), ("is it high?", "**No, this is as usual.**"),
                                     ("is that bad?", "**No, this is as usual.**"), ("c'est beaucoup ?", "**Non, c\u2019est comme d\u2019habitude.**"), ("how come?", "**150** failed runs"), ("what happened?", "**150** failed runs"), ("comment \u00e7a se fait ?", "**150** failed runs"),
                                     ("are you sure?", "**\"Usual\" is the median"), ("really?", "**\"Usual\" is the median"), ("tu es s\u00fbr ?", "**\u00ab Habituel \u00bb est la m\u00e9diane"),
                                     ("again", "Failed runs, yesterday: **150**"), ("refresh", "Failed runs, yesterday: **150**")))
def test_a_word_or_two(one, monkeypatch, q, said):
    assert _chain(monkeypatch, one, q).startswith(said)


@pytest.mark.parametrize("q, first", (("the opposite", "**robot-1** has the fewest"), ("reverse", "**robot-1** has the fewest"), ("in ascending order", "**robot-1** has the fewest"), ("in descending order", "**robot-3** has the most"), ("l'inverse", "**robot-1** has the fewest"),
                                      ("which one is the worst?", "**robot-3** has the most"), ("which is the best?", "**robot-1** has the fewest"), ("laquelle est la meilleure ?", "**robot-1** a le moins")))
def test_the_other_way_round(one, monkeypatch, q, first):
    assert _chain(monkeypatch, one, "by robot", q).startswith(first)


@pytest.mark.parametrize("q", ("remove PRICE", "without srv-99", "sans PRICE", "remove PRICE and srv-99 please"))
def test_an_unknown_name_is_taken_out_of_nothing(by_robot, monkeypatch, q):
    """Seen: "remove PRICE", of a list without it: 25 seconds of the LLM, and the same list again."""
    text, trace, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and ("nothing was taken out" in text or "rien n\u2019a \u00e9t\u00e9 retir\u00e9" in text) and ("PRICE" in text or "srv-99" in text), text
    text, _t, a = _then(monkeypatch, trace, "remove robot-3")
    assert "| robot-3" not in text and "| robot-2 | 48 |" in text, text      # (the list goes on)


def test_one_figure_has_no_order(one, monkeypatch):
    text, _trace, _a = _then(monkeypatch, one[1], "the opposite")
    assert "is one figure: there is nothing to put in order" in text, text


@pytest.mark.parametrize("q", ("by robot and zone", "per robot and per zone", "par robot et par zone"))
def test_two_splits_one_at_a_time(one, monkeypatch, q):
    text = _chain(monkeypatch, one, "by robot", q)
    assert "| SOUTH | 126 |" in text and ("*by robot* gives the other one" in text or "*par robot* donne l\u2019autre" in text), text


@pytest.mark.parametrize("q", ("for each zone", "each zone", "pour chaque zone"))
def test_each_is_by(one, monkeypatch, q):
    assert "| SOUTH | 126 |" in _chain(monkeypatch, one, "by robot", q)


@pytest.mark.parametrize("q", ("by status", "and by status?", "par statut"))
def test_split_by_what_was_its_condition(one, monkeypatch, q):
    text = _chain(monkeypatch, one, q)
    assert "| SUCCESS | 570 |" in text and "| FAILED | 150 |" in text, text


@pytest.mark.parametrize("chain, has, no", (
    (("by robot", "and the trend?", "by zone"), ("| SOUTH | 1,939 |", "| NORTH | 359 |"), ("robot-1",)),
    (("by robot", "and the trend?", "in %"), ("| robot-3 | 53.1% | 1,221 |",), ("Part of all robot",)),
    (("by robot", "in %", "and the trend?"), ("| Wed 23/09 | 24 | 48 | 78 |",), ("Part of all",)),
    (("by robot", "and the trend?", "without robot-3"), ("| Wed 23/09 | 24 | 48 |",), ("robot-3 |",)),
    (("by robot", "and the trend?", "and for SOUTH?"), ("| Wed 23/09 | 0 | 48 | 78 |",), ()),
    (("by robot", "and the trend?", "and yesterday?"), ("| robot-3 | 78 | 72 |",), ("| Day |",)),
    (("by robot", "and the trend?", "and last week?"), ("| Mon 14/09 | 24 | 48 | 72 |",), ()),
    (("by robot", "and the trend?", "which one is the worst?"), ("**robot-3** has the most",), ("| Day |",)),
    (("by robot", "and the trend?", "and the total?"), ("last 15 days: **2,298**",), ("| Day |",)),
    (("by robot", "per hour", "why?"), ("**150** failed runs", "BATTERY 99"), ("robot-1",)),
    (("by robot", "per hour", "why?", "by status"), ("| SUCCESS | 570 |",), ("stands out",)),
    (("by zone", "and the average?"), ("average per zone**: **75**",), ()),
    (("when was the peak?", "in %"), ("**20.8%**",), ("| Hour |",)),
    (("when was the peak?", "by robot", "and the total?"), ("**150**, usually 144",), ()),
    (("per day", "is it a lot?"), ("last 15 days: **2,298**",), ("| Day |",)),
))
def test_the_figure_goes_on_behind_its_days(one, monkeypatch, chain, has, no):
    """What is asked after a table of days is asked of the figure, not of each column of the table."""
    text = _chain(monkeypatch, one, *chain)
    assert all(x in text for x in has) and not any(x in text for x in no), text


def test_as_much_as_each_other_in_the_same_order(data, monkeypatch):
    mean = _ask(monkeypatch, "average duration by robot yesterday", Talk(form(source="S1", calculate="average", field="DURATION_S", name="average duration", only=[], by="ROBOT")))
    assert all(_chain(monkeypatch, mean, "again").startswith("**robot-1**, **robot-2**, **robot-3** have the highest") for _n in range(3))


@pytest.mark.parametrize("q", ("failed jobs in % of all jobs", "is it going up on srv-1?", "how many orders are late?", "chart of the CPU", "the trend of the orders", "what percentage of the orders is paid?", "by application", "is the grid normal?", "compare SHOP and STOCK"))
def test_a_question_of_its_own_is_left_alone(data, q):
    from supagent.light import steps

    last = {"question": "x", "measures": [[1, [], {"agg": "count"}]]}
    assert steps.plainly(q, last, 1.0) == (q, False) and not steps.asks_share(q) and not steps.turned(q) and steps.by_two(q) == ("", "")
    assert steps.plainly("and the trend?", {}, 0.0) == ("and the trend?", False)


def test_a_condition_is_no_name_to_take_out():
    from supagent.light import steps

    assert steps.nobody_out("remove PRICE") == "PRICE" and steps.nobody_out("sans srv-9 et srv-10") == "srv-9 et srv-10"
    assert not any(steps.nobody_out(q) for q in ("without the returns", "remove the filter", "not delivered", "failed jobs without PRICE", "except weekends"))


def test_now_is_the_end_of_the_period():
    """Seen: the licences over a week: "now 52.7%", 56.7% at that moment on the dashboard: the last point was 25 minutes old."""
    from supagent.light.reading import _step, first_point
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 21), dt.datetime(2026, 9, 24, 23, 30), "this week")
    step = _step(w)
    a = first_point(w, step)
    assert w.start <= a < w.start + dt.timedelta(seconds=step) and (w.end - a).total_seconds() % step == 0
    day = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday")
    assert first_point(day, 900) == day.start


@pytest.mark.parametrize("q", ("what is it now?", "and now?", "how many are there now?", "c'est combien maintenant ?"))
def test_the_same_figure_now(by_robot, monkeypatch, q):
    """Seen: "licence usage this week", then "what is it now?": the state of the first licence of the list."""
    text, _t, a = _then(monkeypatch, by_robot, q)
    assert a.calls == 0 and "| robot-3 |" in text and a.target.window.end - a.target.window.start <= dt.timedelta(hours=1), text


def test_yes_or_no_after_the_parts(by_robot, monkeypatch):
    text = _chain(monkeypatch, ("", by_robot), "in %", "is it normal?")
    assert text.startswith("**Yes, this is normal.**") and "| robot-3 | 78 | 72 |" in text, text


def test_a_word_for_a_longer_field_has_its_columns(data):
    """Seen: "by status", then "per hour": one column for all, because the field is STATUS_INFO."""
    from supagent.light import several

    plan = several.Plan(["runs"], by="@hour")
    got, said = several.beside([(data.index.id, ["zones"], {"agg": "count"})], plan, False)
    assert plan.names == ["NORTH", "SOUTH"] and len(got) == 2 and said == ""


def test_only_what_was_asked():
    """Seen: "orders by country yesterday": the orders, the returns, the shipments, and "not answered: tickets"."""
    from supagent.light import several

    def kept(names, lost, words, q="", **kw):
        got = several.only_asked(([((i, [], {"agg": "count"}), None) for i, _n in enumerate(names)], several.Plan(list(names), **kw), list(lost)), q, words, ["country"])
        assert len(got[0]) == len(got[1].names)
        return got[1].names, got[2]
    assert kept(["orders", "returns", "shipments"], ["tickets"], ["order", "country"]) == (["orders"], [])
    assert kept(["orders", "returns"], [], ["order", "return", "country"]) == (["orders", "returns"], [])
    assert kept(["pricing failure rate", "requests"], [], ["price"]) == (["pricing failure rate", "requests"], [])      # ("how is the pricing going?")
    assert kept(["orders", "returns"], [], ["order"], formulas=[("return rate", "100 * B / A")]) == (["orders", "returns"], [])
    assert kept(["orders"], ["weather"], ["order", "weather"]) == (["orders"], ["weather"])
    assert kept(["orders", "capacity"], [], ["order"], q="are the orders linked to the grid?") == (["orders", "capacity"], [])      # (both, or there is nothing to compare)


def test_the_part_of_the_first_of_two_figures(data, monkeypatch):
    """Seen: "in %" after a list of orders, returns and shipments: "is no count and no total"."""
    from tests.test_several_0180 import one as figure, told

    first = _ask(monkeypatch, "number of runs and failed runs by robot yesterday", Talk(told(figure("runs", only=[]), figure("failed runs", only=["STATUS=FAILED"]), by="ROBOT")))
    assert "| Robot | runs | failed runs |" in first[0].replace("Runs", "runs").replace("Failed", "failed"), first[0]
    text, _t, a = _then(monkeypatch, first[1], "in %")
    assert a.calls == 0 and "Part of all runs" in text and "| 33.3% |" in text and "| 78 |" in text, text


FEW = "| robot-3 | 78 | 72 |", "| robot-2 | 48 | 48 |"


@pytest.mark.parametrize("start, asked, there, gone", (
    ("", ("and for robot-3 and robot-2?",), FEW, ("robot-1",)),
    ("by robot", ("and for robot-3 and robot-2?",), FEW, ("robot-1",)),
    ("by robot", ("only robot-3 and robot-2",), FEW, ("robot-1",)),
    ("", ("compare robot-3 and robot-2",), FEW, ("robot-1", "No figure was named")),
    ("", ("and for robot-1?", "and for robot-3 and robot-2?"), FEW, ("| robot-1",)),
    ("by zone", ("for robot-3 and robot-2", "and yesterday?"), FEW, ("robot-1",)),
    ("", ("only robot-3",), ("**78**",), ("robot-1",)),
    ("", ("in NORTH",), ("(NORTH)", "**24**"), ()),
    ("", ("dans NORTH",), ("(NORTH)", "**24**"), ()),
    ("", ("compare robot-3 with robot-1", "by zone"), ("| SOUTH | 78 |", "| NORTH | 24 |"), ("126",)),
    ("by robot", ("per day", "and for robot-3?"), ("| Wed 23/09 | 78 |",), ("robot-1", "robot-2", "| 0 |")),
    ("by robot", ("per day", "and for robot-3?", "and for robot-2?"), ("| Wed 23/09 | 48 |",), ("robot-1", "| 0 |")),
    ("by robot", ("per day", "and for robot-3 and robot-2?"), ("| Day | robot-3 | robot-2 |", "| Wed 23/09 | 78 | 48 |"), ("robot-1", "| 0 |")),
    ("by robot", ("per day", "and for robot-3?", "by robot"), ("| robot-3 | 1,221 |", "| robot-1 | 359 |"), ()),
))
def test_the_names_of_a_follow_up_are_all_read_and_no_other(data, monkeypatch, start, asked, there, gone):
    """Seen: "orders by country", "per day", "and for FR?": FR right, 0 for each other country. "And for robot-3 and robot-2?": robot-3 alone, without a word."""
    first = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(**COUNT)))[1]
    text = _chain(monkeypatch, ("", first), *([start] if start else []), *asked)
    assert all(x in text for x in there) and not any(x in text for x in gone), text


@pytest.mark.parametrize("steps_, there, gone", (
    (("only robot-3",), ("**78**",), ("has the most", "| Robot |")),
    (("in %", "only robot-3"), ("**78**",), ("100%", "| Robot |")),
    (("in %", "only robot-3", "and robot-2?"), ("**48**",), ("| Robot |",)),
))
def test_a_list_of_one_name_is_its_figure(by_robot, monkeypatch, steps_, there, gone):
    """Seen: "EMEA has the most failed jobs", over a table of EMEA alone."""
    text = _chain(monkeypatch, ("", by_robot), *steps_)
    assert all(x in text for x in there) and not any(x in text for x in gone), text


def test_a_name_in_capitals_is_a_name(data):
    """Seen: "and for FR and DE?": FR alone, "de" is a French word that says nothing; "for WEB only": all of them, because a dashboard has "web" in its title."""
    from supagent.light import finder

    ix = finder.Index()
    ix.values = {x.lower(): [("field", 1, "COUNTRY", "orders", x)] for x in ("DE", "IT", "WEB")}
    ix.titles = {finder.stem("web")}
    assert set(ix.places("orders for DE and IT", {1})) == {"DE", "IT"} and set(ix.places("for WEB only", {1})) == {"WEB"}
    assert not ix.places("nombre de commandes", {1}) and not ix.places("is it normal?", {1}) and not ix.places("web services", {1}) and not ix.places("ORDERS DE HIER", {1})


def test_no_name_is_lost_between_two_readings(data, monkeypatch):
    """A word of the question that neither the known figure nor a condition takes: the LLM reads the question, nothing is dropped without a word."""
    from supagent.light import finder

    ix = finder.index()
    monkeypatch.setattr(ix, "said_values", {*ix.said_values, "north"})
    monkeypatch.setattr(type(ix), "places", lambda *_a, **_k: {})
    llm = Talk(form(**COUNT))
    _ask(monkeypatch, "failed parcel runs per day last week, for north only", llm)
    assert llm.asked


def test_by_day_without_a_date_is_two_weeks(data, monkeypatch):
    """Seen: "orders per day by channel": two lines, one of them of half an hour."""
    from tests.test_several_0180 import one as figure, told

    for q, line in (("runs per day", "last 15 days (10/09 00:00"), ("nombre de runs par jour", "15 derniers jours (10/09 00:00"), ("runs per week", "last 8 weeks"), ("runs per hour", "last 24 hours")):
        text = _ask(monkeypatch, q, Talk(told(figure("runs", only=[]))))[0]
        assert line in text, text


def test_no_zero_before_the_first_record(data, monkeypatch):
    from superset import db

    from supagent.light import finder, several
    from supagent.models import KObject
    from tests.test_several_0180 import one as figure, told

    o = db.session.get(KObject, data.index.id)
    o.stats = {**(o.stats or {}), "time_range": ["2026-08-15T00:00:00", "2026-09-24T22:32:00"], "profiled_on": "2026-09-24"}
    db.session.commit()
    finder.index(fresh=True)
    text = _ask(monkeypatch, "runs per week", Talk(told(figure("runs", only=[]))))[0]
    assert "| Mon 03/08 |" not in text and "| Mon 10/08 | 750 |" in text and "The first record is of 15/08/2026: nothing is known of the days before." in text, text
    text = _ask(monkeypatch, "runs per day", Talk(told(figure("runs", only=[]))))[0]
    assert "The first record" not in text and "| Thu 10/09 | 720 |" in text, text
    assert several.begins_on([(987654, [], {})], several.Plan(["x"], "@day")) is None and several.begins_on([(o.id, [], {})], several.Plan(["x"], "ROBOT")) is None


@pytest.fixture()
def known_elsewhere(by_robot, data, monkeypatch):  # noqa: F811
    """EMEA is a region of a metric, and no field of the runs says a region; SHOP is a word of a title only."""
    from supagent.light import finder

    ix = finder.index()
    monkeypatch.setitem(ix.values, "emea", [("label", data.index.source_id, "region", "node_load1", "emea")])
    ix.titles = {*ix.titles, "shop"}
    ix.in_name = {**ix.in_name, "shop": 1} if isinstance(ix.in_name, dict) else {*ix.in_name, "shop"}
    return by_robot


@pytest.mark.parametrize("q, said", (("in EMEA", "no region here"), ("and for EMEA?", "no region here"), ("et pour EMEA ?", "pas de region ici"), ("and for SHOP?", "nothing in this source says *SHOP*"), ("only SHOP", "nothing in this source says *SHOP*")))
def test_a_name_that_the_figure_cannot_have_is_said_and_forgotten(known_elsewhere, monkeypatch, q, said):
    """Seen: the same list again with a note, then "only FR": "not limited to emea, FR", and it was limited to FR; "and for SHOP?": 19 seconds and a load called CPU."""
    text, trace, a = _then(monkeypatch, known_elsewhere, q)
    assert a.calls == 0 and said in text and " status, " in text and "robot" in text and "run id" not in text and "| " not in text, text
    text, _t, a = _then(monkeypatch, trace, "only robot-3")
    assert "**78**" in text and "EMEA" not in text.upper().replace("ROBOT", ""), text


@pytest.mark.parametrize("q, there", (("on MONDAY", "Monday 21 September"), ("in Q3", "01/07 to 24/09"), ("and in SEPTEMBER?", "01/09 to 24/09")))
def test_a_period_in_capitals_is_no_name(by_robot, monkeypatch, q, there):
    text = _then(monkeypatch, by_robot, q)[0]
    assert there in text and "| robot-3 |" in text and "nothing in this source" not in text, text


@pytest.mark.parametrize("q, there", (
    ("compare", "compared with Tuesday 22 September"), ("compared with before", "compared with Tuesday 22 September"), ("compared to the previous period?", "compared with Tuesday 22 September"),
    ("is it worse than before?", "compared with Tuesday 22 September"), ("is it worse than last week?", "compared with Wednesday 16 September"), ("did it get worse than last week?", "compared with Wednesday 16 September"),
    ("is it better than the week before?", "compared with Wednesday 16 September"), ("est-ce pire que la semaine derni\u00e8re ?", "compar\u00e9 \u00e0 mercredi 16 septembre"),
    ("c'est mieux qu'hier ?", "compar\u00e9 \u00e0 hier"), ("c'est mieux qu'avant ?", "compar\u00e9 \u00e0 mardi 22 septembre")))
def test_worse_than_another_date(one, by_robot, monkeypatch, q, there):
    """Seen: "is it worse than yesterday?" and "compare": twelve seconds of the LLM, or "I do not know POOL_10", for what the program reads by itself."""
    for start in (one, ("", by_robot)):
        text = _chain(monkeypatch, start, q)
        assert there in text and "**150**" in text, text


@pytest.mark.parametrize("q, there", (
    ("in % last week", ("**20%**, 14/09 to 20/09", "**5,040**")), ("what was the total last week?", ("**1,008**", "**5,040**")), ("quel \u00e9tait le total la semaine derni\u00e8re ?", ("**1\u202f008**", "**5\u202f040**")),
    ("when was the peak last week?", ("| Mon 14/09 | 144 |", "| Sun 20/09 | 144 |")), ("and the total?", ("**150**", "**Records**: **720**"))))
def test_what_is_done_to_the_answer_is_done_at_the_date_asked(one, monkeypatch, q, there):
    """Seen: the date dropped ("the total last week": the one of yesterday), or what was asked of it ("the peak last week": one number)."""
    text = _chain(monkeypatch, one, q)
    assert all(x in text.replace("\u00a0", "\u202f") for x in there), text


@pytest.mark.parametrize("q, there", (("and the worst today?", "yesterday"), ("the least last week?", "**robot-1** has the fewest failed runs: **168**"), ("only the top 2 this week", "| robot-2 | 190 |"),
                                      ("which one is getting worse this week?", "biggest increase"), ("in % last week", "**50%**")))
def test_a_list_and_another_date(by_robot, monkeypatch, q, there):
    text = _chain(monkeypatch, ("", by_robot), q)
    assert there in text or q.startswith("and the worst") and "today" in text and text.startswith("**robot-3**"), text


def test_the_total_of_one_name_is_the_figure_itself(by_robot, monkeypatch):
    """Seen: "by region", "only EMEA", "and the total?": 29 seconds and the network traffic of EMEA."""
    text = _chain(monkeypatch, ("", by_robot), "only robot-3", "and the total?")
    assert "**78**" in text and "robot-3" in text and "| " not in text, text
    text = _chain(monkeypatch, ("", by_robot), "only robot-3 and robot-2", "by zone", "and the total?")
    assert "**126**" in text and "(robot-3, robot-2)" in text, text


@pytest.fixture()
def lines(data, monkeypatch):  # noqa: F811
    from tests.test_several_0180 import one as figure, told

    return _ask(monkeypatch, "average duration by robot yesterday", Talk(told(figure("average duration", calculate="average", field="DURATION_S", only=[]), by="ROBOT")))


def test_the_peak_of_a_list_of_averages_is_of_each(lines, monkeypatch):
    """Seen: the response time of three applications, "at what time was it the worst?": the average of the three."""
    text = _chain(monkeypatch, lines, "when was the peak?")
    assert "| Hour | robot-1 | robot-2 | robot-3 |" in text, text
    text = _chain(monkeypatch, lines, "only robot-3 and robot-2", "when was the peak?")
    assert "| Hour | robot-3 | robot-2 |" in text, text


def test_a_figure_limited_to_a_name_is_not_split_by_it(data, monkeypatch):  # noqa: F811
    """Seen: the latency of two desks "by desk": a table with nothing on its diagonal, and "RATES has the highest latency RATES"."""
    from tests.test_several_0180 import one as figure, told

    two = [figure(f"duration {r}", calculate="average", field="DURATION_S", only=[f"ROBOT={r}"]) for r in ("robot-1", "robot-3")]
    text = _ask(monkeypatch, "compare the duration of robot-1 and robot-3 yesterday", Talk(told(*two, by="ROBOT")))[0]
    assert "- **Duration robot-1**: **104.5 s**" in text and "- **Duration robot-3**: **104.5 s**" in text and "| " not in text, text


@pytest.mark.parametrize("q, form_, there, never", (
    ("failed runs of robot-1 and robot-3 yesterday", {}, ("| robot-3 | 78 |", "| robot-1 | 24 |"), "robot-2"),
    ("failed runs of robot-1 and robot-3 yesterday", {"only": ["STATUS=FAILED", "ROBOT=robot-1"]}, ("| robot-3 | 78 |", "| robot-1 | 24 |"), "robot-2"),
    ("failed runs of robot-1 and robot-3 yesterday", {"only": ["STATUS=FAILED", "ROBOT=robot-1", "ROBOT=robot-3"]}, ("| robot-3 | 78 |", "| robot-1 | 24 |"), "robot-2"),
    ("failed runs of robot-1 and robot-3 by zone yesterday", {"by": "ZONE"}, ("| SOUTH | 78 |", "| NORTH | 24 |"), "126"),
    ("failed runs in NORTH and SOUTH yesterday", {}, ("| SOUTH | 126 |", "| NORTH | 24 |"), "ZONE = NORTH and ZONE = SOUTH"),
    ("failed runs of robot-1 and robot-3 together yesterday", {}, ("**102**",), "| "), ("total failed runs of robot-1 and robot-3 yesterday", {"only": ["STATUS=FAILED", "ROBOT=robot-1|robot-3"]}, ("**102**",), "| "),
    ("failed runs of robot-1 or robot-3 yesterday", {"only": ["STATUS=FAILED", "ROBOT=robot-3"]}, ("**102**",), "| "),
    ("total failed runs of robot-1 and robot-3 yesterday", {"by": "ROBOT", "only": ["STATUS=FAILED", "ROBOT=robot-1|robot-3"]}, ("**102**",), "| "),
    ("runs FAILED and SUCCESS of robot-1 yesterday", {"only": ["STATUS=FAILED|SUCCESS"]}, ("**240**",), "| "),
    ("runs that are FAILED and not SUCCESS yesterday", {}, ("**150**",), "**720**"), ("runs of robot-1 which are not in SOUTH yesterday", {"only": []}, ("**240**", "ZONE is not SOUTH"), "ZONE = SOUTH")))
def test_every_name_of_the_question_counts(data, monkeypatch, q, form_, there, never):  # noqa: F811
    """Whatever the LLM leaves out of its form: the first name alone was read, or "one and the other", that no record is."""
    for _twice in range(2):                                    # (asked again: from what was kept)
        text = _ask(monkeypatch, q, Talk(form(**{**COUNT, "only": ["STATUS=FAILED"], **form_})))[0]
        assert all(x in text for x in there) and never not in text, text


def test_two_dates_compared_are_not_the_names_before(by_robot, monkeypatch):
    """Seen: two applications, "only EMEA", "compare": "for all together (nothing in it says which application)"."""
    for s in by_robot:
        if (s.get("args") or {}).get("state"):
            s["args"]["state"]["things"] = [{"robot": "robot-1"}, {"robot": "robot-3"}]
    text = _chain(monkeypatch, ("", by_robot), "by zone", "only NORTH", "and the total?", "compare")
    assert "compared with Tuesday 22 September" in text and "nothing in it says" not in text and "**24** (yesterday)" in text, text


@pytest.mark.parametrize("q", ("without France", "sans France", "remove Returns"))
def test_a_word_is_no_unknown_name(q):
    """Seen: "without France" after a list by country (FR, DE): "I do not know France", where the LLM reads FR."""
    from supagent.light import steps

    assert steps.nobody_out(q) == "" and steps.nobody_out("without PRICE") == "PRICE" and steps.nobody_out("without srv-9") == "srv-9"


def test_a_name_that_the_data_have_is_never_unknown(data, monkeypatch):  # noqa: F811
    """Seen: "is the wait of POOL_10 worse than yesterday?", nothing says a wait: "I do not know POOL_10"."""
    from supagent.light import agent as A

    a = A.LightAgent("admin")
    a.last, a.now, a.french = {}, dt.datetime(2026, 9, 24, 23, 32), False
    monkeypatch.setattr(A.LightAgent, "_never_heard", staticmethod(lambda *_a: False))
    from supagent.light import lookup

    monkeypatch.setattr(lookup, "find", lambda *_a, **_k: lookup.Found(whole=True))
    assert a._of_name("robot-9", "how is robot-9 doing?", []) == ""
    monkeypatch.setattr(A.LightAgent, "_never_heard", staticmethod(lambda *_a: True))
    assert "I do not know **robot-9**" in a._of_name("robot-9", "how is robot-9 doing?", [])


def test_the_name_of_a_figure_stays_when_a_channel_is_chosen(by_robot):
    """Seen: "revenue by channel" (never the test channel), "compare WEB and STORE": "sum of AMOUNT_EUR in ... where ...", its name lost."""
    from supagent.light.agent import LightAgent

    how = {"agg": "sum", "only": [["STATUS", "=", ["PAID"]], ["CHANNEL", "!=", ["TEST"]]], "part": [], "called": "revenue"}
    assert LightAgent._instead(how, {"channel": "WEB"})["called"] == "revenue"
    assert "called" not in LightAgent._instead(how, {"status": "REFUNDED"})


def test_a_short_name_is_taken_out_as_a_word(data):  # noqa: F811
    """Seen: "orders in FR and DE": without the letters "de", "orders" was "or rs": the subject was lost, and the shipments were read. "How is IT doing?" and "capacity" too."""
    from supagent.light.agent import LightAgent
    from supagent.light.finder import stem

    assert LightAgent._own_words("failed parcel runs in UN and ED yesterday", ["UN", "ED"]) == LightAgent._own_words("failed parcel runs yesterday")
    assert stem("runs") in LightAgent._own_words("runs in UN", ["UN"])


def test_two_names_are_not_remembered_as_one():
    """Seen: "de" is a small word: "orders in FR and DE", then "orders in FR": the two countries again, from what was kept."""
    from supagent.light import known
    from tests.test_light_mode import NOW

    def key(q, names):
        return known.key(q, {}, NOW, False, "", names)
    assert key("orders in FR and DE yesterday", ["FR", "DE"]) != key("orders in FR yesterday", ["FR"]) != key("orders yesterday", [])
    assert key("orders in FR and DE yesterday", ["FR", "DE"]) == key("orders in FR and DE last week", ["FR", "DE"])


def test_the_names_of_one_question_are_no_part_of_a_figure(data, monkeypatch):  # noqa: F811
    """Seen: "orders in FR and DE" was kept as the figure "fr orders"; "orders in FR and IT" then read "country = IT and country = FR or DE": 0."""
    first = _ask(monkeypatch, "failed runs in NORTH and SOUTH yesterday", Talk(form(**{**COUNT, "only": ["STATUS=FAILED", "ZONE=NORTH|SOUTH"]})))[0]
    assert "| SOUTH | 126 |" in first, first
    text = _ask(monkeypatch, "failed runs in SOUTH yesterday", Talk(form(**{**COUNT, "only": ["STATUS=FAILED", "ZONE=SOUTH"]})))[0]
    assert "**126**" in text and "NORTH" not in text, text


@pytest.mark.parametrize("given, read", [
    (["CHANNEL=WEB|CHANNEL=APP"], ["CHANNEL=WEB|APP"]), (["CHANNEL = WEB or channel = APP"], ["CHANNEL = WEB|APP"]), (["CHANNEL!=WEB and CHANNEL!=APP"], ["CHANNEL!=WEB|APP"]),
    (["CHANNEL=WEB and COUNTRY=FR"], ["CHANNEL=WEB", "COUNTRY=FR"]), (["CHANNEL=WEB, COUNTRY=FR|COUNTRY=DE"], ["CHANNEL=WEB", "COUNTRY=FR|DE"]), (["LONG_S>10 && LONG_S<20"], ["LONG_S>10", "LONG_S<20"]),
    (["CHANNEL IN ('WEB', 'APP') and COUNTRY=FR"], ["CHANNEL=WEB|APP", "COUNTRY=FR"]), (["CHANNEL not in (WEB, APP)"], ["CHANNEL!=WEB|APP"]),
    (["CHANNEL=black and white"], ["CHANNEL=black and white"]), (["CHANNEL=x|color=red"], ["CHANNEL=x|color=red"])])      # (a field nobody has: it is part of the value)
def test_a_condition_is_read_however_it_is_written(given, read):
    """The LLM wrote "CHANNEL=WEB|CHANNEL=APP", which says what was asked; it was refused twice, and another figure was read."""
    from supagent.light import asking

    assert asking._one_by_one(given, ["CHANNEL", "COUNTRY", "LONG_S"]) == read


def test_one_condition_is_about_one_field():
    from supagent.light import asking

    with pytest.raises(asking.Wrong, match="one condition is about one field"):
        asking._one_by_one(["CHANNEL=WEB|COUNTRY=FR"], ["CHANNEL", "COUNTRY"])


@pytest.mark.parametrize("only", ["ROBOT=robot-1|ROBOT=robot-3", "ROBOT=robot-1 or ROBOT=robot-3", "ROBOT=robot-1, robot-3", "ROBOT=robot-1 or robot-3"])
def test_either_one_is_counted_however_the_llm_writes_it(data, monkeypatch, only):  # noqa: F811
    text = _ask(monkeypatch, "total of the failed parcel runs of robot-1 and robot-3 yesterday", Talk(form(source="S1", calculate="count", name="failed parcel runs", only=["STATUS=FAILED", only])))[0]
    assert "**102**" in text, text


def test_a_field_in_capitals_is_no_subject_beside_other_words(data, monkeypatch):  # noqa: F811
    """APP was a value of the orders and the name of a field elsewhere: the LLM gave no form, and the answer counted that other index."""
    text = _ask(monkeypatch, "parcels weighed from ZONE yesterday", Talk("nothing"))[0]
    assert "by ZONE" not in text and "by zone" not in text, text


def test_a_figure_kept_is_told_in_the_words_of_the_question(data):  # noqa: F811
    """A French person asked first: the English answer after it had "commandes" as its title."""
    from supagent.light.routing import Chosen

    r = Chosen(["order"], ask="index:orders", calculate="count", called={"fr": "commandes"})
    assert 'the figure "orders"' in r.told("orders by country") and 'the figure "commandes"' in r.told("commandes par pays") and 'the figure "commandes"' in r.told("how many?")


@pytest.mark.parametrize("name, how, said", [
    ("runs (STATUS = FAILED and ROBOT = a or b or c)", {}, "runs (STATUS = FAILED and ROBOT = a or b or c)"), ("Total pnl total (a, b, a)", {}, "Total pnl (a, b, a)"),
    ("batch jobs fail (night)", {"only": [["STATUS", "=", ["FAILED"]]]}, "failed batch jobs (night)"), ("batch jobs fail", {"only": [["STATUS", "=", ["FAILED"]]]}, "failed batch jobs")])
def test_what_is_beside_a_title_is_as_it_was_written(name, how, said):
    from supagent.light import several

    assert several.as_noun(name, how) == said


def test_a_long_title_is_not_cut_inside_what_is_beside_it(data, monkeypatch):  # noqa: F811
    long = "failed parcel runs of the night (ROBOT = robot-1 or robot-2 or robot-3)"
    text = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(source="S1", calculate="count", name=long, only=["STATUS=FAILED"], by="ROBOT")))[0]
    head = text.partition("Source")[0]
    assert "**78**" in text and head.count("(") == head.count(")"), text
