"""(0.22.0) What a question points at: the index that it names and a chart that is given as the example. Seen on a platform: "only on the runs index" was looked for among the values of the data, an index
that had ended weeks before was read in the place of its twin, whose name differs by one sign, and the title of a chart became a condition. Then what is asked: a value is one field, "errors" is
what went wrong, a text is shown, and nothing found is explained."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import cards_of, data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401
from tests.test_tries_0201 import labelled  # noqa: F401

COUNT = {"source": "S1", "calculate": "count"}
OVER = NOW - dt.timedelta(days=35)


@pytest.fixture()
def twin(labelled):  # noqa: F811
    """Beside "parcel-runs", which goes on, "parcel_runs": the same fields, no record since five weeks. And "parcel-returns", of something else."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    fields = [("STARTED_AT", "date", {}), ("STATUS", "keyword", {"values": ["FAILED", "SUCCESS"], "cardinality": 2}), ("ROBOT", "keyword", {"values": ["robot-1", "robot-2", "robot-3"], "cardinality": 3}),
              ("ZONE", "keyword", {"values": ["NORTH", "SOUTH"], "cardinality": 2}), ("DURATION_S", "double", {}), ("ERROR_CATEGORY", "keyword", {"values": ["BATTERY", "JAM"], "cardinality": 2}),
              ("RUN_ID", "keyword", {"values": ["a1", "a2"], "cardinality": 9000})]
    span = {"time_field": "STARTED_AT", "profiled_on": f"{NOW:%Y-%m-%d}"}
    more = [KObject(source_id=data_.source, kind="index", name=n, stats={**span, "time_range": [f"{NOW - dt.timedelta(days=90):%Y-%m-%d %H:%M}", f"{last:%Y-%m-%d %H:%M}"]}) for data_ in (labelled,)
            for n, last in (("parcel_runs", OVER), ("parcel-returns", NOW))]
    more += [KObject(source_id=labelled.source, kind="field", parent="parcel_runs", name=n, data_type=ty, stats=st) for n, ty, st in fields]
    more += [KObject(source_id=labelled.source, kind="field", parent="parcel-returns", name=n, data_type=ty, stats=st) for n, ty, st in (("STARTED_AT", "date", {}), ("REASON", "keyword", {"values": ["BROKEN", "LATE"], "cardinality": 2}))]
    labelled.con.execute(f"""CREATE TABLE "parcel_runs" AS SELECT * FROM "parcel-runs" WHERE "STARTED_AT" < TIMESTAMP '{OVER}'""")
    labelled.con.execute("""CREATE TABLE "parcel-returns" AS SELECT "STARTED_AT", 'LATE' AS "REASON" FROM "parcel-runs" WHERE "ROBOT" = 'robot-1'""")
    db.session.add_all(more)
    before = dict(labelled.index.stats)
    index = db.session.get(KObject, labelled.index.id)
    index.stats = {**before, **span, "time_range": [f"{NOW - dt.timedelta(days=40):%Y-%m-%d %H:%M}", f"{NOW:%Y-%m-%d %H:%M}"]}
    db.session.commit()
    ids = [o.id for o in more]
    finder._STATE.update(index=None, checked=0.0)
    yield labelled
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def names(found):
    return [n for _s, n in found]


# --------------------------------------------------------------------------- the index that is named
@pytest.mark.parametrize("q, typed, found, rest", [
    ("failed runs only on the parcel_runs index", "parcel_runs", ["parcel_runs"], "failed runs"), ("failed runs in the parcel-runs* index", "parcel-runs*", ["parcel-runs"], "failed runs"),
    ("failed runs of the index parcel-returns today", "parcel-returns", ["parcel-returns"], "failed runs today"), ("les \u00e9checs dans l'index parcel_runs seulement", "parcel_runs", ["parcel_runs"], None),
    ("failed runs in parcel_runs by robot", "parcel_runs", ["parcel_runs"], "failed runs by robot"), ("the parcel returns index", "parcel returns", ["parcel-returns"], ""),
    ("failed runs of robot-1", None, [], None), ("which index has the runs?", None, [], None), ("failed runs on the lorry index", None, [], None), ("runs with ERROR_CATEGORY = JAM", None, [], None), ("a returns table", None, [], None), ("table returns by reason", None, [], None),
    ("the parcel-returns table", "parcel-returns", ["parcel-returns"], "")])
