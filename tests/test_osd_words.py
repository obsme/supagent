"""What a Kibana (OpenSearch Dashboards) visualization computes, said in words, for every kind of aggregation, filter and chart it has;
and what its server's odd answers become."""
from __future__ import annotations

import json

import pytest


def _vis(vtype, params=None, aggs=(), **attrs):
    return {"id": "v", "type": "visualization", "attributes": {"title": "A chart", "visState": json.dumps({"type": vtype, "params": params or {}, "aggs": list(aggs)}), **attrs}}


M = lambda kind, **p: {"id": p.pop("id", "1"), "type": kind, "schema": "metric", "params": p}  # noqa: E731
B = lambda kind, schema="segment", **p: {"id": p.pop("id", "2"), "type": kind, "schema": schema, "params": p}  # noqa: E731


@pytest.mark.parametrize("aggs,want", [
    ([M("count")], "the number of documents"),
    ([M("percentiles", field="ms", percents=[50, 95, 99.9])], "the 50th, 95th, 99.9th percentiles of ms"),
    ([M("percentiles", field="ms", percents=["x"])], "the x percentile of ms"),
    ([M("percentiles", field="ms", percents=[1, 2, 3, 21])], "the 1st, 2nd, 3rd, 21st percentiles of ms"),
    ([M("percentile_ranks", field="ms", values=[200])], "the share of ms under 200"),
    ([M("derivative", customMetric={"type": "sum", "params": {"field": "bytes"}})], "the change of the sum of bytes"),
    ([M("avg", field="ms", id="1"), M("moving_avg", metricAgg="1", id="3")], "the average of ms, the moving average of the average of ms"),
    ([M("top_hits", field="message", sortField="@timestamp")], "the latest message (sorted by @timestamp)"),
    ([M("scripted_metric")], "scripted_metric"),
    ([B("terms", field="app", size=5, order="desc")], "the number of documents by the 5 most frequent values of app"),
    ([M("count"), B("terms", field="app", size=5, order="asc")], "the number of documents by the 5 least frequent values of app"),
    ([M("count"), B("multi_terms", fields=["app", "host"])], "the number of documents by app, host"),
    ([M("count"), B("significant_terms", field="app")], "the number of documents by the unusual values of app"),
    ([M("count"), B("histogram", field="ms", interval=50)], "the number of documents by ms in steps of 50"),
    ([M("count"), B("range", field="ms")], "the number of documents by ranges of ms"),
    ([M("count"), B("filters", filters=[{"input": {"query": "level:ERROR"}}, {}])], "the number of documents by the filters level:ERROR"),
    ([M("count"), B("filters", filters=[])], "the number of documents by filters"),
    ([M("count"), B("geohash_grid", field="place")], "the number of documents by place (place)"),
    ([M("count"), B("odd", field="x")], "the number of documents by odd of x"),
    ([M("count"), B("terms", schema="split", field="app")], "the number of documents split into charts by app"),
    ([M("count"), B("date_histogram", field="@timestamp", interval="1h"), {"id": "9", "type": "sum", "enabled": False}], "the number of documents over time (@timestamp, every 1h)"),
])
def test_what_it_computes(ctx, aggs, want):
    from supagent.osd import describe

    assert describe(_vis("line", aggs=aggs), {}, {})["computes"] == [want]


def test_a_pipeline_that_names_itself(ctx):
    from supagent.osd import _metric_words

    a = {"id": "1", "type": "derivative", "params": {"metricAgg": "1"}}
    assert _metric_words(a, {"1": a}).endswith("a metric")


@pytest.mark.parametrize("meta,rest,want", [
    ({"alias": "Prod only", "key": "x"}, {}, "Prod only (a filter named so)"), ({"key": "app", "type": "phrase", "params": {"query": "shop"}, "negate": True}, {}, "app is not shop"),
    ({"key": "app", "type": "phrases", "params": ["a", "b"]}, {}, "app is one of a, b"), ({"key": "ms", "type": "range", "params": {"gte": 1, "lt": 5}}, {}, "ms between 1 and 5"),
    ({"key": "ms", "type": "range", "params": "x", "negate": True}, {}, "ms not between None and None"), ({"key": "ms", "type": "exists", "negate": True}, {}, "ms does not exist"),
    ({"type": "custom", "negate": True}, {"query": {"match_all": {}}}, 'not a custom filter {"query": {"match_all": {}}}')])
def test_its_filters(ctx, meta, rest, want):
    from supagent.osd import _filters

    assert _filters([{"meta": meta, **rest}, {"meta": {"disabled": True}}]) == [want]


