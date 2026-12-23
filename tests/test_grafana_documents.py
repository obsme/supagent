"""(0.14.2) Grafana panels on OpenSearch and Elasticsearch (light/grafquery.py): what each form of query becomes, the figures read
against documents counted by hand, what is said of the ones that are not computed, and the full agent's own Grafana tool."""
from __future__ import annotations

import datetime as dt
import json
import time
import types

import pytest

from played import Grafana, OpenSearch, card
from test_panels_values import NOW, R, shared, today  # noqa: F401

ES = {"type": "elasticsearch", "uid": "docs"}
SOURCES = [{"uid": "prom", "name": "Prometheus", "type": "prometheus", "isDefault": True},
           {"uid": "docs", "name": "Runs", "type": "grafana-opensearch-datasource", "jsonData": {"database": "[runs-]YYYY.MM.DD", "timeField": "ts", "interval": "Daily"}},
           {"uid": "old", "name": "Old", "type": "elasticsearch", "database": "audit", "jsonData": {}},
           {"uid": "dark", "name": "Dark", "type": "elasticsearch", "hidden": True},
           {"uid": "logs", "name": "Logs", "type": "loki"}]
TIME = {"id": "9", "type": "date_histogram", "field": "ts", "settings": {"interval": "auto"}}


def by(field, size="10", ident="3", **settings):
    return {"id": ident, "type": "terms", "field": field, "settings": {"size": size, "order": "desc", "orderBy": "_count", **settings}}


def m(kind="count", field=None, ident="1", **more):
    return {"id": ident, "type": kind, **({"field": field} if field else {}), **more}


def ask(query="", metrics=None, buckets=(TIME,), **more):
    return {"refId": "A", "datasource": ES, "query": query, "metrics": metrics if metrics is not None else [m()], "bucketAggs": list(buckets), **more}


