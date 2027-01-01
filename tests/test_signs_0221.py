"""(0.22.1) A label with a sign is what was typed: D-1 is yesterday, D+1 tomorrow. Seen on a platform that has both: every question on D-1 was read as D+1, and the answer was 0."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401
from tests.test_tries_0201 import labelled  # noqa: F401

LABELS = ["D", "D+1", "D+2", "D-1", "D-2", "W-1", "T+1", "T-1"]


def _index(monkeypatch, *values, field="SLOT_LABEL"):
    from supagent.light import finder

    got = SimpleNamespace(values={v.lower(): [("field", 1, field, "runs", v)] for v in values}, index_words={"run"}, subjects={"run"})
    monkeypatch.setattr(finder, "index", lambda: got)
    return got


@pytest.mark.parametrize("learned", [LABELS, LABELS[::-1], ["D+1", "T+1"], ["D", "D+1"], ["D1", "T1"], ["NEW_YORK"], []])
@pytest.mark.parametrize("typed", ["D-1", "D+1", "D-2", "D+2", "T-1", "T+1", "W-1", "d-1", "J-1", "D-10"])
def test_a_label_is_never_read_as_another_one(light, monkeypatch, learned, typed):  # noqa: F811
    from supagent.light import spelled, written

    _index(monkeypatch, *learned)
    for q in (f"errors for yesterday's slot_label value ({typed})", f"runs for slot label {typed}", f"{typed} runs", f"runs of {typed}, by robot", f"runs with SLOT_LABEL = {typed}", f"runs with SLOT_LABEL={typed}"):
        assert written.as_data(q, {1}) == q


@pytest.mark.parametrize("learned, q, read", [
    (["AXE+BOX", "AXE-BOX"], "runs of axe box", "runs of AXE-BOX"), (["AXE+BOX"], "runs of axe-box", "runs of axe-box"), (["NEW_YORK"], "runs in new york", "runs in NEW_YORK"), (["NEW_YORK", "NEW+YORK"], "runs in new york", "runs in NEW_YORK"),
    (["srv-west-1", "srv-west1"], "runs on srv west 1", "runs on srv-west-1"), (["srv-west-1", "srv-west1"], "runs on srv-west1", "runs on srv-west1"), (["srv-wes-t1", "srv-west1"], "runs on srv west 1", "runs on srv west 1")])
def test_only_what_is_between_the_words_may_differ(light, monkeypatch, learned, q, read):  # noqa: F811
    """A space, a dash, an underscore: the same name. Another sign, or two names that are as near: nothing is chosen."""
    from supagent.light import written

    for some in (learned, learned[::-1]):
        _index(monkeypatch, *some)
        assert written.as_data(q, {1}) == read, some


@pytest.fixture()
def both(labelled):  # noqa: F811
    """Runs that are labelled D+1 beside the ones of D, D-1, D-2..."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    labelled.con.execute("""UPDATE "parcel-runs" SET "SLOT_LABEL" = 'D+1' WHERE "SLOT_LABEL" = 'D' AND "ROBOT" = 'robot-1'""")
    o = db.session.query(KObject).filter_by(source_id=labelled.source, kind="field", parent="parcel-runs", name="SLOT_LABEL").one()
    o.stats = {"values": ["D", "D+1", "D-1", "D-2"], "cardinality": 40}
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    labelled.asked.clear()
    yield labelled


def _labels(both):
    import re

    return {x for s in both.asked if "COUNT(*)" in s for x in re.findall(r"""'([DW](?:[+-]\d+)?)'""", s)}


@pytest.mark.parametrize("typed", ["D-1", "D+1", "D-2", "D"])
@pytest.mark.parametrize("told", ["as typed", "D+1", "D-1", "D"])
@pytest.mark.parametrize("q", [
    "Relevant fields for the error queries are STATUS, ERROR_CATEGORY, SLOT_LABEL and STARTED_AT.\ngive me this week's errors, for yesterday's slot_label value ({0}), and show me their categories",
    "errors of this week for slot_label {0}", "errors of this week with the slot label ({0})", "errors of this week where SLOT_LABEL = {0}", "erreurs de cette semaine pour slot_label valeur {0}"])
def test_what_is_typed_is_what_is_read(both, monkeypatch, typed, told, q):
    """Whatever the LLM writes in its form."""
    only = ["STATUS=FAILED", f"SLOT_LABEL={typed if told == 'as typed' else told}"]
    answer, _t, _a = _ask(monkeypatch, q.format(typed), Talk(*[form(name="errors", source="S1", calculate="count", only=only)] * 3))
    assert _labels(both) == {typed}, (answer, both.asked)


@pytest.mark.parametrize("typed, told", [("D-1", "D+1"), ("D+1", "D-1"), ("D-2", "D"), ("D-1", "D-1")])
def test_a_label_without_the_name_of_its_field(both, monkeypatch, typed, told):
    """"The D-1 errors": only the LLM says which field it is, and the label stays the one that is typed."""
    answer, _t, _a = _ask(monkeypatch, f"the {typed} errors of this week", Talk(*[form(name=f"{told} errors", source="S1", calculate="count", only=["STATUS=FAILED", f"SLOT_LABEL={told}"])] * 3))
    assert _labels(both) == {typed} and (told == typed or f"= {told} " not in answer and f"{told} errors" not in answer.replace(typed, "")), (answer, both.asked)


def test_the_label_of_the_next_question(both, monkeypatch):
    _a1, trace, _a = _ask(monkeypatch, "errors of this week for slot_label D-1", Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", "SLOT_LABEL=D-1"])] * 2))
    for q, label in (("what about D+1?", "D+1"), ("and for slot_label D-2?", "D-2")):
        both.asked.clear()
        answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", f"SLOT_LABEL={label}"])] * 2), earlier=[Said(trace)])
        assert _labels(both) == {label}, (q, answer, both.asked)


def test_two_labels_that_are_compared_stay_two(both, monkeypatch):
    from supagent.light import stated

    some = {"figures": [{"name": "today", "only": ["SLOT_LABEL=D"]}, {"name": "D-1", "only": ["SLOT_LABEL=D-1"]}]}
    assert stated.as_typed(some, "errors of D-1 and of today's label") == some
    wrong = {"figures": [{"name": "D+1 errors", "only": ["SLOT_LABEL=D+1"]}]}
    assert stated.as_typed(wrong, "the D-1 errors") == {"figures": [{"name": "D-1 errors", "only": ["SLOT_LABEL=D-1"]}]}
    assert stated.as_typed(wrong, "the errors of tomorrow's label") == wrong and stated.as_typed(wrong, "errors of D-1 or D-2") == wrong


@pytest.mark.parametrize("v, text, there", [("D", "the d-1 errors", False), ("D-1", "the d-1 errors", True), ("D-1", "the d-10 errors", False), ("D", "label d", True), ("D", "label d, and d-1", True), ("FR", "fr and de", True), ("SHOP", "shop-orders", True)])
def test_a_value_is_written_when_it_stands_there_whole(v, text, there):
    from supagent.light import proof

    assert proof.written(v, text) is there


@pytest.mark.parametrize("q", ["erreurs de cette semaine", "les erreurs de ce mois", "erreurs pour cet hiver", "les erreurs de chaque jour", "erreurs de notre mois", "erreurs de quelle semaine ?"])
def test_a_small_word_is_nothing_to_look_for(both, q):
    """"Erreurs de cette semaine": "cette" was read as the name of an index, and the week was lost."""
    from supagent.light import meant

    assert meant.unknown(q) in ("", "hiver")


@pytest.mark.parametrize("q, read", [
    ("errors for D\u20131", "errors for D-1"), ("errors for D\u22121 and D\u20112", "errors for D-1 and D-2"), ("errors for (D - 1)", "errors for (D-1)"), ("errors for D + 1", "errors for D+1"), ("errors for D -1", "errors for D-1"),
    ("errors for J - 1", "errors for J - 1"), ("plan a - 3 things", "plan a - 3 things"), ("srv\u2011west\u20111", "srv-west-1"), ("today \u2013 and yesterday", "today \u2013 and yesterday"), ("errors for D-1", "errors for D-1")])
def test_the_dash_of_a_phone(light, monkeypatch, q, read):  # noqa: F811
    from supagent.light import written

    _index(monkeypatch, *LABELS)
    assert written.one_dash(q) == read


@pytest.mark.parametrize("told", ["D-3", "D-2", "D-1", "D+1", "D"])
@pytest.mark.parametrize("q", ["errors of this week for slot_label D-3", "errors of this week, slot_label value (D-3)", "the D-3 errors of this week"])
def test_a_label_that_was_not_learned(both, monkeypatch, q, told):
    """The learning holds a few values of a field only: a label that is not one of them is asked all the same, never another one in its place."""
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", f"SLOT_LABEL={told}"])] * 4))
    assert _labels(both) <= {"D-3"} and ("D-3" in answer), (answer, both.asked)


@pytest.mark.parametrize("learned", [["D", "D+1", "D+2"], ["D", "D+1", "D-1", "D-2"]])
@pytest.mark.parametrize("q", ["errors of this week for slot_label D-3", "the D-3 errors of this week"])
def test_one_call_is_enough_for_a_label_that_was_not_learned(both, monkeypatch, learned, q):
    """Every value of the field is known, D-3 is none of them: the LLM was told to take one of the others, and took D."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    o = db.session.query(KObject).filter_by(source_id=both.source, kind="field", parent="parcel-runs", name="SLOT_LABEL").one()
    o.stats = {"values": learned, "cardinality": len(learned)}
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    llm = Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", "SLOT_LABEL=D-3"]), *[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", "SLOT_LABEL=D"])] * 3])
    answer, _t, _a = _ask(monkeypatch, q, llm)
    assert _labels(both) == {"D-3"} and len(llm.asked) == 1, (answer, both.asked)


