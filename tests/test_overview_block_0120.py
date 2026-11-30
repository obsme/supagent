"""(0.12.0) The admin's saved overview in the agent's big picture: only for an admin's question, only when
agent.overview_block is on, only the saved one (a draft alone is no overview), cut at agent.overview_chars."""
from __future__ import annotations

import pytest

from tests.test_agent_loop import agent_with, say

NAME = "Zqxshop"


@pytest.fixture()
def saved(ctx):
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import overview
    from supagent.models import Overview, Setting

    def wipe():
        db.session.rollback()
        db.session.query(Overview).delete(synchronize_session=False)
        db.session.query(Setting).filter(Setting.key.in_(["agent.overview_block", "agent.overview_chars"])).delete(
            synchronize_session=False)
        db.session.commit()
        settings.CHANGED[0] += 1

    wipe()
    yield overview
    wipe()


def _save(overview):
    overview.save({"projects": [{"key": "zqx", "name": NAME, "what": "Sells things. " * 40}]}, "admin")


def _asked(monkeypatch, username: str) -> str:
    from supagent.agent import Agent

    real = Agent._question_blocks
    a, _ = agent_with(monkeypatch, [say("ok")] * 4)
    monkeypatch.setattr(Agent, "_question_blocks", real)
    a.username = username
    a.ask("How is the shop?")
    return "\n".join(str(m["content"]) for m in a.llm.seen[0] if m["role"] == "user")


def _on(chars=None):
    from supagent import settings

    settings.set_value("agent.overview_block", True, "t")
    if chars is not None:
        settings.set_value("agent.overview_chars", chars, "t")


def test_the_block_is_given_to_an_admin_when_on(saved, monkeypatch):
    _save(saved)
    _on(60)
    seen = _asked(monkeypatch, "admin")
    assert "The system, as the admins describe it:" in seen and NAME in seen
    body = seen.split("The system, as the admins describe it:\n", 1)[1]
    assert len(body.split("\n\n")[0]) <= 60 and "Sells things. " * 10 not in seen


def test_the_block_is_for_admins_only(saved, monkeypatch):
    _save(saved)
    _on()
    seen = _asked(monkeypatch, "alice")
    assert NAME not in seen and "as the admins describe it" not in seen


def test_off_by_default(saved, monkeypatch):
    _save(saved)
    assert NAME not in _asked(monkeypatch, "admin")


def test_no_saved_overview_no_block(saved, monkeypatch):
    saved.draft()                      # a draft alone is no overview
    _on()
    assert "as the admins describe it" not in _asked(monkeypatch, "admin")


def test_an_empty_cut_gives_no_block(saved, monkeypatch):
    """agent.overview_chars 0: nothing of the overview would be given, so no header either."""
    _save(saved)
    _on(0)
    seen = _asked(monkeypatch, "admin")
    assert "The system, as" not in seen and NAME not in seen
