"""Every command an administrator types (`superset supagent ...`), run for real on a small learned platform: what it prints,
what it changes, what it refuses. The LLM is played; nothing leaves the test."""
from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from test_platform_learned import learned  # noqa: F401
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401


@pytest.fixture()
def run(learned, app):  # noqa: F811
    from supagent.cli import supagent

    def go(*args, code=0, input=None):
        with app.app_context():
            from superset.extensions import db

            db.session.rollback()
        out = CliRunner().invoke(supagent, [str(a) for a in args], obj=__import__("flask").cli.ScriptInfo(create_app=lambda: app), input=input)
        assert out.exit_code == code, f"{args}: {out.exit_code} {out.output[-1500:]} {out.exception!r}"
        return out.output

    return go


@pytest.fixture(scope="module", autouse=True)
def rights_as_they_were(app):
    """These commands give roles and permissions: the users and the roles of the other files get theirs back."""
    from superset.extensions import db, security_manager as sm

    with app.app_context():
        users = {u.username: [r.name for r in u.roles] for u in sm.get_all_users()}
        roles = {r.name: {p.id for p in r.permissions} for r in sm.get_all_roles()}
    yield
    with app.app_context():
        db.session.rollback()
        for u in sm.get_all_users():
            if u.username in users:
                u.roles = [r for r in (sm.find_role(n) for n in users[u.username]) if r is not None]
        for r in sm.get_all_roles():
            if r.name in roles:
                r.permissions = [p for p in r.permissions if p.id in roles[r.name]]
            elif r.name.startswith("AI "):
                r.permissions = []
        db.session.commit()


def test_init_twice_changes_nothing_the_second_time(run):
    first = run("init")
    assert "tables: schema version" in first and "superset supagent check" in first and "AI Viewer" in first
    again = run("init", "--viewer-data", "all")
    assert "up to date" in again and "the data: every database (--viewer-data all)" in again and "the data: none given here" in first


def test_init_never_says_no_data_is_given_while_the_viewers_read_everything(run, app):
    from superset.extensions import db, security_manager as sm

    from supagent import settings

    run("init", "--viewer-data", "all")
    settings.set_value("roles.viewer_data", None)
    out = run("init")                                           # (a permission given is never taken away: it is said)
    assert "the data: EVERY DATABASE, given before and kept" in out and "none given here" not in out
    assert "remove all_database_access and all_datasource_access from the role AI Viewer" in out
    with app.app_context():
        role = sm.find_role("AI Viewer")
        role.permissions = [p for p in role.permissions if p.permission.name not in ("all_database_access", "all_datasource_access")]
        db.session.commit()
    assert "the data: none given here" in run("init")


def test_the_roles_and_who_has_them(run):
    assert "alice: " in run("grant", "alice", "nobody-here", "--role", "editor")
    out = run("grant", "nobody-here")
    assert "nobody-here: no such user" in out
    assert "--apply or --undo, not both" in run("roles", "--apply", "--undo", code=1)
    assert "Admin" in run("roles")
    assert "done: the roles are Admin, Editor and Viewer" in run("roles", "--apply", "--force")
    try:
        assert "Viewer" in run("grant", "alice")
        assert "Admin = everything" in run("init")
    finally:
        assert "done: Alpha, Gamma and the AI roles are back" in run("roles", "--undo")
    assert "Error" in run("roles", "--undo", code=1)


def test_the_llm_is_tested(run, monkeypatch):
    from supagent import llm as L

    class Good:
        def check(self):
            return {"model": "small-model", "said": "OK", "limits": {"context": 8192}}

        def profile(self):
            return {"said": ["thinking is switched off", "tool calls work"]}

    monkeypatch.setattr(L, "LLM", Good)
    out = run("test-llm", "--profile")
    assert "model: small-model" in out and '"context": 8192' in out and "  - tool calls work" in out

    class Bad:
        def __init__(self):
            raise L.LLMError("no address") if hasattr(L, "LLMError") else RuntimeError("no address")

    monkeypatch.setattr(L, "LLM", Bad)
    assert "no address" in run("test-llm", code=1)


