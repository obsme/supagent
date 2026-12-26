"""Answering a question stored in supagent_message: the agent runs as the user who owns the
conversation, its steps are saved as they happen (the chat page shows them), then the answer."""

from __future__ import annotations

import contextlib
import datetime as dt
import logging
import threading
import time
from typing import Any, Iterator

import sqlalchemy as sa
from superset import db

from supagent import settings
from supagent.common import Cancelled
from supagent.llm import llm_task
from supagent.models import Conversation, File, Message
from supagent.pagekeep import fit_results

log = logging.getLogger(__name__)


LIVE = ("pending", "running")


def json_safe(value: Any) -> Any:
    """A value PostgreSQL's JSON accepts: NaN and infinities (a sum over no row, a share of nothing) as null.
    SQLite stores them; PostgreSQL refuses the whole row, and the answer was lost."""
    import math

    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else value
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def _save(message_id: int, live: tuple[str, ...] = LIVE, **values: Any) -> bool:
    """Write the progress or the end of an answer, only while it is being answered: False (and
    nothing written) once it was stopped. A stopped answer is never written over, even by a
    step that was already running when Stop was pressed."""
    for key in ("steps", "results", "files"):              # JSON columns: no NaN (PostgreSQL refuses it)
        if key in values:
            values[key] = json_safe(values[key])
    values["updated_at"] = dt.datetime.utcnow()          # progress: the answer is alive
    n = (db.session.query(Message).filter(Message.id == message_id, Message.status.in_(live))
         .update(values, synchronize_session=False))
    db.session.commit()
    return bool(n)


# --------------------------------------------------------------------------------------------- #
# (0.19.0) an answer whose process died (a worker killed for its memory, a server restarted) is begun again by itself
# --------------------------------------------------------------------------------------------- #
SIGN_S = 10.0               # an answer being written says so this often, whatever it waits for (the LLM, a slow source)
SILENT_S = 40.0             # no sign for this long, while the page looks at it: its process is gone
AGAIN_S = 180.0             # an answer asked less than this ago is begun again; later (or its question kills every process), it is said lost
UNSEEN_S, UNSEEN_AGAIN_S = 180.0, 720.0      # the same for the answers nobody looks at (a daily report), seen by the tick of every five minutes
LOST = "This answer was lost (the process that wrote it was stopped). Ask again."
LOST_TWICE = "This answer was lost: the process that wrote it stopped twice. Ask for a shorter period or for fewer things, and tell the administrator: a worker may be short of memory."


