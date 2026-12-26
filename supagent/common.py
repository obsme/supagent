"""What every part of supagent needs: its own now, and the error that ends a stopped answer."""

from __future__ import annotations

import datetime as dt
import functools
from typing import Any, Callable


class Cancelled(Exception):
    """The person stopped the answer."""


def now() -> dt.datetime:
    """The clock, or the fixed time an admin gave (agent.now: a copy of data that ends in the past)."""
    from supagent import settings

    fixed = (settings.get("agent.now") or "").strip()
    return dt.datetime.fromisoformat(fixed) if fixed else dt.datetime.now()


def let_go() -> None:
    """(0.19.0) Called right before every wait: a source, the LLM, Grafana, another thread. The connection to Superset's own database goes back to the pool
    (15 for a whole process) for that time: ten people whose Prometheus hangs take none from the others. What was read stays readable. A session that has
    something to write keeps its connection, and so does a learning, that writes while it reads."""
    from flask import has_app_context

    from supagent.knowledge.stopping import watched

    if not has_app_context() or watched() is not None:
        return
    from superset.extensions import db

    s = db.session()
    if not s.in_transaction() or s.in_nested_transaction() or s.new or s.dirty or s.deleted:
        return
    kept, s.expire_on_commit = s.expire_on_commit, False
    try:
        s.commit()
    finally:
        s.expire_on_commit = kept


def lets_go(server: Any, *names: str) -> None:
    """These methods of a client, that wait on its server, call let_go first."""
    def before(ask: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(ask)
        def go(*a: Any, **k: Any) -> Any:
            let_go()
            return ask(*a, **k)
        return go
    for name in names:
        if callable(ask := getattr(server, name, None)):
            setattr(server, name, before(ask))
