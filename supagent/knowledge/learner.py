"""One learning run: every osagg and promagg database (or the ones of learn.databases) is read
as the learning user, one after the other, and what changed since the last run is recorded. While
they are read, the LLM describes what nobody described yet (supagent.knowledge.describer: after
the catalog, as the objects are learned); once every database is read, the relations between them
all are measured, the catalog is applied, and the time left describes what is still missing. The
databases left out, and why, are in the run's statistics. An admin can stop a run (the Stop
button): it ends as "stopped", keeping what it learned.

Runs every day at learn.hour (Celery beat, task supagent.learn_tick), from the admin page
("Learn now") or with `superset supagent learn`. A run stops after learn.max_minutes; the
next one starts with what was not learned (new objects first, then the oldest profiles).

The databases never learned come first (one just added is learned the same day), and each
database gets a fair share of the time left (the time left divided by the databases left), so
that a very big one (thousands of metrics) cannot keep the others waiting for days: it goes on
at the next run. The settings page shows, while the run goes, the database being learned, the
ones still to come, and the ones left out with the reason.

One run at a time for all the web servers and workers: starting a run holds a row lock
(supagent_meta 'learn:start') while it checks that none is running."""

from __future__ import annotations

import datetime as dt
import json
import logging
import time
import traceback
from typing import Any

from superset import db

from supagent import settings
from supagent.models import Run

log = logging.getLogger(__name__)
BACKENDS = ("osagg", "promagg")
START_LOCK = "learn:start"


def learning_username() -> str:
    """learn.user, else the first active Admin."""
    from superset.extensions import security_manager

    name = settings.get("learn.user")
    if name:
        return name
    admin = security_manager.find_role("Admin")
    users = sorted((u for u in (admin.user if admin is not None else []) if getattr(u, "active", True)),
                   key=lambda u: u.id)
    if not users:
        raise RuntimeError("no active Admin user to learn as: set learn.user")
    return users[0].username


def databases_to_learn(only: list[str] | None = None, why: dict[str, str] | None = None) -> list[Any]:
    """The osagg and promagg databases to learn: all of them, or those of learn.databases (or of
    `only`), that the current (learning) user may read. `why` receives the ones left out, with
    the reason, and the names of learn.databases that match no such database."""
    from flask import g
    from superset.extensions import security_manager
    from superset.models.core import Database

    wanted = [str(x) for x in (only or settings.get("learn.databases") or [])]
    source = "the databases asked for" if only else "learn.databases"
    out, matched = [], set()
    for d in db.session.query(Database).order_by(Database.id):
        if d.backend not in BACKENDS:
            continue
        if wanted and str(d.id) not in wanted and d.database_name not in wanted:
            if why is not None:
                why[d.database_name] = f"not in {source} ({', '.join(wanted)})"
            continue
        matched |= {str(d.id), d.database_name}
        if security_manager.can_access_database(d):
            out.append(d)
        elif why is not None:
            user = getattr(getattr(g, "user", None), "username", None) or "the learning user"
            why[d.database_name] = f"{user} (learn.user) may not read it: give that user access to it"
    if why is not None:
        for w in wanted:
            if w not in matched:
                why[w] = f"named in {source}, but no osagg or promagg database has this name or id"
    return out


