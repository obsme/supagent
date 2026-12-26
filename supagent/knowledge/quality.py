"""Where the time of the answers goes (`superset supagent stats`): the LLM, the tools, the prompt sizes and the share the LLM server's
prompt cache saved."""

from __future__ import annotations

import datetime as dt
from typing import Any

from superset import db


def _question_of(m: Any) -> str:
    from supagent.models import Message

    q = (db.session.query(Message.content).filter(Message.conversation_id == m.conversation_id, Message.id < m.id,
                                                  Message.role == "user").order_by(Message.id.desc()).first())
    return (q[0] if q else "") or ""


def _pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    v = sorted(values)
    return round(v[min(len(v) - 1, int(p * (len(v) - 1) + 0.5))], 1)


def usage_stats(days: int = 7) -> dict[str, Any]:
    """Where the time of the answers of the last `days` went."""
    from supagent.models import Message, Usage

    since = dt.datetime.utcnow() - dt.timedelta(days=days)
    rows = db.session.query(Usage).filter(Usage.created_at >= since).all()
    if not rows:
        return {"answers": 0}
    total = sum(u.seconds or 0 for u in rows) or 1.0
    calls = sum(u.llm_calls or 0 for u in rows) or 1
    prompt = sum(u.prompt_tokens or 0 for u in rows)
    slow = sorted(rows, key=lambda u: -(u.seconds or 0))[:5]
    out = {"answers": len(rows), "seconds_median": _pct([u.seconds or 0 for u in rows], 0.5),
           "seconds_p90": _pct([u.seconds or 0 for u in rows], 0.9),
           "llm_share": round(sum(u.llm_seconds or 0 for u in rows) / total, 3),
           "tool_share": round(sum(u.tool_seconds or 0 for u in rows) / total, 3),
           "llm_calls_per_answer": round(calls / len(rows), 2),
           "tool_calls_per_answer": round(sum(u.tool_calls or 0 for u in rows) / len(rows), 2),
           "failed_calls_per_answer": round(sum(u.failed_calls or 0 for u in rows) / len(rows), 2),
           "sent_back_per_answer": round(sum(u.nudges or 0 for u in rows) / len(rows), 2),
           "llm_seconds_per_call": round(sum(u.llm_seconds or 0 for u in rows) / calls, 1),
           "prompt_tokens_per_call": round(prompt / calls),
           "completion_tokens_per_call": round(sum(u.completion_tokens or 0 for u in rows) / calls),
           "prompt_cache_share": round(sum(u.cached_tokens or 0 for u in rows) / prompt, 3) if prompt else 0.0,
           "slowest": []}
    for u in slow:
        m = db.session.get(Message, u.message_id)
        q = _question_of(m) if m is not None else ""
        out["slowest"].append(f"#{u.message_id} {u.seconds:.0f} s (LLM {u.llm_seconds:.0f} s in {u.llm_calls} calls, "
                              f"tools {u.tool_seconds:.0f} s in {u.tool_calls}): {q[:100]}")
    return out
