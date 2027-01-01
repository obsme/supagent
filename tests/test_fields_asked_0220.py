"""(0.22.0) What is asked of the fields themselves: where one is, what it can hold, the kinds of failures, the records that have a text, and the records dated by a date."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401
from tests.test_pointed_0220 import COUNT, twin  # noqa: F401
from tests.test_tries_0201 import labelled  # noqa: F401


def of(q, sources, french=False, only=()):
    from supagent.light import finder, ops

    return ops.of_a_field(q, finder.words_of(q), sources, french, list(only))


def test_where_a_field_is(twin, monkeypatch):  # noqa: F811
    said = of("where is ERROR_CATEGORY?", {twin.source})
    assert "**ERROR_CATEGORY** is a field of 2 indices:" in said and "`parcel-runs`:" in said and "`parcel_runs`:" in said and "BATTERY, JAM" in said, said
    said = of("dans quel index est ERROR_CATEGORY ? o\u00f9 est ERROR_CATEGORY ?", {twin.source}, True)
    assert "est un champ de 2 index :" in said and "ce qui n\u2019a pas march\u00e9 : BATTERY, JAM" in said, said
    assert of("which index has REASON?", {twin.source}).startswith("**REASON** is a field of `parcel-returns`")
    one = of("where is ERROR_CATEGORY?", {twin.source}, only=[(twin.source, "parcel_runs")])
    assert one.startswith("**ERROR_CATEGORY** is a field of `parcel_runs`"), one
    assert of("where is ERROR_CATEGORY?", {0}) is None          # (a database that this person may not read)
    from supagent.light import ops
    monkeypatch.setattr(ops, "WHERE_SHOWN", 1)
    assert "and 1 more" in of("where is ERROR_CATEGORY?", {twin.source})


def test_the_values_that_there_are(twin):  # noqa: F811
    said = of("what statuses exist?", {twin.source})
    assert said and "FAILED" in said and "SUCCESS" in said, said
    said = of("quelles zones y a-t-il ?", {twin.source}, True, [(twin.source, "parcel-runs")])
    assert said and "NORTH" in said and "BATTERY" not in said, said
    assert "BATTERY" in of("parcel_runs ERROR_CATEGORY values, what are they?", {twin.source})


@pytest.mark.parametrize("q", ["where are the failed runs?", "what failures are there?", "failed runs by ERROR_CATEGORY", "where is ERROR_CATEGORY = JAM the most frequent today?", "which robots exist?"])
def test_a_question_on_the_records_is_no_question_on_a_field(twin, q):  # noqa: F811
    assert of(q, {twin.source}) is None


def test_where_a_field_is_asked_in_the_chat(twin, monkeypatch):  # noqa: F811
    twin.asked.clear()
    answer, _t, _a = _ask(monkeypatch, "where is ERROR_CATEGORY?", Talk())
    assert not twin.asked and "is a field of 2 indices" in answer, answer


@pytest.mark.parametrize("q, by, field", [("what kinds of failures did the runs have yesterday?", "STATUS", "ERROR_CATEGORY"), ("failed runs by robot yesterday", "ROBOT", "ROBOT")])
def test_the_kinds_of_failures_are_their_causes(twin, monkeypatch, q, by, field):  # noqa: F811
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]}) if by == "" else form(name="failed runs", by=by, **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    twin.asked.clear()
    answer, _t, _a = _ask(monkeypatch, q, Talk(*llm))
    assert any(f'GROUP BY "{field}"' in s for s in twin.asked), (answer, twin.asked)


def test_only_the_records_that_have_the_text(twin):  # noqa: F811
    from superset.extensions import db

    from supagent.light import listed
    from supagent.models import KObject

    f = db.session.query(KObject).filter_by(source_id=twin.source, parent="parcel_runs", name="ERROR_CATEGORY").one()
    o = db.session.query(KObject).filter_by(source_id=twin.source, kind="index", name="parcel_runs").one()
    f.stats = {**f.stats, "filled_pct": 2}
    db.session.commit()
    assert listed._only_some_have(o, ["ERROR_CATEGORY"], []) == "ERROR_CATEGORY"
    assert listed._only_some_have(f, ["ERROR_CATEGORY"], []) == "ERROR_CATEGORY"
    assert listed._only_some_have(o, ["ERROR_CATEGORY"], [["ERROR_CATEGORY", "=", ["JAM"]]]) == ""
    assert listed._only_some_have(o, [], []) == "" and listed._only_some_have(o, ["ZONE"], []) == ""
    f.stats = {**f.stats, "filled_pct": 95}
    db.session.commit()
    assert listed._only_some_have(o, ["ERROR_CATEGORY"], []) == ""


def test_a_date_counts_the_records_that_it_dates(twin):  # noqa: F811
    """Seen: "with STATUS CLOSED this week", read as the field closed_on: a line for each second."""
    from superset.extensions import db

    from supagent.light import measures
    from supagent.light.reading import Shared
    from supagent.light.window import Window
    from supagent.models import KObject

    f = db.session.query(KObject).filter_by(source_id=twin.source, parent="parcel-returns", name="STARTED_AT").one()
    shared = Shared(Window(NOW - dt.timedelta(days=1), NOW, "yesterday"), NOW)
    twin.asked.clear()
    r = measures.read_field(f, shared)
    assert r.adds and not r.by and len(r.lines) == 1 and r.dated == "STARTED_AT", (r.reason, r.lines)
    assert twin.asked and not any("GROUP BY" in s for s in twin.asked)


@pytest.mark.parametrize("q, french", [("the failed runs of yesterday", False), ("failed runs by robot yesterday", None), ("les runs en \u00e9chec d'hier", True)])
def test_the_total_is_said_when_nobody_asked_for_the_lines(twin, monkeypatch, q, french):  # noqa: F811
    llm = [form(name="failed runs", by="ROBOT", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    answer, _t, agent = _ask(monkeypatch, q, Talk(*llm))
    assert agent.readings[0].by == "ROBOT", answer
    total = sum(agent.readings[0].every.values())
    assert (f"**{total:.0f}** en tout)" if french else f"(**{total:.0f}** in all)") in answer if french is not None else "in all" not in answer, answer
