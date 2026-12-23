"""A Kibana visualization computed by the code (light/osdquery.py): its query language, its filters, its aggregations, on
documents in memory; each figure is counted by hand here."""
from __future__ import annotations

import json

import pytest

from played import OpenSearch, compute, matches

DOCS = [
    {"ts": "2026-09-24T10:00:00+00:00", "app": "RISK", "status": "FAILED", "ms": 100, "host": "srv-1", "msg": "disk full"},
    {"ts": "2026-09-24T11:00:00+00:00", "app": "RISK", "status": "OK", "ms": 300, "host": "srv-2", "msg": "done"},
    {"ts": "2026-09-24T12:00:00+00:00", "app": "PAY", "status": "FAILED", "ms": 5000, "host": "srv-1", "msg": "timeout"},
    {"ts": "2026-09-24T13:00:00+00:00", "app": "PAY", "status": "OK", "ms": 200, "host": "srv-3"},
    {"ts": "2026-09-24T14:00:00+00:00", "app": "PAY", "status": "OK", "ms": 200, "host": "srv-3", "msg": "done"},
    {"ts": "2026-09-17T10:00:00+00:00", "app": "HR", "status": "OK", "ms": 50, "host": "srv-9", "msg": "done"},
]


@pytest.fixture()
def Q(app):
    from supagent.light import osdquery

    return osdquery


def hits(q):
    return [i for i, d in enumerate(DOCS) if matches(q, d)]


# ---- the language
@pytest.mark.parametrize("text, found", [
    ("", [0, 1, 2, 3, 4, 5]), ("status:FAILED", [0, 2]), ('status:"FAILED" and app:RISK', [0]), ("app:RISK or app:HR", [0, 1, 5]),
    ("app:(RISK or HR)", [0, 1, 5]), ("not status:OK", [0, 2]), ("status:OK and not app:PAY", [1, 5]), ("ms > 200", [1, 2]), ("ms >= 200 and ms < 5000", [1, 3, 4]),
    ("ms <= 50", [5]), ("msg:*", [0, 1, 2, 4, 5]), ("host:srv-*", [0, 1, 2, 3, 4, 5]), ("(app:PAY or app:HR) and status:OK", [3, 4, 5]), ('"disk full"', [0]),
    ("timeout", [2]), ("tim*", [2]), ("status:OK app:PAY", [3, 4]), ("app:(PAY and not HR)", [2, 3, 4]), ("app:(RISK and PAY)", []), ('msg:"disk full"', [0]),
    ("app:RISK OR status:FAILED", [0, 1, 2])])
def test_the_query_language_finds_what_kibana_finds(Q, text, found):
    assert hits(Q.dql(text)) == found


@pytest.mark.parametrize("text", ["(app:RISK", "app:", "app:(RISK", "app:()", "ms > ", "app:RISK)", "and", "app:RISK and", ":x"])
def test_a_query_that_cannot_be_read_is_refused_not_guessed(Q, text):
    with pytest.raises(Q.QueryError):
        Q.dql(text)


def test_saved_queries_of_each_age(Q):
    assert Q.query_of({"query": "a:1", "language": "lucene"}) == {"query_string": {"query": "a:1", "analyze_wildcard": True}}
    assert Q.query_of("a:1")["query_string"]["query"] == "a:1" and Q.query_of({"query": "*", "language": "kuery"}) is None
    assert Q.query_of({"query": {"match_all": {}}}) == {"match_all": {}} and Q.query_of({"query": {}}) is None and Q.query_of(None) is None
    with pytest.raises(Q.QueryError):
        Q.query_of({"query": "SELECT 1", "language": "SQL"})


def test_the_filter_pills(Q):
    pills = [{"meta": {"disabled": True, "key": "app", "type": "phrase", "params": {"query": "HR"}}}, "not a pill",
             {"meta": {"negate": True}, "query": {"match_phrase": {"app": "HR"}}}, {"meta": {"key": "app", "type": "phrases", "params": ["RISK", "PAY"]}},
             {"meta": {"key": "msg", "type": "exists"}}, {"meta": {"key": "status", "type": "phrase", "params": "OK"}}, {"meta": {}, "range": {"ms": {"gte": 200}}}]
    got = Q.filters_of(pills)
    assert hits({"bool": {"filter": got}}) == [1, 4] and len(got) == 5
    assert Q.filters_of([{"meta": {"key": "app", "type": "phrase", "params": {"query": "HR"}}}]) == [{"match_phrase": {"app": "HR"}}] and Q.filters_of(None) == []
    with pytest.raises(Q.QueryError):
        Q.filters_of([{"meta": {"type": "spatial"}, "geo_shape": {}}])
    assert Q.source_of('{"filter": [{"meta": {"type": "spatial"}}]}')["why"] and Q.source_of("not json") == {"filter": []} and Q.source_of(None) == {"filter": []}


