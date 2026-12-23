"""The period a question names (light/window.py): what is read for each way of saying it, in English and in French."""
from __future__ import annotations

import datetime as dt

import pytest

NOW = dt.datetime(2026, 9, 23, 15, 30, 20)                                 # a Wednesday


@pytest.fixture()
def W(app):
    from supagent.light import window

    return window


def at(day, hour=0, minute=0):
    return dt.datetime(2026, 9, day, hour, minute)


@pytest.mark.parametrize("q, start, end, label", [
    ("cpu of the last 3 hours", at(23, 12, 30), at(23, 15, 30), "last 3 hours"),
    ("errors over the last two days", at(21, 15, 30), at(23, 15, 30), "last 2 days"),
    ("the past 30 min", at(23, 15), at(23, 15, 30), "last 30 minutes"),
    ("errors for the last hour", at(23, 14, 30), at(23, 15, 30), "last hour"),
    ("the last day", at(22, 15, 30), at(23, 15, 30), "last day"),
    ("the last minute", at(23, 15, 25), at(23, 15, 30), "last minute"),
    ("between 8 am and 10 am", at(23, 8), at(23, 10), "23/09 08:00 to 10:00"),
    ("between 8:00 and 23:00", at(23, 8), at(23, 15, 30), "23/09 08:00 to 15:30"),
    ("errors between 22:00 and 2:00 yesterday", at(22, 22), at(23, 2), "22/09 22:00 to 23/09 02:00"),
    ("since 8:15", at(23, 8, 15), at(23, 15, 30), "since 08:15"),
    ("since 4pm", at(22, 16), at(23, 15, 30), "since 16:00"),
    ("since 12am", at(23), at(23, 15, 30), "since 00:00"),
    ("how was it this morning?", at(23, 5), at(23, 12), "this morning"),
    ("the errors of this afternoon", at(23, 12), at(23, 15, 30), "this afternoon"),
    ("what happened last night?", at(22, 22), at(23, 7), "last night"),
    ("how is it today?", at(23), at(23, 15, 30), "today"),
    ("yesterday evening", at(22, 18), at(23), "yesterday evening"),
    ("yesterday morning on srv-3", at(22, 5), at(22, 12), "yesterday morning"),
    ("yesterday night", at(22, 22), at(23, 7), "last night"),
    ("Monday afternoon", at(21, 12), at(21, 18), "Monday 21 September afternoon"),
    ("how was production on Monday?", at(21), at(22), "Monday 21 September"),
    ("errors last Wednesday", at(16), at(17), "Wednesday 16 September"),
    ("since Monday", at(21), at(23, 15, 30), "since Monday 21 September"),
    ("since yesterday", at(22), at(23, 15, 30), "since yesterday"),
    ("since yesterday morning", at(22, 5), at(23, 15, 30), "since yesterday morning"),
    ("errors of 21/09/2026", at(21), at(22), "Monday 21 September"),
    ("errors on 21/9 evening", at(21, 18), at(22), "Monday 21 September evening"),
    ("on 20 September in the night", at(20, 22), at(21, 7), "Sunday 20 September night"),
    ("orders of yesterday", at(22), at(23), "yesterday")])
def test_the_period_in_english(W, q, start, end, label):
    w = W.read(q, NOW)
    assert (w.start, w.end, w.label) == (start, end, label)


@pytest.mark.parametrize("q, start, end, label", [
    ("les erreurs des 3 dernières heures", at(23, 12, 30), at(23, 15, 30), "3 dernières heures"),
    ("les 7 derniers jours", at(16, 15, 30), at(23, 15, 30), "7 derniers jours"),
    ("depuis une heure", at(23, 14, 30), at(23, 15, 30), "dernière heure"),
    ("la dernière journée", at(22, 15, 30), at(23, 15, 30), "dernières 24 heures"),
    ("entre 8h et 10h30", at(23, 8), at(23, 10, 30), "23/09 08:00 à 10:30"),
    ("depuis 8h", at(23, 8), at(23, 15, 30), "depuis 08:00"),
    ("ce matin", at(23, 5), at(23, 12), "ce matin"),
    ("cet après-midi", at(23, 12), at(23, 15, 30), "cet après-midi"),
    ("cette nuit", at(22, 22), at(23, 7), "cette nuit"),
    ("aujourd’hui", at(23), at(23, 15, 30), "aujourd'hui"),
    ("etat de la production hier soir", at(22, 18), at(23), "hier soir"),
    ("hier après-midi", at(22, 12), at(22, 18), "hier après-midi"),
    ("les erreurs d'hier", at(22), at(23), "hier"),
    ("les erreurs d'avant-hier", at(21), at(22), "lundi 21 septembre"),
    ("les erreurs d'aujourd'hui", at(23), at(23, 15, 30), "aujourd'hui"),
    ("la nuit d'hier", at(22, 22), at(23, 7), "la nuit dernière"),
    ("lundi matin", at(21, 5), at(21, 12), "lundi 21 septembre matin"),
    ("depuis hier", at(22), at(23, 15, 30), "depuis hier"),
    ("depuis lundi", at(21), at(23, 15, 30), "depuis lundi 21 septembre"),
    ("le soir du 21/09", at(21, 18), at(22), "lundi 21 septembre soir"),
    ("hier", at(22), at(23), "hier")])
def test_the_period_in_french(W, q, start, end, label):
    w = W.read(q, NOW, french=True)
    assert (w.start, w.end, w.label) == (start, end, label)