def test_the_catalog_goes_in_and_comes_out(run, tmp_path):
    f = tmp_path / "catalog.yaml"
    f.write_text("glossary:\n  failed order: STATUS = 'FAILED'\nrules:\n  - Yesterday is the business day before today.\n", encoding="utf-8")
    out = run("import-catalog", f)
    assert "imported: " in out and "not read, no such section in a catalog: rules" in out and "imported: " in run("import-catalog", f, "--replace")
    out = run("export-catalog")
    assert "failed order" in out
    f.write_text("glossary: [", encoding="utf-8")
    assert "invalid YAML" in run("import-catalog", f, code=1)


def test_what_is_known_is_shown(run):
    out = run("knowledge", "--changes", 30)
    assert "learned 20" in out and "\nrun " in out
    assert run("search", "failed order") is not None and json.loads(run("stats")) is not None and "metrics" in run("names")


def test_documents_and_the_index(run, monkeypatch):
    from supagent import llm as L

    class Silent:
        model = "none"

        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            raise RuntimeError("the LLM is off")

    monkeypatch.setattr(L, "LLM", Silent)
    assert '"' in run("index", "--refresh-docs") and '"' in run("index", "--minutes", "1")


def test_the_store_without_postgresql(run):
    assert run("store", "status").strip()
    assert "the store needs PostgreSQL" in run("store", "rebuild", code=1)
    run("store", "sync")
    assert "no store" in run("store", "wipe", "--yes") or "dropped" in run("store", "wipe", "--yes")
    run("store", "wipe", input="n\n")
    assert "no store" in run("store", "search", "orders", code=1)
    assert run("store", "search", "orders", "--chats", "--user", "admin") == ""


def test_a_backup_and_its_return(run, tmp_path, monkeypatch):
    from supagent import settings

    settings.set_value("backup.dir", str(tmp_path))
    try:
        out = run("backup", "--no-vectors")
        assert '"status": "done"' in out
        listed = run("backups")
        name = next(w for w in listed.split() if w.endswith(".zip"))
        assert "1 backup(s) in" in listed
        assert "add --yes" in run("restore", name) and "not in this backup: nothing-such" in run("restore", name, "--parts", "nothing-such", code=1)
        assert '"status": "done"' in run("restore", name, "--parts", "catalog", "--yes")
        assert "Error" in run("restore", "no-such.zip", code=1)
        bad = tmp_path / name.replace("supagent", "supagent")
        (tmp_path / ("x" + bad.name)).write_bytes(b"not a zip")
        assert "Error" in run("restore", "x" + bad.name, code=1)
    finally:
        settings.set_value("backup.dir", None)


def test_chats_listed_and_deleted(run, app):
    from superset.extensions import db, security_manager

    from supagent.models import Conversation

    with app.app_context():
        u = security_manager.find_user(username="alice")
        rows = [Conversation(user_id=u.id, title=f"chat {i}") for i in range(3)]
        db.session.add_all(rows)
        db.session.commit()
        ids = [r.id for r in rows]
    out = run("conversations", "--user", "alice")
    assert "chat 2" in out and "To delete: " in out
    assert "no Superset user" in run("conversations", "--user", "who-is-this", code=1) and "--all needs --user" in run("conversations", "--all", code=1)
    assert "Nothing to delete." in run("conversations", "--delete", 999999)
    assert "1 chat(s) would be deleted" in run("conversations", "--delete", ids[0], "--delete", 999998, "--user", "alice")
    assert "Deleted 1 chat(s)" in run("conversations", "--delete", ids[0], "--yes")
    assert "Deleted 2 chat(s)" in run("conversations", "--user", "alice", "--all", "--yes")


def test_what_was_learned_is_forgotten_last(run):
    out = run("forget-learned", "--database", "Mimir")
    assert "Nothing was changed. Add --yes" in out or "nothing learned yet for Mimir" in out
    assert "Nothing was changed" in run("forget-learned")
    assert "Forgotten." in run("forget-learned", "--everything", "--yes")
    assert "no object, 0 changes" in run("forget-learned")