@pytest.mark.parametrize("q", ["errors of this week for slot_label D-3", "the D-3 errors of this week", "the D-1 errors of this week"])
def test_a_label_is_asked_of_no_other_field(both, monkeypatch, q):
    """The LLM writes the label beside a field that holds something else: refused as before, and asked again."""
    label = q.split("D-")[1][0]
    llm = Talk(form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", f"ERROR_CATEGORY=D-{label}"]), *[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", f"SLOT_LABEL=D-{label}"])] * 3)
    answer, _t, _a = _ask(monkeypatch, q, llm)
    assert _labels(both) == {f"D-{label}"} and not [s for s in both.asked if f"\"ERROR_CATEGORY\" = 'D-{label}'" in s], (answer, both.asked)


@pytest.mark.parametrize("q", [
    "Relevant fields are STATUS (OK, FAILED), SLOT_LABEL (D, D-1, D-2) and ERROR_CATEGORY. errors of this week by category", "Relevant fields are STATUS (OK or FAILED), SLOT_LABEL (D-1) and ERROR_CATEGORY. errors of this week by category",
    "Relevant fields are STATUS (the state), SLOT_LABEL values D, D-1, D-2 and ERROR_CATEGORY. errors of this week by category", "errors of this week by ERROR_CATEGORY (DESC)", "errors of this week by ERROR_CATEGORY (TOP5)",
    "errors of this week by ERROR_CATEGORY (top 5)", "errors of this week by ERROR_CATEGORY value descending", "errors of this week by ERROR_CATEGORY [ALL]"])
