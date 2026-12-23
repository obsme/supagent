"""The servers and the workers as the pages show them, when the system or the database does not answer: nothing is lost, nothing stops."""
from __future__ import annotations

import builtins
import datetime as dt
import json
import threading
import time
import types

import pytest


class Over(BaseException):
    """Ends a loop that never ends."""


@pytest.fixture(autouse=True)
def heard(app, caplog):
    """What the workers write in the log (Superset's own configuration cuts the loggers it does not know)."""
    import logging

    log = logging.getLogger("supagent.workers")
    before = log.disabled, log.level
    log.disabled = False
    log.setLevel("INFO")
    log.addHandler(caplog.handler)
    yield
    log.removeHandler(caplog.handler)
    log.disabled, log.level = before


@pytest.fixture()
def meta(ctx):
    """supagent_meta, its rows of this file taken away at the end."""
    from superset.extensions import db

    from supagent.models import Meta

    db.session.query(Meta).filter(Meta.key.like("host:%") | Meta.key.like("worker:%")).delete(synchronize_session=False)
    db.session.commit()
    yield lambda key: json.loads(db.session.query(Meta.value).filter(Meta.key == key).scalar() or "null")
    db.session.rollback()
    db.session.query(Meta).filter(Meta.key.like("host:%") | Meta.key.like("worker:%")).delete(synchronize_session=False)
    db.session.commit()


def put(key, value):
    from superset.extensions import db

    from supagent.models import Meta

    db.session.merge(Meta(key=key, value=value))
    db.session.commit()


def test_a_host_whose_files_cannot_be_read(monkeypatch):
    from supagent import hoststats as H

    real = builtins.open
    monkeypatch.setattr(builtins, "open", lambda path, *a, **k: (_ for _ in ()).throw(OSError("denied")) if str(path).startswith("/proc") else real(path, *a, **k))
    monkeypatch.setattr(H.os, "getloadavg", lambda: (_ for _ in ()).throw(OSError()))
    assert H._cpu_times() is None and H._meminfo() == {} and H._mounts() == [("-", "/", "-")] and H._superset_processes() == {"count": 0, "rss": 0}
    now, cpu = H.sample((10.0, 5.0))
    assert cpu is None and now["cpu_pct"] is None and now["load"] == [] and now["mem_pct"] is None and now["mem_used"] == 0


def test_the_disks_that_hold_superset(monkeypatch):
    from supagent import hoststats as H

    stat = lambda blocks, free: types.SimpleNamespace(f_blocks=blocks, f_frsize=1024, f_bfree=free, f_bavail=free)  # noqa: E731
    monkeypatch.setattr(H, "_mounts", lambda: [("a", "/", "ext4"), ("b", "/data", "xfs"), ("c", "/gone", "nfs"), ("d", "/proc", "proc")])
    monkeypatch.setattr(H, "superset_places", lambda: [("its home", "/data/home"), ("its installation", "/data/venv"), ("a share", "/gone/x"), ("nothing", "/proc/x")])
    monkeypatch.setattr(H.os, "statvfs", lambda m: {"/data": stat(100, 25), "/proc": stat(0, 0)}.get(m) or (_ for _ in ()).throw(OSError("stale")))
    assert H._disks() == [{"mount": "/data", "total": 102400, "used": 76800, "free": 25600, "pct": 75.0, "holds": ["its home", "its installation"], "path": "/data/home"}]


def test_the_sampler_keeps_a_day_and_never_stops(meta, app, monkeypatch):
    from supagent import hoststats as H, workers

    turns, at = [], [dt.datetime(2026, 12, 23, 10, 0)]

    def sample(prev):
        if len(turns) == 3:
            raise OSError("one sample fails")
        return {"at": at[0].isoformat(), "cpu_pct": 12.5, "mem_pct": 40.0, "load": [0.5], "disks": [{"pct": 71.0}]}, prev

    def sleep(seconds):
        turns.append(seconds)
        at[0] += dt.timedelta(seconds=200)
        if len(turns) == 6:
            raise Over()

    monkeypatch.setattr(H, "sample", sample)
    monkeypatch.setattr(H.time, "sleep", sleep)
    monkeypatch.setattr(H.socket, "gethostname", lambda: "srv-test")
    put("host:srv-test:web", json.dumps({"history": [{"at": "2026-12-23T09:00:00", "cpu": 1.0}]}))
    with pytest.raises(Over):
        H._loop(app, "web")
    row = meta("host:srv-test:web")
    assert [h["cpu"] for h in row["history"]] == [1.0, 12.5, 12.5] and row["history"][-1]["disk"] == 71.0        # the earlier process's day kept, a point every 5 minutes
    assert row["last"]["cpu_pct"] == 12.5 and turns[0] == 5.0 and turns[1] == H.SAMPLE_S
    turns.clear()
    monkeypatch.setattr(workers, "_engine", lambda: (_ for _ in ()).throw(RuntimeError("the database is away")))
    with pytest.raises(Over):
        H._loop(app, "web")
    started = []
    monkeypatch.setattr(H, "_STARTED", {})
    monkeypatch.setattr(H.threading, "Thread", lambda **kw: started.append(kw["name"]) or types.SimpleNamespace(start=lambda: None))
    H.start(app, "web")
    H.start(app, "web")
    H.start(app, None)
    assert started == ["supagent-host-web"]                                                     # once per process; a command: none