def test_the_tools_are_not_served_open_to_all(run, monkeypatch):
    from supagent import settings

    settings.set_value("mcp.user", None)
    assert "set mcp.user" in run("mcp", code=1)
    settings.set_value("mcp.user", "admin")
    try:
        assert "set mcp.token first" in run("mcp", "--host", "0.0.0.0", code=1)
        import fastmcp

        served = []
        monkeypatch.setattr(fastmcp.FastMCP, "run", lambda self, **k: served.append(k))
        assert "The monitoring map on http://127.0.0.1:5009/mcp" in run("mcp") and served[-1]["port"] == 5009
        settings.set_value("mcp.token", "t0ken")
        assert "read only" in run("mcp", "--host", "0.0.0.0") and served[-1]["middleware"]
    finally:
        settings.set_value("mcp.user", None)
        settings.set_value("mcp.token", None)


# ---- (0.19.0)
def test_settings_from_the_command_line(run):
    from supagent import settings

    with_words = run("settings", "--set", "learn.stop_after_errors=7")
    assert "learn.stop_after_errors" in with_words
    assert int(settings.get("learn.stop_after_errors")) == 7
    assert "KEY=VALUE" in run("settings", "--set", "learn.stop_after_errors", code=2)
    assert "no.such" in run("settings", "--set", "no.such=1", code=1) and "Error" in run("settings", "--set", "learn.stop_after_errors=many", code=1)
    run("settings", "--unset", "learn.stop_after_errors")
    assert int(settings.get("learn.stop_after_errors")) == settings.BY_KEY["learn.stop_after_errors"].default


def test_a_learning_run_ends_with_what_it_did(run, monkeypatch):
    from supagent.knowledge import learner

    asked = []
    monkeypatch.setattr(learner, "run_learning", lambda **k: asked.append(k) or {"status": "done", "run": 5})
    monkeypatch.setattr(learner, "run_in_words", lambda out: f"run {out['run']}: in words")
    assert "run 5: in words" in run("learn", "--database", "one", "--minutes", "3") and asked[0] == {"reason": "cli", "databases": ["one"], "max_minutes": 3}
    assert '"run": 5' in run("learn", "--json")
    monkeypatch.setattr(learner, "run_learning", lambda **k: {"status": "error", "run": 6})
    assert "run 6" in run("learn", code=1)                                    # (a scheduler sees that it failed)


def test_the_tables_of_the_full_agent_are_listed_then_removed(run, app):
    import sqlalchemy as sa
    from superset.extensions import db

    from supagent.models import OLD_TABLES

    assert "none: this database holds only the tables in use" in run("old-tables")
    with app.app_context(), db.engine.begin() as con:
        con.execute(sa.text(f"CREATE TABLE {OLD_TABLES[0]} (id integer)"))
        con.execute(sa.text(f"INSERT INTO {OLD_TABLES[0]} VALUES (1)"))
    out = run("old-tables")
    assert OLD_TABLES[0] in out and "1 rows" in out and "add --drop" in out
    assert "1 tables removed" in run("old-tables", "--drop") and "none: this database" in run("old-tables")


def test_two_entries_that_disagree_are_said(run, monkeypatch):
    from supagent.knowledge import catalog

    monkeypatch.setattr(catalog, "conflicts", lambda: {"conflicts": [{"kind": "metric", "name": "up", "entries": ["a", "b"], "kept": "b"}], "errors": [{"entry": "c", "error": "no YAML"}]})
    out = run("export-catalog")
    assert "# conflict: metric up in ['a', 'b'], kept b" in out and "# skipped entry 'c': no YAML" in out


def test_a_backup_that_fails_fails_the_command(run, monkeypatch):
    from supagent.knowledge import backup as B

    monkeypatch.setattr(B, "run_backup", lambda **k: {"status": "error", "error": "the disk is full"})
    assert "the disk is full" in run("backup", code=1)


def test_the_sites_read_with_the_index(run, monkeypatch):
    monkeypatch.setattr("supagent.knowledge.docs.refresh_due", lambda: [{"id": 3, "status": "ok", "pages": 2}, {"id": 4, "status": "error", "pages": 0, "error": "unknown host"}])
    monkeypatch.setattr("supagent.knowledge.index.index_knowledge", lambda *a, **k: {})
    out = run("index", "--refresh-docs")
    assert "document 3: ok, 2 page(s)" in out and "document 4: error, 0 page(s) unknown host" in out
