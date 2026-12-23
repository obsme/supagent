"""The commands' other answers: a knowledge store built, searched and warned about, a check with something to do, conflicts and skipped
entries named, what the documents state, the team's charts, wrong names refused with the way out."""
from __future__ import annotations

import json
import types

import pytest

from test_cli_commands import rights_as_they_were, run  # noqa: F401
from test_platform_learned import learned, patch, platform  # noqa: F401


@pytest.fixture()
def store(monkeypatch):
    """The knowledge store as it answers (played): `said` is what each call gives."""
    from supagent.knowledge import pgstore

    said = {"status": {"extensions": {"vector": "0.8"}, "warnings": ["pg_textsearch is a pre-release"]}, "rebuild": {"docs": 12, "names": 30, "bm25": "pg_textsearch", "dims": 64, "seconds": 1.2}}

    def give(key):
        v = said[key]
        if isinstance(v, Exception):
            raise v
        return v

    monkeypatch.setattr(pgstore, "engine", lambda *a, **k: said.get("engine", object()))
    monkeypatch.setattr(pgstore, "status", lambda *a, **k: give("status"))
    monkeypatch.setattr(pgstore, "rebuild", lambda *a, **k: give("rebuild"))
    return said


def test_the_store_at_the_installation(store, learned, capsys):  # noqa: F811
    from supagent.cli import _init_store

    def said():
        _init_store()
        return capsys.readouterr().out

    out = said()
    assert "built (12 pieces, 30 names, pg_textsearch, vectors 64) in 1.2 s" in out and "pre-release" in out
    store["rebuild"] = {"skipped": "another process builds it"}
    assert "not built now (another process builds it)" in said()
    store["status"] = {**store["status"], "state": {"version": 7}, "rows": {"doc": 3}}
    assert "version 7" in said()
    store["status"] = {"extensions": {}}
    assert "not used (no pgvector" in said()
    store["status"] = {"error": "no connection"}
    assert "not built: no connection" in said()
    store["status"] = ValueError("broken")
    assert "not built: ValueError: broken" in said()
    store["engine"] = None
    assert "is not PostgreSQL" in said()


def test_the_store_searched(run, monkeypatch):  # noqa: F811
    from supagent.knowledge import pgstore

    monkeypatch.setattr(pgstore, "search", lambda q, n, **k: [{"score": 0.5, "kind": "metric", "title": "metric up", "via": "words", "ranks": {}, "spelled": [{"word": "upp", "name": "up"}]}])
    monkeypatch.setattr(pgstore, "chats", lambda q, uid, k=6, **kw: [{"at": "2026-12-22", "question": "Is it up?", "tables": ["up"], "answer": "Yes."}])
    assert "[metric] metric up  via words" in run("store", "search", "upp") and "Is it up?" in run("store", "search", "up", "--chats", "--user", "admin")
    monkeypatch.setattr(pgstore, "wipe", lambda: False)
    assert "no store" in run("store", "wipe", "--yes") and "Drop the schema" in run("store", "wipe", input="n\n")
    assert run("store", "status") and run("store", "sync")


def test_the_check_says_what_to_do_and_its_exit_code(run, monkeypatch):  # noqa: F811
    from supagent.light import ready

    lines = [types.SimpleNamespace(state=ready.OK)]
    monkeypatch.setattr(ready, "check", lambda user, seconds: lines)
    monkeypatch.setattr(ready, "text", lambda x: f"{len(x)} line")
    assert "1 line" in run("check")
    lines.append(types.SimpleNamespace(state=ready.BAD))
    assert "2 line" in run("check", "--user", "admin", code=1)


def test_what_is_wrong_in_the_knowledge_is_printed(run, monkeypatch):  # noqa: F811
    from supagent.knowledge import audit, catalog, consolidate, lint, reset

    monkeypatch.setattr(catalog, "conflicts", lambda: {"conflicts": [{"kind": "check", "name": "load", "entries": ["a", "b"], "kept": "a"}], "errors": [{"entry": "c", "error": "not YAML"}]})
    out = run("export-catalog")
    assert "# conflict: check load in ['a', 'b'], kept a" in out and "# skipped entry 'c': not YAML" in out
    monkeypatch.setattr(lint, "warnings", lambda: [{"kind": "name", "subject": "shop", "why": "two things", "fix": "rename one"}])
    assert "[name] shop\n  why: two things\n  fix: rename one\n1 warning\n" in run("lint") and json.loads(run("lint", "--json"))[0]["subject"] == "shop"
    monkeypatch.setattr(consolidate, "run", lambda **k: {"groups": 1, "examples": [("a b", "a-b")]})
    assert "a b = a-b" in run("consolidate", "--dry-run")
    whole = audit.audit()
    monkeypatch.setattr(audit, "audit", lambda: {**whole, "vectors": {"model": "bge", "missing": 4}, "problems": ["a rule nobody reads"]})
    out = run("check-knowledge", code=1)
    assert "without a vector of bge: 4" in out and "- a rule nobody reads" in out

    def refused(*a, **k):
        raise reset.ResetError("a learning runs")

    monkeypatch.setattr(reset, "run", refused)
    assert "a learning runs" in run("reset-knowledge", "--context", "--yes", code=1)
    from superset.extensions import security_manager

    monkeypatch.setattr(security_manager, "find_role", lambda name: None)
    assert "no role" in run("grant", "admin", "--role", "viewer", code=1)


def test_what_the_documents_state(run, monkeypatch):  # noqa: F811
    from supagent.knowledge import docs, proposals, understand

    monkeypatch.setattr(understand, "run", lambda **k: {"units": 2})
    monkeypatch.setattr(understand, "export", lambda: {"relations": [{"from": "shop", "kind": "calls", "to": "cart", "sources": ["doc 1"], "units": 1, "quote": "shop calls cart"}],
                                                       "data_links": [{"part": "shop", "kind": "logs_in", "object_kind": "index", "object": "logs-shop", "sources": ["doc 1"]}]})
    monkeypatch.setattr(proposals, "propose", lambda **k: {"values": 1})
    out = run("understand", "--show", "--propose")
    assert "shop calls cart  [doc 1; 1 unit(s)]" in out and "shop logs_in index logs-shop" in out and 'proposed: {"values": 1}' in out
    monkeypatch.setattr(docs, "refresh_due", lambda: [{"id": 4, "status": "error", "pages": 0, "error": "HTTP 500"}])
    assert "document 4: error, 0 page(s) HTTP 500" in run("index", "--refresh-docs")


def test_the_teams_charts(run, monkeypatch):  # noqa: F811
    import datetime as dt

    from superset.extensions import db

    from supagent.knowledge import charts as K
    from supagent.models import ChartScan

    monkeypatch.setattr(K, "describe_finding", lambda f: "errors: 5 times their usual")
    db.session.add(ChartScan(chart_id=7, status="done", day=dt.date(2026, 12, 22), checked=3, findings=[{"x": 1}], understanding="The errors  of the shop"))
    db.session.commit()
    try:
        out = run("charts")
        assert "chart 7: done 2026-12-22 3 series" in out and "errors: 5 times their usual" in out and "shows: The errors of the shop" in out
    finally:
        db.session.query(ChartScan).filter_by(chart_id=7).delete()
        db.session.commit()


def test_what_the_agent_gives_the_llm(run, monkeypatch):  # noqa: F811
    assert "=== with the question" in run("prompt", "How many errors in shop?", "--user", "admin") and "=== instructions\n" in run("prompt", "How many errors?", "--user", "admin", "--full")