def test_its_query_and_index_pattern(ctx):
    from supagent.osd import _json, _pattern, _source, describe

    assert _source(json.dumps({"query": {"query": "level:ERROR", "language": "kuery"}, "index": "p1"})) == ("level:ERROR (DQL)", [], "p1")
    assert _source({"query": {"query": {"match": {"a": 1}}}})[0] == '{"match": {"a": 1}} (query)' and _source({"query": "app:x"})[0] == "app:x" and _source("{broken") == (None, [], None) and _json({"a": 1}) == {"a": 1}
    assert _pattern({}, {}, "logs-*") == {"title": "logs-*", "time": None} and _pattern({"references": [{"type": "index-pattern", "id": "p"}]}, {"p": {"title": "L", "time": "t"}}) == {"title": "L", "time": "t"} and _pattern({}, {}) is None
    searches = {"s": {"id": "s", "attributes": {"title": "Errors", "kibanaSavedObjectMeta": {"searchSourceJSON": {"query": "level:ERROR", "index": "p"}}}}}
    d = describe(_vis("line", aggs=[M("count")], savedSearchId="s"), {"p": {"title": "logs-*", "time": "@timestamp"}}, searches)
    assert d["query"] == "level:ERROR" and d["index pattern"] == "logs-*" and d["saved search"] == "Errors"


def test_each_kind_of_chart(ctx):
    from supagent.osd import describe

    text = lambda *a, **k: json.dumps(describe(_vis(*a, **k), {}, {}))  # noqa: E731
    d = describe(_vis("metrics", {"index_pattern": {"title": "logs-*"}, "time_field": "@timestamp", "filter": {"query": "app:shop"}, "gauge_color_rules": [{"operator": "gte", "value": 5}, {}],
                                  "series": [{"label": "Errors", "metrics": [{"id": "a", "type": "count"}, {"id": "b", "type": "avg", "field": "ms"}], "split_mode": "terms", "terms_field": "host", "filter": "level:ERROR",
                                              "override_index_pattern": 1, "series_index_pattern": "other-*"}, {"metrics": []}]}), {}, {})
    assert d["computes"] == ["Errors: the average of ms by the 10 most frequent values of host where level:ERROR (on other-*) over time", "the number of documents over time"]
    assert d["query"] == "app:shop" and d["color rules"] == ["gte 5"] and d["fields"] == ["ms", "host"] and d["index pattern"] == "logs-*"
    assert ".es(*)" in text("timelion", {"expression": ".es(*)"}) and "mark" in text("vega", {"spec": "{mark: bar}"}) and "Hello" in text("markdown", {"markdown": "Hello"})
    assert describe(_vis("input_control_vis", {"controls": [{"fieldName": "app"}, {}]}), {}, {})["computes"] == ["controls that filter the dashboard on app"]
    d = describe(_vis("gauge", {"gauge": {"colorsRange": [{"from": 0, "to": 50}]}, "thresholdLine": {"show": True, "value": 9}}, aggs=[M("count")]), {}, {})
    assert d["color ranges"] == ["0 to 50"] and d["threshold line"] == 9
    vb = {"id": "b", "type": "visualization-visbuilder", "attributes": {"title": "B", "visualizationState": json.dumps({"activeVisualization": {"name": "bar", "aggConfigParams": [M("max", field="ms")]}})}}
    assert describe(vb, {}, {})["type"] == "VisBuilder bar" and describe(vb, {}, {})["computes"] == ["the maximum of ms"]
    assert describe({"id": "s", "type": "search", "attributes": {"columns": ["app", "_source"]}}, {}, {})["computes"] == ["lists the documents with the columns app"]


def test_the_servers_answers(ctx, monkeypatch):
    import requests

    from supagent import osd as K

    class R:
        def __init__(self, code=200, body=None, text="busy"):
            self.status_code, self.body, self.text, self.headers = code, body, text, {"content-type": "text/html"}

        def json(self):
            if self.body is None:
                raise ValueError("no")
            return self.body

    said = {}
    monkeypatch.setattr(K, "base", lambda: said.get("base", "http://osd"))
    monkeypatch.setattr(requests, "get", lambda url, params=None, **k: said["answer"](dict(params)))
    for answer, words in ((R(500), "answered 500: busy"), (R(401), "refused the sign-in"), (R(302), "sent the request elsewhere"), (R(404), "no saved objects API"), (R(200), "not JSON")):
        said["answer"] = lambda p, a=answer: a
        with pytest.raises(K.OSDError, match=words):
            K.find("dashboard")
    many = [{"id": str(i)} for i in range(K.PER_PAGE + 3)]
    said["answer"] = lambda p: R(body={"total": len(many), "saved_objects": many[(p["page"] - 1) * K.PER_PAGE:p["page"] * K.PER_PAGE]})
    assert len(K.find("dashboard")) == len(many) and len(K.find("dashboard", most=2)) == 2                                     # page by page
    said["answer"] = lambda p: R(400) if p["type"] == "visualization-visbuilder" else R(body={"total": 1, "saved_objects": [{"id": p["type"], "attributes": {"title": "x"}}]})
    assert set(K.everything(cached=False)["visualizations"]) == {"visualization"}                                               # an older server has no VisBuilder
    said["answer"] = lambda p: R(500) if p["type"] == "visualization-visbuilder" else R(body={"total": 1, "saved_objects": []})
    with pytest.raises(K.OSDError):
        K.everything(cached=False)
    for b, words in (("", "no OpenSearch Dashboards is set up"), ("ftp://x", "http:// or https://")):
        said["base"] = b
        with pytest.raises(K.OSDError, match=words):
            K.find("dashboard")
