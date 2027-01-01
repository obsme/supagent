"""A first installation on a platform, whole and offline: the real drivers and databases of Superset, the dashboards of Grafana,
the learning of the light mode, then questions. tests/platform_played.py answers."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import random
import time
import types

import osagg.metadata
import promagg.dbapi
import pytest

import played
from platform_played import Platform, PromQL
from test_light_mode import Talk, _set

NOW = dt.datetime(2026, 12, 23, 10, 0)
PODS = [f"checkout-{i:04d}" for i in range(1300)]
STOPPED = dt.datetime(2026, 12, 21, 3, tzinfo=dt.timezone.utc).timestamp()
TODAY = dt.datetime(2026, 12, 22, 10, tzinfo=dt.timezone.utc).timestamp()
APPS = ["checkout", "billing", "search", "login"]


def wave(ls, t):
    return 50 + 10 * math.sin(t / 7000) + len(ls.get("instance", ""))


def counter(ls, t):
    return max(0.0, (t - 1.78e9) * (0.5 + 0.1 * APPS.index(ls.get("app", "checkout"))) * (0.1 if ls.get("code") == "500" else 1))


def metrics(extra=0):
    hosts = [f"srv-{i}:9100" for i in range(1, 41)]
    out = {
        "http_requests_total": {"type": "counter", "help": "Requests served.", "series": [{"app": a, "code": c} for a in APPS for c in ("200", "500")], "at": counter},
        "node_load1": {"type": "gauge", "help": "1m load average.", "series": [{"instance": h, "job": "node"} for h in hosts], "at": wave},
        "pod_memory_bytes": {"type": "gauge", "help": "Memory of a pod.", "unit": "bytes", "series": [{"pod": p, "app": "checkout"} for p in PODS], "at": lambda ls, t: 1e8 + int(ls["pod"][-4:]) * 1e5},
        "http_request_seconds_bucket": {"series": [{"app": a, "le": le} for a in APPS for le in ("0.1", "0.5", "1", "+Inf")], "at": lambda ls, t: counter({"app": ls["app"]}, t) * {"0.1": 0.5, "0.5": 0.9, "1": 0.99, "+Inf": 1.0}[ls["le"]]},
        "http_request_seconds_count": {"series": [{"app": a} for a in APPS], "at": counter}, "http_request_seconds_sum": {"series": [{"app": a} for a in APPS], "at": lambda ls, t: counter(ls, t) * 0.2},
    }
    out["nginx_requests"] = {"series": [{"instance": h} for h in hosts[:3]], "at": counter}                  # no metadata: a dashboard's rate() says it counts
    out["db_connections_count"] = {"series": [{"db": "orders"}], "at": lambda ls, t: 20 + 5 * math.sin(t / 900)}      # ... and that this one is a level
    out["node_cpu_seconds_total"] = {"type": "counter", "unit": "seconds", "series": [{"instance": h, "mode": m} for h in hosts[:4] for m in ("idle", "user")],
                                     "at": lambda ls, t: (t - 1.78e9) * (0.75 if ls["mode"] == "idle" else 0.25)}
    out["net_bytes_total"] = {"type": "counter", "unit": "bytes", "series": [{"instance": h} for h in hosts[:4]], "at": lambda ls, t: (t - 1.78e9) * 1000}
    out["nightly_export_rows"] = {"type": "gauge", "series": [{"job": "export"}], "at": lambda ls, t: 500.0 if t < STOPPED else None}
    out["young_gauge"] = {"type": "gauge", "series": [{"instance": "srv-1:9100"}], "at": lambda ls, t: (90.0 if t > TODAY else 10.0) if t > TODAY - 9 * 86400 else None}
    out.update({f"team{i % 40}_thing{i}_total": {"type": "counter", "series": [{"instance": hosts[i % 40]}], "at": lambda ls, t: t} for i in range(extra)})
    return out


def logs(days=14, per_day=120):
    rng, held = random.Random(4), {}
    for d in range(days):
        day = NOW - dt.timedelta(days=d)
        held[f"logs-shop-{day:%Y.%m.%d}"] = [{
            "@timestamp": (day.replace(hour=0) + dt.timedelta(minutes=rng.randrange(1440 if d else 590))).strftime("%Y-%m-%dT%H:%M:%SZ"), "app": APPS[i % 4], "level": "ERROR" if i % 10 == 0 else "INFO",
            "host": f"srv-{i % 40 + 1}", "duration_ms": 100 + i} for i in range(per_day)]
    return held


@pytest.fixture(scope="module")
def patch():
    with pytest.MonkeyPatch.context() as m:
        yield m


@pytest.fixture(scope="module")
def platform(app, own_tables, patch):
    """build(metrics=, indices=...) -> the server, its two databases known to Superset; the light mode on, at NOW."""
    from superset.extensions import db

    made = []

    def build(**kw):
        p = Platform(**kw)
        made.append((p, p.databases()))
        return p

    with app.app_context():
        _set(agent__now=NOW.isoformat(sep=' '), light__kibana=False, grafana__mcp_url='http://g/mcp', learn__databases=['played-metrics', 'played-logs'], light__status_boards=['Shop overview'], light__meaning=False)
        yield build
        from superset.models.core import Database

        for p, ids in made:
            p.close()
            db.session.query(Database).filter(Database.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()


def boards(n=0):
    out = {"shop": {"title": "Shop overview", "panels": [
        played.panel(1, "Requests", 'sum by (app) (rate(http_requests_total[5m]))'), played.panel(2, "Load of the servers", "node_load1"),
        played.panel(3, "Slow requests", "histogram_quantile(0.95, sum by (le) (rate(http_request_seconds_bucket[5m])))", fieldConfig={"defaults": {"unit": "s"}}),
        played.panel(5, "Memory of the pods", "sum(pod_memory_bytes)"), played.panel(6, "Web servers", "sum(rate(nginx_requests[5m]))"), played.panel(7, "Connections", "db_connections_count"),
        played.panel(8, "Export", "nightly_export_rows")]}}
    for i in range(n):
        out[f"t{i}"] = {"title": f"Team {i}", "panels": [played.panel(k, f"Thing {i * 10 + k}", f"rate(team{(i * 10 + k) % 40}_thing{i * 10 + k}_total[5m])") for k in range(10)]}
    return out


def grafana(platform, monkeypatch, n=0, **kw):
    def values(expr, when):
        return PromQL(platform.metrics.select, expr).at(when.replace(tzinfo=dt.timezone.utc).timestamp())

    return played.Grafana(boards(n), values, **kw).install(monkeypatch)


def kibana(monkeypatch):
    from supagent import osd as O

    state = {"type": "histogram", "aggs": [{"id": "1", "type": "count", "schema": "metric"}, {"id": "2", "type": "terms", "schema": "segment", "params": {"field": "app", "size": 5}}]}
    every = {"dashboards": [{"type": "dashboard", "id": "d1", "updated_at": "2026-09-01T00:00:00Z", "attributes": {"title": "Logs of the shop", "panelsJSON": json.dumps([{"type": "visualization", "id": "v1"}])}}],
             "visualizations": {"v1": {"type": "visualization", "id": "v1", "attributes": {"title": "Lines per app", "visState": json.dumps(state)}, "references": [{"name": "i", "type": "index-pattern", "id": "ip"}]}},
             "searches": {}, "patterns": {"ip": {"title": "logs-*", "time": "@timestamp"}}, "at": 0}
    monkeypatch.setattr(O, "everything", lambda cached=True: every)
    monkeypatch.setattr(O, "configured", lambda: True)
    _set(light__kibana=True)


def learn(databases=None):
    from superset.extensions import db

    from supagent.knowledge.learner import run_learning
    from supagent.models import Run

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()                                                               # (the driver keeps the names five minutes)
    row = db.session.get(Run, run_learning("manual", databases)["run"])
    return row, {(s["step"], s.get("database")): s for s in row.stats["steps"]}


def obj(kind, name, parent=None):
    from superset.extensions import db

    from supagent.models import KObject

    q = db.session.query(KObject).filter_by(kind=kind, name=name)
    return (q.filter_by(parent=parent) if parent else q).one()


@pytest.fixture(scope="module")
def learned(platform, patch):
    """The platform after its first learning."""
    p = platform(metrics=metrics(300), indices=logs())
    grafana(p, patch, 5)
    kibana(patch)
    p.row, p.steps = learn()
    return p


NAMES, MORE = "names, types and units", "details: labels, fields and values"


def test_a_first_learning(learned):
    from superset.extensions import db

    from supagent.models import KObject

    p, steps = learned, learned.steps
    assert p.row.status == "done", [s for s in p.row.stats["steps"] if s.get("error") or s.get("errors")]
    assert steps[("dashboards of Grafana", None)]["dashboards"] == 6 and steps[("dashboards of Kibana", None)]["panels"] == 1
    assert steps[(NAMES, "played-metrics")]["metrics"] == 312 and steps[(NAMES, "played-logs")]["indices"] == 1
    assert steps[(MORE, "played-metrics")]["requests"] <= 16                                   # 300 metrics: by lots, not one by one
    m = obj("metric", "node_load1")
    assert m.metric_type == "gauge" and m.stats["series"] == 40 and m.stats["labels"] == ["instance", "job"]
    assert obj("metric", "nginx_requests").metric_type == "counter" and obj("metric", "db_connections_count").metric_type == "gauge"
    assert obj("metric", "http_request_seconds_count").metric_type == "summary"
    stopped = obj("metric", "nightly_export_rows").stats
    assert stopped["series"] == 0 and stopped["labels"] == ["job"] and "note" not in stopped
    assert {o.name for o in db.session.query(KObject).filter_by(kind="field")} == {"@timestamp", "app", "level", "host", "duration_ms"}
    index = obj("index", "logs-shop-*").stats
    assert index["time_field"] == "@timestamp" and index["docs"] == 14 * 120
    assert obj("field", "level").stats["values"] == ["ERROR", "INFO"]


def test_every_name_of_the_things_is_kept(learned):
    from supagent.light import names

    kept = {(k[0], k[2]): v for k, v in names.kept().items()}
    held, total = kept[("label", "pod")]
    assert total == 1300 and len(held) == 1300 and ("field", "host") not in kept               # (its 40 names are whole in the dictionary)


def ask(q, *said, earlier=()):
    from supagent.light import agent as A

    from supagent.security import acting_as

    with acting_as("admin"):
        a = A.LightAgent("admin", llm=Talk(*said) if said else Talk(RuntimeError("no LLM")))
        a.earlier = list(earlier)
        out = a.ask(q)
        a.close()
    return out


def read(kind, name, by=None, agg=None, where=None, window=None):
    from supagent.light import measures
    from supagent.light import window as W
    from supagent.light.reading import Shared

    w = W.read(window, NOW, False) if window else W.default(NOW)
    return measures.read_named("admin", [(obj(kind, name).id, by or [], agg)], Shared(w, NOW, where=where or {}), 30)[0]


@pytest.mark.parametrize("name, kw, title, unit, value", [
    ("node_load1", {}, "node_load1, avg by instance", None, None),
    ("node_load1", {"where": {"instance": "srv-3:9100"}}, "node_load1", None, None),
    ("node_load1", {"where": {"host": "srv-3"}}, "node_load1", None, None),                          # the server under another name of the label
    ("node_load1", {"agg": "max"}, "node_load1, max by instance", None, None),
    ("http_requests_total", {}, "http_requests_total, total over the period", None, None),
    ("http_requests_total", {"by": ["app"]}, "http_requests_total, total over the period by app", None, None),
    ("net_bytes_total", {"where": {"instance": "srv-1:9100"}}, "net_bytes_total, per second", "binBps", 1000),
    ("node_cpu_seconds_total", {}, "node_cpu_seconds_total, CPU busy", "percentunit", 0.25),
    ("http_request_seconds_bucket", {}, "http_request_seconds, 95th percentile by app", "s", None),
    ("team3_thing3_total", {}, "team3_thing3_total, total over the period", None, 86400)])
def test_a_metric_read_as_its_type_says(learned, name, kw, title, unit, value):
    r = read("metric", name, **kw)
    assert r.status == "ok" and r.title == title and r.unit == unit and r.lines and r.compared, (r.status, r.reason, r.title, r.unit)
    if value:
        assert r.lines[0].value == pytest.approx(value, rel=0.1)
    if kw.get("by"):
        assert {x.name for x in r.lines} == set(APPS)


def test_a_metric_with_a_label_too_large_to_be_listed_is_read(learned, monkeypatch):
    """(0.15.1) "at least 200 values": the learning writes ">=200", and the reading said "invalid literal for int()"."""
    from superset.extensions import db

    from supagent.light import measures
    from supagent.models import KObject

    before = {o.id: o.stats for o in db.session.query(KObject).filter_by(kind="label", parent="node_load1")}
    assert before
    try:
        for o in db.session.query(KObject).filter(KObject.id.in_(before)):
            o.stats = {**(o.stats or {}), "cardinality": ">=200", "partial": True}
        db.session.commit()
        for kw in ({}, {"by": ["instance"]}, {"where": {"instance": "srv-3:9100"}}, {"where": {"host": "srv-3"}}):
            r = read("metric", "node_load1", **kw)
            assert r.status == "ok" and r.lines and r.compared, (kw, r.status, r.reason)
        assert set(measures._labels_of(obj("metric", "node_load1")).values()) == {200}
        monkeypatch.setattr(measures, "_labels_of", lambda o: 1 / 0)
        r = read("metric", "node_load1")
        assert r.status == "error" and r.title == "node_load1"             # its name, and not its number in the dictionary
    finally:
        db.session.rollback()
        for o in db.session.query(KObject).filter(KObject.id.in_(before)):
            o.stats = before[o.id]
        db.session.commit()


def test_a_metric_is_split_by_who_it_is(ctx):
    from supagent.light.measures import _split

    assert _split({"cpu": 2, "mode": 4, "region": 4, "node": 200, "__tenant_id__": 2, "job": 1}, 6400) == ["region"]
    assert _split({"cpu": 2, "node": 200}, 400) == ["cpu"] and _split({"node": 200}, 200) == [] and _split({"cpu": 2, "app": 9, "region": 3}, 900) == ["app"]


def test_the_modes_of_a_cpu_are_its_own_when_asked(learned):
    r = read("metric", "node_cpu_seconds_total", by=["mode"])
    assert r.status == "ok" and "CPU busy" not in r.title and r.title.endswith("by mode") and "idle" in {x.name for x in r.lines}


def test_what_a_metric_does_not_have_is_said(learned):
    r = read("metric", "node_load1", where={"color": "red"}, by=["shape"])
    assert "for all, not only red: it has no color" in r.title and "it has no shape to split by" in r.title
    r = read("metric", "node_load1", where={"instance": "srv-999:9100"})
    assert r.status in ("empty", "ok") and "srv-999" in (r.reason or r.title)
    r = read("metric", "nightly_export_rows", window="last 3 hours")
    assert r.status == "stale" or r.state in ("stale", "unknown")


def test_a_server_that_keeps_nine_days_is_compared_with_the_days_before(learned):
    r = read("metric", "young_gauge")
    assert r.against == "days" and r.lines[0].value == pytest.approx(90, rel=0.05) and r.lines[0].usual == pytest.approx(10, rel=0.05) and r.state != "normal"


@pytest.mark.parametrize("name, kind, kw, title, value", [
    ("logs-shop-*", "index", {}, "documents in logs-shop-*", None),
    ("logs-shop-*", "index", {"by": ["app"]}, "documents in logs-shop-* by app", None),
    ("level", "field", {}, "documents in logs-shop-* by level", None),
    ("duration_ms", "field", {}, "average of duration_ms in logs-shop-*", None),
    ("duration_ms", "field", {"agg": "max", "where": {"app": "billing"}}, "maximum of duration_ms in logs-shop-* where app = billing", None),
    ("duration_ms", "field", {"agg": "sum"}, "sum of duration_ms in logs-shop-*", None),
    ("duration_ms", "field", {"agg": "count"}, "documents in logs-shop-*", None),
    ("host", "field", {"agg": "distinct"}, "distinct host in logs-shop-*", 40),
    ("level", "field", {"where": {"node": "srv-3"}}, "documents in logs-shop-* where host = srv-3 by level", None)])
def test_a_field_or_an_index_read_over_the_period(learned, name, kind, kw, title, value):
    r = read(kind, name, **kw)
    assert r.status == "ok" and r.title == title and r.lines, (r.status, r.reason, r.title)
    if value:
        assert r.lines[0].value == pytest.approx(value, abs=3)
    r = read(kind, name, **{**kw, "where": {**kw.get("where", {}), "level": "NOPE"}})
    assert "level = NOPE" in (r.reason or "") + r.title


def test_a_percentile_of_a_field(learned):
    r = read("field", "duration_ms", agg="p95")
    assert r.title == "95th percentile of duration_ms in logs-shop-*" and r.status in ("ok", "error"), r.reason


def test_questions_on_the_learned_platform(learned):
    answer, _t = ask("How is production?")
    assert "Shop overview" in answer and "need" in answer or "normal" in answer
    answer, trace = ask("http_requests_total by app yesterday")
    assert "http_requests_total" in answer and trace[-1]["status"] == "done"
    answer, _t = ask("checkout-1123")                                                             # a pod, known by the list of all names
    assert "Memory of the pods" in answer and "212,300,000" in answer, answer                        # the sum of all of them, made this one's


@pytest.mark.parametrize("q", ["analyse Load of the servers on srv-3", "analyse load of the servers for SRV-3 yesterday", "node_load1 on srv-3", "analyse srv-3:9100", "What is wrong with srv-3?"])
def test_a_server_is_found_under_each_of_its_names(learned, q):
    """`host = srv-3` in the logs, `instance = "srv-3:9100"` in the metrics: one server, and the figures of no other one."""
    answer, _t = ask(q)
    assert "srv-3" in answer.lower() and not __import__("re").search(r"srv-(?!3\b)\d+", answer), answer
    assert "61." in answer or "60." in answer or "node_load1" in answer or "Load of the servers" in answer, answer


def test_a_panel_that_adds_up_every_server_gives_the_part_of_one(learned):
    from supagent.light.same import Asked

    a = Asked({"host": "srv-3"})
    said, rest = a.expr('sum(rate(nginx_requests[5m])) / sum by (app) (rate(http_requests_total{code="500"}[5m]))')
    assert said == 'sum(rate(nginx_requests{instance=~"(?i:srv\\\\-3([.][a-z0-9.-]+)?)(:[0-9]+)?"}[5m])) / sum by (app) (rate(http_requests_total{code="500"}[5m]))' and rest == {}
    said, rest = a.expr("db_connections_count")
    assert said == "db_connections_count" and rest == {"host": "srv-3"}
    answer, _t = ask("Analyse Web servers of srv-2")
    whole, _t = ask("Analyse Web servers")
    assert "Web servers" in answer and answer.split("on average")[0] != whole.split("on average")[0]
    answer, _t = ask("Analyse Connections of srv-3")
    assert "Not limited to srv-3, nothing in this panel says which one it is: Connections." in answer, answer
    answer, _t = ask("What is wrong with srv-3?")
    assert "Connections" not in answer and "Logs of the shop" in answer and "Load of the servers, srv-3:9100" in answer and "No data" not in answer, answer


# ---- the tools for other programs, on the played platform
def test_other_programs_read_the_platform(learned, app, monkeypatch):
    import asyncio

    from supagent.light import mcp as M

    monkeypatch.setenv("SUPAGENT_MCP_USER", "admin")

    def call(fn, **kw):
        return asyncio.run(M.bound(fn, app)(**kw))

    said = call(M.system_map)
    assert "Servers" in said and len(said) < 3000
    assert "srv-3" in call(M.find, words="srv-3") and call(M.find, words="nothing-like-it") == 'Nothing named "nothing-like-it".'
    assert "srv-3" in call(M.describe, ref="srv-3") and "not on the map" in call(M.describe, ref="  ")
    assert "not on the map" in call(M.how_linked, a="srv-3", b="nothing-like-it")
    said = call(M.read, question="Load of the servers on srv-3")
    assert "Load (1 minute) (srv-3)" in said and "**60.0**" in said      # (0.21.0) the ready figure of the servers
    monkeypatch.setattr(M, "read", lambda username, question: 1 / 0)
    assert call(M.read, question="x").startswith("Not read: ")


def test_what_is_read_in_detail(learned):
    """What a dashboard shows and what a ready figure reads, always; the others while there is room, those never read before the ones read long ago."""
    from supagent.light import learning

    sid = obj("metric", "node_load1").source_id
    names, always = learning.to_detail(sid, "metric")
    assert {"node_load1", "node_cpu_seconds_total", "nginx_requests"} <= set(names[:always]) and always < 60 and len(names) == learning.OTHERS["metric"]
    never = {n for n in obj_names("metric") if not (obj("metric", n).stats or {}).get("profiled_on")}
    assert 0 < len(never) < 50 and never <= set(names[always:always + len(never)])


def obj_names(kind):
    from superset.extensions import db

    from supagent.models import KObject

    return [n for (n,) in db.session.query(KObject.name).filter(KObject.kind == kind, KObject.gone_at.is_(None))]


def test_the_page_of_a_metric_no_dashboard_shows(learned):
    """Only its name was learned: its labels are asked to the source, those of its family that a panel shows are named."""
    from superset.extensions import db

    from supagent.models import KObject

    for o in db.session.query(KObject).filter(KObject.kind == "label", KObject.parent == "node_cpu_seconds_total"):
        db.session.delete(o)
    db.session.commit()
    from supagent.light import entities as E
    from supagent.security import acting_as

    with acting_as("admin"):
        E.atlas(True)
        d = E.about("metric:node_cpu_seconds_total", "admin")
        assert d["panels"] == [] and [(k["kind"], k["by"]) for k in d["kinds"]] == [("servers", "instance")], d["kinds"]
        d = E.about("metric:http_request_seconds_sum", "admin")
        assert [x["name"] for x in d["near"]] == ["http_request_seconds_bucket"] and "of the same family: http_request_seconds_bucket (Slow requests)" in d["text"], d["near"]
        assert E.about("metric:node_load1", "admin")["near"] == []                              # (a dashboard shows it)
        learned.refuse = lambda path, body: (503, "down")
        try:
            assert E.about("metric:node_cpu_seconds_total", "admin")["kinds"] == []
        finally:
            learned.refuse = None


def test_everything_is_checked_and_what_is_missing_is_said(learned, app, monkeypatch):
    """The first thing after an installation: each source asked, a panel computed, what to do."""
    from flask import g

    from supagent import llm, osd, workers
    from supagent.light import ready
    from supagent.light.agent import LightAgent

    from conftest import login

    monkeypatch.setattr(llm, "LLM", lambda *a, **k: types.SimpleNamespace(model="played-model", chat=lambda *a, **k: {"content": "OK"}))
    monkeypatch.setattr(osd, "check", lambda: {"ok": True, "said": "it answers"})
    monkeypatch.setattr(workers, "live_workers", lambda fresh=False: [{"node": "w1"}])
    from supagent.light import reports

    reports.seen()

    def lines():
        got = ready.check("admin", 20)
        return {x.name: x for x in got}, got

    by, every = lines()
    assert by["Grafana"].state == "ok" and "6 dashboards read" in by["Grafana"].said and "computed:" in by["Grafana"].said, by["Grafana"]
    assert by["Kibana"].state == "ok" and "computed:" in by["Kibana"].said, by["Kibana"]
    assert by["played-metrics"].state == by["played-logs"].state == "ok" and "312 metrics known, learned less than an hour ago" in by["played-metrics"].said
    assert by["LLM"].said.startswith("played-model answers in") and by["Map"].state == "ok" and "40 servers" in by["Map"].said
    assert by["Background work"].state == "ok" and by["Production"].said == '"How is production?" reads Shop overview' and by["Version"].state == "ok", by
    assert ready.summary([x for x in every if x.state in ("ok", "off")]) == "Everything is ready."
    c = app.test_client()
    login(c, "admin")
    said = c.post("/supagent/admin/api/check").get_json()
    assert {x["name"] for x in said["lines"]} >= {"Grafana", "LLM", "Map"} and said["summary"]
    for key in ("_login_user", "user"):                     # (the test's context holds g open)
        if hasattr(g, key):
            delattr(g, key)
    c = app.test_client()
    login(c, "alice")
    assert c.post("/supagent/admin/api/check").status_code in (403, 404)

    # what is wrong, each on its own line
    monkeypatch.setattr(llm, "LLM", lambda *a, **k: types.SimpleNamespace(model="m", chat=lambda *a, **k: (_ for _ in ()).throw(ConnectionError("refused"))))
    monkeypatch.setattr(workers, "live_workers", lambda fresh=False: [])
    monkeypatch.setattr(LightAgent, "_status_boards", lambda self, only=None: [])
    learned.refuse = lambda path, body: (503, "the store restarts")
    try:
        by, every = lines()
    finally:
        learned.refuse = None
    assert by["LLM"].state == "bad" and "Test the LLM" in by["LLM"].do and by["Background work"].state == "bad" and by["Production"].state == "bad"
    assert by["played-metrics"].state == "bad" and "known from before" in by["played-metrics"].said, by["played-metrics"]
    said = ready.text(every)
    assert "To look at" not in said or ". To look at: " in said
    assert "[BAD ] LLM: it does not answer" in said and "       -> Settings, LLM" in said and "To correct: played-metrics" in said, said



def test_a_second_learning_asks_almost_nothing_and_sees_what_left(learned):
    from superset.extensions import db

    from supagent.models import KObject

    held = learned.metrics.held
    gone = {n: held.pop(n) for n in [n for n in held if n.startswith("team1_")]}
    held["brand_new_total"] = {"type": "counter", "series": [{"app": "billing"}], "at": counter}
    old, learned.indices = dict(learned.indices), learned.indices
    learned.indices.clear()
    learned.indices.update({f"orders-{i}x": [{"@timestamp": "2026-12-23T08:00:00Z", "x" * 600: 1, "n": i}] for i in range(3)})
    try:
        _row, steps = learn()
        assert steps[(NAMES, "played-metrics")]["gone"] == len(gone) and steps[(NAMES, "played-metrics")]["new"] == 1
        assert steps[(NAMES, "played-logs")]["gone"] == 1 + 5                                     # the index, and its fields with it
        assert obj("metric", "team1_thing1_total").gone_at is not None
        _row, steps = learn()                                                                     # a name longer than the table's: not new at each run
        assert steps[(NAMES, "played-logs")]["new"] == 0 and "error" not in steps[(NAMES, "played-logs")]
        assert db.session.query(KObject).filter(KObject.kind == "field", KObject.name.like("xxx%")).count() == 3
    finally:
        held.update(gone)
        held.pop("brand_new_total")
        learned.indices.clear()
        learned.indices.update(old)
    _row, steps = learn()
    assert steps[(NAMES, "played-metrics")]["back"] == len(gone) and obj("metric", "team1_thing1_total").gone_at is None and obj("field", "level").gone_at is None


def test_a_source_that_does_not_answer_and_no_time_left(learned, monkeypatch):
    from supagent.knowledge import learner
    from supagent.light import learning as L

    monkeypatch.setattr("promagg.client.BUSY_RETRY_DELAYS", ())
    learned.refuse = lambda path, body: (503, "the gateway is down") if path.startswith("/api/v1/") else None
    try:
        row, steps = learn()
    finally:
        learned.refuse = None
    assert row.status == "partial" and "503" in steps[(NAMES, "played-metrics")]["error"] and "error" not in steps[(NAMES, "played-logs")]
    assert obj("metric", "node_load1").gone_at is None                                              # nothing lost for it
    learned.refuse = lambda path, body: (500, "no metadata here") if path.endswith("/metadata") else None
    try:
        _row, steps = learn(["played-metrics"])
    finally:
        learned.refuse = None
    assert steps[(NAMES, "played-metrics")]["metrics"] == 312 and ("dashboards of Grafana", None) not in steps
    real = L.time.time

    class Late:                                                                                   # the clock past the run's end after the names
        time = staticmethod(lambda: real() + (7200 if "names" in seen else 0))

    seen = set()
    names = L.metric_names
    monkeypatch.setattr(L, "metric_names", lambda *a: (names(*a), seen.add("names"))[0])
    monkeypatch.setattr(L, "time", Late)
    _row, steps = learn(["played-metrics"])
    assert "no time left" in steps[(MORE, "played-metrics")]["note"] and learner.running_run() is None


def test_more_names_than_kept_the_shown_ones_first(learned):
    _set(learn__max_objects=60)
    try:
        _row, steps = learn(["played-metrics"])
        assert steps[(NAMES, "played-metrics")]["left_out"] == 252 and steps[(NAMES, "played-metrics")]["metrics"] == 60
        assert obj("metric", "node_load1").gone_at is None
    finally:
        _set(learn__max_objects=None)


def test_a_database_that_is_not_there_is_said(learned):
    row, _s = learn(["no-such-database"])
    assert "no-such-database" in json.dumps(row.stats["skipped"]) and "no osagg or promagg database" in row.stats["note"]


# ---- the size of a big platform
def test_a_thousand_dashboards_a_hundred_thousand_metrics(platform, monkeypatch):
    """300 dashboards of which 20 fail and one is malformed, 30,000 metrics, 3,000 of them shown, a panel of 1,000 series, 3,000 indices of
    14 days: learned in one run, then asked. (BIG=1000: 1,000 dashboards, 100,000 metrics, 10,000 shown, 5,000 series.)"""
    from superset.extensions import db

    from supagent import views
    from supagent.models import BoardCard, KObject

    for m in (BoardCard, KObject):
        db.session.query(m).delete()
    db.session.commit()
    n = int(os.environ.get("BIG") or 300)
    held = metrics(100 * n)
    held["pod_restarts_total"] = {"type": "counter", "series": [{"pod": f"pod-{i:05d}"} for i in range(5000 if n > 300 else 1000)], "at": lambda ls, t: 900.0 if ls["pod"] == "pod-00042" and t > TODAY + 3600 * 12 else 10.0}
    days = [NOW - dt.timedelta(days=d) for d in range(14)]
    p = platform(metrics=held, mappings={f"app{i}-logs-{d:%Y.%m.%d}": {"@timestamp": {"type": "date"}, "msg": {"type": "text"}, "code": {"type": "keyword"}} for i in range(215) for d in days}, indices=logs())
    g = grafana(p, monkeypatch, n)
    g.boards["shop"]["panels"].append(played.panel(9, "Restarts", "pod_restarts_total"))
    g.boards["t7"]["panels"][3] = {"id": "odd", "title": {"no": "text"}, "type": 5, "targets": "none"}
    g.broken.update({f"t{i}": "HTTP 500: internal error" for i in range(100, 120)})
    kibana(monkeypatch)
    _set(learn__max_requests_per_minute=60_000, light__read_seconds=90)                 # (180 by default: 400 requests take a little more than two minutes)
    t0 = time.time()
    try:
        row, steps = learn()
    finally:
        _set(learn__max_requests_per_minute=None)
    took = time.time() - t0
    boards_ = steps[("dashboards of Grafana", None)]
    assert boards_["dashboards"] == n - 19 and boards_["failed"] == 20 and "internal error" in boards_["why"], boards_
    assert steps[(NAMES, "played-metrics")]["metrics"] == 100 * n + 13 and steps[(NAMES, "played-logs")]["indices"] == 216
    more = steps[(MORE, "played-metrics")]
    assert more["always read"] > 9.3 * n and more["profiled"] == more["always read"] + more.get("others", 0) and more["requests"] < 0.45 * n, more
    assert took < 0.3 * n, took                               # (0.22.0) (0.2 before: 60 indices that no dashboard shows are read too, and 60 is much beside the 216 of this platform; the number does not grow with it)
    state = {x["system"]: x for x in views._boards_state()["systems"]}["grafana"]
    assert state["failed"] == 20 and state["listed"] == n + 1 and state["dashboards"] == n - 19 and not state["reading"]
    t0 = time.time()
    answer, _t = ask("How is production?")
    assert "1 of 7 figures needs attention**, last 24 hours." in answer and "**Restarts, pod-00042**" in answer and "10" in answer and time.time() - t0 < 30, answer      # one pod among thousands
    print(f"learned in {took:.0f} s with {more['requests']} requests for {more['profiled']} metrics; answered in {time.time() - t0:.1f} s", steps)


def test_production_at_a_glance(learned, app, monkeypatch):
    """The empty chat: the state and the few unusual things, from what the page made ready; nothing is read for it."""
    from flask import g

    from supagent.light import agent as A, glance as G, reading as R
    from supagent.models import Setting  # noqa: F401
    from supagent.security import acting_as

    from conftest import login

    R._READ.clear()
    monkeypatch.setattr(A, "prepare", lambda username: None)
    with acting_as("admin"):
        d = G.glance("admin")
        n = d["total"]
        assert n >= 7 and (d["level"], d["read"], d["title"]) == ("reading", 0, f"Reading the production dashboards: 0 of {n} figures") and d["items"] == []
    ask("How is production?")
    with acting_as("admin"):
        d = G.glance("admin")
        assert d["level"] in ("unusual", "normal", "alert") and d["read"] == n and d["boards"] == ["Shop overview"] and d["period"] == "last 24 hours", d
        monkeypatch.setattr(A.LightAgent, "_status_boards", lambda self, only=None: [])
        assert G.glance("admin")["level"] == "none"
    monkeypatch.undo()
    monkeypatch.setattr(A, "prepare", lambda username: None)
    for key in ("_login_user", "user"):
        if hasattr(g, key):
            delattr(g, key)
    c = app.test_client()
    login(c, "admin")
    assert c.get("/supagent/api/now").get_json()["total"] == n


def test_what_is_unusual_is_a_question_ready_to_ask(learned, monkeypatch):
    import datetime as dt_

    from supagent.light import glance as G, reading as R
    from supagent.light.window import Window
    from supagent.security import acting_as

    def r(title, *lines, status="ok", reason=None):
        return R.Reading("grafana", "shop", "Shop overview", title, status=status, reason=reason, level=True, lines=list(lines))

    line = lambda name, verdict, **k: R.Line(name, value=9.0, usual=3.0, change=200.0, verdict=verdict, last=8.0, peak=12.0, peak_at="Thu 04:15", **k)  # noqa: E731
    got = [r("Load", line("srv-3", "high", color="bad"), line("srv-4", "high")), r("Errors", line("Errors", "high")), r("Old", status="stale", reason="last record: yesterday"),
           r("Failed jobs", line("Failed jobs", "better")), r("Calm", line("a", "normal"))] + [r(f"P{i}", line("x", "spike")) for i in range(3)]
    w = Window(dt_.datetime(2026, 9, 23, 23, 30), dt_.datetime(2026, 9, 24, 23, 30), "last 24 hours")
    with acting_as("admin"):
        monkeypatch.setattr(G, "production", lambda viewer: (w, len(got), got))
        monkeypatch.setattr(G, "SHOWN", 4)
        assert G.glance("admin")["more"] == 2
        monkeypatch.setattr(G, "SHOWN", 6)
        d = G.glance("admin")
        assert d["level"] == "alert" and d["title"] == "6 of 8 figures need attention" and d["more"] == 0 and d["until"] == "23:30" and d["better"] == ["Failed jobs"], d
        first = d["items"][0]
        assert first["title"] == "Load" and first["ask"] == "What is wrong with srv-3?" and first["others"] == 1 and "usually 3" in first["text"], first
        assert {x["title"]: x["ask"] for x in d["items"]}["Errors"] == "Analyse Errors" and any(x["text"] == "last record: yesterday" for x in d["items"])
        gone = r("Queue", R.Line("pool-1", value=9.0, usual=3.0, change=200.0, verdict="spike", last=3.0, peak=12.0, peak_at="Thu 04:15"))
        monkeypatch.setattr(G, "production", lambda viewer: (w, 3, [got[0], gone, got[4]]))      # (0.19.0) what is back to usual is one line, not a thing to look at
        d = G.glance("admin")
        assert d["title"] == "1 of 3 figures needs attention" and [x["title"] for x in d["items"]] == ["Load"] and d["over"] == ["Queue (pool-1)"], d
        monkeypatch.setattr(G, "production", lambda viewer: (w, 2, [gone, got[4]]))
        d = G.glance("admin")
        assert (d["level"], d["title"], d["items"]) == ("past", "Nothing unusual now; 1 of 2 figures was", []), d
        monkeypatch.setattr(G, "production", lambda viewer: (w, 1, got[4:5]))
        assert G.glance("admin")["title"] == "Nothing unusual on the production figure"
        monkeypatch.setattr(G, "production", lambda viewer: (w, 1, [r("E", status="empty")]))
        assert G.glance("admin")["title"] == "The production dashboards gave no value"


def test_the_learning_in_words(learned):
    """`superset supagent learn` ends with lines a person reads; the JSON is behind --json."""
    from supagent.knowledge.learner import run_in_words
    from supagent.models import Run
    from superset.extensions import db

    run = db.session.query(Run).filter(Run.kind == "learn", Run.finished_at.isnot(None)).order_by(Run.id.desc()).first()
    said = run_in_words({"run": run.id, "status": run.status})
    assert said.startswith(f"Learning run {run.id}: ") and " in " in said.splitlines()[0] and "  - " in said and "{" not in said, said
    kept = dict(run.stats)
    try:
        run.stats = {**kept, "steps": [{"step": "metrics", "database": "Mimir", "seconds": 3.2, "metrics": 1200, "errors": 2, "last_error": "HTTP 429"},
                                       {"step": "index", "seconds": 1.0, "interrupted": "its time limit"}], "skipped": {"Old": "no right on it", "Copy A": "not in learn.databases (1, 3)", "Copy B": "not in learn.databases (1, 3)"}, "note": "the next run goes on"}
        said = run_in_words({"run": run.id, "status": "done"})
        assert "  ! metrics (Mimir): 3.2 s, 1,200 metrics, 2 errors; HTTP 429" in said and "  ! index: 1 s; its time limit" in said, said
        assert "  not chosen in the settings (learn.databases), so not learned: Copy A, Copy B" in said and "! Copy" not in said
        assert "  ! Old: not learned: no right on it" in said and said.endswith("the next run goes on")
    finally:
        run.stats = kept
        db.session.commit()
    assert run_in_words({"run": None, "status": "skipped", "reason": "run 3 is still running"}) == "Nothing learned: run 3 is still running"


def test_the_check_before_any_dashboard_was_read(learned, monkeypatch):
    from supagent.light import agent as A, cards, ready
    from supagent.security import acting_as

    class Nothing:
        id = "x"

    monkeypatch.setattr(A.LightAgent, "_status_boards", lambda self, only=None: [])
    with acting_as("admin"):
        assert ready._production().state == "bad"                            # dashboards are known, none is production
        monkeypatch.setattr(cards, "state", dict)
        real = ready.db.session.query
        monkeypatch.setattr(ready.db.session, "query", lambda *a, **k: type("Q", (), {"first": lambda self: None})() if "BoardCard" in str(a[0]) else real(*a, **k))
        x = ready._production()
    assert (x.state, x.said) == ("warn", "no dashboard was read yet") and "Refresh the dashboards" in x.do


def test_the_check_tries_one_panel_of_each_source():
    from supagent.light import ready

    class C:
        def __init__(self, spec):
            self.spec = spec

    assert ready._source_of(C({"index": "app-*"})) == "app-*" and ready._source_of(C({"queries": [{"expr": "up"}, {"datasource": "prom"}]})) == "prom" and ready._source_of(C(None)) == ""


def test_the_check_says_the_panels_it_could_not_compute_even_when_one_works(learned, monkeypatch):
    from supagent.light import reading as R, ready
    from supagent.models import BoardCard
    from supagent.security import acting_as

    system = ready.db.session.query(BoardCard.system).filter(BoardCard.panel != "").first()[0]
    good = R.Reading(system, "b", "B", "Orders", lines=[R.Line("shop", value=42.0)])
    lost = [R.Reading(system, "b", "B", f"L{i}", status="error", reason="its data orders is not in the database (any more)") for i in range(3)]
    with acting_as("admin"):
        monkeypatch.setattr(R, "read_cards", lambda *a, **k: [good, R.Reading(system, "b", "B", "E", status="empty"), lost[0]])
        ok, said, do = ready._one_panel(system)
        assert ok and '"Orders" computed: shop 42; 1 of 3 tried could not be: "L0", its data orders is not in the database (any more)' in said and "names each panel not read" in do
        monkeypatch.setattr(R, "read_cards", lambda *a, **k: [good, *lost])
        assert ready._one_panel(system)[0] is False                              # one of four works: to look at
        monkeypatch.setattr(R, "read_cards", lambda *a, **k: [good])
        assert ready._one_panel(system) == (True, '"Orders" computed: shop 42', "")
        monkeypatch.setattr(R, "read_cards", lambda *a, **k: lost)
        assert '"L0" was not computed: its data orders' in ready._one_panel(system)[1]


def test_no_place_says_nothing_unusual_of_panels_that_were_not_read(learned, monkeypatch):
    """4 panels read, 10 lost: the chat, the glance, the map, other programs and the daily report all say what was not read."""
    import datetime as dt_

    from supagent.light import agent as A, entities as E, glance as G, mcp as M, reading as R, reports, say
    from supagent.light.window import Window
    from supagent.security import acting_as

    good = [R.Reading("grafana", "shop", "Shop overview", f"P{i}", lines=[R.Line("srv-3", value=1.0, usual=1.0, verdict="normal")]) for i in range(4)]
    lost = [R.Reading("grafana", "shop", "Shop overview", f"L{i}", status="error", reason="its server refuses the access") for i in range(10)]
    empty = R.Reading("grafana", "shop", "Shop overview", "E", status="empty")
    w = Window(dt_.datetime(2026, 9, 23, 23, 30), dt_.datetime(2026, 9, 24, 23, 30), "last 24 hours")

    def of(got):
        monkeypatch.setattr(G, "production", lambda viewer: (w, len(got), got))
        monkeypatch.setattr(E, "production", lambda viewer: (w, len(got), got))
        monkeypatch.setattr(A.LightAgent, "_read", lambda self, target, *a, **k: list(got))
        out = {"glance": G.glance("admin"), "map": E.overview(E.Viewer("admin")), "sure": E.states(E.Viewer("admin")).sure}
        agent = A.LightAgent("admin")
        out["report"] = reports.compose(agent, None, False)
        return out

    with acting_as("admin"):
        assert say.not_read([*good, *lost, empty]) == 10
        d = of(good + lost)
        assert (d["glance"]["level"], d["glance"]["title"]) == ("unusual", "10 production figures could not be read; nothing unusual on the 4 that could")
        assert d["map"]["lost"] == 10 and "10 of 14 production figures could not be read" in d["map"]["text"] and d["sure"] is False
        assert "**10 figures could not be read**" in d["report"] and "All normal" not in d["report"]
        d = of(good + lost[:1])                                                   # most were read: calm, and the one lost is named
        assert (d["glance"]["level"], d["glance"]["title"]) == ("normal", "1 production figure could not be read; nothing unusual on the 4 that could") and d["sure"] is False
        assert "All normal" in d["report"] and "L0" in d["report"]
        d = of(lost)
        assert (d["glance"]["level"], d["glance"]["title"]) == ("unusual", "None of the production figures could be read (10)") and "All normal" not in d["report"]
        d = of([*good, empty])
        assert (d["glance"]["level"], d["glance"]["title"], d["sure"]) == ("normal", "Nothing unusual on the 4 production figures", True) and "could not be read" not in d["map"]["text"]
