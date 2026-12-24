"""(0.16.1) The two lists where people choose: the names of the map, all kinds together, confirmed, moved or deleted at once; the
dashboards the chat looks at, Superset's with those of Grafana and Kibana, and a switch that counts for the next question. Invented names."""
from __future__ import annotations

import datetime as dt

import pytest
from test_map_0140 import H, acting, keep, world  # noqa: F401  (the played system)
from test_map_by_hand_0160 import about, hand, home  # noqa: F401

from conftest import login


def names(user="admin", offset=0, **asked):
    from supagent.light import listing

    with acting(user):
        return listing.names(user, asked, offset)


@pytest.fixture()
def doubts(hand, monkeypatch):  # noqa: F811
    """Two servers and one application that the data do not prove."""
    from supagent.light import entities as E

    with acting():
        for k in E.atlas().kinds.values():
            if k.key in ("servers", "applications"):
                monkeypatch.setattr(k, "doubt", {"srv-001", "srv-002"} if k.key == "servers" else {"gamma"})
    return hand


# ---- the names
def test_the_names_to_confirm_are_one_list_whatever_their_kind(doubts):
    d = names()
    assert d["total"] == d["to_confirm"] == 3 and {n["ref"] for n in d["names"]} == {"servers/srv-001", "servers/srv-002", "applications/GAMMA"}
    assert {(k["kind"], k["n"]) for k in d["kinds"]} == {("servers", 2), ("applications", 1)}
    one = next(n for n in d["names"] if n["name"] == "srv-001")
    assert one["label"] == "Servers" and one["doubt"] and any("field NODE of jobs" == p for p in one["places"]) and one["why"]


def test_the_list_is_narrowed_by_a_word_a_kind_and_a_label(doubts):
    assert names(which="all")["total"] > 50 and names(which="all", q="srv-00")["total"] == 10
    d = names(which="all", kind="servers", **{"in": "field:batch/SERVER"})
    assert d["total"] == 4 and {n["name"] for n in d["names"]} == {"srv-000", "srv-001", "srv-002", "srv-003"}
    assert {p["in"] for p in d["places"]} >= {"field:batch/SERVER", "field:jobs/NODE", "label:node"} and {k["kind"] for k in d["kinds"]} >= {"servers", "pools"}
    assert names(which="nonsense")["total"] == 3 and names(which="hand")["total"] == 0


def test_a_long_list_comes_by_pages(doubts, monkeypatch):
    from supagent.light import listing

    monkeypatch.setattr(listing, "SHOWN", 7)
    first, then = names(which="all"), names(which="all", offset=7)
    assert len(first["names"]) == len(then["names"]) == 7 and first["total"] == then["total"] and not {n["ref"] for n in first["names"]} & {n["ref"] for n in then["names"]}


def test_names_of_several_kinds_are_confirmed_where_they_are(doubts):
    got = doubts("confirm", refs=["servers/srv-001", "servers/srv-002", "applications/GAMMA"])
    assert got["said"] == "3 names confirmed" and got["version"] == 1                       # one save, one Undo
    assert about("servers/srv-001")["proof"]["level"] == about("applications/GAMMA")["proof"]["level"] == "hand"
    assert names()["total"] == 0 and {n["ref"] for n in names(which="hand")["names"]} == {"servers/srv-001", "servers/srv-002", "applications/GAMMA"}
    assert names(which="hand")["names"][0]["why"].startswith("said by") or "admin" in names(which="hand")["names"][0]["why"]


def test_all_that_the_filters_show_is_moved_in_one_save(doubts):
    got = doubts("place", match={"which": "all", "kind": "servers", "in": "field:batch/SERVER"}, kind="components")
    assert got["said"] == "srv-000, srv-001, srv-002 and 1 more: components" and about("components")["total"] == 4 and about("servers")["total"] == 36
    assert "36 others" in got["ask"]["said"]                    # what is written the same way is asked, not moved
    assert {n["label"] for n in names(which="all", q="srv-00")["names"]} == {"Components", "Servers"}


def test_a_large_choice_never_takes_the_names_that_were_left_out(doubts):
    got = doubts("place", match={"which": "all", "q": "srv-01", "kind": "servers"}, kind="components")      # ten of forty, all at once
    assert "followed" not in got and "30 others" in got["ask"]["said"] and about("components")["total"] == 10 and about("servers")["total"] == 30


def test_all_that_the_filters_show_is_deleted_in_one_save(doubts):
    doubts("delete", match={"which": "all", "q": "srv-02"})
    assert about("servers")["total"] == 30 and names(which="all", q="srv-02")["total"] == 0


def test_nothing_chosen_and_too_many_are_said(doubts, monkeypatch):
    from supagent.light import edits

    with pytest.raises(edits.Refused, match="Choose a name first"):
        doubts("confirm", match={"which": "all", "q": "no such name"})
    monkeypatch.setattr(edits, "AT_ONCE", 5)
    with pytest.raises(edits.Refused, match="too many at once"):
        doubts("confirm", match={"which": "all", "kind": "servers"})
    with pytest.raises(edits.Refused, match="too many at once"):
        doubts("place", refs=[f"servers/srv-00{i}" for i in range(6)], kind="components")


