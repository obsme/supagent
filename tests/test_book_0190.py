"""(0.19.0) One book of figures: the same words are read from the same source, whatever the question adds to them."""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from tests.test_answers_0190 import said
from tests.test_asking_0150 import data, form, light  # noqa: F401
from tests.test_light_mode import Talk, _ask

FAILED = dict(source="S1", calculate="count", only=["STATUS=FAILED"])


def away():
    return Talk(RuntimeError("never asked"))


# --------------------------------------------------------------------------- one figure, one source
@pytest.mark.parametrize("q, shows", [
    ("failed runs per zone yesterday", "| Zone |"), ("failed runs per hour yesterday", "highest"), ("how many failed runs of robot-3 today?", "robot-3"), ("which robot had the most failed runs yesterday?", "has the most failed runs"),
    ("failed runs of yesterday compared with last Monday", "compared with"), ("failed runs of each robot yesterday", "| Robot |"), ("runs en \u00e9chec par robot hier", "par robot"), ("the total number of failed runs yesterday", "Failed runs, yesterday: **150**")])
def test_a_figure_chosen_once_is_read_the_same_way_whatever_is_added(data, monkeypatch, q, shows):  # noqa: F811
    from supagent.light import known

    _t, trace, agent = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    assert agent.calls == 1 and [r.words for r in known.figures()] == [["fail run"]] and known.figures()[0].ask == "index:parcel-runs", known.figures()
    text, trace, agent = _ask(monkeypatch, q, away())
    assert agent.calls == 0 and shows in text and "STATUS = FAILED" in text and "parcel-runs" in text, text


def test_another_calculation_a_limit_or_a_split_it_has_not_is_left_to_the_llm(data, monkeypatch):  # noqa: F811
    _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    for q in ("average failed runs yesterday", "failed runs by country yesterday", "share of failed runs yesterday", "failed runs longer than 5 minutes yesterday"):
        llm = Talk(form(**FAILED), form(**FAILED))
        _ask(monkeypatch, q, llm)
        assert llm.asked and "Asked before: the figure \"failed runs\" was read from the index parcel-runs" in llm.asked[0][0][-1]["content"], q


def test_what_is_of_one_question_is_not_kept(data, monkeypatch):  # noqa: F811
    from supagent.light import known

    for q, filled in (("runs of the north yesterday", dict(source="S1", calculate="count", only=["STATUS=FAILED"])),              # a condition nobody said
                      ("maximum duration of the runs yesterday", dict(source="S1", calculate="maximum", field="DURATION_S")),
                      ("share of failed runs yesterday", dict(source="S1", calculate="share", part=["STATUS=FAILED"])),
                      ("purple runs yesterday", dict(source="S1", calculate="count"))):                                            # a word that nothing explains
        _ask(monkeypatch, q, Talk(form(**filled), form(**filled)))
        assert known.figures() == [], q


def test_a_near_word_is_not_the_same_figure(data, monkeypatch):  # noqa: F811
    from supagent.light import finder, known, routing

    assert finder.canonical("echec") == "fail" and finder.canonical("commande") == "order" and finder.canonical("revenue") == "revenue" and finder.canonical("fail") == "fail"
    assert "revenue" in finder.meaning("order") and known.figure_key(["echec", "job"]) == known.figure_key(["job", "fail"]) != known.figure_key(["error", "job"])
    monkeypatch.setattr(known, "figures", lambda *_a: [routing.Chosen(["order"], "index:orders", "count")])
    assert routing.match("revenue yesterday", ["revenue"], {1}) is None and routing.match("commandes hier", ["commande"], {1})[0].ask == "index:orders" and routing.said_in("revenue yesterday", {1}) == []


