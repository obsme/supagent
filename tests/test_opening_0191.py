"""0.19.1: a question that names nothing is asked back in one line, with whole questions on what this platform has; "what should I look at?" is how production is."""
import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q", ["how many?", "top 5", "why?", "is that normal?", "which one?"])
def test_words_that_name_nothing_are_asked_back_with_questions_to_click(data, monkeypatch, q):  # noqa: F811
    from supagent.light import kpis

    monkeypatch.setattr(kpis, "subjects", lambda *_a: ["parcels", "runs", "other"])
    text, trace, a = _ask(monkeypatch, q, Talk())
    assert text.startswith(f"**\u201c{q.strip('?')}\u201d: of what?**") and a.state == "unclear" and a.calls == 0, text
    assert a.choices == ["How is production?", "Anything unusual in parcels?", "Anything unusual in runs?", "Which dashboards do you know?"] == trace[-1]["args"]["choices"], (a.choices, trace[-1])


def test_the_same_in_french(data, monkeypatch):  # noqa: F811
    from supagent.light import kpis

    monkeypatch.setattr(kpis, "subjects", lambda *_a: ["colis"])
    text, _t, a = _ask(monkeypatch, "c'est normal ?", Talk(), lang="fr") if "lang" in _ask.__code__.co_varnames else _ask(monkeypatch, "c'est normal ?", Talk())
    assert "de quoi ?" in text and "Quelque chose d'anormal dans colis ?" in a.choices, (text, a.choices)


def test_hello_has_the_questions_to_click_and_nothing_was_unclear(data, monkeypatch):  # noqa: F811
    text, trace, a = _ask(monkeypatch, "hello", Talk())
    assert text.startswith("I read your metrics, your indices and your dashboards") and a.state != "unclear" and trace[-1]["args"]["choices"][0] == "How is production?" and "daily production report" in text, (text, trace)


@pytest.mark.parametrize("q, kind", [("what should I look at?", "state"), ("what do I need to check?", "state"), ("que dois-je regarder ?", "state"), ("what do we have to watch today?", "state"), ("what broke?", "went_wrong"), ("what broke last night?", "went_wrong"), ("qu'est-ce qui a cass\u00e9 ?", "went_wrong"), ("is zorglub down?", ""), ("what broke in the returns?", ""),
                                     ("what should I look at in the returns?", ""), ("que dois-je regarder dans les colis ?", "")])
def test_what_to_look_at_is_how_production_is(data, q, kind):  # noqa: F811
    from supagent.light import kpis
    from supagent.light.agent import LightAgent

    assert kpis.asked(q, LightAgent._own_words(q), {}, []) == kind


def test_the_subjects_are_those_with_a_figure_of_what_goes_wrong(data, monkeypatch):  # noqa: F811
    from supagent.light import kpis
    from supagent.light.kpis import Kpi

    def k(i, name, kind="", sure=True):
        return Kpi(name, (i, (), {"agg": "count", "sure": sure}), "", kind, 1.0)

    monkeypatch.setattr(kpis, "book", lambda *_a: [k(1, "runs"), k(1, "runs: FAILED", "failed"), k(2, "teams"), k(3, "maybe", sure=False), k(3, "maybe: KO", "failed")])
    assert kpis.subjects({1}, None) == ["runs"]


@pytest.mark.parametrize("q, links", [("any problem with the runs of robot-3 last night?", False), ("the runs of robot-3", False), ("anything strange in the runs on robot-3?", False), ("what runs on robot-3?", True), ("which team runs robot-3?", True), ("who owns robot-3?", True)])
def test_the_runs_of_a_thing_are_records(q, links):
    from supagent.light import linked

    assert bool(linked.LINKS.search(linked._THE_RUNS.sub(" ", linked.norm(q)))) is links


def test_the_usual_period_is_said_in_the_language_of_the_question(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "les erreurs", Talk())
    assert "last 24" not in text and "heures" in text, text


@pytest.mark.parametrize("q, what", [("how many servers do we have?", "servers"), ("which applications are there?", "applications"), ("combien de serveurs avons-nous ?", "serveurs"), ("how many servers are there in amer?", "servers"), ("number of teams in total", "teams"),
                                     ("how many servers are down?", None), ("how many servers failed yesterday?", None), ("how many servers", None), ("which servers are full?", None), ("how many orders do we have today?", None)])
def test_how_many_things_there_are(q, what):
    from supagent.light import linked

    m = linked._COUNT.match(linked.norm(q))
    assert (m is not None and bool(m["all"] or "total" in q) and (m["what"] or m["which"]).strip() == what) if what else m is None or not m["all"], m and m.groupdict()


