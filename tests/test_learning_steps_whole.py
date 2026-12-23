"""The steps of the learning when a part of the platform does not answer: what could not be read is said and left as it was, the
others go on; and who sees what of what they wrote."""
from __future__ import annotations

import contextlib
import json
import types

import pytest

import sqlbox
from test_knowledge import world  # noqa: F401  (the fixture)


def boom(*_a, **_k):
    raise RuntimeError("it did not answer")


@pytest.fixture()
def mine(ctx):
    """add(row...) -> the rows, taken away at the end."""
    from superset.extensions import db

    made = []

    def add(*rows):
        db.session.add_all(rows)
        db.session.commit()
        made.extend((type(r), r.id) for r in rows)
        return rows if len(rows) > 1 else rows[0]

    yield add
    db.session.rollback()
    for model, i in made:
        row = db.session.get(model, i)
        if row is not None:
            db.session.delete(row)
    db.session.commit()


def field(world, table, *names, source="s_jobs", stats=None):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge.store import upsert
    from supagent.models import Run

    run = db.session.query(Run).first()
    ix = upsert(run, world[source], "index", "", table, {"stats": stats or {"docs": 3}})
    for n in names:
        upsert(run, world[source], "field", table, n, {"data_type": "keyword", "stats": {}})
    db.session.commit()
    return ix


def test_an_inventory_read_from_its_table(world, monkeypatch):  # noqa: F811
    """Each thing with its facts and what it runs on, connects to or depends on; an inventory that cannot be read hides nothing."""
    from superset.extensions import db

    from supagent.knowledge import aliases, inventory as I

    columns = ("name", "aliases", "runs_on", "uplink", "depends_on", "rack", "asset_id")
    field(world, "cmdb", *columns)
    field(world, "cmdb-broken", "name", "aliases")
    rows = [("srv-1", '["one"]', None, "sw-1:12", None, "R4", "77"), ("sw-1", None, None, None, None, "R4", "78"), ("orders", "shop-orders", "one", None, '["billing"]', None, "79"), ("billing", None, "srv-1", None, None, None, "80"), ("", None, None, None, None, None, None)]
    sqlbox.install(monkeypatch, {"cmdb": (columns, rows)}, refuse=["cmdb-broken"])
    monkeypatch.setattr(I, "_CACHE", {})
    got = I.load()
    assert set(got["rows"]) == {"srv-1", "sw-1", "orders", "billing"} and got["relations"] == {"runs_on": "runs_on", "uplink": "connected_to", "depends_on": "depends_on"}
    assert sorted(got["rows"]["orders"]["rel"]) == [("depends_on", "depends_on", "billing", ""), ("runs_on", "runs_on", "srv-1", "")]
    assert got["rows"]["srv-1"]["rel"] == [("connected_to", "uplink", "sw-1", "12")] and got["rows"]["srv-1"]["facts"] == {"rack": "R4"}
    assert I.load() is got                                                                     # a minute
    monkeypatch.setattr(I, "_CACHE", {})
    monkeypatch.setattr(aliases, "tables", lambda: [{"database": 10 ** 9, "table": "cmdb", "name": "name", "aliases": "aliases"}])
    assert I.load()["rows"] == {}
    db.session.rollback()


@pytest.mark.parametrize("steps, tables", [
    ([{"tool": "execute_sql", "arguments": '{"database_id": 3, "sql": "SELECT 1 FROM jobs WHERE a = 2"}'}, {"tool": "execute_sql", "args": {"database_id": 3, "sql": "SELECT COUNT(*) FROM jobs"}}], ["data:3:jobs"]),
    ([{"tool": "promql_query", "args": {"database_id": 4, "query": "sum(rate(http_requests_total[5m]))"}}], ["data:4:http_requests_total"]),
    (["text", {"arguments": "{cut"}, {"args": {"sql": "SELECT 1 FROM x"}}, {"args": ["a"]}], []), (None, [])])
