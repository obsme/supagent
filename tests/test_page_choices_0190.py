"""(0.19.0) What the pages let a person choose and refuse: the dashboards the agent reads, notes shared or not, settings, what a role may not do."""
from __future__ import annotations

import pytest

from conftest import login

C, S = "/supagent/api/", "/supagent/admin/api/"


@pytest.fixture()
def call(ctx, app):
    """call(user, method, path, body) -> (status, json)."""
    from flask import g

    def go(user, method, path, body=None):
        for key in ("_login_user", "user"):
            if hasattr(g, key):
                delattr(g, key)
        c = app.test_client()
        login(c, user)
        r = c.open(path, method=method, json=body if body is not None else ({} if method != "GET" else None))
        return r.status_code, r.get_json(silent=True) or {}
    return go


# ---- the dashboards the agent reads
@pytest.fixture()
def boards(ctx):
    """OpenSearch Dashboards: two dashboards that share a visualization; Grafana: one dashboard and its panel."""
    from superset.extensions import db

    from supagent.models import DashItem

    def empty():
        db.session.rollback()
        db.session.query(DashItem).delete()
        db.session.commit()

    empty()
    rows = [DashItem(source="osd", kind="dashboard", ref=r, title=t, active=True) for r, t in (("d1", "Orders"), ("d2", "Payments"))]
    rows += [DashItem(source="osd", kind="visualization", ref=r, title=t, parents=p, active=True) for r, t, p in (("v1", "Late", ["d1"]), ("v2", "Both", ["d1", "d2"]), ("v3", "Of a gone one", ["d0"]))]
    rows += [DashItem(source="grafana", kind="dashboard", ref="g1", title="Hosts", active=True), DashItem(source="grafana", kind="panel", ref="g1#1", parent="g1", title="CPU", active=True)]
    db.session.add_all(rows)
    db.session.commit()
    yield {r.ref: r.id for r in rows}
    empty()


def _active(*refs):
    from superset.extensions import db

    from supagent.models import DashItem

    db.session.expire_all()
    return [bool(db.session.query(DashItem.active).filter_by(ref=r).scalar()) for r in refs]


def test_a_dashboard_no_more_read_takes_its_own_charts_with_it(boards):
    from supagent import dashlist as D

    D.set_active("osd", [boards["d1"]], False, "admin")
    assert _active("d1", "v1", "v2", "v3") == [False, False, True, True]                 # v2 is on another dashboard, still read
    D.set_active("osd", [boards["d2"]], False, "admin")
    assert _active("v2") == [False]
    D.set_active("osd", [boards["d1"]], True, "admin")
    assert _active("d1", "v1", "v2", "d2") == [True, True, True, False]
    with pytest.raises(D.ListError, match="list it again"):
        D.set_active("osd", [999999], True, "admin")


def test_the_list_says_where_each_chart_is(boards):
    from supagent import dashlist as D

    rows = {r["title"]: r for r in D.children("osd", "d1")}
    assert set(rows) == {"Late", "Both"} and [x["title"] for x in rows["Both"]["dashboards"]] == ["Orders", "Payments"]
    got = {r["title"]: r for r in D.rows("osd", kind="visualization")["rows"]}
    assert got["Of a gone one"]["dashboards"] == [{"ref": "d0", "title": "d0"}]
    assert D.rows("grafana", kind="panel")["rows"][0]["dashboard"] == "Hosts" and [r["title"] for r in D.children("grafana", "g1")] == ["CPU"]


def test_everything_or_nothing_and_what_comes_next(boards, call):
    from supagent import dashlist as D

    before = D.read_new("osd")
    try:
        code, got = call("admin", "POST", S + "dashlist/osd/all", {"active": False})
        assert code == 200, got
        assert _active("d1", "d2", "v1", "v2", "v3") == [False] * 5 and D.read_new("osd") is False
        code, got = call("admin", "POST", S + "dashlist/osd/default", {"active": True})
        assert code == 200 and D.read_new("osd") is True and _active("d1") == [False]                     # only the ones that come
        code, got = call("admin", "POST", S + "dashlist/osd/matching", {"active": True, "q": "pay"})
        assert code == 200 and _active("d1", "d2") == [False, True]
    finally:
        D.set_default("osd", before, "admin")


@pytest.mark.parametrize("path,body,said", [("dashlist/osd/set", {"active": True, "ids": []}, "ids"), ("dashlist/osd/set", {"active": True, "ids": ["x"]}, "ids"), ("dashlist/osd/all", {"active": "yes"}, "true or false"),
                                            ("dashlist/nothing/all", {"active": True}, ""), ("dashlist/osd/set", {"active": True, "ids": [999999]}, "list it again")])
def test_a_wrong_choice_is_told(boards, call, path, body, said):
    code, got = call("admin", "POST", S + path, body)
    assert code == 400 and said in got["error"], got


# ---- the settings
def test_settings_are_saved_one_by_one(call):
    from supagent import settings

    number = next(s for s in settings.BY_KEY.values() if s.kind == "int")
    secret = next(s for s in settings.BY_KEY.values() if s.secret)
    value = settings.get(number.key)
    code, got = call("admin", "POST", S + "settings", {"settings": {number.key: "a word", "no.such": 1, secret.key: ""}})
    assert code == 400 and set(got["errors"]) == {number.key, "no.such"} and got["errors"]["no.such"] == "unknown setting" and not got["saved"], got      # an empty password box keeps the secret
    code, got = call("admin", "POST", S + "settings", {"settings": {number.key: value, "no.such": 1}})
    assert code == 200 and got["saved"] == [number.key] and settings.get(number.key) == value
    assert call("admin", "POST", S + "settings", {"settings": [1]})[0] == 400


# ---- what a role may not do is refused by the server, not only hidden on the page
@pytest.mark.parametrize("path,body", [("dashlist/osd/all", {"active": False}), ("settings", {"settings": {}}), ("test-source/grafana", {}), ("check", {}), ("boards", {})])
def test_an_admins_button_is_refused_to_the_others(call, path, body):
    assert call("alice", "POST", S + path, body)[0] == 403


# ---- the notes
def test_a_note_for_oneself_then_for_a_group(call, ctx):
    from superset.extensions import db

    from supagent.models import Note

    path = C + "notes"
    code, got = call("admin", "POST", path, {"text": "The zq batch starts at 02:00", "scope": "user"})
    assert code == 200, got
    nid = (got.get("note") or got)["id"]
    try:
        for body, said in (({"scope": "group"}, "the group"), ({"scope": "group", "group": "no-such"}, "no group")):
            code, got = call("admin", "POST", f"{path}/{nid}", body)
            assert code == 400 and said in got["error"], got
        assert call("admin", "POST", f"{path}/{nid}", {"scope": "nothing"})[0] == 400
        assert call("admin", "POST", f"{path}/{nid}", {"scope": "team"})[0] == 200
        assert call("alice", "POST", f"{path}/999999", {"text": "x"})[0] == 404
    finally:
        db.session.rollback()
        db.session.query(Note).filter_by(id=nid).delete()
        db.session.commit()
