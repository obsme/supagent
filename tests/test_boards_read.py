"""The dashboards of a large platform read into the light mode's table (light/cards.py): nothing read is lost, one fault costs
one dashboard or one panel, a reading cut by its time limit goes on at the next one, what is not read is counted and said."""
from __future__ import annotations

import datetime as dt
import json
import threading
import time

import pytest

from played import Grafana, panel


@pytest.fixture()
def boards(ctx, monkeypatch):
    """An empty table; only the systems a test turns on are configured."""
    from superset.extensions import db

    from supagent.light import cards
    from supagent.models import BoardCard, Meta

    def clean():
        db.session.rollback()
        db.session.query(BoardCard).delete()
        db.session.query(Meta).filter(Meta.key == cards.STATE).delete()
        db.session.commit()

    clean()
    on = {"grafana"}
    monkeypatch.setattr(cards, "configured", lambda s: s in on)
    monkeypatch.setattr(cards, "switched_on", lambda s: s in on)
    cards.test_on = on
    yield cards
    clean()


def rows(system="grafana", panels=False):
    from superset.extensions import db

    from supagent.models import BoardCard

    q = db.session.query(BoardCard).filter(BoardCard.system == system)
    return {c.board if not c.panel else (c.board, c.panel): c for c in q if bool(c.panel) == panels}


def many(n, **more):
    return {f"u{i:04d}": {"title": f"Board {i:04d}", "panels": [panel(1, "Up"), panel(2, "Errors", "sum(rate(errors_total[5m]))")], **more} for i in range(n)}


# ---- a large Grafana
def test_a_grafana_not_read_whole_in_time_goes_on_where_it_stopped(boards, monkeypatch):
    g = Grafana(many(100), slow=0.02).install(monkeypatch)
    monkeypatch.setattr(boards, "datasources", lambda: boards.Datasources(g.sources))
    seen = []
    for turn in range(12):
        found = boards.grafana_rows(time.time() + 0.12, waiting=(boards.state().get("grafana") or {}).get("waiting"), known=set(rows()))
        res = boards._write("grafana", found)
        boards._note(lambda st, f=found: st.update(grafana={"waiting": f.waiting}))
        seen.append((res["dashboards"], len(found.waiting)))
        if not found.waiting:
            break
    assert seen[0][0] >= 20 and seen[0][1] == 100 - seen[0][0] and turn > 0           # the first ones are there at once
    assert [a for a, _b in seen] == sorted(a for a, _b in seen) and seen[-1][0] == 100    # none is lost on the way
    assert len(g.read) == 100                                                         # and none read twice before all were once
    assert len(rows(panels=True)) == 200


def test_the_state_says_how_many_are_read_and_the_rest_comes_soon(boards, monkeypatch):
    g = Grafana(many(60), slow=0.05).install(monkeypatch)
    real = boards.grafana_rows
    monkeypatch.setattr(boards, "grafana_rows", lambda until, w, k: real(time.time() + 0.12, w, k))
    first = boards.sync()["grafana"]
    st = boards.state()["grafana"]
    assert first["listed"] == 60 and first["left"] == 60 - first["dashboards"] and st["left"] == first["left"] and "running" in boards.state()
    assert boards.due() == []                                                         # not at once...
    monkeypatch.setattr(boards, "AGAIN_S", 0)
    assert boards.due() == ["grafana"]                                                # ...a minute later, not in an hour
    monkeypatch.setattr(boards, "grafana_rows", real)
    g.slow = 0
    assert boards.sync()["grafana"]["dashboards"] == 60 and "left" not in boards.state()["grafana"] and boards.due() == []


def test_a_dashboard_that_does_not_answer_keeps_its_rows_and_is_counted(boards, monkeypatch):
    g = Grafana(many(30)).install(monkeypatch)
    boards.sync()
    del g.boards["u0007"]                                                             # deleted in Grafana
    g.broken = {"u0003": "get dashboard: 403 forbidden", "u0004": "timeout"}
    res = boards.sync()["grafana"]
    assert res["failed"] == 2 and "Board 0003: get dashboard: 403" in res["why"] and res["dashboards"] == 29
    assert "u0003" in rows() and ("u0004", "2") in rows(panels=True) and "u0007" not in rows()


