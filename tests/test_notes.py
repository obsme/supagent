"""Notes (0.7): any user writes one in a few seconds, for the team or for themselves; the team reads the team's,
nobody else a personal one (not even an admin); its author changes or deletes it, an admin a team one (pin, make
a catalog entry of it); "/note ..." and "/mynote ..." save one without the LLM; the list pages and searches; the
agent finds a note with its author and day, marked not verified, and never takes it as the source of a query's
condition."""

from __future__ import annotations

import pytest

from conftest import login

API = "/supagent/api/notes"


@pytest.fixture()
def clean(app):
    yield
    with app.app_context():
        from superset.extensions import db

        from supagent.models import Chunk, Entry, Note

        db.session.query(Note).delete()
        db.session.query(Chunk).filter(Chunk.ref.like("note:%")).delete(synchronize_session=False)
        db.session.query(Entry).filter(Entry.category == "Team notes").delete(synchronize_session=False)
        db.session.commit()
        db.session.remove()


def _client(app, user):
    c = app.test_client()
    login(c, user)
    return c


def test_a_team_note_for_everyone_a_personal_one_for_its_author(app, clean):
    alice, bob, admin = _client(app, "alice"), _client(app, "bob"), _client(app, "admin")
    r = alice.post(API, json={"text": "Pricing weekly\nThe FX surface is rebuilt at 07:00 from now on.",
                              "tags": "pricing, Meeting", "meeting_on": "2026-09-30"}).get_json()
    team = r["note"]
    assert team["title"] == "Pricing weekly" and team["tags"] == ["pricing", "meeting"] and team["scope"] == "team"
    assert team["day"] == "2026-09-30" and team["author"] == "alice Test" and team["mine"] and team["can_change"]
    mine = alice.post(API, json={"text": "Call the ledger team about the late export", "scope": "user"}).get_json()["note"]
    seen = {n["id"]: n for n in bob.get(API).get_json()["notes"]}
    assert team["id"] in seen and mine["id"] not in seen                  # the team's, never someone's own
    assert not seen[team["id"]]["can_change"] and not seen[team["id"]]["mine"]
    assert mine["id"] not in {n["id"] for n in admin.get(API).get_json()["notes"]}     # not even an admin's
    assert {n["id"] for n in alice.get(API + "?mine=1").get_json()["notes"]} == {team["id"], mine["id"]}
    nobody = app.test_client()
    login(nobody, "nobody")                                              # no AI Agent role
    assert nobody.get(API).status_code in (401, 403)
    assert nobody.post(API, json={"text": "x"}).status_code in (401, 403)


def test_its_author_changes_it_an_admin_a_team_one(app, clean):
    alice, bob, admin = _client(app, "alice"), _client(app, "bob"), _client(app, "admin")
    team = alice.post(API, json={"text": "Batch freeze on Friday 17:00"}).get_json()["note"]
    mine = alice.post(API, json={"text": "My own reminder", "scope": "user"}).get_json()["note"]
    assert bob.post(f"{API}/{team['id']}", json={"text": "changed by bob"}).status_code == 404
    assert bob.delete(f"{API}/{team['id']}").status_code == 404
    assert admin.post(f"{API}/{mine['id']}", json={"text": "an admin's change"}).status_code == 404
    r = admin.post(f"{API}/{team['id']}", json={"text": "Batch freeze on Friday 18:00", "pinned": True}).get_json()
    assert r["note"]["text"] == "Batch freeze on Friday 18:00" and r["note"]["pinned"] and r["note"]["updated_by"] == "admin"
    r = alice.post(f"{API}/{team['id']}", json={"pinned": False, "title": "Freeze"}).get_json()
    assert r["note"]["pinned"] and r["note"]["title"] == "Freeze"        # pinned: an admin's (her title kept)
    first = bob.get(API).get_json()["notes"][0]
    assert first["id"] == team["id"]                                     # pinned first
    assert alice.delete(f"{API}/{mine['id']}").get_json() == {"deleted": mine["id"]}
    assert alice.post(f"{API}/{team['id']}", json={"text": "  "}).status_code == 400


