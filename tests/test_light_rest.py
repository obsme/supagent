"""The light mode's smaller parts, path by path: the names kept whole, the team's pages, the search's own thread, the switches of the systems."""
from __future__ import annotations

import time
import types

import pytest

from test_light_mode import _set, light  # noqa: F401


# ---- every name of a thing, when the learning kept a part
def test_all_the_names_of_a_label_and_of_a_field(ctx, monkeypatch):
    import datetime as dt

    from supagent import tools
    from supagent.light import names as N

    asked = []
    conn = types.SimpleNamespace(client=types.SimpleNamespace(label_values=lambda *a: asked.append(a) or {"b", "a", ""}))
    assert N._of_label(conn, "instance", ["up"], 86_400_000) == (["a", "b"], 3) and asked == [("instance", ["up"], 0, 86_400_000)]
    monkeypatch.setattr(tools, "_run", lambda db_, sql, most, extract: asked.append(sql) or ([], [("srv-1", 3), (None, 2), ("srv-2", 1)], True))
    assert N._of_field(None, "logs-*", "host", -1, dt.datetime(2026, 9, 24)) == (["srv-1", "srv-2"], 3)
    assert "GROUP BY" in asked[-1] and "WHERE" not in asked[-1]


def test_the_names_table_missing_is_no_error(ctx, monkeypatch):
    import sqlalchemy as sa

    from supagent.light import names as N

    def away(*a, **k):
        raise sa.exc.OperationalError("SELECT", {}, Exception("no such table: supagent_names"))

    monkeypatch.setattr(N.db.session, "query", away)
    assert N.kept() == {} and N.signature() == ""


# ---- the team's pages
def page(ident, title, text, ref=None):
    from superset.extensions import db

    from supagent.models import Chunk, Doc

    if ref is None:
        db.session.add(Doc(id=ident, title=title, url=f"https://wiki.example.com/{ident}", enabled=True, status="ok"))
    db.session.add(Chunk(ref=ref or f"doc:{ident}#1", kind="doc", title=title, text=text, scope="team"))
    db.session.commit()


def test_the_passage_of_a_page_that_names_the_thing(light):  # noqa: F811
    from superset.extensions import db

    from supagent.light import pages as P
    from supagent.models import Chunk

    page(770, "Runbook", "Overview.\nThe queue of POOL_7 fills at night. " + "It is emptied by the batch. " * 40 + "\nOther text")
    page(771, "Runbook copy", "The queue of POOL_7 fills at night. " + "It is emptied by the batch. " * 40)
    page(0, "gone", "POOL_7 again", ref="doc:779#1")                       # (its page was deleted)
    try:
        got = P.find(["POOL_7"], [])
        assert len(got) == 1 and got[0].title.startswith("Runbook") and got[0].text.startswith("The queue of POOL_7") and len(got[0].text) <= P.PASSAGE + 1
        assert P.find([], ["queue", "night"])[0].link.startswith("https://wiki.example.com/77") and P.find([], ["night"]) == [] and P.find([], ["queue", "absent", "nowhere"]) == []
        assert P.names_in("why is POOL_7 slow on srv-3?") == ["POOL_7", "srv-3"]
    finally:
        db.session.query(Chunk).filter(Chunk.ref == "doc:779#1").delete()
        db.session.commit()


def test_the_pages_not_searched_do_not_stop_an_answer(light, monkeypatch):  # noqa: F811
    from supagent.light import pages as P

    monkeypatch.setattr(P, "_like", lambda w: 1 / 0)
    assert P.find(["POOL_7"], []) == []


