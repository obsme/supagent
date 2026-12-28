"""(0.20.0) A limit that a person writes ("took longer than 30 min", "long means over 1 hour") is the one that is read: no ready flag instead of it, no name that nobody said, no state of the
question before, and the period of the question before when nothing says another one."""
from __future__ import annotations

import datetime as dt

import pytest

from supagent.light import agreed, asking, proof, window
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light, login  # noqa: F401

NOW = dt.datetime(2026, 9, 24, 23, 30)


def card(**more):
    return asking.Card("S1", "index", 1, "press-runs", 1, fields={"STATUS": "word", "LONG_RUN": "word", "LATE": "word", "ZONE": "word", "SERVER": "word", "DURATION_S": "number", "WAIT_S": "number", "BEGAN": "date", **more},
                       values={"STATUS": ["FAILED", "RUNNING", "SUCCESS"], "LONG_RUN": ["false", "true"], "LATE": ["false", "true"], "ZONE": ["NORTH", "SOUTH"], "SERVER": ["srv-north-3", "srv-north-12", "srv-south-3"]},
                       whole={"STATUS": True, "LONG_RUN": True, "ZONE": True}, idents={"STATUS": 2, "LONG_RUN": 3, "LATE": 4, "ZONE": 5, "SERVER": 6, "DURATION_S": 7, "WAIT_S": 8, "BEGAN": 9},
                       units={"DURATION_S": "s", "WAIT_S": "s"})


@pytest.fixture(autouse=True)
def _app(data):  # noqa: F811
    """The words of the lab: runs, robots."""


def filled(q, only=(), defined=(), name="runs", **more):
    from supagent.light import several

    got, wrong = several._checked({"figures": [{"source": "S1", "calculate": "count", "only": list(only), "name": name, **more}], "by": ""}, q, [card()], {}, [], list(defined))
    assert got is not None, wrong
    return sorted((c[0], c[1], tuple(str(v) for v in c[2])) for c in got[0][0][0][2]["only"])


# --------------------------------------------------------------------------- what a word means, for something
@pytest.mark.parametrize("q, term, about, text", [
    ("long for a run means over 1 hour", "long", "run", "over 1 hour"), ('for night runs, "long" means longer than 4 hours', "long", "night runs", "longer than 4 hours"),
    ("for the runs, long is more than 2h", "long", "runs", "more than 2h"), ("when we talk about tickets, urgent means P1 or P2", "urgent", "tickets", "P1 or P2"),
    ("in the batch a late job = one that ended after 06:00", "late job", "batch", "one that ended after 06:00"), ("pour les runs, long veut dire plus de 2 heures", "long", "runs", "plus de 2 heures"),
    ("pour nous, \u00ab les n\u00f4tres \u00bb ce sont SHOP et STOCK", "n\u00f4tres", "", "SHOP et STOCK"), ("for us \u201cours\u201d means SHOP and STOCK", "ours", "", "SHOP and STOCK"),
    ("for us, long means over 1 hour", "long", "", "over 1 hour"), ("bad for us is FAILED or KILLED", "bad", "", "FAILED or KILLED")])
def test_a_meaning_and_what_it_is_about(q, term, about, text):
    got = agreed.meaning(q)
    assert got is not None and (got.term, got.about, got.text) == (term, about, text), got


@pytest.mark.parametrize("q", ["for yesterday, by zone", "for SHOP, is it late?", "for the runs of SHOP, only the failed ones", "in the batch, what failed?", "for SHOP show the runs", "for tonight we have two releases", "the batch for us is late"])
def test_what_is_still_no_meaning(q):
    assert agreed.meaning(q) is None, agreed.meaning(q)


def test_a_meaning_is_used_for_what_it_is_about():
    chat = agreed.of_chat([{"role": "user", "content": "long for a run means over 1 hour"}])
    assert [m.term for m in chat.of("list the runs in SOUTH that are long", {"run", "order"})] == ["long"]
    assert [m.term for m in chat.of("how many long ones yesterday?", {"run", "order"})] == ["long"]
    assert not chat.of("how many long orders?", {"run", "order"}) and not chat.of("how many runs?", {"run", "order"})
    assert "long (run) = over 1 hour" in chat.meanings[0].told()


