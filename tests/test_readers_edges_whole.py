"""The readers and the map at their edges: a document whose worker's time ran out or that cannot be saved, Grafana's answers in every
shape, the agent's own catalog switched off, an explanation the LLM did not give, a part of the map nobody knows."""
from __future__ import annotations

import json
import time
import types

import pytest

from test_docs_readers import HTML, _doc, env, servers  # noqa: F401
from test_light_mode import _set

N = types.SimpleNamespace


def broken(*a, **k):
    raise RuntimeError("the database is away")


class SoftTimeLimitExceeded(Exception):
    """As Celery's (its name is what the readers look at)."""


# ------------------------------------------------------------------ the documents
def test_a_reading_the_worker_stopped(env, monkeypatch):  # noqa: F811
    """Not the document's fault: due again at the next tick, and the tick goes on with the others."""
    from superset.extensions import db

    from supagent.knowledge import docs as D

    d = _doc("https://wiki.example.com/zq")

    def stopped(*a):
        raise SoftTimeLimitExceeded()
    monkeypatch.setattr(D, "_read_web", stopped)
    with pytest.raises(SoftTimeLimitExceeded):
        D.refresh(d)
    db.session.refresh(d)
    assert d.fetched_at is None and "read again at the next hourly tick" in d.error
    monkeypatch.setattr(D, "due_docs", lambda: [d, d])
    asked = []
    monkeypatch.setattr(D, "refresh", lambda x: asked.append(1) or (broken() if len(asked) == 1 else {"id": x.id}))
    assert D.refresh_due() == [{"id": d.id}]
    monkeypatch.setattr(D, "refresh", stopped)
    with pytest.raises(SoftTimeLimitExceeded):
        D.refresh_due()
    monkeypatch.setattr(db.session, "get", broken)
    assert D._unclaim(d) is None and D._take_again(1) is False and D.read_log(1) == {}
    monkeypatch.undo()
    monkeypatch.setattr(db.session, "query", broken)
    assert D._gone(d.id) is False
    monkeypatch.undo()


