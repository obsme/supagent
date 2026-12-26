"""Every way knowledge is put in reaches the agent at once, and nothing reaches it twice: a
description a person writes in the Data dictionary (a field, a metric's label), a catalog entry
saved, deleted (its descriptions taken back), restored, imported; the caches of every process
made again (the knowledge stamp); the knowledge check finds nothing out of step after each; the
prompt gives each piece once (a rule of the instructions, a memory, a metric of the same name in
two databases, a learned answer are not repeated in the knowledge found), so that the room goes
to the catalog, the documents and the Context."""

from __future__ import annotations

import types

import pytest

from test_knowledge import world  # noqa: F401  (the fixture)


@pytest.fixture()
def fresh(world, monkeypatch):
    """The stamp read at every call (another process would read it within READ_S seconds)."""
    from supagent.knowledge import freshness

    monkeypatch.setattr(freshness, "READ_S", 0.0)
    from supagent.knowledge.index import sync

    sync()
    yield world
    from superset.extensions import db

    from supagent.models import Entry, EntryVersion

    db.session.query(EntryVersion).delete()
    db.session.query(Entry).delete()
    db.session.commit()
    from supagent.knowledge.catalog import invalidate

    invalidate()
    sync()


def test_a_sync_of_memories_does_not_read_the_dictionary(fresh, monkeypatch):
    from supagent.knowledge import index

    def boom():
        raise AssertionError("the whole dictionary read for a memory")

    monkeypatch.setattr(index, "KINDS", tuple((p, boom if p == "object:" else f) for p, f in index.KINDS))
    assert index.sync(("memory:",))["removed"] == 0
    monkeypatch.undo()


# ---------------------------------------------------------------------------------------------- #
# nothing twice in the prompt
# ---------------------------------------------------------------------------------------------- #


# ---------------------------------------------------------------------------------------------- #
# the columns the connector computes are in the dictionary
# ---------------------------------------------------------------------------------------------- #
def _field(name: str, os_type: str, sql_type: str, virtual: str | None = None):
    """A field as osagg describes it (osagg.metadata.Field: its attributes the learner reads)."""
    return types.SimpleNamespace(name=name, os_type=os_type, sql_type=sql_type, virtual=virtual,
                                 agg_field=None if virtual else name, is_date=sql_type == "TIMESTAMP",
                                 is_numeric=sql_type in ("BIGINT", "DOUBLE"))


def test_the_columns_osagg_computes_are_learned_with_what_they_are(ctx, monkeypatch):
    from supagent.knowledge import learn_indices as LI

    fields = {"POSITION_DATE": _field("POSITION_DATE", "keyword", "VARCHAR"),
              "ts": _field("ts", "date", "TIMESTAMP"),
              "POSITION_LABEL": _field("POSITION_LABEL", "virtual", "VARCHAR", "label:POSITION_DATE"),
              "POSITION_TIME": _field("POSITION_TIME", "virtual", "TIMESTAMP", "shift:POSITION_DATE:ts")}
    meta = types.SimpleNamespace(name="jobs", indices=["jobs"], fields=fields)
    asked: list[dict] = []

    class Transport:
        def search(self, index, body):
            asked.append(body)
            return {"aggregations": {"_seen": {"doc_count": 10}}, "hits": {"total": {"value": 10}}}

    conn = types.SimpleNamespace(transport=Transport(), tz=None)
    monkeypatch.setattr(LI.settings, "get", lambda key: {"learn.sample_docs": 1000, "learn.fields_per_request": 20,
                                                          "learn.request_timeout": 30}.get(key, 30))
    _info, fstats = LI.profile_index(conn, "jobs", meta)
    assert fstats["POSITION_LABEL"] == {"type": "varchar", "computed": "computed by the connector: the business-day "
                                        "label of POSITION_DATE (D, D-1, D-2...: working days back)"}
    assert "D-1 position date of POSITION_DATE" in fstats["POSITION_TIME"]["computed"]
    assert not any("POSITION_LABEL" in str(b) for b in asked)          # never asked to OpenSearch (not stored)


# ---------------------------------------------------------------------------------------------- #
# the team's words
# ---------------------------------------------------------------------------------------------- #
