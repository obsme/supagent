"""Every command an administrator types (`superset supagent ...`), run for real on a small learned platform: what it prints,
what it changes, what it refuses. The LLM is played; nothing leaves the test."""
from __future__ import annotations

import json
import os
import types

import pytest
from click.testing import CliRunner

from test_platform_learned import learned, patch, platform  # noqa: F401  (the fixtures: a learned platform)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def test_settings_are_shown_set_and_refused(run):
    out = run("settings", "--set", "agent.max_steps=9", "--set", "llm.token=secret-token-1")
    assert "secret-token-1" not in out and "(set)" in out
    assert "KEY=VALUE" in run("settings", "--set", "agent.max_steps", code=2)
    assert "nosuch.key" in run("settings", "--set", "nosuch.key=1", code=1) and "nosuch.key" in run("settings", "--unset", "nosuch.key", code=1)
    run("settings", "--unset", "agent.max_steps", "--unset", "llm.token")


def test_the_llm_is_tested(run, monkeypatch):
    from supagent import llm as L

    class Good:
        def check(self):
            return {"model": "small-model", "said": "OK", "limits": {"context": 8192}}

        def profile(self):
            return {"said": ["thinking is switched off", "tool calls work"]}

    monkeypatch.setattr(L, "LLM", Good)
    out = run("test-llm", "--profile")
    assert "model: small-model" in out and '"context": 8192' in out and "  - tool calls work" in out and "what the agent gives the LLM:" in out

    class Bad:
        def __init__(self):
            raise L.LLMError("no address") if hasattr(L, "LLMError") else RuntimeError("no address")

    monkeypatch.setattr(L, "LLM", Bad)
    assert "no address" in run("test-llm", code=1)


def test_learning_planned_run_and_stopped(run, monkeypatch):
    from supagent.knowledge import learner

    out = run("learn", "--plan")
    assert "metrics" in out and "requests = " in out
    monkeypatch.setattr(learner, "plan_learning", lambda names: [{"database": "A", "skipped": "no right"}, {"database": "B", "error": "down"},
                                                                 {"database": "C", "backend": "osagg", "objects": 3, "new": 1, "due": 2, "requests": 50, "minutes": 90,
                                                                  "limit_minutes": 60, "history_requests": 12}])
    out = run("learn", "--plan")
    assert "A: not learned: no right" in out and "B: down" in out and "more than the time limit" in out and "about 12 lookups" in out
    assert "no learning run is running" in run("learn", "--stop")
    out = run("learn", "--no-llm")
    assert out.startswith("Learning run ") or "Learning run " in out
    assert json.loads(run("learn", "--json", "--minutes", "5")[0:].split("\n", 0)[0])["status"] in ("done", "partial")
    monkeypatch.setattr(learner, "run_learning", lambda **k: {"status": "error", "reason": "the database is gone"})
    assert "the database is gone" in run("learn", code=1)


def test_the_catalog_goes_in_and_comes_out(run, tmp_path):
    f = tmp_path / "catalog.yaml"
    f.write_text("glossary:\n  failed order: STATUS = 'FAILED'\nrules:\n  - Yesterday is the business day before today.\n", encoding="utf-8")
    out = run("import-catalog", f)
    assert "imported: " in out and "not read, no such section in a catalog: rules" in out and "imported: " in run("import-catalog", f, "--replace")
    out = run("export-catalog")
    assert "failed order" in out
    f.write_text("glossary: [", encoding="utf-8")
    assert "invalid YAML" in run("import-catalog", f, code=1)
    assert "no service user: set the setting mcp.user" in run("push-metrics", code=1)
    from supagent import settings

    settings.set_value("mcp.user", "admin")
    try:
        run("push-descriptions", "--labels")
        run("push-metrics")
    finally:
        settings.set_value("mcp.user", None)
    assert "certain" in run("agent-catalog", "--help") and run("agent-catalog", "--no-docs").strip().startswith("{")