def test_the_tables_an_answer_read(steps, tables):
    from supagent.knowledge.pgstore import _tables_of_steps

    assert _tables_of_steps(steps) == tables


def test_the_tables_of_a_query_nobody_can_read(monkeypatch):
    from supagent.knowledge import experience
    from supagent.knowledge.pgstore import _tables_of_steps

    monkeypatch.setattr(experience, "sql_pattern", boom)
    assert _tables_of_steps([{"args": {"database_id": 3, "sql": "SELECT"}}]) == []


def test_each_user_sees_the_items_of_their_databases(world, mine):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge.sysmap import _visible_refs
    from supagent.models import ContextPage, Entry, KObject, Memory, Note, Recipe
    from supagent.security import acting_as

    jobs, prom = world["jobs"].id, world["metrics"].id
    hers, not_hers, everyone = mine(Entry(title="a", classification="rule", evidence={"database_id": jobs}), Entry(title="b", classification="rule", evidence={"database_id": prom}), Entry(title="c", classification="rule"))
    team, own = mine(Note(scope="team", title="t", text="x"), Note(scope="user", title="u", text="x"))
    r1, r2 = mine(Recipe(question="q", database_id=jobs, tool="execute_sql"), Recipe(question="q", database_id=prom, tool="execute_sql"))
    m1, m2 = mine(Memory(scope="team", text="x"), Memory(scope="user", text="y"))
    p1, p2 = mine(ContextPage(section="s", slug="vis-1", title="one", content="x", database_ids=[jobs]), ContextPage(section="s", slug="vis-2", title="two", content="x", database_ids=[prom]))
    ix = db.session.query(KObject).filter_by(kind="index", name="jobs").one()
    metric = db.session.query(KObject).filter_by(kind="metric", name="node_cpu_seconds_total").one()
    here, there = f"family:{world['s_jobs'].id}:app_", f"family:{world['s_prom'].id}:node_"
    refs = {f"entry:{x.id}" for x in (hers, not_hers, everyone)} | {f"note:{x.id}" for x in (team, own)} | {f"recipe:{x.id}" for x in (r1, r2)} | {f"memory:{x.id}" for x in (m1, m2)} \
        | {f"context:{x.id}" for x in (p1, p2)} | {f"object:{ix.id}", f"object:{metric.id}", "doc:3#p2", here, there}
    with acting_as("alice"):
        assert _visible_refs(refs) == {f"entry:{hers.id}", f"entry:{everyone.id}", f"note:{team.id}", f"recipe:{r1.id}", f"memory:{m1.id}", f"context:{p1.id}", f"object:{ix.id}", "doc:3", here}


def test_who_is_shown_a_way_that_kept_no_query(monkeypatch):
    from supagent import tools as T
    from supagent.knowledge.paths import _database

    monkeypatch.setattr(T, "_table_database", lambda table, ref: types.SimpleNamespace(id=7) if table == "jobs" else boom())
    monkeypatch.setattr(T, "_metrics_database", lambda ref: types.SimpleNamespace(id=9))
    done = lambda tool, **req: {"status": "done", "tool": tool, "args": {"request": req}}  # noqa: E731
    assert _database([{"status": "error", "tool": "compare_groups"}, done("compare_groups", table="gone"), done("compare_groups", table="jobs")]) == 7
    assert _database([{"status": "done", "called": "check_health", "args": {}}]) == 9 and _database([done("find_data")]) == 0


