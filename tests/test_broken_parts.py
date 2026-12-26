"""One broken part never costs an answer: a whole question of the full agent on the learned platform (its real prompt, tools and
end of answer), each of its helpers failing in turn. The LLM is played: it runs a query, then writes what it found."""
from __future__ import annotations

import json
import logging

import pytest

from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch  # noqa: F401
from test_platform_learned import platform  # noqa: F401

QUESTION = "How many errors did checkout write today, and why?"
SQL = "SELECT app, COUNT(*) AS n FROM \"{index}\" GROUP BY app ORDER BY n DESC LIMIT 5"


class PlayedLLM:
    """An LLM that reads the logs once, then says what the rows say."""
    model, base, profile = "played", "http://llm.example/v1", {}
    index, dbid, fail, seen = "", 0, False, []

    def __init__(self, *a, **k):
        self.last_usage = {"calls": 1, "seconds": 0.1, "prompt_tokens": 10, "completion_tokens": 5}
        self.last_finish = "stop"

    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None, **kw):
        PlayedLLM.seen.append(messages)
        if self.fail:
            from supagent.llm import LLMError

            raise LLMError("LLM not reachable")
        ran = [m for m in messages if m.get("role") == "tool"]
        if tools and any(t["function"]["name"] == "execute_sql" for t in tools) and len(ran) < 1 + sum(m.get("role") == "user" and "(" == str(m["content"])[:1] for m in messages[-1:]):
            args = {"request": {"database_id": self.dbid, "sql": SQL.format(index=self.index)}}
            return {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{len(messages)}", "type": "function", "function": {"name": "execute_sql", "arguments": json.dumps(args)}}]}
        rows = []
        for m in ran:
            try:
                rows += json.loads(m["content"].split("\n(")[0]).get("rows") or []
            except (ValueError, AttributeError):
                pass
        said = "; ".join(f"{r['app']}: {r['n']}" for r in rows if isinstance(r, dict) and "app" in r)
        return {"role": "assistant", "content": f"Errors per application: {said or 'nothing was read'}."}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


@pytest.fixture(scope="module")
def home(full):  # noqa: F811
    from superset.extensions import db
    from superset.models.core import Database

    from supagent.knowledge.learner import run_learning
    from supagent.models import KObject

    run_learning("test", None)
    PlayedLLM.index = db.session.query(KObject.parent).filter_by(kind="field", name="app").order_by(KObject.parent).first()[0]
    PlayedLLM.dbid = db.session.query(Database.id).filter_by(database_name="played-logs").scalar()
    _set(agent__databases=['played-metrics', 'played-logs'])
    logging.getLogger("supagent").setLevel(logging.CRITICAL)
    yield PlayedLLM
    logging.getLogger("supagent").setLevel(logging.NOTSET)
    _set(agent__databases=None)


def test_a_syntax_error_is_plain_text():
    from supagent.sources import ToolError, _check_select

    with pytest.raises(ToolError) as ex:
        _check_select("SELECT a FROM logs-x-* GROUP BY a", 10)
    assert "SQL syntax error" in str(ex.value) and "\x1b" not in str(ex.value)


