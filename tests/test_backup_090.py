"""0.9: backups of the knowledge and their restore, whole or by part. One zip with a folder per part; no secret in
it; the last backup.keep are kept; a restore replaces the parts asked by the backup's (the others stay), after
saving the present state; a part alone can be put back; the daily one is made at backup.hour."""

from __future__ import annotations

import datetime as dt
import json
import os
import zipfile

import pytest
from test_dictionary_080 import _client
from test_knowledge import world  # noqa: F401


@pytest.fixture()
def knowledge(world, tmp_path):  # noqa: F811
    from superset.extensions import db, security_manager as sm

    from supagent import settings
    from supagent.models import Doc, Entry, Note, Report

    settings.set_value("backup.dir", str(tmp_path))
    alice = sm.find_user(username="alice").id
    doc = Doc(kind="url", title="Wiki", url="https://wiki.example/x", content="How the night goes.", enabled=True, status="ok")
    doc.secret = "s3cr3t-token-of-the-wiki"
    entry = Entry(title="Paid", classification="rule", content="Sales are PAID orders.", enabled=True, version=1)
    note = Note(scope="team", user_id=alice, title="Meeting", text="We agreed on the cut-off.")
    report = Report(user_id=alice, title="Every morning", hour=8, minute=0, days=[], boards=[], language="English")
    db.session.add_all([doc, entry, note, report])
    db.session.commit()
    yield {**world, "doc": doc.id, "entry": entry.id, "note": note.id, "report": report.id, "alice": alice, "dir": str(tmp_path)}
    db.session.rollback()
    for model in (Doc, Note, Report):
        db.session.query(model).delete()
    db.session.query(Entry).filter(Entry.title == "Paid").delete()
    db.session.commit()
    for key in ("backup.dir", "backup.keep"):
        settings.set_value(key, None)


def test_a_backup_holds_every_part_and_no_secret(knowledge):
    from supagent.knowledge import backup

    out = backup.make(reason="test", by="admin")
    assert backup.NAME.match(out["name"]) and os.path.dirname(out["path"]) == knowledge["dir"]
    assert oct(os.stat(out["path"]).st_mode & 0o777) == "0o600"
    parts = out["parts"]
    assert set(parts) == {"catalog", "documents", "notes", "reports", "dictionary", "settings"}
    assert parts["documents"] == {"supagent_doc": 1, "supagent_dash_item": 0} and parts["reports"] == {"supagent_report": 1}
    assert parts["notes"] == {"supagent_note": 1} and parts["catalog"]["supagent_entry"] >= 1
    with zipfile.ZipFile(out["path"]) as z:
        everything = b"".join(z.read(n) for n in z.namelist())
        manifest = json.loads(z.read("manifest.json"))
        assert json.loads(z.read("reports/supagent_report.jsonl"))["owner"] == "alice"
    assert b"s3cr3t-token-of-the-wiki" not in everything and b"How the night goes." in everything
    assert manifest["format"] == 1 and manifest["reason"] == "test" and manifest["parts"] == parts
    listed = backup.listing()
    assert listed[0]["name"] == out["name"] and listed[0]["parts"]["reports"] == 1 and listed[0]["by"] == "admin"
    assert "vectors" in backup.make(vectors=True, tag="x")["parts"]


def test_a_part_is_restored_alone_and_the_present_state_is_saved_first(knowledge):
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Doc, Entry, Note

    name = backup.make(by="admin")["name"]
    entry, note = db.session.get(Entry, knowledge["entry"]), db.session.get(Note, knowledge["note"])
    entry.content = "changed after the backup"
    db.session.delete(note)
    db.session.commit()
    out = backup.restore(name, ["notes"], by="admin")
    assert out["parts"] == {"notes": {"supagent_note": 1}} and "error" not in out
    assert db.session.get(Note, knowledge["note"]).text == "We agreed on the cut-off."           # back, with its id
    assert db.session.get(Entry, knowledge["entry"]).content == "changed after the backup"      # the catalog was not asked
    saved = [f["name"] for f in backup.listing() if "before-restore" in f["name"]]
    assert out["saved_first"] in saved                                                          # a restore can be undone
    out = backup.restore(name, ["catalog", "documents"], by="admin", safety=False)
    db.session.expire_all()
    assert db.session.get(Entry, knowledge["entry"]).content == "Sales are PAID orders."
    assert db.session.get(Doc, knowledge["doc"]).secret == "s3cr3t-token-of-the-wiki"            # kept: it is in no file
    new = Note(scope="team", user_id=knowledge["alice"], title="Next", text="ids go on after a restore")
    db.session.add(new)
    db.session.commit()
    assert new.id > knowledge["note"]