# ---- the search
def test_the_search_index_is_made_again_aside(light, app, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder as F
    from supagent.models import KObject

    old = F.index(fresh=True)
    db.session.add(KObject(source_id=light, kind="metric", name="shop_refunds_total", parent="", stats={}))
    db.session.commit()
    F._STATE["checked"] = 0.0
    assert F.index() is old                                                # the question does not wait for the new one
    end = time.time() + 10
    while F._STATE["index"] is old and time.time() < end:
        time.sleep(0.05)
    assert F._STATE["index"] is not old and F.index().search(["refund"], ["metric"])[0].name == "shop_refunds_total"
    monkeypatch.setattr(F, "build", lambda sig="": 1 / 0)
    kept_ = F._STATE["index"]
    F._BUILDING.set()
    F._rebuild(app, "x")
    assert F._STATE["index"] is kept_ and not F._BUILDING.is_set()


def test_a_word_of_thousands_of_names_only_ranks_the_others(monkeypatch, ctx):
    from supagent.light import finder as F

    monkeypatch.setattr(F, "COMMON", 50)
    ix = F.Index()
    for i in range(200):
        ix.add("metric", i, 1, f"node_{'disk' if i == 7 else 'cpu'}_{chr(97 + i % 26)}{chr(97 + i // 26)}", "", ["node", "disk" if i == 7 else "cpu"], [])
    ix.done()
    got = ix.search(["node", "disk"], ["metric"])
    assert [h.ident for h in got] == [7] and got[0].share == 1.0
    assert ix.search(["zzz"], ["metric"]) == [] and ix.search(["node"], ["metric"], allowed=lambda d: False) == []


def test_by_meaning(light, monkeypatch):  # noqa: F811
    from supagent.knowledge import embeddings, search
    from supagent.light import finder as F

    assert F.by_meaning("money given back") == []                          # switched off
    _set(light__meaning=True)
    monkeypatch.setattr(embeddings, "enabled", lambda: True)
    monkeypatch.setattr(search, "_search", lambda *a, **k: [{"ref": "object:12#2"}, {"ref": "doc:3"}, {"ref": "object:15"}])
    assert F.by_meaning("money given back") == [12, 15]
    monkeypatch.setattr(search, "_search", lambda *a, **k: 1 / 0)
    assert F.by_meaning("money given back") == []
    monkeypatch.setattr(search, "_search", lambda *a, **k: time.sleep(0.5) or [])
    t0 = time.time()
    assert F.by_meaning("money given back", seconds=0.05) == [] and time.time() - t0 < 0.4


# ---- the systems
def test_the_systems_a_user_reads(ctx, monkeypatch):
    from supagent import grafana, osd
    from supagent import light as L

    monkeypatch.setattr(grafana, "configured", lambda: True)
    monkeypatch.setattr(osd, "configured", lambda: 1 / 0)
    monkeypatch.setattr(grafana, "allowed", lambda user: user == "ann")
    assert L.systems() == ["superset", "grafana"] and L.systems("ann") == ["superset", "grafana"] and L.systems("bob") == ["superset"]
    from supagent import settings

    monkeypatch.setattr(settings, "get", lambda k: 1 / 0)
    assert L.setting("light.enabled", 7) == 7


def test_the_process_waits_a_little_for_its_reads(ctx):
    import threading

    from supagent import light as L

    done = []
    threading.Thread(target=lambda: (time.sleep(0.1), done.append(1)), daemon=True, name="supagent-x").start()
    threading.Thread(target=lambda: time.sleep(5), daemon=True, name="supagent-y").start()
    t0 = time.time()
    L._settle(0.4)
    assert done == [1] and time.time() - t0 < 1.5


# ---- unusual the good way, and a period that is over
@pytest.mark.parametrize("what, verdict, good", [
    ("Failed jobs %", "low", True), ("Failed jobs %", "high", False), ("Job duration p95 TP_CHECK", "low", True), ("Taux d'erreurs", "low", True), ("Servers down", "low", True),
    ("File d'attente de la grille", "low", True), ("Free space on /data", "high", True), ("Free space on /data", "low", False), ("Taux de succès", "high", True),
    ("Jobs per hour", "low", False), ("Requests per second", "low", False), ("CPU busy", "low", False), ("Messages of the queue processed", "low", False), ("Error-free requests", "low", False)])
def test_less_errors_or_more_room_is_no_alarm(ctx, what, verdict, good):
    from supagent.light import reading as R

    assert R.better(what, verdict) is good


@pytest.mark.parametrize("french", [False, True])
def test_better_than_usual_is_said_apart_and_never_counted(ctx, french):
    import datetime as dt

    from supagent.light import reading as R, say
    from supagent.light.window import Window

    def read(title, now, usual, **kw):
        r = R.Reading("grafana", "b", "Board", title, level=True, unit="percent", ident=hash(title) % 1000 + 1, **kw)
        R._settle(r, {("n", ""): R.Line("", value=now, last=now, peak=now * 1.2, peak_at="Mon 04:15")}, [{("n", ""): usual + i / 10} for i in range(4)], lambda k: False)
        return r

    w = Window(dt.datetime(2026, 9, 21), dt.datetime(2026, 9, 22), "hier" if french else "yesterday")
    got = [read("Failed jobs %", 2.0, 10.0), read("CPU busy", 90.0, 30.0, over=True), read("Memory", 50.0, 50.0)]
    assert [(r.state, r.lines[0].verdict) for r in got] == [("normal", "better"), ("unusual", "high"), ("normal", "normal")]
    said = say.brief(got, w, french)
    if french:
        assert "1 panneau sur 3" in said and "Mieux que d’habitude : Failed jobs % 2% (d'habitude 10" in said and "à la fin 90%" in said and "Normal : Memory." in said, said
    else:
        assert "1 of 3 panels" in said and "Better than usual: Failed jobs % 2% (usually 10" in said and "at the end 90%" in said and "Normal: Memory." in said, said
        for text in (say.for_llm(got, w, 2000), say.for_summary(got, w, 2000)):
            assert "This period is over" in text, text
        assert "BETTER THAN USUAL" in say.for_llm(got, w, 2000, {got[0].ident}) and "at its end 90%" in say.for_summary(got, w, 2000)


def test_a_thank_you_does_not_end_the_subject_and_a_failed_search_does(light):  # noqa: F811
    from types import SimpleNamespace as NS

    from supagent.light import agent as A

    def m(role, *steps):
        return NS(role=role, steps=list(steps))

    state = {"cards": [1], "where": {}, "french": True}
    read = m("assistant", {"tool": "find", "args": {"state": state}}, {"tool": "read_dashboard", "args": {}})
    for later, kept in (([m("user"), m("assistant")], True), ([m("assistant", {"tool": "find", "args": {}})], False), ([m("assistant", {"tool": "report", "args": {}})], True)):
        a = A.LightAgent("admin")
        a.before([m("user"), read, *later])
        assert (a.last == state) is kept, later


@pytest.mark.parametrize("q, before, french", [("Since Monday?", True, False), ("Depuis lundi ?", False, True), ("Hier soir ?", False, True), ("Monday morning", True, False),
                                               ("POOL_03", True, True), ("POOL_03", False, False), ("Un problème sur POOL_03 ?", None, True)])
def test_the_language_of_a_short_question(q, before, french):
    from supagent.light import say

    assert say.is_french(q, before) is french


@pytest.mark.parametrize("q", ["What happened at 04:15?", "Depuis lundi ?", "Et ce week-end ?", "Since midnight?", "what happened 2 hours ago", "avant-hier vers 14h30 ?"])
def test_the_time_is_no_name_to_look_for(q):
    from supagent.light.agent import LightAgent

    assert [w for w in LightAgent._own_words(q) if w not in ("happen",)] == [], LightAgent._own_words(q)


def test_all_normal_is_not_said_when_most_panels_could_not_be_read():
    import datetime as dt

    from supagent.light import say
    from supagent.light.reading import Line, Reading, _short
    from supagent.light.window import Window

    w = Window(dt.datetime(2026, 9, 24), dt.datetime(2026, 9, 25), "yesterday")
    good = [Reading("grafana", "b", "B", f"P{i}", lines=[Line("x", value=1.0, usual=1.0, verdict="normal")]) for i in range(4)]
    lost = [Reading("superset", "b", "B", f"L{i}", status="error", reason="its data x is not in the database (any more)") for i in range(10)]
    assert say.headline(good + lost, w, False) == "**10 panels could not be read**; nothing unusual on the 4 that could, yesterday."
    assert say.headline(good + lost, w, True).startswith("**10 panneaux n'ont pas pu être lus**") and "All normal" in say.headline(good + lost[:1], w, False)
    for text, name in (('Catalog Error: Table with name "default.shop_jobs_total" does not exist because schema "default" does not exist.', "shop_jobs_total"),
                       ("no such index [logs-2026]", "logs-2026"), ('relation "orders" does not exist', "orders")):
        assert _short(ValueError(text)) == f"its data {name} is not in the database (any more)"
    assert say.why("its data orders is not in the database (any more)", True) == "ses données orders ne sont pas (ou plus) dans la base"
