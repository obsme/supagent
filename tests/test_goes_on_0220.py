"""(0.22.0) What a set of new questions showed: "no, only X" lost the figure, "what is inside this index?" gave the list of the exporters, the values of one field came with those of another, a figure
with two splits lost one without a word, and "ever" was the last 24 hours."""
from __future__ import annotations

import datetime as dt
import re

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401
from tests.test_pointed_0220 import COUNT, twin  # noqa: F401
from tests.test_tries_0201 import labelled  # noqa: F401


# --------------------------------------------------------------------------- "no, only ..."
@pytest.mark.parametrize("rest, yes", [
    ("only robot-2", True), ("by zone", True), ("for robot-2", True), ("seulement robot-2", True), ("par zone", True), ("plut\u00f4t par zone", True), ("show the failed ones", True),
    ("the disks are fine", False), ("only the runs that were asked by the team of the north zone", False), ("thanks", False)])
def test_what_follows_no_changes_the_question_before(rest, yes):
    from supagent.light import written

    assert written.goes_on(rest) is yes


@pytest.mark.parametrize("then, column, held", [("no, by zone", '"ZONE"', "NORTH"), ("non, par zone", '"ZONE"', "NORTH"), ("no, only robot-2", "robot-2", "robot-2")])
def test_no_and_a_change_keeps_the_figure(twin, monkeypatch, then, column, held):  # noqa: F811
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    _a1, trace, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(*llm))
    twin.asked.clear()
    answer, _t, agent = _ask(monkeypatch, then, Talk(*llm), earlier=[Said(trace)])
    assert agent.readings and any(column in s and "FAILED" in s for s in twin.asked) and held in answer, (answer, twin.asked)


# --------------------------------------------------------------------------- what an index holds, and the values of one field
@pytest.mark.parametrize("q, rest, yes", [
    ("what is inside the parcel-runs index?", "what is inside ?", True), ("que contient l'index parcel-runs ?", "que contient ?", True), ("which fields does parcel-runs have?", "which fields does have?", True),
    ("describe the parcel-runs index", "describe", True), ("which values can STATUS take in parcel-runs?", "which values can STATUS take", False), ("what failed in parcel-runs?", "what failed", False),
    ("failed runs in parcel-runs", "failed runs", False)])
def test_a_question_on_what_an_index_holds(q, rest, yes):
    from supagent.light import pointed

    assert pointed.asks_inside(q, rest) is yes


def test_what_an_index_holds_is_said_from_what_was_learned(twin, monkeypatch):  # noqa: F811
    twin.asked.clear()
    answer, _t, agent = _ask(monkeypatch, "what is inside the parcel-runs index?", Talk())
    assert not twin.asked and "read by the date STARTED_AT" in answer and "| STATUS | how it ended or is going: FAILED" in answer and "You can ask, for example:" in answer, answer
    assert "parcel_runs" not in answer and agent.route["by"] == "code"
    answer, _t, _a = _ask(monkeypatch, "que contient l'index parcel-runs ?", Talk())
    assert "lus par la date STARTED_AT" in answer and "comment il a fini ou o\u00f9 il en est" in answer and "how it ended" not in answer, answer
    answer, _t, _a = _ask(monkeypatch, "which zone fields does the parcel-runs index have?", Talk())
    assert "| ZONE |" in answer and "| ROBOT |" not in answer, answer


def test_the_values_of_a_field_that_is_written_whole_are_its_own(twin, monkeypatch):  # noqa: F811
    from supagent.light import ops

    said = ops.values_of("what values can error_category have?", ["error", "category"], {twin.source}, False)
    assert said and "ERROR_CATEGORY" in said and "STATUS" not in said and "REASON" not in said, said
    only = ops.values_of("what values does status take?", ["status"], {twin.source}, False, [(twin.source, "parcel_runs")])
    assert only and "parcel_runs" in only and "parcel-runs" not in only, only


@pytest.mark.parametrize("said, french", [
    ("a category, 3 values: A, B, C; only 12% of the records have it", "une cat\u00e9gorie, 3 valeurs : A, B, C ; seulement 12 % des enregistrements l\u2019ont"), ("names, 1,200 of them: r-1, r-2...", "des noms, 1,200 en tout : r-1, r-2..."),
    ("the time of the records", "la date des enregistrements"), ("2,000 values: X, Y...", "2,000 valeurs : X, Y..."), ("a text of the team", "a text of the team")])