def test_the_first_choice_stays_until_somebody_says_it_is_wrong(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import known, routing
    from supagent.models import Entry, KObject

    _t, trace, _a = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    ident = db.session.query(KObject.id).filter_by(kind="index", name="parcel-runs").scalar()
    assert known.keep_figure(["run", "fail"], (ident, [], {"agg": "count", "only": [], "part": []}), seen={data.source}) == "" and known.figures()[0].only == ["STATUS=FAILED"]
    _t, trace, agent = _ask(monkeypatch, "failed runs per robot today", away())
    assert "failed runs" in agent.route["said"] and "is read from the index parcel-runs since" in agent.route["said"]
    assert known.forget(trace) == 1 and known.figures() == []
    # what the team writes about these words: chosen again
    _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    e = Entry(title="Failed runs", classification="rule", category="x", fmt="text", content="failed runs are STATUS = 'TIMEOUT' too", version=1, enabled=True)
    db.session.add(e)
    db.session.commit()
    from supagent.knowledge import catalog

    getattr(catalog, "_KEPT", {}).clear()
    try:
        _t, _s, agent = _ask(monkeypatch, "failed runs per robot today", Talk(form(**FAILED, by="ROBOT"), form(**FAILED, by="ROBOT")))
        assert agent.calls >= 1
    finally:
        db.session.delete(e)
        db.session.commit()
        getattr(catalog, "_KEPT", {}).clear()
    # what the team teaches comes first
    monkeypatch.setattr(routing, "current", lambda: (1, [routing.Route(["failed runs"], "index:parcel-runs", "count", "", ["STATUS=TIMEOUT"])]))
    assert not isinstance(routing.match("failed runs", ["fail", "run"])[0], routing.Chosen) and all(not isinstance(r, routing.Chosen) for r in routing.said_in("failed runs per robot"))


def test_a_source_that_is_gone_or_not_theirs_is_not_used(data, monkeypatch):  # noqa: F811
    from supagent.light.agent import LightAgent

    _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(**FAILED)))
    real = LightAgent.sources
    monkeypatch.setattr(LightAgent, "sources", lambda self: real(self) - {data.source})
    text, _s, agent = _ask(monkeypatch, "failed runs per robot today", away())
    assert "parcel-runs" not in text


def test_the_old_questions_are_removed_and_the_figures_stay(ctx):  # noqa: F811
    import datetime as dt

    from superset.extensions import db

    from supagent.light import known
    from supagent.models import Known

    old = dt.datetime.utcnow() - dt.timedelta(days=known.DAYS + 1)
    db.session.query(Known).delete()
    for words in ("# order", known.FIGURE + "order"):
        db.session.add(Known(mark=known._mark(words), words=words, question=words, stamp="", used=0, chosen={"measures": [], "route": {"ask": "index:orders"}}, created_at=old))
    db.session.add(Known(mark="x", words="# sale", question="sales", stamp="", used=0, chosen={"measures": []}))
    db.session.commit()
    assert known.purge() == 1 and {r.words for r in db.session.query(Known)} == {known.FIGURE + "order", "# sale"}
    db.session.query(Known).delete()
    db.session.commit()


# --------------------------------------------------------------------------- the main source of two
def card(key, name, kind="index", docs=0, shown=0, said="", metric_type="", **fields):
    from supagent.light import asking

    return asking.Card(key, kind, int(key[1:]), name, 1, fields={f: "word" for f in fields}, values=dict(fields), whole={f: True for f in fields}, metric_type=metric_type, docs=docs, shown=shown, said=said)


def counted(c, by=(), **only):
    return (c.ident, list(by), {"agg": "count", "only": [[k, "=", v] for k, v in only.items()], "part": []})


@pytest.fixture()
def quiet_index(monkeypatch):
    from supagent.light import finder

    monkeypatch.setattr(finder, "index", lambda: NS(subjects=set(), used={}, index_words=set(), places=lambda *_a: {}))