@contextlib.contextmanager
def alive(message_id: int) -> Iterator[None]:
    """While the answer runs, a thread writes that it does, with a connection of its own: the answer itself may wait a minute for the LLM."""
    from flask import current_app
    from sqlalchemy.pool import NullPool

    config, stop, t = current_app.config, threading.Event(), Message.__table__

    def sign() -> None:
        engine = sa.create_engine(config["SQLALCHEMY_DATABASE_URI"], poolclass=NullPool, connect_args=(config.get("SQLALCHEMY_ENGINE_OPTIONS") or {}).get("connect_args") or {})
        while not stop.wait(SIGN_S):
            try:
                with engine.begin() as conn:
                    conn.execute(t.update().where(t.c.id == message_id, t.c.status == "running").values(updated_at=dt.datetime.utcnow()))
            except Exception as ex:  # pylint: disable=broad-except   (the database away: the next time)
                log.info("supagent: answer %s: no sign written (%s)", message_id, str(ex)[:200])
        engine.dispose()

    thread = threading.Thread(target=sign, name=f"supagent-alive-{message_id}", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()


def begin_again(m: Message, within: float) -> bool:
    """The answer of a process that died is given to another one, whatever the number of pages and servers that see it. False: it was asked too long ago,
    or it was begun again already: a question that kills its process (its memory) must not kill the next ones too. `finished_at`, empty until the
    end of an answer, keeps when its first process was lost."""
    from supagent.models import Report
    from supagent.tasks import dispatch_answer

    now = dt.datetime.utcnow()
    if m.finished_at is not None or (now - (m.created_at or now)).total_seconds() > within:
        return False
    report = db.session.query(Report.id).filter(Report.conversation_id == m.conversation_id, Report.last_status == "running").first()
    steps = [{"tool": "report", "status": "pending", "args": {"report": report[0]}}] if report else []
    n = (db.session.query(Message).filter(Message.id == m.id, Message.status == "running", Message.updated_at == m.updated_at)
         .update({"status": "pending", "content": "", "steps": steps, "updated_at": now, "finished_at": now}, synchronize_session=False))
    db.session.commit()
    if n:
        log.warning("supagent: the process that wrote answer %s is gone: begun again", m.id)
        dispatch_answer(m.id)
    return True


def lost(m: Message) -> str:
    """What is said of an answer that is not begun again."""
    return LOST_TWICE if m.finished_at is not None and m.status == "running" else LOST


def recover() -> int:
    """The answers that nobody looks at and whose process died: begun again, or said lost. Every five minutes, with the daily reports."""
    from supagent.light import reports

    now, n = dt.datetime.utcnow(), 0
    for m in db.session.query(Message).filter(Message.status == "running", Message.updated_at < now - dt.timedelta(seconds=UNSEEN_S)).limit(50).all():
        n += 1
        if begin_again(m, UNSEEN_AGAIN_S):
            continue
        if _save(m.id, live=("running",), status="error", content=lost(m), finished_at=now):
            reports.lost(m.conversation_id)
    return n


def _steps_for_page(trace: list[dict]) -> list[dict]:
    return [{"tool": t["tool"], "status": t.get("status"), "seconds": t.get("seconds"), "args": t.get("args"),
             "result": (t.get("result") or "")[:1500]} for t in trace]


RESULT_ROWS = 5000        # rows of one query result kept for the page (table, chart, CSV / Excel)
RESULTS_KEPT = 6


def _results_of(trace: list[dict]) -> list[dict]:
    """(0.13.0) The figures read, a row per series, for the page's tables."""
    out = [{"tool": t["tool"], "title": t["table"].get("title"), "columns": t["table"]["columns"], "rows": t["table"]["rows"][:RESULT_ROWS],
            "row_count": len(t["table"]["rows"]), "truncated": len(t["table"]["rows"]) > RESULT_ROWS,
            "sql": "\n\n".join(t.get("queries") or [])[:8000] or None} for t in trace if isinstance(t.get("table"), dict)]
    return fit_results([r for r in out if r["row_count"]][-RESULTS_KEPT:] or out[-RESULTS_KEPT:])[0]          # bounded for the page (0.10.11.1)


def _record_usage(message_id: int, user_id: int | None, seconds: float, llm: dict[str, Any],
                  trace: list[dict]) -> None:
    """What the answer took (superset supagent stats); never breaks an answer."""
    from supagent.models import Usage

    try:
        db.session.merge(Usage(
            message_id=message_id, user_id=user_id, seconds=round(seconds, 1), llm_calls=int(llm.get("calls") or 0),
            llm_seconds=round(float(llm.get("seconds") or 0), 1), prompt_tokens=int(llm.get("prompt_tokens") or 0),
            completion_tokens=int(llm.get("completion_tokens") or 0), cached_tokens=int(llm.get("cached_tokens") or 0),
            tool_calls=len(trace), tool_seconds=round(sum(float(t.get("seconds") or 0) for t in trace), 1),
            failed_calls=sum(1 for t in trace if t.get("status") == "error"), nudges=int(llm.get("nudges") or 0)))
        db.session.commit()
    except Exception:  # pylint: disable=broad-except   (table not created yet: superset supagent init)
        db.session.rollback()
        log.info("supagent: usage of answer %s not recorded", message_id)


def run_answer(message_id: int, taking_over: bool = False) -> bool:
    """Compute the answer of an assistant message (status pending -> running -> done / error).
    The process that moves it from pending to running answers it, whatever the number of workers
    and web servers: False (nothing done) when another one took it first, or it was stopped."""
    from superset.extensions import security_manager

    from supagent.security import acting_as

    if not _save(message_id, live=("pending",), status="running"):
        return False                                     # taken by another process, or stopped
    if taking_over:
        log.info("supagent: no worker started answer %s in time: answered in the web server", message_id)
    msg = db.session.get(Message, message_id)
    if msg is None:
        return False
    conv = db.session.get(Conversation, msg.conversation_id)
    user = security_manager.get_user_by_id(conv.user_id) if conv else None
    user_id = conv.user_id if conv else None
    if user is None:
        _save(message_id, status="error", content="the user of this conversation no longer exists",
              finished_at=dt.datetime.utcnow())
        return True
    username = user.username
    earlier = (db.session.query(Message).filter(Message.conversation_id == conv.id, Message.id < message_id)
               .order_by(Message.id).all())
    asked = next((m for m in reversed(earlier) if m.role == "user"), None)
    question = asked.content if asked is not None else ""
    history: list[dict] = []

    def on_step(trace: list[dict]) -> None:
        early = {"content": agent.partial} if getattr(agent, "partial", "") else {}    # (0.13.0) the figures, before the
        if not _save(message_id, steps=_steps_for_page(trace), **early):         # LLM's words
            raise Cancelled("stopped by the user")

    def should_stop() -> bool:
        # a column query reads the row as committed now (no cached object, nothing expired);
        # the commit ends the read's transaction, so that no connection of Superset's pool is
        # held during the LLM call or the tool that follows (many answers at once)
        status = db.session.query(Message.status).filter(Message.id == message_id).scalar()
        db.session.commit()
        return status != "running"

    from supagent.light import reports
    from supagent.light.agent import LightAgent

    agent = None
    report_id = reports.of_message(msg)                      # (0.13.0) the answer of a daily report
    trace: list[dict] = []
    started = time.time()
    db.session.close()           # (0.11.0) the rows read above stay readable; no transaction of this session left open
    #                              while the answer runs in its own context (Flask-SQLAlchemy 3: a session per context)
    try:
        with alive(message_id), acting_as(username):
            agent = LightAgent(username, on_step=on_step, rich_results=True, should_stop=should_stop)
            try:
                with llm_task("answer", user_id=user_id, message_id=message_id):
                    previous = [m for m in earlier if asked is None or m.id < asked.id]
                    agent.before(previous)
                    history = [{"role": m.role, "content": str(m.content or "")[:2000]} for m in previous
                               if m.status == "done" and m.content][-40:]          # (what is given to the LLM is chosen by light.talk)
                    if report_id:
                        answer, trace = reports.answer(agent, report_id, previous)
                    else:
                        answer, trace = agent.ask(question, history)
            finally:
                agent.close()
            if should_stop():
                raise Cancelled("stopped by the user")
            if _save(message_id, content=answer, status="done", steps=_steps_for_page(trace), files=[],
                     results=_results_of(trace), finished_at=dt.datetime.utcnow()):
                usage = getattr(agent, "usage", None) or {}
                _record_usage(message_id, user_id, time.time() - started, usage, trace)
                log.info("supagent: answer %s: %.1f s, %d LLM call(s)", message_id, time.time() - started, getattr(agent, "calls", 0))
    except Cancelled:
        db.session.rollback()
        _save(message_id, live=LIVE + ("cancelling",), status="cancelled", content="(stopped)",
              finished_at=dt.datetime.utcnow())
    except Exception as ex:  # pylint: disable=broad-except
        db.session.rollback()
        log.exception("supagent: answer %s failed", message_id)
        from supagent.light import say

        _save(message_id, status="error", content=say.crashed(ex, bool(getattr(agent, "french", False)), message_id),
              finished_at=dt.datetime.utcnow())
    finally:
        if report_id:
            try:
                reports.after(report_id, message_id)
            except Exception:  # pylint: disable=broad-except
                db.session.rollback()
                log.warning("supagent: the end of report %s", report_id, exc_info=True)
        db.session.remove()
    return True


def purge_old_chats() -> int:
    """Chats nobody used for chats.keep_days days (0: never) go, 100 at a time, with their messages,
    files and usage; what the team was taught from them stays."""
    from sqlalchemy import func

    from supagent.models import Usage

    days = int(settings.get("chats.keep_days") or 0)
    if days <= 0:
        return 0
    limit = dt.datetime.utcnow() - dt.timedelta(days=days)
    last = (db.session.query(Message.conversation_id, func.max(Message.created_at).label("at"))
            .group_by(Message.conversation_id).subquery())
    old = [cid for (cid,) in db.session.query(Conversation.id).outerjoin(last, last.c.conversation_id == Conversation.id)
           .filter(func.coalesce(last.c.at, Conversation.created_at) < limit)]
    for i in range(0, len(old), 100):
        ids = old[i:i + 100]
        mids = [m for (m,) in db.session.query(Message.id).filter(Message.conversation_id.in_(ids))]
        for j in range(0, len(mids), 500):
            part = mids[j:j + 500]
            db.session.query(File).filter(File.message_id.in_(part)).delete(synchronize_session=False)
            db.session.query(Usage).filter(Usage.message_id.in_(part)).delete(synchronize_session=False)
        db.session.query(Message).filter(Message.conversation_id.in_(ids)).delete(synchronize_session=False)
        db.session.query(Conversation).filter(Conversation.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()
    return len(old)


def purge_old_files() -> int:
    limit = dt.datetime.utcnow() - dt.timedelta(days=int(settings.get("tools.keep_days")))
    n = db.session.query(File).filter(File.created_at < limit).delete(synchronize_session=False)
    db.session.commit()
    return n
