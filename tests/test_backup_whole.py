"""Backups in every state a server may leave them: larger than one batch, made before a part existed, half written, of another version, with
objects learned no more; what a restore puts back is what was there."""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import zipfile

import pytest

from test_backup_090 import knowledge  # noqa: F401
from test_brief import system  # noqa: F401
from test_knowledge import world  # noqa: F401


def _edited(path, change):
    """The backup written again with some of its files changed (None: taken away)."""
    with zipfile.ZipFile(path) as z:
        files = {n: z.read(n) for n in z.namelist()}
    for n, v in change.items():
        files.pop(n, None)
        if v is not None:
            files[n] = v if isinstance(v, bytes) else json.dumps(v).encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, v in files.items():
            z.writestr(n, v)


def test_batches_vectors_routes_and_the_map_come_back(knowledge, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Doc, Facet, Link, Meta, Route

    monkeypatch.setattr(backup, "BATCH", 2)
    db.session.query(Route).delete()
    db.session.add(Route(question="How many orders?", chosen=["data:1:orders"], signal="confirmed"))
    db.session.commit()
    before = {m: db.session.query(m).count() for m in (Facet, Link, Doc)}
    seen = []
    made = backup.make(vectors=True, progress=lambda part, n: seen.append(part))
    assert "vectors" in seen and "dictionary" in seen
    extra = [Doc(kind="text", title=f"Later {i}", content="x", enabled=True, status="ok") for i in range(5)]
    db.session.add_all(extra)
    db.session.query(Route).delete()
    db.session.query(Link).delete()
    row = db.session.get(Meta, "system_map")
    if row is not None:
        db.session.delete(row)
    db.session.commit()
    out = backup.restore(made["name"], by="admin", safety=False)
    db.session.expire_all()
    assert out and {m: db.session.query(m).count() for m in (Facet, Link, Doc)} == before
    assert db.session.query(Route).filter(Route.signal == "confirmed").count() == 1 and "Infra" in db.session.get(Meta, "system_map").value
    assert db.session.get(Doc, knowledge["doc"]).secret == "s3cr3t-token-of-the-wiki"
    # a backup of a day without a map, then one of before the categories had their settings
    _edited(made["path"], {"categories/meta.json": {"system_map": None}})
    backup.restore(made["name"], ["categories"], safety=False)
    db.session.expire_all()
    assert db.session.get(Meta, "system_map") is None
    _edited(made["path"], {"categories/meta.json": None})
    backup.restore(made["name"], ["categories"], safety=False)
    assert db.session.query(Facet).count() == before[Facet]
    db.session.query(Route).delete()
    db.session.commit()


def test_objects_learned_no_more_are_counted(knowledge):  # noqa: F811
    from supagent.knowledge import backup

    made = backup.make()
    line = {"database": "gone", "kind": "metric", "name": "nothing_total", "parent": None, "description": "x"}
    _edited(made["path"], {"dictionary/objects.jsonl": (json.dumps(line) + "\n\n").encode(), "learned/supagent_route.jsonl": None})
    out = json.dumps(backup.restore(made["name"], ["dictionary", "learned"], safety=False))
    assert '"not_learned_now": 1' in out and '"objects": 0' in out


def test_values_as_they_are_written(ctx):
    import sqlalchemy as sa

    from supagent.knowledge import backup

    raw, day, at = sa.Column("a", sa.LargeBinary), sa.Column("b", sa.Date), sa.Column("c", sa.DateTime)
    for col, v in ((raw, b"\x00\xff"), (day, dt.date(2026, 12, 23)), (at, dt.datetime(2026, 12, 23, 4)), (raw, None)):
        assert backup._in(col, json.loads(json.dumps(backup._out(col, v)))) == v


def test_the_secrets_of_the_rows_put_back_stay(knowledge):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Doc

    rows, kept = list(backup._rows(Doc)), backup._secrets(Doc)
    assert kept[knowledge["doc"]] and "s3cr3t" not in json.dumps(rows)
    db.session.execute(Doc.__table__.delete())
    assert backup._put_back(Doc, iter(rows), kept) == len(rows)
    assert db.session.get(Doc, knowledge["doc"]).secret == "s3cr3t-token-of-the-wiki"
    assert backup._by_row(Doc, iter([{"title": "no id"}, *rows])) == len(rows)
    db.session.commit()


def test_files_that_cannot_be_written_or_removed(knowledge, monkeypatch):  # noqa: F811
    from supagent import settings
    from supagent.knowledge import backup

    folder = knowledge["dir"]
    real = backup._make_into

    def half(tmp, *a):
        open(tmp, "w").close()
        raise OSError("no space left on device")

    monkeypatch.setattr(backup, "_make_into", half)
    with pytest.raises(OSError, match="no space"):
        backup.make()
    assert not [f for f in os.listdir(folder) if f.endswith(".part")]
    monkeypatch.setattr(backup, "_make_into", real)
    old = "supagent-knowledge-20200101-000000.zip"
    for name in (old, "supagent-knowledge-20200101-000001.zip", "supagent-knowledge-20209999-000000.zip", "supagent-knowledge-20200101-000002.zip.part"):
        open(os.path.join(folder, name), "w").close()
    os.utime(os.path.join(folder, "supagent-knowledge-20200101-000002.zip.part"), (1, 1))
    assert backup._stamp("supagent-knowledge-20209999-000000.zip") is None and backup._stamp("x") is None
    assert "not readable" in next(x for x in backup.listing() if x["name"] == old)["error"]
    settings.set_value("backup.keep", 1)
    remove, size = os.remove, os.path.getmtime

    def busy(path):
        if path.endswith(old):
            raise PermissionError("busy")
        remove(path)

    monkeypatch.setattr(os, "remove", busy)
    assert old in backup.prune() and os.path.exists(os.path.join(folder, old))              # said in the log, tried again the next hour
    monkeypatch.setattr(os, "remove", remove)
    open(os.path.join(folder, "supagent-knowledge-20200101-000003.zip.part"), "w").close()
    monkeypatch.setattr(os.path, "getmtime", lambda p: (_ for _ in ()).throw(FileNotFoundError(p)))
    backup.prune()
    monkeypatch.setattr(os.path, "getmtime", size)
    settings.set_value("backup.dir", os.path.join(folder, "none"))
    assert backup.prune() == [] and backup.listing() == []


def test_a_file_brought_from_elsewhere(knowledge):  # noqa: F811
    from supagent.knowledge import backup

    made = backup.make()
    with zipfile.ZipFile(made["path"]) as z:
        manifest = json.loads(z.read("manifest.json"))
    raw = open(made["path"], "rb").read()
    assert backup.save_upload(io.BytesIO(raw), "mine.zip")["parts"]["memory"] == 1
    for change, words in (({"parts": {}}, "holds no part"), ({"schema": 9999}, "later version")):
        _edited(made["path"], {"manifest.json": {**manifest, **change}})
        with pytest.raises(ValueError, match=words):
            backup.save_upload(io.BytesIO(open(made["path"], "rb").read()), "mine.zip")
    with pytest.raises(ValueError, match="is not a backup"):
        backup.save_upload(io.BytesIO(b"PK nothing"), "mine.zip")
    with pytest.raises(ValueError, match="larger than"):
        backup.save_upload(io.BytesIO(raw), "mine.zip", limit=10)
