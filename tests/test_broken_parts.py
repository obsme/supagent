"""One broken part never costs an answer: a whole question of the full agent on the learned platform (its real prompt, tools and
end of answer), each of its helpers failing in turn. The LLM is played: it runs a query, then writes what it found."""
from __future__ import annotations

import json
import logging

import pytest

from test_learning_whole import full  # noqa: F401
from test_light_mode import _set
from test_platform_learned import patch, platform  # noqa: F401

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

    run_learning("test", None, llm=False)
    PlayedLLM.index = db.session.query(KObject.parent).filter_by(kind="field", name="app").order_by(KObject.parent).first()[0]
    PlayedLLM.dbid = db.session.query(Database.id).filter_by(database_name="played-logs").scalar()
    _set(light__enabled=False, agent__databases=["played-metrics", "played-logs"])
    logging.getLogger("supagent").setLevel(logging.CRITICAL)
    yield PlayedLLM
    logging.getLogger("supagent").setLevel(logging.NOTSET)
    _set(light__enabled=None, agent__databases=None, agent__pipeline=None)


@pytest.fixture()
def ask(ctx, home, monkeypatch):
    """ask(question, chat) -> the saved answer, computed as a worker does."""
    from superset.extensions import db, security_manager as sm

    from supagent import agent, llm, runner
    from supagent.models import Conversation, Message

    monkeypatch.setattr(llm, "LLM", PlayedLLM)
    monkeypatch.setattr(agent, "LLM", PlayedLLM)
    monkeypatch.setattr(PlayedLLM, "fail", False)
    uid = sm.find_user(username="admin").id
    chats = []

    def run(question=QUESTION, chat=None):
        if chat is None:
            conv = Conversation(user_id=uid, title=question[:120])
            db.session.add(conv)
            db.session.commit()
            chat = conv.id
            chats.append(chat)
        db.session.add(Message(conversation_id=chat, role="user", content=question, status="done"))
        a = Message(conversation_id=chat, role="assistant", content="", status="pending")
        db.session.add(a)
        db.session.commit()
        mid = a.id
        assert runner.run_answer(mid)
        db.session.expire_all()
        m = db.session.get(Message, mid)
        return m, chat

    yield run
    from supagent.views import dt  # noqa: F401   (the views are imported once: nothing else)


def test_a_question_then_a_follow_up(ask):
    m, chat = ask()
    assert m.status == "done" and "Errors per application: " in m.content and "nothing was read" not in m.content, (m.content, m.steps[0].get("result"), m.steps[0].get("error"))
    assert m.results and m.results[0]["columns"] == ["app", "n"] and m.steps[0]["tool"] == "execute_sql"
    m2, _ = ask("and yesterday?", chat)
    assert m2.status == "done" and m2.content
    m3, _ = ask("Show me these figures again, for payment only", chat)
    assert m3.status == "done"


def test_a_syntax_error_is_plain_text():
    from supagent.tools import ToolError, _check_select

    with pytest.raises(ToolError) as ex:
        _check_select("SELECT a FROM logs-x-* GROUP BY a", 10)
    assert "SQL syntax error" in str(ex.value) and "\x1b" not in str(ex.value)


def test_the_governed_pipeline_answers_too(ask):
    _set(agent__pipeline="governed")
    try:
        m, chat = ask()
        assert m.status == "done" and m.content, m.content
        m, _ = ask("and per server?", chat)
        assert m.status == "done"
    finally:
        _set(agent__pipeline=None)


def test_an_llm_that_is_down_is_said(ask, monkeypatch):
    monkeypatch.setattr(PlayedLLM, "fail", True)
    m, _ = ask()
    assert m.status == "error" and "not reachable" in m.content


K = "supagent.knowledge."
PARTS = [K + "catalog.rules", K + "llm_context.for_prompt", K + "memory.prompt_block", K + "glossary.glossary_block", K + "overview.for_question", K + "brief.brief_block",
         K + "resolve.where_block", K + "experience.recipes_for", K + "search.knowledge_block", K + "llm_context.page_text", K + "brief.server_places", K + "paths.paths_block",
         K + "scope.scope_for", K + "resolve.value_places", K + "calendar_facts.documented", K + "period.days_note", K + "conditions.build", K + "memory.remember_now", K + "topics.assign",
         "supagent.tools_superset.drop_unused_datasets", K + "generic.generalize", K + "memory.worth_learning", K + "search.search"]
LATER = [K + "carry.new_values", K + "carry.new_fields", K + "brief.chat_values"]
GOVERNED = [K + "resolve.resolve", K + "resolve.value_rows", K + "scope.named_databases", K + "resolve.preferred_databases", K + "pgstore.active", K + "search.search", K + "experience.recipes_for",
            K + "excluded.is_excluded", K + "memory.for_user"]


def _break(monkeypatch, path):
    import importlib

    module, name = path.rsplit(".", 1)
    try:
        mod = importlib.import_module(module)
    except ImportError:
        return False
    if not hasattr(mod, name):
        return False

    def broken(*a, **k):
        raise RuntimeError(f"{name} is broken")

    monkeypatch.setattr(mod, name, broken)
    return True


def _each(ask, monkeypatch, parts, chat=None, question=QUESTION):
    lost, tried = {}, 0
    for path in parts:
        with monkeypatch.context() as m:
            if not _break(m, path):
                continue
            tried += 1
            a, _ = ask(question, chat)
            if a.status != "done" or "is broken" in (a.content or "") or not (a.content or "").strip():
                lost[path] = (a.status, (a.content or "")[:200])
    return lost, tried


def test_each_part_of_a_first_question_fails_in_turn(ask, monkeypatch):
    lost, tried = _each(ask, monkeypatch, PARTS)
    assert not lost and tried >= 18, (tried, lost)


def test_each_part_of_a_follow_up_fails_in_turn(ask, monkeypatch):
    _, chat = ask()
    lost, tried = _each(ask, monkeypatch, LATER, chat, "and for payment yesterday?")
    assert not lost and tried == len(LATER), (tried, lost)


def test_each_part_of_the_governed_pipeline_fails_in_turn(ask, monkeypatch):
    _set(agent__pipeline="governed")
    try:
        lost, tried = _each(ask, monkeypatch, GOVERNED)
    finally:
        _set(agent__pipeline=None)
    assert not lost and tried >= 6, (tried, lost)