def test_the_code_says_which_of_two_sources_is_the_main_one(quiet_index):
    from supagent.light.several import main_source

    runs = card("S1", "shop-jobs", docs=900000, STATE=["FAILED", "OK"], NODE=["n1", "n2"])
    batch = card("S2", "shop-night", docs=900, said="attempts of the night jobs", STATUS=["FAILED", "DONE"], SERVER=["n1", "n2"])
    counter = card("S3", "shop_jobs_total", "metric", shown=6, metric_type="counter", status=["FAILED", "OK"], app=["a"])
    some = [counter, batch, runs]
    m, c = main_source(counted(batch, ["SERVER"], STATUS=["FAILED"]), batch, "failed jobs by server", "failed jobs by server", some)
    assert c is runs and m == (1, ["NODE"], {"agg": "count", "only": [["STATE", "=", ["FAILED"]]], "part": []})
    assert main_source(counted(counter, status=["FAILED"]), counter, "failed jobs", "failed jobs per hour", some)[1] is runs
    assert main_source(counted(runs, STATE=["FAILED"]), runs, "failed jobs", "failed jobs", some)[1] is runs
    # its own word, a condition, a split that the other has not: the choice stays
    assert main_source(counted(batch, STATUS=["FAILED"]), batch, "failed night jobs", "failed night jobs", some)[1] is batch
    assert main_source(counted(batch, STATUS=["DONE"]), batch, "done jobs", "done jobs", some)[1] is batch
    assert main_source(counted(counter, ["app"], status=["FAILED"]), counter, "failed jobs by app", "failed jobs by app", some)[1] is counter
    # (0.21.0) "failed jobs and cpu by server": the counter has no servers, the runs have
    assert main_source(counted(counter, status=["FAILED"]), counter, "failed jobs", "failed jobs and cpu by server", some, "server") == ((1, ["NODE"], {"agg": "count", "only": [["STATE", "=", ["FAILED"]]], "part": []}), runs)
    # not a count, or nothing to compare
    assert main_source((2, [], {"agg": "avg", "only": [], "part": []}), batch, "duration", "duration", some)[1] is batch and main_source(counted(batch), batch, "jobs", "jobs", [batch])[1] is batch


def test_a_name_among_thousands_is_carried_and_a_limit_is_not(quiet_index):
    from supagent.light.several import _same_in

    runs = card("S1", "shop-jobs", STATE=["FAILED"], NODE=["n1"])
    runs.whole["NODE"] = False
    m = (2, [], {"agg": "count", "only": [["SERVER", "=", ["n977"]]], "part": []})
    assert _same_in(m, runs, "")[2]["only"] == [["NODE", "=", ["n977"]]]
    assert _same_in((2, [], {"agg": "count", "only": [["DURATION_S", ">", ["60"]]], "part": []}), runs, "") is None
    assert _same_in((2, ["COUNTRY"], {"agg": "count", "only": [], "part": []}), runs, "") is None


def test_each_source_says_its_own_name_for_the_split(quiet_index):
    from supagent.light.several import _split_of

    some = [card("S1", "a", NODE=["n1"]), card("S2", "b", COLOUR=["red"])]
    assert _split_of("jobs by server", some, ["server"]) == "\nBY server, in each source: S1 NODE, S2 has none" and _split_of("jobs", some, []) == "" and _split_of("jobs by planet", some, ["planet"]) == ""


@pytest.mark.parametrize("q, words, name", [("how many failed jobs per hour yesterday?", ["fail", "job"], "failed jobs"), ("jobs en \u00e9chec hier par serveur", ["fail", "job"], "jobs en \u00e9chec"),
                                            ("orders of yesterday", ["order"], "orders"), ("the weather", ["order"], ""), ("anything", [], "")])
def test_a_figure_is_called_as_the_question_calls_it(q, words, name):
    from supagent.light.several import said_as

    assert said_as(q, words) == name


# --------------------------------------------------------------------------- a command, or a question on the data
@pytest.mark.parametrize("q, wish", [("which reports do i have?", "list"), ("my reports", "list"), ("list my daily reports", "list"), ("quels sont mes rapports ?", "list"),
                                     ("which reports were late this week?", None), ("which reports failed yesterday?", None), ("quels rapports sont en retard ?", None), ("show the reports of the trading desk", None), ("late reports by desk this week", None), ("production report", "now")])