def panel(ident, title, *targets, steps=None, unit="short", **more):
    return {"id": ident, "title": title, "type": "timeseries", "datasource": ES, "targets": list(targets), "fieldConfig": {"defaults": {
        "unit": unit, "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}] + [{"color": c, "value": v} for c, v in steps or []]}}}, **more}


def runs():
    """36 days, an hour at a time: 8 runs OK and 2 FAILED of shop (100 ms, 300 ms today), 1 OK of bank (50 ms); 4 more shop
    failures an hour in the last day."""
    out, t = [], NOW - dt.timedelta(days=36)
    while t < NOW:
        ts, now = t.replace(tzinfo=dt.timezone.utc).isoformat(), t >= NOW - dt.timedelta(days=1)
        out += [{"ts": ts, "app": "shop", "status": "OK", "ms": 300 if now else 100, "host": f"srv-{i}"} for i in range(8)]
        out += [{"ts": ts, "app": "shop", "status": "FAILED", "ms": 300 if now else 100, "host": "srv-1"} for _i in range(6 if now else 2)]
        out += [{"ts": ts, "app": "bank", "status": "OK", "ms": 50, "host": "srv-9"}]
        t += dt.timedelta(hours=1)
    return out


DOCS = runs()


@pytest.fixture()
def lab(R, monkeypatch, ctx):  # noqa: F811
    """A dashboard read as the learning reads it, then its panels as the chat does: read(panel, ...) -> their readings."""
    from superset.extensions import db

    from supagent import tools
    from supagent.light import cards

    es = OpenSearch({"runs-2026.09": DOCS, "audit": DOCS[:30]})
    monkeypatch.setattr(R, "_index_database", lambda pattern: types.SimpleNamespace(id=7))
    monkeypatch.setattr(R, "_refuse_ruled", lambda d, p: None)
    monkeypatch.setattr(tools, "_connection", lambda d, extract=False: es)
    real = db.session.get
    monkeypatch.setattr(db.session, "get", lambda model, ident, **k: types.SimpleNamespace(id=7) if model.__name__ == "Database" else real(model, ident, **k))

    def learn(*panels, variables=(), sources=None, tool="get_datasource", **board):
        g = Grafana({"b1": {"title": "Runs", "panels": list(panels), "templating": {"list": list(variables)}, **board}},
                    lambda e, t: [({"pool": "a"}, 40.0 if today(t) else 10.0)], sources or SOURCES).install(monkeypatch)
        g.tools = (tool,)
        found = cards.grafana_rows(time.time() + 20)
        assert not found.failed, found.failed
        return {row["panel"]: row for row in found.rows if row["panel"]}

    def read(*panels, where=None, usual=True, **kw):
        rows = learn(*panels, **kw)
        some = [card(100 + int(k), spec=v["spec"], title=v["title"], panel_id=k) for k, v in rows.items()]
        got = R.read_cards("admin", some, shared(R, where), 20, usual=usual)
        return got[0] if len(got) == 1 else got

    return types.SimpleNamespace(learn=learn, read=read, es=es, R=R)


def lines(r):
    return {x.name: x.value for x in r.lines}


# ---- the figures
def test_a_count_by_application_against_its_usual(lab):
    r = lab.read(panel(1, "Failed runs", ask("status:FAILED", None, [by("app.keyword"), TIME])))
    x = r.lines[0]
    assert (x.name, x.value, x.usual, x.verdict, r.status, r.unit) == ("number of documents, shop", 144.0, 48.0, "high", "ok", "short")
    row = lab.learn(panel(1, "Failed runs", ask("status:FAILED", None, [by("app.keyword"), TIME])))["1"]
    assert row["uses"] == ["index:runs-*", "field:runs-*/app", "field:runs-*/status"] and row["about"] == "number of documents by app.keyword where status:FAILED"


def test_every_measure(lab):
    def one(metrics, buckets=(TIME,), query="app:shop", **more):
        return lines(lab.read(panel(1, "X", ask(query, metrics, buckets, **more)), usual=False))

    assert one([m("avg", "ms")]) == {"average of ms": 300.0} and one([m("max", "ms")]) == {"maximum of ms": 300.0}
    assert one([m("sum", "ms")]) == {"sum of ms": 300.0 * 14 * 24} and one([m("cardinality", "host")]) == {"unique count of host": 8.0}
    assert one([m("percentiles", "ms", settings={"percents": ["50", "95"]})]) == {"p50 of ms": 300.0, "p95 of ms": 300.0}
    assert one([m("percentiles", "ms")], alias="run time").keys() == {"p25 of ms", "p50 of ms", "p75 of ms"}
    assert one([m("extended_stats", "ms", meta={"avg": True, "count": True, "std_deviation": True, "min": False})]) == {"average of ms": 300.0, "number of values of ms": 336.0}
    assert one([m("moving_avg", "1", "2", pipelineAgg="1"), m("avg", "ms", hide=True)]) == {"average of ms": 300.0}
    assert one([m(hide=True), m("cumulative_sum", "1", "2", pipelineAgg="1")], alias="runs so far") == {"runs so far": 336.0}
    assert one([m("rate", "ms", settings={"unit": "minute"})]) == {"sum of ms per minute": pytest.approx(300 * 336 / 1440)}
    assert one([m("rate", "ms", settings={"unit": "hour", "mode": "value_count"})]) == {"number of values of ms per hour": 14.0}
    assert one([m("rate", settings={"unit": "hour"})]) == {"number of documents per hour": 14.0}
    assert one([m("logs")], []) == one([m()], None or [], luceneQueryType="RawData") == {"number of documents": 336.0}
    assert one([], []) == {"number of documents": 336.0}                                  # neither measure nor group: Grafana counts


def test_a_ratio_is_the_periods_own(lab):
    script = [m("sum", "ms", hide=True), m("count", ident="2", hide=True), {"id": "4", "type": "bucket_script", "pipelineVariables": [
        {"name": "total", "pipelineAgg": "1"}, {"name": "n", "pipelineAgg": "2"}], "settings": {"script": "params.n > 0 ? params.total / params.n : 0"}}]
    r = lab.read(panel(1, "Time for one run", ask("app:shop", script), unit="ms", steps=[("red", 250)]))
    x = r.lines[0]
    assert (x.name, x.value, x.usual, x.color, x.step) == ("ratio", 300.0, 100.0, "bad", "red from 250") and r.state == "alert"
    both = lab.read(panel(1, "X", ask("", [*script, {**script[2], "id": "5"}], alias="ignored for two")), usual=False)
    assert set(lines(both)) == {"ratio", "ratio 2"}


def test_groups(lab):
    def one(*buckets, metrics=None, query="", **kw):
        return lines(lab.read(panel(1, "X", ask(query, metrics, [*buckets, TIME])), usual=False, **kw))

    assert one({"id": "3", "type": "filters", "settings": {"filters": [{"query": "status:FAILED", "label": "failed"}, {"query": "*", "label": "all"}, {"query": "app:bank"}]}}) == {
        "number of documents, failed": 144.0, "number of documents, all": 360.0, "number of documents, app:bank": 24.0}
    assert one(by("app"), by("status", ident="4")) == {"number of documents, shop, OK": 192.0, "number of documents, shop, FAILED": 144.0, "number of documents, bank, OK": 24.0}
    assert list(one(by("app", "1", orderBy="2", order="asc"), metrics=[m("avg", "ms", "2")])) == ["average of ms, bank"]
    assert list(one(by("app", "1", orderBy="2[95.0]"), metrics=[m("percentiles", "ms", "2", settings={"percents": ["95"]})])) == ["p95 of ms, shop", "p95 of ms, bank"]
    assert set(one(by("app", "$top", orderBy="_term"), variables=[{"name": "top", "type": "custom", "current": {"value": "1"}}])) == {"number of documents, bank", "number of documents, shop"}
    assert one({"id": "5", "type": "histogram", "field": "ms", "settings": {"interval": "10"}}) == {"number of documents": 360.0}      # the measure without them
    asked = lab.es.asked[-1][1]
    lab.read(panel(1, "Slowest", ask("", [m("avg", "ms")], [by("host", "5", orderBy="1", missing="none")])))
    terms = lab.es.asked[-1][1]["aggs"]["p0"]["aggs"]["b"]["terms"]
    assert terms["shard_size"] == 3000 and terms["missing"] == "none" and "shard_size" not in json.dumps(asked)


def test_two_queries_of_a_panel_have_their_own_names(lab):
    r = lab.read(panel(1, "Failed beside all", ask("status:FAILED"), ask("", refId="B")), usual=False)
    assert lines(r) == {"number of documents, status:FAILED": 144.0, "number of documents, all": 360.0}
    r = lab.read(panel(1, "X", ask("app:shop", alias="failed"), ask("app:bank", alias="fine {{app}}")), usual=False)
    assert lines(r) == {"failed": 336.0, "fine": 24.0}
    r = lab.read(panel(1, "X", ask("app:shop", [m("max", "ms")]), ask("app:shop", [m("max", "ms")], [by("status"), TIME])), usual=False)
    assert set(lines(r)) == {"maximum of ms, query 1", "maximum of ms, query 2, OK", "maximum of ms, query 2, FAILED"}


def test_a_threshold_holds_for_a_value_not_for_a_days_count(lab):
    r = lab.read(panel(1, "Runs", ask("app:shop"), steps=[("red", 50)]), usual=False)
    assert r.lines[0].value == 336.0 and r.lines[0].color == "" and r.state == "normal"           # 14 an hour: never 50
    r = lab.read(panel(1, "Runs in all", ask("app:shop", None, []), steps=[("red", 50)]), usual=False)
    assert r.lines[0].color == "bad"                                                                # one number: the threshold is about it
    r = lab.read(panel(1, "Longest run", ask("app:shop", [m("max", "ms")]), steps=[("red", 200)]))
    assert (r.lines[0].color, r.lines[0].step, r.lines[0].verdict) == ("warn", "red from 200 (its peak)", "high")
    r = lab.read(panel(1, "Longest run", ask("app:bank", [m("max", "ms")]), steps=[("red", 40)]))
    assert (r.lines[0].color, r.lines[0].verdict, r.state) == ("", "normal", "normal")              # it crosses it every week
    r = lab.read(panel(1, "Average", ask("app:shop", [m("avg", "ms")]), steps=[("orange", 200), ("red", 900)]), usual=False)
    assert r.lines[0].color == "warn"


def test_the_thing_a_question_names(lab):
    r = lab.read(panel(1, "Runs", ask("", None, [by("app"), TIME])), where={"app": "bank"}, usual=False)
    assert lines(r) == {"number of documents, bank": 24.0}


# ---- a panel of two sorts, two indices, an error
def test_a_panel_that_mixes_metrics_and_documents(lab, monkeypatch):
    queue = {"refId": "Q", "datasource": {"type": "prometheus", "uid": "prom"}, "expr": "queue", "legendFormat": "queue"}
    mixed = panel(1, "Queue and runs", queue, ask("app:bank", alias="bank runs"), datasource={"type": "datasource", "uid": "-- Mixed --"})
    r = lab.read(mixed)
    assert lines(r) == {"queue": 40.0, "bank runs": 24.0} and [x.verdict for x in r.lines] == ["high", "normal"] and r.compared and not r.partial
    lab.R._READ.clear()
    monkeypatch.setattr(lab.R, "read_documents", lambda *a: (_ for _ in ()).throw(OSError("connection refused")))
    r = lab.read(mixed)
    assert lines(r) == {"queue": 40.0} and r.partial                                                 # what was read is shown, and said incomplete


def test_two_indices_in_one_panel(lab):
    old = {**ask("app:shop"), "datasource": {"type": "elasticsearch", "uid": "old"}, "timeField": "ts"}
    spec = lab.learn(panel(1, "X", ask("app:bank"), old))["1"]["spec"]["documents"]
    assert [(x["index"], x["time"]) for x in spec] == [("runs-*", "ts"), ("audit", "@timestamp")]
    spec[1]["time"] = "ts"
    r = lab.R.read_documents(card(5, spec={"documents": spec}), shared(lab.R), True)
    assert lines(r) == {"number of documents, app:bank": 24.0}                                       # the second one has nothing of today
    r = lab.R.read_documents(card(5, spec={"documents": [spec[1], spec[0]]}), shared(lab.R), True)
    assert lines(r) == {"number of documents, app:bank": 24.0} and lab.R.read_documents(card(5), shared(lab.R)).lines == []


def test_the_lines_of_two_parts(R):  # noqa: F811
    a, b = (R._of(card(1)) for _i in range(2))
    a.lines, b.lines, b.cut, b.more, b.note = [R.Line("a", value=1.0)], [R.Line("b", value=9.0, color="bad")], 5, 7, "not limited"
    got = R.together(a, b)
    assert [x.name for x in got.lines] == ["b", "a"] and got.cut == 7 and got.more == 7 and got.note == "not limited"
    late = R._of(card(1))
    late.status = "late"
    assert R.together(got, late) is got and got.partial and R.together(R._of(card(1)), got) is got


# ---- what is not computed, and why
@pytest.mark.parametrize("target, why", [
    (ask("source = runs", queryType="PPL"), "its query is written in PPL"), (ask("from runs", queryType="esql"), "its query is written in ES|QL"),
    (ask("", rawDSLQuery="{}", editorType="code"), "its query is written in the query DSL"), (ask("", luceneQueryType="Traces"), "it shows traces"),
    (ask("app:$nowhere"), "it needs a variable chosen on the dashboard"),
    (ask("", None, [{"id": "3", "type": "filters", "settings": {"filters": [{"query": "app:$nowhere"}]}}]), "it needs a variable chosen on the dashboard"),
    (ask("", None, [{"id": "3", "type": "nested", "field": "x"}]), "it groups by nested documents"),
    (ask("", [m("derivative", "1", "2", pipelineAgg="1"), m(hide=True)]), "its measure is the change from one step to the next"),
    (ask("", [m("avg", "ms", settings={"script": "_value * 2"})]), "its measure has a script of its own"), (ask("", [m("avg")]), "one of its measures names no field"),
    (ask("", [m("top_metrics", "ms")]), "its measure (top metrics) is not one this version computes"), (ask("", [m("extended_stats", "ms", meta={"std_deviation": True})]), "its measure is a standard deviation"),
    (ask("", [m("rate", "ms", settings={"unit": "month"})]), "its rate is by month"), (ask("", [m("moving_avg", "7", "2")]), "its measure is computed from another one that is gone"),
    (ask("", [m("avg", "ms", hide=True), m("cumulative_sum", "1", "2", pipelineAgg="1")]), "its measure adds up averages"), (ask("", [m(hide=True)]), "all its measures are hidden"),
    (ask("", [m(hide=True), m("bucket_script", ident="2", pipelineVariables=[{"name": "a", "pipelineAgg": "1"}], settings={"script": "params.a / 60"})]), "its measure is a calculation of each step, not of a period"),
    (ask("", [m(hide=True), m("bucket_script", ident="2", pipelineVariables=[{"name": "a", "pipelineAgg": "1"}], settings={"script": {"inline": "Math.log(params.a)"}})]), "its measure is a script this version does not read"),
    (ask("", [m("bucket_script", ident="2", pipelineVariables=[{"name": "a", "pipelineAgg": "1"}], settings={"script": "params.a"})]), "its measure is computed from another one that is gone"),
    (ask("", [m("percentiles", "ms", hide=True), m("bucket_script", ident="2", pipelineVariables=[{"name": "a", "pipelineAgg": "1"}], settings={"script": "params.a"})]), "its measure is computed from several values at once"),
    ({**ask(), "datasource": {"type": "elasticsearch", "uid": "dark"}}, "Grafana does not say which index its datasource reads: give supagent's Grafana token the right to read datasources"),
    ({**ask(), "datasource": {"type": "loki", "uid": "logs"}, "expr": "{a=\"b\"}"}, "its datasource is loki: only Prometheus, Mimir, OpenSearch and Elasticsearch panels are computed")])
def test_the_reason_is_said(lab, target, why):
    p = panel(1, "X", target)
    spec = lab.learn(p)["1"]["spec"]
    assert spec.get("why") == why and "documents" not in spec
    r = lab.R.read_cards("admin", [card(1, spec=spec)], shared(lab.R), 5)[0]
    assert (r.status, r.reason) == ("skipped", why)


def test_one_query_not_computed_leaves_the_others(lab):
    r = lab.read(panel(1, "X", ask("app:bank"), ask("source = runs", queryType="PPL")), usual=False)
    assert lines(r) == {"number of documents": 24.0}
    r = lab.read(panel(1, "X", ask("app:bank", [m(), m("derivative", "1", "2")])), usual=False)
    assert lines(r) == {"number of documents": 24.0}


# ---- the datasource, the variables, the forms of a dashboard
def test_the_index_of_a_datasource(ctx, monkeypatch):
    from supagent.light import cards
    from supagent.light.grafquery import Unread, pattern

    assert [pattern(x) for x in ("logs-*", "[logs-]YYYY.MM.DD", "[a-]YYYY-MM[-prod]", "a-*,b-*", "[x]", "", None)] == ["logs-*", "logs-*", "a-*-prod", "a-*,b-*", "x", "", ""]
    g = Grafana({}, None, SOURCES).install(monkeypatch)
    g.tools = ("get_datasource_by_uid",)                              # (the tool's name in an older Grafana MCP server)
    s = cards.datasources()
    assert s.documents("docs") == ("runs-*", "ts") and s.documents("old") == ("audit", "@timestamp")
    g.tools = ()
    assert s.documents("docs") == ("runs-*", "ts")                    # asked once in a reading
    for uid, said in ((None, "is not known"), ("dark", "right to read datasources"), ("prom", "right to read datasources")):
        with pytest.raises(Unread, match=said):
            s.documents(uid)
    with pytest.raises(Unread):
        s.documents("dark")


def test_variables_in_a_lucene_query():
    from supagent.light.grafquery import lucene

    v = {"app": "shop|bank", "all": ".*", "one": "srv-1", "two": "my app", "top": "*"}
    assert lucene("app:$app AND host:${one}", v) == 'app:("shop" OR "bank") AND host:srv-1'
    assert lucene('app:"$app" AND x:"$all"', v) == 'app:("shop" OR "bank") AND x:*' and lucene("app:/$app/ OR h:/[[one]]/", v) == "app:/(shop|bank)/ OR h:/srv-1/"
    assert lucene("a:$two b:[[all]] c:${app:regex} d:$top", v) == 'a:"my app" b:* c:(shop|bank) d:*' and lucene("a:$other", v) is None and lucene("", v) == ""


def test_the_filters_of_a_dashboard(lab):
    v = [{"type": "adhoc", "name": "f", "datasource": {"uid": "docs"}, "filters": [{"key": "app", "operator": "=", "value": "shop"}, {"key": "status", "operator": "!=", "value": "OK"}, {"key": "x", "operator": "~"}]},
         {"type": "adhoc", "name": "g", "datasource": {"uid": "prom"}, "filters": [{"key": "app", "operator": "=", "value": "none"}]}]
    assert lines(lab.read(panel(1, "Runs", ask()), variables=v, usual=False)) == {"number of documents": 144.0}
    one = {"name": "app", "type": "query", "multi": True, "current": {"value": ["bank", "shop"]}}
    assert lines(lab.read(panel(1, "Runs", ask("app:$app")), variables=[one], usual=False)) == {"number of documents": 360.0}


def test_a_dashboard_of_the_new_form_and_an_old_one(lab):
    q = {"kind": "PanelQuery", "spec": {"refId": "A", "hidden": False, "query": {"kind": "DataQuery", "group": "elasticsearch", "datasource": {"name": "docs"},
                                                                               "spec": {"query": "app:bank", "metrics": [m()], "bucketAggs": [by("app"), TIME]}}}}
    hidden = {"spec": {**q["spec"], "hidden": True}}
    new = {"elements": {"p": {"kind": "Panel", "spec": {"id": 4, "title": "Runs", "vizConfig": {"group": "stat", "spec": {}}, "data": {"spec": {"queries": [q, hidden]}}}}}}
    spec = lab.learn(**new)["4"]["spec"]
    assert [len(x["parts"]) for x in spec["documents"]] == [1] and spec["documents"][0]["index"] == "runs-*"
    old = {"id": 1, "title": "Old", "type": "graph", "datasource": "Runs", "targets": [{k: v for k, v in ask("app:shop").items() if k != "datasource"}, {**ask(), "hide": True}]}
    assert lines(lab.read(old, usual=False)) == {"number of documents": 336.0}


# ---- the small calculator
@pytest.mark.parametrize("text, value", [("params.a / params.b * 100", 50.0), ("return (double) params['a'] - -1;", 3.0), ("params.b > 3 && params.a == 2 ? 1 : 0", 1.0), ("a + b * 2 - 1.5d", 8.5),
                                         ("params.a >= 5 || params.b != 4 ? 7 : (params.a <= 2 ? 8 : 9)", 8.0), ("params.c > 0 ? params.a / params.c : 0", 0.0), ("a < b", 1.0)])
def test_a_script(text, value):
    from supagent.light.grafquery import calculated

    assert calculated(text, {"a": 2.0, "b": 4.0, "c": 0.0}) == pytest.approx(value)


@pytest.mark.parametrize("text", ["", "a +", "a b", "Math.max(a, b)", "x", "(a", "a ? b", "a; b = 3", "__import__('os')", "a ** b", "a @ b"])
def test_a_script_not_read(text):
    from supagent.light.grafquery import calculated

    with pytest.raises(ValueError):
        calculated(text, {"a": 2.0, "b": 4.0})


def test_a_ratio_without_a_value_is_left_out(lab):
    r = lab.read(panel(1, "X", ask("app:nobody", [m("sum", "ms", hide=True), m(ident="2", hide=True), m("bucket_script", ident="3", pipelineVariables=[
        {"name": "a", "pipelineAgg": "1"}, {"name": "b", "pipelineAgg": "2"}], settings={"script": "params.a / params.b"})])), usual=False)
    assert r.lines == [] and r.status == "empty"


# ---- the pages and the full agent
def test_the_documentation_says_what_it_shows(lab):
    from supagent.light import docs, ready

    row = lab.learn(panel(1, "Failed runs", ask("status:FAILED", [m("avg", "ms")], [by("app"), TIME]), unit="ms", steps=[("red", 9)]))["1"]
    c = card(1, spec=row["spec"])
    c.uses = row["uses"]
    assert docs.panel(c) == ("Average of ms in `runs-*` (ms)", "`app`", "red from 9") and ready._source_of(c) == "runs-*"


def test_the_full_agent_reads_them_at_a_moment(lab, monkeypatch):
    from supagent import dashlist, grafana as G

    calm, shown = panel(1, "Runs of the bank", ask("app:bank", [m("max", "ms")]), steps=[("red", 40)]), panel(2, "Runs in PPL of the bank", ask("source=runs", queryType="PPL"))
    empty = panel(3, "Nobody at the bank", ask("app:nobody"))
    lab.learn(calm, shown, empty)
    monkeypatch.setattr(G, "alert_rules", lambda **k: [])
    out = {x["panel"]: x for x in G.watch(subject="bank", at="2026-09-24T21:00:00Z")["panels"]}
    x = out["Runs of the bank"]
    assert x["series"] == [{"name": "maximum of ms", "value": 50.0, "color": "orange", "threshold": "red from 40 (its peak)"}] and x["period"] == "the hour before"
    assert x["query"] == "max of ms where app:bank" and out["Runs in PPL of the bank"]["value"] == "its query is written in PPL"
    assert out["Nobody at the bank"]["series"] == [{"name": "number of documents", "value": 0.0}]      # none is an answer
    from supagent.light import cards

    monkeypatch.setattr(cards, "_grafana_panels", lambda *a: (_ for _ in ()).throw(OSError("connection refused")))
    assert {x["error"] for x in G.watch(subject="bank", at="now-2h")["panels"]} == {"its server cannot be reached"}
    assert dashlist.reading("grafana") is not None and G._documents_then([], "now") == []
