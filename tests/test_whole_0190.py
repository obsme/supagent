"""(0.19.0) A follow-up that leaves out what was said before is written whole by the LLM (light.whole), checked by the program, then asked as if nothing had been said before."""
import json

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_chat_data_first_0161 import quiet  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401

FAILED = ["STATUS=FAILED"]
LAST = {"question": "cpu by server in emea", "names": ["srv-7", "srv-12", "srv-9"], "period": ["", "", "yesterday", True], "where": {"region": "emea"}}


def said(question):
    return {"content": json.dumps({"question": question}), "tool_calls": []}


def runs(**kw):
    return form(source="S1", calculate="count", name="failed runs", only=FAILED, **kw)


@pytest.mark.parametrize("q, new, yes", [
    ("the top 3", "the top 3 servers by cpu in emea", True), ("what runs on the first?", "what runs on srv-7?", True), ("what runs on the first?", "what runs on srv-1?", False), ("and STOCK?", "cpu by server", False),
    ("the top 3", "cpu by server in emea\nsrv-7: 60 %", False), ("the top 3", "", False), ("the top 3", "x " * 40, False), ("and waiting?", "how many servers?", False), ("and yesterday?", "cpu by server in emea yesterday", True),
    ("the top 3", "the top 3 servers by cpu in APAC", False)])
def test_nothing_is_added_and_nothing_is_lost(app, q, new, yes):
    from supagent.light import whole

    assert whole.sound(new, q, LAST, ["wait"] if "waiting" in q else []) is yes


def test_what_the_llm_is_told():
    from supagent.light import whole

    told = whole.messages("the top 3", {**LAST, "before": "how is production?"})
    assert told[-1]["content"] == "BEFORE: how is production?\nQUESTION: cpu by server in emea\nNAMES: srv-7, srv-12, srv-9\nPERIOD: yesterday\nLAST MESSAGE: the top 3"
    assert "PERIOD" not in whole.messages("x", {**LAST, "period": ["", "", "last 24 hours", False]})[-1]["content"]
    assert whole.names_of({"first": ["A"]}) == ["A"] and whole.names_of({"where": {"application": "SHOP"}}) == ["SHOP"] and whole.names_of({}) == []


@pytest.mark.parametrize("msg, wanted", [
    (said("the top 3 servers by cpu in emea"), "the top 3 servers by cpu in emea"), (said("The top 3?"), ""), ({"content": "I cannot say"}, ""), ({"content": "{\"other\": 1}"}, ""), ({"content": "{broken}"}, ""),
    ({"content": "", "tool_calls": [{"function": {"arguments": json.dumps({"question": "the top 3 servers by cpu"})}}]}, "the top 3 servers by cpu")])
def test_the_answer_of_the_llm(app, msg, wanted):
    from supagent.light import whole

    assert whole.write(Talk(msg), "the top 3", LAST, []) == wanted


def test_a_word_that_was_lost_is_asked_for_once(app):
    """Seen: "oracle tablespaces", "and the sessions?": "when will the first oracle tablespace be full?"."""
    from supagent.light import whole

    llm = Talk(said("when will the disks be full?"), said("how many oracle sessions?"))
    assert whole.write(llm, "and the sessions?", {"question": "oracle tablespaces"}, ["session"]) == "how many oracle sessions?" and "It must keep: session" in llm.asked[1][0][-1]["content"]
    assert whole.write(Talk(said("when will the disks be full?"), said("the disks")), "and the sessions?", {"question": "oracle tablespaces"}, ["session"]) == ""


def test_the_question_of_an_exact_follow_up_says_what_it_follows(data, monkeypatch):  # noqa: F811
    """Seen: "average basket", "by channel", "the best one": "which channel is the best one?", of nothing."""
    first = _first(monkeypatch, runs(), q="failed parcel runs yesterday")
    _t, then, _a = _ask(monkeypatch, "by robot?", Talk(), earlier=[Said(first)])
    assert then[0]["args"]["state"]["question"] == "failed parcel runs yesterday; by robot?"
    _t, then, _a = _ask(monkeypatch, "and today?", Talk(), earlier=[Said(then)])
    _t, then, _a = _ask(monkeypatch, "only robot-2", Talk(), earlier=[Said(then)])
    assert then[0]["args"]["state"]["question"] == "by robot?; and today?; only robot-2", then[0]["args"]["state"]["question"]


def test_every_kind_of_answer_says_what_was_asked(data, monkeypatch):  # noqa: F811
    """Seen: "average basket today" (nothing), "yesterday?", "by channel": the third no longer knew of a basket. An answer of the map said nothing of its question."""
    from supagent.light import agent as A

    first = _first(monkeypatch, runs(), q="failed parcel runs yesterday")
    monkeypatch.setattr(A.LightAgent, "_linked", lambda self, q: ("It runs on X", "X", "robot-1") if "runs on" in q else None)
    _t, then, _a = _ask(monkeypatch, "what runs on robot-1?", Talk(), earlier=[Said(first)])
    state = then[0]["args"]["state"]
    assert state["question"] == "what runs on robot-1?" and state["before"] == "failed parcel runs yesterday" and state["linked"] == "robot-1"
    a = A.LightAgent("admin")
    a.last, a.trace = {"nothing": "basket", "question": "average basket today", "before": ""}, [{"tool": "find", "args": {}}]
    a.now, a.french = A.dt.datetime(2026, 6, 1, 12), False
    assert "basket" in a._of_nothing("yesterday?") and a.trace[-1]["args"]["state"]["question"] == "average basket today; yesterday?"