# ---- the visualizations
PATTERNS = {"ip": {"title": "jobs-*", "time": "ts"}, "no-time": {"title": "ref", "time": None}}
WINDOWS = [("now", "2026-09-24T00:00:00+00:00", "2026-09-25T00:00:00+00:00"), ("w1", "2026-09-17T00:00:00+00:00", "2026-09-18T00:00:00+00:00")]


def vis(state, query="", language="kuery", filters=(), pattern="ip", kind="visualization", refs=(), **attributes):
    return {"type": kind, "id": "v", "attributes": {"title": "V", **({"visState": json.dumps(state)} if state is not None else {}), "kibanaSavedObjectMeta": {
        "searchSourceJSON": json.dumps({"query": {"query": query, "language": language}, "filter": list(filters)})}, **attributes},
        "references": ([{"name": "i", "type": "index-pattern", "id": pattern}] if pattern else []) + list(refs)}


def agg(ident, kind, schema="metric", **params):
    return {"id": str(ident), "type": kind, "schema": schema, "params": params}


def figures(Q, obj, searches=None, shared=None, docs=DOCS):
    """{window: {name, series...: value}} of a visualization, computed on the documents."""
    spec = Q.compile_object(obj, PATTERNS, searches or {}, shared)
    assert "why" not in spec, spec
    es = OpenSearch({"jobs-2026": docs})
    got = Q.rows(spec, es.search(spec["index"], Q.body(spec, WINDOWS)))
    return {w: {k: v for k, (_n, v) in x.items()} for w, x in got.items()}, spec


def test_a_count_per_application(Q):
    got, spec = figures(Q, vis({"type": "histogram", "aggs": [agg(1, "count"), agg(2, "date_histogram", "segment", field="ts"),
                                                              agg(3, "terms", "group", field="app.keyword", size=5)]}, "status:*"))
    assert got == {"now": {("number of documents", "PAY"): 3.0, ("number of documents", "RISK"): 2.0}, "w1": {("number of documents", "HR"): 1.0}}
    assert spec["index"] == "jobs-*" and not Q.lowest(spec)


def test_measures_with_their_names(Q):
    got, _s = figures(Q, vis({"type": "metric", "aggs": [agg(1, "avg", field="ms", customLabel="Mean time"), agg(2, "max", field="ms"), agg(3, "cardinality", field="host"),
                                                         agg(4, "median", field="ms"), agg(5, "sum", field="ms")]}))
    now = got["now"]
    assert now[("Mean time",)] == 1160.0 and now[("maximum of ms",)] == 5000 and now[("number of distinct host",)] == 3 and now[("median of ms",)] == 200
    assert len(now) == 4                                                                  # four measures at most
    got, _s = figures(Q, vis({"type": "metric", "aggs": [agg(1, "percentiles", field="ms", percents=[50, 95])]}))
    assert got["now"] == {("p50 ms",): 200.0, ("p95 ms",): 5000.0}