def test_when_no_dashboard_answers_it_is_an_error_and_everything_stays(boards, monkeypatch):
    g = Grafana(many(30)).install(monkeypatch)
    boards.sync()
    g.broken = {u: "401 unauthorized" for u in g.boards}
    res = boards.sync()["grafana"]
    assert "401 unauthorized" in res["error"] and len(rows()) == 30
    st = boards.state()["grafana"]
    assert st["dashboards"] == 30 and st["error"] and boards.due() == []
    monkeypatch.setattr(boards, "RETRY_S", 0)
    assert boards.due() == ["grafana"]
    g.broken = {u: "401" for u in list(g.boards)[:30]}
    g.boards = dict(list(g.boards.items())[:5])                                       # fewer than twenty: the same
    assert "error" in boards.sync()["grafana"] and len(rows()) == 30


def test_the_ones_past_the_most_are_said(boards, monkeypatch):
    Grafana(many(30)).install(monkeypatch)
    monkeypatch.setattr(boards, "BOARDS_MAX", 25)
    res = boards.sync()["grafana"]
    assert (res["listed"], res["dashboards"], res["over"]) == (30, 25, 5)
    res = boards.sync()["grafana"]                                                    # known ones last: the five others are not forgotten
    assert res["dashboards"] == 30


def test_a_panel_nobody_expected_costs_that_panel_only(boards, monkeypatch):
    odd = {"id": 9, "title": "Odd", "type": "timeseries", "fieldConfig": {"defaults": {"thresholds": {"steps": "none"}}},
           "targets": [{"expr": "up"}]}
    Grafana({"a": {"title": "A", "panels": [panel(1, "Up"), odd]}, "b": {"title": "B", "panels": 5}, "c": {"title": "C", "tags": 3, "panels": []}}
            ).install(monkeypatch)
    res = boards.sync()["grafana"]
    assert set(rows()) >= {"a", "c"} and rows(panels=True)[("a", "1")].spec["queries"]
    assert res.get("failed", 0) + res.get("broken", 0) >= 1


# ---- what a panel reads
def cards_of(board, monkeypatch, sources=None):
    from supagent.light import cards

    G = Grafana({"x": board}, sources=sources).install(monkeypatch)
    ds = cards.datasources()
    return {p["title"]: p for p in cards._grafana_panels({"uid": "x", **board}, ds)}, G


SOURCES = [{"uid": "P1", "name": "Prometheus", "type": "prometheus", "isDefault": True}, {"uid": "P2", "name": "Mimir EU", "type": "prometheus"},
           {"uid": "L1", "name": "Loki", "type": "loki"}]


def test_a_datasource_is_found_by_uid_name_variable_or_default(boards, monkeypatch):
    board = {"title": "x", "templating": {"list": [
        {"name": "ds", "type": "datasource", "query": "prometheus", "current": {"value": "Mimir EU"}},
        {"name": "dd", "type": "datasource", "query": "prometheus", "current": {"value": "default"}},
        {"name": "none", "type": "datasource", "query": "prometheus", "current": {}}]}, "panels": [
        panel(1, "uid", source="P2"), panel(2, "name", source={"uid": "Mimir EU"}), panel(3, "variable", source={"uid": "${ds}", "type": "prometheus"}),
        panel(4, "default variable", source={"uid": "$dd", "type": "prometheus"}), panel(5, "unset variable", source={"uid": "$none", "type": "prometheus"}),
        {**panel(6, "old name"), "datasource": "Mimir EU"}, {**panel(7, "null"), "datasource": None}, panel(8, "logs", source={"uid": "L1"}),
        panel(9, "unknown", source={"uid": "gone", "type": "prometheus"}), {**panel(10, "shared"), "datasource": {"uid": "-- Dashboard --"}},
        {**panel(11, "maths"), "targets": [{"expression": "$A * 2", "datasource": {"uid": "__expr__", "type": "__expr__"}}]},
        {**panel(12, "mixed"), "datasource": {"uid": "-- Mixed --", "type": "datasource"},
         "targets": [{"expr": "a_total", "datasource": {"uid": "P1", "type": "prometheus"}}, {"expr": "{app=\"x\"}", "datasource": {"uid": "L1", "type": "loki"}}]}]}
    got, _g = cards_of(board, monkeypatch, SOURCES)
    said = {t: (p["ready"][0].get("datasource") if p["ready"] else p["why"]) for t, p in got.items()}
    assert {k: said[k] for k in ("uid", "name", "variable", "default variable", "unset variable", "old name", "null", "unknown", "mixed")} == {
        "uid": "P2", "name": "P2", "variable": "P2", "default variable": "P1", "unset variable": "P1", "old name": "P2", "null": "P1",
        "unknown": "gone", "mixed": "P1"}
    assert "loki" in said["logs"] and "another panel" in said["shared"] and "calculation" in said["maths"] and len(got["mixed"]["ready"]) == 1


