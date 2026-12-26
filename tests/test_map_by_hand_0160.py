"""(0.16.0) The map changed by hand: names sorted, added, hidden; kinds of one's own; links with their reason; fields; metrics to
check; who may, who did, and back. What the data say stays under it. Invented names."""
from __future__ import annotations

import datetime as dt

import pytest
from test_map_0140 import NOW, H, acting, keep, world  # noqa: F401  (the played system)

from conftest import login


@pytest.fixture()
def hand(world):  # noqa: F811
    """The played map, and a way to change it as admin."""
    from superset.extensions import db

    from supagent.light import edits
    from supagent.models import Entry, EntryVersion

    def clean():
        ids = [i for (i,) in db.session.query(Entry.id).filter(Entry.classification == "map")]
        db.session.query(EntryVersion).filter(EntryVersion.entry_id.in_(ids)).delete(synchronize_session=False)
        db.session.query(Entry).filter(Entry.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()
        edits._KEPT.clear()
        edits.version(True)

    def do(op, by="admin", **kw):
        with acting():
            return edits.change({"op": op, **kw}, by)
    clean()
    do.world = world
    yield do
    clean()


def about(ref, user="admin"):
    from supagent.light import entities as E

    with acting(user):
        return E.about(ref, user)


def home(user="admin"):
    from supagent.light import entities as E

    with acting(user):
        return E.overview(user)


def groups(d):
    return {(g["verb"], g["label"]): [i["name"] for i in g["items"]] for g in d["groups"]}


# ---- names
def test_a_name_goes_where_a_person_says(hand):
    said = hand("place", refs=["servers/srv-001"], kind="components", why="the load balancer")
    assert said["said"] == "srv-001: components" and said["version"] == 1
    d = about("servers/srv-001")                              # its old address leads to it
    assert d["ref"] == "components/srv-001" and d["proof"]["level"] == "hand" and "admin" in d["proof"]["why"] and "the load balancer" in d["proof"]["why"]
    assert about("servers")["total"] == 39 and "said by hand" in d["text"].lower()
    # what the data show with it is still read, by the label of the servers, and it is no server among the others
    assert ("runs in" not in {v for v, _l in groups(d)}) and any(label == "Applications" for _v, label in groups(d))
    pool = about("pools/POOL_03")
    assert "srv-001" in groups(pool)[("goes with", "Components")]
    assert all("srv-001" not in names for (_v, label), names in groups(pool).items() if label == "Servers")


def test_a_name_is_confirmed_hidden_and_put_back(hand):
    from supagent.light import edits
    from supagent.light import entities as E

    hand("place", refs=["servers/srv-001", "servers/srv-002"], kind="servers")
    assert about("servers/srv-001")["proof"]["level"] == "hand" and about("servers")["total"] == 40
    hand("place", refs=["servers/srv-003"], hide=True, why="retired")
    assert about("servers/srv-003") is None and about("servers")["total"] == 39
    assert all("srv-003" not in names for names in groups(about("pools/POOL_03")).values())
    with acting():
        rows = edits.listed(edits.current(), E.atlas())
    assert {r["key"]: (r["text"], r["lost"]) for r in rows} == {
        "servers/srv-001": ("srv-001: servers, confirmed", False), "servers/srv-002": ("srv-002: servers, confirmed", False), "servers/srv-003": ("srv-003: not on the map", False)}
    hand("forget", part="names", key="servers/srv-003")
    assert about("servers/srv-003")["title"] == "srv-003"
    with pytest.raises(edits.Refused, match="already taken back"):
        hand("forget", part="names", key="servers/srv-003")


def test_a_pattern_sorts_the_names_to_come_too(hand):
    from superset.extensions import db

    from supagent.light import edits
    from supagent.light import entities as E
    from supagent.models import KObject

    hand("like", kind="servers", like="SRV-00*", to="containers", why="the test farm")
    assert about("servers")["total"] == 30 and about("containers")["total"] == 10 and about("containers/srv-004")["proof"]["level"] == "hand"
    o = db.session.query(KObject).filter(KObject.kind == "field", KObject.name == "SERVER", KObject.source_id == hand.world["source"]).one()
    o.stats = {**o.stats, "values": [*o.stats["values"], "srv-00x9"]}      # seen by the next learning
    db.session.commit()
    E._STATE["checked"], E._STATE["read"] = 0.0, None
    with acting():
        E.atlas(fresh=True)
    assert about("containers")["total"] == 11
    hand("like", kind="servers", like="srv-00*", hide=True)    # the same pattern again: one word on it
    assert about("containers") is None and about("servers")["total"] == 30
    with acting():
        assert [r["text"] for r in edits.listed(edits.current(), E.atlas())] == ["Servers named srv-00*: not on the map"]
    hand("forget", part="like", key="servers | srv-00*")
    assert about("servers")["listed"] == 41
    with pytest.raises(edits.Refused, match="two letters"):
        hand("like", kind="servers", like="*a*", hide=True)


def test_what_a_person_says_teaches_the_names_written_the_same_way(ctx):
    from supagent.light import edits, sorting

    names = [f"zz{i}app0{i}" for i in range(1, 8)]
    hand = edits.Edits(names={f"servers/{n}": {"kind": "applications"} for n in names[:6]})
    out = sorting.sort([H("label", "instance", names + ["db-1", "db-2", "db-3"])], hand)
    assert not machine_of(out, names[6]) and names[0] not in out.verdicts      # (the seventh follows the six)
    assert machine_of(sorting.sort([H("label", "instance", names)], None), names[6])


def machine_of(out, name):
    from supagent.light import sorting

    return sorting.machine(out.verdicts[name].kind)


def test_a_name_the_data_do_not_show_is_added_and_taken_away(hand):
    from supagent.light import edits

    hand("add", kind="servers", names="SRV-900\nSRV-901, srv-001", why="ordered")
    d = about("servers/SRV-900")
    assert d["title"] == "SRV-900" and d["held"] == ["names added by hand"] and d["proof"]["level"] == "hand" and about("servers")["total"] == 42
    with pytest.raises(edits.Refused, match="already there"):
        hand("add", kind="servers", names=["srv-900"])
    with pytest.raises(edits.Refused, match="one on each line"):
        hand("add", kind="servers", names=" ")
    hand("link", a="servers/SRV-900", b="pools/POOL_03", says="feeds")
    hand("place", refs=["servers/SRV-900"], hide=True)         # it was there by hand only: nothing is left of it, nor of its link
    assert about("servers/SRV-900") is None and edits.current(True).links == [] and "servers/srv-900" not in edits.current().names


# ---- kinds
def test_a_kind_of_ones_own_by_names_or_from_a_field(hand):
    from supagent.light import edits

    hand("new_kind", title="Sites", column=0, names="Paris\nLyon")
    d = home()
    assert {k["kind"]: (k["label"], k["total"], k["column"]) for k in d["kinds"]}["sites"] == ("Sites", 2, 0)
    hand("new_kind", title="Outcomes", source="STATUS", column=2)      # a field that says something of a thing: asked for all the same
    assert {i["name"] for i in about("status")["items"]} == {"OK", "FAILED"} and about("status")["title"] == "Outcomes"
    for kw, why in (({"title": "Sites"}, "already a kind"), ({"title": "X"}, "Give the kind a name"), ({"title": "Zones", "source": "NOPE"}, "No label and no field")):
        with pytest.raises(edits.Refused, match=why):
            hand("new_kind", **kw)
    hand("new_kind", title="Queues", names="orders-q")         # (0.16.1) a kind that the map knows and the data do not show
    assert about("queues/orders-q")["kind"] == "Queues" and about("queues")["column"] == 2
    hand("forget", part="kinds", key="sites")
    assert about("sites") is None and not any(k.startswith("sites/") for k in edits.current(True).names)


def test_a_kind_is_renamed_moved_and_hidden(hand):
    from supagent.light import entities as E

    hand("kind", ref="servers", title="Machines", column=3)
    assert about("servers")["title"] == "Machines" and about("servers/srv-001")["kind"] == "Machines"
    d = home()
    assert {k["kind"]: k["column"] for k in d["kinds"]}["servers"] == 3 and "Pools run on machines" in d["text"]      # its links keep their words
    with acting():
        assert E.find("mach", "admin")[0]["ref"] == "servers" and E.find("serv", "admin")[0]["ref"] == "servers"
    hand("kind", ref="teams", hide=True)
    assert "teams" not in {k["kind"] for k in home()["kinds"]} and about("teams") is None
    hand("kind", ref="teams", hide=False)
    assert about("teams")["total"] == 2
    hand("kind", ref="servers", title="")
    assert about("servers")["title"] == "Servers"


def test_what_a_label_holds_is_said_once_for_all_its_names(hand):
    from supagent.light import edits

    hand("holder", how="field", name="SERVER", parent="batch", kind="components")
    assert about("components")["total"] == 4 and about("components/srv-002")["title"] == "srv-002" and about("components")["holders"][0]["said"]
    assert "servers" in {k["kind"] for k in home()["kinds"]}
    hand("holder", how="label", name="pool", hide=True)
    assert "label pool" not in about("pools")["held"]
    with acting():
        from supagent.light import entities as E

        assert {r["text"] for r in edits.listed(edits.current(), E.atlas())} == {"The field batch/SERVER: holds components", "The label pool: not on the map"}
    with pytest.raises(edits.Refused, match="label or a field"):
        hand("holder", how="panel", name="x", kind="servers")


# ---- links
def test_a_link_between_two_things_with_its_reason(hand):
    from supagent.light import entities as E
    from supagent.light import linked

    hand("link", a="applications/ALPHA", b="teams/risk-ops", says="is paged by", why="contract of May")
    a, b = about("applications/ALPHA"), about("teams/risk-ops")
    assert groups(a)[("is paged by", "Teams")] == ["risk-ops"] and groups(b)[("\u2190 is paged by", "Applications")] == ["ALPHA"]
    g = next(g for g in a["groups"] if g.get("by_hand"))
    assert g["proof"]["why"].startswith("ALPHA is paged by risk-ops, admin") and g["proof"]["why"].endswith(": contract of May") and "contract of May" in a["text"]
    with acting():
        assert "contract of May" in E.between("applications/ALPHA", "teams/risk-ops", "admin")["text"]
        said = linked.answer("ALPHA is paged by which team?", "admin", False)[0]
        dit = linked.answer("A quoi est liée ALPHA ?", "admin", True)[0]
    assert "risk-ops" in said and "contract of May" in said and "dit à la main" in dit
    assert any({x["a"], x["b"]} == {"applications", "teams"} for x in home()["links"])      # and their kinds are linked on the first page
    hand("link", a="teams/risk-ops", b="applications/ALPHA", says="owns")      # said the other way round: one link, the last word
    assert groups(about("applications/ALPHA"))[("belongs to", "Teams")] == ["risk-ops"] and len(hand_links()) == 1


def hand_links():
    from supagent.light import edits

    return edits.current(True).links


def test_a_link_of_the_data_is_explained_or_taken_away(hand):
    from supagent.light import docs

    hand("link", a="applications", b="pools", says="submit their jobs to", why="one pool for each desk")
    d = home()
    x = next(x for x in d["links"] if {x["a"], x["b"]} == {"applications", "pools"})
    assert x["verb"] == "submit their jobs to" and x["proof"]["level"] != "hand" and "one pool for each desk" in x["why"]
    assert groups(about("applications/ALPHA"))[("submit their jobs to", "Pools")] and "one pool for each desk" in about("applications/ALPHA")["text"]
    with acting():
        book = docs.markdown(docs.book("admin")[0], "T")
    assert "submit their jobs to" in book and "one pool for each desk" in book
    hand("link", a="pools/POOL_03", b="applications/BETA", hide=True, why="a test")
    assert groups(about("pools/POOL_03"))[("\u2190 submit their jobs to", "Applications")] == ["ALPHA"]
    hand("link", a="applications", b="pools", hide=True)
    assert not any({x["a"], x["b"]} == {"applications", "pools"} for x in home()["links"])
    assert all(label != "Pools" for _v, label in groups(about("applications/ALPHA")))


def test_a_thing_is_linked_to_a_metric_an_index_or_a_dashboard(hand):
    from supagent.light import edits

    hand("link", a="applications/ALPHA", b="metric:grid_queue", says="writes to")
    hand("link", a="applications/ALPHA", b="board:grafana:g", says="is watched on")
    d = groups(about("applications/ALPHA"))
    assert d[("writes to", "Metrics")] == ["grid_queue"] and d[("is watched on", "Dashboards")] == ["Grid"]
    assert groups(about("metric:grid_queue"))[("is written by", "Applications")] == ["ALPHA"] and groups(about("board:grafana:g"))[("\u2190 is watched on", "Applications")] == ["ALPHA"]
    for a, b, why in (("applications/NOPE", "pools", "add it first"), ("applications/ALPHA", "metric:nope", "There is no metric"), ("applications/ALPHA", "applications/ALPHA", "itself"), ("nope", "pools", "no kind")):
        with pytest.raises(edits.Refused, match=why):
            hand("link", a=a, b=b, says="uses")


# ---- fields, other names, metrics
def test_the_fields_and_the_other_names_of_a_thing(hand):
    from supagent.light import entities as E
    from supagent.light import linked

    hand("describe", ref="servers/srv-001", about="The first one of the farm", fields=[["Team", "risk-ops"], ["Site", "Paris"], ["", "x"], ["Runbook", "https://wiki.example.com/r1"]], also=["WEB-FRONT"])
    d = about("servers/srv-001")
    assert [(f["name"], f["value"], f["ref"], f["link"]) for f in d["fields"]] == [("Team", "risk-ops", "teams/risk-ops", ""), ("Site", "Paris", "", ""), ("Runbook", "https://wiki.example.com/r1", "", "https://wiki.example.com/r1")]
    assert "Site: Paris" in d["text"] and "Also called: WEB-FRONT" in d["text"] and "The first one of the farm" in d["text"]
    assert about("servers/WEB-FRONT")["title"] == "srv-001"
    with acting():
        assert [r["ref"] for r in E.find("web-front", "admin")][0] == "servers/srv-001" and E.find("paris", "admin")[0]["kind"] == "Servers, Site: Paris"
        assert "**srv-001**" in linked.answer("what is linked to WEB-FRONT?", "admin", False)[0]
    # they follow the name when it is sorted elsewhere, by hand or by the next learning
    hand("place", refs=["servers/srv-001"], kind="components")
    assert about("components/srv-001")["fields"][1]["value"] == "Paris" and about("servers/WEB-FRONT")["ref"] == "components/srv-001"


def test_two_people_do_not_write_over_each_other(hand):
    from supagent.light import edits

    hand("describe", ref="servers/srv-001", fields={"Site": "Paris"})
    seen = about("servers/srv-001")["hand"]["seen"]
    with acting():
        edits.current(True).names["servers/srv-001"]["at"] = "2026-12-23T10:00:00"      # another one saved since
    with pytest.raises(edits.Refused, match="changed meanwhile"):
        hand("describe", ref="servers/srv-001", seen=seen, fields={"Site": "Lyon"})
    hand("describe", ref="servers/srv-001", seen="2026-12-23T10:00:00", fields={"Site": "Lyon"})
    assert about("servers/srv-001")["fields"][0]["value"] == "Lyon"


def test_a_save_at_the_same_moment_is_made_on_top_of_the_other(hand, monkeypatch):
    from supagent.light import edits

    real, turns = edits.save, []

    def late(data, said, by, read):
        turns.append(read)
        if len(turns) == 1:
            raise edits.Meanwhile
        return real(data, said, by, read)
    monkeypatch.setattr(edits, "save", late)
    hand("place", refs=["servers/srv-001"], kind="servers")
    assert len(turns) == 2
    monkeypatch.setattr(edits, "save", lambda *a: (_ for _ in ()).throw(edits.Meanwhile()))
    with pytest.raises(edits.Refused, match="Someone else"):
        hand("place", refs=["servers/srv-001"], kind="servers")
    with pytest.raises(edits.Meanwhile):
        real({}, "x", "admin", "999:1")


@pytest.fixture()
def measures(monkeypatch):
    from supagent.light import measures as M
    from supagent.light.reading import Line, Reading

    asked = []

    def read(username, items, shared, seconds):
        asked.append((username, items, dict(shared.where)))
        return [Reading(system="metric", board="", board_title="lab", title="cpu_busy", unit="percent", lines=[Line(name="", value=93.0, usual=40.0, change=132.0, verdict="high")])
                if n == 0 else Reading(system="field", board="", board_title="lab", title="jobs", status="empty") for n, _x in enumerate(items)]
    monkeypatch.setattr(M, "read_named", read)
    return asked


def test_the_metrics_to_check_are_read_only_when_someone_set_them(hand, measures):
    from supagent.light import edits

    with acting():
        assert edits.checks("servers/srv-001", "admin") == [] and not measures
    hand("describe", ref="servers", metrics=["cpu_busy"])       # for every server
    hand("describe", ref="servers/srv-001", metrics=[{"of": "index:jobs", "only": "STATUS=FAILED"}, {"of": "metric:cpu_busy"}])
    assert about("servers/srv-001")["checks"] == 2 and about("servers/srv-002")["checks"] == 1 and about("pools/POOL_03")["checks"] == 0
    with acting():
        got = edits.checks("servers/srv-002", "admin")
        assert got == [{"title": "cpu_busy", "ref": "metric:cpu_busy", "text": "93%, usually 40% (+53 pts)", "state": "unusual", "period": "last 24 hours"}]
        assert measures[0][2] == {"node": "srv-002"}
        both = edits.checks("servers/srv-001", "admin")
        assert [x["title"] for x in both] == ["jobs (STATUS=FAILED)", "cpu_busy"] and measures[1][1][0][2]["only"] == [["STATUS", "=", ["FAILED"]]]
        assert edits.checks("servers", "admin") == [] and edits.checks("servers/nope", "admin") == []
    for m, why in (("metric:nope", "There is no metric"), ({"of": "index:jobs", "only": "NOPE=1"}, "jobs: ")):
        with pytest.raises(edits.Refused, match=why):
            hand("describe", ref="servers/srv-001", metrics=[m])


# ---- who, when, back
def test_every_change_has_its_author_and_any_version_comes_back(hand):
    from supagent.light import edits

    with acting():
        with pytest.raises(edits.Refused, match="Nothing was changed"):
            edits.restore(1, "admin")
        assert edits.versions() == []
    hand("place", refs=["servers/srv-001"], kind="components")
    hand("add", kind="servers", names="SRV-900", by="bob")
    with acting():
        assert [(v["version"], v["said"], v["by"]) for v in edits.versions()] == [(2, "Servers: SRV-900 added", "bob"), (1, "srv-001: components", "admin")]
        edits.restore(1, "admin")
    assert about("servers/SRV-900") is None and about("servers/srv-001")["ref"] == "components/srv-001"
    with acting():
        edits.restore(0, "admin")
        assert edits.versions()[0]["said"] == "Everything said by hand taken back"
        with pytest.raises(edits.Refused, match="no version 77"):
            edits.restore(77, "admin")
    assert about("servers")["total"] == 40


def test_the_entry_is_checked_when_it_is_written_as_text(hand):
    from superset.extensions import db

    from supagent.knowledge import catalog
    from supagent.light import edits
    from supagent.models import Entry

    for text, why in (("[1]", "a YAML mapping"), ("other: {}", "none of"), ("names: []", "names is a mapping"), ("names: {a: 1}", "a mapping is expected"), ("links: [{a: x}]", "each has a and b"),
                      ("like: [{in: x}]", "each has in and like"), ("names: {servers/a: {metrics: [up]}}", "metrics a list")):
        with pytest.raises(catalog.CatalogError, match=why):
            catalog.parse_entry("map", "yaml", text)
    assert catalog.parse_entry("map", "yaml", "") == {}
    hand("place", refs=["servers/srv-001"], kind="components")
    e = db.session.query(Entry).filter(Entry.classification == "map").one()
    catalog.save_entry({"title": e.title, "classification": "map", "content": "names: {servers/srv-002: {hide: true}}"}, "admin", e.id)
    edits.version(True)
    assert about("servers/srv-002") is None and about("servers/srv-001")["ref"] == "servers/srv-001"
    with acting():
        assert edits.versions()[0]["said"] == "Changed as text"
    # an import that replaces the catalog, and what the LLM reads of it, leave the map alone
    catalog.import_catalog("glossary: {}", by="admin", mode="replace")
    assert db.session.query(Entry).filter(Entry.classification == "map", Entry.deleted_at.is_(None)).count() == 1 and "map" not in str(catalog.load_catalog())
    e = db.session.query(Entry).filter(Entry.classification == "map").one()
    e.content = "names: ["                                     # broken in the table: the data's map, never an error
    e.version += 1
    db.session.commit()
    edits.version(True)
    assert about("servers")["total"] == 40


def test_only_an_editor_changes_the_map(hand, app, monkeypatch):
    from supagent import views

    client = app.test_client()
    login(client, "admin")
    base = next(r.rule.replace("map/edits", "") for r in app.url_map.iter_rules() if r.rule.endswith("api/map/edits"))
    got = client.get(base + "map/edits").get_json()
    assert got["changes"] == [] and {"kind": "queues", "label": "Queues"} in got["kinds"] and "reads from" in got["verbs"]
    r = client.post(base + "map/edit", json={"op": "place", "refs": ["servers/srv-001"], "kind": "components"})
    assert r.status_code == 200 and r.get_json()["said"] == "srv-001: components"
    assert client.get(base + "map?ref=components/srv-001").get_json()["can_edit"] is True and client.get(base + "map").get_json()["can_edit"] is True
    assert client.post(base + "map/edit", json={"op": "nope"}).status_code == 400 and "something is missing" in client.post(base + "map/edit", json={"op": "link", "a": "servers"}).get_json()["error"]
    assert client.get(base + "map/checks?ref=servers/srv-002").get_json() == {"checks": []}
    assert client.post(base + "map/restore", json={"version": 0}).get_json()["version"] == 2
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    assert client.post(base + "map/edit", json={"op": "place", "refs": ["servers/srv-001"], "hide": True}).status_code == 403
    assert client.get(base + "map/edits").status_code == 403 and client.post(base + "map/restore", json={"version": 1}).status_code == 403


def test_what_was_added_by_hand_opens_nothing_to_who_may_read_nothing(hand):
    from supagent.light import entities as E

    hand("add", kind="servers", names="SRV-900")
    hand("describe", ref="servers/srv-001", fields={"Site": "Paris"}, also=["WEB-FRONT"])
    hand("link", a="applications/ALPHA", b="servers/srv-001", says="reads from")
    with acting("alice"):
        assert E.overview("alice")["kinds"] == [] and E.about("servers/SRV-900", "alice") is None and E.about("servers/WEB-FRONT", "alice") is None
        assert E.find("web-front", "alice") == [] and E.find("paris", "alice") == []


def test_the_state_of_the_other_end_is_shown(hand):
    keep("Queue by pool", [{"name": "POOL_03", "value": 40.0, "usual": 5.0, "change": 700.0, "verdict": "high"}])
    hand("link", a="teams/risk-ops", b="pools/POOL_03", says="watches")
    g = next(g for g in about("teams/risk-ops")["groups"] if g.get("by_hand"))
    assert g["items"][0]["state"] in ("unusual", "alert")


def test_the_map_is_not_read_again_from_the_tables_for_a_change(hand, monkeypatch):
    from supagent.light import entities as E

    about("servers")
    monkeypatch.setattr(E, "_holders", lambda: pytest.fail("the tables were read again"))
    hand("place", refs=["servers/srv-001"], kind="components")
    assert about("servers")["total"] == 39
    hand("forget", part="names", key="servers/srv-001")
    assert about("servers")["total"] == 40                      # nothing of the change was left in what is kept


def test_a_day_is_written_in_both_languages(ctx):
    from supagent.light import edits

    e = {"by": "alice", "at": dt.datetime(2026, 12, 3, 9).isoformat(), "why": "seen on site"}
    assert edits.proof(e).said() == "said by hand: alice, 3 Dec 2026: seen on site" and edits.proof(e).said(True) == "dit à la main : alice, 03/12/2026 : seen on site"
    assert edits.who({}) == "" and edits.back("Uses") == "is used by" and edits.back("blesses") == "\u2190 blesses" and NOW


def test_the_chat_reads_them_with_the_panels_of_the_thing(hand, measures, monkeypatch):
    from supagent.light import agent as A
    from supagent.light.reading import Line, Reading

    monkeypatch.setattr(A, "read_cards", lambda username, cards, shared, seconds, **k: [
        Reading(system=c.system, board=c.board, board_title=c.board_title, title=c.title, ident=c.id, lines=[Line(name="srv-001", value=20.0, usual=20.0, verdict="normal")]) for c in cards])
    monkeypatch.setattr(A.LightAgent, "_llm_answer", lambda self, *a, **k: setattr(self, "_added", []) or setattr(self, "_extra", []) or "")
    with acting():
        A.LightAgent("admin").ask("any problem on srv-001?", [])
        assert not measures
    hand("describe", ref="servers", metrics=["cpu_busy"])
    with acting():
        a = A.LightAgent("admin")
        said = a.ask("any problem on srv-001?", [])[0]
    assert len(measures) == 1 and measures[0][2] and "1 of 3 figures needs attention** for srv-001" in said
    assert said.index("cpu_busy**: 93%, usually 40%") < said.index("CPU busy, srv-001**: 20")


def test_a_metric_gone_since_it_was_set_is_said_on_the_card_and_left_out_of_the_chat(hand, measures):
    from superset.extensions import db

    from supagent.light import edits
    from supagent.light import entities as E
    from supagent.models import KObject

    hand("describe", ref="servers", metrics=["cpu_busy"])
    db.session.query(KObject).filter(KObject.kind == "metric", KObject.name == "cpu_busy").update({"gone_at": NOW})
    db.session.commit()
    with acting():
        assert edits.checks("servers/srv-001", "admin") == [{"title": "cpu_busy", "ref": "metric:cpu_busy", "text": "not read: There is no metric \u201ccpu_busy\u201d in the databases you may read.", "state": ""}]
        assert edits.asked_with(["srv-001"], E.Viewer("admin")) == [] and not measures


def test_a_save_says_only_what_it_changed(hand):
    said = hand("describe", ref="servers/srv-001", about="The night batch", fields=[], also=[""], metrics=[])["said"]
    assert said == "srv-001: description changed"
    said = hand("describe", ref="servers/srv-001", about="The night batch", fields=[["Site", "Paris"]], also=[], metrics=[])["said"]
    assert said == "srv-001: fields changed"
    assert hand("kind", ref="servers", title="Machines", pin=False, hide=False)["said"] == "Servers: called Machines"
    assert hand("kind", ref="servers", pin=True, hide=False)["said"] == "Machines: always drawn"
    assert hand("kind", ref="servers", pin=False)["said"] == "Machines: drawn when it matters"


def test_several_links_said_the_same_way_are_one_group(hand):
    from supagent.light import linked

    hand("add", kind="pools", names="POOL_COPY\nPOOL_MAIN")
    for n, why in (("POOL_COPY", "the nightly copy"), ("POOL_MAIN", "")):
        hand("link", a="servers/srv-001", b=f"pools/{n}", says="reads from", why=why)
    d = about("servers/srv-001")
    g = next(g for g in d["groups"] if g.get("by_hand"))
    assert g["verb"] == "reads from" and sorted(i["name"] for i in g["items"]) == ["POOL_COPY", "POOL_MAIN"] and "the nightly copy" in g["proof"]["why"]
    with acting():
        said = linked.answer("what does srv-001 read from?", "admin", False)
    assert said and "POOL_COPY" in str(said) and "POOL_MAIN" in str(said)
    hand("add", kind="pools", names=[f"POOL_M{i}" for i in range(6)])
    for i in range(6):
        hand("link", a="servers/srv-001", b=f"pools/POOL_M{i}", says="reads from")
    g = next(g for g in about("servers/srv-001")["groups"] if g.get("by_hand"))
    assert len(g["items"]) == 8 and g["proof"]["why"].endswith("; and others") and g["proof"]["why"].count("admin") == 4


@pytest.mark.parametrize("verb,said,no", [
    ("reads from", ("what does srv-1 read from?", "who is reading from it?", "srv-1 reads from what?"), ("read the page of srv-1", "problems from yesterday")),
    ("hosts", ("which machines does paris host?", "hosted by whom?"), ("which hosts are in paris?", "what host is it?")),
    ("supplies", ("what does alpha supply?", "which site supply it?"), ("the supply of paris",)),
    ("is fed by", ("what is fed by alpha?", "fed by alpha"), ("fedora by alpha",)),
    ("checks", ("what does srv-1 check?", "which jobs check it?", "checked by"), ("check srv-1", "a check of srv-1")),
    ("is", (), ("what is it?",)),
])
def test_a_verb_of_the_team_is_heard_as_a_question_says_it(ctx, verb, said, no):
    from supagent.light import linked

    rx = linked._spoken(verb)
    if rx is None:
        assert not said
        return
    assert [q for q in said if not rx.search(q)] == [] and [q for q in no if rx.search(q)] == []


def test_the_chat_knows_a_thing_by_its_other_names(hand, monkeypatch):
    from supagent.light import agent as A
    from supagent.light import linked

    assert linked.by_name("any problem on WEB-FRONT?", "admin") == ("any problem on WEB-FRONT?", {})
    hand("describe", ref="servers/srv-001", also=["WEB-FRONT", "the front box"])
    with acting():
        assert linked.by_name("Any problem on web-front?", "admin") == ("Any problem on srv-001?", {"web-front": "srv-001"})
        assert linked.by_name("is The Front Box slow", "admin")[0] == "is srv-001 slow"
        for other in ("any problem on WEB-FRONT-2?", "web-front.example.com", "x/web-front"):
            assert linked.by_name(other, "admin") == (other, {})
        text, steps = A.LightAgent("admin").ask("any problem on WEB-FRONT?", [])
        assert "srv-001" in text and text.endswith("*WEB-FRONT = srv-001 (the map)*") and "srv-001" in steps[0]["args"]["understood"]
    with acting("alice"):
        assert linked.by_name("any problem on WEB-FRONT?", "alice")[1] == {}
    monkeypatch.setattr(linked, "by_name", lambda *a: 1 / 0)
    with acting():
        assert "web front" in A.LightAgent("admin").ask("any problem on WEB-FRONT?", [])[0]      # (as asked, never an error)


def test_a_verb_of_the_team_with_nothing_said_of_the_thing_goes_to_the_data(hand):
    from supagent.light import linked

    hand("add", kind="pools", names="POOL_COPY")
    hand("link", a="servers/srv-001", b="pools/POOL_COPY", says="reads from")
    with acting():
        got = linked.answer("what does srv-001 read from?", "admin", False)
        assert "POOL_COPY" in got[0] and got[0].count("\n- ") <= 1      # what was asked, and not all its links
        assert linked.answer("what does srv-002 read from?", "admin", False) is None
        assert "srv-001" in linked.answer("what is read by POOL_COPY?", "admin", False)[0]


def test_the_llm_is_asked_for_a_same_time_only_when_there_is_one(hand, monkeypatch):
    from types import SimpleNamespace as NS

    from supagent.light import agent as A
    from supagent.light import say
    from supagent.light import window as W

    with acting():
        a = A.LightAgent("admin")
        a._short, a.now = True, NOW
        monkeypatch.setattr(a, "_available", lambda *x: [])
        t = A.Target(cards=[], window=W.default(NOW, False))
        for text, told, not_told in (("SAME TIME, Thu 04:15:\n- x", "First what happened at the SAME TIME", "{first}"), ("OTHER UNUSUAL FIGURES: x", "First the most serious figure", "SAME TIME")):
            monkeypatch.setattr(say, "for_summary", lambda *x, text=text: text)
            said = a._context("how is production?", [], t, [NS(state="normal")])
            task = next(x for x in said.split("\n\n") if x.startswith("TASK"))
            assert told in task and not_told not in task and "{" not in task


def test_the_names_to_confirm_are_given_whatever_the_size_of_the_kind(hand, monkeypatch):
    from supagent.light import entities as E

    with acting():
        k = E.atlas().kinds["servers"]
        monkeypatch.setattr(k, "values", {**k.values, **{f"a{i:03d}": f"A{i:03d}" for i in range(250)}, "zz-odd": "ZZ-ODD"})
        monkeypatch.setattr(k, "doubt", {"zz-odd"})
        monkeypatch.setattr(E.Viewer, "values", lambda self, kind: kind.values)
        d = E.about("servers", "admin")
    assert len(d["items"]) == 200 and "ZZ-ODD" not in {i["name"] for i in d["items"]}
    assert d["doubt"] == 1 and [i["ref"] for i in d["to_confirm"]] == ["servers/ZZ-ODD"]


def test_undo_never_takes_back_the_change_of_somebody_else(hand):
    from supagent.light import edits

    mine = hand("place", refs=["servers/srv-001"], kind="components")["version"]
    hand("add", kind="servers", names="SRV-900", by="bob")
    with acting():
        with pytest.raises(edits.Refused, match="meanwhile"):
            edits.restore(mine - 1, "admin", mine)
    assert about("servers/SRV-900") is not None
    with acting():
        assert edits.restore(mine, "admin", mine + 1)["version"] == mine + 2
    assert about("servers/SRV-900") is None


def test_the_names_written_the_same_way_are_offered_and_never_moved_alone(hand, app, monkeypatch):
    from supagent import views
    from supagent.light import sorting

    assert sorting.alike("n3", ["n3", "n4", "n5", "m4", "n44x", "db-1"]) == ["n4", "n5"]
    assert sorting.alike("srv-7.lan.example", ["srv-8", "srv-9.lan.example", "SRV_8"]) == ["srv-8", "srv-9.lan.example"]
    d = about("servers/srv-001")
    assert len(d["alike"]) == 39 and "servers/srv-002" in d["alike"] and d["ref"] not in d["alike"]
    hand("place", refs=["servers/srv-001"], kind="components")
    assert about("servers")["total"] == 39                       # one name said: one name moved
    hand("place", refs=["servers/srv-002", *about("servers/srv-002")["alike"][:3]], kind="components")
    assert about("servers")["total"] == 35 and len(about("servers/srv-010")["alike"]) == 34 and "servers/srv-001" not in about("servers/srv-010")["alike"]
    client = app.test_client()
    login(client, "admin")
    base = next(r.rule.replace("map/edits", "") for r in app.url_map.iter_rules() if r.rule.endswith("api/map/edits"))
    assert client.get(base + "map?ref=servers/srv-010").get_json()["alike"]
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    got = client.get(base + "map?ref=servers/srv-010").get_json()
    assert "alike" not in got and "hand" not in got and got["can_edit"] is False


def test_a_metric_of_a_database_closed_to_the_reader_is_not_named(hand, measures, monkeypatch):
    from supagent.light import edits
    from supagent.light import entities as E

    hand("describe", ref="servers/srv-001", metrics=[{"of": "index:jobs"}])
    assert about("servers/srv-001")["checks"] == 1
    with acting():
        sources = E.Viewer("admin").sources
        ms = [{"of": "index:jobs"}, {"of": "metric:gone_since"}]
        assert edits.told_to(ms, sources) == ms and edits.told_to(ms, set()) == ms[1:]
        monkeypatch.setattr(edits, "told_to", lambda m, s: [])
        assert edits.checks("servers/srv-001", "admin") == [] and measures == []