@pytest.mark.parametrize("kind", ["classify", "triage"])
@pytest.mark.parametrize("fault, status", [("stop", "stopped"), ("error", "error"), ("part", "partial"), (None, "done")])
def test_a_run_ends_with_what_happened(world, monkeypatch, kind, fault, status):  # noqa: F811
    """Stopped by an admin, broken, done in part, done: the run says which, with its steps and the LLM's use; no run stays open."""
    from superset.extensions import db

    from supagent.knowledge import index, learner, overview, triage
    from supagent.knowledge.stopping import LearningStopped
    from supagent.models import Run

    db.session.query(Run).update({"status": "done"})
    db.session.commit()

    def work(run_id, steps, *a):
        if fault == "stop":
            steps.begin("a step")
            raise LearningStopped()
        if fault == "error":
            raise ValueError("a value of the platform")
        return {"llm_error": "no answer"} if fault == "part" and kind == "triage" else {}

    monkeypatch.setattr(learner, "_categories", work)
    monkeypatch.setattr(learner, "_sort_after", lambda *a: fault == "part")
    monkeypatch.setattr(index, "sync", boom if fault == "part" else lambda *a, **k: {"added": 1})
    monkeypatch.setattr(learner, "llm_use", lambda run_id: {"calls": 2})
    monkeypatch.setattr(triage, "sort", work)
    monkeypatch.setattr(overview, "saved_hash", lambda: "abc")
    out = learner._run_classification("test", None, None) if kind == "classify" else triage._run_sort("test")
    row = db.session.get(Run, out["run"])
    assert out["status"] == row.status == status and row.finished_at and row.stats["llm_use"] == {"calls": 2} and learner.running_run() is None
    assert ("a value of the platform" in (row.error or "")) is (fault == "error")
    if fault == "stop":
        assert "stopped by an admin" in json.dumps(row.stats)
    if fault == "part" and kind == "classify":
        assert "it did not answer" in json.dumps(row.stats)
    monkeypatch.setattr(overview, "saved_hash", lambda: None)
    assert triage._run_sort("test")["reason"] == "no overview saved"
    db.session.delete(row)
    db.session.commit()


def test_the_context_for_the_llm_written_when_it_is_missing(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import budget, settings
    from supagent.knowledge import llm_context as C
    from supagent.models import ContextPage

    held = {"agent.llm_context": False}
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda k: held.get(k, real(k)))
    monkeypatch.setattr(budget, "profile", lambda: "long")
    assert C.for_prompt() == ""
    held["agent.llm_context"] = True
    db.session.query(ContextPage).filter(ContextPage.section == C.SECTION).delete()
    db.session.commit()
    monkeypatch.setattr(C, "_FAILED", {"at": 0.0})
    tried = []
    monkeypatch.setattr(C, "build", lambda: tried.append(1) or boom())
    assert C.for_prompt() == "" and C.for_prompt() == "" and len(tried) == 1                 # not tried again at once
    monkeypatch.setattr(C, "_FAILED", {"at": 0.0})

    def build():
        db.session.add(ContextPage(section=C.SECTION, slug=C.SLUG_FULL, title="for the LLM", content="## What there is\nJobs are in the table jobs.\n", kind=kind, database_ids=[]))
        db.session.commit()

    monkeypatch.setattr(C, "build", build)
    try:
        for kind, words in (("facts", "Jobs are in the table jobs."), ("rejected", None)):
            db.session.query(ContextPage).filter(ContextPage.section == C.SECTION).delete()
            db.session.commit()
            text = C.for_prompt()
            assert (words in text) if words else text == ""
    finally:
        db.session.query(ContextPage).filter(ContextPage.section == C.SECTION).delete()
        db.session.commit()


def test_the_database_of_a_table(world, monkeypatch):  # noqa: F811
    from supagent import tools as T
    from supagent.security import acting_as

    with acting_as("alice"):
        monkeypatch.setattr(T, "agent_databases", lambda dbs: dbs)
        monkeypatch.setattr(T, "_database", lambda ref: ("given", ref))
        assert T._table_database("jobs", None).id == world["jobs"].id
        assert T._table_database("jobs", "other") == ("given", "other") and T._table_database("unknown", "") == ("given", None)
        monkeypatch.setattr(T, "agent_databases", boom)
        assert T._table_database("jobs", None) == ("given", None)


