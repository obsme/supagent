"""(0.16.1) The map corrected by hand, all the way: a name changed, a thing or a link deleted, a node added and moved, one Save for a
whole form; what is said holds after the next learning, and teaches it. The first map of a process never holds a page. Invented names."""
from __future__ import annotations

import time

import pytest
from test_map_0140 import H, acting, keep, world  # noqa: F401  (the played system)
from test_map_by_hand_0160 import about, groups, hand, home  # noqa: F401

from conftest import login


# ---- a place said by hand holds
def test_a_node_added_by_hand_can_be_moved_and_deleted(hand):  # noqa: F811
    hand("add", kind="servers", names="NODE-900")
    hand("place", refs=["servers/NODE-900"], kind="components", why="it is software")
    d = about("servers/NODE-900")
    assert d is not None and d["kind_ref"] == "components" and "it is software" in d["proof"]["why"], d and d["kind_ref"]
    assert about("servers")["total"] == 40
    hand("place", refs=["components/NODE-900"], hide=True)
    assert about("components/NODE-900") is None and about("servers/NODE-900") is None


def test_a_name_that_was_moved_or_deleted_is_added_back(hand):  # noqa: F811
    hand("place", refs=["servers/srv-001"], kind="components")
    got = hand("add", kind="servers", names="srv-001")
    assert "srv-001" in got["said"] and about("servers/srv-001")["kind_ref"] == "servers" and about("servers")["total"] == 40
    hand("place", refs=["servers/srv-002"], hide=True)
    hand("add", kind="servers", names="srv-002")
    assert about("servers/srv-002")["kind_ref"] == "servers" and about("servers")["total"] == 40
    hand("like", kind="servers", like="srv-00*", to="containers")
    hand("add", kind="servers", names="srv-003")              # this one, whatever the pattern says
    assert about("servers/srv-003")["kind_ref"] == "servers" and about("containers")["total"] == 7


def test_a_machine_added_among_something_else_is_moved_there(hand):  # noqa: F811
    """A name is a machine's or it is not: added as a component, a server is no more a server. An application and its service may share a name."""
    got = hand("add", kind="components", names="srv-004")
    assert got["said"] == "srv-004: components, no more servers" and about("servers")["total"] == 39 and about("components/srv-004")["ref"] == "components/srv-004"
    hand("add", kind="services", names="ALPHA")
    assert about("services/ALPHA")["kind_ref"] == "services" and about("applications/ALPHA")["kind_ref"] == "applications"


def test_a_correction_holds_when_the_learning_sorts_the_name_elsewhere(ctx):
    """components/x was said to be an application; since, git declares x a server: what the person said is not lost."""
    from supagent.light import edits
    from supagent.light import entities as E

    said = {"components/web-7": {"kind": "applications", "by": "alice"}, "components/web-8": {"hide": True}, "components/web-9": {"kind": "applications", "beside": ["servers"]}}
    at = E.Atlas()
    kinds = [E.Kind("servers", "Servers", 4, values={"web-7": "web-7", "web-8": "web-8", "web-9": "web-9"}, known=True), E.Kind("components", "Components", 2, values={"db-1": "db-1"}, known=True)]
    edits.on_kinds(edits.Edits(names=said), at, kinds)
    by = {k.key: set(k.values) for k in kinds}
    assert by["applications"] == {"web-7"} and by["servers"] == {"web-9"}, by      # (web-9 was among the servers too when it was said: that one stays)
    assert at.gone[("servers", "web-8")] == ""


# ---- what is said teaches
def test_what_is_written_like_added_nodes_is_asked_never_moved(ctx):
    from supagent.light import edits, sorting

    others = [f"zz{i}app0{i % 10}" for i in range(4, 104)]
    said = {f"servers/zz{i}app0{i}": {"added": True, "by": "alice"} for i in (1, 2, 3)}
    h = H("label", "application", [*others, "SHOP", "PAY"])
    out = sorting.sort([h, H("label", "instance", ["db-1", "db-2"])], edits.Edits(names=said))
    assert not out.moved and not out.follow and len(h.values) == 102
    assert [(x["from"], x["to"], len(x["names"]) > 5) for x in out.asks] == [("applications", "servers", True)] and "alice" in out.asks[0]["why"]