def test_no_period_and_one_that_has_not_begun(W):
    assert W.read("load of the servers", NOW) is None and W.read("", NOW) is None and W.read("between 8 and 10 servers are down", NOW) is None
    assert W.read("between 17:00 and 18:00", NOW) is None and W.read("since 27:00", NOW) is None
    assert W.read("this morning", at(23, 0, 30)).label == "today"          # (half an hour of it)
    assert W.read("depuis 24h", NOW, french=True).label == "24 dernières heures" and W.read("depuis 3h", NOW, french=True).label == "3 dernières heures"
    w = W.read("today", at(23, 0, 10))
    assert (w.start, w.label) == (at(22, 23, 10), "last hour")
    w = W.default(NOW)
    assert w.minutes == 1440 and not w.named


def test_tonight_is_the_night_before_until_the_evening(W):
    assert W.read("anything wrong tonight?", at(23, 9)).label == "last night"
    w = W.read("anything wrong tonight?", at(23, 21))
    assert (w.start, w.end, w.label) == (at(23, 18), at(23, 21), "this evening")
    w = W.read("this afternoon", at(23, 21))
    assert (w.start, w.end) == (at(23, 12), at(23, 18))
    assert W.read("ce soir", at(23, 21), french=True).label == "ce soir"


def test_the_usual_windows(W):
    day = W.Window(at(22), at(23), "yesterday")
    assert day.before(1).start == at(15) and day.before(4).end == dt.datetime(2026, 8, 26)
    long = W.Window(at(3), at(23), "20 days")
    assert (long.start - long.before(1).start).days == 21
    assert [w.start.day for w in day.days_before(3)] == [21, 18, 17] and long.days_before() == []      # working days with working days
    sunday = W.Window(at(20), at(21), "")
    assert [w.start.day for w in sunday.days_before()] == [19, 13, 12, 6]
    late = day.ending(at(22, 20))
    assert (late.start, late.end) == (at(21, 20), at(22, 20)) and day.ending(at(24)) is day


@pytest.mark.parametrize("q", ["how is the evening batch?", "the Sunday batch", "a report every Monday", "le 31/02", "pool 1/2"])
def test_a_name_is_no_period(W, q):
    assert W.read(q, NOW) is None


def test_a_date_later_in_the_year_is_last_years(W):
    assert W.read("errors on 24/12", NOW).start == dt.datetime(2025, 12, 24)


@pytest.mark.parametrize("q, start, end, label", [                                        # asked on Wednesday 23 September at 15:30
    ("what happened at 2pm?", at(23, 13, 30), at(23, 14, 30), "around 14:00"), ("why did it peak at 04:15?", at(23, 3, 45), at(23, 4, 45), "around 04:15"),
    ("errors around 15:20", at(23, 14, 50), at(23, 15, 30), "around 15:20"), ("cpu at 23:00", at(22, 22, 30), at(22, 23, 30), "yesterday around 23:00"),
    ("yesterday at 9am", at(22, 8, 30), at(22, 9, 30), "yesterday around 09:00"), ("on Monday at 10:00", at(21, 9, 30), at(21, 10, 30), "21/09 around 10:00"),
    ("2 hours ago", at(23, 13), at(23, 14), "around 13:30"), ("3 days ago", at(20), at(21), "Sunday 20 September"), ("a day ago", at(22), at(23), "yesterday"),
    ("since midnight", at(23), at(23, 15, 30), "since midnight"), ("since this morning", at(23, 5), at(23, 15, 30), "since this morning"),
    ("since last night", at(22, 22), at(23, 15, 30), "since last night"), ("since Monday 14:00", at(21, 14), at(23, 15, 30), "since 21/09 14:00"),
    ("this weekend", at(19), at(21), "19/09 to 20/09"), ("over the weekend", at(19), at(21), "19/09 to 20/09"), ("since yesterday 6pm", at(22, 18), at(23, 15, 30), "since 22/09 18:00")])
def test_a_moment_and_the_words_of_every_day(W, q, start, end, label):
    w = W.read(q, NOW)
    assert (w.start, w.end, w.label) == (start, end, label)


@pytest.mark.parametrize("q, start, end, label", [
    ("que s'est-il passé à 14h ?", at(23, 13, 30), at(23, 14, 30), "vers 14:00"), ("vers 9h30", at(23, 9), at(23, 10), "vers 09:30"), ("ce matin vers 9h", at(23, 8, 30), at(23, 9, 30), "vers 09:00"),
    ("hier à 14h", at(22, 13, 30), at(22, 14, 30), "hier vers 14:00"), ("il y a 2 heures", at(23, 13), at(23, 14), "vers 13:30"), ("il y a deux jours", at(21), at(22), "lundi 21 septembre"),
    ("depuis minuit", at(23), at(23, 15, 30), "depuis minuit"), ("depuis ce matin", at(23, 5), at(23, 15, 30), "depuis ce matin"), ("depuis lundi 14h", at(21, 14), at(23, 15, 30), "depuis 21/09 14:00"),
    ("depuis cette nuit", at(22, 22), at(23, 15, 30), "depuis cette nuit"), ("ce week-end", at(19), at(21), "19/09 au 20/09"), ("depuis hier 18h", at(22, 18), at(23, 15, 30), "depuis 22/09 18:00")])
def test_a_moment_in_french(W, q, start, end, label):
    w = W.read(q, NOW, True)
    assert (w.start, w.end, w.label) == (start, end, label)


@pytest.mark.parametrize("q", ["look at 5 servers", "the weekend batch", "about 10 errors", "add a 2 percent margin", "at 25:00", "queue at 90%"])
def test_a_number_is_no_moment(W, q):
    assert W.read(q, NOW) is None


def test_the_weekend_going_on(W):
    w = W.read("this weekend", at(20, 11))
    assert (w.start, w.end) == (at(19), at(20, 11))