def _flat(res: Any) -> dict[str, Any]:
    """A step's result as counts (nested results one level down: {"sync": {"added": 3}} -> sync.added)."""
    if not isinstance(res, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in res.items():
        if isinstance(v, dict):
            out.update({f"{k}.{kk}": vv for kk, vv in v.items() if not isinstance(vv, (dict, list))})
        elif not isinstance(v, list):
            out[k] = v
    return out


def in_order(targets: list[Any]) -> list[Any]:
    """The databases never learned first (by id), then the others (by id)."""
    from supagent.models import Source

    learned = {i for (i,) in db.session.query(Source.database_id).filter(Source.last_learned_at.isnot(None))}
    return sorted(targets, key=lambda d: (d.id in learned, d.id))


def _publish(run_id: int, stats: dict[str, Any]) -> None:
    """What the run did so far, for the settings page (a run can take hours)."""
    import copy

    try:
        (db.session.query(Run).filter(Run.id == run_id)
         .update({"stats": copy.deepcopy(stats)}, synchronize_session=False))
        db.session.commit()
    except Exception:  # pylint: disable=broad-except   (the page shows it at the end)
        db.session.rollback()


def _publish_apart(run_id: int, stats: dict[str, Any]) -> None:
    """(0.11.1.1) _publish through a connection of its own, never the session's: called in the middle of a step's work
    not committed yet (the index step writes the search's pieces in one transaction), which a commit or a rollback of
    the session here would cut."""
    import copy

    from sqlalchemy import text

    t = Run.__table__
    try:
        with db.engine.begin() as con:
            if con.dialect.name == "postgresql":
                con.execute(text("SET LOCAL lock_timeout = '5s'"))
            elif con.dialect.name == "sqlite":           # (0.14.0) one writer at a time, often this step's own session: it
                con.execute(text("PRAGMA busy_timeout = 200"))      # waited for itself at each beat, five seconds or more
            try:
                con.execute(t.update().where(t.c.id == run_id).values(stats=copy.deepcopy(stats)))
            finally:
                if con.dialect.name == "sqlite":
                    con.execute(text("PRAGMA busy_timeout = 5000"))
    except Exception as ex:  # pylint: disable=broad-except   (the next beat, or the step's end, says it)
        log.debug("supagent learn: run %s: its progress was not saved: %s", run_id, str(ex)[:200])


class Steps:
    """What a run does, step by step (the settings page's runs list and the server log): name,
    database, start (UTC), seconds and counts of each step. The step in progress is published as
    it goes (at most every PUBLISH_S seconds) and kept, marked, when the run stops or fails; the
    descriptions written meanwhile by the describer thread are shown with it ("during")."""
    PUBLISH_S = 15.0

    def __init__(self, run_id: int, stats: dict[str, Any]) -> None:
        self.run_id, self.stats = run_id, stats
        self.items: list[dict[str, Any]] = stats.setdefault("steps", [])
        self.current: dict[str, Any] | None = None
        self.t0 = 0.0
        self.published = 0.0
        self.describer: Any = None

    def begin(self, name: str, database: str | None = None) -> None:
        self.end()
        self.current = {"step": name, "at": dt.datetime.utcnow().isoformat(timespec="seconds")}
        if database:
            self.current["database"] = database
        self.items.append(self.current)
        self.t0 = time.time()
        self.publish()

    def update(self, **counts: Any) -> None:
        if self.current is not None:
            self.current.update({k: v for k, v in counts.items() if v not in (None, {}, [])})
            if time.time() - self.published >= self.PUBLISH_S:
                self.publish()

    def end(self, **counts: Any) -> None:
        step = self.current
        if step is None:
            return
        step.update({k: v for k, v in counts.items() if v not in (None, {}, [])})
        step.pop("phase", None)
        step["seconds"] = round(time.time() - self.t0, 1)
        self.current = None
        shown = {k: v for k, v in step.items() if k not in ("step", "at", "database", "seconds")}
        log.info("supagent learn: run %s: %s%s: %s s %s", self.run_id, step["step"],
                 f" ({step['database']})" if step.get("database") else "", step["seconds"],
                 json.dumps(shown, default=str)[:600])
        self.publish()

    def progress(self, phase: str) -> None:
        """(0.11.1.1) What the step in progress does now, shown as "running (phase)", and published through a
        connection of its own at most every PUBLISH_S (the step's work is not committed yet): its beat keeps the run
        from being taken for dead (running_run) while one step takes long (the index step's embeddings)."""
        if self.current is None:
            return
        self.current["phase"] = str(phase)[:200]
        if time.time() - self.published >= self.PUBLISH_S:
            self.published = time.time()
            self.stats["beat"] = dt.datetime.utcnow().isoformat(timespec="seconds")
            _publish_apart(self.run_id, self.stats)

    def interrupted(self, why: str) -> None:
        if self.current is not None:
            self.current["interrupted"] = why[:300]
            self.end()

    def publish(self) -> None:
        if self.describer is not None:                  # the descriptions written meanwhile
            out = self.describer.out
            self.stats["during"] = {k: out.get(k, 0) for k in ("written", "copied", "requests", "tokens")}
        self.published = time.time()
        self.stats["beat"] = dt.datetime.utcnow().isoformat(timespec="seconds")   # (0.11.0) alive: see last_alive
        _publish(self.run_id, self.stats)


def run_in_words(out: dict[str, Any]) -> str:
    """(0.14.0) A finished run for a person: its state, a line per step, what was left and why (the command `learn`)."""
    run_id = out.get("run")
    row = db.session.get(Run, run_id) if run_id else None
    stats = dict((row.stats if row is not None else None) or {})
    if out.get("status") == "skipped" or row is None:
        return f"Nothing learned: {out.get('reason') or out.get('error') or out.get('status') or 'no run was made'}"
    took = f" in {(row.finished_at - row.started_at).total_seconds():.0f} s" if row.finished_at and row.started_at else ""
    lines = [f"Learning run {run_id}: {row.status}{took}" + (f". {row.error}" if row.error else "")]
    for s in stats.get("steps") or []:
        told = [f"{v:,} {k.replace('_', ' ')}" for k, v in s.items() if isinstance(v, int) and not isinstance(v, bool) and v and k not in ("seconds", "of", "listed", "due", "new") and "." not in k][:5]
        wrong = s.get("interrupted") or s.get("error") or (s.get("last_error") if s.get("errors") else None)
        lines.append(f"  {'!' if wrong else '-'} {s.get('step')}{' (' + str(s['database']) + ')' if s.get('database') else ''}: "
                     f"{s.get('seconds', 0):g} s{', ' + ', '.join(told) if told else ''}{'; ' + str(wrong)[:200] if wrong else ''}")
    left = [n for n, why in (stats.get("skipped") or {}).items() if str(why).startswith("not in learn.databases")]
    for name, why in (stats.get("skipped") or {}).items():
        if name not in left:
            lines.append(f"  ! {name}: not learned: {why}")
    if left:                                                     # a choice of the settings, not a fault
        lines.append(f"  not chosen in the settings (learn.databases), so not learned: {', '.join(left)}")
    if stats.get("note"):
        lines.append(f"  {stats['note']}")
    return "\n".join(lines)


def changes_by_type(run_id: int, source_id: int) -> dict[str, int]:
    """The changes this run recorded on one database, by type (new, gone, back, type, unit, cardinality)."""
    from sqlalchemy import func

    from supagent.models import Change, KObject

    rows = (db.session.query(Change.change, func.count(Change.id)).join(KObject, KObject.id == Change.object_id)
            .filter(Change.run_id == run_id, KObject.source_id == source_id).group_by(Change.change).all())
    return {str(c): int(n) for c, n in rows}


SCHEDULED_TRIES = 3          # a scheduled run stopped by a restart or an error is tried again, 3 times a day
# runs that read the databases or rewrite the knowledge (a backup, a restore): never two at a time
KINDS = ("learn", "backup", "restore")


def running_run() -> Run | None:
    """A run started less than twice learn.max_minutes ago and not finished, or asked to stop less
    than STOP_GRACE seconds ago (it ends at its next step). An older one never finished (its
    process was stopped: a restart, a deployment) and is marked interrupted; one asked to stop
    longer ago is marked stopped."""
    from supagent.knowledge.stopping import STOP_GRACE, asked_at

    now = dt.datetime.utcnow()
    limit = now - dt.timedelta(minutes=2 * int(settings.get("learn.max_minutes")) + 5)
    changed = False
    for r in db.session.query(Run).filter(Run.kind.in_(KINDS), Run.status == "running"):
        if last_alive(r) > limit:
            continue                                    # (0.11.0) it said it is alive lately (a long Context build)
        r.status, r.finished_at = "interrupted", now
        r.error = r.error or "the process stopped before the end of the run (a restart?)"
        changed = True
    stopping = None
    for r in db.session.query(Run).filter(Run.kind.in_(KINDS), Run.status == "stopping").order_by(Run.id.desc()):
        asked = asked_at(r)
        if asked is not None and (now - asked).total_seconds() < STOP_GRACE:
            stopping = stopping or r
            continue
        r.status, r.finished_at = "stopped", r.finished_at or now
        r.error = "stopped by an admin"
        changed = True
    if changed:
        db.session.commit()
    running = next((r for r in db.session.query(Run).filter(Run.kind.in_(KINDS), Run.status == "running")
                    .order_by(Run.id.desc()) if last_alive(r) > limit), None)
    return running or stopping


def last_alive(r: Any) -> dt.datetime:
    """(0.11.0) When a run last said it is alive: its last saved progress (stats "beat"), else its start."""
    beat = (r.stats or {}).get("beat") if isinstance(r.stats, dict) else None
    try:
        at = dt.datetime.fromisoformat(str(beat)) if beat else None
    except ValueError:
        at = None
    started = r.started_at or dt.datetime.utcnow()
    return max(started, at) if at is not None else started


def _start_run(reason: str, kind: str = "learn") -> int | None:
    """Create the run, unless another process (a worker, a web server, cron) started one
    meanwhile: the check and the insert hold a row lock, so only one of them starts it
    (PostgreSQL, MySQL; SQLite writes one at a time anyway). Called after running_run(), whose
    clean-up commits (a commit would end the lock)."""
    from sqlalchemy.exc import IntegrityError

    from supagent.models import Meta

    if db.session.get(Meta, START_LOCK) is None:
        try:
            db.session.add(Meta(key=START_LOCK, value=""))
            db.session.commit()
        except IntegrityError:                         # created by another process meanwhile
            db.session.rollback()
    db.session.query(Meta).filter(Meta.key == START_LOCK).with_for_update().one()
    limit = dt.datetime.utcnow() - dt.timedelta(minutes=2 * int(settings.get("learn.max_minutes")) + 5)
    busy = next((r.id for r in db.session.query(Run).filter(Run.kind.in_(KINDS),
                                                             Run.status.in_(("running", "stopping")))
                 if last_alive(r) > limit), None)          # (0.11.0) alive by its last progress, not its start
    if busy is not None:
        db.session.rollback()                          # the lock ends
        return None
    run = Run(kind=kind, reason=reason, status="running", stats={})
    db.session.add(run)
    db.session.commit()                                # the lock ends
    return run.id


def run_learning(reason: str = "manual", databases: list[str] | None = None, max_minutes: int | None = None) -> dict[str, Any]:
    """Learn now (light.learning.run_steps: what the chat uses, no LLM call); the run's summary, also kept in supagent_run."""
    from supagent.knowledge.stopping import LearningStopped, watching
    from supagent.light.learning import run_steps
    from supagent.security import acting_as

    busy = running_run()
    run_id = _start_run(reason) if busy is None else None
    if run_id is None:
        busy = busy or running_run()
        return {"run": busy.id if busy else None, "status": "skipped",
                "reason": f"run {busy.id} is still {busy.status}" if busy else "another run started at the same time"}
    stats: dict[str, Any] = {"databases": {}, "mode": "light"}
    steps = Steps(run_id, stats)
    t0, status, error = time.time(), "error", None
    log.info("supagent learn: run %s started (%s)", run_id, reason)
    try:
        with watching(run_id):
            username = learning_username()
            stats["user"] = username
            with acting_as(username):
                status = run_steps(run_id, username, databases, steps, stats,
                                   t0 + 60 * int(max_minutes or settings.get("learn.max_minutes")), reason)
        if stats.get("failed_steps"):
            error = "not finished: " + "; ".join(stats["failed_steps"]) + " (why: its step below)"
    except LearningStopped:
        db.session.rollback()
        status, error = "stopped", "stopped by an admin"
        steps.interrupted(error)
    except Exception as ex:  # pylint: disable=broad-except
        db.session.rollback()
        log.exception("supagent learn: run %s failed", run_id)
        error = "".join(traceback.format_exception_only(type(ex), ex))[-2000:]
        steps.interrupted(error)
    stats["seconds"] = round(time.time() - t0, 1)
    stats.pop("now", None)
    db.session.query(Run).filter(Run.id == run_id).update(
        {"status": status, "error": error, "stats": json.loads(json.dumps(stats, default=str)), "finished_at": dt.datetime.utcnow()},
        synchronize_session=False)
    db.session.commit()
    log.info("supagent learn: run %s: %s in %s s%s", run_id, status, stats["seconds"], f": {error}" if error else "")
    return {"run": run_id, "status": status, "error": error, **stats}


def due_today(now: dt.datetime | None = None) -> bool:
    """The daily run is due: enabled, the hour has come, no run finished today (a scheduled or
    a manual one) and none running; a scheduled run stopped by a restart or an error is tried
    again at the next tick, SCHEDULED_TRIES times a day at most."""
    if not settings.get("learn.enabled"):
        return False
    now = now or dt.datetime.now()
    days = [str(d).strip().lower()[:3] for d in settings.get("learn.days") or []]
    if days and now.strftime("%a").lower()[:3] not in days:
        return False
    if now.hour < int(settings.get("learn.hour")):
        return False
    if running_run() is not None:
        return False
    start_of_day_utc = dt.datetime.utcnow() - (now - now.replace(hour=0, minute=0, second=0, microsecond=0))
    today = db.session.query(Run).filter(Run.kind == "learn", Run.started_at >= start_of_day_utc).all()
    if any(r.status in ("done", "partial") for r in today):
        return False
    return sum(1 for r in today if r.reason == "schedule") < SCHEDULED_TRIES