def test_five_corrections_do_not_move_the_thirty_five_others(ctx):
    """Servers known by one label only: 0.16.0 moved them all behind the person's back."""
    from supagent.light import edits, sorting

    names = [f"ab{i:03d}" for i in range(100, 140)]
    said = {f"servers/{n}": {"kind": "components", "by": "alice"} for n in names[:5]}
    h = H("label", "instance", names)
    out = sorting.sort([h], edits.Edits(names=said))
    assert not out.follow and not out.moved and len(h.values) == 40 and [len(x["names"]) for x in out.asks] == [35]
    # six of seven, as before: the seventh follows, and it is said
    h = H("label", "instance", names[:7])
    out = sorting.sort([h], edits.Edits(names={f"servers/{n}": {"kind": "components", "by": "alice"} for n in names[:6]}))
    assert [x["names"] for x in out.follow] == [[names[6]]] and out.counts()["learned_from_your_corrections"].startswith("1 more components, written like ab100, ab101 and 4 more, said by alice")


def test_a_correction_teaches_the_very_kind_that_was_said(ctx):
    from supagent.light import edits, sorting

    names = ["kafka_exporter", "node_exporter", "redis_exporter", "SHOP", "PAY"]
    said = {f"applications/{n}": {"kind": "components", "by": "alice"} for n in names[:2]}
    h = H("label", "application", names)
    out = sorting.sort([h], edits.Edits(names=said))
    assert out.moved["Components"][0][0] == "redis_exporter" and set(h.values) == {"kafka_exporter", "node_exporter", "shop", "pay"}
    why = out.verdicts["redis_exporter"].proof
    assert why.level == "likely" and "kafka_exporter" in why.why and "alice" in why.why
    # one alone moves nothing; another person's word on one of them, or a third that stays, and it is no rule any more
    for less in (dict(list(said.items())[:1]), {**said, "applications/redis_exporter": {"kind": "applications"}}, {**said, "applications/pay_exporter": {"kind": "applications"}}):
        h = H("label", "application", [*names, "pay_exporter"])
        assert "Components" not in sorting.sort([h], edits.Edits(names=less)).moved


def test_many_names_are_never_moved_on_two_examples_but_asked(hand):  # noqa: F811
    """Two of forty servers said to be components: the thirty-eight others stay, and one question is asked, once."""
    from supagent.light import edits
    from supagent.light import entities as E

    got = hand("place", refs=["servers/srv-001"], kind="components")
    assert "ask" not in got and "followed" not in got
    got = hand("place", refs=["servers/srv-002"], kind="components")
    assert about("servers")["total"] == 38 and got["ask"]["said"] == "38 others written the same way (srv-000, srv-003, srv-004\u2026): components too", got
    with acting():
        asks = E.atlas().what.asks
    assert len(asks) == 1 and "srv-001, srv-002, said by admin" in asks[0]["why"]
    hand("answer", kind="servers", mark=got["ask"]["mark"])
    with acting():
        assert not E.atlas().what.asks
        assert any("1 question answered no" in r["text"] for r in edits.listed(edits.current(), E.atlas()))
    with pytest.raises(edits.Refused, match="not asked any more"):
        hand("answer", kind="servers", mark=got["ask"]["mark"], yes=True)


