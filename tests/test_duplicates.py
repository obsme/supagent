"""0.9.5: the same events in two log tables (an application's lines shipped by the OpenTelemetry SDK and by Fluent Bit
from its stdout) are found in the data and said with both tables, so that they are never added."""

from __future__ import annotations


from test_knowledge import world  # noqa: F401  (the fixture)

OTEL = {"kind": "logs", "layout": "OpenTelemetry Collector", "message": "body", "level": "severity.text",
        "service": "resource.service.name", "pod": "resource.k8s.pod.name"}


def test_the_search_text_of_a_table_says_what_it_is(world):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge.index import _object_pieces
    from supagent.knowledge.store import upsert
    from supagent.models import Run

    run, src = db.session.query(Run).first(), world["s_jobs"]
    o = upsert(run, src, "index", "", "otel-logs", {"stats": {"time_field": "@timestamp", "data_stream": {
        "backing": 3}, "names": [{"name": "otel-logs-all", "kind": "alias"}]}})
    db.session.commit()
    text = next(p for p in _object_pieces({o.id}))["text"]
    assert "a data stream" in text and "also reached as: otel-logs-all" in text