def test_without_the_right_to_list_datasources_the_panel_is_taken_at_its_word(boards, monkeypatch):
    from supagent.grafana import GrafanaError

    board = {"title": "x", "panels": [panel(1, "uid", source="P2"), {**panel(2, "null"), "datasource": None}]}
    got, _g = cards_of(board, monkeypatch, GrafanaError("403"))
    assert got["uid"]["ready"][0]["datasource"] == "P2" and "datasource" not in got["null"]["ready"][0]


def test_datasources_are_listed_page_by_page(boards, monkeypatch):
    from supagent import grafana as G

    pages = [{"datasources": SOURCES[:2], "hasMore": True}, {"datasources": SOURCES[2:], "hasMore": False}]
    asked = []
    monkeypatch.setattr(G, "call", lambda tool, args=None, **k: (asked.append(args), pages[len(asked) - 1])[1])
    assert set(boards.datasources().of) >= {"P1", "P2", "L1", "mimir eu", "loki"} and asked[1]["offset"] == 2


@pytest.mark.parametrize("expr, said", [
    ('label_replace(up, "host", "$1", "instance", "(.*):.*")', 'label_replace(up, "host", "$1", "instance", "(.*):.*")'),
    ('up{job=~"$job"}', 'up{job=~".*"}'), ('up{job="$job"}', 'up{job=~".*"}'), ('up{job!="${job}"}', 'up{job!~".*"}'),
    ('rate(x[$__rate_interval])', "rate(x[5m])"), ('increase(x[$__range])', "increase(x[__RANGE__])"), ('x / $__range_s', "x / __RANGE_S__"),
    ('x{env="[[env]]"}', 'x{env="prod"}'), ('x{env="${env:regex}"}', 'x{env="prod"}'), ('x{a=~"[[:digit:]]+"}', 'x{a=~"[[:digit:]]+"}'),
    ('x{host="$host"}', None), ("x * $__interval_ms", "x * 60000")])
def test_a_query_with_its_variables(boards, expr, said):
    assert boards.with_values(expr, {"job": ".*", "env": "prod"}) == said


def test_variables_at_the_values_a_dashboard_opens_with(boards):
    old = {"templating": {"list": [
        {"name": "all", "type": "query", "current": {"value": ["$__all"]}}, {"name": "some", "type": "query", "current": {"value": ["a", "b"]}},
        {"name": "own", "type": "custom", "current": {"value": "$__all"}, "allValue": "x.+"}, {"name": "step", "type": "interval", "current": {"value": "$__auto_interval_step"}},
        {"name": "text", "type": "textbox", "query": "srv", "current": {}}, "not a variable", {"type": "query"}]}}
    assert boards.variables_of(old) == {"all": ".*", "some": "a|b", "own": "x.+", "step": "5m", "text": "srv"}
    new = {"variables": [{"kind": "QueryVariable", "spec": {"name": "job", "current": {"value": "node"}}}, {"kind": "TextVariable", "spec": {"name": "t", "query": "q"}}]}
    assert boards.variables_of(new) == {"job": "node", "t": "q"} and boards.variables_of({}) == {}