def test_what_a_field_holds_in_french(said, french):
    from supagent.knowledge import roles

    assert roles.in_french(said) == french


def test_nothing_of_what_a_field_is_stays_in_english():
    from supagent.knowledge import roles

    some = [("STATUS", "keyword", {"values": ["FAILED", "OK"], "cardinality": 2}), ("ERROR_CATEGORY", "keyword", {"values": ["JAM", "BATTERY"], "cardinality": 2}), ("ROBOT", "keyword", {"values": ["robot-1", "robot-2"], "cardinality": 2}),
            ("DURATION_S", "double", {"min": 1, "max": 900}), ("ACTIVE", "boolean", {}), ("NOTE", "text", {"text": "free"}), ("DUE_ON", "date", {}), ("ENDED_AT", "date", {}), ("CREATED_ON", "date", {}), ("CHANNEL", "keyword", {"values": ["A", "B"], "cardinality": 2})]
    for name, ty, stats in some:
        its = roles.role(name, ty, stats, {"docs": 1000}, "")
        if its is not None:
            assert not re.search(r"\b(?:the|of|when|how|what|records|values|names)\b", re.sub(r":.*", "", roles.in_french(its.text))), its.text


# --------------------------------------------------------------------------- what failed
def test_what_failed_is_asked_whatever_the_figure_is_called(twin):  # noqa: F811
    from supagent.light import asking, proof

    card = next(c for c in asking.cards("runs", ["run"], {twin.source}, lambda d: True, also=["parcel-runs"]))
    how = {"agg": "count", "only": [], "part": []}
    assert proof.settled("error categories", (card.ident, ["ERROR_CATEGORY"], how), card, "robot-1 failed today, why?", [])[2]["only"] == [["STATUS", "=", ["FAILED"]]]
    assert proof.settled("runs", (card.ident, [], how), card, "how many runs today?", [])[2]["only"] == []
    coded = {**how, "only": [["ROBOT", "=", ["robot-1"]], ["RETURN_CODE", "=", ["1", "2"]]]}
    card.roles["RETURN_CODE"] = "code"
    assert proof.settled("errors of robot-1", (card.ident, [], coded), card, "errors of robot-1", [])[2]["only"] == [["ROBOT", "=", ["robot-1"]], ["STATUS", "=", ["FAILED"]]]
    assert proof.settled("errors of robot-1", (card.ident, [], coded), card, "errors of robot-1 with return_code 1 or 2", [])[2]["only"][1] == ["RETURN_CODE", "=", ["1", "2"]]


def test_the_records_made_today_are_those_of_today(twin):  # noqa: F811
    from supagent.light import asking, proof

    card = next(c for c in asking.cards("runs", ["run"], {twin.source}, lambda d: True, also=["parcel-runs"]))
    how = {"agg": "count", "only": [["STATUS", "=", ["SUCCESS"]]], "part": []}
    assert proof.settled("runs made", (card.ident, [], how), card, "how many runs were made today?", [])[2]["only"] == []
    assert proof.settled("runs made", (card.ident, [], how), card, "how many success runs were made today?", [])[2]["only"] == [["STATUS", "=", ["SUCCESS"]]]
    assert proof.settled("runs", (card.ident, [], how), card, "how many runs today?", [])[2]["only"] == [["STATUS", "=", ["SUCCESS"]]]      # (nothing says why: the LLM's reading stands, and it is said)


def test_failures_by_a_thing_find_the_index_that_has_both(twin, monkeypatch):  # noqa: F811
    from supagent.light import several

    monkeypatch.setattr("supagent.light.finder.Index.rank", lambda self, words, *a, **k: [(twin.source, "index", "parcel-returns", 0.9), (twin.source, "index", "parcel-runs", 0.1)])
    assert several._that_failed("how many failures per zone?", ["failure", "zone"], [], {twin.source}, None) == ["parcel-runs"]
    assert several._that_failed("how many runs per zone?", ["run", "zone"], [], {twin.source}, None) == []
    assert several._that_failed("how many failures?", ["failure"], [], {twin.source}, None) == []
    assert several._that_failed("failures per lorry", ["failure", "lorry"], [], {twin.source}, None) == []