def test_an_index_is_named_whatever_stands_between_its_words(twin, q, typed, found, rest):
    from supagent.light import pointed

    some = pointed.indices(q, {twin.source})
    assert ([n.typed for n in some], names(some[0].found) if some else []) == ([typed] if typed else [], found)
    if rest is not None:
        assert pointed.without(q, some) == rest
    assert pointed.having("", {twin.source}) == (-1, []) and pointed.having("runs", {twin.source})[0] == 1 and pointed.having("parcel*", {twin.source})[0] == 2


def test_only_the_index_that_is_named_is_read(twin, monkeypatch):
    twin.asked.clear()
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    answer, _t, agent = _ask(monkeypatch, "how many failed runs yesterday, only on the parcel-runs* index?", Talk(*llm))
    assert agent.readings and all('"parcel-runs"' in s for s in twin.asked) and "documents in parcel-runs" in answer, (answer, twin.asked)
    answer, trace, agent = _ask(monkeypatch, "how many failed runs yesterday in the parcel_runs index?", Talk(*llm))
    assert "`parcel_runs` has ended. `parcel-runs` has the same name, but for a sign, and goes on" in answer and "No record at all" not in answer, answer
    assert agent.choices == ["how many failed runs yesterday in parcel-runs?"] and any((t.get("args") or {}).get("choices") == agent.choices for t in trace)      # (one click asks it there)
    answer, _t, _a = _ask(monkeypatch, "combien de runs en \u00e9chec hier dans l'index parcel_runs ?", Talk(*llm))
    assert "`parcel_runs` est termin\u00e9" in answer, answer


def test_the_question_before_is_asked_of_the_index_that_is_named_then(twin, monkeypatch):
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    _a1, trace, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(*llm))
    twin.asked.clear()
    answer, _t, agent = _ask(monkeypatch, "only on the parcel-runs index", Talk(*llm), earlier=[Said(trace)])
    assert agent.readings and "failed runs" in answer.lower() and all('"parcel-runs"' in s for s in twin.asked), (answer, twin.asked)


def test_a_part_of_a_name_that_several_have_is_asked_back(twin, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "how many records today on the parcel index?", Talk())
    assert agent.state == "unclear" and "1. parcel-" in answer and all("parcel-" in c for c in agent.choices) and len(agent.choices) == 2, (answer, agent.choices)      # (the one that ended is not offered)


def test_an_index_of_a_database_that_this_person_may_not_query_is_said(twin, monkeypatch):
    from supagent.light import agent as A

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {987651})
    answer, _t, agent = _ask(monkeypatch, "how many failed runs on the parcel-runs index?", Talk())
    assert not agent.readings and "parcel-runs" in answer and "may not query" in answer, answer


# --------------------------------------------------------------------------- a chart as the example
@pytest.fixture()
def chart(twin):
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import BoardCard

    spec = {"index": "parcel-runs", "time": "STARTED_AT", "filter": [{"bool": {"filter": [{"term": {"STATUS": "FAILED"}}], "must_not": [{"match_phrase": {"ZONE": "SOUTH"}}]}}],
            "parts": [{"buckets": [{"field": "ERROR_CATEGORY.keyword"}]}]}
    card = BoardCard(system="osd", board="b77", panel="p77", title="[Runs] Breakdown of the stops", board_title="Robots", uses=["index:parcel-runs"], spec=spec)
    db.session.add(card)
    db.session.commit()
    ident = card.id
    finder._STATE.update(index=None, checked=0.0)
    yield card
    db.session.rollback()
    db.session.delete(db.session.get(BoardCard, ident))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


@pytest.mark.parametrize("q, empty, yes", [
    ("we should have errors, see this chart to know how to query: X", False, True), ("failed runs, like the chart X", False, True), ("comme dans le graphique X", False, True), ("see the chart X", True, True),
    ("see the chart X", False, False), ("open the dashboard X", False, False), ("how many failed runs?", True, False), ("failed runs by robot as a chart", True, False), ("as in the [Runs] Breakdown of the stops chart", False, True),
    ("draw the failed runs using a line chart", False, False), ("les \u00e9checs comme un graphique", False, False), ("failed runs as bar chart", False, False)])
