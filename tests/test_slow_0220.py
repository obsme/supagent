"""(0.22.0) What stays of an answer when a part of it is slow, too big or not allowed: the figure without its comparison, a text that is read record by record when there are few, the right that is
missing said before what could be read; and in which order the indices that are on no dashboard are learned."""
from __future__ import annotations

import datetime as dt
import time
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import cards_of, data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401
from tests.test_tries_0201 import labelled, servers  # noqa: F401

COUNT = {"source": "S1", "calculate": "count"}


# --------------------------------------------------------------------------- the weeks before are slow
def test_the_figure_is_said_when_only_its_comparison_is_too_slow(data, monkeypatch):  # noqa: F811
    """Seen: "its server did not answer in time", 35 seconds, of a count that had been read in one."""
    from supagent import sources as tools
    from supagent.light import measures as M

    plain = tools._run
    yesterday = f"{NOW - dt.timedelta(days=1):%Y-%m-%d} 00:00:00"

    def slow(database, sql, most, extract=False):
        if yesterday not in sql and "parcel-runs" in sql:
            time.sleep(1.5)
        return plain(database, sql, most, extract)
    monkeypatch.setattr(tools, "_run", slow)
    monkeypatch.setattr(M, "COMPARE_S", 0.3)
    llm = [form(name="failed runs", by="ROBOT", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    began = time.monotonic()
    answer, _t, agent = _ask(monkeypatch, "how many failed runs yesterday by robot?", Talk(*llm))
    assert agent.readings[0].partial and "robot-3" in answer and "78" in answer and "did not answer" not in answer, answer
    assert "not compared with the usual: its server was too slow" in answer and "enough history" not in answer, answer
    assert time.monotonic() - began < 12
    time.sleep(2)                                              # (the queries that were left end before the tables are gone)


def test_a_figure_of_which_nothing_was_read_is_still_late(data, monkeypatch):  # noqa: F811
    from supagent.light import measures as M
    from supagent.light.reading import Shared
    from supagent.light.window import default

    w, ident = default(NOW), data.index.id
    monkeypatch.setattr(M, "read_field", lambda *a: time.sleep(1.0))
    got = M.read_each("admin", [(ident, [], {"agg": "count"}, Shared(w, NOW), True)], 0.3)
    assert (got[0].status, got[0].reason) == ("late", "its server did not answer in time")
    monkeypatch.setattr(M, "read_field", lambda *a: 1 / 0)
    assert M.read_each("admin", [(ident, [], {"agg": "count"}, Shared(w, NOW), True)], 3.0)[0].status == "error"
    time.sleep(1.0)


def test_the_records_without_a_value_are_told_apart_from_the_names():
    from supagent.light.measures import _named_apart
    from supagent.light.reading import Line

    r = NS(lines=[Line(name="JAM", value=3.0), Line(name="", value=100.0, usual=90.0), Line(name="None", value=20.0)], nameless=None)
    _named_apart(r, ["ERROR_CATEGORY"], True)
    assert [x.name for x in r.lines] == ["JAM"] and (r.nameless.value, r.nameless.usual) == (120.0, 90.0)


# --------------------------------------------------------------------------- a text without an exact sub-field
@pytest.fixture()
def loose(labelled, monkeypatch):  # noqa: F811
    """ERROR_CATEGORY is a text without a keyword: osagg says that it would read the records one by one."""
    from superset.extensions import db

    from supagent.light import asking, finder
    from supagent.models import KObject

    ident = labelled.fields["ERROR_CATEGORY"].id
    field = db.session.get(KObject, ident)
    before = dict(field.stats)
    field.data_type, field.stats = "text", {**before, "text": "few"}
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)

    def explained(database, sql):
        if '"ERROR_CATEGORY"' in sql.replace('"ERROR_CATEGORY" IS NOT NULL', ""):
            raise asking.Refused("it would read the documents of parcel-runs one by one")
        return "parcel-runs reads 1 index"
    monkeypatch.setattr(asking, "explained", explained)
    yield labelled
    db.session.rollback()
    field = db.session.get(KObject, ident)
    field.data_type, field.stats = "keyword", before
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


@pytest.mark.parametrize("most, said, unsaid", [(20_000, "JAM", "one by one"), (50, "is a text without an exact sub-field (keyword)", "JAM ")])
def test_a_text_without_a_keyword_is_read_when_there_are_few_records(loose, monkeypatch, most, said, unsaid):
    """Seen: "notices by severity" was refused of 60 records; and a question that would have read millions of them."""
    from supagent.light import measures as M

    monkeypatch.setattr(M, "TEXT_RECORDS", most)
    answer, _t, _a = _ask(monkeypatch, "how many failed runs yesterday by error category?", Talk(*[form(name="failed runs", by="ERROR_CATEGORY", **{**COUNT, "only": ["STATUS=FAILED"]})] * 3))
    assert said in answer and unsaid not in answer, answer


@pytest.mark.parametrize("args, word, sql", [
    (("A", "is", ["set"]), True, "(\"A\" IS NOT NULL AND \"A\" <> '')"), (("A", "is", ["empty"]), True, "(\"A\" IS NULL OR \"A\" = '')"), (("A", "is", ["set"]), False, "\"A\" IS NOT NULL"),
    (("A", "is", ["empty"]), False, "\"A\" IS NULL"), (("A", "=", ["x"]), True, "\"A\" = 'x'")])
def test_an_empty_word_is_no_value(args, word, sql):
    """Seen: 131 errors by category, 121 of them with no category at all."""
    from supagent.light.measures import OnIndex, _condition

    assert _condition(*args, word=word) == sql
    x = OnIndex(None, fields={"A": "keyword", "B": "text", "C": "double"})
    assert "<> ''" in x.is_(["A", "is", ["set"]]) and x.is_(["B", "is", ["set"]]) == '"B" IS NOT NULL' and x.is_(["C", "is", ["set"]]) == '"C" IS NOT NULL'


# --------------------------------------------------------------------------- codes, rare fields
def test_a_number_of_few_values_is_split_by_and_a_measure_is_not(labelled):  # noqa: F811
    from superset.extensions import db

    from supagent.light import asking, finder
    from supagent.models import KObject

    made = [KObject(source_id=labelled.source, kind="field", parent="parcel-runs", name="EXIT_CODE", data_type="integer", stats={"min": 0, "max": 9, "few": ["0", "1", "9"], "filled_pct": 100.0})]
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    try:
        some = cards_of("failed runs by exit code", labelled)
        assert "EXIT_CODE" in some[0].text and some[0].roles["EXIT_CODE"] == "code"
        got = asking.checked({**COUNT, "only": ["STATUS=FAILED"], "by": "EXIT_CODE"}, some)
        assert got["measure"][1] == ["EXIT_CODE"]
        with pytest.raises(asking.Wrong):
            asking.checked({**COUNT, "only": ["STATUS=FAILED"], "by": "DURATION_S"}, some)
    finally:
        db.session.rollback()
        for o in made:
            db.session.delete(o)
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_a_value_is_of_the_field_that_the_records_have():
    """APPLICATION has it in every record; STEP_7.category, in one of three hundred, holds the same word."""
    from supagent.light.finder import Index

    ix = Index()
    every, few = ("field", 1, "APP", "runs", "X"), ("field", 1, "STEP_7.category", "runs", "x")
    assert ix.strongest([every, few]) == [every, few]                    # (nothing was learned of how many have them)
    ix.rare[(1, "runs", "STEP_7.category")] = 0.3
    assert ix.strongest([every, few]) == [every] and ix.strongest([few]) == [few]
    assert ix.strongest([few, ("metric", 1, "up", "", "x")])[0] == few   # (alone in its index)


# --------------------------------------------------------------------------- the right that is missing
@pytest.mark.parametrize("q, said", [("how is srv-north-3?", "may not query"), ("comment va srv-north-3 ?", "interroger")])
def test_a_thing_whose_figures_may_not_be_read_is_not_said_to_be_normal(servers, data, monkeypatch, q, said):  # noqa: F811
    from supagent.light import agent as A
    from supagent.light import resources

    plain, own = resources.health, {data.source}
    ident = data.metric.id
    monkeypatch.setattr(resources, "health", lambda where, sources, *a, **k: [(ident, [], {"agg": "avg", "resource": "cpu", "way": 0})] if sources and not sources & own else [])
    monkeypatch.setattr(A.LightAgent, "sources", lambda self: set(own))
    monkeypatch.setattr(A.tries, "databases_of", lambda ids: ["the servers lab"])
    with_others = A.finder.index()
    monkeypatch.setattr(type(with_others), "sources", property(lambda self: [data.source, 424242]), raising=False)
    where, cards_ = {"server": "srv-north-3"}, []
    from supagent.security import acting_as

    with acting_as("admin"):
        agent = A.LightAgent("admin", llm=Talk())
        agent.french = "comment" in q
        agent._how_it_is(where, cards_)
    assert "the servers lab" in agent._shut_too and said in agent._shut_too and "srv-north-3" in agent._shut_too, agent._shut_too


# --------------------------------------------------------------------------- the order of the learning
def test_the_indices_on_no_dashboard_are_learned_in_turn(ctx, monkeypatch):
    """Seen: with many indices on the dashboards, no other one was ever read in detail: what its fields are was never known. Those read by an older version come first."""
    from superset.extensions import db

    from supagent.knowledge.learn_indices import FACTS
    from supagent.light import learning
    from supagent.models import KObject, Source

    src = Source(database_id=9922, database_name="turns", backend="osagg")
    db.session.add(src)
    db.session.flush()
    made = [KObject(source_id=src.id, kind="index", name=n, stats=st) for n, st in (
        ("a-today", {"profiled_on": "2026-09-24", "facts": FACTS}), ("b-older-version", {"profiled_on": "2026-09-24", "facts": FACTS - 1}), ("c-last-week", {"profiled_on": "2026-09-17", "facts": FACTS}), ("d-never", {}))]
    db.session.add_all(made)
    db.session.commit()
    try:
        names, always = learning.to_detail(src.id, "index")
        mine = [n for n in names[always:] if n in {o.name for o in made}]
        assert mine.index("d-never") < mine.index("c-last-week") < mine.index("a-today") and mine.index("b-older-version") < mine.index("c-last-week")
        monkeypatch.setitem(learning.LEAST_OTHERS, "index", 2)
        monkeypatch.setitem(learning.OTHERS, "index", 0)
        names, always = learning.to_detail(src.id, "index")
        assert len(names) - always == 2
    finally:
        db.session.rollback()
        for o in made:
            db.session.delete(o)
        db.session.delete(src)
        db.session.commit()


# --------------------------------------------------------------------------- a chart and a figure read by the same date
@pytest.mark.parametrize("who, main, sql, field", [("dashboards (3 panels)", "@timestamp", None, "SENT_AT"), ("catalog", "@timestamp", None, "SENT_AT"), ("dataset", "@timestamp", None, ""),
                                                   (None, "@timestamp", None, ""), (None, None, None, "SENT_AT"), ("catalog", "@timestamp", "SELECT 1", "")])
def test_a_chart_is_read_by_the_date_that_was_learned(ctx, who, main, sql, field):
    from superset.extensions import db

    from supagent.knowledge import charts as K
    from supagent.models import KObject, Source

    src = Source(database_id=9933, database_name="dates", backend="osagg")
    db.session.add(src)
    db.session.flush()
    o = KObject(source_id=src.id, kind="index", name="parcels", stats={"time_field": "SENT_AT", **({"time_field_from": who} if who else {})})
    db.session.add(o)
    db.session.commit()
    try:
        assert K.learned_time(NS(sql=sql, database_id=9933, table_name="parcels", main_dttm_col=main)) == field
        assert K.learned_time(NS(sql=None, database_id=None, table_name="parcels", main_dttm_col=None)) == ""
    finally:
        db.session.rollback()
        db.session.delete(o)
        db.session.delete(src)
        db.session.commit()