def test_a_field_that_few_records_have_says_no_place(twin):  # noqa: F811
    from superset.extensions import db

    from supagent.light import ops
    from supagent.models import KObject

    index = db.session.query(KObject).filter_by(source_id=twin.source, kind="index", name="parcel-runs").first()
    rare = KObject(source_id=twin.source, kind="field", parent="parcel-runs", name="CLEANING.HOST", data_type="keyword", stats={"values": ["srv-1", "srv-2"], "cardinality": 2, "filled_pct": 0.4})
    db.session.add(rare)
    db.session.commit()
    try:
        assert "CLEANING.HOST" not in ops.fields_of(index.id, set())[1]
        rare.stats = {**rare.stats, "filled_pct": 99.0}
        db.session.commit()
        assert "CLEANING.HOST" in ops.fields_of(index.id, set())[1]
    finally:
        db.session.delete(rare)
        db.session.commit()


# --------------------------------------------------------------------------- two splits, all the history, the date that is used
@pytest.mark.parametrize("q, both", [("failed runs by robot and zone today", ["robot", "zone"]), ("les runs par robot et par zone", ["robot", "zone"]), ("runs by robot", []), ("runs and robots", [])])
def test_two_splits_are_read(q, both):
    from supagent.light import steps

    assert steps.by_both(q) == both


