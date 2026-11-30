"""(0.11.9) export() and propose() read their rows in one order: the same facts give the same output whatever the
physical order of the rows (PostgreSQL returns a join in heap order, which differs between two copies of a database)."""

from __future__ import annotations

import re

from test_docs_readers import env  # noqa: F401  (the fixture)
from test_understand_010 import world  # noqa: F401  (two repositories and a wiki page)

_PROBE = re.compile(r"count\(|exists|limit\s+\?|limit\s+1\b", re.I)
_BY_KEY = re.compile(r"WHERE\s+supagent_\w+\.id\s*=\s*\?\s*$", re.I)   # a get by primary key: one row


def _unordered(seen: list[str], tables: str) -> list[str]:
    """The SELECTs over these tables that are iterated (not a count, an EXISTS, one row) and have no ORDER BY."""
    reads = [s for s in seen if re.match(r"\s*SELECT", s, re.I) and
             re.search(rf"(FROM|JOIN)\s+supagent_({tables})\b", s, re.I)
             and not _PROBE.search(s) and not _BY_KEY.search(s)]
    assert reads, f"no read of supagent_({tables}) was captured"
    return [s for s in reads if not re.search(r"ORDER BY", s, re.I)]


def test_proposals_read_their_rows_in_order(world):  # noqa: F811
    from sqlalchemy import event
    from superset.extensions import db

    from supagent.knowledge import understand as U
    from supagent.knowledge.proposals import propose
    from supagent.models import Facet, Link, Tag

    seen: list[str] = []

    def grab(conn, cursor, statement, params, context, executemany):
        seen.append(statement)

    engine = db.session.get_bind()
    try:
        U.run(reason="test")
        propose()                                # links and values exist: every loop of propose() has rows
        event.listen(engine, "before_cursor_execute", grab)
        try:
            U.export()
            propose(dry_run=True)
            dry = len(seen)
            propose(dry_run=False)               # (0.11.9) the writing pass too: its reads of the documents and data
        finally:
            event.remove(engine, "before_cursor_execute", grab)
        run_seen: list[str] = []                 # (0.12.0) the understanding's reads of the documents and the catalog

        def grab_run(conn, cursor, statement, params, context, executemany):
            run_seen.append(statement)

        event.listen(engine, "before_cursor_execute", grab_run)
        try:
            U.run(reason="test")
        finally:
            event.remove(engine, "before_cursor_execute", grab_run)
        names_seen: list[str] = []               # (0.12.0) the names that feed the proposals: only this call's reads

        def grab_names(conn, cursor, statement, params, context, executemany):
            names_seen.append(statement)

        event.listen(engine, "before_cursor_execute", grab_names)
        try:
            U.known_names()
        finally:
            event.remove(engine, "before_cursor_execute", grab_names)
        unordered = (_unordered(seen[:dry], "kfact|link") + _unordered(seen, "doc|object")
                     + _unordered(names_seen, "facet|object") + _unordered(run_seen, "doc|entry"))
        assert not unordered, "\n\n".join(unordered)
    finally:
        db.session.rollback()
        ids = [f.id for f in db.session.query(Facet).filter(Facet.source.in_(("docs",)))]
        refs = [f"facet:{i}" for i in ids]
        db.session.query(Link).filter(Link.a_ref.in_(refs) | Link.b_ref.in_(refs)).delete(synchronize_session=False)
        db.session.query(Tag).filter(Tag.facet_id.in_(ids or [-1])).delete(synchronize_session=False)
        db.session.query(Facet).filter(Facet.id.in_(ids or [-1])).delete(synchronize_session=False)
        db.session.commit()


def test_export_is_the_same_in_another_heap_order(world):  # noqa: F811
    """Two units say one thing in other words; the unit with the lower id is the one export() quotes. The later unit's
    fact has the lower fact id, so a join read in the facts' physical order quotes the wrong unit."""
    from superset.extensions import db

    from supagent.knowledge import understand as U
    from supagent.models import KFact, KUnit

    doc = world[0]
    first = KUnit(doc_id=doc.id, ukey="order-a.md", kind="file", title="a", chash="a")
    second = KUnit(doc_id=doc.id, ukey="order-b.md", kind="file", title="b", chash="b")
    db.session.add_all([first, second])
    db.session.commit()
    assert first.id < second.id
    for unit, fid, quote in ((second, 900001, "cache runs on host-b (b)"), (first, 900002, "cache runs on host-b (a)")):
        db.session.add(KFact(id=fid, unit_id=unit.id, subject="cache", verb="runs_on", obj="host-b", obj_kind="host",
                             line=1, quote=quote, source="doc", confidence=0.9))
        db.session.commit()
    rel = [r for r in U.export()["relations"] if r["from"] == "cache" and r["kind"] == "runs_on"]
    assert len(rel) == 1 and rel[0]["quote"] == "cache runs on host-b (a)"
    assert rel[0]["where"] == "a"


def test_known_names_first_of_two_colliding_values_is_the_lowest_id(world):  # noqa: F811
    """(0.12.0) Two approved server values name "web01" (one by its value, one by a synonym): the first-wins read of
    known_names() takes the lower id's value. The higher id is inserted first, so heap order reads it first."""
    from sqlalchemy import event
    from superset.extensions import db

    from supagent.knowledge import understand as U
    from supagent.models import Facet

    def heap_order(conn, cursor, statement, params, context, executemany):
        # SQLite scans a table by rowid, so an unordered read already comes back by id; a heap (PostgreSQL after
        # updates) does not. An unordered read of the facets is answered here highest id first, as such a heap may.
        if statement.lstrip().startswith("SELECT") and "FROM supagent_facet" in statement and "ORDER BY" not in statement:
            statement += " ORDER BY supagent_facet.id DESC"
        return statement, params

    engine = db.session.get_bind()
    try:
        for fid, value, syn in ((900102, "web01.example", ["web01"]), (900101, "web01", [])):
            db.session.add(Facet(id=fid, facet="server", value=value, synonyms=syn, status="approved", source="admin"))
            db.session.commit()
        event.listen(engine, "before_cursor_execute", heap_order, retval=True)
        try:
            assert U.known_names().hosts["web01"] == "web01"
        finally:
            event.remove(engine, "before_cursor_execute", heap_order)
    finally:
        db.session.rollback()
        db.session.query(Facet).filter(Facet.id.in_((900101, 900102))).delete(synchronize_session=False)
        db.session.commit()