@pytest.mark.parametrize("text, english, french", [
    ("over 1 hour", "more than 1 hour", "plus de 1 hour"), ("longer than 4 hours", "more than 4 hours", "plus de 4 hours"), ("a run of more than 90 minutes", "more than 90 minutes", "plus de 90 minutes"), ("> 2h", "more than 2h", "plus de 2h"),
    (">= 500 EUR", "at least 500 eur", "au moins 500 eur"), ("plus de 2 heures", "more than 2 heures", "plus de 2 heures"), ("less than 5 min", "less than 5 min", "moins de 5 min"),
    ("2 hours or more", "at least 2 hours", "au moins 2 hours"), ("STATUS = FAILED", "", ""), ("P1 or older than 2 days", "", ""), ("between 1 and 2 hours", "", "")])
def test_the_limit_of_a_meaning(text, english, french):
    m = agreed.Meaning("long", text)
    assert (m.limit(False), m.limit(True)) == (english, french)


# --------------------------------------------------------------------------- the limit, and no flag instead of it
@pytest.mark.parametrize("q, only, reads", [
    ("how many runs took longer than 30 min yesterday", ["LONG_RUN=true"], [("DURATION_S", ">", ("1800",))]),
    ("how many runs took longer than 30 min yesterday", [], [("DURATION_S", ">", ("1800",))]),
    ("how many runs lasted less than 5 minutes in SOUTH", ["ZONE=SOUTH"], [("DURATION_S", "<", ("300",)), ("ZONE", "=", ("SOUTH",))]),
    ("combien de runs ont dur\u00e9 plus de 2 heures hier", ["LONG_RUN=true"], [("DURATION_S", ">", ("7200",))]),
    ("how many long runs yesterday, more than 4 hours", ["LONG_RUN=true"], [("DURATION_S", ">", ("14400",))]),
    ("how many runs took more than 1 hour", ["LONG_RUN=true", "DURATION_S>3600"], [("DURATION_S", ">", ("3600",))]),
    ("how many late runs took more than 1 hour", ["LATE=true"], [("DURATION_S", ">", ("3600",)), ("LATE", "=", ("true",))]),
    ("how many runs waited more than 10 min", ["WAIT_S>600"], [("WAIT_S", ">", ("600",))]),
    ("how many long runs yesterday", ["LONG_RUN=true"], [("LONG_RUN", "=", ("true",))])])
def test_a_limit_that_is_said_is_the_one_that_is_read(q, only, reads):
    assert filled(q, only) == reads


def test_a_record_that_has_not_ended_has_no_duration():
    """Seen: 5,860 jobs are running and none has a duration: "running for more than 2 hours" is of when they began (light.derived.older), and no flag."""
    assert filled("how many runs still running for more than 2 hours", ["STATUS=RUNNING", "LONG_RUN=true"]) == [("STATUS", "=", ("RUNNING",))]


@pytest.mark.parametrize("q", ["which runs are still running for more than 5 hours in NORTH?", "runs in NORTH running for more than 5 hours", "quels runs tournent depuis plus de 5 heures dans NORTH ?", "runs encore en cours, plus de 5 heures, NORTH"])
def test_those_that_ended_are_not_counted_for_those_that_run(q):
    """Seen in the lab: "still running for more than 5 hours in APAC", a form that says no state: the finished jobs that took more than 5 hours, without a word."""
    measure = (1, [], {"agg": "count", "only": [["ZONE", "=", ["NORTH"]], ["LONG_RUN", "=", ["true"]]], "part": []})
    assert proof.timed(measure, card(), q) == measure


@pytest.mark.parametrize("q", ["runs with a running time above 30 minutes today", "long running runs yesterday, more than 30 minutes", "runs that ran more than 30 min"])
def test_a_running_time_is_a_duration(q):
    measure = (1, [], {"agg": "count", "only": [["LONG_RUN", "=", ["true"]]], "part": []})
    assert proof.timed(measure, card(), q)[2]["only"] == [["DURATION_S", ">", ["1800"]]]


def test_a_limit_of_something_else_is_not_put_on_the_duration():
    """"More than 90 failed runs", "waited more than 10 min": no duration of the run."""
    assert filled("which zones have more than 90 failed runs", ["STATUS=FAILED"], name="failed runs") == [("STATUS", "=", ("FAILED",))]
    assert filled("how many runs waited more than 10 min", []) == []