def test_a_remark_in_brackets_is_no_condition(both, monkeypatch, q):
    """What a field can hold, said beside its name, limits nothing."""
    from supagent.light import stated

    assert not stated.conditions(q)
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="errors", source="S1", calculate="count", by="ERROR_CATEGORY", only=["STATUS=FAILED"])] * 3))
    assert not _labels(both) and "No record" not in answer and not [s for s in both.asked if '"ERROR_CATEGORY" = ' in s or '"ERROR_CATEGORY" IN' in s], (answer, both.asked)


@pytest.mark.parametrize("q, kept", [("errors with slot_label value D-1", ("D-1",)), ("errors, SLOT_LABEL value = D-1", ("D-1",)), ("erreurs, slot_label valeur D-1", ("D-1",)), ("errors with SLOT_LABEL D-1", ("D-1",))])
def test_the_word_value_before_it(both, q, kept):
    from supagent.light import stated

    assert [c.values for c in stated.conditions(q)] == [kept]


@pytest.mark.parametrize("q, kept", [
    ("errors for slot_label D-1 or D-2", [("D-1", "D-2")]), ("errors for slot_label D-1, D-2 by robot", [("D-1", "D-2")]), ("errors for slot_label D-1, D-5", [("D-1", "D-5")]), ("erreurs pour slot_label D-1 ou D-2", [("D-1", "D-2")]),
    ("errors for slot_label D-1, SHOP", [("D-1",)]), ("errors for slot_label D-1, robot-1 only", [("D-1",)]), ("errors for yesterday's slot_label value (D)", [("D",)]), ("errors for the slot label (D+1)", [("D+1",)]),
    ("for SLOT_LABEL (D = today, D-1 = yesterday) see STATUS", []), ("errors by SLOT_LABEL (D)", [])])