def test_the_number_of_things_is_the_one_of_the_map(data, monkeypatch):  # noqa: F811
    from types import SimpleNamespace as NS

    from supagent.light import entities as E
    from supagent.light import linked

    def kind(key, label, names, holders=2, total=0):
        return E.Kind(key, label, 0, holders=[NS(source=0, total=total)] * holders, values={n.lower(): n for n in names})
    kinds = {k.key: k for k in (kind("servers", "Servers", ["srv-amer-1", "srv-amer-2", "srv-emea-1", "camera-1"]), kind("customers", "Customers", ["GUI"], 1), kind("jobs", "Jobs", ["A", "B"]), kind("teams", "Teams", ["T1"]))}
    monkeypatch.setattr(E, "atlas", lambda: NS(kinds=kinds, also={}, hand=NS(links=[])))
    monkeypatch.setattr(E, "Viewer", lambda _u: NS(kind=lambda _k: True, values=lambda k: k.values, total=lambda k: len(k.values)))

    import flask

    monkeypatch.setattr(flask, "url_for", lambda _x: "/supagent/map")

    def said(q, french=False):
        return (linked.how_many(q, "admin", french, {"job"}) or ("", "", ""))[0].split("\n")[0]
    assert said("how many servers do we have?") == "**4 servers** are known here: camera-1, srv-amer-1, srv-amer-2, srv-emea-1."
    assert said("how many servers are there in amer?") == "**2 servers** have \u201camer\u201d in their name: srv-amer-1, srv-amer-2."
    assert said("combien de serveurs avons-nous ?", True) == "**4 serveurs** sont connus : camera-1, srv-amer-1, srv-amer-2, srv-emea-1."
    assert said("how many teams are there?") == "**1 team** is known here: T1."
    assert not any(said(q) for q in ("how many customers do we have?", "how many jobs are there?", "how many robots do we have?", "how many servers are there in asia?"))
    text, trace, a = _ask(monkeypatch, "how many servers do we have?", Talk())
    assert text.startswith("**4 servers** are known here") and a.calls == 0, text


def test_finished_late_where_nothing_says_a_delay(data, monkeypatch):  # noqa: F811
    """Seen: "did the batch finish late last night?": the late reports, and the failed jobs of another source."""
    text, _t, a = _ask(monkeypatch, "did the parcel runs finish late yesterday?", Talk())
    assert a.calls == 0 and "FAILED" in text and "parcel-runs" in text and "\u201clate\u201d" in text and a.partly, text


@pytest.mark.parametrize("q, value, unit, said", [
    ("did we make money yesterday?", 887311.0, "EUR", "**Yes.**"), ("did we make money yesterday?", -5.0, "EUR", "**No.**"), ("did NORTH_SEA lose money this week?", -5.0, "EUR", "**Yes.**"), ("did we lose money?", 12.0, "USD", "**No.**"),
    ("was the pnl negative yesterday?", -5.0, "EUR", "**Yes.**"), ("on a gagn\u00e9 de l'argent hier ?", 5.0, "EUR", "**Oui.**"), ("on a perdu de l'argent hier ?", 5.0, "EUR", "**Non.**"), ("how much money did we make?", 5.0, "EUR", ""), ("did we make money?", 5.0, "seconds", ""),
    ("which desk lost money?", 5.0, "EUR", "")])
def test_yes_or_no_to_did_we_make_money(q, value, unit, said):
    from supagent.light import say
    from supagent.light.reading import Line, Reading

    r = Reading("metric", "", "", "pnl", lines=[Line("pnl", value, None, None, "normal")])
    r.unit = unit
    assert say.is_normal(q, [r], said.startswith(("**Oui", "**Non")) or "gagn" in q).strip() == said


@pytest.mark.parametrize("q, unit, limit", [("which desks lost money yesterday?", "EUR", ("<", 0.0, "0")), ("did any desk lose money?", "EUR", ("<", 0.0, "0")), ("quels desks ont perdu de l'argent ?", "EUR", ("<", 0.0, "0")),
                                            ("which desks are negative?", "USD", ("<", 0.0, "0")), ("which desks lost more than 5000?", "EUR", None), ("which desks lost money?", "seconds", None), ("which desk lost the file?", "EUR", None), ("did we lose money?", "EUR", None)])
def test_who_lost_money_is_below_zero(q, unit, limit):
    from supagent.light import asking

    assert asking.meant_limit(q, unit) == limit


def test_a_word_that_is_a_value_of_the_source_is_not_said_missing(data, monkeypatch):  # noqa: F811
    """Seen: "how much did we sell?", limited to DIRECTION = SELL, and "sell: no field says it" beside."""
    text, _t, _a = _ask(monkeypatch, "how long did the jam runs take yesterday?", Talk(form(source="S1", field="DURATION_S", calculate="average", name="jam duration"), form(source="S1", field="DURATION_S", calculate="average", name="jam duration")))
    assert "ERROR_CATEGORY = JAM" in text and "says it" not in text and "Not limited" not in text, text


def test_the_name_that_is_asked_is_in_the_sentence(data, monkeypatch):  # noqa: F811
    """Seen: "what is the pnl of X yesterday?": "Total pnl: 212,610 EUR", and only the source under it said whose."""
    text, _t, _a = _ask(monkeypatch, "how long did the runs of the NORTH zone take yesterday?", Talk(form(source="S1", field="DURATION_S", calculate="average", name="run duration", only=["ZONE=NORTH"])))
    assert "NORTH" in text.split("\n")[0] and text.split("Source")[0].count("NORTH") == 1, text
    text, _t, _a = _ask(monkeypatch, "failed runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    assert "NORTH" not in text and text.split("Source")[0].count("FAILED") <= 1, text