@pytest.mark.parametrize("engine, said, codec", [("postgresql", "UTF8", None), ("postgresql", "latin1", "latin-1"), ("postgresql", "KOI8R", "koi8-r"), ("postgresql", "WIN1254", "cp1254"), ("postgresql", "MULE_INTERNAL", None), ("mysql", "latin1", "cp1252"), ("mysql", "utf8mb4", None),
                                                 ("mysql", "greek", "iso8859-7"), ("sqlite", "", None)])
def test_the_encoding_of_the_database(engine, said, codec):
    from supagent.textsafe import detect_codec

    conn = types.SimpleNamespace(execute=lambda q: types.SimpleNamespace(scalar=lambda: said))
    assert detect_codec(types.SimpleNamespace(dialect=types.SimpleNamespace(name=engine), connect=lambda: contextlib.nullcontext(conn))) == codec


@pytest.mark.parametrize("category, raw, why", [
    ("application", " ", "empty"), ("application", "10.0.0.4", "an address or a port"), ("vip", "10.0.0.4", ""), ("dns name", "shop.example.com", ""), ("application", "12-34", "no letter"), ("application", "v2.3.1", "a version"),
    ("application", "15 GB", "a quantity"), ("application", "TBD", "a placeholder"), ("application", "/var/log/app.log", "an address, a path or a file"), ("application", "9f86d081884c7d659a2feaa0c55ad015", "a hash"),
    ("application", "OPS-1234", "a ticket"), ("application", "a1234567", "fewer than two letters"), ("application", "ab-123456789", "mostly digits"), ("server", "ab-123456789", ""), ("team", "Platform team", ""), ("application", "orders", ""),
    ("application", "production server", "a word for a kind of thing"), ("server", "2026-03-12", "no letter"), ("application", "Q3 2026", "a date")])
def test_what_is_no_name(ctx, category, raw, why):
    from supagent.knowledge.naming import no_name

    said = no_name(category, raw)
    assert said.startswith(why) if why else said == "", said


@pytest.mark.parametrize("module", ["osd_pages", "grafana_pages"])
@pytest.mark.parametrize("review", [True, False])
def test_the_pages_of_dashboards_that_are_gone(ctx, mine, monkeypatch, module, review):
    """Not read any more: deleted at once. Gone: proposed for removal, or deleted when nothing is reviewed. A person's page stays."""
    import importlib

    from superset.extensions import db

    from supagent import dashlist, settings
    from supagent.models import ContextPage

    P = importlib.import_module(f"supagent.knowledge.{module}")
    slug = lambda n: f"{P.PREFIX}{n}"  # noqa: E731
    db.session.query(ContextPage).filter(ContextPage.slug.like(P.PREFIX + "%")).delete(synchronize_session=False)
    db.session.commit()
    mine(*[ContextPage(section="dashboards", slug=slug(n), title=n, content="x", author=who, kind=kind) for n, who, kind in
           (("kept", "agent", "facts"), ("unread", "agent", "facts"), ("gone", "agent", "facts"), ("person", "someone", "facts"), ("refused", "agent", "rejected"))])
    monkeypatch.setattr(P, "pages", lambda **kw: ([], {("dashboards", slug("kept"))}, {}))
    monkeypatch.setattr(dashlist, "unread_slugs", lambda: {slug("unread")})
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda k: review if k == "context.review" else real(k))
    out = P.refresh(llm=False)
    left = {p.title: bool(p.proposed_drop) for p in db.session.query(ContextPage).filter(ContextPage.slug.like(P.PREFIX + "%"))}
    assert left == ({"kept": False, "person": False, "gone": True} if review else {"kept": False, "person": False}) and out["gone"] == 3


