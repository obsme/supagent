"""(0.19.0) The parts used every day around an answer, read as a person sees their result: the Excel file, the e-mail, the diagrams of a document, what
the team writes in the catalog, the search, the dates of a question."""
from __future__ import annotations

import base64
import datetime as dt
import decimal
import json
import urllib.parse
import zlib

import pytest

from supagent.knowledge import diagrams as G


# ---------------------------------------------------------------- the Excel file
def test_an_excel_file_keeps_numbers_dates_and_text(tmp_path, monkeypatch):
    import openpyxl

    from supagent import files

    rows = [("app-a", 3, decimal.Decimal("1.5"), dt.datetime(2026, 9, 24, 8, 30), dt.date(2026, 9, 24), True, None),
            ("=1+1", float("nan"), 2.0, dt.datetime(2026, 9, 24, tzinfo=dt.timezone.utc), dt.date(2026, 9, 23), False, "http://x")]
    path = str(tmp_path / "r.xlsx")
    monkeypatch.setattr(files, "XLSX_SHEET_ROWS", 1)                      # (a sheet is full after one row: the next one goes on)
    files.write_xlsx(path, ["name", "count", "rate", "at", "day", "ok", "link"], rows, {"by": "admin", "rows": 2})
    book = openpyxl.load_workbook(path)
    assert book.sheetnames == ["data", "data (2)", "query"]
    one, two = [[c.value for c in s[2]] for s in (book["data"], book["data (2)"])]
    assert one == ["app-a", 3, 1.5, dt.datetime(2026, 9, 24, 8, 30), dt.datetime(2026, 9, 24), True, None]
    assert two[:3] == ["=1+1", "nan", 2] and book["data (2)"]["A2"].data_type == "s" and two[6] == "http://x"      # a text is never a formula
    assert [c.value for c in book["data"][1]][:2] == ["name", "count"] and [[c.value for c in r] for r in book["query"]] == [["by", "admin"], ["rows", "2"]]


# ---------------------------------------------------------------- the e-mail
@pytest.fixture()
def mail(ctx, monkeypatch):
    import superset.utils.core as core

    from supagent import settings

    sent, conf, real = [], {"tools.email_allowed_domains": ["@example.com"]}, settings.get
    monkeypatch.setattr(settings, "get", lambda k: conf[k] if k in conf else real(k))
    monkeypatch.setattr(core, "send_email_smtp", lambda to, subject, html, config: sent.append((to, subject, html)))
    return sent, conf


def test_a_report_leaves_by_mail_with_its_table(mail):
    from supagent.files import send_email

    sent, _conf = mail
    text = "# Morning\n\n| app | late |\n|---|---|\n| app-a | 1,204 |\n\n<img src='http://elsewhere/x.png'>\n\n" + "word " * 600
    assert send_email([" ops@example.com ", "lead@EXAMPLE.com"], "Morning", text) == ["ops@example.com", "lead@EXAMPLE.com"]
    to, subject, html = sent[0]
    assert to == "ops@example.com, lead@EXAMPLE.com" and subject == "Morning"
    assert "<img" not in html and max(map(len, html.split("\n"))) <= 998                     # (what a mail server accepts)
    assert 'text-align:right">1,204</td>' in html and 'text-align:left">app-a</td>' in html


@pytest.mark.parametrize("to,said", [(["nobody"], "not an e-mail address"), (["a@elsewhere.org"], "only these domains are allowed: example.com"), ([], "no recipient")])
def test_a_mail_that_may_not_leave_says_why(mail, to, said):
    from supagent.files import send_email
    from supagent.sources import ToolError

    with pytest.raises(ToolError, match=said):
        send_email(to, "s", "t")
    assert not mail[0]


def test_a_word_longer_than_a_line_is_cut(mail):
    from supagent.files import _short_lines

    assert [len(x) for x in _short_lines("x" * 2000).split("\n")] == [900, 900, 200]