def test_the_list_is_for_who_may_change_the_map(doubts, app, monkeypatch):
    from supagent import views
    from supagent.light import entities as E

    client = app.test_client()
    login(client, "admin")
    d = client.get("/supagent/api/map/names?which=all&q=srv-00").get_json()
    assert d["total"] == 10 and client.get("/supagent/map").data.count(b"atlas-names") >= 2
    monkeypatch.setattr(E, "ready", lambda *a, **k: False)
    assert client.get("/supagent/api/map/names").get_json() == {"making": True}
    monkeypatch.setattr(views, "_can_edit", lambda: False)
    r = client.get("/supagent/api/map/names")
    assert r.status_code == 403 and "may not change the map" in r.get_json()["error"]


def test_an_editor_who_sees_a_part_confirms_what_they_see(doubts):
    """What of a kind this person may see is made once for a save, not once for each name."""
    from supagent.light import entities as E

    with acting():
        k, seen = E.atlas().kinds["servers"], E.Viewer("admin")
        own, k.holders[0].source = k.holders[0].source, -7       # one label is of a database they may not query
        try:
            mine = seen.values(k)
            assert mine is not k.values and set(mine) <= set(k.values) and seen.values(k) is mine
        finally:
            k.holders[0].source = own
        assert E.Viewer("admin").values(k) is k.values


# ---- the dashboards
@pytest.fixture()
def chosen(ctx, monkeypatch):
    """Two dashboards of Superset with their charts, and a clean list."""
    from superset.extensions import db
    from superset.models.dashboard import Dashboard
    from superset.models.slice import Slice

    from supagent import settings
    from supagent.models import BoardCard, DashItem, Meta, Setting

    keys = ("light.enabled", "light.superset", "light.superset_new", "light.grafana")

    def clean():
        db.session.rollback()
        db.session.query(DashItem).delete(synchronize_session=False)
        db.session.query(BoardCard).delete(synchronize_session=False)
        db.session.query(Meta).filter(Meta.key.like("dash_job:%")).delete(synchronize_session=False)
        db.session.query(Setting).filter(Setting.key.in_(keys)).delete(synchronize_session=False)
        db.session.commit()
    clean()
    settings.set_value("light.enabled", True)
    charts = [Slice(slice_name=n, viz_type="table", datasource_type="table", params="{}") for n in ("Orders", "Returns", "Robots")]
    boards = [Dashboard(dashboard_title="Shop floor", published=True, slices=charts[:2]), Dashboard(dashboard_title="Old robots", published=False, slices=charts[2:])]
    db.session.add_all([*charts, *boards])
    db.session.commit()
    ids = [b.id for b in boards], [c.id for c in charts]
    yield ids
    clean()
    for model, some in ((Dashboard, ids[0]), (Slice, ids[1])):
        for i in some:
            o = db.session.get(model, i)
            if o is not None:
                db.session.delete(o)
    db.session.commit()


def item(ref, source="superset"):
    from superset.extensions import db

    from supagent.models import DashItem

    return db.session.query(DashItem).filter(DashItem.source == source, DashItem.ref == ref).one()


def shown(system="superset"):
    from superset.extensions import db

    from supagent.models import BoardCard

    db.session.commit()
    return {(c.board, c.panel) for c in db.session.query(BoardCard).filter(BoardCard.system == system)}


def test_the_reading_of_the_chat_fills_the_list(chosen):
    from supagent import dashlist
    from supagent.light import cards

    (shop, old), (orders, returns, robots) = chosen
    with acting():
        cards.sync(["superset"])
    mine = {str(shop): "Shop floor", str(old): "Old robots"}
    rows = {r["ref"]: r for r in dashlist.rows("superset")["rows"] if r["ref"] in mine}
    assert {k: r["title"] for k, r in rows.items()} == mine and rows[str(shop)]["folder"] == "Published" and rows[str(old)]["folder"] == "Draft"
    assert rows[str(shop)]["children"] == 2 and rows[str(shop)]["link"] == f"/superset/dashboard/{shop}/"
    assert {r["title"] for r in dashlist.children("superset", str(shop))} == {"Orders", "Returns"}
    s = dashlist.summary("superset")
    assert s["name"] == "Superset" and s["configured"] and not s["off"] and s["kid"] == "charts" and s["dashboards"] == s["dashboards_read"]


