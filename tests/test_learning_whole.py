"""The full agent's learning, whole, on the played platform: with an LLM that answers, one that talks nonsense and one that is down;
then with every step broken in turn, and stopped at every step. It always ends, says what broke, and keeps the rest."""
from __future__ import annotations

import json
import re

import pytest

from test_platform_learned import NOW, grafana, kibana, logs, metrics, patch, platform  # noqa: F401
from test_light_mode import _set


@pytest.fixture(scope="module")
def full(platform, patch):  # noqa: F811
    p = platform(metrics=metrics(20), indices=logs(5, 60))
    grafana(p, patch, 1)
    kibana(patch)
    _set(light__enabled=False, learn__essential_only=False, learn__llm_descriptions=True, grafana__learn=True, osd__learn=True, learn__classify_per_run=20,
         llm__base_url="http://llm.example/v1", llm__model="played")
    yield p
    _set(light__enabled=True, learn__essential_only=True, learn__llm_descriptions=None, grafana__learn=None, osd__learn=None, learn__classify_per_run=None, llm__base_url=None, llm__model=None)


def _reply(text):
    """What a model answers to the learning's prompts: the ids it was given, with something about each."""
    m = re.search(r"\[\s*\{.*\}\s*\]", text, re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except ValueError:
        items = []
    return json.dumps([{"id": x.get("id"), "description": f"About {x.get('name') or x.get('title') or 'it'}", "text": "About it", "categories": {}, "values": []} for x in items if isinstance(x, dict)])


@pytest.fixture()
def llm(monkeypatch):
    """llm(kind): every LLM of the learning is played from now on."""
    from supagent import llm as L

    asked = []

    def play(kind):
        def chat(self, messages, tools=None, max_tokens=None, tool_choice=None, stop=None):
            asked.append(messages[-1]["content"])
            self.last_usage = {"calls": 1, "prompt_tokens": 10, "completion_tokens": 5}
            if kind == "down":
                raise L.LLMError("Connection refused")
            return {"role": "assistant", "content": _reply(str(messages[-1]["content"])) if kind == "good" else "I am sorry, here is a poem."}

        monkeypatch.setattr(L.LLM, "chat", chat)
        monkeypatch.setattr(L.LLM, "model", property(lambda self: "played"))
        return asked

    return play


def undescribed():
    """Nothing is described yet: the learning has something to ask the LLM."""
    from superset.extensions import db

    from supagent.models import KObject

    db.session.query(KObject).filter(KObject.description_source == "llm").update({"description": None, "description_source": None}, synchronize_session=False)
    db.session.commit()


def learn(llm_too=True):
    import osagg.metadata
    import promagg.dbapi

    from superset.extensions import db

    from supagent.knowledge.learner import run_learning
    from supagent.models import Run

    osagg.metadata.CACHE.invalidate()
    promagg.dbapi._SCHEMAS.clear()
    out = run_learning("test", None, llm=llm_too, max_minutes=2)
    db.session.expire_all()
    row = db.session.get(Run, out["run"])
    return out, {s["step"]: s for s in row.stats.get("steps") or []}, row


@pytest.mark.parametrize("kind", ["good", "nonsense", "down"])
def test_a_whole_learning_whatever_the_llm_does(full, llm, kind):
    from superset.extensions import db

    from supagent.models import KObject

    asked = llm(kind)
    undescribed()
    out, steps, row = learn()
    assert out["status"] in (("done", "partial") if kind != "down" else ("partial",)) and row.finished_at and not row.error, (out["status"], row.error)
    assert asked and {"relations", "catalog", "categories", "agent catalog", "search index and embeddings"} <= set(steps), list(steps)
    assert all(d.get("complete", True) and not d.get("error") for d in out["databases"].values()), out["databases"]
    o = db.session.query(KObject).filter_by(kind="metric", name="http_requests_total").one()                 # the data is learned in any case
    assert o.metric_type == "counter" and (kind != "good" or db.session.query(KObject).filter(KObject.description.like("About %")).count() > 5)
    if kind == "down":
        assert "Connection refused" in json.dumps(out["llm"])


def test_a_learning_without_the_llm(full, llm):
    asked = llm("down")
    out, steps, row = learn(False)
    assert out["status"] in ("done", "partial") and not asked and "seeded" in out and any("kind of each index" in s for s in steps)


K = "supagent.knowledge."
AFTER = [K + p for p in ("generic.tidy_learned", "consolidate.run", "naming.subject_links", "retire.check", "indexkinds.run", "aliases.run", "podnames.run", "spans.run", "behaviour.run", "logusual.run",
                         "duplicates.run", "metricusual.run", "interactions.run", "linkfinder.run", "interactions.explain", "value_about.describe_values", "facets.classify",
                         "grafana_pages.refresh", "osd_pages.refresh", "quality.evaluate_resolver")]
ALL_ON = dict(learn__interactions=True, learn__interactions_logs=True, learn__subject_links=True, learn__describe_values=True, learn__aliases=True, learn__pod_names=True, learn__interactions_spans=True,
              learn__behaviour=True, learn__usual_logs=True, learn__same_events=True, learn__usual_latency=True)


@pytest.fixture()
def quick(full, llm, monkeypatch):
    """The databases already read, every later step asked for and played: what is looked at is how the run goes on."""
    llm("good")
    done = {"complete": True}
    monkeypatch.setattr(K + "learn_metrics.learn_metrics", lambda *a, **k: dict(done))
    monkeypatch.setattr(K + "learn_indices.learn_indices", lambda *a, **k: dict(done))
    _set(learn__llm_descriptions=False, **ALL_ON)
    called = []
    for p in AFTER:
        monkeypatch.setattr(p, lambda *a, p=p, **k: called.append(p) or {})
    yield called
    _set(learn__llm_descriptions=True, **dict.fromkeys(ALL_ON))


def test_every_step_is_called(quick):
    out, _steps, row = learn()
    assert row.status == "done" and set(quick) == set(AFTER), set(AFTER) ^ set(quick)


@pytest.mark.parametrize("path", AFTER)
def test_a_broken_step_is_said_and_does_not_stop_the_others(quick, monkeypatch, path):
    def broken(*a, **k):
        raise RuntimeError("this step is broken")

    monkeypatch.setattr(path, broken)
    out, steps, row = learn()
    assert row.status in ("done", "partial") and row.finished_at and set(quick) == set(AFTER) - {path}, (path, row.status, set(AFTER) - set(quick))
    assert "this step is broken" in json.dumps(row.stats), path


@pytest.mark.parametrize("path", [p for p in AFTER if not p.endswith(("tidy_learned", "evaluate_resolver"))])
def test_a_stop_asked_during_any_step_ends_the_run(quick, monkeypatch, path):
    from supagent.knowledge.stopping import LearningStopped

    def stop(*a, **k):
        raise LearningStopped("asked")

    monkeypatch.setattr(path, stop)
    out, _steps, row = learn()
    assert (row.status, row.error) == ("stopped", "stopped by an admin"), (path, row.status, row.error)


def test_a_database_that_breaks_leaves_the_others_learned(full, llm, monkeypatch):
    llm("good")

    def broken(*a, **k):
        raise OSError("the server is gone")

    monkeypatch.setattr(K + "learn_metrics.learn_metrics", broken)
    out, _steps, row = learn(False)
    by = out["databases"]
    assert row.status == "partial" and "the server is gone" in by["played-metrics"]["error"] and not by["played-logs"].get("error")


def test_a_dead_llm_does_not_hold_the_learning_nor_is_taken_for_a_profile(full, monkeypatch):
    """Nothing listens at the LLM's address: twenty minutes of retries went by before the first database was read, and what
    was "found" of the dead server was kept for a week."""
    from supagent import llm as L

    slept = []
    monkeypatch.setattr(L.time, "sleep", slept.append)
    for table in (L._DOWN, L._PROBES):
        table.clear()
    before = L.stored_profile()
    undescribed()
    _set(llm__base_url="http://127.0.0.1:9/v1", learn__interactions=True)
    try:
        assert L.ensure_profile() is None and not slept and L.stored_profile() == before
        out, _steps, row = learn()
        assert row.status == "partial" and row.finished_at and "not reachable" in json.dumps(out["llm"]) and sum(s for s in slept if s in L.RETRY_DELAYS) == 0, slept
        with pytest.raises(L.LLMError, match="not reachable"):                      # someone waits for an answer: tried again
            L.LLM().chat([{"role": "user", "content": "x"}])
        assert sum(slept) >= sum(L.RETRY_DELAYS)
        with L.background():                                                        # and the work behind does not start again
            slept.clear()
            with pytest.raises(L.LLMError, match="not reachable"):
                L.LLM().chat([{"role": "user", "content": "x"}])
            assert not [s for s in slept if s in L.RETRY_DELAYS]
    finally:
        _set(llm__base_url="http://llm.example/v1", learn__interactions=None)
        L._DOWN.clear()


def test_a_probe_cut_short_is_not_kept(full, monkeypatch):
    """The server answers the first call then goes away: half a profile is no profile."""
    from supagent import llm as L

    n = []

    def request(self, method, path, **kw):
        n.append(path)
        if len(n) > 2:
            raise L.LLMError("LLM x: no answer within 120 s")
        import types
        return types.SimpleNamespace(json=lambda: {"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]})

    monkeypatch.setattr(L.LLM, "_request", request)
    monkeypatch.setattr(L.LLM, "model", property(lambda self: "played"))
    monkeypatch.setattr(L, "reachable", lambda base=None, timeout=None: (True, ""))
    before = L.stored_profile()
    assert L.ensure_profile() is None and len(n) == 3 and L.stored_profile() == before
