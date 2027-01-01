"""(0.19.0) Questions badly typed, that ask nothing, or that ask to change something: in the chat and for another program."""

from __future__ import annotations

import pytest

from supagent.light import finder, spelled
from supagent.knowledge.words import norm
from tests.test_answers_0190 import FAILED, asked_by_a_program, form, said
from tests.test_asking_0150 import data, light  # noqa: F401


@pytest.mark.parametrize("typed, read", [
    ("failed runs yestarday", "failed runs yesterday"), ("failed runs yesteday by zone", "failed runs yesterday by zone"), ("averge memroy tody", "average memory today"),
    ("les \u00e9checs d'hier par serveru", "les \u00e9checs d'hier par serveur"), ("the lst wek", "the lst wek"), ("duration this moring", "duration this morning"),
    ("Yestarday the servers", "yesterday the servers"), ("erreurs la semiane derni\u00e8re", "erreurs la semaine derni\u00e8re"), ("fialed runs last weeek", "failed runs last week"),
    ("jobs en \u00e9chec heir par aplication", "jobs en \u00e9chec hier par application"), ("jobs of the heir", "jobs of the heir"),
    # what is a word, a name, or could be two things stays as it is
    ("loans at least 5 months", "loans at least 5 months"), ("the latest here", "the latest here"), ("jobs of the MEMROY pool", "jobs of the MEMROY pool"), ("srv-tody and tody_2", "srv-tody and tody_2"),
    ('the "tody" job', 'the "tody" job'), ("STATUS = fialed", "STATUS = fialed"), ("aujourd'hui", "aujourd'hui"), ("a report about Moday", "a report about Moday")])
def test_a_slip_is_read_as_it_was_meant(data, typed, read):  # noqa: F811
    assert spelled.read(typed)[0] == read


def test_a_word_of_the_data_is_never_a_slip(data, monkeypatch):  # noqa: F811
    monkeypatch.setitem(finder.index().values, "tody", [])
    assert spelled.read("runs of tody") == ("runs of tody", {})


def test_no_word_of_the_list_is_read_as_another():
    assert all(spelled.meant(w) is None or spelled.meant(w) in spelled.WORDS for w in spelled.ENGLISH | spelled.FRENCH) and not (spelled.ENGLISH | spelled.FRENCH) & spelled.WORDS
    assert spelled.slips("yestarday", "yesterday") == 1 == spelled.slips("tody", "today") == spelled.slips("diks", "disk") and spelled.slips("a", "abcd") == 9


def test_the_answer_says_what_was_read(data, light, monkeypatch):  # noqa: F811
    from supagent.light import api
    from supagent.security import acting_as

    asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", form(name="failed runs", **FAILED))
    with acting_as("admin"):
        got = api.ask("admin", "how many fialed parcel runs yestarday?")
    assert got["data"]["period"]["said"] == "yesterday" and got["data"]["llm_calls"] == 0, got
    assert "Read as: fialed = failed, yestarday = yesterday" in got["text"], got["text"]


@pytest.mark.parametrize("q", ["delete the index of the runs", "restart srv-002", "please kill run 4512", "can you fix the failed runs?", "red\u00e9marre le serveur srv-002", "supprime les tests",
                               "drop the table", "stop the server", "create a dashboard", "close the tickets"])
def test_nothing_is_changed_from_here(data, monkeypatch, q):  # noqa: F811
    from supagent.light.agent import ACT, ACT_ALONE, WRITE

    assert WRITE.match(q) or ACT.match(norm(q)) or ACT_ALONE.match(norm(q))
    got = asked_by_a_program(monkeypatch, q)
    assert got["status"] == "refused" and got["llm_calls"] == 0, got


