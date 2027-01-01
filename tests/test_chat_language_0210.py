"""How people type in a chat: greetings, short words, two periods without their articles, French words for English data."""
from __future__ import annotations

import datetime as dt

import pytest

pytestmark = pytest.mark.usefixtures("app")
NOW = dt.datetime(2026, 9, 24, 23, 30)                       # a Thursday


@pytest.fixture()
def index(ctx, monkeypatch):
    from supagent.light import finder

    ix = finder.Index()
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    return ix


@pytest.mark.parametrize("q, whole", [
    ("coucou, livraisons SHOP cette semaine, ça donne quoi ?", "livraisons SHOP cette semaine ?"), ("hi team, failed jobs today please", "failed jobs today"), ("cpu de srv-3 stp ?", "cpu de srv-3 ?"),
    ("top 3 des serveurs par CPU là, tout de suite ?", "top 3 des serveurs par CPU maintenant ?"), ("nb de runs hier", "nombre de runs hier"), ("nb of runs for the shop", "number of runs for the shop"),
    ("shop xfers pct failed", "shop transfers percentage failed"), ("cpu of srv-3", "cpu of srv-3"), ("NB runs", "NB runs"), ("les jobs de SHOP sont là ?", "les jobs de SHOP sont maintenant ?"), ("merci", "merci")])
def test_a_question_without_the_chat_around_it(index, q, whole):
    from supagent.light import written

    assert written.typed_in_a_chat(q) == whole


def test_a_short_word_that_the_data_have_stays(index):
    from supagent.light import written

    index.in_name = {"xfer": [1]}
    assert written.typed_in_a_chat("xfers of SHOP") == "xfers of SHOP"


@pytest.mark.parametrize("q, first, second", [
    ("cpu moyen srv-3 nuit dernière vs nuit d'avant ?", (23, 22, 24, 7), (22, 22, 23, 7)), ("load last night vs the night before", (23, 22, 24, 7), (22, 22, 23, 7)),
    ("la nuit dernière contre la précédente", (23, 22, 24, 7), (22, 22, 23, 7)), ("livraisons SHOP cette semaine vs semaine dernière", (21, 0, 24, 23), (14, 0, 17, 23)),
    ("cette semaine contre la semaine d'avant", (21, 0, 24, 23), (14, 0, 17, 23)), ("this week vs the week before", (21, 0, 24, 23), (14, 0, 17, 23)), ("yesterday vs the day before", (23, 0, 24, 0), (22, 0, 23, 0)),
    ("shop transfers this week vs last week delivered", (21, 0, 24, 23), (14, 0, 17, 23))])
def test_two_periods(ctx, q, first, second):
    from supagent.light import say, several

    two = several.dates(q, NOW, say.is_french(q))
    assert [(w.start.day, w.start.hour, w.end.day, w.end.hour) for w in (two.window, two.other)] == [first, second]


@pytest.mark.parametrize("q, rest", [("shop transfers this week vs last week delivered", "shop transfers this week delivered"), ("jobs hier par rapport à la veille", "jobs hier"), ("cpu today vs yesterday by server", "cpu today by server"),
                                     ("jobs today vs yesterday ?", "jobs today")])
def test_what_is_said_around_the_periods_is_kept(ctx, q, rest):
    from supagent.light import say, several

    assert several.dates(q, NOW, say.is_french(q)).rest.strip(" ?") == rest


@pytest.mark.parametrize("q, day, hour", [("cpu nuit dernière", 23, 22), ("jobs semaine dernière", 14, 0), ("ventes mois dernier", 1, 0), ("la semaine dernière", 14, 0)])
def test_a_period_without_its_article(ctx, q, day, hour):
    from supagent.light import window as W

    got = W.read(q, NOW, True)
    assert (got.start.day, got.start.hour) == (day, hour)


def test_a_figure_named_in_the_other_language_is_an_answer(ctx):
    from types import SimpleNamespace as NS

    from supagent.light import finder, several

    plan = NS(lowest=False, formulas=[], top=0, by="")
    measures = [((1, [], {"agg": "avg", "only": []}), NS(kind="index"))]
    assert several.unanswered("duree moyenne", [finder.stem("duree")], measures, plan, {finder.stem("duration")}, "avg") is False
    assert several.unanswered("montant moyen", [finder.stem("montant")], measures, plan, {finder.stem("duration")}, "avg") is True


