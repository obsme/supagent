"""How sure the map is, and why (light/evidence.py): a label or a field judged by the names it shares, a link by the sorts of
proof that agree. A known false link (the visitors' computers of a web log, called HOST as the servers are) is marked down
everywhere it is told: map, chat, documentation, other programs."""
from __future__ import annotations

import time

import pytest

from test_map_0140 import HOSTS, H, acting, world  # noqa: F401

LAPTOPS = [f"laptop-{i}" for i in range(30)]


def proofs(*holders):
    from supagent.light import entities as E
    from supagent.light import evidence as V

    got = E._kinds(list(holders))
    for k in got:
        V.of_holders(k, E.plain_name)
    return {h.name + (f"@{h.parent}" if h.parent else ""): h.proof and (h.proof.level, h.proof.why) for k in got for h in k.holders}


def test_a_field_is_judged_by_the_names_it_shares(ctx):
    got = proofs(H("field", "NODE", HOSTS, "jobs"), H("label", "instance", [h + ":9100" for h in HOSTS]), H("field", "HOST", LAPTOPS, "web"), H("field", "SERVER", HOSTS[:2], "few"))
    assert got["NODE@jobs"] == got["instance"] == ("sure", "40 of 40 names in common with the other sources") and got["SERVER@few"][0] == "likely"
    assert got["HOST@web"] == ("weak", "put here by its name, no value in common was read")
    assert proofs(H("field", "POOL", ["P1", "P2"], "x")) == {"POOL@x": None}                                   # one source: nothing to compare


def test_values_that_say_nothing_prove_nothing(ctx):
    from supagent.light import entities as E

    a, b = E._names(["unknown", "default", "other", "srv-1"]), E._names(["unknown", "default", "other", "laptop-7"])
    assert not E.same(a, b)
    got = proofs(H("field", "NODE", ["unknown", "default", "srv-1", "srv-2"], "a"), H("field", "HOST", ["unknown", "default", "pc-1", "pc-2"], "b"))
    assert got["NODE@a"] == ("likely", "the only source of these names") and got["HOST@b"][0] == "weak"


def test_the_same_name_with_other_values_is_likely_and_a_cut_list_is_not_held_against_it(ctx):
    got = proofs(H("field", "APPLICATION", ["ALPHA", "BETA"], "a"), H("field", "APPLICATION", ["GAMMA", "DELTA"], "b"))
    assert got["APPLICATION@a"] == ("likely", "the same name as elsewhere, with values of its own")
    cut = H("label", "node", HOSTS[:20])
    cut.total = 5000
    got = proofs(cut, H("field", "SERVER", HOSTS[18:] + [f"db-{i}" for i in range(9)], "x"))
    assert got["SERVER@x"][0] == "likely" and got["SERVER@x"][1].startswith("2 of 20 names in common")
    none = H("field", "NODE", [], "y")
    none.total = 40
    assert proofs(H("label", "instance", HOSTS), none)["NODE@y"] == ("weak", "put here by its name, its values are not known yet")


@pytest.mark.parametrize("name, family", [("logs-shop-2026.09.24", "logs-shop"), ("logs-shop-*", "logs-shop"), ("jobs", "jobs"), ("metrics-000012", "metrics"), ("*", "*"), ("app-v2", "app-v2")])
def test_the_indices_of_each_day_are_one(ctx, name, family):
    from supagent.light import evidence as V

    assert V.index_family(name) == family and V.metric_family("node_load1") == V.metric_family("node:cpu:avg") == "node"


def test_a_link_by_the_sorts_of_proof_that_agree(ctx):
    from supagent.light import entities as E
    from supagent.light import evidence as V

    def tie(indices=(), families=(), panels=0, pages=0):
        p = V.of_tie(E.Tie("a", "b", indices=set(indices), families=set(families)), panels, pages)
        return p.level, p.why

    assert tie(["jobs"]) == ("likely", "seen together in 1 index") and tie(families=["node"] * 1) == ("likely", "seen together in the metrics of 1 exporter")
    assert tie(["jobs"], ["node", "app"], 4, 2) == ("sure", "seen together in 2 indices, in the metrics of 2 exporters, on 4 panels and in 2 pages".replace("2 indices", "1 index"))
    assert tie(["a", "b", "c"])[0] == "sure" and tie(["a"], pages=1)[0] == "sure"
    assert tie(panels=9, pages=9)[0] == "weak"                                                                 # nothing read holds both
    p = V.of_tie(E.Tie("a", "b", indices={"x", "y"}), 1, 0)
    assert p.said(True) == "sûr : vus ensemble dans 2 index et sur 1 panneau" and p.to_json()["word"] == "sure"


@pytest.fixture()
def web(world):  # noqa: F811
    """A web log with the computers of its visitors, called HOST; a page of the team that names a pool and a server."""
    from superset.extensions import db

    from supagent.light import entities as E
    from supagent.models import Chunk, KObject

    def add(kind, name, parent=None, **stats):
        db.session.add(KObject(source_id=world["source"], kind=kind, name=name, parent=parent, stats=stats))

    add("index", "web", time_field="@timestamp", docs=500)
    for f, v in (("HOST", LAPTOPS), ("CUSTOMER", ["acme-1", "globex-2", "initech-3"])):
        add("field", f, "web", values=v, cardinality=len(v))
    db.session.add(Chunk(ref="note:9901#1", kind="teamnote", title="Pools", scope="team", text="POOL_03 is served by srv-003 and SRV-004; payments use it."))
    db.session.add(Chunk(ref="note:9902#1", kind="teamnote", title="Pools", scope="team", text="POOL_03 again, unknown reasons."))
    db.session.commit()
    world["rows"].update({("web", "CUSTOMER"): [("acme-1", 9.0)], ("web", "HOST"): [("laptop-3", 9.0)]})
    E._STATE.update(atlas=None, checked=0.0)
    yield E
    db.session.rollback()
    db.session.query(Chunk).filter(Chunk.ref.in_(("note:9901#1", "note:9902#1"))).delete(synchronize_session=False)
    db.session.commit()


