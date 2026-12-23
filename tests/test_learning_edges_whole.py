"""What the learning reads, at its edges: a source that stops in the middle, fields and labels that go together, Grafana's pages written
from every kind of dashboard and rule, the catalog and the search when a part of them is away."""
from __future__ import annotations

import datetime as dt
import types

import pytest

from test_learning_steps_whole import mine  # noqa: F401
from test_light_mode import _set
from test_readers_edges_whole import G  # noqa: F401

N = types.SimpleNamespace


def broken(*a, **k):
    raise RuntimeError("it is away")


# ------------------------------------------------------------------ the logs
def test_every_two_categories_are_read_together(ctx, monkeypatch):
    """(0.14.2) A field swapped with a narrower one kept its place for the fields after it: one pair was read twice, one never."""
    from supagent.knowledge import facets, learn_indices as L

    monkeypatch.setattr(facets, "field_rules", lambda: [("component", "C"), ("application", "A"), ("server", "S")])
    monkeypatch.setattr(facets, "field_matches", lambda rx, name: rx == name[0])
    monkeypatch.setattr(facets, "rank", lambda c: ["application", "component", "server"].index(c))
    asked = []

    def search(index, body):
        p = body["aggs"]["p"]
        asked.append((p["terms"]["field"], p["aggs"]["c"]["terms"]["field"]))
        if len(asked) == 2:
            broken()
        return {"aggregations": {"p": {"buckets": [{"key": "x", "c": {"buckets": [{"key": "y", "doc_count": 3}]}}]}}}
    fields = [N(name=n, agg_field=n, sql_type="VARCHAR") for n in ("COMP", "APP", "SERVER", "C2")] + [N(name="N", agg_field="N", sql_type="BIGINT")]
    got = L.category_pairs(N(transport=N(search=search)), "i", fields, 100)
    assert asked[:3] == [("APP", "COMP"), ("COMP", "SERVER"), ("APP", "SERVER")] and len(set(asked)) == len(asked) == 5, asked
    assert got[0]["parent"] == ["application", "APP"] and got[0]["pairs"] == [["x", "y", 3]] and len(got) == 4
    monkeypatch.setattr(facets, "field_rules", lambda: [])
    assert L.category_pairs(None, "i", fields, 100) == []


def test_small_readings_of_the_logs(ctx):
    from supagent.knowledge import learn_indices as L

    assert L._ms_to_iso(None, None) is None and L.computed_fields(N(), "i") == {} and L.prefer_dataset_time({}, {}, 1, ()) is None
    assert L.dataset_time_now(N(stats={}), None, 1, ()) is False
    conn = N(label_column="labels", label_time_column=None, table_meta=lambda i: None)
    assert L.computed_fields(conn, "i") == {}


# ------------------------------------------------------------------ the metrics
def test_a_metrics_source_that_stops(ctx):
    from supagent.knowledge import learn_metrics as M

    def stop(*a, **k):
        raise M.SourceStopped("the source does not answer any more")
    dead = N(client=N(series=stop, query=stop, label_values=stop), tz=None)
    now = 1_790_000_000_000
    for call in (lambda: M._vector(dead, "up", now), lambda: M._exists(dead, "up", 0, now), lambda: M.label_sample(dead, "up", now), lambda: M.batch_counts(dead, ["up"], now), lambda: M.batch_labels(dead, {"up": 1}, now)):
        with pytest.raises(M.SourceStopped):
            call()
    bad = N(client=N(series=broken, query=broken), tz=None)
    assert M._vector(bad, "up", now) == [] and M._exists(bad, "up", 0, 1) is False and M._first_sample(bad, "up", 0, now) is None
    assert M._iso(None, bad) is None and M.batch_counts(bad, [], now) == {} and M.batch_labels(bad, {"up": 1}, now) == {}


def test_labels_read_for_many_metrics_at_once(ctx, monkeypatch):
    from supagent.knowledge import datalinks, learn_metrics as M

    _set(learn__series_sample=100)
    asked = []

    def series(sels, a, b, limit):
        asked.append(len(sels))
        name = sels[0].split('"')[1]
        return [{"__name__": name, "app": f"a{i}"} for i in range(100 if name == "m2" else 1)]
    try:
        out = M.batch_labels(N(client=N(series=series)), {"m1": 30, "m2": 30, "big": 10 ** 9, "none": 0}, 1_790_000_000_000)
        assert asked == [1, 1] and set(out) == {"m1"}, (asked, out)              # m2 cut: read alone later
        monkeypatch.setattr(datalinks, "label_pairs", lambda s: [{"parent": ["app", "app"], "child": ["host", "host"]}])
        M.batch_labels(N(client=N(series=series)), {"m1": 1}, 1_790_000_000_000)
        assert M.PAIRS["m1"][0]["at"].startswith("2026-")
        monkeypatch.setattr(datalinks, "label_pairs", broken)
        assert M.batch_labels(N(client=N(series=series)), {"m1": 1}, 1_790_000_000_000)["m1"][1] is True
    finally:
        _set(learn__series_sample=None)
        M.PAIRS.clear()
    many = M._label_stats([{"id": str(i)} for i in range(M.LABEL_VALUES_KEPT + 5)], True)["id"]
    assert many["cardinality"].startswith(">=") and len(many["sample"]) == 20