def test_a_chart_is_an_example_or_is_read_itself(q, empty, yes):
    from supagent.light import pointed

    assert pointed.is_example(q, empty) is yes


def test_what_a_chart_says_of_how_to_ask(chart):
    from supagent.light import pointed

    got = pointed.chart("we should have errors, see this chart to know how to query [Runs] Breakdown of the stops", lambda d: True)
    assert (got.index, got.time, got.by, got.only) == ("parcel-runs", "STARTED_AT", ["ERROR_CATEGORY"], [("STATUS", "=", ("FAILED",)), ("ZONE", "!=", ("SOUTH",))])
    assert "Breakdown" not in got.rest and got.said == "STATUS = FAILED, ZONE != SOUTH" and not pointed.asks_itself(got.rest) and pointed.asks_itself("how many errors")
    for q in ("failed runs as in the [Runs] Breakdown of the stops chart", "failed runs like the chart [Runs] Breakdown of the stops"):
        assert pointed.chart(q, lambda d: True).ident == chart.id and pointed.chart(q, lambda d: True).rest == "failed runs"
    assert pointed.chart("runs breakdown of the stops, like the chart of yesterday", lambda d: True) is None      # (what is asked, not the chart)
    assert pointed.chart("as the chart [Runs] Breakdown of the stops", lambda d: False) is None and pointed.chart("as the chart of nothing", lambda d: True) is None


def test_the_question_is_asked_as_the_chart_asks(chart, twin, monkeypatch):
    twin.asked.clear()
    llm = [form(name="runs", by="ROBOT", **COUNT)] * 2
    answer, _t, agent = _ask(monkeypatch, "how many runs yesterday by robot, like the chart [Runs] Breakdown of the stops?", Talk(*llm))
    assert agent.readings and "Breakdown of the stops" in answer.split("\n")[0] and "parcel-runs" in answer.split("\n")[0], answer
    assert any("\"STATUS\" = 'FAILED'" in s and "SOUTH" in s for s in twin.asked), twin.asked


@pytest.mark.parametrize("dsl, said", [
    ({"terms": {"A": ["x", "y"]}}, [("A", "=", ("x", "y"))]), ({"match_phrase": {"A": {"query": "x"}}}, [("A", "=", ("x",))]), ({"range": {"A": {"gte": 1}}}, []), ({"term": {"A": ""}}, []), ("x", []),
    ({"bool": {"should": [{"term": {"A": "x"}}, {"term": {"A": "y"}}]}}, [("A", "=", ("x", "y"))]), ({"bool": {"should": [{"term": {"A": "x"}}, {"term": {"B": "y"}}]}}, []), ({"bool": 1}, []),
    ({"bool": {"must_not": {"term": {"A": "x"}}}}, [("A", "!=", ("x",))])])
def test_the_plain_conditions_of_a_query(dsl, said):
    from supagent.light import pointed

    assert pointed._conditions(dsl) == said


def test_a_superset_chart_says_its_conditions_too(ctx, monkeypatch):
    from supagent.knowledge import charts as K
    from supagent.light import pointed

    monkeypatch.setattr(pointed.db, "session", NS(get=lambda model, i: NS(datasource=NS(), params="") if i else None))
    monkeypatch.setattr(K, "_params", lambda s: {})
    monkeypatch.setattr(K, "time_column", lambda p, ds: "SENT_AT")
    monkeypatch.setattr(K, "dims_of", lambda p, t: ["SITE", {"sql": "x"}])
    monkeypatch.setattr(K, "filters_of", lambda p, skip: ([{"col": "STATE", "op": "IN", "val": ["LOST", None]}, {"col": "SITE", "op": "==", "val": "NORTH"}, {"col": "N", "op": ">", "val": 3}], []))
    out = pointed.Chart(1, "t", "")
    pointed._read(NS(system="superset", spec={"chart": 5}), out)
    assert (out.time, out.by, out.only) == ("SENT_AT", ["SITE"], [("STATE", "=", ("LOST",)), ("SITE", "=", ("NORTH",))])
    gone = pointed.Chart(1, "t", "")
    pointed._read(NS(system="superset", spec={}), gone)
    assert gone.only == [] and gone.time == ""


