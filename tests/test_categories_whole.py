"""The categories' own bookkeeping: links kept through a merge, a category renamed or removed with everything that names it, the picture of
the system from what exists now, and the words of an address by what it ships."""
from __future__ import annotations

import pytest

PFX = "zqc"


@pytest.fixture()
def F(ctx):
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import facets
    from supagent.models import Facet, Link, Tag

    def clean():
        db.session.rollback()
        ids = [i for (i,) in db.session.query(Facet.id).filter(Facet.value.like(PFX + "%"))] or [-1]
        refs = [f"facet:{i}" for i in ids]
        db.session.query(Tag).filter(Tag.facet_id.in_(ids)).delete(synchronize_session=False)
        db.session.query(Link).filter(Link.a_ref.in_(refs) | Link.b_ref.in_(refs)).delete(synchronize_session=False)
        db.session.query(Facet).filter(Facet.id.in_(ids)).delete(synchronize_session=False)
        for k in ("categories.custom", "categories.about", "categories.fields"):
            settings.set_value(k, None, by="test")
        db.session.commit()

    clean()
    yield facets
    clean()


def _add(value, facet="component", **kw):
    from superset.extensions import db

    from supagent.models import Facet

    f = Facet(**{"facet": facet, "value": f"{PFX}-{value}", "status": "approved", "source": "admin", **kw})
    db.session.add(f)
    db.session.commit()
    return f.id


def test_a_merge_keeps_every_link_once(F):
    from superset.extensions import db

    from supagent.models import Link

    a, b, c = _add("one"), _add("two"), _add("three")
    assert F.suggest_link(a, a, "calls", "docs") is False and F.suggest_link(b, c, "calls", "docs") is True and F.suggest_link(b, c, "calls", "docs") is False
    db.session.add_all([Link(a_ref=f"facet:{a}", b_ref=f"facet:{c}", kind="calls", status="approved", source="admin", note="over HTTP"),
                        Link(a_ref=f"facet:{a}", b_ref=f"facet:{b}", kind="calls", status="approved", source="admin")])
    db.session.commit()
    F.move_links(a, b)
    db.session.commit()
    left = db.session.query(Link).filter(Link.a_ref == f"facet:{b}").all()
    assert [(x.b_ref, x.status, x.note) for x in left] == [(f"facet:{c}", "approved", "over HTTP")]
    assert F.links_of([f"facet:{c}"]) == [{"a": f"facet:{b}", "b": f"facet:{c}", "kind": "calls"}] and F.links_of([]) == []


def test_a_category_renamed_then_removed_with_all_that_names_it(F):
    from superset.extensions import db

    from supagent import settings
    from supagent.models import Facet

    settings.set_value("categories.custom", ["zqbay"], by="test")
    F.set_about("zqbay", "a bay of the hall", "test")
    i = _add("bay", facet="zqbay")
    other = _add("same", suggested={"same_as": i, "why": "strong"})
    assert F.rename_category("zqbay", "zqbay", "test") == "zqbay"
    for wrong, words in (("x", "2 to 24"), ("component", "exists already")):
        with pytest.raises(ValueError, match=words):
            F.rename_category("zqbay", wrong, "test")
    assert F.rename_category("zqbay", "zqrow", "test") == "zqrow" and F.about()["zqrow"] == "a bay of the hall" and db.session.get(Facet, i).facet == "zqrow"
    with pytest.raises(ValueError, match="no category"):
        F.set_about("zqnone", "x", "test")
    out = F.remove_category("zqrow", "test")
    db.session.expire_all()
    assert out["values"] == 1 and "zqrow" not in F.about() and "zqrow" not in F.editable() and db.session.get(Facet, i) is None and db.session.get(Facet, other).suggested == {"why": "strong"}


def test_the_picture_counts_what_exists_now(F):
    from superset.extensions import db

    from supagent.models import Tag

    i = _add("pic", facet="application")
    for ref in ("family:1:gone_total", "object:999999", "note:999999"):
        db.session.add(Tag(ref=ref, facet_id=i, status="approved"))
    db.session.commit()
    F._LIVE["families"] = (0, None)
    got = next(x for x in F.system_map() if x["id"] == i)
    assert got["tagged"] == 3 and got["items"] == 0 and got["kinds"] == {}
    assert F._live_families() is F._live_families() and set(F.review_counts()) == {"values", "tags", "links", "retire"}


def test_an_address_by_what_it_ships(F):
    e = {"host": "web-01", "port": 9100, "metrics": []}
    say = lambda name, prefix, role, **k: F._endpoint_words({**e, **k}, name, prefix, role)  # noqa: E731
    assert say("node-exporter", "node_*", None) == "The node-exporter of web-01 (port 9100): it ships the node_* metrics." and say(None, None, None) == "A component on web-01 (port 9100)."
    assert "probed by" in say("blackbox", "probe_*", "probe") and say("loki", "loki_*", "own").startswith("loki on web-01") and say(None, None, None, url="https://x") == "An address."
    assert say("blackbox", "probe_*", "probe", url="https://x").startswith("An address probed by") and F._words_0118({**e, "url": "https://x"}) is None and "web-01" in F._words_0118(e)
    assert F._ensure("component", " ", "proposed", "data") is None