@pytest.mark.parametrize("q", ["drop rate by zone", "restarts of the pods yesterday", "stops by conveyor", "fix version by team", "disk usage", "closed tickets yesterday", "scale factor", "kill rate",
                               "deployments yesterday", "resolved tickets", "stop reasons by robot", "why did the runs stop?", "active jobs yesterday", "active servers", "active pods",
                               "Tue 23/09 failed jobs", "tue 23/09", "active srv-1 jobs", "scale jobs by team", "fix rate 2026", "close price by book", "disabled users"])
def test_a_figure_is_no_order(app, q):
    from supagent.light.agent import ACT, ACT_ALONE, WRITE

    assert not (ACT.match(norm(q)) or ACT_ALONE.match(norm(q)) or WRITE.match(q))


def test_an_order_on_a_thing_gives_what_can_be_asked_of_it(data, monkeypatch):  # noqa: F811
    got = asked_by_a_program(monkeypatch, "restart robot-3")
    assert got["choices"] == ["what is wrong with robot-3?"], got


def test_a_question_that_asks_nothing_gets_whole_questions(data, monkeypatch):  # noqa: F811
    got = asked_by_a_program(monkeypatch, "is it ok?")
    assert got["status"] == "unclear" and got["choices"] and not any("report" in c.lower() for c in got["choices"]), got


def _read(value, usual, verdict, unit="", title="failed runs"):
    from supagent.light.reading import Line, Reading

    r = Reading("metric", "", "", title, lines=[Line(title, value, usual, None, verdict)])
    r.unit = unit
    return [r]


@pytest.mark.parametrize("q, value, usual, verdict, unit, said", [
    ("is it normal to have this many failed runs?", 5, 5, "normal", "", "Yes, this is normal."), ("is this usual?", 9, 5, "high", "", "No, this is not normal."),
    ("is it unusual?", 9, 5, "high", "", "Yes, this is unusual."), ("anything unusual on the runs?", 5, 5, "normal", "", "No, this is as usual."),
    ("are there more failed runs than usual?", 9, 5, "high", "", "Yes, more than usual."), ("are there more failed runs than usual?", 5, 5, "normal", "", "No, this is as usual."),
    ("are there more failed runs than usual?", 1, 5, "low", "", "No, less than usual."), ("fewer runs than usual?", 1, 5, "low", "", "Yes, less than usual."),
    ("are the runs slower than usual?", 90, 50, "high", "s", "Yes, more than usual."), ("did the runs end later than usual?", 90, 50, "high", "s", "Yes, more than usual."), ("did they end earlier than usual?", 90, 50, "high", "s", "No, more than usual."), ("are the runs faster than usual?", 90, 50, "high", "s", "No, more than usual."),
    ("is the traffic slower than usual?", 10, 50, "low", "requests", "Yes, less than usual."), ("is it worse than usual?", 9, 5, "high", "", "Yes, this is unusual."),
    ("est-ce plus lent que d'habitude ?", 90, 50, "high", "s", "Oui, plus que d\u2019habitude."), ("y a-t-il plus d'\u00e9checs que d'habitude ?", 5, 5, "normal", "", "Non, c\u2019est comme d\u2019habitude."),
    ("est-ce normal ?", 5, 5, "normal", "", "Oui, c\u2019est normal."),
    ("how many more failed runs than usual?", 9, 5, "high", "", ""), ("why is it unusual?", 9, 5, "high", "", ""), ("compare the runs with the usual", 9, 5, "high", "", ""), ("is srv-1 slow?", 9, 5, "high", "", "")])
def test_yes_or_no_comes_first_and_says_the_right_way(app, q, value, usual, verdict, unit, said):
    from supagent.light import say

    got = say.is_normal(q, _read(value, usual, verdict, unit), said.startswith(("Oui", "Non")), True)
    assert got.strip("* ") == said, got


def test_a_known_thing_and_an_unknown_subject_is_said(data, monkeypatch):  # noqa: F811
    got = asked_by_a_program(monkeypatch, "the weather for robot-3", form(source="none"))
    assert got["status"] == "not_found" and got["choices"] == ["what is wrong with robot-3?"] and not got["rows"], got


