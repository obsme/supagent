"""A learning run: every osagg and promagg database is learned (the ones left out are listed, with
the reason), each database's AI descriptions come right after it (with a fair share of the time),
the relations between them all at the end; an admin can stop a run, which keeps what it learned,
and start another one."""

from __future__ import annotations

import datetime as dt

import pytest

from conftest import login
from test_knowledge import _database, world  # noqa: F401  (the fixture)


def _no_runs() -> None:
    from superset.extensions import db

    from supagent.models import Change, Run

    db.session.query(Change).delete()
    db.session.query(Run).delete()
    db.session.commit()


@pytest.fixture()
def four(world):
    """Two more OpenSearch databases next to the world's: jobs, metrics, jobs-eu, logs; no run."""
    _database("jobs-eu", "osagg://127.0.0.1:9200/?timezone=Europe/Paris&tables=jobs-eu-*")
    _database("logs", "osagg://127.0.0.1:9200/?timezone=Europe/Paris&tables=logs-*")
    _no_runs()
    return world


def _learnable():
    from superset.extensions import db
    from superset.models.core import Database

    return [d.database_name for d in db.session.query(Database).order_by(Database.id) if d.backend in ("osagg", "promagg")]


def test_every_osagg_and_promagg_database_is_learned_and_the_others_say_why(four):
    from supagent import settings
    from supagent.knowledge.learner import databases_to_learn
    from supagent.security import acting_as

    with acting_as("admin"):
        assert [d.database_name for d in databases_to_learn()] == _learnable()   # all of them, several osagg
    settings.set_value("learn.databases", ["jobs", "metrics", "gone-db"])
    try:
        why: dict[str, str] = {}
        with acting_as("admin"):
            names = [d.database_name for d in databases_to_learn(why=why)]
        assert names == ["jobs", "metrics"]
        assert why["jobs-eu"].startswith("not in learn.databases") and why["logs"].startswith("not in learn.databases")
        assert "no osagg or promagg database has this name" in why["gone-db"]
    finally:
        settings.set_value("learn.databases", [])
    why = {}
    with acting_as("alice"):                        # a learning user who may read the jobs database only
        names = [d.database_name for d in databases_to_learn(why=why)]
    assert "jobs" in names and "metrics" not in names and "alice (learn.user) may not read it" in why["metrics"]


def test_a_stopping_run_whose_process_died_does_not_block_the_next_one(app):
    from superset.extensions import db

    from supagent.knowledge.learner import running_run
    from supagent.knowledge.stopping import ASKED
    from supagent.models import Run

    with app.app_context():
        _no_runs()
        now = dt.datetime.utcnow()
        fresh = Run(kind="learn", reason="test", status="stopping", started_at=now,
                    error=f"{ASKED}{now:%Y-%m-%d %H:%M:%S} UTC")
        old = Run(kind="learn", reason="test", status="stopping", started_at=now - dt.timedelta(minutes=10),
                  error=f"{ASKED}{now - dt.timedelta(minutes=5):%Y-%m-%d %H:%M:%S} UTC")
        db.session.add_all([fresh, old])
        db.session.commit()
        assert running_run().id == fresh.id                          # it ends at its next step: a moment
        assert db.session.get(Run, old.id).status == "stopped"       # asked long ago: its process died
        db.session.get(Run, fresh.id).status = "stopped"
        db.session.commit()
        assert running_run() is None


def test_every_request_to_a_database_checks_the_stop(app):
    from superset.extensions import db

    from supagent.knowledge.stopping import LearningStopped, request_stop, watching
    from supagent.knowledge.throttle import Throttle
    from supagent.models import Run

    with app.app_context():
        _no_runs()
        run = Run(kind="learn", reason="test", status="running")
        db.session.add(run)
        db.session.commit()
        throttle = Throttle(6000, 5, "db")
        sent = []
        with watching(run.id):
            throttle.call(sent.append, 1)
            assert request_stop() == run.id
            with pytest.raises(LearningStopped):
                for _ in range(1000):                               # checked every few seconds at most
                    throttle.call(sent.append, 2)
                    __import__("supagent.knowledge.stopping", fromlist=["x"])._LOCAL.control.at = 0
        assert sent[0] == 1 and len(sent) <= 2
        assert not isinstance(LearningStopped(), Exception)           # never taken for a failed request
        run.status = "stopped"
        db.session.commit()