def test_a_dashboard_of_the_new_form(boards, monkeypatch):
    board = {"title": "V2", "variables": [{"kind": "CustomVariable", "spec": {"name": "env", "current": {"value": "prod"}}}], "elements": {"panel-1": {"kind": "Panel", "spec": {
        "id": 1, "title": "Load", "data": {"spec": {"queries": [{"spec": {"query": {"group": "prometheus", "datasource": {"name": "P2"}, "spec": {
            "expr": 'node_load1{env="$env"}', "legendFormat": "{{instance}}"}}}}]}},
        "vizConfig": {"group": "timeseries", "spec": {"fieldConfig": {"defaults": {"unit": "short", "thresholds": {"mode": "absolute", "steps": [
            {"color": "green", "value": None}, {"color": "red", "value": 8}]}}}}}}}}}
    Grafana({"v2": board}, sources=SOURCES).install(monkeypatch)
    boards.sync()
    c = rows(panels=True)[("v2", "1")]
    assert c.spec == {"queries": [{"expr": 'node_load1{env="prod"}', "datasource": "P2", "legend": "{{instance}}"}], "unit": "short",
                      "thresholds": ["red from 8"], "base": "green"}
    assert c.uses == ["metric:node_load1"]


@pytest.mark.parametrize("expr, names", [
    ("sum by (app) (rate(http_requests_total{code=~\"5..\"}[5m])) / sum(http_requests_total offset 1w)", ["http_requests_total"]),
    ('{__name__=~"cpu_a|cpu_b"}', ["cpu_a", "cpu_b"]), ("histogram_quantile(0.9, sum(rate(lat_bucket[5m])) by (le))", ["lat_bucket"]),
    ("job:errors:rate5m > bool 5 and on(x) group_left(y) up", ["job:errors:rate5m", "up"]), ("vector(1)", []), ("", [])])
def test_the_metrics_a_query_reads(boards, expr, names):
    assert boards.metric_names(expr) == names


# ---- several readings at the same time
def test_two_readings_of_one_system_never_run_together_and_a_dead_one_is_forgotten(boards, monkeypatch):
    Grafana(many(2)).install(monkeypatch)
    boards._note(lambda st: st.update(running={"grafana": time.time() + 100}))
    assert boards.sync()["grafana"] == {"note": "being read already by another task"} and boards.due() == [] and not rows()
    boards._note(lambda st: st.update(running={"grafana": time.time() - 1}))
    assert boards.due() == ["grafana"] and boards.sync()["grafana"]["dashboards"] == 2
    boards._note(lambda st: st.update(running=time.time(), grafana=None))              # the form of 0.13.0
    assert boards.due() == ["grafana"]


def test_rows_written_by_another_process_meanwhile_are_no_failure(boards, monkeypatch):
    from superset.extensions import db

    from supagent.models import BoardCard

    Grafana(many(3)).install(monkeypatch)
    found = boards.grafana_rows(time.time() + 5)
    real, turns = boards._write_once, []

    def meanwhile(system, f):
        turns.append(1)
        if len(turns) == 1:
            db.session.add(BoardCard(system="grafana", board="u0001", panel="", title="first", board_title="first"))
            db.session.commit()
            db.session.add(BoardCard(system="grafana", board="u0001", panel="", title="twice", board_title="twice"))
            db.session.commit()
        return real(system, f)

    monkeypatch.setattr(boards, "_write_once", meanwhile)
    assert boards._write("grafana", found)["dashboards"] == 3 and len(turns) == 2 and rows()["u0001"].title == "Board 0001"


def test_only_what_changed_is_written(boards, monkeypatch):
    g = Grafana(many(3)).install(monkeypatch)
    assert boards.sync()["grafana"]["new"] == 9
    res = boards.sync()["grafana"]
    assert (res["new"], res["changed"], res["gone"]) == (0, 0, 0)
    g.boards["u0001"]["panels"] = [panel(1, "Up now")]
    res = boards.sync()["grafana"]
    assert (res["new"], res["changed"], res["gone"]) == (0, 1, 1)


