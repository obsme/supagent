"""(0.19.0) More than a number: since when, the last time, how often, who is missing, why, when it is full, what is there; and the figures that
the learned sources give by themselves ("errors", "what changed?"). The SQL runs on DuckDB, as in test_asking_0150."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from tests.test_asking_0150 import DAY, Prom, data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401

FAILED = {"source": "S1", "calculate": "count", "only": ["STATUS=FAILED"]}


def quiet():
    return Talk(RuntimeError("never asked"))


def said(monkeypatch, q, *turns, **kw):
    return _ask(monkeypatch, q, Talk(*turns) if turns else quiet(), **kw)


# --------------------------------------------------------------------------- what the words ask
@pytest.mark.parametrize("q, asks", [
    ("since when do the runs fail?", "since_when"), ("depuis quand les jobs echouent ?", "since_when"), ("when did the errors start?", "since_when"), ("how long has the pool been full?", "since_when"),
    ("when was the last failed run?", "last_time"), ("de quand date la derniere erreur ?", "last_time"), ("when will the disk be full?", "forecast"), ("quand le disque sera plein ?", "forecast"),
    ("which jobs did not run today?", "stopped"), ("which reports are missing?", "stopped"), ("why did the jobs fail?", "why"), ("pourquoi autant d'erreurs ?", "why"),
    ("which metrics do you have for the disks?", "what_exists"), ("que sais-tu du risque ?", "what_exists"), ("jobs that failed more than 3 times", "repeated"), ("jobs plantes plusieurs fois", "repeated"),
    ("failed jobs in the last 3 hours", ""), ("average duration by reason", ""), ("orders last week", ""), ("cpu usage by server", "")])
def test_the_words_say_what_kind_of_answer(q, asks):
    from supagent.light import form as F

    assert F.asks_said(q) == asks


@pytest.mark.parametrize("q, times", [("failed more than 3 times", 4), ("at least three times", 3), ("twice or more", 2), ("4 failures or more", 4), ("more than once", 2), ("plus de 2 fois", 3), ("several times", 2),
                                      ("three robots", 0), ("times of the runs", 0)])
def test_the_number_of_times(q, times):
    from supagent.light import form as F

    assert F.times_said(q) == times


# --------------------------------------------------------------------------- since when, the last time
def test_since_when(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "since when do the parcel runs fail?", form("since_when", name="failed runs", **FAILED))
    assert "**Since the oldest record that is kept" in text and "15/08/2026" in text and "may have begun before" in text and "| Thu 24/09/2026 (until 23:32) |" in text, text
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" < TIMESTAMP '{NOW.date() - 5 * DAY}'")
    text, _t, agent = said(monkeypatch, "since when do the parcel runs fail?", form("since_when", name="failed runs", **FAILED))
    assert "**Since Sat 19/09/2026" in text and "unbroken run of 6 days" in text and "None on the day before" in text and agent.calls == 0, text      # (asked before in the same words)
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" >= TIMESTAMP '{NOW.date() - 2 * DAY}'")
    text, _t, _a = said(monkeypatch, "depuis quand les runs parcel sont en echec ?", form("since_when", name="runs en \u00e9chec", **FAILED))
    assert "**Plus en ce moment**" in text and "lun 21/09/2026" in text.replace("lun.", "lun"), text
    data.con.execute("DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED'")
    text, _t, _a = said(monkeypatch, "since when do the parcel runs fail?", form("since_when", name="failed runs", **FAILED))
    assert text.startswith("**None**: no failed parcel runs in what is kept, since"), text


def test_the_day_the_level_changed():
    from supagent.light import ops

    assert ops.jump([10, 11, 9, 10, 30, 31, 29, 30]) == 4
    assert ops.jump([10, 11, 9, 10, 11, 10]) is None and ops.jump([10, 20]) is None and ops.jump([10, 30, 10, 30, 10, 30]) is None


def test_the_last_time(data, monkeypatch):  # noqa: F811
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" >= TIMESTAMP '{NOW.date() - DAY}'")
    text, _t, _a = said(monkeypatch, "when was the last failed parcel run?", form("last_time", name="failed runs", **FAILED))
    assert "**The last time: Tue 22/09/2026 23:32** (48 hours ago)" in text or "**The last time: Tue 22/09/2026 23:32** (2 days ago)" in text, text
    text, _t, _a = said(monkeypatch, "when was the last failed parcel run of each robot?", form("last_time", by="ROBOT", name="failed runs", **FAILED))
    assert "**3 have the same last date, Tue 22/09/2026 23:32**" in text and all(f"| robot-{n} |" in text for n in (1, 2, 3)), text      # (0.19.1: every one of them)


# --------------------------------------------------------------------------- several times, missing
def test_who_failed_several_times_and_who_did_not_run(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "robots that failed more than 60 times yesterday", form("repeated", by="ROBOT", name="failed runs", **FAILED))
    assert "**1** of 3 robots" in text and "have **more than 60**" in text and "| robot-3 |" in text and "robot-1" not in text and agent.calls == 1, text
    text, _t, _a = said(monkeypatch, "robots that failed more than 9000 times yesterday", form("repeated", by="ROBOT", name="failed runs", **FAILED))
    assert "**None**: no robot has more than 9,000 failed runs" in text, text
    text, _t, _a = said(monkeypatch, "robots qui ont \u00e9chou\u00e9 au moins 60 fois hier", form("repeated", by="ROBOT", name="failed runs", **FAILED))
    assert "en ont **au moins 60**" in text, text
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"ROBOT\" = 'robot-2' AND \"STARTED_AT\" >= TIMESTAMP '{NOW.date()}'")
    text, _t, _a = said(monkeypatch, "which robots did not run today?", form("stopped", by="ROBOT", name="runs", source="S1", calculate="count"))
    assert "**1** robot with no runs, today" in text and "**robot-2**" in text and "robot-1" not in text, text
    text, _t, _a = said(monkeypatch, "which robots did not run yesterday?", form("stopped", by="ROBOT", name="runs", source="S1", calculate="count"))
    assert "**None is missing**: the 3 names (robot)" in text, text


def test_what_cannot_be_said_is_said(data, monkeypatch):  # noqa: F811
    """No field names the things: the total, and why it is not more."""
    text, _t, _a = said(monkeypatch, "parcel runs that failed more than 3 times yesterday", form("repeated", by="RUN_ID", name="failed runs", **FAILED))
    assert "**Which ones, several times, cannot be said**: nothing in this source names them" in text and "Not limited" not in text, text


def test_why_with_a_cause_that_rose(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "why did the parcel runs fail in the last 24 hours?", form("why", name="failed runs", **FAILED))
    assert text.startswith("**288** failed runs, last 24 hours; usually 1") and "%**, more than usual" in text and "**What stands out**" in text and "**BATTERY**" in text and "instead of about" in text and agent.calls == 1, text
    data.con.execute("DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED'")
    text, _t, _a = said(monkeypatch, "why did the parcel runs fail yesterday?", form("why", name="failed runs", **FAILED))
    assert "no failed parcel runs" in text, text


# --------------------------------------------------------------------------- what is there
def test_what_do_you_have(data, monkeypatch):  # noqa: F811
    text, trace, agent = said(monkeypatch, "which metrics do you have for the conveyors?")
    assert "**conveyor_stops_total** (a count" in text and "Stops of the conveyors" in text and "belt" in text and "You can ask, for example" in text and agent.calls == 0, text
    text, _t, agent = said(monkeypatch, "what do you know about parcel-runs?")
    assert "**parcel-runs** (an index of records)" in text and "DURATION_S (seconds)" in text and "FAILED runs by " in text and agent.calls == 0, text
    text, _t, _a = said(monkeypatch, "que sais-tu de parcel-runs ?")
    assert "un index" in text and "hier" in text, text


# --------------------------------------------------------------------------- the figures nobody drew
def test_errors_with_no_source_named(data, monkeypatch):  # noqa: F811
    text, trace, agent = said(monkeypatch, "what failed?")
    assert "parcel-runs: FAILED" in text and "288" in text and "is above its usual, last 24 hours." in text and "robot-3" in text and agent.calls == 0 and "**parcel-runs: FAILED" in text, text
    text, _t, agent = said(monkeypatch, "des erreurs hier ?")
    assert agent.calls == 0 and "Quoi" in text and "habitu" in text, text


def test_what_changed(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "what changed since yesterday?")
    assert "parcel-runs: FAILED" in text and "Today" in text and agent.calls == 0, text


@pytest.mark.parametrize("values, found", [
    (["SUCCESS", "FAILED", "TIMEOUT"], [("failed", ["FAILED", "TIMEOUT"])]), (["ok", "LATE", "ON TIME"], [("late", ["LATE"])]), (["COMPLETED", "ABORTED", "BREACHED"], [("failed", ["ABORTED"]), ("late", ["BREACHED"])]),
    (["OK", "NOK"], [("failed", ["NOK"])]), (["DEFAULT", "NO_ERROR_CODE"], [("failed", ["NO_ERROR_CODE"])]), (["RUNNING", "PENDING", ""], [])])
def test_the_values_that_say_that_it_went_wrong(values, found):
    from supagent.light import kpis

    assert kpis.bad(values) == found


@pytest.mark.parametrize("q, kind", [("errors", "went_wrong"), ("what failed?", "went_wrong"), ("any failures today?", "went_wrong"), ("what is late?", "went_wrong"), ("quoi de neuf depuis hier ?", "changed"),
                                     ("what changed since yesterday?", "changed"), ("failed orders", ""), ("what is new in the catalog?", ""), ("how many servers", ""), ("since when are there errors?", ""), ("late reports", ""), ("which reports were late?", "")])
def test_only_a_question_that_names_nothing(q, kind, monkeypatch):
    from supagent.light import finder, kpis

    monkeypatch.setattr(finder, "index", lambda: type("Ix", (), {"index_words": {"report", "order"}}))
    assert kpis.asked(q, finder.words_of(q, {"report", "order"}), {}, []) == kind


# --------------------------------------------------------------------------- the formulas everybody uses
@pytest.mark.parametrize("q, keys", [
    ("heap usage by application", ["heap"]), ("which servers are down", ["down"]), ("oom kills by server", ["memory kills"]), ("kafka consumer lag", ["kafka lag"]), ("certificates that expire", ["certificates"]),
    ("free disk space by server", ["disk"]), ("network errors by server", ["network errors"]), ("network by server", ["network in", "network out"]), ("database connections", ["postgresql connections", "oracle connections", "mongodb connections", "mysql connections", "redis connections", "pool connections"]),
    ("oracle database sessions", ["oracle connections"]), ("is the oracle database down", ["oracle up"]), ("which instances are down", ["down"]), ("which postgres instances are down", ["postgresql up"]), ("mongodb cluster connections", ["mongodb connections"]), ("which databases are down", ["databases down"]), ("oracle", ["oracle up", "tablespaces", "oracle connections"]),
    ("free tablespace", ["tablespaces"]), ("tablespace usage of the oracle databases", ["tablespaces"]), ("mongodb replication lag", ["mongodb lag"]), ("replication lag", ["postgresql lag", "mongodb lag", "mysql lag"]),
    ("how is loki", ["loki errors", "loki latency", "loki refused"]), ("loki errors", ["loki errors"]), ("mimir query latency", ["mimir latency"]), ("samples refused by mimir", ["mimir refused"]),
    ("which urls are down", ["probes"]), ("slowest urls", ["probe time"]), ("exporters down", ["exporters"]), ("failed systemd units", ["units"]), ("size of the databases", ["database size"]),
    ("longest postgres transaction", ["long transactions"]), ("asm disk groups", ["asm"]), ("redis memory", ["redis memory"]), ("redis", ["redis up", "redis connections", "redis memory"]),
    ("servers that restarted", ["reboots"]), ("pod restarts", ["pod restarts"]), ("cpu and memory by server", ["cpu", "memory"])])
def test_the_figure_of_an_exporter_is_known_by_its_words(q, keys):
    from supagent.light import finder, resources

    got = resources.about(finder.words_of(q), True, [finder.stem("server"), finder.stem("application")])
    assert got is not None and sorted(got[0]) == sorted(keys)
    for k in keys:
        assert resources.RESOURCES[k].ways and all(w.metrics for w in resources.RESOURCES[k].ways), k


def test_words_that_only_look_like_them(ctx):
    from supagent.light import finder, resources

    for q in ("connections of the parcels", "restarts of the pricing engine book", "disk of the parcels by belt", "nombre de clients de la base", "clients of the mongodb team", "longest transactions of the traders", "size of the trades", "client sessions of the site",
              "failed services by team", "transactions refused", "oracle batch errors", "late replication of the trades"):
        assert resources.about(finder.words_of(q), True) is None, q


def test_a_figure_that_nothing_measures_is_said_at_once(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "which servers restarted this week?")
    assert text.startswith("**Nothing measures it here** (Restarts of the servers)") and "`node_boot_time_seconds`" in text and agent.calls == 0, text
    text, _t, _a = said(monkeypatch, "quels serveurs ont red\u00e9marr\u00e9 cette semaine ?")
    assert text.startswith("**Rien ne le mesure ici**"), text


# --------------------------------------------------------------------------- the answers
def test_is_it_normal(data, monkeypatch):  # noqa: F811
    one = form(name="failed runs", **FAILED)
    text, _t, _a = said(monkeypatch, "is it normal to have this many failed parcel runs yesterday?", one)
    assert text.startswith("**Yes, this is normal.**"), text
    text, _t, _a = said(monkeypatch, "is it normal to have this many failed parcel runs in the last 24 hours?", one)
    assert text.startswith("**No, this is not normal.**") and "288" in text, text


def test_no_date_and_nothing_in_a_day_is_read_over_a_week(data, monkeypatch):  # noqa: F811
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" >= TIMESTAMP '{NOW - 2 * DAY}'")
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" < TIMESTAMP '{NOW - 7 * DAY}'")
    text, _t, _a = said(monkeypatch, "how many failed parcel runs?", form(name="failed runs", **FAILED))
    assert "last 7 days" in text and "Nothing in the last 24 hours" in text, text


def test_a_form_written_in_a_sentence_is_read():
    from supagent.light import several

    whole = {"asks": "figures", "figures": [{"source": "S1"}], "by": ""}
    assert several._form({"content": f"Here it is: {json.dumps(whole)} and {{broken}}"}) == whole
    assert several._form({"content": "{not json"}) is None and several._form({"content": None}) is None
    loose = several._form({"content": '{"source": "S1", "by": "X"} then {"source": "S2"}'})
    assert [f["source"] for f in loose["figures"]] == ["S1", "S2"] and loose["by"] == "X"


@pytest.mark.parametrize("q, ways", [("average and maximum duration", ["average", "maximum"]), ("min, max and mean of the runs", ["min", "max", "mean"]), ("average duration", []), ("how many failed and how many ran", [])])
def test_two_calculations_of_one_subject(q, ways):
    from supagent.light import several

    got = several.ways_said(q)
    assert got == ways or (ways and set(got) >= set(ways[:2]))


# --------------------------------------------------------------------------- for a program that asks
def asked_by_a_program(monkeypatch, q, *turns):
    from supagent import llm
    from supagent.light import api
    from supagent.security import acting_as

    monkeypatch.setattr(llm, "LLM", lambda *a, **k: Talk(*turns) if turns else quiet())
    with acting_as("admin"):
        return api.ask("admin", q)["data"]


def test_a_program_reads_how_far_the_answer_goes(data, monkeypatch):  # noqa: F811
    one = form(name="failed runs", **FAILED)
    got = asked_by_a_program(monkeypatch, "how many failed parcel runs yesterday?", one)
    assert got["status"] == "answered" and got["rows"][0]["value"] and "table" not in got, got
    got = asked_by_a_program(monkeypatch, "average and maximum duration of the parcel runs yesterday", form(source="S1", calculate="average", field="DURATION_S"))
    assert got["status"] == "partly", got
    got = asked_by_a_program(monkeypatch, "robots that failed more than 60 times yesterday", form("repeated", by="ROBOT", name="failed runs", **FAILED))
    assert got["status"] == "answered" and got["asks"] == "repeated" and got["table"]["rows"][0][0] == "robot-3" and got["rows"] == [], got
    got = asked_by_a_program(monkeypatch, "what went wrong in the last 24 hours?")
    assert got["status"] == "answered" and got["asks"] == "went_wrong" and got["table"]["rows"][0][0] == "parcel-runs: FAILED" and got["llm_calls"] == 0, got
    assert asked_by_a_program(monkeypatch, "flux capacitor temperature")["status"] == "not_found"
    assert asked_by_a_program(monkeypatch, "how many broken parcel runs by zone yesterday?", TimeoutError("30 s"), TimeoutError("30 s"))["status"] == "unavailable"
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STARTED_AT\" >= TIMESTAMP '{NOW.date() - 3 * DAY}'")
    got = asked_by_a_program(monkeypatch, "how many failed parcel runs today?", one)
    assert got["status"] in ("no_data", "answered") and not any(r.get("value") for r in got["rows"]), got


def test_the_questions_of_programs_wait_for_their_turn(monkeypatch, app):
    import threading
    import time

    from supagent.light import api

    monkeypatch.setattr(api, "QUEUE_S", 5.0)
    monkeypatch.setitem(api._BUSY, "n", 0)
    at_once, most, done, refused = [0], [0], [], []
    lock = threading.Lock()

    def work():
        with lock:
            at_once[0] += 1
            most[0] = max(most[0], at_once[0])
        until = time.monotonic() + 4
        while len(refused) < 3 and time.monotonic() < until:      # (the first two work until the others have come, however slow the machine is)
            time.sleep(0.01)
        with lock:
            at_once[0] -= 1
        return 1

    def go():
        with app.app_context():
            try:
                done.append(api._in_turn(api.TOOLS["ask"], work))
            except api.Asked as ex:
                refused.append(ex.status)
    some = [threading.Thread(target=go) for _ in range(9)]
    [t.start() for t in some]
    [t.join() for t in some]
    assert most[0] == 2 and len(done) == 6 and refused == [429] * 3 and api._BUSY["n"] == 0 == api._BUSY["waiting"]


def test_an_llm_that_hangs_costs_one_wait(monkeypatch, ctx):
    from supagent import llm

    calls = []

    class Slow:
        def request(self, method, url, **kw):
            calls.append(url)
            raise llm.requests.exceptions.ReadTimeout("late")
    client = llm.LLM(llm.LLMConfig(base_url="http://127.0.0.1:9/v1", model="m", timeout=1))
    client.session = Slow()
    monkeypatch.setattr(llm, "_record", lambda *a, **k: None)
    monkeypatch.setitem(llm._DOWN, client.base, 0.0)
    llm._PROBES.pop(client.base, None)
    with pytest.raises(llm.LLMError, match="no answer within"):
        client.chat([{"role": "user", "content": "x"}])
    with pytest.raises(llm.LLMError, match="not reachable"):
        client.chat([{"role": "user", "content": "x"}])
    assert len(calls) == 1                                     # the second one was not sent
    llm._DOWN.pop(client.base, None)


# --------------------------------------------------------------------------- a source that hangs
def test_a_source_that_hangs_keeps_nothing_from_the_others(data, monkeypatch):  # noqa: F811
    import threading
    import time

    from supagent.light import measures as M

    wait, running, most = threading.Event(), [0], [0]
    lock = threading.Lock()

    def hangs(_obj):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        wait.wait(5)
        with lock:
            running[0] -= 1
        return "late"
    other = data.metric.id
    from superset.extensions import db

    from supagent.models import KObject, Source

    src = Source(database_id=0, database_name="another lab", backend="promagg")
    db.session.add(src)
    db.session.flush()
    far = KObject(source_id=src.id, kind="metric", name="far_metric", parent="")
    db.session.add(far)
    db.session.commit()
    ids = src.id, far.id
    M._SILENT.clear()
    try:
        got = M.together("admin", [(other, hangs)] * 9 + [(ids[1], lambda o: o.name)], 1.5)
        assert got[-1] == ("far_metric", "far_metric", None) and got[0] == ("conveyor_stops_total", None, None) and most[0] == M.AT_ONCE
        monkeypatch.setattr(M, "BRIEF", 0.05)
        M.together("admin", [(other, hangs)], 0.2)
        began = time.monotonic()
        M.together("admin", [(other, hangs)], 5.0)             # it left two answers without a word: a short time, then
        assert time.monotonic() - began < 2
        wait.set()
        assert M.together("admin", [(other, lambda o: 1)], 5.0)[0][1] == 1 and data.source not in M._SILENT
    finally:
        wait.set()
        M._SILENT.clear()
        db.session.query(KObject).filter_by(id=ids[1]).delete()
        db.session.query(Source).filter_by(id=ids[0]).delete()
        db.session.commit()
    r = M.read_each("admin", [(other, [], None, None, False)], 0.0)[0]
    assert r.status == "late" and r.title == "conveyor_stops_total" and "did not answer in time" in r.reason


def test_several_figures_and_a_silent_llm(data, monkeypatch):  # noqa: F811
    text, _t, agent = said(monkeypatch, "failed parcel runs and the average duration by robot yesterday", TimeoutError("30 s"), TimeoutError("30 s"))
    assert text.startswith("**The LLM did not answer in time**"), text


# ------------------------------------------------------------------ "which 5 servers", "quels sont les 5 serveurs"
@pytest.mark.parametrize("q, top, by", [
    ("which 5 servers have the highest cpu now?", 5, ["servers"]), ("which 2 pools had the most failed jobs yesterday?", 2, ["pools"]), ("which are the 3 slowest applications", 3, ["applications"]),
    ("which are the busiest servers", 0, ["servers"]), ("top five servers by cpu", 5, ["servers"]), ("in which 5 countries do we sell most", 5, ["countries"]), ("which three pools lost the most jobs", 3, ["pools"]),
    ("quels sont les 5 serveurs les plus charges en cpu", 5, ["serveurs"]), ("quels sont les 5 serveurs les plus charg\u00e9s en cpu", 5, ["serveurs"]), ("les 3 applications les plus lentes", 3, []),
    ("quelle est l'application la plus lente", 0, ["application"]), ("quel est le taux d'\u00e9chec par application", 0, ["application"]), ("quel est le taux d'\u00e9chec", 0, []), ("which is the failure rate", 0, []),
    ("the first 2 weeks of september by region", 0, ["region"]), ("the last 3 days by pool", 0, ["pool"]), ("best two days of the month", 0, []), ("which application failed most", 0, ["application"]),
    ("cpu by the server", 0, ["server"]), ("top 5 error messages", 5, []), ("compare the two databases", 0, []),
    ("the memory of the 5 busiest servers", 5, ["servers"]), ("la m\u00e9moire des 5 serveurs les plus charg\u00e9s", 5, ["serveurs"]), ("failed jobs of the top 3 applications", 3, ["applications"]),
    ("the orders of the first 2 weeks", 0, []), ("average duration of the 10 slowest runs", 10, []), ("failed jobs of the 3 biggest pools by hour", 3, [])])
def test_how_many_names_and_of_what(ctx, q, top, by):
    from supagent.light import several
    from supagent.light.agent import LightAgent

    assert (several.top_of(q), LightAgent._split(q, [])) == (top, by)


@pytest.mark.parametrize("q, field", [("which 2 pools had the most failed jobs", "POOL"), ("quels sont les 5 serveurs avec le plus d'erreurs", "NODE"), ("erreurs par serveur", "NODE"), ("commandes par pays", "COUNTRY"), ("by error category", "ERROR_CATEGORY")])
def test_the_field_that_names_them(ctx, q, field):
    from supagent.light import asking

    class Card:
        fields = {"POOL": "word", "NODE": "word", "COUNTRY": "word", "ERROR_CATEGORY": "word", "APPLICATION": "word"}
    assert asking.split_in(q, Card()) == field


@pytest.mark.parametrize("q, noun", [("which 2 pools had the most failed jobs", "pools"), ("top 5 pools by failed jobs", "pools"), ("quels sont les 3 serveurs avec le plus de jobs", "serveurs"), ("which batch runs are late", "runs"), ("which jobs did not run", "jobs")])
def test_the_things_whose_names_are_asked(data, q, noun):  # noqa: F811
    from supagent.light import asking

    assert asking.noun_of(q) == noun


# ------------------------------------------------------------------ one figure, in the words of the question
@pytest.mark.parametrize("q, name, only, want", [
    ("how many failed jobs yesterday?", "failed jobs", [["STATUS", "=", ["FAILED"]]], "failed jobs"), ("how many failed jobs yesterday?", "jobs", [["STATUS", "=", ["FAILED"]]], "jobs (STATUS = FAILED)"),
    ("how many orders yesterday?", "orders", [["CHANNEL", "!=", ["TEST"]]], "orders"), ("how many orders yesterday?", "sales of the shop", [], ""), ("how many orders yesterday?", "", [], ""),
    ("jobs en echec hier", "failed jobs", [["STATUS", "=", ["FAILED"]]], "failed jobs")])
def test_a_figure_has_the_words_of_the_question(ctx, q, name, only, want):
    from supagent.light import several

    assert several.own_name(q, name, {"only": only}) == want


def test_a_word_that_the_figure_does_not_cover_shows_its_source(ctx):
    from supagent.light import finder, several

    def name(q, said, **how):
        return several.own_name(q, said, {"only": how.get("only") or []}, finder.words_of(q), how.get("by", ""), "lab-pricing")
    assert name("p95 latency of the web services", "p95 latency") == "p95 latency (lab-pricing)"
    assert name("p95 latency of the pricing", "p95 latency") == "p95 latency"
    assert name("failed jobs by pool", "failed jobs", by="POOL", only=[["STATUS", "=", ["FAILED"]]]) == "failed jobs"
    assert name("jobs of the web", "jobs", only=[["STATUS", "=", ["FAILED"]]]) == "jobs (lab-pricing, STATUS = FAILED)"


def test_one_figure_is_said_as_it_was_asked(data, monkeypatch):  # noqa: F811
    answer, _t, _a = said(monkeypatch, "how many failed runs yesterday?", form(name="failed runs", **FAILED))
    first, source = answer.split("Source:")
    assert first.startswith("Failed runs, yesterday: **") and "STATUS" not in first and "STATUS = FAILED" in source, answer
    answer, _t, _a = said(monkeypatch, "which 2 zones had the most failed runs yesterday?", form(name="failed runs", by="ZONE", **FAILED))
    first, source = answer.split("Source:")
    assert "has the most failed runs: **" in first and "Failed runs by zone, yesterday:" in first and "| Zone | Failed runs |" in first and first.count("\n| ") == 3 and "STATUS = FAILED by ZONE" in source, answer


def test_an_index_that_had_stopped_comes_last_and_says_when(ctx):
    from supagent.light import asking, say
    from supagent.light import window as W
    from supagent.light.reading import Reading

    since = dt.datetime(2026, 9, 24)
    assert asking.ended({"time_range": ["2026-03-20 01:00", "2026-04-10 01:59"], "profiled_on": "2026-10-01"}, since) == dt.date(2026, 4, 10)
    for goes_on in ({"time_range": ["2026-03-20 01:00", "2026-09-23 01:59"], "profiled_on": "2026-10-01"}, {"time_range": ["2026-03-20", "2026-04-10"], "profiled_on": "2026-04-11"}, {}, None,
                    {"time_range": ["2026-03-20", "?"], "profiled_on": "2026-10-01"}):      # (it was still written when it was learned; nobody knows)
        assert asking.ended(goes_on, since) is None
    assert asking.ended({"time_range": ["2026-03-20", "2026-04-10"], "profiled_on": "2026-10-01"}, dt.datetime(2026, 4, 1)) is None      # (the question is about April)
    r = Reading(system="field", board="", board_title="", title="errors", status="quiet", ended="10/04/2026")
    assert "The last record known there is of 10/04/2026." in say.asked([r], W.default(since, False), False)


def test_the_records_without_a_name_are_no_name(data, monkeypatch):  # noqa: F811
    """ "None is first for failed jobs: 80": their field was empty. They are counted under the table, and are never among the names."""
    data.con.execute(f"UPDATE \"parcel-runs\" SET \"ROBOT\" = NULL WHERE \"STATUS\" = 'FAILED' AND \"ROBOT\" = 'robot-3' AND \"STARTED_AT\" >= TIMESTAMP '{NOW.date() - dt.timedelta(days=2)}'")
    text, _t, agent = said(monkeypatch, "which robots had the most failed runs yesterday?", form(by="ROBOT", name="failed runs", **FAILED))
    first = text.split("\n")[0]
    assert "None" not in text and first.startswith("**robot-") and "Without a name (robot): " in text, text
    r = agent.asked[0] if getattr(agent, "asked", None) else None
    assert r is None or "None" in r.every                       # (the whole table keeps them: a part of the total is of all of them)
    text, _t, _a = said(monkeypatch, "robots that failed at least 2 times yesterday", form("repeated", by="ROBOT", name="failed runs", **FAILED))
    assert "None" not in text and "(empty)" not in text, text
    text, _t, _a = said(monkeypatch, "robots with more than 1 failed runs yesterday", form(by="ROBOT", name="failed runs", **FAILED))
    assert "None" not in text and "Without a name" not in text, text


@pytest.mark.parametrize("q, times, over", [("applications with more than 500 failed jobs", 501, True), ("applications with at least 500 failed jobs", 500, False), ("plus de 1,000 erreurs", 1001, True), ("failed more than once", 2, True), ("failed twice or more", 2, False)])
def test_the_limit_is_said_as_it_was_asked(q, times, over):
    from supagent.light import form as F

    assert F.over(q, times) is over


@pytest.mark.parametrize("q, n", [("failed runs per robot yesterday with their memory usage", 2), ("quels robots ont eu le plus de runs plantes hier, avec leur cpu ?", 2), ("runs with a scanner yesterday", 1), ("servers with their cpu", 1)])
def test_with_their_begins_another_figure(data, q, n):  # noqa: F811
    from supagent.light import finder, several

    assert len(several.parts(q, [], finder.index(), finder.words_of)) == n


# --------------------------------------------------------------------------- the metrics that nobody uses stay behind
def test_what_an_exporter_says_of_itself_comes_last_and_what_everybody_asks_first():
    from supagent.light import finder

    ix = finder.Index()
    for n, (name, boost) in enumerate([("node_scrape_collector_duration_seconds", 0.5), ("node_disk_io_time_seconds_total", 1.0), ("shop_disk_wait_seconds", 1.0)]):
        ix.add("metric", n + 1, 1, name, "", finder.name_tokens(name), [], boost)
    ix.daily.add(ix.place[1])
    assert [x[2] for x in ix.rank(["disk", "seconds"])][0] == "node_disk_io_time_seconds_total"
    assert [x[2] for x in ix.rank(["duration", "seconds"])][0] == "node_scrape_collector_duration_seconds"      # (still found when it is what is asked)


@pytest.mark.parametrize("name, itself", [("go_gc_duration_seconds", True), ("promhttp_metric_handler_requests_total", True), ("node_scrape_collector_success", True), ("pg_exporter_last_scrape_duration_seconds", True),
                                          ("node_cpu_seconds_total", False), ("cargo_weight_bytes", False), ("google_requests_total", False), ("batch_process_duration_seconds", False)])
def test_the_names_that_an_exporter_uses_for_itself(name, itself):
    from supagent.light import finder

    assert bool(finder.ITSELF.match(name)) == itself


def test_one_server_for_all_its_exporters():
    from supagent.light import resources as R

    expr = R.written({"resource": "down", "way": 0, "free": False}, [], ["instance"], False)[0]
    assert expr.startswith("max by (instance) (label_replace(up{") and "probe_success" in expr and "<<" not in expr
    assert "label_replace" not in R.written({"resource": "down", "way": 0, "free": False}, ['node="srv-1"'], [], True)[0]
    assert "<<" not in R.written({"resource": "exporters", "way": 0, "free": False}, [], ["node"], False)[0]


def test_the_kinds_of_databases_are_enough_one_by_one(monkeypatch):
    from supagent.light import resources as R

    way = R.RESOURCES["databases down"].ways[0]
    assert way.any and set(way.metrics) == {e[2] for e in R.ENGINES.values()}
    assert not any(w.any for k, r in R.RESOURCES.items() for w in r.ways if k != "databases down")


@pytest.mark.parametrize("what, french, lowest, counted, many, said_", [
    ("failed jobs", False, False, True, False, "**A** has the most failed jobs"), ("longest queue", False, False, False, False, "**A** has the longest queue"), ("longest queue", False, False, False, True, "**A** have the longest queue"),
    ("\u00e9checs", True, False, True, False, "**A** a le plus d\u2019\u00e9checs"), ("commandes", True, False, True, False, "**A** a le plus de commandes"), ("exp\u00e9ditions", True, True, True, True, "**A** ont le moins d\u2019exp\u00e9ditions"),
    ("CPU", True, False, False, False, "**A** est en t\u00eate (CPU)"), ("", False, False, False, False, "**A** has the highest value")])
def test_who_comes_first_is_said_as_a_person_says_it(what, french, lowest, counted, many, said_):
    from supagent.light import say

    assert say.leads("**A**", what, french, lowest, counted, many) == said_


def test_the_things_of_a_rank_are_the_ones_before_by(data):  # noqa: F811
    from supagent.light import asking

    assert asking.noun_of("top 5 users by number of runs yesterday") == "users" and asking.noun_of("top 5 robots by failed runs") == "robots"


@pytest.mark.parametrize("q, keys, split", [
    ("which databases are down", ["databases down"], []), ("which urls are down", ["probes"], []), ("which tablespaces are more than 80% full", ["tablespaces"], []), ("which exporters do not answer", ["exporters"], []),
    ("cpu by region", ["cpu"], ["region"]), ("is mongodb slow", ["mongodb up", "mongodb connections", "mongodb lag"], []), ("which servers are down", ["down"], ["servers"])])
def test_the_word_after_which_can_be_the_subject(data, q, keys, split):  # noqa: F811
    from supagent.light import asking, finder, resources
    from supagent.light.agent import LightAgent

    by = LightAgent._split(q, []) or [w for w in ("databases", "urls", "tablespaces", "exporters", "servers") if f"which {w}" in q]
    got = resources.about(asking.words_asked(LightAgent._own_words(asking.without_limit(q))), bool(by), [finder.stem(b) for b in by])
    assert got is not None and got[0] == keys and resources.split_of(got[0][0], by) == split


@pytest.mark.parametrize("last, french, said_", [
    ({"srv-a": 1.0, "srv-b": 0.0}, False, "**srv-b** is down now (1 of 3); 1 more did not answer all the time."), ({"srv-a": 0.0, "srv-b": 0.0}, True, "**srv-a, srv-b** ne r\u00e9pondent plus (2 sur 3)."),
    ({"srv-a": 1.0, "srv-b": 1.0}, False, "**2 of the 3** did not answer all the time, today.")])
def test_down_means_now(last, french, said_):
    from supagent.light import say
    from supagent.light.reading import Line, Reading

    r = Reading("data", "", "", "up", every={"srv-a": 0.5, "srv-b": 0.9, "srv-c": 1.0}, days="today")
    lines = [Line(name=n, value=v, last=last.get(n)) for n, v in r.every.items()]
    assert say._limited(r, lines, ("<", 1.0, "@down"), french, None)[0] == said_
    one = Reading("data", "", "", "up", every={"srv-a": 1.0}, days="today")
    assert say._limited(one, [Line(name="srv-a", value=1.0, last=1.0)], ("<", 1.0, "@down"), False, None)[0] == "**Not down**: srv-a answered all the time, today."


def test_the_parts_of_a_server_are_written_as_people_do():
    from supagent.light.reading import said_by

    assert said_by("instance, tablespace") == "server and tablespace" and said_by("instance, datname", True) == "serveur et base" and said_by("address") == "address" and said_by("ERROR_CATEGORY") == "error category"


@pytest.mark.parametrize("words, where, keys", [
    ("connections", {"instance": "srv-b:9187"}, {"postgresql connections", "oracle connections", "mongodb connections", "mysql connections", "redis connections", "pool connections"}),
    ("down", {"instance": "https://shop.example"}, {"probes"}), ("response time", {"instance": "https://shop.example"}, {"probe time"}), ("certificate", {"instance": "https://shop.example"}, {"certificates"}),
    ("weather", {"instance": "srv-b:9187"}, set())])
def test_what_is_named_says_which_figures_the_words_ask(words, where, keys):
    from supagent.light import finder, resources

    got = resources.of_named([finder.stem(w) for w in words.split()], where)[0]
    assert keys <= set(got) and (keys or not got) and ("://" not in str(where) or {k for k in got if resources.RESOURCES[k].thing} == keys)


def test_what_is_in_failure_is_said_by_its_names():
    from supagent.light import say, window as W
    from supagent.light.reading import Line, Reading

    r = Reading("data", "", "", "up", every={"srv-a, node": 1.0, "srv-b, oracle": 0.0}, days="today", by="instance, job")
    r.lines = [Line(name=n, value=v) for n, v in r.every.items()]
    told = say.asked([r], W.default(__import__("datetime").datetime(2026, 9, 24, 12), False), False, limit=(">", 0.0, "@silent"))
    assert "**1 of the 2 exporters did not answer** all the time: **srv-a, node**, today." in told and "highest" not in told and "|" not in told


@pytest.mark.parametrize("key, last, color", [("down", 0.0, "bad"), ("down", 1.0, ""), ("units", 2.0, "warn"), ("disk", 0.93, "warn"), ("oracle connections", 0.99, "bad"), ("cpu", 0.99, ""),
                                              ("certificates", 5 * 86400.0, "warn"), ("certificates", 40 * 86400.0, ""), ("probes", None, "")])
def test_what_everybody_would_look_at_needs_no_history(key, last, color):
    from supagent.light import resources

    assert resources.crossed(key, last)[0] == color and bool(resources.crossed(key, last)[1]) == bool(color)


def test_a_server_that_is_down_is_said_first():
    from supagent.light import resources, say
    from supagent.light.reading import Line, Reading

    r = Reading("metric", "", "", "up", lines=[Line(name="srv-1", value=0.9, last=0.0, color="bad", step=resources.DOWN)])
    r.called = "Servers that answer (srv-1)"
    assert say.down_now([r], "srv-1", False) == "**srv-1 is down now** (Servers that answer).\n\n" and "ne r\u00e9pond plus" in say.down_now([r], "srv-1", True)
    assert say.down_now([Reading("metric", "", "", "up", lines=[Line(name="srv-1", value=0.9, last=1.0)])], "srv-1", False) == ""


def test_windows_and_linux_servers_are_read_together(monkeypatch):
    from supagent.light import finder, resources

    class Ix:
        by_name = {m: [] for w in resources.RESOURCES["cpu"].ways[:2] for m in w.metrics}
    monkeypatch.setattr(finder, "index", lambda: Ix)
    expr = resources.written({"resource": "cpu", "way": 0}, [], ["instance"], False)[0]
    assert "node_cpu_seconds_total" in expr and " or (1 - avg by (instance) (rate(windows_cpu_time_total" in expr
    Ix.by_name = {"node_cpu_seconds_total": []}
    assert "windows" not in resources.written({"resource": "cpu", "way": 0}, [], ["instance"], False)[0]


def test_a_figure_is_read_where_the_server_is(app):
    """Two Prometheus with the same names, Linux and Windows servers: the source and the metric that have this server, not the first ones."""
    from superset.extensions import db

    from supagent.light import entities, resources
    from supagent.models import KObject, Source

    with app.app_context():
        made = []
        for n, (metric, host) in enumerate((("node_cpu_seconds_total", "lin-1:9100"), ("node_cpu_seconds_total", "lin-2:9100"), ("windows_cpu_time_total", "win-1:9182"))):
            if n != 2:
                s = Source(database_id=77001 + n, backend="promagg")
                db.session.add(s)
                db.session.flush()
                made.append(s.id)
            db.session.add(KObject(source_id=s.id, kind="metric", parent="", name=metric))
            db.session.add(KObject(source_id=s.id, kind="label", parent=metric, name="instance", stats={"values": [host], "cardinality": 1}))
        db.session.commit()
        try:
            entities.atlas(True)
            got = {h: resources.find(["cpu"], {"instance": h}, set(made))[0] for h in ("lin-1:9100", "lin-2:9100", "win-1:9182")}
            src = {h: db.session.get(KObject, i).source_id for h, (i, _k, _n) in got.items()}
            assert src == {"lin-1:9100": made[0], "lin-2:9100": made[1], "win-1:9182": made[1]} and [got[h][2] for h in got] == [0, 0, 1]
            assert resources.find(["cpu"], {"instance": "none-9:9100"}, set(made), held=True) == []
            first = resources.find(["cpu"], {}, set(made))[0]
            also = resources.elsewhere("cpu", first[0], set(made))
            assert [db.session.get(KObject, i).source_id for i, _w in also] == [made[1]]          # (the second one has other servers)
            for o in db.session.query(KObject).filter(KObject.source_id == made[1], KObject.kind == "label"):
                o.stats = {"values": ["lin-1:9100"], "cardinality": 1}
            db.session.commit()
            assert resources.elsewhere("cpu", first[0], set(made)) == []                             # (the same ones: read once)
        finally:
            db.session.query(KObject).filter(KObject.source_id.in_(made)).delete()
            db.session.query(Source).filter(Source.id.in_(made)).delete()
            db.session.commit()
            entities.atlas(True)


@pytest.mark.parametrize("q", ["which metrics are not used?", "unused metrics", "how many metrics do we have?", "which exporters do we have?", "quelles m\u00e9triques sont inutilis\u00e9es ?", "combien de m\u00e9triques ?",
                               "what does the mongodb exporter measure?", "metrics that are never used"])
def test_the_metrics_as_a_whole_are_asked(q):
    from supagent.light import form

    assert form.asks_said(q) == "what_exists"


@pytest.mark.parametrize("q", ["how many exporters are down?", "how many jobs failed?", "how much memory is used?", "disk used by server", "which servers are used the most?", "which exporters are down?"])
def test_a_figure_is_not_a_question_about_the_metrics(q):
    from supagent.light import form

    assert form.asks_said(q) != "what_exists"


def test_what_there_is_in_all(data):  # noqa: F811
    from supagent.light import ops
    from supagent.models import Source

    from superset.extensions import db

    text = ops.all_there_is({s.id for s in db.session.query(Source)}, False)
    assert "indices** are known" in text and (" are read** every day" not in text or "| Exporter | Metrics |" in text)
    assert ops.all_there_is(set(), False) is None


def test_two_sources_with_other_servers_are_one_answer():
    from supagent.light.measures import _joined
    from supagent.light.reading import Line, Reading

    a = Reading("metric", "", "First", "Servers that answer by instance", lines=[Line("a1", 1.0)], every={"a1": 1.0}, query="up")
    b = Reading("metric", "", "Second", "Servers that answer by instance", lines=[Line("b1", 0.0), Line("b2", 1.0)], every={"b1": 0.0, "b2": 1.0}, query="up")
    c = Reading("metric", "", "Third", "Servers that answer by instance", status="error", reason="it is down")
    r = _joined([a, b, c])
    assert set(r.every) == {"a1", "b1", "b2"} and len(r.lines) == 3 and r.board_title == "First, Second" and "not read in 1 other source: it is down" in r.title
    d = Reading("metric", "", "Copy", "Servers that answer by instance", lines=[Line("a1", 1.0)], every={"a1": 1.0}, query="up")
    assert _joined([a, d]).board_title == "First" and len(_joined([a, d]).lines) == 1            # (a copy of the first one)
    assert _joined([c]) is c and _joined([c, a]).every == {"a1": 1.0}


def test_the_average_of_all_is_one_number():
    from supagent.light import say
    from supagent.light.reading import Line, Reading

    r = Reading("metric", "", "", "CPU usage", unit="percentunit", level=True, every={"a": 0.1, "b": 0.2, "c": 0.6}, lines=[Line("c", 0.6)])
    assert say.average_of("what is the average cpu of the servers?", [r], False).startswith("**30%** on average over the 3")
    assert not say.average_of("average cpu by server", [r], False) and not say.average_of("cpu of the servers", [r], False)


def test_the_load_of_the_servers_is_a_ready_figure():
    from supagent.light import finder, resources

    assert resources.about([finder.stem("load"), finder.stem("servers")], False) == (["load"], False) and resources.about(["load"], False) is None


def test_the_total_is_said_before_the_one_for_each(data, monkeypatch):  # noqa: F811
    answer, _t, a = said(monkeypatch, "how many failed runs yesterday, and which zone has the most?", form(name="failed runs", by="ZONE", **FAILED))
    first, second = answer.split("Source:")[0].split("\n\n")[:2]
    assert first.startswith("Failed runs, yesterday: **") and "has the most failed runs: **" in second and "Not answered" not in answer, answer
    assert len(a.readings) == 2 and sum(x.value for x in a.readings[1].lines) == a.readings[0].lines[0].value


def test_nothing_is_about_a_word_that_no_name_has(data, monkeypatch):  # noqa: F811
    answer, _t, a = said(monkeypatch, "which metrics do you have for zookeeper?")
    assert answer.startswith("**No metric and no index here is about zookeeper.**") and a.state == "not_found", answer
    answer, _t, a = said(monkeypatch, "which data do you have about the runs?")
    assert "What I can read about" in answer and not a.state, answer


def test_the_records_of_a_status_that_does_not_last_have_no_usual(data):  # noqa: F811
    from supagent.light import measures as M
    from supagent.light import kpis

    assert kpis.passing({"agg": "count", "only": [["STATUS", "=", ["PENDING"]]]}) == "PENDING"
    assert M.read_field.__doc__
