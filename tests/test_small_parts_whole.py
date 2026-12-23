"""The small parts of the learning and of the search, at their edges: a chart that shows nothing, an index of each kind in words, a
catalog's join, a route the LLM wrote badly, a value written otherwise, a category renamed, the map around a question."""
from __future__ import annotations

import datetime as dt
import json
import types

import pytest
from test_knowledge import world  # noqa: F401  (the fixture)

N = types.SimpleNamespace


def broken(*a, **k):
    raise RuntimeError("the database is away")


@pytest.fixture()
def on(ctx):
    """set(key, value): a setting for one test."""
    from supagent import settings

    before = {}

    def set_(key, value):
        before.setdefault(key, settings.get(key))
        settings.set_value(key, value)

    yield set_
    for k, v in before.items():
        settings.set_value(k, v)


# ------------------------------------------------------------------ charts
def dataset(**kw):
    return N(id=1, database_id=1, table_name="zq", description="", main_dttm_col=None, metrics=[N(metric_name="load", verbose_name="Load", description="of a server", expression="AVG(v)")],
             columns=[N(column_name="ts", is_dttm=True, verbose_name="", description="when", type="TIMESTAMP"), N(column_name="app", is_dttm=False, verbose_name="", description="", type="TEXT")], **kw)


def test_what_a_chart_is_made_of(ctx):
    from supagent.knowledge import charts as K

    ds = dataset()
    assert K.time_column({"x_axis": "ts"}, ds) == K.time_column({"granularity_sqla": "ts"}, ds) == K.time_column({}, ds) == "ts"
    assert [K.label_of(x) for x in (3, {"label": "n"}, {"sqlExpression": "COUNT(*)"}, {"aggregate": "SUM", "column": {"column_name": "v"}}, {"column": "v"})] == ["3", "n", "COUNT(*)", "SUM(v)", "(v)"]
    assert K.dims_of({"x_axis": "app", "groupby": ["pod"]}, "ts") == ["app", "pod"]
    assert K.period_end({"time_range": "2026-09-01 : Last week"}, ds) is None and K.period_end({"time_range": "2026-09-01 : 2026-09-26"}, ds) == dt.date(2026, 9, 25)
    day = dt.date(2026, 9, 1)
    assert [K._date(v) for v in (None, True, dt.datetime(2026, 9, 1, 5), day, 1788220800000, "2026-09-01T05:00:00Z", "soon")] == [None, None, day, day, day, day, None]


def test_a_chart_that_cannot_be_compared(ctx, monkeypatch):
    from supagent.knowledge import charts as K

    now = dt.datetime(2026, 9, 24, 12)
    assert K.look(N(datasource_type="query", dashboards=[]), now)["reason"] == "not on a dataset" and K.look(N(datasource_type="table", datasource_id=-5, dashboards=[]), now)["reason"] == "its dataset is gone"
    assert K.brief(N(datasource_type="query")) is None and K.scans_of([]) == {}
    monkeypatch.setattr(K, "run_query", lambda body: [])
    assert K.extent(dataset(), "ts", now, now) == (None, None)
    day = dt.date(2026, 9, 24)
    rows = [{"ts": None, "n": 1}] + [{"ts": day - dt.timedelta(days=7 * k), "app": f"a{i}", "n": 5} for k in range(5) for i in range(K.SERIES + 3)]
    out = K.analyze(rows, "ts", ["app"], ["n"], day)
    assert out["status"] == "ok" and out["checked"] == K.SERIES


def test_the_last_check_in_a_line(ctx):
    from supagent.knowledge.charts import summary_line

    row = lambda status, **k: N(scanned_at=1, day=dt.date(2026, 9, 1), status=status, findings=[], checked=3, reason="no time", **k)  # noqa: E731
    assert summary_line(None) == "" and "normal (3 series" in summary_line(row("ok")) and "its data stopped" in summary_line(row("stale"))
    assert summary_line(row("skipped")) == "not checked day by day: no time" and "could not be read" in summary_line(row("error"))