@pytest.mark.parametrize("q", ["performance of robot-3", "slowness on robot-3", "lenteur sur robot-3", "activity of robot-3 yesterday", "how available is robot-3"])
def test_how_a_thing_is_whatever_the_word(data, light, monkeypatch, q):  # noqa: F811
    got = asked_by_a_program(monkeypatch, q, form(source="none"))
    assert got["status"] not in ("not_found", "refused", "unclear"), got


def test_a_word_that_the_team_taught_is_never_a_slip(data, monkeypatch):  # noqa: F811
    from supagent.light import routing

    assert spelled.read("averge by zone") == ("average by zone", {"averge": "average"})
    monkeypatch.setattr(routing, "current", lambda: (1, [routing.Route(["averge runs"], "index:parcel-runs")]))
    assert spelled.read("averge by zone") == ("averge by zone", {})


@pytest.mark.parametrize("q, late, failed, said", [
    ("did all the reports go out on time yesterday?", 2, 0, "**No**: 2 late reports."), ("did all the reports go out on time yesterday?", 0, 0, "**Yes**: 0 late reports, 0 failed reports."),
    ("tous les rapports sont partis \u00e0 l'heure hier ?", 2, 1, "**Non** : 2 late reports, 1 failed reports."), ("are all the reports ok?", 0, 3, "**No**: 3 failed reports."),
    ("how many reports were late?", 2, 0, ""), ("all the late reports", 2, 0, "")])
def test_did_all_go_well(app, q, late, failed, said):
    from supagent.light import say
    from supagent.light.reading import Reading

    rs = [Reading("data", "", "", "x", called=n, every={"": float(v)} if v else {}, zero=not v) for n, v in (("Late reports", late), ("Failed reports", failed))]
    ms = [(1, [], {"agg": "count", "only": [["STATUS", "=", [v]]]}) for v in ("LATE", "FAILED")]
    assert say.all_well(q, rs, ms, said.startswith(("Oui", "**Non** "))).strip() == said
    assert say.all_well(q, rs[:1], [(1, [], {"agg": "count", "only": [["STATUS", "=", ["DELIVERED"]]]})], False) == ""


def test_a_bare_word_gets_what_there_is_of_it(data, monkeypatch):  # noqa: F811
    """It asks for no figure: what is recorded of it and what can be asked, at once, without the LLM."""
    from tests.test_several_0180 import Talk, _ask

    text, _t, agent = _ask(monkeypatch, "parcel runs", Talk())
    assert agent.calls == 0 and "parcel-runs" in text and text.startswith("**parcel runs: which figure do you want?**") and agent.state == "unclear" and agent.choices and f"1. {agent.choices[0]}" in text, text
    assert agent._bare("the runs", ["run"]) and not agent._bare("failed runs", ["fail", "run"]) and not agent._bare("how many runs", ["run"])


def test_a_kind_and_a_name_that_none_has(monkeypatch):
    """"The RISK application": which one is asked, never the figures of all of them."""
    from supagent.light import entities
    from supagent.light.agent import LightAgent

    k = entities.Kind(key="application", label="Applications", column=1, values={"creditrisk": "CREDITRISK", "marketrisk": "MARKETRISK", "shop": "SHOP"})
    monkeypatch.setattr(entities, "atlas", lambda *_a: entities.Atlas(kinds={"application": k}))
    a = LightAgent("admin")
    text = a._no_such("is the RISK application doing well today?", {})
    assert "No application is named RISK" in text and "**CREDITRISK**, **MARKETRISK**" in text and a.state == "unclear" and a.choices[0] == "is the CREDITRISK application doing well today?"
    for q in ("is the SHOP application down?", "is the API application down?", "the RISK applications", "failed RISK jobs", "RISK"):
        assert a._no_such(q, {}) is None, q
    assert a._no_such("application RISK", {}) is not None and a._no_such("the RISK app", {}) is not None and a._no_such("the RISK app", {"RISK": []}) is None


