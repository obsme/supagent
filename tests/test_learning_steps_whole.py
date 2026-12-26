"""The steps of the learning when a part of the platform does not answer: what could not be read is said and left as it was, the
others go on; and who sees what of what they wrote."""
from __future__ import annotations

import contextlib
import types

import pytest



def boom(*_a, **_k):
    raise RuntimeError("it did not answer")


@pytest.fixture()
def mine(ctx):
    """add(row...) -> the rows, taken away at the end."""
    from superset.extensions import db

    made = []

    def add(*rows):
        db.session.add_all(rows)
        db.session.commit()
        made.extend((type(r), r.id) for r in rows)
        return rows if len(rows) > 1 else rows[0]

    yield add
    db.session.rollback()
    for model, i in made:
        row = db.session.get(model, i)
        if row is not None:
            db.session.delete(row)
    db.session.commit()


@pytest.mark.parametrize("engine, said, codec", [("postgresql", "UTF8", None), ("postgresql", "latin1", "latin-1"), ("postgresql", "KOI8R", "koi8-r"), ("postgresql", "WIN1254", "cp1254"), ("postgresql", "MULE_INTERNAL", None), ("mysql", "latin1", "cp1252"), ("mysql", "utf8mb4", None),
                                                 ("mysql", "greek", "iso8859-7"), ("sqlite", "", None)])
def test_the_encoding_of_the_database(engine, said, codec):
    from supagent.textsafe import detect_codec

    conn = types.SimpleNamespace(execute=lambda q: types.SimpleNamespace(scalar=lambda: said))
    assert detect_codec(types.SimpleNamespace(dialect=types.SimpleNamespace(name=engine), connect=lambda: contextlib.nullcontext(conn))) == codec


def test_since_when_each_part_of_a_table_holds_documents(ctx, monkeypatch):
    from supagent.knowledge import learn_indices as L

    monkeypatch.setattr(L, "family_span", lambda conn, name, tf, meta: {"new": {"time_range": ["2026-09-24", "x"]}, "empty": {"time_range": [None, None]}}.get(name) or boom())
    st = {"time_field": "t", "parts": [{"name": "new"}, {"name": "empty"}, {"name": "broken"}]}
    assert L._part_times(None, st, None)["parts"] == [{"name": "new", "from": "2026-09-24"}, {"name": "empty"}, {"name": "broken"}]
    assert L._part_times(None, {"parts": [{"name": "new"}]}, None) == {"parts": [{"name": "new"}]}

    def stopped(*a):
        raise L.SourceStopped("enough")

    monkeypatch.setattr(L, "family_span", stopped)
    with pytest.raises(L.SourceStopped):
        L._part_times(None, st, None)