def test_the_labels_that_are_read(both, q, kept):
    """Two labels of one field are two: only the first was kept. What follows a comma is another label, or something else."""
    from supagent.light import stated

    assert [c.values for c in stated.conditions(q)] == kept


@pytest.mark.parametrize("q", ["errors of this week for slot_label D-1 or D-2", "errors of this week for slot_label D-1, D-2"])
def test_two_labels_are_both_read(both, monkeypatch, q):
    for only in ("SLOT_LABEL=D-1|D-2", "SLOT_LABEL=D-1", "SLOT_LABEL=D+1"):
        both.asked.clear()
        answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED", only])] * 3))
        assert _labels(both) == {"D-1", "D-2"}, (only, answer, both.asked)


@pytest.mark.parametrize("name", ["errors", "D-1 errors", "errors for D-1"])
@pytest.mark.parametrize("q, label", [("and for D-2?", "D-2"), ("what about D+1?", "D+1"), ("and for slot_label D-2?", "D-2"), ("and slot_label D?", "D"), ("same for slot_label value (D-2)", "D-2")])
def test_the_title_has_the_label_that_is_counted(both, monkeypatch, name, q, label):
    """Seen: "and for D-2?" counted D-2 under the title "Errors (SLOT_LABEL = D-1)"."""
    _a1, trace, _a = _ask(monkeypatch, "errors of this week of robot-3 for slot_label D-1", Talk(*[form(name=name, source="S1", calculate="count", only=["STATUS=FAILED", "SLOT_LABEL=D-1", "ROBOT=robot-3"])] * 2))
    both.asked.clear()
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="errors", source="S1", calculate="count", only=["STATUS=FAILED"])] * 2), earlier=[Said(trace)])
    assert _labels(both) == {label} and "D-1" not in answer and label in answer.split("Source")[0] and "robot-3" in answer, (answer, both.asked)


@pytest.mark.parametrize("name, field, value, holds", [
    ("Errors (SLOT_LABEL = D-1)", "SLOT_LABEL", "D-1", False), ("Errors (SLOT_LABEL = D-1)", "SLOT_LABEL", "D", True), ("D-1 errors", "SLOT_LABEL", "D-1", False), ("errors", "SLOT_LABEL", "D-1", True), ("errors (D-10)", "SLOT_LABEL", "D-1", True)])
def test_a_title_names_a_label(both, name, field, value, holds):
    from supagent.light import proof

    assert proof.names_none_of(name, [[field, "=", [value]]]) is holds


@pytest.mark.parametrize("name, old, new, french, title", [
    ("Errors (SLOT_LABEL = D-1 and ROBOT = robot-3)", ["D-1"], ["D-2"], False, "Errors (SLOT_LABEL = D-2 and ROBOT = robot-3)"), ("D-1 errors", ["D-1"], ["D"], False, "D errors"), ("failed runs", ["FAILED"], ["KILLED"], False, "KILLED runs"),
    ("Errors (SLOT_LABEL = D-1 or D-2)", ["D-1", "D-2"], ["D+1"], False, "Errors (SLOT_LABEL = D+1)"), ("Erreurs (SLOT_LABEL = D-1)", ["D-1"], ["D-2", "D-3"], True, "Erreurs (SLOT_LABEL = D-2 ou D-3)"),
    ("Errors (D-10)", ["D-1"], ["D-2"], False, "Errors (D-10)"), ("Errors", ["D-1"], ["D-2"], False, "Errors"), ("Failed runs", ["FAILED"], ["failed"], False, "Failed runs")])
def test_the_title_follows_the_condition(name, old, new, french, title):
    from supagent.light import tries

    assert tries._renamed(name, old, new, french) == title
