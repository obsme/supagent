"""A real Superset app on a temporary SQLite database, with supagent registered, users and
roles set up once per test session."""

from __future__ import annotations

import os
import sys
import tempfile

import pytest

# (0.19.0) the code of this tree and no other: with an editable install of another version, a file that is missing here was taken from there in silence, the
# tests passed, and the package would have failed at its first use
sys.meta_path[:] = [f for f in sys.meta_path if not str(getattr(f, "__module__", "")).startswith("__editable___supagent")]

_TMP = tempfile.mkdtemp(prefix="supagent-tests-")
_CONFIG = os.path.join(_TMP, "superset_config.py")
with open(_CONFIG, "w", encoding="utf-8") as fh:
    fh.write(f'''
SQLALCHEMY_DATABASE_URI = "sqlite:///{_TMP}/superset.db"
SECRET_KEY = "supagent-tests-" + "x" * 32
WTF_CSRF_ENABLED = False
TALISMAN_ENABLED = False
TESTING = True
SUPAGENT_KNOWLEDGE_APPLY_BACKGROUND = False   # saves apply at once (the background has its own test)
SUPAGENT_MAP_HINTS_BACKGROUND = False         # the map's sentences read at once (the background has its own test)
SUPAGENT_DOCS_SINGLE_PAGE = False
from supagent import init_app as FLASK_APP_MUTATOR
''')
os.environ["SUPERSET_CONFIG_PATH"] = _CONFIG
os.environ["SUPERSET_HOME"] = _TMP

PASSWORD = "test-password-1"


@pytest.fixture(scope="session")
def app():
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from superset.extensions import appbuilder, db, security_manager as sm

        from supagent.cli import ROLE, _role_permissions
        from supagent.models import create_or_upgrade

        import superset
        from flask_migrate import upgrade

        upgrade(directory=os.path.join(os.path.dirname(superset.__file__), "migrations"))   # superset db upgrade
        create_or_upgrade()
        appbuilder.add_permissions(update_perms=True)
        sm.sync_role_definitions()
        role = sm.find_role(ROLE) or sm.add_role(ROLE)
        for perm, view in _role_permissions():
            pvm = sm.find_permission_view_menu(perm, view) or sm.add_permission_view_menu(perm, view)
            sm.add_permission_role(role, pvm)
        for name, roles in (("admin", ["Admin"]), ("alice", ["Gamma", ROLE]), ("bob", ["Gamma", ROLE]),
                            ("nobody", ["Gamma"])):
            if sm.find_user(username=name) is None:
                sm.add_user(name, name, "Test", f"{name}@example.com", [sm.find_role(r) for r in roles],
                            password=PASSWORD)
        db.session.commit()
        db.session.remove()
        import supagent.light.agent  # noqa: F401  (imported once as the app does: before any test patches)
    yield app                    # no context held open: every request and test has its own g


@pytest.fixture(autouse=True)
def own_past():
    """What a test read of the past (kept an hour, light.reading) says nothing to the next one."""
    reading = sys.modules.get("supagent.light.reading")
    if reading is not None:
        reading._PAST.clear()
        reading._SLOW.clear()
    yield


@pytest.fixture(autouse=True)
def own_databases(request):
    """The databases of Superset that other files left say nothing of what this person may query (a test of that is marked `their_databases`)."""
    curated = sys.modules.get("supagent.knowledge.curated")
    with pytest.MonkeyPatch.context() as patch:              # (its own: the test's is undone while its context is open)
        if curated is not None and request.node.get_closest_marker("their_databases") is None:
            patch.setattr(curated, "databases_here", lambda: [])
        yield


def pytest_configure(config):
    config.addinivalue_line("markers", "their_databases: the databases of Superset are read as they are")


@pytest.fixture(scope="module", autouse=True)
def own_tables(request):
    """Each file begins with supagent's tables as the installation leaves them: what another file left there (a run still
    open, a setting, a fact) decides nothing, whatever the order the files run in."""
    # (all the tests of the file, not its first one: else what the others leave would be taken for the installation's state)
    if not _FIRST and not any({"app", "ctx"} & set(getattr(i, "fixturenames", ())) for i in request.session.items if getattr(i, "module", None) is request.module):
        yield
        return
    app = request.getfixturevalue("app")
    with app.app_context():
        from superset.extensions import db

        tables = [t for t in reversed(db.metadata.sorted_tables) if t.name.startswith("supagent_")]
        db.session.rollback()
        if not _FIRST:
            _FIRST.update({t.name: [dict(r._mapping) for r in db.session.execute(t.select())] for t in tables})
        else:
            for t in tables:
                db.session.execute(t.delete())
            for t in reversed(tables):
                if _FIRST.get(t.name):
                    db.session.execute(t.insert(), _FIRST[t.name])
            db.session.commit()
            _forget()
        db.session.remove()
    yield


def _forget() -> None:
    """What the modules keep in memory of the tables (they compare counts and dates, the same again after a reset)."""
    import sys

    for name, module in list(sys.modules.items()):
        kept = getattr(module, "_CACHE", None) if name.startswith("supagent") else None
        if isinstance(kept, dict):
            if "at" in kept or "stamp" in kept:
                kept.update({k: v for k, v in (("at", 0.0), ("stamp", None)) if k in kept})
            else:
                kept.clear()
    entities = sys.modules.get("supagent.light.entities")
    if entities is not None:                                 # the map and the names of the servers with their domain
        entities._SHORT = {}
        if entities._STATE["thread"] is not None:
            entities._STATE["thread"].join(20)
        entities._STATE.update(atlas=None, checked=0.0, thread=None, failed=False)
        entities._NEAR.clear()
        entities._PAIRS.clear()
        entities.edits._KEPT.clear()
    docs = sys.modules.get("supagent.light.docs")
    if docs is not None:
        docs._KEPT.clear()
    texts = sys.modules.get("supagent.light.texts")
    if texts is not None:                                    # what the documents say, and the thread that reads them
        if texts._STATE["thread"] is not None:
            texts._STATE["thread"].join(20)
        texts._STATE.update(texts=None, thread=None, alone="")
    sorting = sys.modules.get("supagent.light.sorting")
    if sorting is not None:
        sorting._STATE.clear()
    reading = sys.modules.get("supagent.light.reading")
    if reading is not None:                                  # the panels read: two played platforms have the same panel, at the same hour
        for kept in (reading._READ, reading._PAST, reading._SLOW):
            kept.clear()


_FIRST: dict[str, list[dict]] = {}


@pytest.fixture()
def ctx(app):
    with app.app_context():
        yield app
        from superset.extensions import db

        db.session.rollback()
        db.session.remove()


def login(client, user: str) -> None:
    r = client.post("/login/", data={"username": user, "password": PASSWORD}, follow_redirects=False)
    assert r.status_code in (200, 302), r.status_code