def test_the_hosts_shown_and_the_ones_long_gone(meta):
    from supagent import hoststats as H

    now = dt.datetime.utcnow()
    at = lambda days: (now - dt.timedelta(days=days)).isoformat(timespec="seconds")  # noqa: E731
    put("host:a:web", json.dumps({"host": "a", "role": "web", "last": {"at": at(0), "cpu_pct": 3}, "history": [1]}))
    put("host:a:worker", json.dumps({"host": "a", "role": "worker", "last": {"at": at(1), "cpu_pct": 9}}))
    put("host:old:web", json.dumps({"host": "old", "role": "web", "last": {"at": at(9)}}))
    put("host:bad:web", "{not json")
    put("host:empty:web", "{}")
    shown = {h["host"]: h for h in H.hosts()}
    assert set(shown) == {"a", "old"} and shown["a"]["last"]["cpu_pct"] == 3 and shown["a"]["roles"]["web"]["alive"] and not shown["a"]["roles"]["worker"]["alive"]
    assert H.purge_gone() == 3 and [h["host"] for h in H.hosts()] == ["a"]


def test_a_heartbeat_through_a_database_that_comes_and_goes(meta, app, monkeypatch, caplog):
    from supagent import workers as W

    monkeypatch.setitem(W._APP, "app", app)
    engine = W._engine()
    W._write(engine, "worker:n1", '{"a": 1}')
    W._write(engine, "worker:n1", '{"a": 2}')
    assert meta("worker:n1") == {"a": 2}
    # written by another process between its update and its insert (a restart of the same node)
    t = W._meta()
    monkeypatch.setattr(W, "_meta", lambda: types.SimpleNamespace(update=lambda: next(steps), insert=t.insert, c=t.c))
    steps = iter([types.SimpleNamespace(where=lambda *_a: types.SimpleNamespace(values=lambda **_k: t.update().where(t.c.key == "nobody").values(value="x"))), t.update()])
    W._write(engine, "worker:n1", '{"a": 3}')
    monkeypatch.setattr(W, "_meta", lambda: t)
    assert meta("worker:n1") == {"a": 3}
    said, stop = [], threading.Event()

    def wait(_seconds):
        said.append(1)
        return len(said) == 11

    monkeypatch.setattr(stop, "wait", wait)
    monkeypatch.setattr(W, "_write", lambda *a: (_ for _ in ()).throw(RuntimeError("away")))
    monkeypatch.setattr(W, "_delete", lambda *a: (_ for _ in ()).throw(RuntimeError("away")))
    monkeypatch.setattr(W, "_tick_reports", lambda e: None)
    W._loop(engine, "worker:n1", {"node": "n1"}, stop)
    assert len({r.created for r in caplog.records if "heartbeat not written" in r.getMessage()}) == 2        # the first and the tenth: not one a turn


def test_the_reports_are_looked_at_without_beat(meta, app, monkeypatch, caplog):
    from superset.extensions import celery_app

    from supagent import settings, workers as W
    from supagent.light.reports import TICK

    monkeypatch.setitem(W._APP, "app", app)
    monkeypatch.setattr(W.time, "time", lambda: 1_800_000_100.0)
    sent = []
    monkeypatch.setattr(celery_app, "send_task", lambda name, **kw: sent.append((name, kw)))
    engine = W._engine()
    try:
        W._tick_reports(engine)
        W._tick_reports(engine)
        assert sent == [("supagent.reports_tick", {})] and meta(TICK) == 1_800_000_100.0             # once per mark of five minutes
        W._delete(engine, TICK)
        settings.set_value("agent.celery_queue", "answers")
        W._tick_reports(engine)
        assert sent[-1] == ("supagent.reports_tick", {"queue": "answers"})
        W._delete(engine, TICK)
        monkeypatch.setattr(celery_app, "send_task", lambda name, **kw: 1 / 0)
        W._tick_reports(engine)
        assert "the reports were not looked at" in caplog.text
    finally:
        settings.set_value("agent.celery_queue", None)
        W._delete(engine, TICK)


def test_the_queues_of_a_worker_and_a_broker_away(app, monkeypatch):
    from superset.extensions import celery_app

    from supagent import workers as W

    q = lambda n: types.SimpleNamespace(name=n)  # noqa: E731
    assert W._queues_of(types.SimpleNamespace(task_consumer=types.SimpleNamespace(queues=[q("b"), q("a"), q("a")]))) == ["a", "b"]
    assert W._queues_of(types.SimpleNamespace(app=types.SimpleNamespace(amqp=types.SimpleNamespace(queues=types.SimpleNamespace(consume_from={"x": 1}))))) == ["x"]
    assert W._queues_of(types.SimpleNamespace()) == []
    monkeypatch.setattr(W, "_BROADCAST", {})
    monkeypatch.setattr(celery_app, "connection_for_write", lambda: 1 / 0)
    assert W.can_broadcast() is False
    monkeypatch.setattr(W, "_APP", {})
    assert W._on_worker_ready() is None                                                       # a worker of another application


def test_the_hourly_cleaning_with_rows_nobody_can_read(meta, monkeypatch, caplog, tmp_path):
    from superset.extensions import celery_app

    from supagent import workers as W

    put("worker:bad", "{not json")
    put("worker:list", "[1]")
    put("worker:live", json.dumps({"node": "live", "at": time.time()}))
    assert [r["node"] for r in W._rows()] == ["live"]
    assert W._purge_heartbeats() == 2 and [r["node"] for r in W._rows()] == ["live"]
    monkeypatch.setattr(celery_app.conf, "broker_url", f"sqla+sqlite:///{tmp_path}/no-worker-yet.db", raising=False)
    assert W._purge_queue(7) == 0
    assert "queue clean-up skipped" in caplog.text
    monkeypatch.setattr(W, "_purge_heartbeats", lambda: 1 / 0)
    assert W.purge()["worker_heartbeats"] == 0
