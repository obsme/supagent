"""0.19.1: what 58 questions that nobody had read showed: "why did it crash?" asks for the cause and not how it goes; a word that the LLM read as a state is told, and is not "everything is counted";
"is the batch ok?" with three failures is not "yes, this is normal"; "on a weekday" is a condition."""
import pytest

from supagent.light import asking, finder
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, Said
from tests.test_light_mode import Talk, _ask, light  # noqa: F401

RUN = {"source": "S1", "calculate": "count", "field": "", "only": []}


@pytest.mark.parametrize("q, own", [
    ("is NORTH down?", []), ("did NORTH crash last night?", []), ("NORTH issues last night?", []), ("any issue on NORTH?", []), ("what's up with NORTH?", []), ("un souci sur NORTH ?", []),
    ("why did NORTH crash last night?", ["crash"]), ("pourquoi NORTH a crash\u00e9 ?", ["crashe"]), ("when did NORTH crash?", ["crash"]), ("how many times did NORTH crash?", ["crash"]), ("since when is NORTH offline?", ["offline"]),
    ("how many issues on NORTH?", ["issue"])])
def test_the_words_of_a_question_about_one_name(data, monkeypatch, q, own):  # noqa: F811
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(finder, "subject_words", lambda: {*finder.index().index_words, "issue"})      # (an index of tickets: "issue" is one of its words)
    got = LightAgent._own_words(q, ["NORTH"])
    assert [w for w in got if w not in ("time",)] == [finder.stem(w) for w in own], got


@pytest.mark.parametrize("w, q, only, said", [
    ("stuck", "any SHOP jobs stuck?", [["APPLICATION", "=", ["SHOP"]], ["STATUS", "=", ["RUNNING"]]], "STATUS = RUNNING"),
    ("returned", "how many returned runs?", [], ""), ("returned", "how many returned runs in NORTH?", [["ZONE", "=", ["NORTH"]]], ""),
    ("returned", "how many failed returned runs?", [["STATUS", "=", ["FAILED"]]], ""), ("returned", "broken returned runs?", [["STATUS", "=", ["FAILED"]]], ""),
    ("returned", "how many returned orders?", [["CHANNEL", "!=", ["TEST"]]], ""), ("waiting", "tickets waiting too much?", [["SLA_BREACHED", "=", ["true"]]], "SLA_BREACHED = true"),
    ("returned", "late returned orders?", [["LATE", "=", ["true"]]], "")])
def test_the_condition_that_stands_for_a_word(w, q, only, said):
    from supagent.light import proof

    assert proof.stands_for(finder.stem(w), (1, [], {"agg": "count", "only": only}), q) == said


def test_a_word_read_as_a_state_is_told_and_not_everything_is_counted(data, monkeypatch):  # noqa: F811
    text, _t, a = _ask(monkeypatch, "how many returned runs yesterday?", Talk(form(**{**RUN, "name": "returned runs", "only": FAILED})))
    assert a.calls == 1 and "**returned** was read as STATUS = FAILED" in text and "Not limited" not in text and "**150**" in text, text
    text, _t, a = _ask(monkeypatch, "combien de runs renvoy\u00e9s hier ?", Talk(form(**{**RUN, "name": "runs renvoy\u00e9s", "only": FAILED})))
    assert "a \u00e9t\u00e9 lu comme STATUS = FAILED" in text and "Sans la condition" not in text, text


def _counted(name, value, usual):
    from supagent.light.reading import Line, Reading

    return Reading(system="index", board="", board_title="runs", title=name, called=name, unit="", adds=True, lines=[Line("", value=value, usual=usual, change=None, verdict="normal")])


@pytest.mark.parametrize("q, failed, usual, said", [
    ("is the batch ok?", 3, 0.5, "**Not quite.** failed runs: **3**, usually 0.5."), ("is the batch ok?", 1, 0.5, "**Yes, this is normal.**"), ("is the batch ok?", 41, 40, "**Yes, this is normal.**"),
    ("est-ce que le batch est normal ?", 3, 0.5, "**Pas tout \u00e0 fait.** failed runs : **3**, d\u2019habitude 0,5.")])
def test_three_failures_are_not_yes_this_is_normal(q, failed, usual, said):
    from supagent.light import say

    got = say.is_normal(q, [_counted("successful runs", 33, 33), _counted("failed runs", failed, usual)], said.startswith("**Pas"))
    assert got.strip() == said, got


