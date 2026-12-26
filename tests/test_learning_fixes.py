"""0.4.8: batched Mimir requests with dotted metric names are valid PromQL (a failed batch is
counted with its first error), a label name already described is copied to its new labels
without an LLM call, the search text of a metric does not change with its series count, a run
shows its steps (also the one it was doing when it stopped), and what the team said not to use
(a person's description: "not used") is never proposed nor queried."""

from __future__ import annotations

import json
import types


from test_knowledge import world  # noqa: F401  (the fixture)


# ---------------------------------------------------------------------------------------------- #
# PromQL of the batched requests
# ---------------------------------------------------------------------------------------------- #
def test_metric_names_with_dots_make_a_valid_promql_regex(ctx):
    from supagent.knowledge.learn_metrics import name_regex

    rx = name_regex(["node_cpu_seconds_total", "http.server.duration", "a+b", 'odd"name'])
    assert rx == 'node_cpu_seconds_total|http\\\\.server\\\\.duration|a\\\\+b|odd\\"name'
    # inside the PromQL string "...", Go unquoting gives the RE2 regex node_cpu...|http\.server\.duration|a\+b|odd"name
    assert json.loads(f'"{rx}"') == 'node_cpu_seconds_total|http\\.server\\.duration|a\\+b|odd"name'


def test_a_refused_batch_is_counted_with_its_first_error(ctx, monkeypatch):
    from supagent.knowledge import learn_metrics as LM

    sent: list[str] = []

    class Client:
        def query(self, q, t_ms, timeout=None):
            sent.append(q)
            raise ValueError("invalid parameter \"query\": parse error")

        def label_values(self, name, match, a, b):
            sent.append(match[0])
            raise ValueError("refused")

    conn = types.SimpleNamespace(client=Client())
    monkeypatch.setattr(LM.settings, "get", lambda key: 30)
    failed: dict = {}
    assert LM.batch_counts(conn, ["a.b", "c"], 0, failed) is None
    assert LM.batch_counts(conn, ["d"], 0, failed) is None
    assert LM.batch_history(conn, ["a.b"], 10 ** 12, failed) is None
    assert sent[0] == 'count by (__name__) ({__name__=~"a\\\\.b|c"})'
    assert failed["series counts"]["batches"] == 2 and "parse error" in failed["series counts"]["first_error"]
    assert failed["history"]["batches"] == 1


# ---------------------------------------------------------------------------------------------- #
# labels described once per name
# ---------------------------------------------------------------------------------------------- #


# ---------------------------------------------------------------------------------------------- #
# the search text of a metric
# ---------------------------------------------------------------------------------------------- #
def test_the_search_text_does_not_change_with_the_series_count(world):
    from superset.extensions import db

    from supagent.knowledge.index import _object_pieces
    from supagent.models import KObject

    def text() -> str:
        return next(p["text"] for p in _object_pieces() if p["title"] == "metric node_cpu_seconds_total")

    m = db.session.query(KObject).filter_by(kind="metric", name="node_cpu_seconds_total").one()
    label = db.session.query(KObject).filter_by(kind="label", parent="node_cpu_seconds_total", name="node").one()
    label.stats = {"values": ["srv-1", "srv-3"], "partial": True}         # a sample of the values
    db.session.commit()
    before = text()
    m.stats = {**(m.stats or {}), "series": 123456}                       # the next run: other counts,
    label.stats = {"values": ["srv-2", "srv-9"], "partial": True}         # another sample
    db.session.commit()
    assert text() == before and "123456" not in before and "srv-" not in before   # the same text: no new embedding


# ---------------------------------------------------------------------------------------------- #
# the steps of a run
# ---------------------------------------------------------------------------------------------- #
def test_a_run_shows_its_steps_and_the_one_it_was_doing_when_stopped(app, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge.learner import Steps, _start_run
    from supagent.models import Run

    with app.app_context():
        db.session.query(Run).delete()
        db.session.commit()
        run_id = _start_run("test")
        stats: dict = {"databases": {}}
        steps = Steps(run_id, stats)
        steps.begin("read the database", "metrics")
        steps.update(phase="profiles", listed=10090, due=4904, profiled=0, requests=3)
        steps.update(profiled=1200, requests=1300, fallbacks={"history": {"batches": 2, "first_error": "x"}})
        steps.end(profiled=4904, changes={"new": 12})
        steps.begin("relations")
        steps.interrupted("stopped by an admin")
        saved = db.session.get(Run, run_id)
        db.session.refresh(saved)
        read, rel = saved.stats["steps"]
        assert (read["step"], read["database"], read["listed"], read["profiled"], read["changes"]) == (
            "read the database", "metrics", 10090, 4904, {"new": 12})
        assert "phase" not in read and read["seconds"] >= 0 and read["fallbacks"]["history"]["batches"] == 2
        assert rel["interrupted"] == "stopped by an admin" and "seconds" in rel
        db.session.query(Run).delete()
        db.session.commit()


# ---------------------------------------------------------------------------------------------- #
# what the team said not to use
# ---------------------------------------------------------------------------------------------- #
_SAID: list = []