def test_the_lone_panels_pages_written_whole(ctx, mine, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import osd_pages as P
    from supagent.models import ContextPage

    page = {"section": "dashboards", "slug": P.LONE + "a", "title": "Lone panels of a", "content": "New.", "database_ids": [], "sources": [], "kind": "facts"}
    mine(*[ContextPage(section="dashboards", slug=P.LONE + n, title=n, content="x", kind="facts") for n in "ab"])
    monkeypatch.setattr(P, "pages", lambda **kw: ([page], set(), {}))
    monkeypatch.setattr("supagent.knowledge.context.save_page", lambda *a: "same")
    P.refresh(llm=False, only={""})
    assert [p.slug for p in db.session.query(ContextPage).filter(ContextPage.slug.like(P.LONE + "%"))] == [P.LONE + "a"]


def test_the_usual_logs_and_latencies_one_not_read(world, monkeypatch):  # noqa: F811
    """One service or one histogram that fails: the others are kept; what is no longer usual goes; the time over is said."""
    from superset.extensions import db

    from supagent import tools as T
    from supagent.knowledge import logusual as L, metricusual as M
    from supagent.models import KObject

    kind = {"kind": {"kind": "logs", "service": "app"}, "time_field": "t", "time_range": ["2026-09-01 00:00", "2026-09-24 23:00"], "usual_logs": {"day": "x"}}
    a, b = field(world, "logs-a", "app", stats=kind), field(world, "logs-b", "app", stats=kind)
    for ix, held in ((a, ["orders", "billing"]), (b, ["search"])):
        f = db.session.query(KObject).filter_by(kind="field", parent=ix.name, name="app").one()
        f.stats = {"values": held}
    db.session.commit()
    line = {"pattern": "job <n> done", "verdict": "as usual", "earlier_days_with_it": 7, "usual": 40, "from": "2026-09-23 01:00", "to": "2026-09-23 02:00"}
    answers = {"orders": {"patterns": [line, {**line, "verdict": "new"}]}, "search": {"patterns": []}}
    monkeypatch.setattr(T, "compare_logs", lambda name, *a, where, **k: next((v for s, v in answers.items() if s in where), None) or boom())
    out = L.run()
    assert (out["tables"], out["services"], out["patterns"]) == (2, 1, 1)
    assert list(db.session.get(KObject, a.id).stats["usual_logs"]["services"]) == ["orders"] and "usual_logs" not in db.session.get(KObject, b.id).stats
    assert L.run(seconds=-1)["left"] is True

    from supagent.knowledge.store import upsert
    from supagent.models import Run

    run = db.session.query(Run).first()
    held = {"labels": ["le", "service"], "data_to_ms": 1, "usual": {"old": 1}}
    names = [f"{n}_seconds_bucket" for n in ("good", "quiet", "bad")]
    for n in names:
        upsert(run, world["s_prom"], "metric", "", n, {"metric_type": "histogram", "stats": held})
    db.session.commit()
    closed = []
    monkeypatch.setattr(T, "_promagg_connection", lambda d: types.SimpleNamespace(close=lambda: closed.append(1) or boom()))
    monkeypatch.setattr(M, "learn", lambda conn, m, svc: {"good": {"services": {"orders": 1}}, "quiet": None}[m.name.split("_")[0]] if "bad" not in m.name else boom())
    out = M.run()
    usual = {m.name.split("_")[0]: (m.stats or {}).get("usual") for m in db.session.query(KObject).filter(KObject.name.in_(names))}
    assert out["histograms"] == 1 and usual == {"good": {"services": {"orders": 1}}, "quiet": None, "bad": {"old": 1}} and closed == [1]
    assert M.run(seconds=-1)["left"] is True

    from supagent.knowledge import behaviour as B, spans

    monkeypatch.setattr(spans, "layouts", lambda: [{"table": n, "duration": "d"} for n in ("logs-a", "gone", "logs-b")] + [{"table": "logs-a"}])
    monkeypatch.setattr(B, "learn", lambda t: boom() if t["table"] == "logs-b" else {"services": {"orders": {}}})
    out = B.run()
    assert out["tables"] == 1 and out["not_read"] == ["logs-b"] and db.session.get(KObject, a.id).stats["usual"] == {"services": {"orders": {}}}
    assert B.run(seconds=-1)["left"] is True


def test_the_values_described_and_what_is_not_kept(ctx, mine, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import sysmap, value_about as V, valueindex
    from supagent.models import Facet, Link

    db.session.query(Link).delete()
    db.session.query(Facet).delete()
    db.session.commit()
    parts = mine(*[Facet(facet="application", value=n, status="approved", source="data") for n in ("zq-orders", "zq-billing", "zq-search", "zq-stock", "zq-late")])
    ids = {f.value: f.id for f in parts}
    mine(Link(a_ref=f"facet:{ids['zq-orders']}", b_ref=f"facet:{ids['zq-billing']}", kind="calls", status="approved", note="each order"), Link(a_ref=f"facet:{ids['zq-orders']}", b_ref="facet:none", kind="calls", status="approved"),
         Link(a_ref=f"facet:{ids['zq-orders']}", b_ref="facet:99999999", kind="calls", status="approved"))
    monkeypatch.setattr(sysmap, "hints", lambda facets: {i: [("doc:1", "Guide", "It takes the orders of the shop.")] for i in facets})
    monkeypatch.setattr(valueindex, "places", lambda names: [{"kind": "field", "name": "app", "database": "logs"}] if names[0] == "zq-orders" else boom())
    told = []

    def chat(messages, tools=None, max_tokens=None):
        told.append(messages[-1]["content"])
        db.session.query(Facet).filter(Facet.id == ids["zq-late"]).update({"description": "Written by a person meanwhile."})
        db.session.commit()
        said = {1: "Takes the orders of the shop and calls zq-billing for each payment.", 2: "short", 3: "It is a value of the category application.", 4: "Keeps the stock of every shop, by article.", 5: "Answers late requests of customers."}
        return {"tool_calls": [{"function": {"name": "descriptions", "arguments": json.dumps({"descriptions": [{"n": n, "description": d} for n, d in said.items()] + [{"n": 99, "description": "Nobody asked for this one."}]})}}]}

    llm = types.SimpleNamespace(chat=chat)
    out = V.describe_values(llm)
    assert out["described"] == 2 and out["not_kept"] == 1 and out["calls"] == 1
    assert "zq-orders calls zq-billing (each order)" in told[0] and "in the data: the field app of logs holds it" in told[0]
    db.session.expire_all()
    assert db.session.get(Facet, ids["zq-late"]).description == "Written by a person meanwhile." and db.session.get(Facet, ids["zq-stock"]).suggested["description_by"] == "llm"
    assert V.describe_values(types.SimpleNamespace(chat=boom))["error"] == "it did not answer"
    assert V.describe_values(llm, seconds=-1)["left"] == 2


def test_since_when_each_part_of_a_table_holds_documents(monkeypatch):
    from supagent.knowledge import learn_indices as L

    monkeypatch.setattr(L, "family_span", lambda conn, name, tf, meta: {"new": {"time_range": ["2026-09-24", "x"]}, "empty": {"time_range": [None, None]}}.get(name) or boom())
    st = {"time_field": "t", "parts": [{"name": "new"}, {"name": "empty"}, {"name": "broken"}]}
    assert L._part_times(None, st, None)["parts"] == [{"name": "new", "from": "2026-09-24"}, {"name": "empty"}, {"name": "broken"}]
    assert L._part_times(None, {"parts": [{"name": "new"}]}, None) == {"parts": [{"name": "new"}]}

    def stopped(*a):
        raise L.SourceStopped("enough")

    monkeypatch.setattr(L, "family_span", stopped)
    with pytest.raises(L.SourceStopped):
        L._part_times(None, st, None)