@pytest.mark.parametrize("q, said", [
    ("what share of the runs failed on a weekday?", "on a weekday"), ("failed runs on weekdays", "on weekdays"), ("orders during office hours", "during office hours"), ("orders on working days last month", "on working days"),
    ("les runs en semaine", "en semaine"), ("commandes pendant les heures de bureau", "pendant les heures de bureau"), ("orders this weekend", ""), ("failed runs on monday", ""), ("orders on the last 3 days", ""), ("runs en semaine 38", "")])
def test_the_days_that_no_figure_here_can_choose(q, said):
    assert asking.together_said(q) == said


def test_what_piles_up_is_what_waits():
    assert {"queue", finder.stem("pending")} <= {*finder.others(finder.stem("piling")), *finder.others(finder.stem("pile"))}


@pytest.mark.parametrize("name, conditions, field, holds", [
    ("total pnl", [["DESK", "=", ["TIMBER"]]], "PNL_TOTAL", True), ("total pnl", [["PNL_STATUS", "=", ["OFFICIAL"]]], "PNL_TOTAL", True), ("official pnl", [["PNL_STATUS", "=", ["OFFICIAL"]]], "PNL_TOTAL", False),
    ("failed jobs", [["STATUS", "=", ["FAILED"]]], "jobs", False), ("stuck jobs", [["STATUS", "=", ["RUNNING"]]], "jobs", False), ("failed jobs", [["REGION", "=", ["EMEA"]]], "jobs", True),
    ("web orders", [["CHANNEL", "=", ["WEB"]]], "orders", False), ("", [["DESK", "=", ["A"]]], "", False)])
def test_the_name_of_a_figure_stays_when_it_holds(name, conditions, field, holds):
    from supagent.light import proof

    assert proof.names_none_of(name, conditions, field) is holds



ONE = form(**{**RUN, "name": "runs", "only": ["ZONE=NORTH"]})


def _talk(monkeypatch, first):
    """One conversation, a question after the other; the LLM is there for the first one only."""
    trace = []

    def say_(q):
        text, t, _a = _ask(monkeypatch, q, Talk() if trace else Talk(first), earlier=[Said(trace[-1])] if trace else ())
        trace.append(t)
        return text
    return say_


def test_a_name_alone_is_the_same_figure_for_it(data, monkeypatch):  # noqa: F811
    """Seen: "WOOL?" after the PnL of TIMBER gave seven figures of the dashboards; a desk is no application."""
    say_ = _talk(monkeypatch, ONE)
    first = say_("how many runs in NORTH yesterday?")
    text = say_("SOUTH?")
    assert "ZONE = SOUTH" in text and "ZONE = NORTH" not in text and "**480**" in text, (first, text)
    text = say_("compare to NORTH?")
    assert "| SOUTH |" in text and "| NORTH |" in text and "runs" in text.split("|")[0].lower(), text


@pytest.mark.parametrize("q, alone", [("SOUTH?", True), ("SOUTH or NORTH?", True), ("compare to SOUTH", True), ("SOUTH vs NORTH ?", True), ("any problem on SOUTH?", False), ("how is SOUTH?", False), ("SOUTH yesterday?", False),
                                      ("why SOUTH?", False), ("SOUTH down?", False)])
def test_names_alone(data, q, alone):  # noqa: F811
    from superset import db

    from supagent.light.agent import LightAgent
    from supagent.models import KObject

    ident = db.session.query(KObject).filter_by(kind="index", name="parcel-runs").one().id
    last = {"measures": [[ident, [], {"agg": "count", "only": [["ZONE", "=", ["NORTH"]]], "part": []}]], "where": {}}
    assert LightAgent._another_value(q, {"SOUTH": [], "NORTH": []}, last, {"ZONE": "SOUTH"}) is alone
    assert not LightAgent._another_value(q, {"SOUTH": [], "NORTH": []}, {**last, "measures": [[ident, [], {"agg": "count", "only": [], "part": []}]]}, {"ZONE": "SOUTH"})      # (nothing was limited to a zone)


def test_the_names_compared_before_are_never_lost_nor_added_up(data, monkeypatch):  # noqa: F811
    say_ = _talk(monkeypatch, form(**{**RUN, "name": "failed runs", "only": ["ZONE=NORTH", *FAILED]}))
    text = say_("how many failed runs in NORTH yesterday?")
    assert "STATUS = FAILED" in text and "ZONE = NORTH" in text, text
    text = say_("NORTH or SOUTH?")
    assert "| NORTH |" in text and "| SOUTH |" in text and "STATUS = FAILED" in text, text
    text = say_("only robot-1?")
    assert "ZONE = NORTH or SOUTH" in text and "robot-1" in text, text      # (it was of every zone)