def test_the_slowest_are_not_the_busiest(Q):
    """(Read as the names with the most documents before 0.14: "the slowest" was the busiest.)"""
    docs = [{"ts": "2026-09-24T10:00:00+00:00", "app": f"A{i:03d}", "ms": 1} for i in range(400)] + [
        {"ts": "2026-09-24T10:00:00+00:00", "app": "ZZ-SLOW", "ms": 9999}]
    top = {"type": "table", "aggs": [agg(1, "avg", field="ms"), agg(2, "terms", "bucket", field="app", size=5, order="desc", orderBy="1")]}
    got, spec = figures(Q, vis(top), docs=docs * 2)
    assert max(got["now"], key=got["now"].get)[1] == "ZZ-SLOW" and spec["parts"][0]["buckets"][0]["by"] == {"type": "avg", "field": "ms"}
    for by, want in (("custom", {"type": "max", "field": "ms"}), ("_key", "key"), ("1.95", {"type": "percentiles", "field": "ms", "percent": "95"}), ("_count", None), ("9", None)):
        first = agg(1, "percentiles", field="ms", percents=[95]) if by == "1.95" else agg(1, "avg", field="ms")
        got, spec = figures(Q, vis({"type": "table", "aggs": [first, agg(2, "terms", "bucket", field="app", size=5, order="desc", orderBy=by, orderAgg={
            "type": "max", "params": {"field": "ms"}})]}), docs=docs)
        assert spec["parts"][0]["buckets"][0].get("by") == want and got["now"]
    median = figures(Q, vis({"type": "table", "aggs": [agg(1, "median", field="ms"), agg(2, "terms", "bucket", field="app", size=5, order="desc", orderBy="1")]}), docs=docs)[0]
    assert max(median["now"], key=median["now"].get)[1] == "ZZ-SLOW"


def test_the_ones_with_the_least(Q):
    docs = [{"ts": "2026-09-24T10:00:00+00:00", "app": f"D{i}", "ms": i * 10} for i in range(1, 30)]
    low = vis({"type": "table", "aggs": [agg(1, "min", field="ms"), agg(2, "terms", "bucket", field="app", size=3, order="asc", orderBy="1")]})
    got, spec = figures(Q, low, docs=docs)
    assert Q.lowest(spec) and Q.shown_first(spec) == 3 and min(got["now"].values()) == 10
    rare = Q.compile_object(vis({"type": "table", "aggs": [agg(1, "count"), agg(2, "terms", "bucket", field="app", size=3, order="asc")]}), PATTERNS, {})
    assert Q.body(rare, WINDOWS)["aggs"]["p0"]["aggs"]["b"]["terms"]["order"] == {"_count": "asc"} and Q.lowest(rare)


def test_two_levels_ranges_and_filters(Q):
    got, spec = figures(Q, vis({"type": "table", "aggs": [agg(1, "count"), agg(2, "terms", "bucket", field="app", size=5), agg(3, "terms", "bucket", field="status", size=5),
                                                          agg(4, "terms", "bucket", field="host", size=5)]}))
    assert got["now"][("number of documents", "PAY", "OK")] == 2 and all(len(k) == 3 for k in got["now"]) and Q.shown_first(spec) == 5 * 4
    got, _s = figures(Q, vis({"type": "pie", "aggs": [agg(1, "count"), agg(2, "range", "segment", field="ms", ranges=[{"from": 0, "to": 200}, {"from": 200}])]}))
    assert sorted(got["now"].values()) == [1.0, 4.0]
    got, spec = figures(Q, vis({"type": "pie", "aggs": [agg(1, "count"), agg(2, "filters", "segment", filters=[
        {"label": "bad", "input": {"query": "status:FAILED", "language": "kuery"}}, {"input": {"query": "", "language": "kuery"}}])]}))
    assert got["now"] == {("number of documents", "bad"): 2.0, ("number of documents", "all"): 5.0}
    spec["parts"][0]["buckets"][0]["asc"] = True
    assert Q.shown_first(spec) == 2


def test_the_dashboards_and_the_saved_searchs_conditions_apply(Q):
    search = {"type": "search", "id": "s", "attributes": {"kibanaSavedObjectMeta": {"searchSourceJSON": json.dumps({"query": {"query": "status:OK", "language": "kuery"}})}},
              "references": [{"name": "i", "type": "index-pattern", "id": "ip"}]}
    obj = vis({"type": "metric", "aggs": [agg(1, "count")]}, pattern=None, refs=[{"name": "search_0", "type": "search", "id": "s"}], savedSearchRefName="search_0")
    got, _s = figures(Q, obj, {"s": search}, {"filter": [{"match": {"app": "PAY"}}]})
    assert got["now"] == {("number of documents",): 2.0}
    got, _s = figures(Q, {**search, "attributes": {**search["attributes"], "title": "S"}})
    assert got["now"] == {("number of documents",): 3.0}