def test_the_rows_of_a_person_go_back_to_that_person(knowledge):
    """On another Superset the same number is somebody else: a report would be sent to them, a private note read by them."""
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import Note, Report

    db.session.add(Note(scope="user", user_id=knowledge["alice"], title="Mine", text="only for me"))
    db.session.commit()
    made = backup.make()
    with zipfile.ZipFile(made["path"]) as z:
        files = {n: z.read(n) for n in z.namelist()}

    def again(change):
        with zipfile.ZipFile(made["path"], "w") as z:
            for n, data in files.items():
                if n.startswith(("notes/", "reports/")):
                    data = b"".join(json.dumps({**json.loads(x), **change}).encode() + b"\n" for x in data.splitlines())
                z.writestr(n, data)
        backup.restore(made["name"], ["notes", "reports"], safety=False)
        db.session.expire_all()
        return sorted((n.title, n.user_id) for n in db.session.query(Note)), [r.user_id for r in db.session.query(Report)]

    alice = knowledge["alice"]
    assert again({"user_id": 987654}) == ([("Meeting", alice), ("Mine", alice)], [alice])        # the name decides
    assert again({"owner": "somebody.else"}) == ([("Meeting", None)], [])                         # not a user here
    assert again({"owner": None}) == ([("Meeting", alice), ("Mine", alice)], [alice])             # a backup without the names: as it was


def test_what_a_restore_refuses(knowledge):
    from supagent.knowledge import backup

    name = backup.make()["name"]
    for bad in ("../../etc/passwd", "supagent-knowledge-20260101-000000.zip", "x.zip", ""):
        with pytest.raises(ValueError):
            backup.path_of(bad)
    with pytest.raises(ValueError, match="not in this backup: vectors"):
        backup.restore(name, ["vectors"], safety=False)
    path = backup.path_of(name)
    later = os.path.join(knowledge["dir"], "supagent-knowledge-20991231-000000.zip")
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(later, "w") as dst:
        for n in src.namelist():
            data = src.read(n)
            if n == "manifest.json":
                data = json.dumps({**json.loads(data), "schema": 99}).encode()
            dst.writestr(n, data)
    with pytest.raises(ValueError, match="later version"):
        backup.restore(os.path.basename(later), safety=False)


def test_the_descriptions_of_the_data_go_back_on_the_objects_of_the_same_name(knowledge):
    from superset.extensions import db

    from supagent.knowledge import backup
    from supagent.models import KObject

    o = db.session.query(KObject).filter(KObject.kind == "field", KObject.name == "NODE").first()
    o.description, o.description_source, o.verified = "the server a run ran on", "curated", True
    db.session.commit()
    oid = o.id
    name = backup.make()["name"]
    o = db.session.get(KObject, oid)
    o.description, o.description_source, o.verified = "wrong", "llm", False
    db.session.commit()
    out = backup.restore(name, ["dictionary"], safety=False)
    o = db.session.get(KObject, oid)
    assert (o.description, o.description_source, o.verified) == ("the server a run ran on", "curated", True)
    assert out["parts"]["dictionary"]["objects"] >= 1
    o.description, o.description_source, o.verified = None, None, False
    db.session.commit()