# ---------------------------------------------------------------- the diagrams of the team's documents
MODEL = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="a" value="&lt;b&gt;Web&lt;/b&gt;&lt;br&gt;front" vertex="1"/><mxCell id="b" value="api" vertex="1"/>'
         '<object id="c" label="orders-db"><mxCell vertex="1"/></object><mxCell id="e" edge="1" source="a" target="b" value="HTTP"/>'
         '<mxCell id="f" edge="1" source="b" target="nothing"/></root></mxGraphModel>')


def _pressed(xml: str) -> str:
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    return base64.b64encode(z.compress(urllib.parse.quote(xml).encode()) + z.flush()).decode()


@pytest.mark.parametrize("text", [MODEL, f"<mxfile><diagram>{MODEL}</diagram></mxfile>", f"<mxfile><diagram>{_pressed(MODEL)}</diagram></mxfile>",
                                  f"<mxfile><diagram>{base64.b64encode(zlib.compress(urllib.parse.quote(MODEL).encode())).decode()}</diagram></mxfile>"])
def test_a_drawio_file_as_the_application_saves_it(text):
    got = G.drawio(text, "flows")
    assert got["edges"] == [["Web front", "api", "HTTP"]] and got["nodes"][:2] == ["Web front", "api"]
    assert got["text"] == "draw.io diagram flows: Web front -> api (HTTP)."


@pytest.mark.parametrize("text", ['<!DOCTYPE x [<!ENTITY a "b">]><mxfile/>', "<mxfile>" + " " * G.MAX_BYTES + "</mxfile>",
                                  f"<mxfile><diagram>{base64.b64encode(b'not pressed').decode()}</diagram></mxfile>"])
def test_a_file_that_is_no_safe_diagram_is_refused(text):
    with pytest.raises(ValueError):
        G.drawio(text)


def _shape(i, text, **more):
    return {"id": i, "graphic": {"type": "Shape"}, "children": [{"graphic": {"Text": {"html": f"<p>{text}</p>"}}}], **more}


def test_a_gliffy_diagram():
    line = {"id": 9, "graphic": {"type": "Line"}, "children": [{"graphic": {"Text": {"html": "<b>SQL</b>"}}}],
            "constraints": {"startConstraint": {"StartPositionConstraint": {"nodeId": 1}}, "endConstraint": {"EndPositionConstraint": {"nodeId": 2}}}}
    loose = {"id": 10, "graphic": {"type": "Line"}, "constraints": {}}
    got = G.gliffy(json.dumps({"stage": {"objects": [_shape(1, "api"), _shape(2, "orders-db"), line, loose]}}), "db")
    assert got["edges"] == [["api", "orders-db", "SQL"]] and got["text"] == "Gliffy diagram db: api -> orders-db (SQL)."
    assert G.gliffy("[]")["text"] == ""
    with pytest.raises(ValueError):
        G.gliffy(" " * (G.MAX_BYTES + 1))


@pytest.mark.parametrize("line,edges", [
    ("web[Web front] --> api(api)", [["Web front", "api", ""]]),
    ("a -->|publishes| b", [["a", "b", "publishes"]]),
    ("a -- reads --> b", [["a", "b", "reads"]]),
    ("a --> b --> c", [["a", "b", ""], ["b", "c", ""]]),
    ("a & b ==> c", [["a", "c", ""], ["b", "c", ""]]),
    ("a -.-> db[(orders-db)];", [["a", "orders-db", ""]]),
    ("%% a --> b", []), ("subgraph one", []), ("only text", []), ("a --> a", [])])
def test_a_mermaid_arrow(line, edges):
    assert G.mermaid(f"flowchart LR\n{line}\nclassDef x fill:#fff\nend")["edges"] == edges