def test_what_was_read_cannot_be_saved(env, servers, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.models import Doc

    s = servers(lambda path, q, h: (200, HTML, "<html><title>Zq</title><body><p>The shop restarts each night at two.</p></body></html>"))
    d = _doc(s.base + "/a")
    monkeypatch.setattr(D, "_keep_read_log", broken)
    assert D.refresh(d)["error"].startswith("read but not saved: RuntimeError")
    e = _doc(s.base + "/b")
    gone_id = e.id

    def deleted(*a):
        db.session.rollback()
        db.session.query(Doc).filter(Doc.id == gone_id).delete()
        db.session.commit()
        broken()
    monkeypatch.setattr(D, "_keep_read_log", deleted)
    assert D.refresh(e)["status"] != "ok" and db.session.get(Doc, gone_id) is None


def test_small_readings_of_the_documents(env):  # noqa: F811
    from supagent.knowledge import docs as D

    assert D._header_day({"Last-Modified": "2026-09-01", "Date": "never"}) is None
    _set(docs__skip_titles="")
    assert D._skip_title() is None
    _set(docs__skip_titles="[")
    assert D._skip_title() is None
    _set(docs__skip_titles=None)
    d = _doc("https://wiki.example.com/x", content="a\n\nb", pages=[{"url": "u1", "title": "a", "chars": 1}, {"url": "u2", "title": "b", "chars": 1}])
    assert D.include_page(d, "no such") is False
    assert D.exclude_pages(d, "admin", [{"url": "u1"}])["pages"] == 1 and [p["url"] for p in d.pages] == ["u2"] and d.content == "a\n\nb"
    assert D._href_target("/unknown/place", "https://w.example.com/a", "https://w.example.com") is None
    file = lambda p: (f"u/{p}", p, "text", {"path": p})  # noqa: E731
    assert [x[1] for x in D._with_rest([file("a.md")], {"a.md": file("a.md"), "b.md": file("b.md"), "c.md": file("c.md")}, {"a.md", "b.md"}, None)] == ["a.md", "b.md"]


# ------------------------------------------------------------------ Grafana
@pytest.fixture()
def G(ctx, monkeypatch):
    """Grafana's reader with the answers of a test: says[tool] = a value, or a function of the arguments."""
    from supagent import grafana

    grafana._CACHE.clear()
    says = {}

    def call(tool, args=None, cached=True, **k):
        x = says.get(tool)
        x = x(args or {}) if callable(x) else x
        if isinstance(x, Exception):
            raise x
        return x

    def many(calls, *a, **k):
        out = []
        for tool, args in calls:
            try:
                out.append(call(tool, args))
            except grafana.GrafanaError as ex:
                out.append(ex)
        return out
    monkeypatch.setattr(grafana, "call", call)
    monkeypatch.setattr(grafana, "call_many", many)
    grafana.says = says
    yield grafana
    del grafana.says


def test_grafana_in_every_shape(G):
    away = G.GrafanaError("away")
    assert G._folder_uid(" ") == ""
    G.says["search_folders"] = [{"uid": "f1", "title": "Shop"}]
    assert G._folder_uid("shop") == "f1" and G._folder_uid("other") == "other" and G.folder_titles() == {"f1": "Shop"}
    G.says["search_folders"] = away
    assert G.folder_titles() == {}
    G.says["search_dashboards"] = lambda a: [{"uid": "b1", "title": "Shop", "type": "dash-db"}] if a.get("tag") == ["x"] or a.get("query") else []
    assert G.dashboards(tag="x")[0]["uid"] == "b1"
    with pytest.raises(G.GrafanaError, match="which dashboard"):
        G.dashboard(" ")
    G.says["get_dashboard_by_uid"] = lambda a: {"dashboard": {"uid": "b1", "title": "Shop", "elements": {}, "panels": [None, {"title": "Up", "type": "stat", "targets": [{"expr": "up"}]}]}} if a["uid"] == "b1" else away
    assert G.dashboard("Shop")["title"] == "Shop"
    G.says["search_dashboards"] = []
    with pytest.raises(G.GrafanaError, match="no Grafana dashboard titled"):
        G.dashboard("Nothing here")
    G.says["alerting_manage_routing"] = lambda a: {"receiver": "ops", "routes": [{"receiver": "db", "object_matchers": [["team", "!=", "web"], ["app", "=~", "["]]}]} if "polic" in a["operation"] else {"contact_points": [{"name": "ops", "type": "email"}, 1]}
    assert G.routing()["contact points"] == [{"name": "ops", "type": "email"}] and G.notified({"team": "db", "app": "x"}) == ["ops"] == G.notified({}, {"receiver": "ops", "routes": [{"receiver": "x", "matchers": ["nonsense"]}]})
    G.says["alerting_rules_read"] = "no rule"
    with pytest.raises(G.GrafanaError, match="no alert rule"):
        G.alert_rule("r1")
    G.says["alerting_rules_read"] = {"rule": {"uid": "r1", "title": "Down", "data": [{"model": {"expr": "up == 0"}}]}}
    G.says["alerting_manage_routing"] = away
    assert G.alert_rule("r1")["queries"][0]["query"] == "up == 0"
    assert G.series({"data": {"result": [{"value": [1, "2"], "metric": {"a": "b"}}, {"value": [1, "x"]}, 3]}}) == [{"labels": {"a": "b"}, "value": 2.0}]
    assert G._color(1, []) == (None, None) and G._about("", {}, {}) == 1 and G.similar_panels("x") == []
    _set(agent__now="not a time")
    assert G._at("now-1h") == "now-1h"
    _set(agent__now=None)


def test_what_grafana_shows_when_a_part_is_away(G, monkeypatch):
    from supagent.knowledge import grafana_pages

    away = G.GrafanaError("away")
    monkeypatch.setattr(grafana_pages, "_all_dashboards", lambda n: ([{"uid": "b1"}, {"uid": "b2"}], {}))
    G.says["get_dashboard_by_uid"] = lambda a: {"dashboard": {"uid": "b1", "title": "Shop", "panels": [{"title": "Shop up", "type": "stat", "datasource": {"type": "prometheus", "uid": "p"}, "targets": [{"expr": "up"}]}]}} if a["uid"] == "b1" else away
    G.says["query_prometheus"] = away
    G.says["alerting_rules_read"] = away
    out = G.watch("shop")
    assert out["panels"][0]["error"] == "away" and out["alerts firing or pending"] == [{"error": "away"}]
    assert G.watch(dashboard="b1")["panels"][0]["panel"] == "Shop up"
    monkeypatch.setattr(G, "dashboard", lambda ref: {"several dashboards match": []})
    assert G.watch(dashboard="sh") == {"several dashboards match": []}
    monkeypatch.setattr(G, "alert_rules", lambda **k: [{"uid": "r1", "title": "Down"}, {"uid": "r2", "title": "Lost"}])
    G.says["alerting_rules_read"] = lambda a: {"rule": {"data": [{"model": {"expr": "up == 0"}}]}} if a["rule_uid"] == "r1" else away
    got = G.uses("up")
    assert got["count"] == {"panels": 1, "alert rules": 1}


# ------------------------------------------------------------------ the entries the agent writes itself
def test_the_agents_catalog_switched_off_and_busy(ctx, monkeypatch):
    """Found by this test: the setting and the lock were never looked at (two functions of one name)."""
    from supagent.knowledge import autocatalog as A

    ran = []
    monkeypatch.setattr(A, "formulas", lambda: ran.append(1) or {"added": ["x"]})
    _set(learn__agent_catalog=False)
    try:
        assert "off" in A.run(parts=("formulas",))["note"] and not ran
        _set(learn__agent_catalog=None)
        monkeypatch.setattr(A, "_RUNNING", N(acquire=lambda timeout: False))
        assert "busy" in A.run(parts=("formulas",))["note"] and not ran
        monkeypatch.undo()
        monkeypatch.setattr(A, "formulas", lambda: ran.append(1) or {"added": ["x"]})
        assert A.run(parts=("formulas",))["formulas"] == {"added": ["x"]} and ran == [1] and A.run(parts=("formulas",))["formulas"]
        from supagent.knowledge import index

        monkeypatch.setattr(index, "sync", broken)
        assert A.run(parts=("formulas",))["formulas"] == {"added": ["x"]}
    finally:
        _set(learn__agent_catalog=None)


def test_definitions_of_the_documents(ctx, monkeypatch):
    from supagent.knowledge import autocatalog as A

    assert A._llm_items(N(chat=broken), "x" * 20) is None and A._llm_items(N(chat=lambda m, max_tokens: {"content": "[cut]"}), "x" * 20) == []
    text = "MTTR: the mean time to repair a server.\n| SLA | promised |\nThe backlog is the orders that wait."
    assert A.verified_definition("x", "MTTR: the mean", text) is None and A.verified_definition("SLA", "| SLA | promised |", text) is None
    assert A.verified_definition("MTTR", "MTTR: the mean time to repair a server.", text) == "the mean time to repair a server."
    assert A.still_defined("", "x", text) is False and A.still_defined("backlog", "The backlog is the orders that wait.", text) and A.still_defined("MTTR", "the mean time to repair a server.", text)
    assert A._database_name(None) is None and len(A.candidate_lines("\n".join(["MTTR is the mean time to repair."] * 9), limit=80)) <= 80
    from superset.extensions import db

    monkeypatch.setattr(db.session, "get", broken)
    assert A._database_name(1) is None


# ------------------------------------------------------------------ how the parts interact
def test_the_interactions_read_and_explained(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import brief, interactions as I
    from supagent.models import Facet, Link

    assert len(I.windows("x" * (3 * I.WINDOW))) == 2 and I._args({"content": "no call"}) == [] and I._args({"tool_calls": [{"function": {"name": "interactions", "arguments": "{cut"}}]}) == []
    said = I._context_lines(["a1", "b1"], [("Page", "The a1 calls b1 each night. " * 40)], chars=100)
    assert len(said) == 100
    g = {"values": {1: {"name": "a1", "cat": "application"}, 2: {"name": "b1", "cat": "application"}}, "names": {}}
    monkeypatch.setattr(brief, "_graph", lambda: g)
    monkeypatch.setattr(brief, "named", lambda text, g_: [1, 2])
    monkeypatch.setattr(I, "stale", lambda: 0)
    text = {"ref": "zq:1", "title": "t", "text": "a1 calls b1. " * 20, "hash": "h", "start": 0}
    monkeypatch.setattr(I, "pending", lambda limit, again: [text])
    assert I.run(N(chat=broken))["error"] == "the database is away" and I.run(None, seconds=-1)["left"] is True
    a, b = (Facet(facet="application", value=f"zq{x}", status="approved", source="admin") for x in "ab")
    db.session.add_all([a, b])
    db.session.flush()
    links = [Link(a_ref=f"facet:{a.id}", b_ref=f"facet:{b.id}", kind="calls", status="approved", source="admin"), Link(a_ref="facet:-1", b_ref=f"facet:{b.id}", kind="calls", status="approved", source="admin")]
    db.session.add_all(links)
    db.session.commit()
    try:
        monkeypatch.setattr(I, "unexplained", lambda limit: links)
        assert I.explain(N(chat=broken))["error"] == "the database is away" and I.explain(None, seconds=-1)["left"] == 2
        monkeypatch.setattr(I, "unexplained", lambda limit: links[1:])
        assert I.explain(None) == {"explained": 0, "calls": 0}
        monkeypatch.setattr(I, "written_by_the_ai", lambda limit, kinds: [])
        assert I.explain(None, again=True)["done"] is True
    finally:
        for x in (*links, a, b):
            db.session.delete(x)
        db.session.commit()


# ------------------------------------------------------------------ the map changed by hand
def test_a_part_of_the_map_nobody_knows(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import sysmap as S
    from supagent.models import Facet, Link, Meta

    for f, why in ((lambda: S.propose_removal(-1, "x", "a"), "no such link"), (lambda: S.save_interaction(-1, -2, "calls", "x", "a"), "must be approved"), (lambda: S.add_value("zqno", "x", None, "a"), "choose the category"),
                   (lambda: S.add_value("application", " ", None, "a"), "write the value"), (lambda: S.put_inside(-1, -2, "odd", "a"), "mode: move"), (lambda: S.put_inside(-1, -2, "move", "a"), "must be approved"),
                   (lambda: S.remove_value(-1, "a"), "no such part"), (lambda: S.add_category("!", "", "a"), "a name of 2 to 24")):
        with pytest.raises(ValueError, match=why):
            f()
    assert S.decide_removal(-1, True, "a") is False and S.delete_interaction(-1) is False
    a, b = (Facet(facet="application", value=f"zqm{x}", status="approved", source="admin") for x in "ab")
    db.session.add_all([a, b])
    db.session.flush()
    x = Link(a_ref=f"facet:{a.id}", b_ref=f"facet:{b.id}", kind="calls", status="approved", source="admin")
    y = Link(a_ref=f"facet:{b.id}", b_ref=f"facet:{a.id}", kind="calls", status="approved", source="admin")
    db.session.add_all([x, y])
    db.session.commit()
    try:
        with pytest.raises(ValueError, match="not inside itself"):
            S.put_inside(a.id, a.id, "move", "admin")
        with pytest.raises(ValueError, match="exists already the other way"):
            S.save_interaction(a.id, b.id, "calls", "x", "admin", link_id=x.id, reverse=True)
        db.session.rollback()
        assert S.move_value(a.id, "application", "admin")["moved"] is False and S.move_values([99999999], "component", "admin")["skipped"][0]["why"] == "no longer a value"
        for why in ("its page is gone", "nobody says it"):
            S.propose_removal(x.id, why, "admin")
            assert S.decide_removal(x.id, False, "admin")
        assert len(S.kept_reasons()[str(x.id)]) == 2
        # the sentences kept for the map: a lease nobody can read, a copy cut in the middle
        db.session.merge(Meta(key=S.HINTS_LEASE, value="other|soon"))
        db.session.merge(Meta(key=S.HINTS_KEY, value=json.dumps({"v": "zq", "parts": 1, "at": time.time(), "took": 1})))
        db.session.commit()
        monkeypatch.setattr(S, "_documents_state", lambda: "texts of zq")      # (the texts changed, whatever ran before in this process)
        assert S._lease(True) is True and S.refresh_hints(pace=True).get("later") and S._snapshot() is not None
        db.session.merge(Meta(key=f"{S.HINTS_PART}zq:0", value="not a copy"))
        db.session.commit()
        assert S._snapshot()["v"] != "zq"
        monkeypatch.setattr(db.session, "get", broken)
        monkeypatch.setattr(db.session, "query", broken)
        assert S._head() is None and S._lease(True) is False
    finally:
        monkeypatch.undo()
        db.session.rollback()
        for m in (Link, Facet):
            db.session.query(m).delete()
        db.session.query(Meta).filter(Meta.key.in_((S.KEPT_KEY, S.HINTS_LEASE, S.HINTS_KEY, f"{S.HINTS_PART}zq:0"))).delete(synchronize_session=False)
        db.session.commit()


# ------------------------------------------------------------------ the page's calls
def test_a_change_saved_when_the_search_is_away(ctx, monkeypatch):
    from supagent import views as V

    monkeypatch.setattr(V, "_apply", broken)
    assert V._sync_chunks("doc:") is None and V._catalog_changed({}) == {}