def test_the_split_that_is_not_shown_is_said(twin, monkeypatch):  # noqa: F811
    llm = [form(name="failed runs", by="ROBOT", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    answer, _t, _a = _ask(monkeypatch, "failed runs by robot and zone yesterday", Talk(*llm))
    assert "One split at a time: *by zone*" in answer, answer
    answer, _t, _a = _ask(monkeypatch, "failed runs by robot yesterday", Talk(*llm))
    assert "One split at a time" not in answer, answer


@pytest.mark.parametrize("q, read", [
    ("the longest run ever", True), ("le plus long run de tous les temps", True), ("runs since the beginning", True), ("did it ever fail this week?", False), ("ever since yesterday, failed runs", False),
    ("runs since the beginning of the month", False), ("it hardly ever fails", False), ("depuis le d\u00e9but du mois", False)])
def test_ever_is_all_that_can_be_read(q, read):
    from supagent.light import when
    from supagent.light import window as W

    now = dt.datetime(2026, 9, 23, 15, 0)
    new, said = when.dates(q, now)
    assert (f"last {W.MAX_DAYS} days" in new) is read and any("the most that is read" in x for x in said.values()) is read, (new, said)


def test_the_answer_says_by_which_date_the_records_are_read(twin, monkeypatch):  # noqa: F811
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    answer, _t, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(*llm))
    assert "dated by STARTED_AT" in answer, answer


def test_the_records_of_a_why_have_a_name_that_a_person_reads(twin):  # noqa: F811
    from superset.extensions import db

    from supagent.light import ops
    from supagent.models import KObject

    index = db.session.query(KObject).filter_by(source_id=twin.source, kind="index", name="parcel-runs").first()
    odd = db.session.query(KObject).filter_by(source_id=twin.source, kind="index", name="parcel_runs").first()
    assert ops._called("error category", (index.id, [], {"only": [["STATUS", "=", ["FAILED"]]]})) == "failed parcel-runs"
    assert ops._called("error category", (odd.id, [], {"only": [["STATUS", "=", ["KO"]]]})) == "KO records"
    assert ops._called("reason", (odd.id, [], {"only": [["STATUS", "=", ["KO"]]]}), True) == "enregistrements KO"
    assert ops._called("failed runs", (odd.id, [], {"only": [["STATUS", "=", ["KO"]]]})) == "failed runs"


def test_made_today_is_no_condition_that_was_lost(twin):  # noqa: F811
    from supagent.light import asking, proof

    card = next(c for c in asking.cards("runs", ["run"], {twin.source}, lambda d: True, also=["parcel-runs"]))
    m = (card.ident, [], {"agg": "count", "only": [], "part": []})
    assert proof.uncovered("runs made", m, card, "how many runs were made today?") == []
    assert proof.uncovered("runs made", m, card, "how many runs were made today?", made=True)
    assert proof.uncovered("returned runs", m, card, "how many returned runs today?") != []


def test_the_values_of_the_same_index_in_two_databases_are_said_once(twin, monkeypatch):  # noqa: F811
    from supagent.light import ops

    one = ops.values_of("what values does status take?", ["status"], {twin.source}, False, [(twin.source, "parcel_runs"), (twin.source, "parcel_runs")])
    assert one and one.count("parcel_runs") == 1, one


# --------------------------------------------------------------------------- a server, in an index with a host for each step of each job
def test_what_holds_servers_the_plain_ones_first():
    from supagent.light import hosts, measures

    names = ["LOAD_STEPS.cleaning.host", "EXEC_HOST", "ZONE", "instance", "LOAD_STEPS.sending.host"]
    assert hosts.among(names) == ["instance", "EXEC_HOST", "LOAD_STEPS.cleaning.host", "LOAD_STEPS.sending.host"]
    assert measures._alike("server", names[:3]) == "EXEC_HOST" and measures._alike("exec_host", ["job", "instance"]) == "instance"


def test_a_group_of_servers_is_of_the_field_that_the_records_have(ctx, monkeypatch):
    """Seen: "cpu of srv-lon-00*" was the CPU of every server: the group was looked for in the host of one step of one job, that one record in three hundred has."""
    from supagent.light import agent as A
    from supagent.light import finder

    ix = finder.Index()
    steps = [f"LOAD_STEPS.{s}.host" for s in ("cleaning", "sending", "checking")]
    for n in ("srv-lon-001", "srv-lon-002"):
        ix.servers[n] = [n]
        ix.values[n] = [*(("field", 1, f, "runs", n) for f in steps), ("field", 1, "EXEC_HOST", "runs", n), *(("field", 1, f, "old-runs", n) for f in steps)]
    ix.rare.update({(1, p, f): 0.4 for f in steps for p in ("runs", "old-runs")})
    found = ix.servers_like("srv-lon-00*", {1})
    assert [f[2] for f in found if f[3] == "runs"] == ["EXEC_HOST"]
    monkeypatch.setattr(finder, "index", lambda: ix)
    assert A.LightAgent.__new__(A.LightAgent)._where({"srv-lon-00*": found}) == {"exec_host": "srv-lon-00*"}      # (three fields of the old index against one: the rare ones come last)


def test_several_servers_are_one_kind_of_thing_whatever_field_names_each(ctx, monkeypatch):
    """Seen: "how many runs on srv-(lon|par)-0..": srv-lon-001 was an EXEC_HOST, srv-par-001 a SERVER, both at once, and the others were left out."""
    from supagent.light import agent as A
    from supagent.light import finder

    ix = finder.Index()
    monkeypatch.setattr(finder, "index", lambda: ix)
    places = {"srv-lon-001": [("field", 1, "EXEC_HOST", "runs", "srv-lon-001"), ("field", 1, "EXEC_HOST", "loads", "srv-lon-001"), ("field", 1, "SERVER", "tickets", "srv-lon-001")],
              "srv-par-001": [("field", 1, "SERVER", "tickets", "srv-par-001")], "srv-par-002": [("label", 2, "instance", "up", "srv-par-002:9100")], "SHOP": [("field", 1, "APPLICATION", "runs", "SHOP")]}
    a = A.LightAgent.__new__(A.LightAgent)
    fields = a._fields_of(places)
    assert {k for w, (k, _v) in fields.items() if w != "SHOP"} == {"exec_host"} and fields["SHOP"] == ("application", "SHOP") and fields["srv-par-001"][1] == "srv-par-001"
    assert a._several({w: f for w, f in places.items() if w != "SHOP"}) == {"exec_host": ["srv-lon-001", "srv-par-001", "srv-par-002"]}
    assert a._where({"srv-par-001": places["srv-par-001"]}) == {"server": "srv-par-001"}


@pytest.mark.parametrize("q, link", [("total runs yesterday of srv-1, srv-2", False), ("average runs of srv-1", False), ("what runs on srv-1?", True)])
def test_a_total_of_runs_is_a_figure_and_no_link(q, link):
    from supagent.light import linked

    assert (linked.LINKS.search(linked._THE_RUNS.sub(" ", linked._MOSTLY.sub("", q))) is not None) is link


def test_a_source_is_found_under_every_writing_of_a_server(ctx):
    """Seen: "runs of srv-lon-001" did not have the index of the runs among its sources: it writes SRV-LON-001.EXAMPLE.COM."""
    from supagent.light import finder

    ix = finder.Index()
    for n in ("runs", "loads"):
        ix.add("index", 1 if n == "runs" else 2, 1, n, "", [n], [], 1.0)
    places = {"srv-lon-001": [("field", 1, "EXEC_HOST", "runs", "SRV-LON-001.EXAMPLE.COM"), ("field", 1, "EXEC_HOST", "loads", "srv-lon-001")]}
    ix.values["srv-lon-001"] = [("field", 1, "EXEC_HOST", "loads", "srv-lon-001")]
    assert {r[2] for r in ix.rank([], places, {1})} == {"runs", "loads"} and {r[2] for r in ix.rank([], ["srv-lon-001"], {1})} == {"loads"}


def test_a_value_is_known_of_each_index_that_has_it(twin):  # noqa: F811
    """Seen: two indices with EXEC_HOST, and only the first one that was learned was known to hold srv-3: the runs of srv-3 were asked of the other one."""
    from supagent.light import finder

    ix = finder.index()
    assert {p[3] for p in ix.values["robot-1"] if p[1] == twin.source and p[2] == "ROBOT"} >= {"parcel-runs", "parcel_runs"}
    assert {p[3] for p in ix.places("runs of robot-1", {twin.source})["robot-1"]} >= {"parcel-runs", "parcel_runs"}


def test_a_value_that_very_many_indices_have_is_known_of_the_first_ones(twin, monkeypatch):  # noqa: F811
    from supagent.light import finder

    monkeypatch.setattr(finder, "SAME_FIELD", 1)
    finder._STATE.update(index=None, checked=0.0)
    ix = finder.index()
    assert len([p for p in ix.values["robot-1"] if p[1] == twin.source and p[2] == "ROBOT"]) == 1
    finder._STATE.update(index=None, checked=0.0)


def test_a_failure_is_one_under_another_word(twin, monkeypatch):  # noqa: F811
    """Seen: "failed runs of srv-1", of the index of the runs (FAILED), was read from another one (KO), and "runs" was said to be a condition that could not be applied."""
    from dataclasses import replace

    from supagent.light import asking, several, unclear

    runs = next(c for c in asking.cards("runs", ["run"], {twin.source}, lambda d: True, also=["parcel-runs"]))
    runs = replace(runs, whole={**runs.whole, "STATUS": True})
    loads = replace(runs, key="S2", name="lorry-loads", ident=runs.ident + 100000, values={**runs.values, "STATUS": ["KO", "OK"]}, said="", text="S2")
    m = (loads.ident, ["ROBOT"], {"agg": "count", "only": [["STATUS", "=", ["KO"]]], "part": []})
    got, card = several.main_source(m, loads, "failed runs", "failed runs by robot", [loads, runs])
    assert card is runs and got[1] == ["ROBOT"] and got[2]["only"] == [["STATUS", "=", ["FAILED"]]]
    killed = replace(runs, values={**runs.values, "STATUS": ["FAILED", "KILLED", "SUCCESS"]})
    assert several.main_source(m, loads, "failed runs", "failed runs by robot", [loads, killed])[0][2]["only"] == [["STATUS", "=", ["FAILED"]]]      # (the word that is typed, and not all that went wrong)
    assert several.main_source(m, loads, "failed loads", "failed loads by robot", [loads, runs])[1] is loads
    waiting = (loads.ident, [], {"agg": "count", "only": [["STATUS", "=", ["WAITING"]]], "part": []})
    assert several.main_source(waiting, loads, "waiting runs", "waiting runs", [loads, runs])[1] is loads      # (it has no such state)
    monkeypatch.setattr(unclear, "holds", lambda c, its: c is loads)
    assert several.main_source(m, loads, "failed runs", "failed runs of robot-1", [loads, runs])[1] is loads      # (robot-1 is in the loads only)
