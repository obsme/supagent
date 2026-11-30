"""(0.12.0) The pages' server side: To review without a saved overview is today's list (the piles empty, nothing
sorted, no triage endpoint fails); the Overview tab follows a draft by its time (drafted_at), set by every draft,
saved overview or not."""
from __future__ import annotations

from test_triage_0120 import FakeLLM, _rows, parked  # noqa: F401


def test_review_without_overview_is_as_before(parked):  # noqa: F811
    from conftest import login
    from flask import current_app
    from superset.extensions import db

    from supagent.knowledge import overview
    from supagent.models import Facet

    f = Facet(facet="component", value="rvp-alone", status="proposed", source="admin")
    db.session.add(f)
    db.session.commit()
    try:
        c = current_app.test_client()
        login(c, "admin")
        before = c.get("/supagent/admin/api/review?limit=50").get_json()
        assert "rvp-alone" in {v["value"] for v in before.get("values") or []}
        for step in ("none", "draft"):                     # nothing saved, then a draft never saved: no overview
            if step == "draft":
                overview.draft(llm=FakeLLM())
            r = c.get("/supagent/admin/api/triage")
            got = r.get_json()
            assert r.status_code == 200 and got["has_overview"] is False and got["stale"] is False
            assert got["piles"] == {"fits": [], "contradicts": [], "unknown": []}
            r = c.post("/supagent/admin/api/triage/sort", json={})
            assert r.status_code == 200 and r.get_json() == {"sorting": False, "skipped": "no overview saved"}
            r = c.post("/supagent/admin/api/triage/decide",
                       json={"group": "any", "verdict": "fits", "approve": True, "preview": True})
            assert r.status_code == 200 and r.get_json() == {"preview": True, "links": 0, "values": 0, "tags": 0}
            assert _rows() == {}
            after = c.get("/supagent/admin/api/review?limit=50").get_json()
            assert after["counts"] == before["counts"] and after["waiting"] == before["waiting"]
            assert [v["id"] for v in after["values"]] == [v["id"] for v in before["values"]]
    finally:
        db.session.rollback()
        db.session.query(Facet).filter(Facet.value == "rvp-alone").delete(synchronize_session=False)
        db.session.commit()


def test_every_draft_says_its_time(parked):  # noqa: F811
    """The tab waits for the draft until its time changes: drafted_at is set by a first draft (written as the
    overview, no draft beside it, draft_at null) and by a draft beside a saved overview."""
    from supagent.knowledge import overview

    overview.draft(llm=FakeLLM())
    first = overview.get()
    assert first["draft"] is None and first["draft_at"] is None and first["drafted_at"] is not None
    overview.save(first["structure"], "admin")
    assert overview.get()["drafted_at"] == first["drafted_at"]
    overview.draft(llm=FakeLLM())
    again = overview.get()
    assert again["draft"] is not None and again["drafted_at"] == again["draft_at"]
    assert again["drafted_at"] > first["drafted_at"]


def test_the_piles_say_a_sort_is_running(parked):  # noqa: F811
    """GET /api/triage says sorting while a run of kind triage runs (the page waits for its piles), not for another
    kind of run."""
    from conftest import login
    from flask import current_app
    from superset.extensions import db

    from supagent.models import Run

    db.session.query(Run).filter(Run.status.in_(("running", "stopping"))).update({"status": "done"})
    db.session.commit()
    c = current_app.test_client()
    login(c, "admin")
    assert c.get("/supagent/admin/api/triage").get_json()["sorting"] is False
    try:
        for kind, said in (("learn", False), ("triage", True)):
            run = Run(kind=kind, reason="manual", status="running", stats={})
            db.session.add(run)
            db.session.commit()
            assert c.get("/supagent/admin/api/triage").get_json()["sorting"] is said, kind
            run.status = "done"
            db.session.commit()
        assert c.get("/supagent/admin/api/triage").get_json()["sorting"] is False
    finally:
        db.session.rollback()
        db.session.query(Run).filter(Run.status == "running").update({"status": "done"})
        db.session.commit()


def test_the_piles_say_sorting_while_a_classification_will_sort(parked):  # noqa: F811
    """GET /api/triage says sorting while a classify run runs and an overview is saved (it sorts at its end); a
    classify run without a saved overview sorts nothing."""
    from conftest import login
    from flask import current_app
    from superset.extensions import db

    from supagent.knowledge import overview
    from supagent.models import Overview, Run

    db.session.query(Run).filter(Run.status.in_(("running", "stopping"))).update({"status": "done"})
    db.session.commit()
    c = current_app.test_client()
    login(c, "admin")
    run = Run(kind="classify", reason="manual", status="running", stats={})
    db.session.add(run)
    db.session.commit()
    try:
        assert c.get("/supagent/admin/api/triage").get_json()["sorting"] is False      # no overview saved
        overview.save({"projects": []}, "admin")
        assert c.get("/supagent/admin/api/triage").get_json()["sorting"] is True
    finally:
        db.session.rollback()
        db.session.query(Run).filter(Run.status == "running").update({"status": "done"})
        db.session.query(Overview).delete(synchronize_session=False)
        db.session.commit()
