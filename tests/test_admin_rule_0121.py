"""(0.12.1) One meaning of admin: the pages (views._is_admin) and the agent (roles.is_ai_admin) agree."""
import pytest
from flask import g

from supagent import roles, views

ROLE = "Settings Holder 0121"


@pytest.fixture()
def holder(ctx):
    from superset.extensions import db, security_manager as sm

    role = sm.find_role(ROLE) or sm.add_role(ROLE)
    sm.add_permission_role(role, sm.find_permission_view_menu("can_write", views.ADMIN_VIEW)
                           or sm.add_permission_view_menu("can_write", views.ADMIN_VIEW))
    user = sm.find_user(username="holder0121") or sm.add_user(
        "holder0121", "h", "Test", "holder0121@example.com", [sm.find_role("Gamma"), role], password="x")
    db.session.commit()
    yield user
    db.session.delete(sm.find_user(username="holder0121"))
    db.session.delete(sm.find_role(ROLE))
    db.session.commit()


def _page(app, username):
    from superset.extensions import security_manager as sm

    with app.test_request_context():
        g.user = sm.find_user(username=username)
        return views._is_admin()


@pytest.mark.parametrize("name,want", [("holder0121", True), ("alice", False), ("admin", True), ("nobody", False),
                                       ("no-such-user", False)])
def test_one_rule(ctx, holder, name, want):
    assert roles.is_ai_admin(name) is want
    assert _page(ctx, name) is want


def test_no_user_logged_in(ctx):
    with ctx.test_request_context():
        g.user = None
        assert views._is_admin() is False


def test_configured_admin_role(ctx, monkeypatch):
    from superset.extensions import db, security_manager as sm

    boss, fake = sm.add_role("Boss 0121"), sm.find_role("Admin")
    users = {}
    for name, role in (("boss0121", boss), ("fake0121", fake)):
        users[name] = sm.add_user(name, name, "Test", f"{name}@example.com", [role], password="x")
    db.session.commit()
    try:
        monkeypatch.setattr(type(sm._get_current_object()), "auth_role_admin", property(lambda self: "Boss 0121"))   # a read-only property
        fake.permissions = []          # not committed: the literal Admin role holds every permission, so only its name is tested
        for name, want in (("boss0121", True), ("fake0121", False)):
            assert roles.is_ai_admin(name) is want
            assert _page(ctx, name) is want
    finally:
        monkeypatch.undo()
        db.session.rollback()
        for name in users:
            db.session.delete(sm.find_user(username=name))
        db.session.delete(sm.find_role("Boss 0121"))
        db.session.commit()


@pytest.mark.parametrize("via", ["Admin", ROLE])
def test_a_role_through_a_group(ctx, holder, via):
    """(0.12.1) FAB gives a user the roles of its groups too (security_manager.get_user_roles): the configured admin
    role, or a role holding can_write on the admin view, through a group only is admin."""
    from superset.extensions import db, security_manager as sm

    user = sm.add_user("grouped0121", "g", "Test", "grouped0121@example.com", [sm.find_role("Gamma")], password="x")
    group = sm.add_group("Group 0121", "Group 0121", "test", roles=[sm.find_role(via)], users=[user])
    db.session.commit()
    try:
        assert not any(r.name == via for r in user.roles)          # not one of its own roles
        assert roles.is_ai_admin("grouped0121") is True
        assert _page(ctx, "grouped0121") is True
    finally:
        db.session.delete(group)
        db.session.delete(sm.find_user(username="grouped0121"))
        db.session.commit()


def test_the_page_rule_is_fail_closed(ctx, monkeypatch):
    """(0.12.1) _is_admin: False on any failure, outside an app context too."""
    with ctx.test_request_context():
        g.user = type("U", (), {"username": "admin"})()
        monkeypatch.setattr(roles, "is_ai_admin", lambda name: 1 / 0)
        assert views._is_admin() is False
    monkeypatch.undo()
    import threading

    got = []
    t = threading.Thread(target=lambda: got.append(views._is_admin()))   # no app context in a new thread
    t.start()
    t.join()
    assert got == [False]