# ------------------------------------------------------------------ the run
def test_when_the_daily_run_is_due(ctx, monkeypatch):
    from supagent.knowledge import learner as R, overview, triage

    _set(learn__enabled=False)
    assert R.due_today() is False
    _set(learn__enabled=True, learn__days=["mon"], learn__hour=5)
    try:
        assert R.due_today(dt.datetime(2026, 9, 1, 9)) is False and R.due_today(dt.datetime(2026, 9, 7, 3)) is False    # a Tuesday; before the hour
        monkeypatch.setattr(R, "running_run", lambda: None)
        _set(learn__user="zq-learner")
        assert R.learning_username() == "zq-learner"
    finally:
        _set(learn__enabled=None, learn__days=None, learn__hour=None, learn__user=None)
    assert R._flat("text") == {} and R.Steps(-1, {}).progress("x") is None
    monkeypatch.setattr(overview, "saved_hash", lambda: "h")
    monkeypatch.setattr(triage, "sort", broken)
    ended = []
    assert R._sort_after(1, N(begin=lambda n: None, end=lambda **k: ended.append(k)), {}) is True and ended == [{"error": "it is away"}]
    monkeypatch.setattr(R, "_start_run", lambda *a, **k: None)
    monkeypatch.setattr(R, "running_run", lambda: None)
    assert R._run_essential("test", None, None)["status"] == "skipped"


# ------------------------------------------------------------------ Grafana's pages
def test_what_a_query_computes_in_words(ctx):
    from supagent.knowledge import grafana_pages as P

    assert P._pct("$q") == "$q" and P._explained("no such", "h") is None and P._metric_notes(set()) == {}
    words = " ".join(P.computes("topk(5, increase(a[5m])) or delta(b[1h]) or absent(c)"))
    assert all(w in words for w in ("an increase", "a change", "the top series", "whether the series is missing")), words
    known = {"shop": ("application", "Shop")}
    assert P._values_selected([("app", "=~", "sh.*"), ("app", "!=", "shop"), ("app", "=~", "shop|x")], known)
    rule = lambda *models: {"data": [{"datasourceUid": "__expr__" if m.get("type") else "p", "model": m} for m in models]}  # noqa: E731
    assert P._condition(rule({"rawSql": "SELECT 1"}, {"type": "math", "expression": "$A > 1"})) == ("[SELECT 1]", "when $A > 1 is true")
    assert P._condition(rule({"scenarioId": "csv"}, {"type": "classic_conditions"})) == ("[csv]", "by its classic conditions")
    from supagent import grafana

    line = P._rule_line({"uid": "r", "title": "Down", "annotations": {"runbook_url": "https://wiki.example.com/down"}}, None)
    assert "Runbook: https://wiki.example.com/down" in line and grafana
    page = P.dashboard_page({"uid": "b", "title": "Shop", "variables": [{"name": "env", "type": "query", "query": "label_values(env)"}], "panels": [{"title": "Up", "type": "stat", "description (as written in Grafana)": "Is it up"}]}, {}, {})
    assert "Variables: env (query: label_values(env))" in page["content"] and "Is it up" in page["content"]