def test_general_words_are_answered_by_any_figure():
    from supagent.light import finder, several

    plan = several.Plan(names=["Total requests", "OK requests"])
    measures = [((1, [], {"agg": "count"}), None)]
    for part in ("what is the overall volume", "key metrics", "overall health", "or performance issues"):
        assert not several.unanswered(part, [w for w in finder.words_of(part) if w not in finder.ASKING], measures, plan, {"request"}, None), part
    assert several.unanswered("the number of traders", [finder.stem("traders")], measures, plan, {"request"}, None)


def test_a_column_has_the_word_of_the_question():
    from supagent.light import several

    assert several.asked_as("XY_SALES_REGION", ["region"]) == "region" and several.asked_as("STATUS", ["status"]) == "" and several.asked_as("POOL_NAME", ["server"]) == ""


def test_the_total_beside_who_has_the_most():
    """"How many jobs failed, and which application has the most?": one figure, for each and for all."""
    from supagent.light import asking

    for q, want in (("how many jobs failed yesterday and which application has the most?", "how many jobs failed yesterday by application?"),
                    ("total failed jobs today and which region is the worst?", "total failed jobs today by region?"),
                    ("combien de jobs en \u00e9chec hier et quelle application en a le plus ?", "combien de jobs en \u00e9chec hier par application?"),
                    ("how many orders were paid and in which country the most?", "how many orders were paid by country?"),
                    ("cpu usage of the servers and which one is the highest?", "cpu usage of the servers?"),
                    ("failed jobs by region, and which one has the least", "failed jobs by region, the lowest?"),
                    ("which application has the most failed jobs and how many in total?", "which application has the most failed jobs?")):
        assert asking.with_all(q) == (want, True), q
    for q in ("failed jobs and which application has the most errors?", "which application is the worst?", "the time of the requests, and which one is the slowest?", "CPU of srv-1 and which server is down?",
              "jobs and orders", "which application has the most failed jobs?"):
        assert asking.with_all(q) == (q, False), q


def test_soon_full_is_a_forecast_and_low_is_a_level(ctx):
    from supagent.light import asking, finder, form, resources

    for q in ("quels serveurs vont manquer de disque ?", "les disques bient\u00f4t pleins", "which tablespaces will be full soon?", "is any disk about to be full?", "which servers will run out of disk?"):
        assert form.asks_said(q) == "forecast", q
    for q in ("which servers are running low on memory?", "jobs running now", "a new disk"):
        assert form.asks_said(q) != "forecast", q
    assert resources.about([w for w in finder.words_of("servers running low on memory")], False) == (["memory"], False)
    assert asking.noun_of("are there more pricing errors than usual?") != "are" and asking.noun_of("quand le disque sera-t-il plein ?") != "quand"


def test_a_name_has_no_verb():
    from supagent.light import several

    for name, want in (("paid orders were", "paid orders"), ("orders were paid", "paid orders"), ("There more pricing errors than", "pricing errors"), ("failed jobs", "failed jobs"), ("less common errors", "less common errors")):
        assert several.as_noun(name, {"only": [["STATUS", "=", ["PAID"]]]}) == want, name


def test_a_status_that_does_not_last_is_not_compared():
    from supagent.light import kpis

    assert kpis.passing({"agg": "count", "only": [["STATUS", "=", ["RUNNING", "IN_PROGRESS"]]]}) == "RUNNING, IN_PROGRESS"
    for agg in ({"agg": "count", "only": [["STATUS", "=", ["FAILED"]]]}, {"agg": "count", "only": [["STATUS", "!=", ["RUNNING"]]]}, {"agg": "avg", "only": [["STATUS", "=", ["RUNNING"]]]}, "count", None, {"agg": "count"}):
        assert kpis.passing(agg) == "", agg