# --------------------------------------------------------------------------- a name that nobody said
NOTE = "- Note: the paint grid servers: The night batch runs on the paint grid: srv-north-3, srv-north-12 and srv-south-3. Their CPU is in the metrics."


@pytest.mark.parametrize("q, kept", [("how many runs in NORTH took longer than 30 min", False), ("runs of <SRV_A> today", False), ("cpu of the servers of NORTH today", False), ("how many runs on the paint grid yesterday", True),
                                     ("how many runs on the servers of the grid", True), ("runs of srv-north-3", True), ("runs of server 3 in north", True)])
def test_a_note_gives_its_names_to_a_question_about_it_only(q, kept):
    """Seen: "how many jobs in EMEA took longer than 30 min": of two servers, because a page of the team names them for something else."""
    from supagent.light import several

    assert several.invented(["SERVER", "=", ["srv-north-3", "srv-north-12"]], q, [NOTE]) is not kept


def test_a_meaning_that_names_applications_gives_them():
    from supagent.light import several

    said = agreed.Meaning("ours", "SHOP and STOCK").told()
    assert not several.invented(["APPLICATION", "=", ["SHOP", "STOCK"]], "how many failed runs for ours", [said])
    assert not several.invented(["APPLICATION", "=", ["SHOP"]], "failed runs of the critical applications", ["- The critical applications are SHOP and STOCK."])


def test_the_region_is_put_in_place_of_the_servers_nobody_named():
    """The servers go, and the word that was asked (NORTH) becomes the condition."""
    q = "how many runs in NORTH yesterday"
    from supagent.light import several

    got, _w = several._checked({"figures": [{"source": "S1", "calculate": "count", "only": ["SERVER=srv-north-3|srv-north-12"], "name": "runs"}], "by": ""}, q, [card()], {}, [], [NOTE])
    forms = [{"measure": m, "only": m[2]["only"], "card": c} for m, c in got[0]]
    assert not asking.completed(q, forms) and [c for c in forms[0]["measure"][2]["only"]] == [["ZONE", "=", ["NORTH"]]]


# --------------------------------------------------------------------------- the next question
@pytest.mark.parametrize("q", ["now only for SHOP", "now for SHOP", "ok now just the failed ones", "now show it by zone", "maintenant seulement SHOP", "and now by server", "now compare SHOP and STOCK", "maintenant par zone", "now the same for SHOP"])
def test_now_that_only_goes_on_is_no_period(q):
    assert window.read(q, NOW) is None


@pytest.mark.parametrize("q", ["and now?", "how many runs are running now?", "now", "what is the queue right now?", "et maintenant ?", "only the ones running now", "now vs yesterday", "status of SHOP now"])
def test_now_is_still_a_period(q):
    assert window.read(q, NOW) is not None


@pytest.mark.parametrize("q, before, kept", [
    ("and how many are still running?", "how many failed runs today?", ["RUNNING"]), ("et combien tournent encore ?", "combien de runs FAILED aujourd'hui ?", ["RUNNING"]),
    ("and the running ones too", "how many failed runs today?", ["FAILED", "RUNNING"]), ("failed and running together", "how many failed runs today?", ["FAILED", "RUNNING"]), ("add the running ones", "how many failed runs today?", ["FAILED", "RUNNING"])])
def test_another_state_takes_the_place_of_the_one_before(q, before, kept):
    """Seen: "combien d'\u00e9checs ?", then "et combien tournent encore ?": those that are RUNNING or FAILED."""
    measure = (1, [], {"agg": "count", "only": [["STATUS", "=", ["RUNNING", "FAILED"]], ["ZONE", "=", ["SOUTH"]]], "part": []})
    got = proof.instead_of(measure, card(), q, f"{before}\nSTATUS = FAILED")
    assert sorted(got[2]["only"][0][2]) == kept and got[2]["only"][1] == ["ZONE", "=", ["SOUTH"]]