def test_pages_written_when_a_part_of_grafana_is_away(G, monkeypatch):  # noqa: F811
    from supagent import dashlist
    from supagent.knowledge import grafana_pages as P

    away = G.GrafanaError("away")
    boards = [{"uid": f"zq{i}", "title": f"B{i}"} for i in range(3)]
    monkeypatch.setattr(P, "_all_dashboards", lambda n: (boards, {}))
    monkeypatch.setattr(G, "folders", lambda cached=True: [{"uid": "f1", "title": "F1", "path": "F1"}, {"uid": "f2", "title": "F2", "path": "F2"}])
    monkeypatch.setattr(P, "_sources", dict)
    G.says["get_dashboard_by_uid"] = lambda a: {"dashboard": {"uid": a["uid"], "title": a["uid"], "panels": [{"title": "Up", "type": "stat", "targets": [{"expr": "up"}]}]}} if a["uid"] == "zq0" else away
    rules = {"rules": [{"uid": f"r{i}", "title": f"R{i}", "folder_uid": "f1"} for i in range(200)]}

    def read(a):
        if a["operation"] == "get":
            return {"rule": {"uid": a["rule_uid"], "title": a["rule_uid"], "data": []}}
        return rules if "folder_uid" not in a else ({"rules": rules["rules"][:2]} if a["folder_uid"] == "f1" else away)
    G.says["alerting_rules_read"] = read
    G.says["alerting_manage_routing"] = {"receiver": "ops"}

    def dates(condensed):
        raise away
    monkeypatch.setattr(P, "_dates", dates)
    monkeypatch.setattr(dashlist, "record", broken)
    monkeypatch.setattr(P, "_explain", broken)
    _set(grafana__max_dashboards=2)
    try:
        out, _keep, stats = P.pages(object(), 5)
        assert stats["dashboards"] == 1 and stats["explain_errors"] == 1 and stats["list"] == {"error": "it is away"} and stats["rules"] == 2 and len(out) == 2, stats
        assert P.listing()
    except RuntimeError as ex:
        assert str(ex) == "it is away"                                           # listing() says its own failure
    finally:
        _set(grafana__max_dashboards=None)


# ------------------------------------------------------------------ the catalog
def test_the_catalog_refuses_what_it_cannot_read(ctx, monkeypatch, tmp_path):
    from superset.extensions import db

    from supagent.knowledge import catalog as C
    from supagent.models import Entry

    for kind, text in (("relationships", "- 1"), ("metrics", "label_relationships: 3")):
        with pytest.raises(C.CatalogError):
            C.parse_entry(kind, "yaml", text)
    assert C.parse_entry("glossary", "yaml", "") == {} and C.parse_entry("relationships", "yaml", "") == [] and C.parse_entry("relationships", "yaml", "label_relationships: [{label: a}]") == [{"label": "a"}]
    for values, more in (({"title": "x", "classification": "zq"}, {}), ({"title": "x", "classification": "glossary"}, {"entry_id": -1})):
        with pytest.raises(C.CatalogError):
            C.save_entry(values, by="admin", **more)
    with pytest.raises(C.CatalogError, match="mapping"):
        C.import_catalog("- 1")
    try:
        assert C.import_catalog("glossary: {ZQT: a word of the tests}", "admin")["added"] == 1
        again = C.import_catalog("glossary: {ZQT: another word}", "admin")
        assert again["updated"] == 1, again
        e = db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.content.like("%another word%")).one()
        with pytest.raises(C.CatalogError, match="changed meanwhile"):
            C.delete_entry(e.id, "admin", expected_version=e.version + 5)
        assert C.import_catalog("indices: {}", "admin", mode="replace")["deleted"] >= 1
    finally:
        db.session.query(Entry).delete()
        db.session.commit()
        C.invalidate()
    f = tmp_path / "catalog.yaml"
    f.write_text("glossary: {A: b}")
    monkeypatch.setenv("SUPAGENT_CATALOG", str(f))
    assert C._from_file() == {"glossary": {"A": "b"}}
    monkeypatch.setattr(db.session, "query", broken)
    monkeypatch.setattr(db.session, "get", broken)
    assert C._from_entries() == (None, [], []) and C._from_document() is None