def test_a_plantuml_box_of_boxes_stands_for_the_one_it_holds():
    got = G.plantuml('@startuml\ncomponent "Edge\\n(lb-1)" as edge {\n  component proxy\n  component vip\n}\nnode Front as front {\n  component "shop-web\\n(Node :3000)" as web\n}\n'
                     'database "orders-db <<main>>" as db\nqueue events\nfront --> db : SQL\nedge --> web\nweb ..> events\n[batch] -> db : writes\n@enduml', "arch")
    assert got["edges"] == [["shop-web", "orders-db", "SQL"], ["shop-web", "events", ""], ["batch", "orders-db", "writes"]]      # (two boxes in "edge": no one)
    assert got["stores"] == ["orders-db", "events"] and got["text"].startswith("PlantUML diagram arch: shop-web -> orders-db (SQL); ")


# ---------------------------------------------------------------- what the team writes in the catalog
@pytest.fixture()
def learned(ctx):
    from superset.extensions import db

    from supagent.knowledge.catalog import invalidate
    from supagent.models import Chunk, Entry, EntryVersion, KObject, Source

    def empty():
        db.session.rollback()
        for M in (Chunk, KObject, Source, EntryVersion, Entry):
            db.session.query(M).delete()
        db.session.commit()
        invalidate()

    empty()
    s = Source(database_id=990190, database_name="zq", backend="osagg")
    db.session.add(s)
    db.session.commit()
    rows = {k: KObject(source_id=s.id, kind=k[0], parent=k[1], name=k[2], data_type=t) for k, t in (
        (("index", "", "zqjobs"), None), (("field", "zqjobs", "NODE"), "keyword"), (("field", "zqjobs", "END"), "date"),
        (("metric", "", "zq_up"), None), (("label", "zq_up", "instance"), "string"))}
    db.session.add_all(rows.values())
    db.session.commit()
    yield rows
    empty()


CATALOG = """
indices:
  zqjobs:
    description: One line per run
    time_field: %s
    fields:
      NODE: {description: Server of the run, synonyms: [host], unit: none}
      END: End of the run
metrics:
  tables:
    zq_up: {description: The target answers, unit: bool, synonyms: alive, category: availability, labels: {instance: The server and its port}}
"""


def test_what_a_person_wrote_wins_and_is_taken_back_with_its_entry(learned):
    from superset.extensions import db

    from supagent.knowledge.catalog import import_catalog
    from supagent.knowledge.curated import after_change, catalog_texts
    from supagent.models import Entry

    import_catalog(CATALOG % "END", by="t")
    after_change({})
    node, metric = learned[("field", "zqjobs", "NODE")], learned[("metric", "", "zq_up")]
    assert (node.description, node.description_source, node.verified, node.synonyms) == ("Server of the run", "curated", True, ["host"])
    assert (metric.unit, metric.synonyms, metric.category) == ("bool", ["alive"], "availability")
    assert learned[("label", "zq_up", "instance")].description == "The server and its port"
    assert learned[("index", "", "zqjobs")].stats["time_field"] == "END"                # the date a person chose counts at once
    assert after_change(catalog_texts())["curated"] == 0                                # nothing changed: nothing written

    before = catalog_texts()
    metric.description, metric.description_source = "Seen again since", "llm"           # (described by another since)
    db.session.query(Entry).delete()
    db.session.commit()
    from supagent.knowledge.catalog import invalidate

    invalidate()
    out = after_change(before)
    assert node.description is None and not node.verified and metric.description == "Seen again since" and out["released"] == 4


def test_a_time_field_that_is_no_date_is_not_taken(learned):
    from supagent.knowledge.catalog import import_catalog
    from supagent.knowledge.curated import apply_catalog

    import_catalog(CATALOG % "NODE", by="t")
    apply_catalog()
    assert "time_field" not in (learned[("index", "", "zqjobs")].stats or {})