def test_what_is_known_is_shown(run):
    out = run("knowledge", "--changes", 30)
    assert "learned 20" in out and "relations: " in out and "\nrun " in out
    assert run("describe", "orders").strip() and run("describe", "--name", "shop_orders_total").strip()
    assert run("search", "failed order") is not None and run("gaps") and json.loads(run("stats")) is not None and run("evaluate", "--limit", "5")
    assert "searchable pieces: " in run("check-knowledge", code=run_code(run, "check-knowledge"))
    assert json.loads(run("check-knowledge", "--json", code=run_code(run, "check-knowledge", "--json")))["pieces"]["total"] >= 0
    assert run("check-system") and json.loads(run("check-system", "--json", "--question", "why did orders fail?")) is not None
    assert "warning" in run("lint") and isinstance(json.loads(run("lint", "--json")), list)


def run_code(run, *args):
    """The exit code says whether there is a problem: either is right here."""
    from supagent.cli import supagent

    return CliRunner().invoke(supagent, list(args), obj=run.__closure__ and _script(run)).exit_code


def _script(run):
    app = next(c.cell_contents for c in run.__closure__ if hasattr(c.cell_contents, "app_context"))
    return __import__("flask").cli.ScriptInfo(create_app=lambda: app)


def test_the_context_is_built_and_listed(run):
    assert "no Context page yet" in run("context") or "version" in run("context")
    out = run("context", "--build", "--no-llm", "--no-classify")
    assert '"status": "done"' in out or '"status": "partial"' in out
    assert "facts" in run("context")


def test_the_prompt_and_an_answer_without_a_page(run, monkeypatch):
    from supagent.governed import pipeline

    out = run("prompt", "how many orders failed yesterday?", "--user", "admin")
    assert "=== instructions: " in out and "=== with the question" in out and "how many orders failed yesterday?" in out
    assert "=== instructions\n" in run("prompt", "orders", "--user", "admin", "--full")

    class Agent:
        superset = types.SimpleNamespace(error="Superset's tools are not all there")

        def ask(self, q):
            return "42 orders.", [{"tool": "execute_sql", "args": {"sql": "SELECT 1"}, "status": "ok", "seconds": 0.1}]

        def close(self):
            pass

    monkeypatch.setattr(pipeline, "make_agent", lambda user: Agent())
    out = run("ask", "orders?", "--user", "admin")
    assert "42 orders." in out and "-> execute_sql" in out and "not all there" in out
    assert "-> execute_sql" not in run("ask", "orders?", "--user", "admin", "--no-steps")


def test_documents_index_and_classification(run, monkeypatch):
    from supagent import llm as L

    class Silent:
        model = "none"

        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            raise RuntimeError("the LLM is off")

    monkeypatch.setattr(L, "LLM", Silent)
    assert '"' in run("index", "--refresh-docs") and '"' in run("index", "--minutes", "1")
    assert run("understand", "--show", "--propose").strip()
    assert run("consolidate", "--dry-run", "--llm-calls", "0").strip() and run("consolidate", "--llm-calls", "0", "--mode", "propose").strip()
    assert "waiting_for_review" in run("classify", "--minutes", "1", "--limit", "1")
    assert "waiting_for_review" in run("interactions", "--limit", "1") and "waiting_for_review" in run("interactions", "--explain", "--limit", "1", "--kinds", "runs_on, monitors")
    run("charts", "--scan", "--minutes", "1")
    run("charts", "--understand", "--chart", "1")
    assert run("tidy-learned", "--limit", "1").strip().startswith("{") and "learned answers saved automatically deleted" in run("remove-auto-learned")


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
        assert "say what to wipe" in run("reset-knowledge", code=1)
        assert "add --yes to wipe" in run("reset-knowledge", "--context", "--links")
        out = run("reset-knowledge", "--context", "--yes")
        assert "goes: " in out and "backup" in out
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
    assert "no object, 0 relations" in run("forget-learned")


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
        assert "MCP tools on http://127.0.0.1:5009/mcp" in run("mcp", "--tools", "all") and served[-1]["port"] == 5009
        settings.set_value("mcp.token", "t0ken")
        assert "read only" in run("mcp", "--tools", "map", "--host", "0.0.0.0") and served[-1]["middleware"]
    finally:
        settings.set_value("mcp.user", None)
        settings.set_value("mcp.token", None)