def test_a_word_that_all_of_them_share_moves_none(ctx):
    """srv-a-1 and srv-a-2 are no servers: srv-x, whose first word is theirs too, stays with the thirty others."""
    from supagent.light import edits, sorting

    names = [f"srv-a-{i}" for i in range(30)] + ["srv-x"]
    said = {f"servers/srv-a-{i}": {"kind": "components", "by": "alice"} for i in (1, 2)}
    out = sorting.sort([H("label", "instance", names)], edits.Edits(names=said))
    assert not out.follow and [(len(x["names"]), x["mark"][:4]) for x in out.asks] == [(28, "form")]


def test_a_question_answered_yes_moves_them_all(hand):  # noqa: F811
    hand("place", refs=["servers/srv-001", "servers/srv-002"], kind="components")
    from supagent.light import entities as E

    with acting():
        mark = E.atlas().what.asks[0]["mark"]
    said = hand("answer", kind="servers", mark=mark, yes=True)["said"]
    assert said.startswith("srv-000, srv-003, srv-004 and 35 more: components") and about("components/srv-020")["proof"]["level"] == "hand"


def test_added_nodes_ask_for_what_is_written_like_them_in_another_kind(ctx):
    from supagent.light import edits, sorting

    said = {f"services/svc_{x}": {"added": True, "as": f"svc_{x}", "by": "alice"} for x in ("pay", "card")}
    out = sorting.sort([H("label", "application", ["svc_mail", "svc_stock", "SHOP"])], edits.Edits(names=said))
    assert not out.moved and [(x["from"], x["to"], x["names"]) for x in out.asks] == [("applications", "services", ["svc_mail", "svc_stock"])]
    assert out.asks[0]["said"] == "2 others whose first word is \u201csvc\u201d (svc_mail, svc_stock): services too"


# ---- a name changed
def test_a_thing_is_called_as_people_call_it_and_the_data_keep_their_name(hand):  # noqa: F811
    from supagent.light import edits
    from supagent.light import entities as E
    from supagent.light import linked
    from supagent.light import mcp as M

    before = {k: v for k, v in groups(about("servers/srv-001")).items()}
    got = hand("rename", ref="servers/srv-001", title="Web front")
    assert got["said"] == "srv-001 is now called Web front" and got["ref"] == "servers/srv-001"
    d = about("servers/srv-001")
    assert (d["title"], d["in_data"], d["ref"]) == ("Web front", "srv-001", "servers/srv-001") and groups(d) == before      # its links are read by the data's name
    assert "Its name in the data, for every query: srv-001" in d["text"]
    assert about("servers/Web front")["ref"] == "servers/srv-001"
    # everywhere: the list of its kind, its neighbours' boxes, the search by both names, the chat, the other programs, the documentation
    first = about("servers")["items"][0]
    assert (first["name"], first["ref"], first["in_data"]) == ("Web front", "servers/srv-001", "srv-001")
    with acting():
        pool = E.about(next(i["ref"] for g in d["groups"] for i in g["items"] if i["ref"].startswith("pools/")), "admin")
        rows = [i for g in pool["groups"] for i in g["items"] if i["ref"] == "servers/srv-001"]
        assert all(i["name"] == "Web front" for i in rows)
        assert E.find("web fr", "admin")[0] == {"name": "Web front", "ref": "servers/srv-001", "in_data": "srv-001", "kind": "Servers, srv-001 in the data"}
        assert E.find("srv-001", "admin")[0]["name"] == "Web front"
        assert "srv-001" in M.describe("admin", "Web front") and "Web front" in M.describe("admin", "srv-001")
        assert linked.things_of("what does Web front run?", E.Viewer("admin")) == ["servers/srv-001"] or "servers/srv-001" in str(linked.by_name("what does Web front run?", "admin")) or "srv-001" in linked.by_name("what does Web front run?", "admin")[0]
        assert [r["text"] for r in edits.listed(edits.current(), E.atlas())] == ["Web front: in the data srv-001"]
    for title, why in (("srv-002", "already one of the servers"), ("", "Write its new name"), ("Web front", "already called")):
        with pytest.raises(edits.Refused, match=why):
            hand("rename", ref="servers/srv-001", title=title)
    hand("describe", ref="servers/srv-003", also=["old-three"])
    with pytest.raises(edits.Refused, match="already another name of srv-003"):
        hand("rename", ref="servers/srv-001", title="old-three")
    hand("rename", ref="servers/srv-001", title="srv-001")
    assert "in_data" not in about("servers/srv-001")