# ---------------------------------------------------------------- the search
@pytest.fixture()
def pieces(learned, monkeypatch):
    from flask import g
    from superset.extensions import db, security_manager

    from supagent.knowledge import embeddings as E, pgstore, spelling
    from supagent.models import Chunk

    monkeypatch.setattr(pgstore, "active", lambda: False)                   # (a server without the store: the words, then the meaning)
    monkeypatch.setattr(spelling, "correct", lambda q: {"query": q})
    monkeypatch.setattr(E, "enabled", lambda: False)
    monkeypatch.setattr(g, "user", security_manager.find_user(username="admin"), raising=False)
    rows = [Chunk(ref=r, kind=k, title=t, text=x, scope="team") for r, k, t, x in (
        ("doc:901#2-0", "doc", "Zq runbook", "third"), ("doc:901#1-1", "doc", "Zq runbook", "second"), ("doc:901#1-0", "doc", "Zq runbook", "first: restart the zqbroker"),
        ("entry:902", "glossary", "Late order", "an order not shipped after two days"), ("object:903", "metric", "zq_up", "the target answers"))]
    db.session.add_all(rows)
    db.session.commit()
    return {r.ref: r.id for r in rows}


def test_a_document_is_read_in_its_order(pieces):
    from supagent.knowledge.search import item, link_of

    got = item(" doc:901 ")
    assert got["text"] == "first: restart the zqbroker\n\nsecond\n\nthird" and got["link"] == {"href": "#open/doc%3A901", "where": "dictionary"}
    assert item("doc:999999") is None and item("doc:901#1-0") is None and item("") is None and link_of("nothing") is None


def test_words_then_meaning_and_no_weak_neighbour(pieces, monkeypatch):
    from supagent.knowledge import embeddings as E
    from supagent.knowledge.search import search

    assert [(r["ref"], r["via"]) for r in search("restart zqbroker")] == [("doc:901#1-0", "words")]
    assert search("the of") == [] and search("late order", kinds=("metric",)) == []
    monkeypatch.setattr(E, "enabled", lambda: True)
    monkeypatch.setattr(E, "embed", lambda texts: [None for _t in texts])
    monkeypatch.setattr(E, "nearest", lambda v, allowed, k: [(pieces["entry:902"], 0.9), (pieces["object:903"], 0.85), (pieces["doc:901#2-0"], 0.1)])
    assert {r["ref"]: r["via"] for r in search("order not shipped")} == {"entry:902": "words and meaning", "object:903": "meaning"}

    def down(texts):
        raise OSError("no embedding server")

    monkeypatch.setattr(E, "embed", down)
    assert [r["ref"] for r in search("order not shipped")] == ["entry:902"]          # the words still find it


def test_a_store_that_fails_does_not_stop_the_search(pieces, monkeypatch):
    from supagent.knowledge import pgstore
    from supagent.knowledge.search import search

    def broken(*a, **k):
        raise RuntimeError("the store is away")

    monkeypatch.setattr(pgstore, "active", lambda: True)
    monkeypatch.setattr(pgstore, "search", broken)
    assert [r["ref"] for r in search("zqbroker")] == ["doc:901#1-0"]


# ---------------------------------------------------------------- the days a question names (today: Thursday 24 September 2026)
@pytest.mark.parametrize("said,start,days", [
    ("on 23 September", "2026-09-23", 1), ("September 21, 2025", "2025-09-21", 1), ("on 2026-09-02", "2026-09-02", 1), ("le 2 août", "2026-08-02", 1),
    ("yesterday", "2026-09-23", 1), ("the day before yesterday", "2026-09-22", 1), ("avant-hier", "2026-09-22", 1), ("last Monday", "2026-09-21", 1), ("lundi dernier", "2026-09-21", 1),
    ("this morning", "2026-09-24", 1), ("from 14 to 20 September", "2026-09-14", 7), ("last weekend", "2026-09-19", 2), ("le week-end dernier", "2026-09-19", 2),
    ("this week", "2026-09-21", 7), ("la semaine dernière", "2026-09-14", 7), ("this month", "2026-09-01", 30), ("le mois dernier", "2026-08-01", 31),
    ("on 23 September and the day before", "2026-09-22", 2), ("23 September, then the 21st?", "2026-09-21", 3), ("on 23 September vs one week earlier", "2026-09-16", 8),
    ("two weeks after 2026-09-01 ", "2026-09-01", 15)])
