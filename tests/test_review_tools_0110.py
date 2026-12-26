"""The 0.11.0 review of the question path's tools: each test fails without its fix."""

from __future__ import annotations

import pytest


def test_select_into_is_refused():
    """SELECT ... INTO is written again as CREATE TABLE ... AS SELECT: never run as a SELECT."""
    from supagent.sources import ToolError, _check_select

    for sql in ("SELECT * INTO copied FROM t", "SELECT a, b INTO TEMP copied FROM t WHERE a > 1"):
        with pytest.raises(ToolError):
            _check_select(sql, 10)
    assert _check_select("SELECT a FROM t", 10)[0].startswith("SELECT")


def test_a_catalog_entry_of_the_wrong_shape_is_refused_and_never_breaks_the_catalog(ctx):
    """A metrics entry whose tables are a list, or an index entry whose index is a sentence, is refused when saved;
    one saved before is left out of the catalog (an error said) instead of breaking it for every user."""
    from superset.extensions import db

    from supagent.knowledge.catalog import CatalogError, conflicts, load_catalog, parse_entry
    from supagent.knowledge.curated import catalog_texts
    from supagent.knowledge.freshness import touch
    from supagent.models import Entry

    for kind, text in (("metrics", "tables: [up, node_load1]"), ("index", "jobs: the jobs index"),
                       ("metrics", "tables:\n  up: whether the target answers"),
                       ("index", "jobs:\n  fields: [STATUS, APPLICATION]")):
        with pytest.raises(CatalogError):
            parse_entry(kind, "yaml", text)
    assert parse_entry("metrics", "yaml", "up:\n  description: whether the target answers") == \
        {"tables": {"up": {"description": "whether the target answers"}}}
    bad = Entry(title="a list of metrics", classification="metrics", fmt="yaml", content="tables: [up, node_load1]",
                enabled=True)
    good = Entry(title="the jobs index", classification="index", fmt="yaml",
                 content="jobs:\n  description: the batch jobs", enabled=True)
    db.session.add_all([bad, good])
    touch()
    db.session.commit()
    try:
        assert "jobs" in load_catalog()["indices"]
        assert ("index", "", "jobs") in catalog_texts()
        assert "a list of metrics" in [e["entry"] for e in conflicts()["errors"]]
    finally:
        db.session.query(Entry).filter(Entry.id.in_([bad.id, good.id])).delete(synchronize_session=False)
        touch()
        db.session.commit()


