"""The commands' other answers: a knowledge store built, searched and warned about, a check with something to do, conflicts and skipped
entries named, what the documents state, the team's charts, wrong names refused with the way out."""
from __future__ import annotations

import types

import pytest

from test_cli_commands import run  # noqa: F401
from test_platform_learned import learned  # noqa: F401
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401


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