def test_a_command_is_one_only_when_the_whole_sentence_is(q, wish):
    from supagent.knowledge.words import norm
    from supagent.light import reports

    assert reports.intent(norm(q)) == wish


def test_the_card_says_how_much_a_source_holds(data):  # noqa: F811
    from supagent.light import asking, finder

    finder._STATE.update(index=None, checked=0.0)
    got = asking.cards("failed runs", ["fail", "run"], {data.source}, lambda _d: True)
    runs = next(c for c in got if c.name == "parcel-runs")
    assert runs.said and (f"{runs.docs:,.0f} records" in runs.text) == bool(runs.docs) and json.dumps(runs.text)


def test_said_is_the_helper_of_the_answers():
    assert callable(said)


def test_the_source_that_the_question_names_is_read_when_it_holds_the_condition(app, monkeypatch):
    """Seen: "did the night batch finish?" counted in the runs, with "no field of the batch says it": the batch has a status FAILED. And this choice was learned."""
    from supagent.light import asking, finder, several

    def card(key, name, status):
        return asking.Card(key=key, kind="index", ident=int(key[1:]), name=name, source=1, text="", fields={status: "word"}, values={status: ["FAILED", "SUCCESS"]}, idents={})
    runs, batch = card("S1", "plant-runs", "STATE"), card("S2", "plant-batch", "STATUS")
    monkeypatch.setattr(finder, "index", lambda: finder.Index())

    def got(q, value="FAILED", agg="count"):
        plan = several.Plan(["failed runs"])
        return several._put_right(([((1, [], {"agg": agg, "only": [["STATE", "=", [value]]], "part": []}), runs)], plan, []), q, [runs, batch])
    measures, plan, _lost = got("did the night batch finish?")
    assert measures[0][1] is batch and measures[0][0][0] == 2 and measures[0][0][2]["only"] == [["STATUS", "=", ["FAILED"]]] and not several.elsewhere(plan)
    for q, kw in (("did the night batch finish?", {"value": "LATE"}), ("did the night batch finish?", {"agg": "avg"})):      # (it cannot say it: said, and not learned)
        measures, plan, _lost = got(q, **kw)
        assert measures[0][1] is runs and several.elsewhere(plan)
    assert got("failed runs last night")[0][0][1] is runs


def test_two_figures_side_by_side_areof_the_same_things(quiet_index):
    """(0.21.0) The failures of one platform beside the incidents of another: no application in common."""
    from supagent.light.several import of_the_same_things

    incidents = card("S1", "desk-incidents", docs=900, APPLICATION=["ALPHA", "BETA"], STATE=["OPEN"])
    far = card("S2", "grid-jobs", docs=900000, APPLICATION=["GAMMA", "DELTA"], STATUS=["FAILED", "OK"])
    near = card("S3", "desk-runs", docs=9000, APPLICATION=["ALPHA", "ZETA"], STATE_INFO=["FAILED", "OK"])
    got = of_the_same_things([(counted(far, ["APPLICATION"], STATUS=["FAILED"]), far), (counted(incidents, ["APPLICATION"]), incidents)], "failures and incidents by application", [incidents, far, near])
    assert got[0] == ((3, ["APPLICATION"], {"agg": "count", "only": [["STATE_INFO", "=", ["FAILED"]]], "part": []}), near) and got[1][1] is incidents
    same = [(counted(near, ["APPLICATION"]), near), (counted(incidents, ["APPLICATION"]), incidents)]
    assert of_the_same_things(same, "runs and incidents by application", [incidents, far, near]) is same
    named = [(counted(incidents, ["APPLICATION"]), incidents), (counted(far, ["APPLICATION"], STATUS=["OK"]), far)]
    assert of_the_same_things(named, "incidents by application, and the grid", [incidents, far, card("S4", "desk-apps", APPLICATION=["GAMMA"])]) is named      # (the incidents are named: no other source in their place)
    alone = [(counted(far, ["APPLICATION"]), far), (counted(incidents, ["APPLICATION"]), incidents)]
    assert of_the_same_things(alone, "jobs and incidents by application", [incidents, far]) is alone
