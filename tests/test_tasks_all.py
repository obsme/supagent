"""What the workers and beat run unattended: every task does its work in its own session, and a step that breaks never stops
the next ones; what the pages start goes to a worker, or to a thread of the web server when no worker takes it."""
from __future__ import annotations

import datetime as dt
import threading
import types

import pytest


@pytest.fixture()
def T(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import tasks

    monkeypatch.setattr(db.session, "remove", lambda: None)          # (a worker's own session; here the test's)
    return tasks


def _spy(monkeypatch, path, result=None, boom=None):
    calls = []

    def fn(*a, **k):
        calls.append((a, k))
        if boom:
            raise boom
        return result

    monkeypatch.setattr(path, fn)
    return calls


def test_each_task_calls_its_work_once(T, monkeypatch):
    from supagent import dashlist  # noqa: F401
    from supagent.knowledge import autocatalog, context, docs, experience, index, learner, memory, overview, triage  # noqa: F401

    K = "supagent.knowledge."
    learn = _spy(monkeypatch, K + "learner.run_learning", {"status": "done"})
    assert T.learn_task("test", ["A"]) == {"status": "done"} and learn == [((), {"reason": "test", "databases": ["A"]})]
    sort = _spy(monkeypatch, K + "learner.run_classification", {"status": "done"})
    assert T.classify_task("test", 3) == {"status": "done"} and sort[0][1] == {"reason": "test", "minutes": 3}
    page = _spy(monkeypatch, K + "context.build_then_classify", {"status": "done"})
    assert T.context_task("test") == {"status": "done"} and len(page) == 1
    mem = _spy(monkeypatch, K + "memory.learn_from_message")
    T.remember_task(7)
    assert mem == [((7,), {})]
    good, cat = _spy(monkeypatch, K + "experience.learn_from_helpful", 5), _spy(monkeypatch, K + "autocatalog.run")
    synced, few = _spy(monkeypatch, K + "index.sync", [1]), _spy(monkeypatch, K + "index.embed_few")
    T.helpful_task(8)
    T.catalog_task()
    assert good == [((8,), {})] and synced[0][0] == (("recipe:",),) and few[0][0] == ([1],) and len(cat) == 2
    d, tri, dash = _spy(monkeypatch, K + "overview.draft"), _spy(monkeypatch, K + "triage.run_sort"), _spy(monkeypatch, "supagent.dashlist.run_job")
    T.overview_task(), T.triage_task("test"), T.dash_task("grafana", "pages", ["u1"])
    assert len(d) == 1 and tri == [(("test",), {})] and dash == [(("grafana", "pages", ["u1"]), {})]
    taken = _spy(monkeypatch, "supagent.runner.run_answer", False)
    T.answer_task(9)
    T._take_over(10)
    assert taken == [((9,), {}), ((10,), {"taking_over": True})]


def test_an_answer_not_worth_learning_is_not_put_in_the_index(T, monkeypatch):
    _spy(monkeypatch, "supagent.knowledge.experience.learn_from_helpful", None)
    synced = _spy(monkeypatch, "supagent.knowledge.index.sync")
    T.learn_helpful(3)
    assert synced == []


def test_a_document_is_read_then_indexed_and_a_deleted_one_is_left(T, monkeypatch):
    from superset.extensions import db

    from supagent.models import Doc

    read, indexed = _spy(monkeypatch, "supagent.knowledge.docs.refresh"), _spy(monkeypatch, "supagent.knowledge.index.index_knowledge")
    T.doc_task(987654)
    assert not read and not indexed
    d = Doc(url="https://wiki.example/one", title="One")
    db.session.add(d)
    db.session.commit()
    T.doc_task(d.id)
    assert read[0][0][0].id == d.id and len(indexed) == 1
    db.session.delete(d)
    db.session.commit()


STEPS = {"purge": "supagent.workers.purge", "uses": "supagent.knowledge.ranking.purge", "backup": "supagent.knowledge.backup.due", "gate": "supagent.governed.gate.learn",
         "store": "supagent.knowledge.pgstore.maintain"}


@pytest.mark.parametrize("broken", [None, *STEPS, "all"])
def test_the_hourly_tick_goes_on_when_a_step_breaks(T, monkeypatch, broken):
    """The daily learning runs whatever happened to the clean-up, the backup, the gate or the store."""
    calls = {k: _spy(monkeypatch, p, False, RuntimeError("broken") if broken in (k, "all") else None) for k, p in STEPS.items()}
    prune = _spy(monkeypatch, "supagent.knowledge.backup.prune")
    learned = _spy(monkeypatch, "supagent.knowledge.learner.run_learning")
    _spy(monkeypatch, "supagent.knowledge.learner.due_today", True)
    built = _spy(monkeypatch, "supagent.knowledge.context.build_then_classify")
    _spy(monkeypatch, "supagent.knowledge.context.context_due", True)
    monkeypatch.setattr("supagent.light.learning.essential", lambda: True)
    T.learn_tick()
    assert learned == [((), {"reason": "schedule"})] and all(len(c) == 1 for c in calls.values()), {k: len(c) for k, c in calls.items()}
    assert len(prune) == (0 if broken in ("backup", "all") else 1) and built == []                    # (light: no Context at night)


def test_the_hourly_tick_of_the_full_agent(T, monkeypatch):
    for p in STEPS.values():
        _spy(monkeypatch, p, True)
    saved, learned = _spy(monkeypatch, "supagent.knowledge.backup.run_backup"), _spy(monkeypatch, "supagent.knowledge.learner.run_learning")
    _spy(monkeypatch, "supagent.knowledge.learner.due_today", False)
    due, index = _spy(monkeypatch, "supagent.knowledge.docs.refresh_due", []), _spy(monkeypatch, "supagent.knowledge.index.index_knowledge")
    built = _spy(monkeypatch, "supagent.knowledge.context.build_then_classify")
    _spy(monkeypatch, "supagent.knowledge.context.context_due", True)
    monkeypatch.setattr("supagent.light.learning.essential", lambda: False)
    T.learn_tick()
    assert saved == [((), {"reason": "schedule"})] and not learned and len(due) == len(index) == 1 and built == [((), {"reason": "schedule"})]


def test_the_reports_due_are_each_run_on_their_own(T, monkeypatch):
    sent = []
    monkeypatch.setattr(T.report_run, "apply_async", lambda args, **k: sent.append((args, k)))
    _spy(monkeypatch, "supagent.light.reports.tick", [3, 4])
    monkeypatch.setattr(T, "_queue", lambda: {"queue": "ai"})
    T.reports_tick()
    assert sent == [([3], {"queue": "ai"}), ([4], {"queue": "ai"})]
    _spy(monkeypatch, "supagent.light.reports.tick", boom=RuntimeError("no database"))
    T.reports_tick()                                                     # said in the log, the next tick tries again
    ran = _spy(monkeypatch, "supagent.light.reports.run")
    T.report_run(3)
    _spy(monkeypatch, "supagent.light.reports.run", boom=RuntimeError("no database"))
    T.report_run(3)
    assert ran == [((3,), {})]


def test_beat_keeps_what_the_configuration_defines(T, monkeypatch):
    conf = types.SimpleNamespace(beat_schedule={"theirs": {"task": "x"}})
    monkeypatch.setattr(T, "celery_app", types.SimpleNamespace(conf=conf))
    T.add_beat_schedule()
    assert set(conf.beat_schedule) == {"theirs", T.BEAT_KEY, T.REPORTS_KEY} and conf.beat_schedule[T.REPORTS_KEY]["task"] == "supagent.reports_tick"


def test_is_a_worker_alive(T, monkeypatch):
    from supagent import workers

    monkeypatch.setattr(workers, "live_workers", lambda: ["w1"])
    assert T.workers_alive() is True
    monkeypatch.setattr(workers, "live_workers", list)
    monkeypatch.setattr(workers, "can_broadcast", lambda: False)
    assert T.workers_alive() is False
    monkeypatch.setattr(workers, "can_broadcast", lambda: True)
    asked = []

    def app(answer):
        def ping(timeout):
            asked.append(timeout)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return types.SimpleNamespace(control=types.SimpleNamespace(ping=ping))

    for answer, said in (([{"w": "pong"}], True), ([], False), (OSError("refused"), False)):
        monkeypatch.setitem(T._PING, "at", 0.0)
        monkeypatch.setattr(T, "celery_app", app(answer))
        assert T.workers_alive() is said and T.workers_alive() is said          # (the second one: the answer of the last minute)
    assert len(asked) == 3


WAYS = [("dispatch_learning", ("test", ["A"]), "learn_task"), ("dispatch_classification", ("test", 2), "classify_task"), ("dispatch_context", ("test",), "context_task"),
        ("dispatch_memory", (4,), "remember_task"), ("dispatch_helpful", (4,), "helpful_task"), ("dispatch_catalog", (), "catalog_task"), ("dispatch_dash", ("osd", "list"), "dash_task"),
        ("dispatch_overview", (), "overview_task"), ("dispatch_triage", ("test",), "triage_task"), ("dispatch_doc", (987654,), "doc_task")]


@pytest.mark.parametrize("name,args,task", WAYS)
def test_what_a_page_starts_goes_to_a_worker_or_runs_here(T, monkeypatch, name, args, task):
    from supagent import settings

    work = [_spy(monkeypatch, p) for p in ("supagent.knowledge.learner.run_learning", "supagent.knowledge.learner.run_classification", "supagent.knowledge.context.build_then_classify",
                                           "supagent.knowledge.memory.learn_from_message", "supagent.knowledge.experience.learn_from_helpful", "supagent.knowledge.autocatalog.run",
                                           "supagent.dashlist.run_job", "supagent.knowledge.overview.draft", "supagent.knowledge.triage.run_sort")]
    here = []
    monkeypatch.setattr(T, "_in_thread", lambda fn, *a, **k: here.append(fn(*a)))
    sent = []
    settings.set_value("agent.executor", "celery")
    try:
        monkeypatch.setattr(getattr(T, task), "apply_async", lambda args, **k: sent.append(args))
        assert getattr(T, name)(*args) == "celery" and len(sent) == 1 and not here
        monkeypatch.setattr(getattr(T, task), "apply_async", lambda args, **k: (_ for _ in ()).throw(OSError("the broker refused")))
        assert getattr(T, name)(*args) == "thread" and len(here) == 1                 # the broker is down: done here, not lost
        assert sum(map(len, work)) == (0 if name == "dispatch_doc" else 1)
        settings.set_value("agent.executor", "thread")
        assert getattr(T, name)(*args) == "thread" and len(here) == 2
    finally:
        settings.set_value("agent.executor", None)


def test_a_backup_and_a_restore_are_made_by_this_server(T, monkeypatch):
    monkeypatch.setattr(T, "_in_thread", lambda fn, *a, **k: fn(*a))
    saved, back = _spy(monkeypatch, "supagent.knowledge.backup.run_backup"), _spy(monkeypatch, "supagent.knowledge.backup.run_restore")
    assert T.dispatch_backup("admin") == T.dispatch_restore("b.zip", ["catalog"], "admin") == "thread"
    assert saved == [((), {"reason": "manual", "by": "admin"})] and back == [(("b.zip", ["catalog"]), {"by": "admin"})]


def test_a_question_goes_to_a_worker_and_is_answered_here_when_the_broker_refuses(T, monkeypatch):
    from superset.extensions import db, security_manager

    from supagent import settings
    from supagent.models import Conversation, Message

    u = security_manager.find_user(username="admin")
    c = Conversation(user_id=u.id, title="t")
    db.session.add(c)
    db.session.commit()
    m = Message(conversation_id=c.id, role="assistant", content="", status="pending")
    db.session.add(m)
    db.session.commit()
    here = []
    monkeypatch.setattr(T, "_in_thread", lambda fn, *a, delay=0.0, **k: here.append((fn.__name__, a, delay)))
    monkeypatch.setattr(T, "workers_alive", lambda: True)
    monkeypatch.setattr(T.answer_task, "apply_async", lambda args, **k: types.SimpleNamespace(id="task-1"))
    settings.set_value("agent.executor", "auto")
    try:
        assert T.dispatch_answer(m.id) == "celery" and db.session.get(Message, m.id).task_id == "task-1"
        assert here == [("_take_over", (m.id,), T.TAKEOVER_S)]                       # no worker started it in time: this server does
        monkeypatch.setattr(T.answer_task, "apply_async", lambda args, **k: (_ for _ in ()).throw(OSError("down")))
        assert T.dispatch_answer(m.id) == "thread" and here[-1] == ("run_answer", (m.id,), 0.0) and T._PING["ok"] is False
    finally:
        settings.set_value("agent.executor", None)
        T._PING.update(at=0.0, ok=False)
        db.session.delete(c)
        db.session.commit()


def test_work_in_a_thread_has_the_application_and_waits_its_turn(ctx):
    from flask import current_app

    from supagent import tasks
    from supagent.llm import background  # noqa: F401

    done, seen = threading.Event(), []

    def work(x):
        seen.append((x, current_app.name, threading.current_thread().name, dt.datetime.now()))
        done.set()

    for k in ({}, {"background": True}, {"delay": 0.05}):
        done.clear()
        tasks._in_thread(work, 1, **k)
        assert done.wait(5)
    assert len(seen) == 3 and all(s[2] == "supagent-work" for s in seen)