def test_a_name_changed_follows_the_thing_to_another_kind(hand):  # noqa: F811
    hand("rename", ref="servers/srv-001", title="Balancer")
    hand("place", refs=["servers/srv-001"], kind="components")
    d = about("components/srv-001")
    assert d["title"] == "Balancer" and about("servers/srv-001")["ref"] == "components/srv-001" and home()["kinds"]


# ---- deleted
def test_a_thing_is_deleted_and_the_page_goes_to_its_kind(hand):  # noqa: F811
    from supagent.light import edits

    got = hand("delete", refs=["servers/srv-001"])
    assert got["ref"] == "servers" and got["said"] == "srv-001: not on the map" and about("servers/srv-001") is None and about("servers")["total"] == 39
    with acting():
        edits.restore(got["version"] - 1, "admin", got["version"])
    assert about("servers/srv-001")["title"] == "srv-001"
    assert hand("delete", refs=["servers/srv-001", "servers/srv-002"])["said"] == "srv-001, srv-002: not on the map" and about("servers")["total"] == 38


def test_a_whole_kind_is_deleted(hand):  # noqa: F811
    from supagent.light import edits

    got = hand("delete", refs=["pools"])
    assert got["ref"] == "" and about("pools") is None and "pools" not in {k["kind"] for k in home()["kinds"]}
    hand("add", kind="pools", names="POOL_99")               # one is added: the kind is there again
    assert about("pools/POOL_99")["kind"] == about("pools")["title"]
    hand("new_kind", title="Sites", names="Paris")
    hand("delete", refs=["sites"])
    assert about("sites") is None and "sites" not in edits.current(True).kinds


def test_the_links_the_data_show_are_deleted_one_or_all(hand):  # noqa: F811
    d = about("servers/srv-001")
    g = next(g for g in d["groups"] if g["kind"] == "applications")
    hand("link", a="servers/srv-001", b=g["items"][0]["ref"], hide=True)
    left = [i["ref"] for x in about("servers/srv-001")["groups"] if x["kind"] == "applications" for i in x["items"]]
    assert g["items"][0]["ref"] not in left
    said = hand("link", a="servers/srv-001", b="applications", hide=True)["said"]
    assert said == "srv-001 and Applications: no link" and not [x for x in about("servers/srv-001")["groups"] if x["kind"] == "applications"]
    other = about(g["items"][-1]["ref"])                      # read from the other side too, and only that server
    names = [i["ref"] for x in other["groups"] if x["kind"] == "servers" for i in x["items"]]
    assert "servers/srv-001" not in names
    assert any(x["kind"] == "applications" for x in about("servers/srv-002")["groups"])


