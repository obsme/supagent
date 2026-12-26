"""The learning, whole, on the played platform: it asks the LLM nothing; with every step broken in turn it ends, says what broke, and keeps the rest."""
from __future__ import annotations


import pytest

from test_platform_learned import grafana, kibana, logs, metrics, patch, platform  # noqa: F401
from test_light_mode import _set


@pytest.fixture(scope="module")
def full(platform, patch):  # noqa: F811
    p = platform(metrics=metrics(20), indices=logs(5, 60))
    grafana(p, patch, 1)
    kibana(patch)
    _set(llm__base_url='http://llm.example/v1', llm__model='played')
    yield p
    _set(llm__base_url=None, llm__model=None)


@pytest.fixture()
def llm(monkeypatch):
    """The questions asked to the LLM while it is not there."""
    from supagent import llm as L

    asked = []

    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None, stop=None):
        asked.append(messages[-1]["content"])
        raise L.LLMError("Connection refused")

    monkeypatch.setattr(L.LLM, "chat", chat)
    return asked


def learn():
    import osagg.metadata
    import promagg.dbapi

    from superset.extensions import db

    from supagent.knowledge.learner import run_learning
    from supagent.models import Run

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()
    out = run_learning("test", None, max_minutes=2)
    db.session.expire_all()
    row = db.session.get(Run, out["run"])
    return out, {s["step"]: s for s in row.stats.get("steps") or []}, row


STEPS = ("names, types and units", "wiki pages and git repositories", "details: labels, fields and values", "documents, catalog and search index",
         "the chat's finder", "what each name is (server, application, component...)")


def test_a_whole_learning_asks_the_llm_nothing(full, llm):
    from superset.extensions import db

    from supagent.models import KObject

    out, steps, row = learn()
    assert out["status"] == "done" and row.finished_at and not row.error and not llm, (out["status"], out.get("failed_steps"))
    assert set(STEPS) <= set(steps), list(steps)
    assert all(d.get("complete", True) and not d.get("error") for d in out["databases"].values()), out["databases"]
    o = db.session.query(KObject).filter_by(kind="metric", name="http_requests_total").one()
    assert o.metric_type == "counter"


L_ = "supagent.light.learning."


@pytest.mark.parametrize("name, step", [
    (L_ + "metric_names", STEPS[0]), (L_ + "index_names", STEPS[0]), (L_ + "documents", STEPS[1]), (L_ + "details", STEPS[2]),
    ("supagent.knowledge.index.index_knowledge", STEPS[3]), ("supagent.light.finder.index", STEPS[4]), ("supagent.light.entities.atlas", STEPS[5]),
    ("supagent.light.cards.sync", "dashboards of Grafana")])
def test_a_step_that_breaks_is_said_and_the_others_go_on(full, llm, monkeypatch, name, step):
    def broken(*a, **k):
        raise OSError("the server is gone")

    monkeypatch.setattr(name, broken)
    out, steps, row = learn()
    assert out["status"] == "partial" and row.finished_at, out
    assert any(x.startswith(step) for x in out["failed_steps"]), out["failed_steps"]
    assert "the server is gone" in str([s for s in row.stats["steps"] if s["step"] == step]), row.stats["steps"]
    assert set(STEPS) <= set(steps)                                   # none of the next ones is left out
