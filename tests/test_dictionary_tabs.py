"""The Data dictionary's Knowledge tab (catalog, documents and sites, team memory, read only) and
what the agent learned by itself (its catalog entries, where the data is from the answers, the AI
descriptions to verify, the relations measured), for the users of the AI Agent role: each one sees
only what concerns the databases they may query."""

from __future__ import annotations

from conftest import login
from test_knowledge import world  # noqa: F401  (the fixture)


def _get(app, user: str, path: str) -> dict:
    """A request as `user`, in its own app context (the fixture's context would keep the first
    user's roles in flask.g for the next requests: in a real server each request has its own)."""
    with app.app_context(), app.test_client() as c:
        login(c, user)
        return c.get(path).get_json()


def _setup(world):
    from superset.extensions import db

    from supagent.knowledge.catalog import AGENT
    from supagent.models import Doc, Entry, KObject

    jobs, metrics = world["jobs"], world["metrics"]
    rows = [
        Entry(title="Failure rate", classification="formula", content="failure_rate = failed / all",
              updated_by="admin", created_by="admin"),
        Entry(title="cpu_busy_pct (agent)", classification="formula", content="100 * busy / all", updated_by=AGENT,
              created_by=AGENT, origin="formula:cpu", evidence={"database_id": metrics.id, "answers": [1, 2]}),
        Entry(title="jobs_per_node (agent)", classification="formula", content="COUNT(*) BY NODE", updated_by=AGENT,
              created_by=AGENT, origin="formula:jobs", evidence={"database_id": jobs.id, "answers": [3, 4]}),
        Doc(kind="upload", title="Runbook", content="Step 1. " * 400, status="ok", enabled=True),
        Doc(kind="url", title="Old wiki", content="gone", status="ok", enabled=False),
    ]
    db.session.add_all(rows)
    node = db.session.query(KObject).filter_by(kind="field", parent="jobs", name="NODE").one()
    node.description, node.description_source, node.verified = "Server of the run", "llm", False
    db.session.commit()
    return rows


def _cleanup(rows):
    from superset.extensions import db

    for r in rows:
        db.session.delete(db.session.merge(r))
    db.session.commit()


def test_the_knowledge_tab_for_a_user_of_the_ai_agent_role(world, app):
    rows = _setup(world)
    try:
        d = _get(app, "alice", "/supagent/dictionary/api/knowledge")
        titles = [e["title"] for e in d["entries"]]
        assert "Failure rate" in titles and "jobs_per_node (agent)" in titles
        assert "cpu_busy_pct (agent)" not in titles                    # learned on a database alice may not query
        assert [x["title"] for x in d["docs"]] == ["Runbook"]            # the enabled ones
        assert len(d["docs"][0]["excerpt"]) == 1500 and d["docs"][0]["chars"] == 3200
        titles = [e["title"] for e in _get(app, "admin", "/supagent/dictionary/api/knowledge")["entries"]]
        assert "cpu_busy_pct (agent)" in titles
    finally:
        _cleanup(rows)