def test_the_stop_button_and_command(app):
    from superset.extensions import db

    from supagent.cli import supagent
    from supagent.models import Run

    with app.app_context():
        _no_runs()
    with app.test_client() as c:
        login(c, "admin")
        assert c.post("/supagent/admin/api/learn/stop", json={}).status_code == 409   # nothing runs
        with app.app_context():
            run = Run(kind="learn", reason="test", status="running")
            db.session.add(run)
            db.session.commit()
            run_id = run.id
        assert c.post("/supagent/admin/api/learn/stop", json={}).get_json() == {"stopped": run_id}
        with app.app_context():
            assert db.session.get(Run, run_id).status == "stopped"         # at once, not "stopping"
        started = []
        from supagent import tasks as supagent_tasks

        monkey = pytest.MonkeyPatch()
        monkey.setattr(supagent_tasks, "dispatch_learning", lambda *a, **k: started.append(a) or "thread")
        try:
            assert c.post("/supagent/admin/api/learn", json={}).status_code == 200    # Learn now: right away
        finally:
            monkey.undo()
        assert len(started) == 1
    with app.test_client() as c:
        login(c, "alice")                                            # not an admin
        assert c.post("/supagent/admin/api/learn/stop", json={}).status_code in (401, 403)
    with app.app_context():
        db.session.get(Run, run_id).status = "stopped"
        db.session.commit()
        run = Run(kind="learn", reason="test", status="running")
        db.session.add(run)
        db.session.commit()
        out = app.test_cli_runner().invoke(supagent, ["learn", "--stop"])
        assert out.exit_code == 0 and f"learning run {run.id} stopped" in out.output
        db.session.get(Run, run.id).status = "stopped"
        db.session.commit()


def test_a_run_in_progress_shows_what_it_did_so_far(four, app):
    from superset.extensions import db

    from supagent.knowledge.store import upsert
    from supagent.models import KObject, Run

    run = Run(kind="learn", reason="test", status="running", started_at=dt.datetime.utcnow() - dt.timedelta(seconds=5))
    db.session.add(run)
    db.session.commit()
    for k in range(3):
        upsert(run, four["s_prom"], "metric", "", f"progress_{k}", {"metric_type": "gauge", "stats": {"series": 1}})
    db.session.flush()
    obj = db.session.query(KObject).filter_by(name="progress_0").one()
    obj.description, obj.description_source = "About it", "llm"
    db.session.commit()
    with app.test_client() as c:
        login(c, "admin")
        runs = c.get("/supagent/admin/api/runs").get_json()["runs"]
    mine = next(r for r in runs if r["id"] == run.id)
    assert mine["progress"]["new_objects"] >= 3              # found by this run (not the ones only seen again)
    run.status = "done"
    db.session.commit()


def test_only_one_run_starts_at_a_time_for_all_the_processes(app):
    from superset.extensions import db

    from supagent.knowledge.learner import _start_run, run_learning
    from supagent.models import Run

    with app.app_context():
        _no_runs()
        first = _start_run("schedule")
        assert first and _start_run("schedule") is None          # another worker, the same minute: no second run
        out = run_learning(reason="manual")
        assert out["status"] == "skipped" and out["run"] == first
        db.session.query(Run).filter(Run.id == first).update({"status": "done"})
        db.session.commit()
        second = _start_run("manual")
        assert second and second != first
        _no_runs()


def test_stop_frees_a_run_whose_process_died(app):
    """A restart during a run left it "running": Stop ends it, and a new run starts at once."""
    from superset.extensions import db

    from supagent.knowledge.learner import _start_run, running_run
    from supagent.knowledge.stopping import request_stop
    from supagent.models import Run

    with app.app_context():
        _no_runs()
        dead = Run(kind="learn", reason="schedule", status="running",
                   started_at=dt.datetime.utcnow() - dt.timedelta(minutes=5))
        db.session.add(dead)
        db.session.commit()
        assert running_run().id == dead.id and _start_run("manual") is None
        assert request_stop() == dead.id
        assert running_run() is None and _start_run("manual")
        _no_runs()