# ---- one Save
def test_a_whole_form_is_saved_at_once(hand):  # noqa: F811
    from supagent.light import edits

    d = about("servers/srv-001")
    got = hand("thing", ref=d["ref"], seen=None, title="Balancer", kind="components", why="it is software", about="Shares the requests", also=["lb"], fields=[["Owner", "Web team"]],
               links=[{"b": "applications/ALPHA", "says": "belongs to", "why": "since May"}, {"new": {"kind": "teams", "name": "Web team"}, "says": "belongs to"}])
    assert got["ref"] == "components/srv-001" and got["said"] == (
        "srv-001 is now called Balancer; Balancer: components; Balancer: description, fields, other names changed; Balancer belongs to ALPHA; Balancer belongs to Web team"), got
    d = about("components/srv-001")
    assert (d["title"], d["about"], d["also"]) == ("Balancer", "Shares the requests", ["lb"]) and d["fields"][0]["ref"] == "teams/Web team"
    g = groups(d)
    assert g[("belongs to", "Applications")] == ["ALPHA"] and g[("belongs to", "Teams")] == ["Web team"]
    assert "Balancer" in [i["name"] for x in about("teams/Web team")["groups"] for i in x["items"]]
    v = edits.version(True)
    assert hand("thing", ref="components/srv-001")["same"] and hand("thing", ref="components/srv-001", about="Shares the requests")["same"] and edits.version(True) == v
    with pytest.raises(edits.Refused, match="Balancer changed meanwhile"):
        hand("thing", ref="components/srv-001", seen="2020-01-01T00:00:00", about="x")
    with pytest.raises(edits.Refused, match="name of what is linked"):
        hand("thing", ref="components/srv-001", links=[{"new": {"kind": "teams", "name": " "}}])


# ---- a node added
def test_a_node_is_added_with_its_links_and_is_seen_at_once(hand):  # noqa: F811
    got = hand("add", kind="services", names="billing-api", links=[{"b": "applications/ALPHA", "says": "belongs to"}, {"new": {"kind": "queues", "name": "bills"}, "says": "reads from"}])
    assert got["ref"] == "services/billing-api" and got["said"] == "Services: billing-api added; billing-api belongs to ALPHA; billing-api reads from bills"
    assert groups(about("services/billing-api")) == {("belongs to", "Applications"): ["ALPHA"], ("reads from", "Queues"): ["bills"]}
    d = about("services/billing-api")
    assert d["unseen"] and d["state"] == "" and "no source shows it" in d["text"] and "unseen" not in about("servers/srv-001")
    d = home()
    assert {"services", "queues"} <= {k["kind"] for k in d["kinds"]}      # drawn, not left under the map
    assert next(k for k in d["kinds"] if k["kind"] == "services")["examples"] == ["billing-api"]
    got = hand("add", kind="servers", names="SRV-900\nSRV-901", links=[{"b": "applications/ALPHA", "says": "runs"}])
    assert got["ref"] == "servers" and got["said"] == "Servers: SRV-900, SRV-901 added; each runs ALPHA"
    assert [i["name"] for i in about("servers")["items"][:2]] == ["SRV-900", "SRV-901"]
    assert next(k for k in home()["kinds"] if k["kind"] == "servers")["examples"][:2] == ["SRV-900", "SRV-901"]


# ---- quick
def test_a_card_is_there_before_its_links_are_read(hand, app):  # noqa: F811
    from supagent.light import entities as E

    base = next(r.rule.replace("map/edits", "") for r in app.url_map.iter_rules() if r.rule.endswith("api/map/edits"))
    client = app.test_client()
    login(client, "admin")
    E._PAIRS.clear()
    E._NEAR.clear()
    d = client.get(base + "map?ref=servers/srv-001").get_json()
    assert d.get("pending") is True, d
    assert d["title"] == "srv-001" and d["proof"] and not d["documents"] and not d["groups"]
    d = client.get(base + "map?now=1&ref=servers/srv-001").get_json()
    assert "pending" not in d and d["groups"]
    d = client.get(base + "map?ref=servers/srv-001").get_json()      # in memory now: whole at once
    assert "pending" not in d and d["groups"]
    home_ = client.get(base + "map").get_json()
    assert home_["questions"] == 0 and home_["can_edit"] is True
    got = client.get(base + "map/edits").get_json()
    assert got["followed"] == [] and got["asks"] == []


