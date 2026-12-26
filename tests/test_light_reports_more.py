"""The daily reports (light/reports.py), their other paths: the words of each answer in both languages, the most a user may
have, the e-mail, the pause, a report or a talk deleted, no scheduler."""
from __future__ import annotations

import datetime as dt

import pytest

from test_light_mode import Talk, _ask, _readings, _set, light, no_reports  # noqa: F401


@pytest.fixture()
def R(no_reports):  # noqa: F811
    from supagent.light import reports

    return reports


def one():
    from superset.extensions import db

    from supagent.models import Report

    db.session.expire_all()
    return db.session.query(Report).one()


@pytest.mark.parametrize("text, at", [("at 12am", (0, 0)), ("at 25", None), ("a noon", (12, 0)), ("a midi", (12, 0)), ("at 8:07", (8, 5)), ("at 7 pm", (19, 0))])
def test_other_times(R, text, at):
    assert R.time_of(text) == at


def test_nothing_to_list_or_stop(R, monkeypatch):
    assert "You have no report" in _ask(monkeypatch, "which reports do I have?")[0] and "aucun rapport" in _ask(monkeypatch, "quels rapports ai-je ?")[0]
    assert "no active report" in _ask(monkeypatch, "stop the daily report")[0]
    assert "once a day at most" in _ask(monkeypatch, "send me the production status every hour")[0]
    assert "une fois par jour" in _ask(monkeypatch, "un rapport chaque heure")[0]


def test_two_reports_are_told_apart_and_stopped_by_name(R, monkeypatch):
    from superset.extensions import db

    from supagent.models import Report

    _ask(monkeypatch, "send me the production report every day at 8:00")
    answer, _t, _g = _ask(monkeypatch, "Envoie-moi un rapport sur Warehouse robots chaque lundi à 9h")
    assert "C'est noté" in answer and "chaque lundi à 09:00" in answer and "Il lit : Warehouse robots" in answer
    answer, _t, _g = _ask(monkeypatch, "which reports do I have?")
    assert "every day at 08:00" in answer and "every Monday at 09:00" in answer
    answer, _t, _g = _ask(monkeypatch, "stop my report")
    assert "Which one?" in answer and db.session.query(Report).filter(Report.enabled.is_(True)).count() == 2
    answer, _t, _g = _ask(monkeypatch, "stop the report on Warehouse robots")
    assert answer.startswith("Paused: ") and "Warehouse robots" in answer
    assert "(paused)" in _ask(monkeypatch, "which reports do I have?")[0] and "(en pause)" in _ask(monkeypatch, "quels rapports ai-je ?")[0]
    assert "En pause" in _ask(monkeypatch, "arrête le rapport quotidien")[0]
    assert "aucun rapport actif" in _ask(monkeypatch, "arrête le rapport quotidien")[0]


def test_the_most_a_user_may_have(R, monkeypatch):
    _set(reports__max_per_user=1)
    try:
        _ask(monkeypatch, "send me the production report every day at 8:00")
        assert "You already have 1 report" in _ask(monkeypatch, "send me a report on Warehouse robots every day at 9:00")[0]
        assert "Vous avez déjà 1 rapport" in _ask(monkeypatch, "envoie-moi un rapport sur Warehouse robots chaque jour à 9h")[0]
    finally:
        _set(reports__max_per_user=None)
    with pytest.raises(ValueError, match="time"):
        R.create(1, 24, 0, [], [], False, None)
    with pytest.raises(ValueError, match="unknown user"):
        R._user_id("nobody-here")


def test_no_production_dashboard_and_no_scheduler(R, monkeypatch):
    from supagent.light import agent as A

    monkeypatch.setattr(R, "running", lambda: False)
    assert "Warning: no scheduler runs" in _ask(monkeypatch, "send me the production report every day at 8:00")[0]
    assert "aucun planificateur ne tourne" in _ask(monkeypatch, "rapport de production tous les jours à 7h30")[0]
    monkeypatch.setattr(A.LightAgent, "_status_boards", lambda self: [])
    answer, _t, _g = _ask(monkeypatch, "send me the production report every day at 8:00")
    assert "Done" not in answer and "dashboard" in answer


