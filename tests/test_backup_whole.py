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


def test_batches_and_vectors_come_back(knowledge, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Doc, Entry, Note

    monkeypatch.setattr(backup, "BATCH", 2)
    db.session.add_all([Note(scope="team", user_id=knowledge["alice"], title=f"n{i}", text="x") for i in range(5)])
    db.session.commit()
    before = {m: db.session.query(m).count() for m in (Note, Entry, Doc)}
    seen = []
    made = backup.make(vectors=True, progress=lambda part, n: seen.append(part))
    assert "vectors" in seen and "dictionary" in seen
    db.session.add_all([Doc(kind="text", title=f"Later {i}", content="x", enabled=True, status="ok") for i in range(5)])
    db.session.query(Note).delete()
    db.session.commit()
    out = backup.restore(made["name"], by="admin", safety=False)
    db.session.expire_all()
    assert "error" not in out and {m: db.session.query(m).count() for m in (Note, Entry, Doc)} == before
    assert db.session.get(Doc, knowledge["doc"]).secret == "s3cr3t-token-of-the-wiki"


def test_objects_learned_no_more_are_counted(knowledge):  # noqa: F811
    from supagent.knowledge import backup

    made = backup.make()
    line = {"database": "gone", "kind": "metric", "name": "nothing_total", "parent": None, "description": "x"}
    _edited(made["path"], {"dictionary/objects.jsonl": (json.dumps(line) + "\n\n").encode()})
    out = json.dumps(backup.restore(made["name"], ["dictionary"], safety=False))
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
    assert backup.save_upload(io.BytesIO(raw), "mine.zip")["parts"]["notes"] == 1
    for change, words in (({"parts": {}}, "holds no part"), ({"schema": 9999}, "later version")):
        _edited(made["path"], {"manifest.json": {**manifest, **change}})
        with pytest.raises(ValueError, match=words):
            backup.save_upload(io.BytesIO(open(made["path"], "rb").read()), "mine.zip")
    with pytest.raises(ValueError, match="is not a backup"):
        backup.save_upload(io.BytesIO(b"PK nothing"), "mine.zip")
    with pytest.raises(ValueError, match="larger than"):
        backup.save_upload(io.BytesIO(raw), "mine.zip", limit=10)


@pytest.mark.parametrize("reason", ("too old", "one too many", "removed by a worker meanwhile"))
def test_a_restore_never_loses_the_backup_it_puts_back(knowledge, monkeypatch, reason):  # noqa: F811
    """Seen: a backup of 2 October restored on 25 December. The present state is saved first, that save removes what is too old: the file being restored was gone, and nothing was put back."""
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Entry

    made = backup.make(by="admin")["path"]
    old = {"too old": "supagent-knowledge-20260101-010000.zip", "one too many": "supagent-knowledge-20261220-010000-before-restore.zip"}.get(reason, os.path.basename(made))
    os.rename(made, os.path.join(knowledge["dir"], old))
    if reason == "too old":                                    # (the newest one is always kept: another one is newer)
        with open(os.path.join(knowledge["dir"], "supagent-knowledge-20260102-010000.zip"), "wb") as f:
            f.write(b"x")
    if reason == "one too many":
        for i in range(backup.BEFORE_RESTORE):
            with open(os.path.join(knowledge["dir"], f"supagent-knowledge-2026122{i}-020000-before-restore.zip"), "wb") as f:
                f.write(b"x")
    db.session.get(Entry, knowledge["entry"]).content = "changed after the backup"
    db.session.commit()
    if reason == "removed by a worker meanwhile":
        real = backup.make
        monkeypatch.setattr(backup, "make", lambda **k: (os.remove(os.path.join(knowledge["dir"], old)), real(**k))[1])
    out = backup.restore(old, ["catalog"], by="admin")
    db.session.expire_all()
    assert "error" not in out and db.session.get(Entry, knowledge["entry"]).content == "Sales are PAID orders.", out
    assert os.path.exists(os.path.join(knowledge["dir"], old)) is (reason != "removed by a worker meanwhile")      # (it can be put back again)
    assert out["saved_first"] in os.listdir(knowledge["dir"])