@pytest.mark.parametrize("name, well", [("failed runs", True), ("transferts en retard", True), ("failed runs srv-", False), ("app plus runs failed", False), ("runs KILLED + MEMORY", False), ("en FAILED catégorie", False), ("FAILED TIMEOUT", True),
                                        ("statut killé catégorie", False), ("jobs de calcul", True), ("", False), ("late deliveries", True), ("a b c d e f", False)])
def test_what_reads_well(name, well):
    from supagent.light import nexts

    assert nexts._reads_well(name) is well


@pytest.mark.parametrize("q, called, thing, french, noun", [
    ("failed runs on srv-3 in the last 7 days", "Failed runs", "srv-3", False, "failed runs"), ("SHOP_LOAD en FAILED catégorie TIMEOUT aujourd'hui : combien ?", "FAILED TIMEOUT (runs) (SHOP_LOAD)", "SHOP_LOAD", True, "enregistrements FAILED TIMEOUT"),
    ("eastport transfers status failed", "EASTPORT FAILED records", "EASTPORT", False, "FAILED records")])
def test_the_noun_of_a_next_question(index, q, called, thing, french, noun):
    from types import SimpleNamespace as NS

    from supagent.light import nexts

    assert nexts._noun(NS(question=q, french=french, readings=[]), {"called": called}, thing) == noun


def test_so_many_in_both_languages():
    from supagent.light import nexts

    assert (nexts._many("incidents", True), nexts._many("runs", True), nexts._many("runs", False)) == ("autant d'incidents", "autant de runs", "so many runs")


def test_the_period_of_a_next_question(ctx):
    from types import SimpleNamespace as NS

    from supagent.light import nexts
    from supagent.light import window as W

    for q, french, said in (("runs in the last 7 days", False, " in the last 7 days"), ("runs des 7 derniers jours", True, " ces 7 derniers jours"), ("runs yesterday", False, " yesterday"), ("runs hier", True, " hier")):
        assert nexts._when(NS(window=W.read(q, NOW, french), now=NOW, french=french)) == said


@pytest.mark.parametrize("q, said", [("failed jobs last week during working hours", "during working hours"), ("jobs en erreur pendant les heures ouvrées", "pendant les heures ouvrées"), ("failed jobs outside business hours this month", "outside business hours"),
                                     ("failed jobs yesterday", None), ("hours of downtime this week", None), ("jobs échoués chaque nuit cette semaine", "chaque nuit")])
def test_some_hours_of_each_day(q, said):
    from supagent.light import window as W

    m = W.SOME_HOURS.search(q)
    assert (m.group(0).strip() if m else None) == said


@pytest.mark.parametrize("text, unit, name, value", [("1 Go", "", "SIZE_BYTES", 1024.0 ** 3), ("1 GB", "", "SIZE_BYTES", 1024.0 ** 3), ("10 min", "", "DURATION_SEC", 600), ("2 GB", "", "FILE_MB", 2048), ("10 min", "", "RUN_MS", 600000),
                                                     ("5", "", "SIZE", 5), ("1 Go", "bytes", "SIZE", 1024.0 ** 3)])
def test_an_amount_in_the_unit_that_the_name_says(ctx, text, unit, name, value):
    from supagent.light import asking

    assert asking.amount(text, unit, name) == value


def test_an_amount_in_a_unit_that_nobody_said(ctx):
    from supagent.light import asking

    for text in ("1 Go", "500 Mo", "1 GB", "10 min"):
        with pytest.raises(asking.NoUnit):
            asking.amount(text, "", "SIZE")


@pytest.mark.parametrize("q, limit", [("runs that took over 1h", "over 1h"), ("jobs running over 30 minutes", "over 30 minutes"), ("failed jobs over 24 hours", "")])
def test_over_an_hour(ctx, q, limit):
    from supagent.light import asking

    assert asking.limits_said(q) == limit


@pytest.mark.parametrize("q, whole", [("jobs > 10min", "jobs more than 10min"), ("cpu>80%", "cpu more than 80%"), ("fichiers de plus > 2 Go", "fichiers de plus plus de 2 Go"), ("DURATION_SEC > 600", "DURATION_SEC > 600")])
def test_signs(index, q, whole):
    from supagent.light import written

    assert written.typed_in_a_chat(q) == whole