def test_by_email(R, monkeypatch):
    """The address of the account, checked as every other; the report sent with whole links; a refusal written on the report."""
    from superset.extensions import db

    from supagent import files
    from supagent.light import agent as A
    from supagent.models import Message

    sent = []
    monkeypatch.setattr(files, "check_recipients", lambda to: None)

    def send(to, subject, body):
        sent.append((to, subject, body))
        if len(sent) > 1:
            raise OSError("smtp refused")

    monkeypatch.setattr(files, "send_email", send)
    monkeypatch.setattr(A, "read_cards", lambda u, cards, shared, seconds, usual=True, done=None, **_kw: _readings(cards))
    monkeypatch.setattr("supagent.llm.LLM", lambda *a, **k: Talk("Errors of CARDPAY peaked at 31.4% at 04:15."))
    answer, _t, _g = _ask(monkeypatch, "email me the production report every day at 8:00")
    r = one()
    rid, address = r.id, r.email
    assert address and f"also by e-mail to {address}" in answer
    R.run(rid)
    assert sent[0][0] == [address] and "Daily report" in sent[0][1] and one().last_error is None
    R.run(rid)
    assert one().last_error == "not sent by e-mail: smtp refused" and one().last_status == "done"
    R.after(10 ** 6, 1)                                                    # (deleted meanwhile)
    mid = db.session.query(Message.id).order_by(Message.id.desc()).first()[0]
    m = db.session.get(Message, mid)
    m.status, m.content = "error", "the database is locked"
    db.session.commit()
    R.after(rid, mid)
    assert one().last_status == "error" and "locked" in one().last_error

    def refused(to):
        raise ValueError("domain not allowed")

    monkeypatch.setattr(files, "check_recipients", refused)
    assert "No e-mail: your account has no address" in _ask(monkeypatch, "email me a report on Warehouse robots every day at 9:00")[0]
    _set(agent__disabled_tools=["send_email"])
    try:
        assert "Pas d'e-mail" in _ask(monkeypatch, "envoie-moi par mail un rapport sur Warehouse robots chaque jour à 9h")[0]
    finally:
        _set(agent__disabled_tools=None)


def test_links_of_an_email_are_whole(R, app, monkeypatch):
    monkeypatch.setitem(app.config, "WEBDRIVER_BASEURL_USER_FRIENDLY", "https://bi.example.com/")
    assert R._absolute("see [Shop](/superset/dashboard/1/) and [G](https://g.example.com/d/1)") == \
        "see [Shop](https://bi.example.com/superset/dashboard/1/) and [G](https://g.example.com/d/1)"
    monkeypatch.setitem(app.config, "WEBDRIVER_BASEURL_USER_FRIENDLY", None)
    monkeypatch.setitem(app.config, "WEBDRIVER_BASEURL", None)
    assert R._absolute("[a](/b)") == "[a](/b)"


def test_a_deleted_report_a_switch_and_a_broken_mark(R, monkeypatch):
    from superset.extensions import db

    from supagent.models import Meta

    assert R.run(10 ** 6) is None and R.answer(object(), 10 ** 6, [])[0] == "This report was deleted."
    _set(reports__enabled=False)
    try:
        assert R.tick(dt.datetime(2026, 12, 21, 8, 1)) == []
    finally:
        _set(reports__enabled=None)
    assert R.running()
    db.session.query(Meta).filter(Meta.key == R.TICK).update({"value": '"soon"'})
    db.session.commit()
    assert R.running() is False


@pytest.mark.parametrize("q, title", [
    ("send me a report on the robots every day at 9", "Warehouse robots"), ("envoie-moi un rapport sur le shop chaque lundi à 9h", "Shop overview"),
    ("report on delivery", "Delivery delays"), ("daily report for the warehouse at 7:30 by email", "Warehouse robots")])
def test_a_dashboard_named_by_a_word_of_its_title(R, q, title):
    from supagent.knowledge.words import norm
    from supagent.light.agent import LightAgent

    from supagent.security import acting_as

    with acting_as("admin"):
        boards, unknown = R._named(norm(q), LightAgent("admin"))
    assert [b["title"] for b in boards] == [title] and not unknown


@pytest.mark.parametrize("q", [
    "send me the production report every day at 8:00", "report for yesterday", "a report of the production status every weekday at 7:30", "rapport de production tous les jours à 7h30",
    "daily report at 8 by email please", "report for last week", "report on monday at 8", "bilan de la semaine", "rapport du matin", "report on everything every morning"])
def test_no_dashboard_is_named(R, q):
    from supagent.knowledge.words import norm
    from supagent.light.agent import LightAgent
    from supagent.security import acting_as

    with acting_as("admin"):
        assert R._named(norm(q), LightAgent("admin")) == ([], "")


def test_a_report_on_what_no_dashboard_is_called_is_not_made(R, monkeypatch):
    from superset.extensions import db

    from supagent.models import Report

    answer, _t, _g = _ask(monkeypatch, "send me a report on the billing every day at 9:00")
    assert 'No dashboard is called "billing"' in answer and "Shop overview" in answer and not db.session.query(Report).count()
    assert "Aucun tableau de bord ne s'appelle « facturation »" in _ask(monkeypatch, "rapport sur la facturation")[0]