# --------------------------------------------------------------------------- the twin that goes on, what went wrong
def test_an_index_that_has_ended_gives_its_place_to_its_twin(twin):
    from supagent.light import asking, finder

    q = "failed runs today by robot"
    some = asking.cards(q, finder.words_of(q), {twin.source}, lambda d: True, since=NOW - dt.timedelta(hours=12))
    old, new = (next(c for c in some if c.name == n) for n in ("parcel_runs", "parcel-runs"))
    assert old.over is not None and new.over is None
    got = lambda card, by=("ROBOT",): {"card": card, "measure": (card.idents.get("ROBOT", 0), list(by), {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]]})}  # noqa: E731
    assert asking.goes_on(got(old), some, q) is new and asking.goes_on(got(new), some, q) is None
    assert asking.goes_on(got(old), some, "failed runs of parcel_runs") is None and asking.goes_on(got(old, ["GONE"]), some, q) is None      # (it is named; the other has not that field)


def test_errors_are_the_records_that_went_wrong(labelled):  # noqa: F811
    from supagent.light import proof

    card = cards_of("the errors by category", labelled)[0]
    assert proof.failing(card) == [["STATUS", "=", ["FAILED"]]]
    card.values["STATUS"] = ["DONE", "GOING"]
    assert proof.failing(card, ["ERROR_CATEGORY"]) == [["ERROR_CATEGORY", "is", ["set"]]] == proof.failing(card)


