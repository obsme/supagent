"""Admin, Editor and Viewer on an installation that is not simple: roles of both names, groups, a role that filters or shows a
dashboard, a backup nobody can read."""
from __future__ import annotations

import json
import types

import pytest

from test_roles_0966 import three  # noqa: F401  (the fixture)


def test_a_setting_nobody_can_read_is_off(ctx, monkeypatch):
    import sqlalchemy as sa
    from superset.extensions import db

    from supagent import roles as R
    from supagent.models import Setting

    db.session.query(Setting).filter(Setting.key == R.SETTING).delete()
    db.session.commit()
    assert R.simple() is False
    db.session.execute(sa.text("INSERT INTO supagent_setting (key, value) VALUES (:k, '{not json')"), {"k": R.SETTING})
    db.session.commit()
    assert R.simple() is False
    db.session.execute(sa.text("DELETE FROM supagent_setting WHERE key = :k"), {"k": R.SETTING})
    db.session.commit()
    monkeypatch.setattr(R, "db", types.SimpleNamespace(engine=types.SimpleNamespace(connect=lambda: 1 / 0)))      # no table yet
    assert R.simple() is False and R._viewer_data_all() is False


def test_the_names_a_configuration_gives():
    from supagent.roles import _named

    assert _named({"group": ["Gamma", ("Alpha",)], "x": {"Admin"}, "n": 3}) == {"Gamma", "Alpha", "Admin"} and _named(None) == set()


@pytest.fixture()
def group(app, three, monkeypatch):  # noqa: F811
    """A Superset with groups: one group holds AI Editor (its own table is played, the installed version has none)."""
    from superset.extensions import db, security_manager as sm

    held = [types.SimpleNamespace(name="data team", roles=[])]
    with app.app_context():
        class Groups:
            pass

        real = db.session.query
        monkeypatch.setattr(sm, "group_model", Groups, raising=False)
        monkeypatch.setattr(db.session, "query", lambda *a: held if a and a[0] is Groups else real(*a))
        held[0].roles = [sm.find_role("AI Editor")]
        yield held[0]


def test_roles_of_both_names_and_a_group(app, group):
    """Editor exists already (made by hand): Alpha's users join it. The group's AI Editor becomes Editor, and all comes back."""
    from superset.extensions import db, security_manager as sm

    from supagent import roles as R
    from supagent.models import Meta

    made = sm.add_role("Editor")
    db.session.commit()
    p = R.plan()
    said = R.text(p)
    assert p["clash"] == ["Editor"] and p["groups"] == {"data team": ["AI Editor"]}
    assert "note: a role Editor exists already" in said and "group 'data team': AI Editor -> Editor" in said
    db.session.merge(Meta(key=R.BACKUP_KEY, value="{an older one"))
    db.session.commit()
    done = R.apply("test")
    assert done["simple"] and "roles are Admin, Editor and Viewer already" in R.text(done)
    assert [r.name for r in group.roles if r.name == "Editor"] == ["Editor"]
    assert sm.find_role("Editor").id == made.id and [r.name for r in sm.find_user(username="erin").roles] == ["Editor"]
    kept = json.loads(db.session.get(Meta, R.BACKUP_KEY).value)
    assert kept["groups"] == {"data team": ["AI Editor"]} and kept["users"]["erin"] == ["AI Editor", "Alpha"]
    with pytest.raises(R.RolesError, match="already"):
        R.apply("test")
    R.undo("test")
    assert [r.name for r in group.roles] == ["AI Editor"] and sorted(r.name for r in sm.find_user(username="erin").roles) == ["AI Editor", "Alpha"]


def test_a_role_in_use_stops_it_and_a_lost_backup_too(app, three):  # noqa: F811
    from superset.connectors.sqla.models import RowLevelSecurityFilter
    from superset.extensions import db, security_manager as sm
    from superset.models.dashboard import Dashboard

    from supagent import roles as R
    from supagent.models import Meta

    with app.app_context():
        viewer = sm.find_role("AI Viewer")
        rule = RowLevelSecurityFilter(name="own country", clause="country = 'FR'", filter_type="Regular", roles=[viewer])
        board = Dashboard(dashboard_title="For the viewers", slug="for-the-viewers", roles=[viewer])
        db.session.add_all([rule, board])
        db.session.commit()
        try:
            assert R.plan()["used"] == {"AI Viewer": ["row level security 'own country'", "dashboard 'For the viewers'"]}
            with pytest.raises(R.RolesError, match="STOP: AI Viewer is used by row level security 'own country'"):
                R.apply("test")
        finally:
            db.session.delete(rule)
            db.session.delete(board)
            db.session.commit()
        db.session.merge(Meta(key=R.BACKUP_KEY, value="{cut"))
        db.session.commit()
        with pytest.raises(R.RolesError, match="nothing to undo"):
            R.undo("test")


def test_every_database_for_the_viewers_when_asked(app, three, monkeypatch):  # noqa: F811
    from superset.extensions import db, security_manager as sm

    from supagent import roles as R
    from supagent.cli import DATA_ALL

    with app.app_context():
        monkeypatch.setattr(R, "_viewer_data_all", lambda: True)
        monkeypatch.setattr(R, "KIND", {**R.KIND, "Nobody": "viewer"})
        role = sm.add_role("Viewer")
        R._complete(sm, "Viewer")
        assert set(DATA_ALL) <= {p.permission.name for p in role.permissions}
        assert R._complete(sm, "Nobody") is None
        db.session.rollback()
        if sm.find_role("Viewer"):
            db.session.delete(sm.find_role("Viewer"))
        db.session.commit()