@pytest.mark.parametrize("q, kind", [
    ("what's up?", "state"), ("is everything ok?", "state"), ("it's slow", "state"), ("la prod est lente", "state"), ("what should I look at first this morning?", "state"), ("tout va bien ?", "state"),
    ("the app is down", "went_wrong"), ("nothing works", "went_wrong"), ("rien ne marche", "went_wrong"), ("the system does not respond", "went_wrong"), ("are the servers ok?", "went_wrong"), ("is a server in trouble?", "went_wrong"),
    ("any problem on the servers?", "went_wrong"), ("which servers are down?", ""), ("the pricing is slow", ""), ("are the jobs ok?", ""), ("is the CPU ok?", "")])
def test_a_question_that_names_nothing_is_about_everything(ctx, q, kind):
    from supagent.light import finder, kpis
    from supagent.light.agent import LightAgent

    a = LightAgent("admin")
    assert kpis.asked(q, a._own_words(q), {"app": [("field", 1, "CHANNEL", "orders", "APP")]} if "app" in q.split() else {}, a._split(q, [])) == kind
    assert finder.stem("licences") == finder.stem("license") and finder.stem("cancelled") == finder.stem("cancellation") == "cancel"


def test_the_problems_of_a_thing_are_not_the_thing(ctx):
    """The figure of "problems in pricing" (its errors) was kept as "pricing": the next one asked for the pricing got its errors only."""
    from supagent.light.agent import LightAgent

    a = LightAgent("admin")
    assert a._figure_words("which desk has the most problems in pricing?", {}) != a._figure_words("pricing by desk", {})


def test_how_alike_two_lines_move():
    from supagent.light.several import Column, follow

    def two(b):
        a = {f"{n:02}": float(n % 7) for n in range(24)}
        return follow(Column("CPU", None, False, a, None), Column("jobs", None, True, {k: b(v, int(k)) for k, v in a.items()}, None), sorted(a), False)
    assert two(lambda v, _n: 3 * v + 1).startswith("**Yes, they move together**") and two(lambda v, _n: 9 - v).startswith("**Yes, they move in opposite ways**")
    assert two(lambda _v, n: float(n % 2)).startswith("**No, nothing shows it**") and "too few" in two(lambda _v, _n: 5.0)


def test_a_metric_that_says_nothing_by_itself_gives_its_place_to_its_figure():
    from supagent.light import resources

    assert resources.formula_of("up")[0] == "down" and resources.formula_of("node_cpu_seconds_total")[0] == "cpu"
    assert resources.formula_of("node_memory_MemTotal_bytes") is None and resources.formula_of("orders_total") is None


def test_things_without_a_figure(data, monkeypatch):  # noqa: F811
    """"The worst zone", "compare NORTH and SOUTH": what fails there says it, as a part of all, and the answer says so."""
    from supagent.light import kpis

    answer, _t, a = said(monkeypatch, "which zone is the worst?")
    assert "part of all" in answer and "No figure was named" in answer and a.calls == 0 and a.target.plan.lowest is False, answer
    answer, _t, a = said(monkeypatch, "what is the best zone?")
    assert "has the lowest" in answer and a.target.plan.lowest is True, answer
    answer, _t, a = said(monkeypatch, "which zone got worse since yesterday?")
    assert a.target.plan.other is not None and len(a.target.measures) == 1, answer
    assert kpis.of_things({data.source}, a.now, "failed runs by zone", ["fail", "run", "zone"], {}) is None


def test_small_words_of_the_answers():
    from supagent.light import several

    assert several.asked_as("XY_SALES_ZONE", ["zones"]) == "zone" and several.asked_as("ZONE", ["zones"]) == ""
    m = [(1, ["APP"], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]]}), (1, ["APP"], {"agg": "count"})]
    assert several.implied("which 5 apps have the worst failure rate?", m, ["failed runs", "total runs"]) == [("failure rate", "100 * A / B")]
    assert several.implied("ratio of failed runs to runs", m, ["failed runs", "total runs"])[0][0] == "failed runs / total runs"
    assert several.implied("le taux d'echec par application", m, ["failed runs", "total runs"])[0][0] == "taux d'echec" and several.rate_said("Le taux d’échec par application") == "taux d'échec"