# --------------------------------------------------------------------------- the whole way
def test_a_meaning_with_a_limit_is_read_as_if_it_was_typed(data, monkeypatch):  # noqa: F811
    first, trace, _a = _ask(monkeypatch, "long for a run means over 1 hour", Talk())
    assert "Noted" in first and "long" in first, first
    history = [{"role": "user", "content": "long for a run means over 1 hour"}, {"role": "assistant", "content": first}]
    given = form(source="S1", calculate="count", name="long runs")
    llm = Talk(given, given)
    answer, _t, agent = _ask(monkeypatch, "how many runs in SOUTH that are long yesterday?", llm, earlier=[Said(trace)], history=history)
    assert "more than 1 hour" in llm.asked[0][0][-1]["content"], llm.asked[0][0][-1]["content"]
    assert any("DURATION_S" in sql and "3600" in sql for sql in data.asked[-3:]), (answer, data.asked[-3:])
    assert "Read as you said" in answer and "over 1 hour" in answer, answer


def test_the_period_stays_when_only_the_thing_changes(data, monkeypatch):  # noqa: F811
    q = "how many failed runs yesterday?"
    given = form(source="S1", calculate="count", only=["STATUS=FAILED"], name="failed runs")
    first, trace, _a = _ask(monkeypatch, q, Talk(given, given))
    answer, _t, _a = _ask(monkeypatch, "now only for robot-3", Talk(given, given), earlier=[Said(trace)], history=[{"role": "user", "content": q}, {"role": "assistant", "content": first}])
    assert "yesterday" in answer and "last hour" not in answer and "robot-3" in answer, answer


def test_the_cpu_is_the_cpu_whatever_modes_the_form_holds():
    """Seen: the average of the seconds of each mode, "mode != idle": 1/7 of the CPU of the server."""
    c = asking.Card("S1", "metric", 5, "node_cpu_seconds_total", 1, fields={"node": "word", "mode": "word"}, values={"node": ["srv-north-3"], "mode": ["idle", "user"]}, whole={"mode": True}, idents={}, metric_type="counter")
    from supagent.light import several

    got, wrong = several._checked({"figures": [{"source": "S1", "calculate": "average", "only": ["node=srv-north-3", "mode!=idle"], "name": "cpu"}], "by": ""}, "cpu of srv-north-3 on that day", [c], {}, [], [])
    assert got is not None, wrong
    how = got[0][0][0][2]
    assert how["agg"] == "resource" and how["resource"] == "cpu" and how["only"] == [["node", "=", ["srv-north-3"]]], how


# --------------------------------------------------------------------------- still running, right now
@pytest.mark.parametrize("q, now", [("how many jobs are still running right now?", True), ("tickets ouverts en ce moment", True), ("how many failed in the last hour, now?", False), ("running jobs yesterday", False)])
def test_right_now_is_no_period_of_an_hour(q, now):
    w = window.read(q, NOW)
    assert w is not None and window.only_now(q, w) is now


def test_what_still_runs_now_is_probed_and_said(monkeypatch):
    """Seen: "how many jobs are still running right now?": 98, the RUNNING lines of the last hour, of an index whose RUNNING lines stay for ever."""
    from types import SimpleNamespace as NS

    from supagent.light import derived, ops
    from supagent.light.agent import LightAgent

    q = "how many runs are still running right now?"
    a = LightAgent.__new__(LightAgent)
    a.username, a.now, a.until, a.french = "admin", NOW, None, False
    t = NS(measures=[(1, [], {"agg": "count", "only": [["STATUS", "=", ["RUNNING"]]], "part": []})], cards=[], where={}, window=window.read(q, NOW), plan=None)
    monkeypatch.setattr(ops, "still", lambda *_a: False)
    assert a._still(t, q) == "" and derived.stays(t, q) == "RUNNING"
    t = NS(**{**vars(t), "measures": [(1, [], {"agg": "count", "only": [["STATUS", "=", ["RUNNING"]]], "part": []})]})
    monkeypatch.setattr(ops, "still", lambda *_a: window.Window(NOW - dt.timedelta(days=3), NOW, "now", True))
    assert a._still(t, q) == "RUNNING" and t.window.label == "now" and derived.stays(t, q) == ""
    t.window = window.read("running runs yesterday", NOW)
    monkeypatch.setattr(ops, "still", lambda *_a: pytest.fail("a period is said"))
    assert a._still(t, "running runs yesterday") == "RUNNING"
