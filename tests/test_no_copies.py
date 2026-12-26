"""No copies in the team's knowledge: a memory written again is the same memory (brought back if it was
disabled, when a person writes it; a disabled one learned again from a chat stays refused); admins and
owners really delete one; the copies made before are merged at init; the catalog refuses a second entry
of the same title, or of the same classification and content."""

from __future__ import annotations

import pytest

from test_knowledge import world  # noqa: F401  (the fixture)


@pytest.fixture()
def clean(world):
    from superset.extensions import db

    from supagent.knowledge.catalog import invalidate
    from supagent.models import Entry, EntryVersion

    for model in (EntryVersion, Entry):
        db.session.query(model).delete()
    db.session.commit()
    invalidate()
    yield world
    for model in (EntryVersion, Entry):
        db.session.query(model).delete()
    db.session.commit()


def test_the_catalog_refuses_a_second_entry_of_the_same_title_or_content(clean):
    from supagent.knowledge.catalog import CatalogError, save_entry

    e = save_entry({"title": "No UAT", "classification": "rule", "content": "Exclude UAT unless asked."}, by="admin")
    with pytest.raises(CatalogError, match="already named 'No UAT'"):
        save_entry({"title": "no uat ", "classification": "rule", "content": "Something else."}, by="admin")
    with pytest.raises(CatalogError, match="already says exactly this"):
        save_entry({"title": "UAT rule", "classification": "rule", "content": "exclude  UAT unless asked."}, by="admin")
    other = save_entry({"title": "Minutes", "classification": "rule", "content": "Durations in minutes."}, by="admin")
    with pytest.raises(CatalogError, match="already named"):
        save_entry({"title": "No UAT", "classification": "rule", "content": "Durations in minutes."}, by="admin",
                   entry_id=other.id)                                          # renamed onto another one
    save_entry({"title": "No UAT", "classification": "rule", "content": "Exclude UAT unless the question asks."},
               by="admin", entry_id=e.id)                                      # its own title: fine