def test_what_the_charts_show_in_words(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import charts as K
    from supagent.models import ChartScan

    monkeypatch.setattr(K, "charts_to_scan", lambda n: [N(id=i) for i in (-1, -2, -3, -4)])
    monkeypatch.setattr(K, "brief", lambda s: None if s.id == -1 else {"chart": str(s.id)})
    llm = N(chat=lambda messages, max_tokens: {"content": "<think>hm</think>" + ("" if "-2" in messages[1]["content"] else " The errors per hour.")})
    try:
        out = K.understand(llm, budget=2)
        assert {k: v for k, v in out.items() if v} == {"llm_calls": 2, "empty": 1, "written": 1, "left": 1}
        assert db.session.query(ChartScan).filter(ChartScan.chart_id == -3).one().understanding == "The errors per hour."
        monkeypatch.setattr(K, "scan", lambda **kw: {"scanned": 0})
        assert K.scan_isolated(None) == {"scanned": 0}
    finally:
        db.session.query(ChartScan).filter(ChartScan.chart_id < 0).delete()
        db.session.commit()


def test_the_words_of_a_saved_metric(world):  # noqa: F811
    from superset.connectors.sqla.models import SqlaTable, SqlMetric
    from superset.extensions import db

    from supagent.knowledge.charts import brief

    ds = SqlaTable(table_name="zqwords", database=world["jobs"], schema="default", metrics=[SqlMetric(metric_name="load", description="of a server", expression="AVG(v)")])
    db.session.add(ds)
    db.session.commit()
    try:
        b = brief(N(datasource_type="table", datasource_id=ds.id, slice_name="Load", viz_type="line", description="", params=json.dumps({"metrics": ["load"]}), dashboards=[]))
        assert b["metrics"] == [{"metric": "load", "about": "of a server = AVG(v)"}]
    finally:
        db.session.delete(ds)
        db.session.commit()


def test_the_scan_switched_off(on):
    from supagent.knowledge.charts import scan

    on("charts.scan", False)
    assert scan() == {"skipped": "charts.scan is off"}


# ------------------------------------------------------------------ the kinds of an index, in words
@pytest.mark.parametrize("kind, words", [
    ({"kind": "events", "object": "o", "reason": "r", "type": "t"}, ['object "o"', 'reason "r"', 'Normal or Warning in "t"']),
    ({"kind": "alerts", "name": "n", "status": "s", "start": "a", "end": "b"}, ['alert "n"', 'firing or resolved in "s"', 'from "a" to "b"']),
    ({"kind": "inventory", "name": "n", "aliases": "x"}, ['each "n" with its other names in "x"']),
    ({"kind": "metrics", "layout": "Metricbeat", "name": "metricset.name", "module": "m", "host": "h"}, ["one document per metricset", 'module "m"', 'host "h"']),
    ({"kind": "metrics", "layout": "OpenTelemetry", "name": "n", "value": "v", "type": "k", "temporality": "p", "buckets": "b", "bounds": "e", "unit": "u"}, ["one document per data point", "may be cumulative", 'histograms in "b" and "e"', 'unit "u"']),
])
def test_an_index_said_in_words(ctx, kind, words):
    from supagent.knowledge.indexkinds import line

    said = line(kind)
    assert all(w in said for w in words), said


# ------------------------------------------------------------------ the catalog written on the dictionary
def test_the_catalog_on_the_dictionary(world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import curated
    from supagent.models import KObject, Relation

    cat = {"indices": {"jobs": {"description": "the runs", "relationships": [{"to": "jobs", "keys": {"NODE": "STATUS"}, "description": "a join"}],
                                "fields": {"NODE": {"description": "the server", "unit": "host", "synonyms": "server"}, "STATUS": "how it ended"}}}}
    monkeypatch.setattr(curated, "load_catalog", lambda: cat)
    first, again = curated.apply_catalog(), curated.apply_catalog()
    assert first["curated"] == 3 and first["relations"] == 1 and again["curated"] == 0
    node = db.session.query(KObject).filter_by(kind="field", name="NODE").one()
    assert (node.description, node.unit, node.synonyms) == ("the server", "host", ["server"]) and curated._curate(node, None, category="infra")
    rel = db.session.query(Relation).filter(Relation.origin == "curated").one()
    from supagent.knowledge.relations import learn_relations, relations_of

    assert relations_of([]) == [] and learn_relations() is not None
    assert db.session.get(Relation, rel.id).origin == "curated"                                   # the measured ones never replace it


# ------------------------------------------------------------------ the router
def test_a_route_written_badly(ctx, monkeypatch):
    from supagent import router as R
    from supagent.knowledge import pgstore

    bad = {"tool_calls": [{"function": {"name": "route_question", "arguments": "{cut"}}]}
    listed = {"tool_calls": [{"function": {"name": "route_question", "arguments": "[1]"}}]}
    assert R.parse(bad)[0] == R.parse(listed)[0] == R.OTHER and R.extras(bad) == ("", False) and R.extras(listed) == ("", False)
    monkeypatch.setattr(R, "examples", lambda q, u=None: [])
    monkeypatch.setattr(R, "enabled", lambda: True)
    d = R.decide("How is checkout?", llm=N(chat=broken, cfg=None, timeout=1), found=[])
    assert d.route == R.OTHER and d.by == "fallback"
    monkeypatch.undo()
    monkeypatch.setattr(pgstore, "active", lambda: True)
    monkeypatch.setattr(pgstore, "route_examples", lambda q, k: [{"question": "q", "route": "status"}])
    assert R.examples("x") == [{"question": "q", "route": "status"}]
    monkeypatch.setattr(pgstore, "route_examples", broken)
    assert R.examples("the of") == []
    assert "(The chat before: earlier words)" in R.messages("x", "earlier words", [], [], "")[-1]["content"]


def test_a_router_without_its_database(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import router as R
    from supagent.knowledge import brief, facets, search

    monkeypatch.setattr(brief, "named_line", broken)
    monkeypatch.setattr(search, "search", lambda q, k, rerank: [{"ref": "x:1", "kind": "index", "title": "t"}])
    monkeypatch.setattr(facets, "facets_of", broken)
    assert R._names("x") == "" and R._found("x")[0]["title"] == "t"
    monkeypatch.setattr(search, "search", broken)
    assert R._found("x") == []
    monkeypatch.setattr(db.session, "query", broken)
    assert R._examples_by_words("errors of checkout", 3) == []
    monkeypatch.undo()
    monkeypatch.setattr(db.session, "commit", broken)
    assert R.record(None, "x", R.Decision()) is None


# ------------------------------------------------------------------ why nothing was found
def test_why_nothing_was_found(world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import empty as E
    from supagent.knowledge.store import upsert

    jobs, prom = world["jobs"], world["metrics"]
    upsert(world["run"], world["s_jobs"], "field", "jobs", "RELAUNCHED", {"data_type": "boolean", "stats": {"cardinality": 2, "values": ["true", "false"]}})
    upsert(world["run"], world["s_jobs"], "field", "jobs", "DAY", {"data_type": "date", "stats": {}})
    db.session.commit()
    sql = 'SELECT * FROM "jobs" WHERE {}'
    assert E.why_empty(N(backend="postgresql"), "SELECT 1") == "" and E.why_empty(jobs, "SELECT FROM (") == "" and E.why_empty(N(backend="osagg", id=-1), sql.format("a = 'b'")) == ""
    said = E.why_empty(jobs, sql.format("\"STATUS\" = 'RELAUNCHED' AND LOWER(\"NODE\") = 'x' AND \"DAY\" >= '2026-01-01' AND \"NODE\" = 'srv-1'"), counted=True)
    assert "it is the name of the field \"RELAUNCHED\"" in said
    assert E.why_empty(jobs, sql.format("\"ts\" < '2020-01-01'"), counted=True).startswith("Nothing matched (0)") and E.why_empty(jobs, sql.format("\"NODE\" = 'srv-1'"), counted=True) == ""
    assert "srv-7" in E.why_empty_promql(prom, '{__name__="node_cpu_seconds_total", node="srv-7"}') and E.why_empty_promql(prom, "up") == "" and E.why_empty_promql(N(id=-1), 'up{a="b"}') == ""
    assert E._holders("x", [("f", "t", {})]) == [] and E._value_hint("NODE", ["zzz"], {"values": ["srv-1"], "cardinality": 5}, "osagg") is None
    monkeypatch.setattr(db.session, "query", broken)
    assert E.why_empty(jobs, sql.format("\"NODE\" = 'x'")) == "" and E.why_empty_promql(prom, 'up{a="b"}') == ""


# ------------------------------------------------------------------ the memory
def test_what_an_exchange_teaches(ctx, on, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import memory as M
    from supagent.models import Conversation, Memory, Message

    conv = Conversation(user_id=1, title="zq")
    db.session.add(conv)
    db.session.flush()
    q = Message(conversation_id=conv.id, role="user", content="Always leave the test servers out")
    db.session.add(q)
    db.session.flush()
    a = Message(conversation_id=conv.id, role="assistant", content="Noted.", status="done")
    lone = Conversation(user_id=1, title="zq2")
    db.session.add_all([a, lone])
    db.session.flush()
    b = Message(conversation_id=lone.id, role="assistant", content="Hello", status="done")
    db.session.add(b)
    db.session.commit()
    ids = conv.id, lone.id
    says = lambda t: N(chat=lambda messages, **k: {"content": t})  # noqa: E731
    try:
        assert M.learn_from_message(q.id) == [] == M.learn_from_message(b.id) == M.learn_from_message(a.id, says("[cut]")) == M.learn_from_message(a.id, says('[1, {"text": " "}]'))
        on("memory.enabled", False)
        assert M.learn_from_message(a.id) == [] and M._similar("", "x") is False
    finally:
        for i in ids:
            db.session.query(Message).filter(Message.conversation_id == i).delete()
            db.session.query(Conversation).filter(Conversation.id == i).delete()
        db.session.query(Memory).filter(Memory.source == "chat").delete()
        db.session.commit()


# ------------------------------------------------------------------ the categories
def test_the_categories_at_their_edges(ctx, on, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import facets as F
    from supagent.models import Facet

    on("categories.fields", {"aspect": "x", "server": "[", "application": "^APP$"})
    assert [c for c, _rx in F.field_rules()] == ["application"]
    on("categories.fields", {})
    assert F.data_values() == ({}, 0)
    with pytest.raises(ValueError, match="no such category"):
        F.set_inside("zqnone", "", "admin")
    table = Facet(facet="component", value="zqtable", status="proposed", source="llm")
    db.session.add(table)
    db.session.commit()
    monkeypatch.setattr(F, "_table_refs", lambda: {"zqtable": "index:1:zqtable"})
    try:
        assert F.settle()["values"] >= 1 and db.session.query(Facet).filter_by(value="zqtable").count() == 0
        monkeypatch.setattr(db.session, "query", broken)
        assert F.review_counts() == {"values": 0, "tags": 0, "links": 0, "retire": 0}
    finally:
        monkeypatch.undo()
        db.session.query(Facet).filter_by(value="zqtable").delete()
        db.session.commit()


def test_what_there_is_to_classify(ctx):
    from superset.extensions import db

    from supagent.knowledge.facets import items
    from supagent.models import ContextPage, Doc, Memory, Recipe

    made = [Doc(kind="url", title="Zq runbook", enabled=True, status="ok", content="How to restart"), ContextPage(section="functional", slug="zq-page", title="Zq page", content="words", kind="facts"),
            Recipe(question="Zq errors?", tool="execute_sql", query="SELECT 1", status="helpful"), Memory(scope="team", status="active", text="Zq is a shop", kind="fact")]
    db.session.add_all(made)
    db.session.commit()
    try:
        kinds = {x["kind"] for x in items() if "Zq" in x["title"]}
        assert {"document", "context (functional)", "learned answer", "memory"} <= kinds
    finally:
        for x in made:
            db.session.delete(x)
        db.session.commit()


# ------------------------------------------------------------------ the map around a question
def a_map(**kw):
    """checkout runs on srv-1 (of the rack r1 with srv-2) and calls db; db runs on srv-2, waits for rates."""
    v = {i: {"id": i, "cat": c, "name": n, "about": a, "parents": p} for i, c, n, a, p in (
        (1, "application", "checkout", "takes the payments", []), (2, "server", "srv-1", "", [5]), (3, "server", "srv-2", "", [5, 7]), (4, "component", "db", "", []),
        (5, "rack", "r1", "", []), (6, "application", "rates", "", []), (7, "server group", "pool-a", "", []), (8, "server", "srv-3", "", [7]))}
    links = [(1, "runs_on", 2), (1, "calls", 4), (4, "runs_on", 3), (4, "depends_on", 6), (1, "link:shows", 6), (1, "gone", 99)]
    g = {"values": v, "names": {x["name"]: [i] for i, x in v.items()}, "children": {5: [2, 3], 7: [3, 8]}, "out": {}, "in": {}, "rank": ["application", "component", "server", "rack"], "long": {(1, "calls", 4): "look at its locks" * 300}, "long_by": {}, "subjects": {}, "loose": {}, "slips": {}}
    for a, k, b in links:
        g["out"].setdefault(a, []).append((k, b, ""))
        g["in"].setdefault(b, []).append((k, a, ""))
    return {**g, **kw}


def test_the_picture_of_a_question(ctx, monkeypatch):
    from supagent import tools
    from supagent.knowledge import brief as B, facets

    g = a_map()
    g["out"][1] = [x for x in g["out"][1] if x[1] in g["values"]]
    monkeypatch.setattr(B, "_graph", lambda: g)
    monkeypatch.setattr(B, "named", lambda q, g_, loose=False: [i for i, v in g["values"].items() if v["name"] in q])
    monkeypatch.setattr(B, "_fields_of", lambda cats, names: {"application": ['field "app" of logs-app (database 1)']})
    monkeypatch.setattr(B, "_joins", broken)
    monkeypatch.setattr(B, "_log_tables", lambda t: ["logs-app"])
    monkeypatch.setattr(B, "_servers_in_data", lambda seeds, g_: "- The servers: in logs-db")
    text = "\n".join(B.build("Why is checkout slow?")["lines"])
    assert "Their logs (compare_logs): logs-app" in text and "The servers: in logs-db" in text and "depends on rates" in text and "look at its locks" not in text
    for name in ("_fields_of", "_servers_in_data"):
        monkeypatch.setattr(B, name, broken)
    monkeypatch.setattr(facets, "about", broken)
    monkeypatch.setattr(tools, "_catalog", broken)
    text = "\n".join(B.build("Why is checkout slow?")["lines"])
    assert "checkout" in text and "In the data" not in text and "Health checks" not in text and B.named_line("Why is checkout slow?") == ""
    monkeypatch.setattr(B, "_fields_of", lambda cats, names: {"application": ['field "app" of logs-app (database 1)']})
    monkeypatch.setattr(B, "_log_tables", broken)
    assert B.build("Why is checkout slow?")


def test_the_places_and_the_reach_of_a_rack(ctx, monkeypatch):
    from supagent.knowledge import brief as B

    g = a_map()
    label = lambda i: g["values"][i]["name"]  # noqa: E731
    item, _down, reached = B._held_impact(5, g, label)
    assert item["servers_in_it"] == "2: srv-1, srv-2" and "pool-a: 1 of its 2 servers here" in item["its_servers_are_in (groups)"] and {2, 3} <= reached
    assert B._held_impact(6, g, label)[0] == {} and B.held_upstream(6, g) == []
    assert B.paths_between([1], {6}, g)
    monkeypatch.setattr(B, "CATEGORY_VALUES", 1)
    assert B.category_values("server", g)["note"].startswith("the first 1 of 3")
    monkeypatch.setattr(B, "PATHS_SHOWN", 1)
    assert len(B.paths_between([1], {6}, g)) == 1


def test_where_the_servers_of_a_part_are_in_the_data(world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import brief as B, valueindex
    from supagent.knowledge.store import upsert

    upsert(world["run"], world["s_jobs"], "index", "", "logs-db", {"stats": {"kind": {"kind": "logs"}}})
    db.session.commit()
    g = a_map()
    monkeypatch.setattr(B, "_graph", lambda: g)
    monkeypatch.setattr(B, "named", lambda q, g_, loose=False: [4])
    monkeypatch.setattr(valueindex, "places", lambda names: [{"kind": "label", "name": "node", "of": ["up"]}, {"kind": "field", "name": "host", "of": ["logs-db", "jobs"]}, {"kind": "field", "name": "x", "of": ["jobs"]}])
    assert B.server_places("Who held the lock on db?", logs_only=True) == [("srv-2", "host", ["logs-db"])]
    assert B.server_places("db?") == [("srv-2", "host", ["logs-db", "jobs"]), ("srv-2", "x", ["jobs"])]


def test_the_joins_of_the_catalog(ctx, monkeypatch):
    from supagent import tools
    from supagent.knowledge import brief as B

    monkeypatch.setattr(tools, "_catalog", lambda: {
        "indices": {"jobs": {"relationships": [{"to": "changes", "keys": {"APP": "TARGET"}, "description": "what changed"}], "fields": {"X": "text", "USUAL_TIME": {"usual_of": "TIME"}, "AVERAGE_WAIT": {"description": "The usual wait. More."}}}},
        "metrics": {"label_relationships": [{"label": "node", "index": "jobs", "field": "NODE"}, {"label": "x", "index": "other", "field": "Y"}]}})
    said = B._joins({"jobs"})
    assert 'jobs -> changes on "APP" = "TARGET" (what changed)' in said and 'metric label node = "NODE" of jobs' in said and len(said) in (3, 4)


def test_the_parts_said_whole(ctx, monkeypatch):
    from supagent.knowledge import brief as B

    g = a_map()
    g["out"][1] = [x for x in g["out"][1] if x[1] in g["values"]]
    for i in range(100, 145):
        g["values"][i] = {"id": i, "cat": "component", "name": f"c{i}", "about": "", "parents": [1]}
    g["children"][1] = list(range(100, 145))
    monkeypatch.setattr(B, "_graph", lambda: g)
    monkeypatch.setattr(B, "_fields_of", lambda cats, names: {"application": ['field "app" of logs-app (database 1)']})
    monkeypatch.setattr(B, "_joins", lambda tables: ["a join"])
    res = B.links_of(["checkout"])
    assert res["parts"][0]["parts_total"] == 45 and res["in_the_data"] and res["joins_and_usual_values"] == ["a join"]


# ------------------------------------------------------------------ the dictionary said to the LLM
def test_the_metrics_said_with_their_tenants(world, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import describe as D
    from supagent.knowledge.store import upsert

    upsert(world["run"], world["s_prom"], "label", "node_cpu_seconds_total", "__tenant_id__", {"data_type": "string", "stats": {"cardinality": 2, "values": ["red", "blue"]}})
    db.session.commit()
    cat = {"checks": {"cpu": {}}, "metrics": {"tables": {"node_cpu_seconds_total": {"sql": ["SELECT 1"]}}}}
    _score, lines = D._metrics(world["s_prom"], world["metrics"], set(), "node_cpu_seconds_total", cat, set())
    text = "\n".join(lines)
    assert "health checks (check_health): cpu" in text and "tenants: blue, red" in text and "e.g. SELECT 1" in text
    from supagent.models import Source

    assert D._metrics(Source(id=-1), world["metrics"], set(), None, cat, set()) == (0, []) and D._num(True) == "True"


# ------------------------------------------------------------------ the store of the search, without it
def test_the_store_that_is_not_there(ctx, on, monkeypatch):
    from supagent.knowledge import pgstore as P

    monkeypatch.setattr(P, "engine", lambda: None)
    monkeypatch.setattr(P, "state", lambda *a, **k: None)
    assert P.sync() == {"skipped": "no store"} and P.side_by_side([("a", "b")]) == set() and P.route_examples("x", k=2) == []