def test_a_false_link_is_marked_down_everywhere(web, monkeypatch):
    from supagent.light import docs, linked

    at = web.atlas()
    tie = at.ties[("customers", "servers")]
    assert tie.proof.level == "weak" and web.words_of(at.kinds["customers"], at.kinds["servers"], tie.via[0].role) == ("go with", "go with")
    with acting():
        d = web.overview("admin")
        by = {(x["a"], x["b"]): x for x in d["links"]}
        assert by[("customers", "servers")]["proof"]["level"] == "weak" and d["links"][-1]["b"] == "servers"
        assert next(k for k in d["kinds"] if k["kind"] == "servers")["total"] == 40 and "Servers (40, 30 more to confirm)" in d["text"]
        kind = web.about("servers", "admin")
        assert kind["total"] == 40 and kind["doubt"] == 30 and [i["name"] for i in kind["items"] if i.get("doubt")] == sorted(LAPTOPS) and "30 more to confirm" in kind["text"]
        assert "Customers go with servers [to confirm: only where one of the two is known by its name alone]" in d["text"]
        one = web.about("customers/acme-1", "admin")
        assert one["groups"][0]["proof"]["word"] == "to confirm" and "[to confirm:" in one["text"]
        pc = web.about("servers/laptop-3", "admin")
        assert pc["proof"] == {"level": "weak", "word": "to confirm", "why": "known by the name of its field only, HOST"} and "To confirm: known by" in pc["text"]
        assert "field HOST of web (to confirm)" in web.about("servers", "admin")["held"][-1]
        text = docs.markdown(docs.book("admin")[0], "T")
        assert "field `HOST` of `web`: put here by its name, no value in common was read" in text and "to confirm: only where one of the two" in text and "**40** in all: srv-000" in text and "(30 more to confirm)" in text
        said = linked.answer("Which customers use laptop-3?", "admin", False)[0]
        assert "(to confirm: only where" in said, said
        assert "(à confirmer : seulement là où" in linked.answer("Quels clients utilisent laptop-3 ?", "admin", True)[0]


def test_a_true_link_says_its_proofs_and_the_pages_count(web):
    from supagent.light import linked

    at = web.atlas()
    assert at.pages["pool_03"] == 2 and at.pages["srv-003"] == at.pages["srv-004"] == 1 and "unknown" not in at.pages
    p = at.ties[("pools", "servers")].proof
    assert (p.level, p.why) == ("sure", "seen together in 1 index and in 1 page")
    assert at.ties[("applications", "servers")].proof.level == "likely"                                         # one index says it
    with acting():
        one = web.about("pools/POOL_03", "admin")
        assert one["proof"]["level"] == "sure" and one["proof"]["why"] == "known in the metrics (label pool), in 1 index and in 2 pages"
        assert "Runs on servers: 40 of 40, shared by all (index jobs, last 24 hours) [sure]" in one["text"], one["text"]      # (the laptops are not of them)
        said = linked.answer("Which servers does POOL_03 run on?", "admin", False)[0]
        assert "Sure: seen together in 1 index and in 1 page" in said, said
        assert "Sûr : vus ensemble dans 1 index et dans 1 page" in linked.answer("Sur quels serveurs tourne POOL_03 ?", "admin", True)[0]


def test_as_much_with_each_says_no_share(web, world):  # noqa: F811
    from supagent.light import linked

    world["rows"][("jobs", "NODE")] = [(h, 2.0) for h in HOSTS[:20]]
    with acting():
        assert "Runs on servers: srv-000, srv-001, srv-002, srv-003, srv-004 and 15 more, evenly (index" in web.about("pools/POOL_03", "admin")["text"]
        said = linked.answer("Which servers does POOL_03 run on?", "admin", False)[0]
        assert "srv-007" in said and "%" not in said and "more, evenly" in said


def test_the_pages_never_hold_the_map(web, monkeypatch):
    from supagent.light import evidence as V

    from supagent.light import texts as T

    def broken(*_a):
        raise RuntimeError("the database is away")
    T._STATE["texts"] = None
    monkeypatch.setattr(T, "read", broken)
    assert V.mentions(web.atlas().kinds.values(), web.bare) == ({}, {}) and V.mentions([], web.bare) == ({}, {})
    T._STATE["texts"] = None


def test_thousands_of_things_are_judged_at_once(ctx):
    from supagent.light import entities as E
    from supagent.light import evidence as V

    pods = [f"pod-{i:05d}" for i in range(20_000)]
    got = E._kinds([H("label", "pod", pods)] + [H("field", "POD", pods[i::7], f"logs{i}") for i in range(7)])
    t0 = time.time()
    V.of_holders(got[0], E.plain_name)
    assert {h.proof.level for h in got[0].holders} == {"sure"} and time.time() - t0 < 1.5