def test_visbuilder_tsvb_and_thresholds(Q):
    built = vis(None, kind="visualization-visbuilder", visualizationState=json.dumps({"activeVisualization": {"name": "metric", "aggConfigParams": [agg(1, "sum", field="ms")]}}))
    assert figures(Q, built)[0]["now"] == {("sum of ms",): 5800.0}
    series = [{"label": "Failed", "metrics": [{"type": "count"}], "filter": {"query": "status:FAILED", "language": "kuery"}, "split_mode": "terms", "terms_field": "app", "terms_size": 3},
              {"metrics": [{"type": "avg", "field": "ms"}]}, {"metrics": [{"type": "count"}], "hidden": True}, {"metrics": [{"type": "avg", "field": "ms"}, {"type": "derivative"}]}]
    tsvb = vis({"type": "metrics", "params": {"index_pattern": {"id": "ip"}, "time_field": "ts", "filter": {"query": "app:*", "language": "kuery"}, "series": series}}, pattern=None)
    assert figures(Q, tsvb)[0]["now"] == {("Failed", "RISK"): 1.0, ("Failed", "PAY"): 1.0, ("avg of ms",): 1160.0}
    line = Q.compile_object(vis({"type": "line", "params": {"thresholdLine": {"show": True, "value": 5}, "gauge": {"colorsRange": [{"from": 0, "to": 3}, {"to": 9}]}}, "aggs": [agg(1, "count")]}),
                            PATTERNS, {})
    assert line["levels"] == [[5, None]]
    gauge = Q.compile_object(vis({"type": "gauge", "params": {"gauge": {"colorsRange": [{"from": 0, "to": 3}, {"to": 9}]}}, "aggs": []}), PATTERNS, {})
    assert gauge["levels"] == [[0, 3]] and gauge["parts"][0]["metrics"][0]["type"] == "count"


@pytest.mark.parametrize("obj, why", [
    (vis({"type": "markdown"}), "a text"), (vis({"type": "vega"}), "Vega"), (vis({"type": "line", "aggs": [agg(1, "derivative")]}), "derivative"),
    (vis({"type": "metric", "aggs": [agg(1, "avg", field="ms", json='{"script": "doc.ms * 2"}')]}), "JSON input"),
    (vis({"type": "metric", "aggs": [agg(1, "count")]}, pattern=None), "index pattern is gone"), (vis({"type": "metric", "aggs": [agg(1, "count")]}, pattern="no-time"), "no time field"),
    (vis({"type": "metric", "aggs": [agg(1, "count")]}, "(a:1"), "query is not one"), (vis({"type": "metric", "aggs": [agg(1, "count")]}, "x", "PPL"), "ppl"),
    (vis({"type": "metrics", "params": {"index_pattern": "jobs-*", "time_field": "ts", "series": [{"metrics": [{"type": "math"}]}]}}), "TSVB series"),
    (vis({"type": "metrics", "params": {"index_pattern": "jobs-*", "time_field": "ts", "filter": {"query": "(", "language": "kuery"}, "series": []}}), "query is not one")])
def test_what_is_not_computed_says_why(Q, obj, why):
    assert why in Q.compile_object(obj, PATTERNS, {})["why"]


def test_a_period_with_more_names_than_read_is_known(Q):
    docs = [{"ts": "2026-09-24T10:00:00+00:00", "app": f"A{i}", "ms": 1} for i in range(150)] + [{"ts": "2026-09-17T10:00:00+00:00", "app": "A1", "ms": 1}]
    spec = Q.compile_object(vis({"type": "pie", "aggs": [agg(1, "count"), agg(2, "terms", "segment", field="app", size=5)]}), PATTERNS, {})
    answer = OpenSearch({"jobs-1": docs}).search("jobs-*", Q.body(spec, WINDOWS))
    assert Q.cut(answer, "now") and not Q.cut(answer, "w1") and not Q.cut({}, "now")
    assert Q.rows(spec, {}) == {}
    empty = {"aggregations": {"p0": {"buckets": {"now": {"doc_count": 0, "m0": {"value": None}}}}}}
    assert Q.rows({"parts": [{"metrics": [{"type": "avg", "field": "ms", "name": "x"}]}]}, empty) == {"now": {}}
    assert compute({"m": {"avg": {"field": "ms"}}}, []) == {"m": {"value": None}}
