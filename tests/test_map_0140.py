"""(0.14.0) The map: kinds of things found from the data and the dashboards, one thing and its neighbours, the links asked in
the chat, the documentation written when it is opened, the tools for other programs. No LLM anywhere: one is refused here."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import threading
import time

import pytest

from conftest import login

NOW = dt.datetime(2026, 9, 24, 23, 32)
HOSTS = [f"srv-{i:03d}" for i in range(40)]


def H(how, name, values, parent="", source=1):
    from supagent.light import entities as E

    got = E._names(values)
    return E.Holder(how, source, name, parent, got, len(got))


def kinds(*holders):
    from supagent.light import entities as E

    return {k.label: {h.name + (f"@{h.parent}" if h.parent else "") for h in k.holders} for k in E._kinds(list(holders))}


# ---- one kind or two
def test_the_same_servers_under_four_names_are_one_kind(ctx):
    got = kinds(H("field", "NODE", HOSTS, "jobs"), H("label", "node", HOSTS), H("label", "instance", [h + ":9100" for h in HOSTS]),
                H("field", "SERVER", HOSTS[:6], "batch"))
    from supagent.light import entities as E

    alone = E._kinds([H("label", "instance", [h + ":9100" for h in HOSTS])])[0]
    assert alone.values["srv-003"] == "srv-003" and alone.holders[0].values["srv-003"] == "srv-003:9100"      # shown, asked
    team = E._kinds([H("field", "TEAM", ["risk-ops", "grid-ops"], "x")])[0]
    assert E.words_of(team, alone, one=True) == ("goes with", "goes with")
    assert got == {"Servers": {"NODE@jobs", "node", "instance", "SERVER@batch"}}


def test_a_server_with_its_domain_is_the_same_one(ctx):
    from supagent.light import entities as E

    assert E.short_names(["srv-1.example.com", "srv-2.example.com", "srv-2.lyon.example.com", "10.0.0.7", "srv-3", "7.example.com"]) == {"srv-1.example.com": "srv-1"}


def test_the_same_word_for_other_things_stays_two_kinds(ctx):
    got = kinds(H("field", "JOB", ["EOD_FLASH", "EOD_FINAL", "RISK_RUN"], "batch"), H("label", "job", ["node-exporter", "app-metrics"]),
                H("field", "SERVER", HOSTS, "batch"), H("label", "server", ["lic-01", "lic-02"]))
    assert len(got) == 4 and {"JOB@batch"} in got.values() and {"job"} in got.values() and {"server"} in got.values()


def test_a_few_common_values_do_not_make_one_kind(ctx):
    got = kinds(H("field", "ASSET_CLASS", ["RATES", "CREDIT", "FX", "EQUITY"], "risk"), H("field", "BUSINESS_LINE", ["RATES", "CREDIT", "FX", "TREASURY"], "risk"))
    assert len(got) == 2


def test_each_index_has_its_own_applications(ctx):
    assert list(kinds(H("field", "APPLICATION", ["ALPHA", "BETA"], "a"), H("field", "APPLICATION", ["GAMMA", "DELTA"], "b"))) == ["Applications"]


def test_an_upstream_job_is_a_role_of_the_jobs(ctx):
    from supagent.light import entities as E

    got = E._kinds([H("field", "JOB", ["LOAD", "PRICE", "REPORT"], "batch"), H("field", "UPSTREAM_JOB", ["LOAD", "PRICE"], "batch")])
    assert len(got) == 1 and {h.name: h.role for h in got[0].holders} == {"JOB": "", "UPSTREAM_JOB": "waits for"}


@pytest.mark.parametrize("name", ["STATUS_INFO", "POSITION_DATE", "error_code", "le", "__tenant_id__", "region", "TRADE_ID", "mode", "level", "CRITICALITY"])
def test_what_describes_a_thing_is_no_thing(ctx, name):
    from supagent.light import entities as E

    assert E.describes(name)


@pytest.mark.parametrize("name", ["APPLICATION", "kubernetes.pod_name", "podName", "host.name", "TRADER", "service_name", "job_name"])
def test_what_is_named_is_a_thing(ctx, name):
    from supagent.light import entities as E

    assert name == "host.name" or not E.describes(name)       # (host.name: host_name, a known name)
    assert not E.describes(name)


def test_numbers_dates_and_sentences_are_no_names(ctx):
    from supagent.light import entities as E

    assert list(E._names(["42", "2026-09-24", "12.5", "x", "The job failed after three tries on it", "srv-1", ""])) == ["srv-1"]


def test_a_metric_name_is_never_a_piece_of_a_function(ctx):
    from supagent.light.cards import metric_names

    assert metric_names("max by (pool) (queue_pending)") == ["queue_pending"]
    assert metric_names('100 * (1 - avg by (node) (rate(cpu_seconds_total{mode="idle"}[5m])))') == ["cpu_seconds_total"]


# ---- a played system: metrics and two indices, a dashboard
@pytest.fixture()
def world(ctx, monkeypatch):
    from superset.extensions import db
    from superset.models.core import Database

    from supagent import common as classic
    from supagent import settings
    from supagent.light import agent as A
    from supagent.light import entities as E
    from supagent.light import finder, reading
    from supagent.models import BoardCard, KObject, Setting, Source

    keys = ("light.status_boards", "map.show", "map.hide", "map.kinds")
    pass
    settings.set_value("light.status_boards", ["Grid"])
    db.session.query(BoardCard).delete()
    base = db.session.query(Database).filter(Database.database_name == "map lab").first() or Database(database_name="map lab", sqlalchemy_uri="sqlite://")
    db.session.add(base)
    db.session.flush()
    s = Source(database_id=base.id, database_name="map lab", backend="osagg")
    db.session.add(s)
    db.session.flush()
    sid = s.id
    others = [i for (i,) in db.session.query(KObject.id).filter(KObject.gone_at.is_(None))]      # what other tests left: put aside
    db.session.query(KObject).filter(KObject.id.in_(others)).update({"gone_at": NOW}, synchronize_session=False)

    def add(kind, name, parent=None, **stats):
        db.session.add(KObject(source_id=sid, kind=kind, name=name, parent=parent, stats=stats, description=stats.pop("said", None)))

    apps, pools = ["ALPHA", "BETA", "GAMMA"], [f"POOL_{i:02d}" for i in range(12)]
    add("index", "jobs", time_field="@timestamp", docs=1000, said="One document per job run")
    for f, v in (("APPLICATION", apps), ("POOL", pools), ("NODE", HOSTS), ("STATUS", ["OK", "FAILED"])):
        add("field", f, "jobs", values=v, cardinality=len(v))
    add("index", "batch", time_field="@timestamp", docs=50)
    for f, v in (("JOB", ["LOAD", "PRICE", "REPORT"]), ("UPSTREAM_JOB", ["LOAD", "PRICE"]), ("SERVER", HOSTS[:4]), ("TEAM", ["risk-ops", "grid-ops"])):
        add("field", f, "batch", values=v, cardinality=len(v))
    for m, labels in (("grid_queue", {"pool": pools}), ("cpu_busy", {"node": HOSTS, "mode": ["idle", "user"]})):
        add("metric", m, said=f"What {m} says")
        for lab, v in labels.items():
            add("label", lab, m, values=v, cardinality=len(v))
    db.session.add(BoardCard(system="grafana", board="g", panel="", board_title="Grid", title="Grid", uses=[], spec={}, place=0, link="https://g.example.com/d/g"))
    for i, (t, uses, spec) in enumerate((
            ("Queue by pool", ["metric:grid_queue"], {"queries": [{"expr": "max by (pool) (grid_queue)", "legend": "{{pool}}"}], "unit": "short", "thresholds": ["red from 200"]}),
            ("CPU busy", ["metric:cpu_busy"], {"queries": [{"expr": "avg by (node) (cpu_busy)"}], "unit": "percent"})), 1):
        db.session.add(BoardCard(system="grafana", board="g", panel=str(i), board_title="Grid", title=t, uses=uses, spec=spec, place=i, type="timeseries",
                                 link=f"https://g.example.com/d/g?viewPanel={i}"))
    db.session.add(BoardCard(system="osd", board="k", panel="1", board_title="Jobs", title="Jobs by application", place=1, type="bar",
                             uses=["index:jobs", "field:jobs/APPLICATION"], link="https://k.example.com/k", spec={"index": "jobs", "parts": [
                                 {"metrics": [{"type": "count", "name": "number of documents"}], "buckets": [{"type": "terms", "field": "APPLICATION"}]}], "levels": [[1000, None]]}))
    db.session.commit()
    monkeypatch.setattr(A, "systems", lambda user=None: ["superset", "grafana", "osd"])
    monkeypatch.setattr(A.cards, "ensure", lambda *a, **k: None)
    monkeypatch.setattr(A.LightAgent, "may_open", lambda self, system, board: self.username == "admin")
    monkeypatch.setattr(A.LightAgent, "_llm_answer", lambda *a, **k: pytest.fail("the LLM was called"))
    monkeypatch.setattr(classic, "now", lambda: NOW)
    rows = {("jobs", "APPLICATION"): [("ALPHA", 75.0), ("BETA", 25.0)], ("jobs", "NODE"): [(h, 1.0) for h in HOSTS], ("jobs", "POOL"): [("POOL_03", 9.0), ("POOL_04", 1.0)],
            ("batch", "JOB"): [("PRICE", 5.0)], ("batch", "UPSTREAM_JOB"): [("LOAD", 5.0)], ("batch", "SERVER"): [("srv-001", 5.0)], ("batch", "TEAM"): [("risk-ops", 5.0)]}
    asked = []

    def pair(via, own, other, value, moment):
        asked.append((via.parent, own, value, other))
        return rows.get((via.parent, other), []), False, "documents", f"index {via.parent}, last 24 hours"

    monkeypatch.setattr(E, "_read_pair", pair)
    for x in (finder._STATE,):
        x.update(index=None, checked=0.0)
    E._STATE.update(atlas=None, checked=0.0)
    E._NEAR.clear()
    E._PAIRS.clear()
    reading._READ.clear()
    reading._PAST.clear()
    yield {"asked": asked, "rows": rows, "source": sid}
    for th in threading.enumerate():                          # a source played late: its answer is not for the next test
        if th.name.startswith("supagent-map-"):
            th.join(5)
    db.session.rollback()
    db.session.query(BoardCard).delete()
    db.session.query(KObject).filter(KObject.source_id == sid).delete()
    db.session.query(Source).filter(Source.id == sid).delete()
    db.session.query(KObject).filter(KObject.id.in_(others)).update({"gone_at": None}, synchronize_session=False)
    db.session.query(Setting).filter(Setting.key.in_(keys)).delete(synchronize_session=False)
    db.session.commit()
    E._STATE.update(atlas=None, checked=0.0)
    finder._STATE.update(index=None, checked=0.0)
    E._NEAR.clear()
    E._PAIRS.clear()


def acting(name="admin"):
    from supagent.security import acting_as

    return acting_as(name)


def keep(title, lines):
    """A panel as the chat read it a moment ago."""
    from superset.extensions import db

    from supagent.light import reading
    from supagent.light import window as W
    from supagent.light.reading import Line, Reading, Shared
    from supagent.models import BoardCard

    c = db.session.query(BoardCard).filter(BoardCard.title == title).one()
    r = Reading(system=c.system, board=c.board, board_title=c.board_title, title=title, link=c.link, ident=c.id, lines=[Line(**x) for x in lines])
    w = W.default(NOW)
    reading._READ[reading._key("admin", c, Shared(w, NOW, where={}), True)] = (time.time(), r)


def test_the_map_has_the_kinds_and_their_links_once(world):
    from supagent.light import entities as E

    with acting():
        d = E.overview("admin")
    names = {k["kind"]: k for k in d["kinds"]}
    assert set(names) == {"applications", "pools", "servers", "jobs", "teams"} and names["servers"]["total"] == 40 and names["pools"]["total"] == 12
    said = {(x["a"], x["verb"], x["b"]) for x in d["links"]}
    assert ("applications", "use", "pools") in said and ("pools", "run on", "servers") in said
    assert all(a != b for a, _v, b in said) and len(said) == len(d["links"])
    assert "Applications use pools" in d["text"] and len(d["text"]) < 1500


def test_an_admin_shows_and_hides_a_kind(world):
    from superset.extensions import db

    from supagent import settings
    from supagent.light import entities as E

    assert "modes" not in E.atlas().kinds
    settings.set_value("map.hide", ["TEAM"])
    settings.set_value("map.show", ["mode"])                  # a word that describes, asked for all the same
    db.session.commit()
    again()
    assert "teams" not in E.atlas().kinds and set(E.atlas().kinds["modes"].values) == {"idle", "user"}


def test_one_thing_with_what_it_is_seen_with(world):
    from supagent.light import entities as E

    with acting():
        d = E.about("pools/POOL_03", "admin")
    by = {g["kind"]: g for g in d["groups"]}
    assert [(i["name"], i["share"]) for i in by["applications"]["items"]] == [("ALPHA", 75.0), ("BETA", 25.0)] and by["applications"]["verb"] == "used by"
    assert by["servers"]["all"] and by["servers"]["total"] == 40 and by["servers"]["verb"] == "runs on"
    assert "shared by all" in d["text"] and "ALPHA 75%" in d["text"] and [p["title"] for p in d["panels"]] == ["Queue by pool"]
    assert len(d["text"]) < 900


def test_a_job_waits_for_another_one(world):
    from supagent.light import entities as E

    with acting():
        d = E.about("jobs/PRICE", "admin")
    got = {(g["verb"], g["kind"]): [i["name"] for i in g["items"]] for g in d["groups"]}
    assert got[("waits for", "jobs")] == ["LOAD"] and got[("is awaited by", "jobs")] == ["PRICE"]
    assert ("batch", "UPSTREAM_JOB", "PRICE", "JOB") in world["asked"] and ("belongs to", "teams") in got


def test_a_role_beside_another_kind_claims_no_owner(world):
    from superset.extensions import db

    from supagent.light import entities as E
    from supagent.models import KObject

    db.session.query(KObject).filter(KObject.name == "JOB").delete()      # a report's TEAM beside the job it waits for
    db.session.add(KObject(source_id=world["source"], kind="index", name="runs", stats={}))
    db.session.add(KObject(source_id=world["source"], kind="field", name="JOB", parent="runs", stats={"values": ["LOAD", "PRICE", "REPORT"]}))
    db.session.commit()
    with acting():
        d = E.about("jobs/LOAD", "admin")
    assert {g["verb"] for g in d["groups"] if g["kind"] == "teams"} == {"goes with"}


def test_nothing_unusual_is_said_only_when_every_panel_was_read(world):
    from supagent.light import entities as E

    odd = [{"name": "POOL_03", "value": 40.0, "usual": 5.0, "change": 700.0, "verdict": "high"}]
    with acting():
        assert E.about("pools/POOL_04", "admin")["state"] == ""
        keep("Queue by pool", odd)
        first = E.about("pools/POOL_04", "admin")
        assert first["state"] == "" and E.about("pools/POOL_03", "admin")["state"] in ("unusual", "alert")
        assert "not complete: 1 of 2" in E.overview("admin")["text"]
        keep("CPU busy", [{"name": "srv-001", "value": 20.0, "usual": 20.0, "verdict": "normal"}])
        d = E.overview("admin")
        assert E.about("pools/POOL_04", "admin")["state"] == "normal" and d["read"] == d["panels"] == 2
        assert [x["name"] for x in d["unusual"]] == ["POOL_03"] and "UNUSUAL" in d["text"]


def test_a_source_that_fails_is_said_and_not_kept(world, monkeypatch):
    from supagent.light import entities as E

    def fails(*a):
        raise RuntimeError("the cluster is away")

    monkeypatch.setattr(E, "_read_pair", fails)
    with acting():
        d = E.about("pools/POOL_03", "admin")
        assert all(g["error"] for g in d["groups"]) and "not read" in d["text"] and not E._NEAR


def test_a_slow_source_never_holds_the_page(world, monkeypatch):
    from supagent.light import entities as E

    monkeypatch.setattr(E, "_read_pair", lambda *a: time.sleep(1.5) or ([], False, "", ""))
    with acting():
        t = time.time()
        got = E.near(E.Viewer("admin"), E.atlas().kinds["pools"], "pool_03", seconds=0.3)
    assert time.time() - t < 1.2 and {n.error for n in got} == {"not read in time"} and not E._NEAR


def test_a_user_sees_only_their_databases_and_dashboards(world):
    from supagent.light import docs
    from supagent.light import entities as E

    with acting("alice"):
        assert E.overview("alice")["kinds"] == [] and E.about("pools/POOL_03", "alice") is None and E.about("index:jobs", "alice") is None
        assert E.about("board:grafana:g", "alice") is None and E.find("pool", "alice") == []
        text = docs.markdown(docs.book("alice")[0], "T")
    assert "POOL_03" not in text and "Queue by pool" not in text and "grid_queue" not in text and "map lab" not in text


def test_the_search_finds_values_kinds_metrics_and_dashboards(world):
    from supagent.light import entities as E

    with acting():
        assert E.find("pool_03", "admin")[0]["ref"] == "pools/POOL_03" and E.find("serv", "admin")[0]["ref"] == "servers"
        assert "metric:cpu_busy" in [r["ref"] for r in E.find("cpu", "admin")] and "board:grafana:g" in [r["ref"] for r in E.find("grid", "admin")]
        assert E.find("p", "admin") == [] and E.find("zzzz", "admin") == []
        assert E.about("metric:grid_queue", "admin")["kinds"][0]["kind"] == "pools" and E.about("board:grafana:g", "admin")["panels_total"] == 2
        assert E.about("pools/NOPE", "admin") is None and E.about("nope", "admin") is None


# ---- thousands of servers: the dictionary keeps 20 names of a label, none of a field
@pytest.fixture()
def big(world, monkeypatch):
    from superset.extensions import db

    from supagent.light import names as N
    from supagent.models import KObject, Names

    every = [f"srv-{i:04d}" for i in range(5000)]
    for o in db.session.query(KObject).filter(KObject.source_id == world["source"]):
        if o.name == "node" and o.kind == "label":
            o.stats = {"sample": every[:20], "cardinality": ">=5000"}
        if o.name == "NODE":
            o.stats = {"cardinality": 5012}
        if o.name == "SERVER":
            o.stats = {"values": every[:6], "cardinality": 6}
    db.session.commit()
    read = []

    def of_field(database, index, name, source_id, moment):
        read.append((index, name))
        return every, len(every)

    monkeypatch.setattr(N, "_of_field", of_field)
    yield {**world, "every": every, "read": read}
    db.session.rollback()
    db.session.query(Names).delete()
    db.session.commit()


def again():
    """Thirty seconds later: the map is made again behind the one that is shown (0.16.1)."""
    from supagent.light import entities as E

    E._STATE["checked"] = 0.0
    E.atlas()
    making = E._STATE["thread"]
    if making is not None:
        making.join()


def fresh():
    from supagent.light import entities as E
    from supagent.light import finder

    again()
    finder.index(fresh=True)


def test_five_thousand_servers_are_one_kind_before_their_names_are_read_and_it_is_said(big):
    from supagent.light import entities as E
    from supagent.light import mcp as M

    fresh()
    k = E.atlas().kinds["servers"]
    assert k.total == 5012 and {h.name for h in k.holders} == {"node", "NODE", "SERVER"} and not [x for x in E.atlas().kinds if x.startswith("servers_")]
    with acting():
        assert E.about("servers/srv-4242", "admin") is None and "servers 20 of 5,012" in M.describe("admin", "srv-4242")
        d = E.about("servers", "admin")
        assert d["total"] == 5012 and d["listed"] == 20


def test_every_name_is_read_once_then_found_on_the_map_and_in_the_chat(big):
    import types

    from supagent.light import entities as E
    from supagent.light import finder
    from supagent.light import names as N

    base = types.SimpleNamespace(backend="osagg")
    got = N.read(big["source"], base, time.time() + 60)
    assert got == {"fields": 1, "names": 5000} and big["read"] == [("jobs", "NODE")]
    fresh()
    with acting():
        d = E.about("servers/srv-4242", "admin")
        assert d["title"] == "srv-4242" and ("jobs", "NODE", "srv-4242", "APPLICATION") in big["asked"]
        assert E.find("srv-4242", "admin")[0]["ref"] == "servers/srv-4242" and E.find("srv-1", "admin", 60, "servers")[0]["kind"] == "Servers"
        assert E.unlisted(E.Viewer("admin")) == ""
    assert [p[2] for p in finder.index().places("free space on srv-4242")["srv-4242"]] == ["NODE"]
    N.read(big["source"], base, time.time() + 60)
    from superset.extensions import db

    from supagent.models import Names

    assert db.session.query(Names).count() == 1               # one row, written again


def test_a_list_no_longer_cut_is_forgotten(big):
    import types

    from superset.extensions import db

    from supagent.light import names as N
    from supagent.models import KObject, Names

    base = types.SimpleNamespace(backend="osagg")
    N.read(big["source"], base, time.time() + 60)
    db.session.query(KObject).filter(KObject.source_id == big["source"], KObject.name == "NODE").one().stats = {"values": ["srv-0001", "srv-0002"], "cardinality": 2}
    db.session.commit()
    assert not N.wanted(big["source"])[1] and N.needed(big["source"])
    N.read(big["source"], base, time.time() + 60)
    assert db.session.query(Names).count() == 0


def test_a_field_that_cannot_be_read_does_not_stop_the_others(big, monkeypatch):
    import types

    from superset.extensions import db

    from supagent.light import names as N
    from supagent.models import KObject

    db.session.add(KObject(source_id=big["source"], kind="field", name="POD", parent="jobs", stats={"cardinality": 20000}))
    db.session.commit()

    def of_field(database, index, name, source_id, moment):
        if name == "NODE":
            raise RuntimeError("too many buckets")
        return ["pod-1", "pod-2"], 20000

    monkeypatch.setattr(N, "_of_field", of_field)
    got = N.read(big["source"], types.SimpleNamespace(backend="osagg"), time.time() + 60)
    assert got["errors"] == 1 and "too many buckets" in got["last_error"] and got["names"] == 2


def test_the_metrics_are_read_at_the_tools_own_now(world, monkeypatch):
    """A copy of data that ended months ago (agent.now): its labels are learned at that time, not in the empty days since."""
    import datetime as dt
    import types

    import promagg
    from superset.extensions import db

    from supagent import settings, sources

    monkeypatch.setattr(promagg, "connect", lambda **k: types.SimpleNamespace(fixed_now=None))
    base = types.SimpleNamespace(id=0, sqlalchemy_uri_decrypted="promagg://127.0.0.1:9/prometheus", get_extra=lambda: {})
    assert sources._promagg_connection(base).fixed_now is None      # (a real platform: the clock)
    settings.set_value("agent.now", "2026-09-25T06:00:00")
    db.session.commit()
    try:
        assert dt.datetime.fromisoformat(sources._promagg_connection(base).fixed_now) == dt.datetime(2026, 9, 25, 6)
    finally:
        settings.set_value("agent.now", "")
        db.session.commit()


def test_an_id_is_never_read_whole(big):
    from superset.extensions import db

    from supagent.light import names as N
    from supagent.models import KObject

    for f in ("ORDER_ID", "MESSAGE", "TRADER"):
        db.session.add(KObject(source_id=big["source"], kind="field", name=f, parent="jobs", stats={"cardinality": 90000}))
    db.session.commit()
    assert N.wanted(big["source"])[1] == [("jobs", "NODE")]


def test_a_label_asked_with_its_port_is_known_without_it(ctx, monkeypatch):
    from supagent.light import finder
    from supagent.light import names as N

    monkeypatch.setattr(N, "kept", lambda: {("label", 1, "instance", ""): (["alone-1:9100", "alone-2:9100"], 2)})
    ix = finder.Index()
    finder._values(ix, {})
    assert ix.values["alone-1"] == [("label", 1, "instance", "", "alone-1:9100")]


def test_at_least_so_many_is_a_number(ctx):
    from supagent.light import entities as E

    assert [E._number(x) for x in (">=5000", 12, "12", "~30", None, "many")] == [5000, 12, 12, 30, 0, 0]


def test_two_kinds_never_share_a_key(ctx):
    from supagent.light import entities as E

    got = E._kinds([H("field", "NODE", HOSTS, "jobs"), H("label", "servers", ["lic-01", "lic-02"]), H("field", "Kinds", ["a1", "b1"], "x"), H("field", "kinds_", ["zz", "yy"], "y")])
    assert len({k.key for k in got}) == len(got) == 4


# ---- asked in the chat
@pytest.mark.parametrize("q, has", [
    ("What runs on srv-001?", "ALPHA"), ("Which applications use POOL_03?", "Used by **applications**: ALPHA 75%, BETA 25%"),
    ("Quelles applications utilisent POOL_03 ?", "Utilisé par **applications** : ALPHA 75 %, BETA 25 %"),
    ("À quelle équipe appartient le job PRICE ?", "risk-ops"), ("What does PRICE wait for?", "Waits for **jobs**: LOAD"),
    ("How is POOL_03 linked to ALPHA?", "seen together: 75 documents"), ("Who uses POOL_03 the most?", "Used by **applications**: ALPHA 75%, BETA 25%"),
    ("Qui utilise le plus souvent POOL_03 ?", "Utilis\u00e9 par **applications** : ALPHA 75 %")])
def test_a_question_about_links_is_answered_from_the_map(world, q, has):
    from supagent.light import agent as A

    with acting():
        a = A.LightAgent("admin")
        text, trace = a.ask(q)
    assert has in text and "/supagent/map#" in text and a.calls == 0 and trace[0]["args"]["understood"]


@pytest.mark.parametrize("q", ["How many jobs failed on srv-001?", "Any problem on POOL_03?", "memory used on srv-001", "CPU of srv-001 today", "How is production?",
                               "which application uses the most CPU?", "combien de jobs utilisent POOL_03 ?", "what is linked to nothing we know?"])
def test_a_question_about_figures_goes_to_the_dashboards(world, q):
    from supagent.light import linked

    with acting():
        assert linked.answer(q, "admin", False) is None


def test_after_a_link_a_follow_up_is_about_that_thing_or_says_what_it_cannot(world):
    from types import SimpleNamespace

    from supagent.light import agent as A

    def ask(q, *before):
        a = A.LightAgent("admin")
        a.code_only = True
        a.before([SimpleNamespace(role="assistant", steps=t) for t in before])
        return a.ask(q)

    with acting():
        keep("Queue by pool", [{"name": "POOL_03", "value": 40.0, "usual": 5.0, "change": 700.0, "verdict": "high"}, {"name": "POOL_04", "value": 1.0, "usual": 1.0, "verdict": "normal"}])
        keep("CPU busy", [{"name": "srv-001", "value": 20.0, "usual": 20.0, "verdict": "normal"}])
        _status, first = ask("How is production?")
        link, second = ask("Which applications use POOL_03?", first)
        assert "ALPHA" in link
        then, _t = ask("and yesterday?", first, second)
        assert "for POOL_03, yesterday" in then and "23/09 00:00 to 24/09 00:00" in then      # the figures of that thing then, never the older panels
        it, trace = ask("any problem on it?", first, second)
        assert "POOL_03" in json.dumps(trace)


def test_the_map_failing_never_costs_the_answer(world, monkeypatch):
    from supagent.light import agent as A
    from supagent.light import linked

    monkeypatch.setattr(linked, "answer", lambda *a: 1 / 0)
    with acting():
        assert A.LightAgent("admin")._linked("What runs on srv-001?") is None


# ---- the documentation
def test_the_documentation_is_written_from_the_map_and_the_dashboards(world):
    from supagent.light import docs

    with acting():
        sections, about = docs.book("admin")
    text = docs.markdown(sections, "Monitoring")
    assert [s.key for s in sections] == ["glance", "kinds", "dashboards", "indices", "metrics"] and about["dashboards"] == 2 and about["panels"] == 3
    assert "| [Queue by pool](https://g.example.com/d/g?viewPanel=1) | `grid_queue` | `pool` | red from 200 |" in text
    assert "Number of documents in `jobs` | `APPLICATION`" in text and "| `jobs` | One document per job run | 1,000 | @timestamp |" in text
    assert "Wait for each other (read in `batch`)" in text and "label `node`" in text and "field `SERVER` of `batch`" in text


def test_the_documentation_in_word_and_pdf(world):
    from supagent import export as X
    from supagent.light import docs

    with acting():
        doc = docs.document(docs.book("admin")[0], "Monitoring", "admin", NOW)
    assert X.to_pdf(doc)[:5] == b"%PDF-" and X.to_docx(doc)[:2] == b"PK"


# ---- the pages
def test_the_map_pages_and_who_opens_them(world, app):
    from concurrent.futures import ThreadPoolExecutor

    clients = {u: app.test_client() for u in ("admin", "bob", "nobody")}

    def get(user, path):                                      # (a thread of its own: no context, no user left from the test's)
        with ThreadPoolExecutor(1) as one:
            return one.submit(clients[user].get, path).result()

    for u, c in clients.items():
        with ThreadPoolExecutor(1) as one:
            one.submit(login, c, u).result()
    api = "/supagent/api/map"
    assert b'id="atlas"' in get("admin", "/supagent/map").data and get("admin", api).get_json()["kinds"]
    assert get("admin", api + "?ref=pools/POOL_03").get_json()["title"] == "POOL_03" and get("admin", api + "?ref=pools/NO").status_code == 404
    assert get("admin", api + "/find?q=pool").get_json()["found"] and "<table>" in get("admin", api + "/doc").get_json()["sections"][0]["html"]
    assert get("admin", api + "/doc.md").data.startswith(b"# Monitoring") and get("admin", api + "/doc.exe").status_code == 404
    assert get("bob", api).get_json()["kinds"] == [] and get("bob", api + "?ref=pools/POOL_03").status_code == 404
    assert b"POOL_03" not in get("bob", api + "/doc.md").data and get("bob", api + "/find?q=pool").get_json()["found"] == []
    for path in ("", "/find?q=pool", "/doc", "/doc.md"):
        assert get("nobody", api + path).status_code in (401, 403, 404)


# ---- other programs
def test_the_tools_for_other_programs_are_few_short_and_read_only(world, app, monkeypatch):
    import inspect

    from supagent.light import mcp as M

    monkeypatch.setenv("SUPAGENT_MCP_USER", "admin")
    tools = {f.__name__: M.bound(f, app) for f in M.TOOLS}
    assert list(tools) == ["system_map", "find", "describe", "how_linked", "read"]
    assert all("username" not in inspect.signature(t).parameters for t in tools.values())
    assert sum(len(f.__doc__ or "") for f in M.TOOLS) < 1500

    def call(name, **kw):
        return asyncio.run(tools[name](**kw))

    assert "Pools" in call("system_map") and call("find", words="pool_03").startswith("pools/POOL_03") and "ALPHA 75%" in call("describe", ref="pool_03")
    assert "not on the map" in call("describe", ref="POOL_99") and "seen together" in call("how_linked", a="POOL_03", b="ALPHA")
    from superset.extensions import db

    from supagent.models import Report

    before = db.session.query(Report).count()
    for q in ("Send me the production status every day at 8:00", "envoie-moi le rapport de production tous les jours à 8h", "stop my daily report", "drop the table users"):
        said = call("read", question=q)
        assert "drop" in q or "only reads" in said or "ne fait que lire" in said, said
    db.session.rollback()
    assert db.session.query(Report).count() == before         # it only reads, whatever is written
    monkeypatch.setenv("SUPAGENT_MCP_USER", "alice")          # the service user's own rights
    assert "POOL" not in call("find", words="pool_03").replace("pool_03", "")
    monkeypatch.setenv("SUPAGENT_MCP_USER", "no such user")
    assert call("system_map").startswith("Not allowed")


def test_a_long_answer_is_cut_at_a_line_and_says_so(ctx):
    from supagent.light import mcp as M

    got = M.cut("\n".join(f"line {i} " + "x" * 50 for i in range(200)))
    assert len(got) <= M.MOST and got.endswith("(cut: ask for one thing at a time)") and M.cut(" short ") == "short"


def test_a_caller_without_the_token_is_refused(ctx):
    from supagent.light import mcp as M

    reached, sent = [], []

    async def inner(scope, receive, send):
        reached.append(scope["path"])

    async def send(m):
        sent.append(m)

    guard = M.NeedsToken(inner, "secret")
    for head in ([], [(b"authorization", b"Bearer other")], [(b"authorization", b"secret")]):
        asyncio.run(guard({"type": "http", "path": "/mcp", "headers": head}, None, send))
    assert not reached and [m["status"] for m in sent if "status" in m] == [401, 401, 401] and b"secret" not in json.dumps([str(m) for m in sent]).encode()
    asyncio.run(guard({"type": "http", "path": "/mcp", "headers": [(b"authorization", b"Bearer secret")]}, None, send))
    assert reached == ["/mcp"]


def test_the_service_is_not_opened_to_the_network_without_a_token(app, monkeypatch):
    monkeypatch.setenv("SUPAGENT_MCP_USER", "admin")
    pytest.importorskip("fastmcp")
    from supagent.cli import supagent

    r = app.test_cli_runner().invoke(supagent, ["mcp", "--host", "0.0.0.0"])
    assert r.exit_code != 0 and "mcp.token" in r.output