def test_a_dashboard_switched_off_leaves_the_chat_now_and_comes_back(chosen, monkeypatch):
    from supagent import dashlist, tasks
    from supagent.light import cards

    (shop, old), (orders, returns, robots) = chosen
    sent = []
    monkeypatch.setattr(tasks, "dispatch_dash", lambda *a: sent.append(a))
    with acting():
        cards.sync(["superset"])
        assert (str(shop), "") in shown() and (str(shop), str(orders)) in shown()
        done = dashlist.set_active("superset", [item(str(shop)).id], False, "admin")
        got = dashlist.pages_follow("superset", done)
        assert got["left_the_chat"] == 3 and not [x for x in shown() if x[0] == str(shop)] and not sent
        cards.sync(["superset"])                               # the next reading leaves it out too
        assert not [x for x in shown() if x[0] == str(shop)] and (str(old), "") in shown() and not dashlist.reading("superset").dashboard(shop)
        dashlist.pages_follow("superset", dashlist.set_active("superset", [item(str(shop)).id], True, "admin"))
        assert sent == [("superset", "chat", [str(shop)])]
        assert not dashlist.run_job("superset", "chat").get("error") and (str(shop), str(returns)) in shown()
        # one chart alone
        dashlist.pages_follow("superset", dashlist.set_active("superset", [item(f"{shop}/{orders}").id], False, "admin"))
        dashlist.run_job("superset", "chat")
        assert (str(shop), "") in shown() and (str(shop), str(orders)) not in shown() and (str(shop), str(returns)) in shown()


def test_none_but_the_ones_chosen(chosen, monkeypatch):
    from supagent import dashlist, tasks
    from supagent.light import cards

    (shop, old), _charts = chosen
    monkeypatch.setattr(tasks, "dispatch_dash", lambda *a: "played")
    with acting():
        cards.sync(["superset"])
        dashlist.pages_follow("superset", dashlist.set_all("superset", False, "admin"))
        assert not shown() and not dashlist.read_new("superset")
        dashlist.set_active("superset", [item(str(old)).id], True, "admin")
        cards.sync(["superset"])
        assert {b for b, _p in shown()} == {str(old)}
        assert dashlist.set_default("superset", True, "admin") == {"read_new": True} and dashlist.read_new("superset")


def test_a_change_during_a_reading_is_read_again_after_it(chosen, monkeypatch):
    from supagent import dashlist, tasks
    from supagent.light import cards

    sent, turns, slept = [], [{"superset": {"note": "being read already by another task"}}, {"superset": {"dashboards": 2}}], []
    monkeypatch.setattr(tasks, "dispatch_dash", lambda *a: sent.append(a))
    monkeypatch.setattr(cards, "busy", lambda s: True)
    dashlist.pages_follow("superset", {"off": ["9"], "again": []})
    assert sent == [("superset", "chat", [])]
    monkeypatch.setattr(cards, "sync", lambda systems: turns.pop(0))
    monkeypatch.setattr(dashlist.time, "sleep", slept.append)
    assert dashlist.run_job("superset", "chat") == {"dashboards": 2} and slept == [3]


def test_a_list_that_fails_never_stops_the_reading(chosen, monkeypatch):
    from supagent import dashlist
    from supagent.light import cards

    monkeypatch.setattr(dashlist, "listing", lambda s: 1 / 0)
    with acting():
        assert not cards.sync(["superset"])["superset"].get("error") and shown()


def test_the_page_lists_the_three_systems_in_the_light_mode(chosen, app):
    from supagent import dashlist, settings

    client = app.test_client()
    login(client, "admin")
    where = next(r.rule for r in app.url_map.iter_rules() if r.endpoint.endswith(".dashlist_sources"))
    assert [x["name"] for x in client.get(where).get_json()["sources"]] == ["Superset", "Grafana", "Kibana"]
    assert dashlist.sources() == ("superset", "grafana", "osd")
    settings.set_value("light.superset", False)
    assert dashlist.summary("superset")["off"]
    settings.set_value("light.enabled", False)
    assert dashlist.sources() == ("grafana", "osd") and dashlist.summary("osd")["name"] == "OpenSearch Dashboards" and not dashlist.summary("grafana")["off"]
    with pytest.raises(dashlist.ListError):
        dashlist.rows("elsewhere")


def test_the_pages_say_where_to_choose_and_no_more_what_waits_for_review(chosen, app):
    from supagent import settings

    client = app.test_client()
    login(client, "admin")
    pages = {k: v for k, v in (("settings", "/supagent/admin/"), ("dictionary", "/supagent/dictionary/"))}
    got = {k: client.get(v, follow_redirects=True).get_data(as_text=True) for k, v in pages.items()}
    assert "go-review" not in got["settings"] and 'data-go="dashboards"' in got["settings"] and 'data-go="names"' in got["settings"] and "To review" not in got["settings"]
    assert 'data-sub="dashboards"' in got["dictionary"] and got["dictionary"].count('id="dash"') == 1
    settings.set_value("light.enabled", False)
    got = {k: client.get(v, follow_redirects=True).get_data(as_text=True) for k, v in pages.items()}
    assert "go-review" in got["settings"] and 'data-go="names"' not in got["settings"]
    assert 'data-sub="dashboards"' not in got["dictionary"] and got["dictionary"].count('id="dash"') == 1 and 'id="sub-dashboards"' in got["dictionary"]