def test_a_value_that_no_record_has_now_is_explained(labelled, monkeypatch):  # noqa: F811
    """"Errors" was read as one word of the state, and no record had it: the word for a failure that they have is read in its place, or what the field holds is said."""
    from superset.extensions import db

    from supagent.models import KObject

    ident = labelled.fields["STATUS"].id
    field = db.session.get(KObject, ident)
    before = dict(field.stats)
    try:
        field.stats = {**before, "values": ["FAILED", "KO", "SUCCESS"], "cardinality": 3}
        db.session.commit()
        labelled.con.execute("""UPDATE "parcel-runs" SET "STATUS" = 'KO' WHERE "STATUS" = 'FAILED'""")
        answer, _t, _a = _ask(monkeypatch, "how many runs with errors yesterday?", Talk(*[form(name="errors", **{**COUNT, "only": ["STATUS=FAILED"]})] * 3))
        assert "STATUS" in answer and "KO" in answer and "150" in answer, answer
        labelled.con.execute("""UPDATE "parcel-runs" SET "STATUS" = 'SUCCESS'""")
        answer, _t, _a = _ask(monkeypatch, "how many runs with errors yesterday?", Talk(*[form(name="errors", **{**COUNT, "only": ["STATUS=FAILED"]})] * 3))
        assert "SUCCESS (720)" in answer, answer
        labelled.con.execute("""DELETE FROM "parcel-runs" WHERE "ROBOT" = 'robot-1' AND "STARTED_AT" >= TIMESTAMP '%s'""" % (NOW - dt.timedelta(days=3)))
        answer, _t, _a = _ask(monkeypatch, "how many runs of robot-1 with errors yesterday?", Talk(*[form(name="errors", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-1"]})] * 3))
        assert "No record at all" in answer and "whatever its STATUS" in answer, answer
    finally:
        db.session.rollback()
        db.session.get(KObject, ident).stats = before
        db.session.commit()


@pytest.mark.parametrize("readings, yes", [
    ([], False), ([NS(status="empty", lines=[], blank=0, zero=False)], True), ([NS(status="quiet", lines=[], blank=0, zero=False)], True), ([NS(status="quiet", lines=[], blank=5, zero=False)], False),
    ([NS(status="ok", lines=[NS(value=0.0)], blank=0, zero=True)], True), ([NS(status="ok", lines=[NS(value=2.0)], blank=0, zero=False)], False),
    ([NS(status="empty", lines=[], blank=0, zero=False), NS(status="ok", lines=[NS(value=2.0)], blank=0, zero=False)], False)])
def test_nothing_was_found(readings, yes):
    from supagent.light import tries

    assert tries.none(readings) is yes


# --------------------------------------------------------------------------- the texts of the records
@pytest.mark.parametrize("q", ["show me the error text of robot-3 yesterday", "the error texts of robot-3 yesterday"])
def test_the_texts_that_are_asked_are_shown(labelled, monkeypatch, q):  # noqa: F811
    answer, _t, agent = _ask(monkeypatch, q, Talk(*[form(name="error text", by="ERROR_CATEGORY", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})] * 2))
    assert agent.readings and "the arm stopped, code" in answer, answer


def test_a_condition_that_the_form_lost_and_that_was_put_back_is_not_said_to_be_missing(labelled):  # noqa: F811
    from supagent.light import agent as A
    from supagent.security import acting_as

    with acting_as("admin"):
        agent = A.LightAgent("admin", llm=Talk())
        agent._say_notes([("left out", {"what": "ROBOT=robot-1", "why": "no value"}), ("left out", {"what": "ZONE=EAST", "why": "no value"}), ("left out", {"what": "ZONE != NORTH", "why": "no value"})])
        assert len(agent._form_first) == 3
        agent._put_back(NS(where={"robot": "robot-1"}, measures=[(1, [], {"only": [["ZONE", "=", ["NORTH"]]]})]))
    assert len(agent._form_first) == 2 and not any("robot-1" in x for x in agent._form_first)


# --------------------------------------------------------------------------- "Normal" is only said of what was read
@pytest.mark.parametrize("french, n", [(False, 1), (False, 3), (True, 1), (True, 3)])
def test_normal_is_not_said_when_what_measures_it_may_not_be_read(ctx, french, n):
    from supagent.light import say

    normal = say.text("one_normal" if n == 1 else "all_normal", french, n=str(n))
    got = say.not_all_read(f"{normal} The rest stays.", french)
    assert normal not in got and got.startswith(say.text("rest_normal", french)) and got.endswith("The rest stays.")
    assert say.not_all_read("2 figures are unusual.", french) == "2 figures are unusual."


@pytest.mark.parametrize("label, a, b, moves", [
    ("last 3 hours", dt.datetime(2026, 9, 24, 20, 2), dt.datetime(2026, 9, 24, 23, 2), (dt.datetime(2026, 9, 25, 0, 32), dt.datetime(2026, 9, 25, 3, 32))),
    ("yesterday", dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), None), ("last month", dt.datetime(2026, 8, 1), dt.datetime(2026, 9, 1), None), ("23/09", dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), None),
    ("now", dt.datetime(2026, 9, 24, 23, 0), dt.datetime(2026, 9, 24, 23, 2), None)])
def test_a_period_that_went_on_until_the_question_goes_on(ctx, label, a, b, moves):
    """Seen: a question of 16:59 that was read until 16:39, when the first one was asked. "Yesterday" stays the day that it was, also after midnight."""
    from supagent.light import agent as A
    from supagent.security import acting_as

    with acting_as("admin"):
        agent = A.LightAgent("admin", llm=Talk())
        agent.now, agent.french = dt.datetime(2026, 9, 25, 3, 32), False
        got = agent._kept_window({"period": [a.isoformat(), b.isoformat(), label, True], "french": False})
        assert ((got.start, got.end), got.label) == (moves or (a, b), label)
        assert agent._kept_window({"period": [a.isoformat(), b.isoformat(), label, False]}) is None and agent._kept_window({}) is None
        agent.french = True
        assert agent._kept_window({"period": [a.isoformat(), b.isoformat(), label, True], "french": False}).label == "m\u00eame p\u00e9riode"


def test_a_value_of_two_letters_is_a_word_for_a_failure_or_no_word(ctx):
    from supagent.light import asking, proof

    card = asking.Card("S1", "index", 1, "runs", 1, fields={"COUNTRY": "word", "STATE": "word"}, values={"COUNTRY": ["IT", "NO", "FR"], "STATE": ["OK", "KO"]})
    assert proof.values_said("ko", card) == {"STATE": ["KO"]} and proof.values_said("no", card) == {} == proof.values_said("it", card)      # ("no, by host")