def test_the_last_ones_are_kept_and_the_daily_one_is_due_once(knowledge):
    from supagent import settings
    from supagent.knowledge import backup

    settings.set_value("backup.keep", 2)
    settings.set_value("backup.keep_days", 0)                # (0.11.0) by number only here (age: test_final_0110)
    for stamp in ("20260101-010000", "20260102-010000", "20260103-010000"):
        with zipfile.ZipFile(os.path.join(knowledge["dir"], f"supagent-knowledge-{stamp}.zip"), "w") as z:
            z.writestr("manifest.json", json.dumps({"format": 1, "parts": {}, "created_at": stamp}))
    assert backup.prune() == ["supagent-knowledge-20260101-010000.zip"]
    assert [f["name"] for f in backup.listing()] == ["supagent-knowledge-20260103-010000.zip", "supagent-knowledge-20260102-010000.zip"]
    settings.set_value("backup.keep_days", None)
    now = dt.datetime(2026, 10, 5, 3, 0)                                             # a Monday, 03:00
    assert backup.due(now)                                                           # none today: due (the hour is 1)
    assert not backup.due(now.replace(hour=0))                                       # not yet the hour
    settings.set_value("backup.days", ["tue"])
    assert not backup.due(now)
    settings.set_value("backup.days", None)
    settings.set_value("backup.enabled", False)
    assert not backup.due(now)
    settings.set_value("backup.enabled", None)
    made = backup.make()["name"]
    today = dt.datetime.strptime(made[len("supagent-knowledge-"):][:15], "%Y%m%d-%H%M%S").replace(hour=23)
    assert not backup.due(today)                                                     # made today: not again


def test_backups_are_runs_and_the_page_lists_downloads_and_restores_them(knowledge, app, monkeypatch):
    from superset.extensions import db

    from supagent import tasks
    from supagent.knowledge import backup
    from supagent.models import Note, Run

    db.session.query(Run).filter(Run.status == "running").update({"status": "done"})
    db.session.commit()
    out = backup.run_backup(reason="cli", by="admin")
    run = db.session.get(Run, out["run"])
    assert (run.kind, run.status) == ("backup", "done") and run.stats["name"] == out["name"]
    assert [s["step"] for s in run.stats["steps"]][:3] == ["catalog", "documents", "notes"] and run.stats["bytes"] > 0
    name = out["name"]
    calls = []
    monkeypatch.setattr(tasks, "dispatch_restore", lambda n, parts, by="": calls.append((n, parts, by)) or "thread")
    monkeypatch.setattr(tasks, "dispatch_backup", lambda by="": calls.append(("backup", by)) or "thread")
    with _client(app, "admin") as c:
        d = c.get("/supagent/admin/api/backups").get_json()
        assert d["backups"][0]["name"] == name and d["directory"] == knowledge["dir"] and "catalog" in d["parts"]
        f = c.get(f"/supagent/admin/api/backups/{name}")
        assert f.status_code == 200 and f.data[:2] == b"PK" and name in f.headers["Content-Disposition"]
        assert c.get("/supagent/admin/api/backups/..%2F..%2Fetc%2Fpasswd").status_code == 404
        assert c.post(f"/supagent/admin/api/backups/{name}/restore", json={"parts": ["nothing"]}).status_code == 400
        r = c.post(f"/supagent/admin/api/backups/{name}/restore", json={"parts": ["notes"]}).get_json()
        assert r == {"started": "thread", "parts": ["notes"]} and calls[-1] == (name, ["notes"], "admin")
        assert c.post("/supagent/admin/api/backups", json={}).get_json() == {"started": "thread"} and calls[-1] == ("backup", "admin")
    with _client(app, "alice") as c:
        assert c.get("/supagent/admin/api/backups").status_code in (302, 401, 403)
        assert c.get(f"/supagent/admin/api/backups/{name}").status_code in (302, 401, 403)
    db.session.query(Note).delete()
    db.session.commit()
    done = backup.run_restore(name, ["notes"], by="admin")
    run = db.session.get(Run, done["run"])
    assert (run.kind, run.status) == ("restore", "done") and db.session.query(Note).count() == 1
    assert [s["step"] for s in run.stats["steps"]] == ["the present state, saved first", "notes"]
    assert run.stats["saved_first"] == run.stats["steps"][0]["file"] and "before-restore" in run.stats["saved_first"]
    db.session.query(Run).filter(Run.kind.in_(("backup", "restore"))).delete(synchronize_session=False)
    db.session.commit()
