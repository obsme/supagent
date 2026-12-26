"""Long lists in pages, like Browse: the query timings, the changes, the relations of the Data
dictionary, and the runs of the settings page (which also says whether a run is running, for
the Stop button, whatever the page shown)."""

from __future__ import annotations

from conftest import login


def _get(app, user: str, path: str) -> dict:
    with app.app_context(), app.test_client() as c:
        login(c, user)
        return c.get(path).get_json()


def test_the_runs_come_in_pages_and_say_what_is_running(app):
    from superset.extensions import db

    from supagent.models import Run

    with app.app_context():
        db.session.query(Run).delete()
        runs = [Run(kind="learn", reason="schedule", status="done") for _ in range(19)]
        runs.append(Run(kind="context", reason="manual", status="running"))      # the newest
        db.session.add_all(runs)
        db.session.commit()
        running_id = runs[-1].id
    try:
        page2 = _get(app, "admin", "/supagent/admin/api/runs?page=1&size=15")
        assert (len(page2["runs"]), page2["total"]) == (5, 20)
        assert page2["running"] == running_id                                 # not on this page, still known
        page1 = _get(app, "admin", "/supagent/admin/api/runs?page=0&size=15")
        assert page1["runs"][0]["kind"] == "context"
    finally:
        with app.app_context():
            db.session.query(Run).delete()
            db.session.commit()