def test_the_page_is_told_that_the_map_is_being_made(hand, app, monkeypatch):  # noqa: F811
    from supagent.light import entities as E

    base = next(r.rule.replace("map/edits", "") for r in app.url_map.iter_rules() if r.rule.endswith("api/map/edits"))
    client = app.test_client()
    login(client, "admin")
    real, ready = E.build, E.ready

    def slow(*a, **kw):
        time.sleep(0.6)
        return real(*a, **kw)
    monkeypatch.setattr(E, "build", slow)
    monkeypatch.setattr(E, "ready", lambda: ready(0.05))
    E._STATE.update(atlas=None, checked=0.0)
    assert client.get(base + "map").get_json() == {"making": True} and client.get(base + "map/doc").get_json() == {"making": True}
    with acting():
        assert E.atlas().kinds                                # (who asks in the chat meanwhile waits for that one, not for a second)
    assert client.get(base + "map").get_json()["kinds"] and client.get(base + "map/doc").get_json()["sections"]

    def broken(*_a, **_kw):
        raise RuntimeError("the database is away")
    monkeypatch.setattr(E, "build", broken)
    monkeypatch.setattr(E, "ready", lambda: ready(5))
    E._STATE.update(atlas=None, checked=0.0)
    with app.app_context():
        assert E.ready() is True and E._STATE["atlas"] is None      # (the page's own try says why)


def test_new_data_never_hold_the_page(hand, monkeypatch):  # noqa: F811
    from supagent.light import entities as E

    with acting():
        old = E.atlas()
        E._STATE["checked"] = 0.0
        monkeypatch.setattr(E, "_signature", lambda: "changed")
        assert E.atlas() is old
        t = E._STATE["thread"]
        if t is not None:
            t.join(20)
        assert E.atlas() is not old and E.atlas().data == "changed" and E._STATE["thread"] is None


def test_the_first_request_of_a_process_makes_the_map_ready(hand):  # noqa: F811
    from flask import current_app

    from supagent.light import entities as E

    class App:
        def before_request(self, fn):
            self.fn = fn
    app = App()
    E.warm(app)
    with acting():
        assert current_app
        E._STATE.update(atlas=None, checked=0.0, pid=0)
        app.fn()
        E._STATE["thread"].join(20)
        made = E._STATE["atlas"]
        app.fn()                                              # once for a process
        assert made is not None and E._STATE["thread"] is None and E._STATE["atlas"] is made