def test_the_days_a_question_names(said, start, days):
    from supagent.knowledge.period import period_window

    a, b = period_window(said, dt.date(2026, 9, 24))
    assert (a.date().isoformat(), (b - a).days) == (start, days)


@pytest.mark.parametrize("said", ["every Monday", "the 2nd?", "on 31 February", "2026-13-45", "the top 5 markets", "", "this weekend", "over the last 3 hours", "on 9999-12-31",
                                  "each Friday"])
def test_what_names_no_day(said):
    from supagent.knowledge.period import period_window

    assert period_window(said, dt.date(2026, 9, 24)) is None


def test_this_weekend_on_a_sunday_and_the_one_before():
    from supagent.knowledge.period import weekend_named

    sunday = dt.date(2026, 9, 27)
    assert weekend_named("this weekend", sunday)[0] == dt.datetime(2026, 9, 26) and weekend_named("last weekend", sunday)[0] == dt.datetime(2026, 9, 19)


# ---------------------------------------------------------------- Grafana's dashboards, listed for the page of the dashboards
def test_the_list_of_grafana_dashboards(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import dashlist, grafana
    from supagent.models import DashItem

    found = [{"uid": f"zq{i}", "title": t, "type": "dash-db", "folderUid": "f1", "folderTitle": "Shop", "url": f"/d/zq{i}/x"} for i, t in enumerate(("Orders", "Payments", "Away"))]
    boards = {f"zq{i}": {"dashboard": {"uid": f"zq{i}", "title": t, "panels": [{"id": 7, "type": "stat", "title": f"{t} late"}]}, "meta": {"updated": when}}
              for i, (t, when) in enumerate((("Orders", "0001-01-01T00:00:00Z"), ("Payments", "2026-09-20T10:00:00Z")))}

    def call_many(items, *_a, **_k):
        out = []
        for tool, args in items:
            if tool == "list_dashboard_versions":
                out.append({"versions": [{"version": 2, "created": "2026-09-02T00:00:00Z", "createdBy": "ann"}, {"version": 9, "created": "2026-09-09T00:00:00Z", "createdBy": "bea"}]})
            else:
                out.append(boards.get(args["uid"]) or grafana.GrafanaError("not found"))
        return out

    monkeypatch.setattr(grafana, "folders", lambda cached=True: [{"uid": "f1", "title": "Shop", "parent": "", "path": "Team / Shop"}])
    monkeypatch.setattr(grafana, "call", lambda tool, args, cached=True: found if args.get("page") == 1 else [])
    monkeypatch.setattr(grafana, "call_many", call_many)
    monkeypatch.setattr(grafana, "link", lambda url: f"https://grafana.invalid{url}")
    db.session.query(DashItem).filter_by(source="grafana").delete()
    db.session.commit()
    got = dashlist.run_job("grafana", "list")
    assert (got["dashboards"], got["read whole"]) == (3, 2)
    rows = {(r.kind, r.ref): r for r in db.session.query(DashItem).filter_by(source="grafana")}
    first, panel = rows[("dashboard", "zq0")], next(r for (k, _x), r in rows.items() if k == "panel" and r.parent == "zq0")
    assert first.folder == "Team / Shop" and str(first.updated_at)[:10] == "2026-09-09" and first.updated_by == "bea"       # (Grafana gives no date: its last version's)
    assert str(rows[("dashboard", "zq1")].updated_at)[:10] == "2026-09-20" and ("dashboard", "zq2") in rows                  # one that is not answered for is listed
    assert panel.title == "Orders late" and panel.link == "https://grafana.invalid/d/zq0/x?viewPanel=7"
    assert dashlist.job("grafana")["running"] is False and not dashlist.job("grafana").get("error")

    def away(*_a, **_k):
        raise grafana.GrafanaError("the server is away")

    monkeypatch.setattr(grafana, "folders", away)
    assert "away" in dashlist.run_job("grafana", "list")["error"] and "away" in dashlist.job("grafana")["error"]             # said on the page
    db.session.query(DashItem).filter_by(source="grafana").delete()
    db.session.commit()


# ---------------------------------------------------------------- what the pages start goes to a worker, or to this server
@pytest.mark.parametrize("mode,alive,refused,where", [("celery", False, False, "celery"), ("auto", True, False, "celery"), ("auto", True, True, "thread"), ("auto", False, False, "thread"), ("thread", True, False, "thread")])
def test_a_job_of_the_pages_goes_to_a_worker_or_is_done_here(ctx, monkeypatch, mode, alive, refused, where):
    from superset.extensions import db

    from supagent import settings, tasks as T
    from supagent.models import Doc

    real, sent, here = settings.get, [], []
    monkeypatch.setattr(settings, "get", lambda k: mode if k == "agent.executor" else real(k))
    monkeypatch.setattr(T, "workers_alive", lambda: alive)
    monkeypatch.setattr(T, "_in_thread", lambda fn, *a, **k: fn(*a))
    for t in (T.dash_task, T.doc_task, T.learn_task):
        def send(args, _t=t, **k):
            if refused:
                raise OSError("the broker is away")
            sent.append((_t.name, args))
        monkeypatch.setattr(t, "apply_async", send)
    monkeypatch.setattr("supagent.dashlist.run_job", lambda *a: here.append(("dash", *a)))
    monkeypatch.setattr("supagent.knowledge.docs.refresh", lambda d: here.append(("doc", d.id)))
    monkeypatch.setattr("supagent.knowledge.index.index_knowledge", lambda: here.append(("index",)))
    monkeypatch.setattr("supagent.knowledge.learner.run_learning", lambda **k: here.append(("learn", k)))
    d = Doc(url="https://wiki.example/zq", title="Zq")
    db.session.add(d)
    db.session.commit()
    i = d.id
    assert {T.dispatch_dash("osd", "list"), T.dispatch_doc(i), T.dispatch_doc(987655), T.dispatch_learning("manual", ["one"])} == {where}
    if where == "celery":
        assert sent == [("supagent.dash", ["osd", "list", []]), ("supagent.doc", [i]), ("supagent.doc", [987655]), ("supagent.learn", ["manual", ["one"]])] and not here
    else:
        assert here == [("dash", "osd", "list", []), ("doc", i), ("index",), ("learn", {"reason": "manual", "databases": ["one"]})] and not sent
    db.session.delete(db.session.get(Doc, i))
    db.session.commit()


def test_what_a_worker_does_for_the_pages(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import tasks as T

    monkeypatch.setattr(db.session, "remove", lambda: None)
    done = []
    monkeypatch.setattr("supagent.dashlist.run_job", lambda *a: done.append(a))
    monkeypatch.setattr("supagent.knowledge.learner.run_learning", lambda **k: done.append(k) or {"status": "done"})
    monkeypatch.setattr("supagent.runner.run_answer", lambda mid: done.append(mid))
    T.dash_task("grafana", "list")
    assert T.learn_task("manual", ["one"]) == {"status": "done"}
    T.answer_task(12)                                                    # (taken by another worker: nothing more to do)
    assert done == [("grafana", "list", None), {"reason": "manual", "databases": ["one"]}, 12]


# ---------------------------------------------------------------- which databases, which SQL
def test_the_databases_of_the_setting(monkeypatch):
    import types

    from supagent import settings, sources as S

    rows = [types.SimpleNamespace(id=i, database_name=n, backend=b) for i, n, b in ((1, "Logs", "osagg"), (2, "Metrics", "promagg"), (3, "Shop", "postgresql"))]
    for value, ids in (([], [1, 2]), (["shop", " 2 "], [2, 3]), (None, [1, 2])):
        monkeypatch.setattr(settings, "get", lambda k, _v=value: _v)
        assert [d.id for d in S.agent_databases(rows)] == ids

    def away(_k):
        raise RuntimeError("no table yet")

    monkeypatch.setattr(settings, "get", away)
    assert [d.id for d in S.agent_databases(rows)] == [1, 2]


@pytest.mark.parametrize("sql,said", [("SELECT 1 FROM a; SELECT 2 FROM b", "exactly one SELECT"), ("DROP TABLE a", "exactly one SELECT"), ("SELECT * FROM (", "SQL syntax error"),
                                      ("SELECT * INTO b FROM a", ""), ("SELECT 1 FROM a LIMIT 1.5", "")])
def test_only_one_select_is_ever_sent(sql, said):
    from supagent.sources import ToolError, _check_select

    with pytest.raises(ToolError, match=said):
        _check_select(sql, 10)
    got, n = _check_select('SELECT app\\nFROM \\"jobs\\"', 10)              # a line break and quotes written out by a model
    assert got == 'SELECT app FROM "jobs" LIMIT 11' and n == 11


def test_far_from_usual_but_the_past_moves_as_much():
    from supagent.sources import _usual

    got = _usual(200.0, [20.0, 100.0, 180.0, 90.0])
    assert got["verdict"] == "normal" and "vary as much (20 to 180)" in got["note"]


# ---------------------------------------------------------------- a document just read is found at once
def test_the_pieces_of_a_document_read_are_made_first(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import index as I
    from supagent.models import Doc, Meta

    d = Doc(kind="url", url="https://wiki.example/fresh", title="Fresh", status="ok", enabled=True, content="The zqfresh service restarts at 03:00.", content_hash="h1", pages=[])
    db.session.add(d)
    db.session.commit()
    i, order = d.id, []
    monkeypatch.setattr(I, "sync", lambda prefixes=None, beat=None: order.append(prefixes) or {"added": 1})
    try:
        out = I._index_once()
        assert order[0] == (f"doc:{i}#",) and out["sync_read"] == {"added": 1} and order[1] is None                 # this one before all the others
        assert db.session.get(Meta, I.DOC_PIECES.format(i)).value == "h1" and i not in I._docs_read_since()
        d = db.session.get(Doc, i)
        d.content_hash = "h2"                                                                                       # read again, another text
        db.session.commit()
        assert i in I._docs_read_since()
        order.clear()

        def broken(prefixes=None, beat=None):
            order.append(prefixes)
            if prefixes:
                raise RuntimeError("locked")
            return {"added": 0}
        monkeypatch.setattr(I, "sync", broken)
        assert "sync_read" not in I._index_once() and order == [(f"doc:{i}#",), None]                                # the whole reading makes them then
        assert db.session.get(Meta, I.DOC_PIECES.format(i)).value == "h2"
    finally:
        db.session.rollback()
        db.session.query(Meta).filter_by(key=I.DOC_PIECES.format(i)).delete()
        db.session.query(Doc).filter_by(id=i).delete()
        db.session.commit()


@pytest.mark.parametrize("url,said", [("ftp://wiki.example/x", "only http and https"), ("https://no-such-host.invalid/x", "unknown host"), ("http://127.0.0.1/x", "")])
def test_an_address_that_may_not_be_read(ctx, monkeypatch, url, said):
    from supagent import settings
    from supagent.knowledge import docs as D

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda k: [] if k == "docs.allowed_domains" else real(k))
    with pytest.raises(D.DocError, match=said):
        D.check_url(url)
