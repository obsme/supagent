"""The questions of the whole map, each kind once ("who maintains", "what writes to", "where does it run", "what holds"), two values of one
name told apart by the question, and the pages of what holds the systems: a domain, a team, an environment."""
from __future__ import annotations

import pytest

from test_communities_010910 import PFX, _clean, landscape  # noqa: F401


@pytest.fixture()
def whole(landscape, monkeypatch):  # noqa: F811
    """The same landscape held by a domain and an environment, its audit owned too, a stream's cluster in the environment."""
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge.facets import PART_OF
    from supagent.knowledge.freshness import touch
    from supagent.knowledge.sysmap import worded
    from supagent.models import Facet, Link

    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key: ["server", "environment"] if key == "categories.custom" else real(key))
    v = dict(landscape)
    for cat, name in (("environment", "prod"), ("server", "crew"), ("server", "grp-int"), ("server", "vm-09")):
        f = Facet(facet=cat, value=f"{PFX}-{name}", status="approved", source="admin")
        db.session.add(f)
        db.session.flush()
        v[f"{cat}:{name}"] = f.id
    ref = lambda n: f"facet:{v[n]}"  # noqa: E731
    for a, kind, b in (("desk", PART_OF, "retail"), ("audit", PART_OF, "retail"), ("grp-web", PART_OF, "environment:prod"), ("server:vm-09", PART_OF, "server:grp-int"),
                       ("audit-reader", "runs_on", "server:grp-int"), ("audit-reader", "reads_from", "desk-pg"), ("audit", worded("owned by"), "crew")):
        db.session.add(Link(a_ref=ref(a), b_ref=ref(b), kind=kind, status="approved", source="admin", note="owned by" if b == "crew" else None))
    db.session.commit()
    touch()
    db.session.commit()
    yield v


def _ask(q):
    from supagent.knowledge.communities import overview

    r = overview(q.replace("@", PFX + "-"))
    return r["intent"], {x.replace(PFX + "-", "") for x in r["answer"]}, r["why"]


@pytest.mark.parametrize("question,intent,holds", [
    ("Who owns @desk?", "owner", {"crew"}),
    ("What reads from @desk.created?", "readers", {"audit-reader"}),
    ("What writes to @desk.created?", "writers", {"desk-sync"}),
    ("Where does @audit-reader run?", "placement", {"grp-int"}),
    ("In which environments is @desk?", "environments", {"prod"}),
    ("Which services break if @desk-pg fails?", "impact", {"desk"}),
])
def test_a_question_of_the_map(whole, question, intent, holds):
    got = _ask(question)
    assert got[0] == intent and holds <= got[1] and got[2], got


def test_who_maintains_a_part_is_its_systems_team(whole):
    assert "crew" in _ask("Who owns @desk-api?")[1]


def test_two_values_of_one_name(whole):
    from supagent.knowledge import communities as M
    from supagent.knowledge.brief import _graph

    g = _graph()
    c = M.build(g)
    pair = [whole["crew"], whole["server:crew"]]
    said = M._which(pair, f"What is in the server {PFX}-crew?", "members", g, c)
    assert said == [whole["server:crew"]]
    assert M._which(pair, f"What does {PFX}-crew own?", "owner", g, c) == ([whole["crew"]] if whole["crew"] in c["teams"] else pair)


def test_the_pages_of_what_holds_the_systems(whole):
    from supagent.knowledge import communities as M

    by = {p["title"].replace(PFX + "-", ""): p["content"].replace(PFX + "-", "") for p in M.pages() if PFX in p["title"]}
    domain = by["Domain: retail"]
    assert "Its systems (2)" in domain and "- audit (application, 1 parts, owned by crew)" in domain
    assert "Its places in it (1)" in by["Environment: prod"] and "grp-web" in by["Environment: prod"]
    assert [t for t in by if t.startswith("Team: ")] == ["Team: crew"] and "systems it owns" in by["Team: crew"]