def test_many_documents_are_read_once_for_every_process(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.light import texts as T
    from supagent.models import Chunk, Names

    db.session.add_all([Chunk(ref=f"doc:0161#{i}", kind="doc", scope="team", title="t", text=f"The server web-{i} runs billing_api. The application Billing uses srv-{i}.") for i in range(4)])
    db.session.commit()
    monkeypatch.setattr(T, "INLINE", 2)
    T._STATE.update(texts=None, thread=None)
    try:
        assert T.current().said == {}                         # the first process that sees them: read behind, the map is drawn without them meanwhile
        T._STATE["thread"].join(20)
        got = T.current()
        assert got.said["web-1"] == {"Servers": 1} and "billing_api" in got.pieces
        reads = []
        monkeypatch.setattr(T, "read", lambda s: reads.append(s))
        T._STATE.update(texts=None, thread=None)              # another process: loaded
        got = T.current({"web-1", "srv-2"})
        assert set(got.pieces) == {"web-1", "srv-2"} and got.said["web-1"] == {"Servers": 1} and T.current({"web-1"}) is got
        assert set(T.current({"web-3"}).pieces) == {"web-3"} and not reads and T.stamp().count("|") == 4
        from supagent.light import entities as E
        from supagent.light import names

        monkeypatch.setattr(E, "_SHORT", {"web-3.lan.example": "web-3"})
        T._STATE["texts"] = None
        monkeypatch.setattr(T, "_load", lambda s: T.Texts(s, {}, {"web-3.lan.example": [0], "web-9": [0]}, [0]))
        assert set(T.current({"web-3"}).pieces) == {"web-3.lan.example"}
        assert not any(k[1] == 0 for k in names.kept())       # (its row is no label's names)
    finally:
        db.session.query(Chunk).filter(Chunk.ref.like("doc:0161#%")).delete(synchronize_session=False)
        db.session.query(Names).filter(Names.source_id == 0).delete()
        db.session.commit()
        T._STATE.update(texts=None, thread=None)


def test_documents_that_cannot_be_kept_are_still_known_here(ctx, monkeypatch):
    from superset.extensions import db

    from supagent.light import texts as T
    from supagent.models import Chunk, Names

    db.session.add_all([Chunk(ref=f"doc:0161b#{i}", kind="doc", scope="team", title="t", text=f"The server web-{i} is new.") for i in range(3)])
    db.session.commit()
    monkeypatch.setattr(T, "INLINE", 1)
    T._STATE.update(texts=None, thread=None, alone="")
    real = T.json.dumps
    try:
        before = T.stamp()
        monkeypatch.setattr(T.json, "dumps", lambda *a, **kw: (_ for _ in ()).throw(MemoryError()) if "pieces" in a[0] else real(*a, **kw))
        assert T.current().said == {}
        T._STATE["thread"].join(20)
        assert T.stamp() != before and T.current({"web-1"}).said["web-1"] == {"Servers": 1} and db.session.query(Names).filter(Names.source_id == 0).count() == 0
        monkeypatch.setattr(T.json, "dumps", real)
        T._STATE.update(texts=None, thread=None, alone="")
        got = T.current(wait=True)                            # the learning reads them now, for every process
        row = db.session.query(Names).filter(Names.source_id == 0).one()
        assert got.said["web-2"] == {"Servers": 1} and list(row.held) == ["signature", "data"] and row.total == 3
        monkeypatch.setattr(T, "SECONDS", -1)                  # a time limit: the newest ones first
        monkeypatch.setattr(T, "signature", lambda: (_ for _ in ()).throw(RuntimeError("the database is away")))
        assert T.current() is got and T.read("x").pages
        T._STATE.update(texts=None, thread=None)
        T._later()                                            # (nor does it stop the thread's process)
        T._STATE["thread"].join(20)
        assert T.current().said == {}
    finally:
        db.session.rollback()
        db.session.query(Chunk).filter(Chunk.ref.like("doc:0161b#%")).delete(synchronize_session=False)
        db.session.query(Names).filter(Names.source_id == 0).delete()
        db.session.commit()
        T._STATE.update(texts=None, thread=None, alone="")


def test_the_next_question_is_about_the_renamed_thing(hand):  # noqa: F811
    from supagent.light import linked

    hand("rename", ref="pools/POOL_03", title="Night pool")
    with acting():
        q, names = linked.by_name("which servers does Night pool run on?", "admin")
        said, _what, thing = linked.answer(q, "admin", False)
    assert names == {"Night pool": "POOL_03"} and thing == "POOL_03" and "**Night pool**" in said or "Night pool" in said


def test_a_name_written_by_hand_is_changed_without_a_name_in_the_data(hand):  # noqa: F811
    from supagent.light import edits
    from supagent.light import entities as E

    hand("add", kind="services", names="billing-api")
    hand("rename", ref="services/billing-api", title="Invoices")
    d = about("services/billing-api")
    assert d["title"] == "Invoices" and "in_data" not in d and "in the data" not in d["text"].lower() and about("services/Invoices")["title"] == "Invoices"
    assert "in_data" not in about("services")["items"][0]
    with acting():
        assert [r["text"] for r in edits.listed(edits.current(), E.atlas())] == ["Invoices: added to services, first written billing-api"]


def test_the_documentation_is_written_once(hand, monkeypatch):  # noqa: F811
    from supagent.light import docs

    with acting():
        docs._KEPT.clear()
        one = docs.kept("admin")
        assert docs.kept("admin") is one
    hand("rename", ref="servers/srv-000", title="Front one")
    with acting():
        two = docs.kept("admin")
        assert two is not one and "Front one" in docs.markdown(two[0], "x") and len(docs._KEPT) == 1