@pytest.mark.parametrize("q, left_out", [("at what time?", True), ("on which day?", True), ("a quelle heure ?", True), ("depuis quand", False), ("what is the average basket of the shop today?", False)])
def test_a_question_word_after_at_or_on_leaves_the_rest_out(q, left_out):
    from supagent.light.agent import _LEFT_OUT

    assert bool(_LEFT_OUT.search(q)) is left_out


def _first(monkeypatch, *forms, q="failed parcel runs by robot yesterday"):
    return _ask(monkeypatch, q, Talk(*forms or [runs(by="ROBOT")]))[1]


def test_a_follow_up_is_asked_whole_and_the_answer_says_so(data, monkeypatch):  # noqa: F811
    first = _first(monkeypatch)
    assert first[0]["args"]["state"]["names"] == ["robot-3", "robot-2", "robot-1"], first[0]["args"]
    answer, trace, a = _ask(monkeypatch, "what about the top 2?", Talk(said("the top 2 robots by failed parcel runs yesterday"), runs(by="ROBOT")), earlier=[Said(first)])
    assert "*Read as: the top 2 robots by failed parcel runs yesterday*" in answer and "robot-3" in answer and "yesterday" in answer, answer
    state = trace[0]["args"]["state"]
    assert state["question"] == "the top 2 robots by failed parcel runs yesterday" and state["before"] == "failed parcel runs by robot yesterday"


def test_the_period_is_the_one_of_the_answer_before(data, monkeypatch):  # noqa: F811
    first = _first(monkeypatch)
    answer, trace, _a = _ask(monkeypatch, "the longest one?", Talk(said("which robot has the longest parcel runs?"), form(source="S1", calculate="maximum", field="DURATION_S", name="longest run", by="ROBOT")), earlier=[Said(first)])
    assert trace[0]["args"]["state"]["period"][2] == "yesterday", (answer, trace[0]["args"])


@pytest.mark.parametrize("q", ["and yesterday?", "only robot-2", "by status?", "why?", "is it normal?", "and for ZZTOP?", "failed parcel runs today", "since when?", "conveyor stops", "duration of the parcel runs"])
def test_what_follows_exactly_needs_no_llm_to_be_understood(data, monkeypatch, q):  # noqa: F811
    from supagent.light import whole

    first = _first(monkeypatch)
    monkeypatch.setattr(whole, "write", lambda *_a: pytest.fail("asked"))
    _ask(monkeypatch, q, Talk(runs(), runs()), earlier=[Said(first)])


def test_without_one_of_them_is_not_only_that_one(data, monkeypatch):  # noqa: F811
    first = _first(monkeypatch)
    answer, _t, a = _ask(monkeypatch, "without robot-3", Talk(), earlier=[Said(first)])
    assert a.calls == 0 and "ROBOT is not robot-3" in answer and answer.startswith("**robot-2**"), answer      # (read by the program: light.steps)


@pytest.mark.parametrize("bad", [said("failed runs of robot-9"), {"content": "no"}, RuntimeError("the LLM is down")])
def test_what_cannot_be_is_not_asked(data, monkeypatch, bad):  # noqa: F811
    first = _first(monkeypatch)
    answer, _t, _a = _ask(monkeypatch, "the busiest two?", Talk(bad, runs(by="ROBOT")), earlier=[Said(first)])
    assert "Read as" not in answer and "robot-9" not in answer, answer


def test_a_follow_up_that_finds_nothing_leaves_the_answer_before(data, monkeypatch):  # noqa: F811
    """Seen: "the biggest one": "I found nothing about biggest", then everything was about "biggest"."""
    first = _first(monkeypatch)
    answer, trace, _a = _ask(monkeypatch, "which carrier?", Talk(said("which carrier had the failed parcel runs yesterday?"), form(source="none"), form(source="none")), earlier=[Said(first)])
    state = trace[0]["args"]["state"]
    assert state.get("measures") and "nothing" not in state or "carrier" in answer, (answer, state)


def test_after_nothing_measures_it_the_subject_goes_on(data, monkeypatch):  # noqa: F811
    answer, first, _a = _ask(monkeypatch, "oracle tablespaces", Talk())
    assert "Nothing measures it" in answer and first[0]["args"]["state"]["question"] == "oracle tablespaces", (answer, first)
    answer, trace, _a = _ask(monkeypatch, "which one will be full first?", Talk(said("which oracle tablespace will be full first?")), earlier=[Said(first)])
    assert "Nothing measures it" in answer and "Read as: which oracle tablespace" in answer, answer


def test_a_program_gives_it_the_time_it_has(data, monkeypatch):  # noqa: F811
    from supagent.runner import Cancelled

    first = _first(monkeypatch)
    with pytest.raises(Cancelled):
        _ask(monkeypatch, "the busiest two?", Talk(Cancelled("stopped by the user")), earlier=[Said(first)])
