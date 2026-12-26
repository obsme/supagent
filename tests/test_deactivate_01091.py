"""(0.10.9.1) A field or a metric the team deactivates in the Data dictionary: the agent and the search never see it
nor use it, the learning leaves it deactivated, a query naming it is sent back."""
from __future__ import annotations

from test_search import clean_knowledge  # noqa: F401  (the fixture)
from test_knowledge import world  # noqa: F401


def test_editors_deactivate_and_activate_from_the_dictionary(clean_knowledge, app):
    from superset.extensions import db

    from supagent.models import KObject
    from conftest import login

    f = db.session.query(KObject).filter_by(kind="field").first()
    if f is None:
        f = db.session.query(KObject).filter_by(kind="label").first()
    oid = f.id
    with app.app_context(), app.test_client() as c:
        login(c, "admin")
        r = c.post(f"/supagent/dictionary/api/objects/{oid}", json={"active": False})
        assert r.status_code == 200 and r.get_json()["deactivated"] is True, r.get_data(as_text=True)[:300]
    db.session.expire_all()
    from supagent.knowledge.deactivate import is_deactivated

    assert is_deactivated(db.session.get(KObject, oid))