def test_a_system_switched_off_leaves_and_another_ones_error_changes_nothing(boards, monkeypatch):
    from supagent import osd as O

    Grafana(many(2)).install(monkeypatch)
    boards.sync()
    boards.test_on |= {"osd"}
    monkeypatch.setattr(O, "everything", lambda cached=True: (_ for _ in ()).throw(O.OSDError("no answer")))
    res = boards.sync(progress=lambda s: None)
    assert "no answer" in res["osd"]["error"] and res["grafana"]["dashboards"] == 2
    boards.test_on -= {"grafana", "osd"}
    assert boards.sync() == {} and not rows() and "grafana" not in boards.state()


# ---- the first question, and the ones after
def test_the_first_question_reads_them_and_the_later_ones_do_not_wait(boards, monkeypatch, app):
    from supagent.light import finder

    Grafana(many(2)).install(monkeypatch)
    told, built = [], []
    monkeypatch.setattr(finder, "index", lambda fresh=False: built.append(fresh))
    boards.ensure(lambda: told.append(1))
    assert told == [1] and built == [True] and len(rows()) == 2
    boards.ensure(lambda: told.append(1))                                             # recent: nothing
    assert told == [1]
    boards._note(lambda st: st["grafana"].update(at=0))
    done = threading.Event()
    monkeypatch.setattr(boards, "sync", lambda late: (done.set(), (_ for _ in ()).throw(RuntimeError("x")))[0])
    boards.ensure()
    assert done.wait(5)                                                               # in the background, its failure is only logged
    monkeypatch.setattr(boards, "due", lambda: (_ for _ in ()).throw(RuntimeError("the table is gone")))
    boards.ensure()                                                                   # never fails a question


# ---- Kibana and Superset
def test_kibana_dashboards_with_one_that_is_broken(boards, monkeypatch):
    from supagent import osd as O

    def vis(oid, title, state, **a):
        return {"type": "visualization", "id": oid, "attributes": {"title": title, "visState": json.dumps(state), **a},
                "references": [{"name": "i", "type": "index-pattern", "id": "ip"}]}

    count = {"type": "histogram", "aggs": [{"id": "1", "type": "count", "schema": "metric"},
                                           {"id": "2", "type": "terms", "schema": "segment", "params": {"field": "app.keyword", "size": 5}}]}
    board = lambda oid, title, panels: {"type": "dashboard", "id": oid, "attributes": {"title": title, "panelsJSON": json.dumps(  # noqa: E731
        [{"type": "visualization", "id": p, "gridData": {"x": 0, "y": i}} for i, p in enumerate(panels)])}, "updated_at": "2026-09-01T00:00:00Z"}
    every = {"dashboards": [board("d1", "Jobs", ["v1", "v2", "v1", "gone"]), board("d2", None, [])],
             "visualizations": {"v1": vis("v1", "Jobs per app", count), "v2": vis("v2", "Odd", {"type": "metric", "aggs": [{"type": "avg", "params": 3}]})},
             "searches": {}, "patterns": {"ip": {"title": "jobs-*", "time": "ts"}}, "at": 0}
    monkeypatch.setattr(O, "everything", lambda cached=True: every)
    boards.test_on.clear()
    boards.test_on.add("osd")
    res = boards.sync()["osd"]
    got = rows("osd", True)
    assert res["dashboards"] == 2 and res["broken"] == 1 and got[("d1", "v1")].uses == ["index:jobs-*", "field:jobs-*/app"]
    assert got[("d1", "v2")].title == "Odd" and "not one this version reads" in got[("d1", "v2")].spec["why"] and rows("osd")["d2"].title == "d2"
    monkeypatch.setattr(boards, "_osd_board", lambda *a: (_ for _ in ()).throw(KeyError("panels")))
    res = boards.sync()["osd"]
    assert res["failed"] == 2 and "Jobs: KeyError" in res["why"] and len(rows("osd")) == 2