def test_the_list_pages_and_finds_every_word(app, clean):
    alice = _client(app, "alice")
    for i in range(25):
        alice.post(API, json={"text": f"Daily stand-up {i}: " + ("ledger export late" if i % 5 == 0 else "nothing new")})
    d = alice.get(API + "?limit=10&offset=10").get_json()
    assert d["total"] == 25 and len(d["notes"]) == 10 and d["offset"] == 10 and "catalog" not in d
    d = alice.get(API + "?q=ledger%20late").get_json()
    assert d["total"] == 5 and all("ledger export late" in n["text"] for n in d["notes"])
    assert alice.get(API + "?q=ledger%20payroll").get_json()["total"] == 0          # every word
    assert alice.get(API + "?limit=x").status_code == 400


def test_the_same_note_twice_is_one_and_limits_are_said(app, clean):
    alice = _client(app, "alice")
    a = alice.post(API, json={"text": "Q3 close moved to 3 October"}).get_json()["note"]
    b = alice.post(API, json={"text": "Q3 close moved to 3 October"}).get_json()["note"]
    assert a["id"] == b["id"]                                            # a double click
    assert "empty" in alice.post(API, json={"text": "   "}).get_json()["error"]
    assert "at most" in alice.post(API, json={"text": "x" * 50_001}).get_json()["error"]
    assert alice.post(API, json={"text": "x", "scope": "everyone"}).status_code == 400
    assert alice.post(API, json={"text": "x", "meeting_on": "30/09"}).status_code == 400


def test_an_admin_makes_a_catalog_entry_of_a_team_note(app, clean):
    alice, bob, admin = _client(app, "alice"), _client(app, "bob"), _client(app, "admin")
    team = alice.post(API, json={"text": "Unexplained PnL above 5% is investigated the same day.",
                                 "meeting_on": "2026-09-29"}).get_json()["note"]
    mine = alice.post(API, json={"text": "Personal", "scope": "user"}).get_json()["note"]
    assert bob.post(f"{API}/{team['id']}/promote").status_code == 404          # an admin's (404: nothing said)
    r = admin.post(f"{API}/{team['id']}/promote").get_json()
    assert r["note"]["entry_id"] == r["entry_id"]
    assert admin.post(f"{API}/{mine['id']}/promote").status_code == 404           # a personal note: never
    with app.app_context():
        from superset.extensions import db

        from supagent.models import Entry

        e = db.session.get(Entry, r["entry_id"])
        assert e.classification == "guide" and e.category == "Team notes" and e.updated_by == "admin"
        assert e.content.endswith("(From the note of alice Test of 2026-09-29.)")
        db.session.remove()
    d = bob.get(API + "?q=unexplained").get_json()
    assert [c["id"] for c in d["catalog"]] == [r["entry_id"]]            # read with the team's notes, verified


def test_the_chat_reads_the_notes_and_the_guides(app, clean):
    """(0.19.0) A note was found by the search of the dictionary only: the chat looked for a kind of pieces that no longer exists."""
    from superset.extensions import db

    from supagent.knowledge.index import sync
    from supagent.light import pages
    from supagent.models import Entry
    from supagent.security import acting_as

    alice, bob = _client(app, "alice"), _client(app, "bob")
    alice.post(API, json={"text": "ROBOT_77 is stopped until Friday, the belt is changed.", "scope": "team"})
    alice.post(API, json={"text": "ROBOT_77: ask Paul for the key of the cabinet.", "scope": "user"})
    bob.post(API, json={"text": "ROBOT_77: my badge does not open its room.", "scope": "user"})
    with app.app_context():
        e = Entry(title="Restart a robot", classification="guide", category="Ops", content="ROBOT_78 is restarted from the console of the hall.", fmt="text", enabled=True)
        db.session.add(e)
        db.session.commit()
        sync(("note:", "entry:"))
        try:
            with acting_as("alice"):
                mine = pages.find(["ROBOT_77"], [], own=True)
                assert {p.text.split(",")[0].split(":")[-1].strip()[:20] for p in mine} == {"ROBOT_77 is stopped ", "ask Paul for the key"}
                assert any(p.title.startswith("Team note by ") and "(not verified)" in p.title for p in mine), [p.title for p in mine]
                assert [p.text[:19] for p in pages.find(["ROBOT_77"], [])] == ["ROBOT_77 is stopped"]        # what several people are shown: the team's only
                assert pages.find(["ROBOT_78"], [])[0].title.startswith("Restart a robot")
            with acting_as("admin"):
                assert [p.text[:19] for p in pages.find(["ROBOT_77"], [], own=True)] == ["ROBOT_77 is stopped"]        # nobody else's own note
        finally:
            db.session.delete(e)
            db.session.commit()
            sync(("entry:",))