def test_a_state_of_another_source_is_not_a_limit_of_this_one():
    """"Cancelled jobs", where only the orders have CANCELLED and the jobs have KILLED: read as KILLED, that the answer shows."""
    from supagent.light.agent import LightAgent

    places = {"cancelled": [("field", 3, "STATUS", "orders", "CANCELLED")], "NORTH": [("field", 1, "ZONE", "runs", "NORTH")]}
    killed, every = (1, [], {"agg": "count", "only": [["STATUS_INFO", "=", ["KILLED"]]]}), (1, [], {"agg": "count", "only": []})
    assert LightAgent._states([killed], places) == {"cancelled"} and LightAgent._states([every], places) == set() and LightAgent._states([killed, every], places) == set()      # (nothing limits it: said)


def test_two_letters_in_the_other_order(ctx, monkeypatch):
    monkeypatch.setattr(finder.index(), "subjects", {"job", "run"}, raising=False)
    assert spelled.read("how many jbos faild yesterday?") == ("how many jobs failed yesterday?", {"jbos": "jobs", "faild": "failed"})
    assert spelled.read("how many urns yesterday?")[1] == {} and spelled.read("jbo 12")[1] == {}


def test_one_name_is_one_figure(data):  # noqa: F811
    """"Average duration" of the index and of a metric in one answer: 5.43 min beside 66 s under the same name. The first one is kept."""
    from supagent.light import asking, finder, several

    finder.index(fresh=True)                                   # (never the one of the test before)
    cards = asking.cards("average duration of the runs", ["duration", "run"], {data.source}, lambda _d: True, [])
    index = next(c for c in cards if c.kind == "index")
    field = next(f for f, k in index.fields.items() if k == "number")
    figures = [{"name": "average duration", "source": index.key, "calculate": "average", "field": field}, {"name": "Average durations", "source": index.key, "calculate": "average", "field": field}]
    got, _wrong = several._checked({"figures": figures, "by": ""}, "average duration of the runs", cards, {}, [], [])
    assert len(got[0]) == 1 and several._same_words("average duration", "Average durations") and not several._same_words("average duration", "p95 duration") and not several._same_words("jobs of pool 1", "jobs of pool 2")


@pytest.mark.parametrize("q, one", [("total cost of the runs by zone and which zone costs the most?", "total cost of the runs by zone?"), ("average time of the runs by app, and which one takes the longest?", "average time of the runs by app?"),
                                    ("durée des runs par app et laquelle dure le plus ?", "durée des runs par app?")])
def test_who_costs_the_most_is_the_total_and_its_split(ctx, q, one):
    from supagent.light import asking

    assert asking.with_all(q)[0] == one


def test_a_word_is_written_once_in_a_name():
    from supagent.light import several

    assert several.as_noun("Total pnl total", {"agg": "sum"}) == "Total pnl" and several.as_noun("jobs of pool 3 of 3", {}) .startswith("jobs of pool 3")


def test_how_many_incidents_is_a_number(data, monkeypatch):  # noqa: F811
    """Seen: "combien d'incidents hier ?" was answered by the state of production."""
    from tests.test_light_mode import Talk, _ask

    for q in ("how many incidents yesterday?", "combien d'incidents hier ?"):
        text, _t, a = _ask(monkeypatch, q, Talk(form(source="S1", calculate="count", name="incidents", only=[])))
        assert "panels need attention" not in text and "demandent votre attention" not in text, text
    text, _t, a = _ask(monkeypatch, "any incidents yesterday?", Talk())
    assert "need attention" in text and a.calls <= 1, text