# ------------------------------------------------------------------ the search, and which database a question is about
def test_the_search_when_a_part_is_away(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import rerank, search as S

    assert S._lexical(None, []) == [] and S.link_of("superset:other:1") is None
    text = "Source: https://wiki.example.com/x\n" + "short text"
    assert S.excerpt(text, "short", 40).endswith("short text")
    monkeypatch.setattr(S, "_search", lambda *a, **k: [{"title": "a"}, {"title": "b"}])
    monkeypatch.setattr(rerank, "enabled", lambda: True)
    monkeypatch.setattr(rerank, "rerank", lambda q, found: found[::-1])
    assert [x["title"] for x in S.search_all("q")] == ["b", "a"]
    monkeypatch.setattr(db.session, "get", broken)
    assert S._superset_allowed(N(ref="superset:chart:1", kind="chart")) is False


def test_which_database_a_chart_or_a_call_reads(ctx, monkeypatch):
    from superset.extensions import db, security_manager as sm

    from supagent.knowledge import scope as S

    assert S._chart_tables(N(datasource_type="other", datasource_id=1)) == (None, set()) == S._chart_tables(N(datasource_type="table", datasource_id=-5))
    monkeypatch.setattr(sm, "can_access_chart", lambda c: False)
    assert S._usable(N(), None) == (None, set())
    monkeypatch.setattr(sm, "can_access_chart", broken)
    assert S._usable(N(), None) == (None, set())
    monkeypatch.setattr(sm, "can_access_chart", lambda c: True)
    assert S._usable(N(datasource_type="other", datasource_id=1), None) == (None, set())
    for name, req in (("open_sql_lab_with_context", {"database_connection_id": 3, "sql": "SELECT a FROM jobs"}), ("export_excel", {"database": 3, "sql": "SELECT a FROM jobs"})):
        assert S.call_target(name, {"request": req}) == (3, {"jobs"}), name
    assert S.call_target("execute_sql", {"request": None}) is not None and S.call_target("generate_chart", {"dataset_id": "x"}) == (None, set()) == S.call_target("generate_chart", {"dataset_id": -4}) == S.call_target("other", {}) == S.call_target("execute_sql", {"sql": ""})
    scope = N(charts=set(), names={}, lines=[], bind=lambda *a: None)
    board = N(id=1, dashboard_title="B", slices=[N(id=2, datasource_type="other", datasource_id=None)])
    monkeypatch.setattr(db.session, "get", lambda model, i: {1: board, 2: board.slices[0]}.get(i))
    for can in (lambda b: False, broken, lambda b: True):
        monkeypatch.setattr(sm, "can_access_dashboard", can)
        S.bind_charts(scope, [2, 9], [9, 1], "said")
    assert scope.lines == [] and scope.charts == set()


# ------------------------------------------------------------------ the days a question and a query name
def test_days_that_do_not_exist_and_periods_to_come(ctx, monkeypatch):
    from supagent.knowledge import period as P

    today = dt.date(2026, 12, 23)
    assert P._explicit("jobs of 2026-02-31", today) == [] and P.named_days("orders of 2026-02-31, orders of 31 February", ["ORDER_DATE"], today) == {}
    assert P.as_day("soon") == "soon" and P.as_day("2026-02-31") == "2026-02-31" and P.as_day("2030-01-01 22:00") == "2030-01-02"
    assert P.future_start("How many orders will we get next month?", today) == dt.date(2027, 1, 1) == P.future_start("What revenue will we make next year?", today)
    assert P.future_unsaid("How many orders will we get next week?", "7", ["d > '2026-02-31'", "d > '2026-12-01'"], today) == dt.date(2026, 12, 28)
    monkeypatch.setattr(P, "_timed_date_fields", lambda tables: {"D": "2026-09-23 08:00", "E": "x"})
    assert P.day_equality("SELECT 1 FROM t WHERE D = '2026-02-31'", {"t"}) is None and "holds a date and a time" in P.day_equality("SELECT 1 FROM t WHERE D = '2026-02-28'", {"t"})
    assert P.active_refusal("execute_sql", {}) is None and P.active_refusal("execute_sql", {"request": {"sql": "SELECT 1"}}) is None and P.refusal("jobs of yesterday", "execute_sql", {}, today) is None
    assert P.follow_up_text("and yesterday?", ["jobs of 1 September and 3 September and 5 October"], today) is None
    monday = [x for x in P._explicit("how many each monday, and last monday", today)]
    assert len(monday) == 1


def test_small_readings_of_a_repository(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import index as I, projects as R

    assert R._expand("web[aa:cc]") == ["web[aa:cc]"] and R._expand("web[01:02]") == ["web01", "web02"] and R._expand("db-[a:c]") == ["db-a", "db-b", "db-c"]
    assert R._host_of("http://FRONTEND_IP:80") is None and R._host_of("http://127.0.0.1:80") is None and R._host_of("http://shop.example.com:80/x") == ("shop", 80, "http")
    assert R.inventory_place("shop/hosts-prod") == ("prod", "shop"), R.inventory_place("shop/hosts-prod")
    long = "def a():\n    return 1\n\n\ndef b():\n" + "    x = 1\n" * 200 + "\n\ndef c():\n    return 2\n"
    pieces = I.split_code(long, [{"line": n, "name": x, "kind": "function"} for n, x in ((1, "a"), (5, "b"), (208, "c"))], 300)
    assert pieces[0][0] == "a" and pieces[1][0] == "b" and pieces[-1][0] == "c" and len(pieces) > 4
    monkeypatch.setattr(db.session, "query", broken)
    assert I._unit_context(1) == {}