def test_superset_dashboards_with_one_chart_that_is_broken(boards, monkeypatch, ctx):
    from superset.connectors.sqla.models import SqlaTable, TableColumn
    from superset.extensions import db
    from superset.models.core import Database
    from superset.models.dashboard import Dashboard
    from superset.models.slice import Slice

    base = Database(database_name="boards lab", sqlalchemy_uri="sqlite://")
    db.session.add(base)
    db.session.flush()
    jobs = SqlaTable(table_name="bl_jobs", database_id=base.id, columns=[TableColumn(column_name="APP", type="VARCHAR")])
    virtual = SqlaTable(table_name="bl_v", sql="select APP from bl_other", database_id=base.id)
    template = SqlaTable(table_name="bl_t", sql="select {{ x(", database_id=base.id)
    db.session.add_all([jobs, virtual, template])
    db.session.flush()

    def chart(name, ds, **params):
        return Slice(slice_name=name, viz_type="pie", datasource_id=ds.id if ds else 987654, datasource_type="table", params=json.dumps(params))

    count = {"expressionType": "SIMPLE", "aggregate": "COUNT", "column": {"column_name": "ID"}, "label": "n"}
    a, b, c, d = chart("Per app", jobs, metric=count, groupby=["APP"], adhoc_filters=[{"subject": "ENV"}]), chart("Virtual", virtual, metrics=["count"]), \
        chart("Template", template, metrics=[{"sqlExpression": "SUM(LATE) / COUNT(*)", "expressionType": "SQL", "label": "r"}]), chart("Lost", None)
    layout = {"ROOT_ID": {"children": ["G"]}, "G": {"children": ["C2", "C1", "X"]}, "C1": {"meta": {"chartId": 0}}, "C2": {"meta": {"chartId": 0}}, "Z": {"meta": {"chartId": 0}}}
    board, bad = Dashboard(dashboard_title="Boards lab", slices=[a, b, c, d]), Dashboard(dashboard_title="Boards lab 2", position_json="{", slices=[a])
    db.session.add_all([a, b, c, d, board, bad])
    db.session.flush()
    layout["C1"]["meta"]["chartId"], layout["C2"]["meta"]["chartId"], layout["Z"]["meta"]["chartId"] = a.id, b.id, c.id
    board.position_json = json.dumps(layout)
    db.session.commit()
    ids = [str(x.id) for x in (a, b, c, d)]
    try:
        boards.test_on.clear()
        boards.test_on.add("superset")
        real = boards._slice_columns
        monkeypatch.setattr(boards, "_slice_columns", lambda p: (_ for _ in ()).throw(TypeError("odd")) if not p.get("metric") and not p.get("metrics") else real(p))
        res = boards.sync()["superset"]
        got = {p: x for (bid, p), x in rows("superset", True).items() if bid == str(board.id)}
        assert res["broken"] >= 1 and "not one this version reads" in got[ids[3]].spec["why"]
        assert got[ids[0]].uses == ["index:bl_jobs", "field:bl_jobs/ID", "field:bl_jobs/APP", "field:bl_jobs/ENV"] and got[ids[1]].uses[0] == "index:bl_other"
        assert got[ids[2]].uses == [] and got[ids[0]].about == "measures n. per APP"
        assert [got[i].place for i in ids[:3]] == [2, 1, 3] and got[ids[3]].place == 9999
        monkeypatch.setattr(boards, "_superset_board", lambda d_, *x: (_ for _ in ()).throw(ValueError("odd")))
        res = boards.sync()["superset"]
        assert res["failed"] >= 2 and str(board.id) in rows("superset")
    finally:
        db.session.rollback()
        for x in (board, bad, a, b, c, d, jobs, virtual, template, base):
            db.session.delete(x)
        db.session.commit()


def test_dates_as_the_systems_write_them(boards):
    assert boards.when("2026-09-01T12:00:00+02:00") == dt.datetime(2026, 9, 1, 10) == boards.when(dt.datetime(2026, 9, 1, 10))
    assert boards.when("0001-01-01T00:00:00Z") is None and boards.when("soon") is None and boards.when(None) is None
