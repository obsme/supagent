"""(0.12.0) Sorting To review against the admin's saved overview: the waiting links, values and tags in groups (one
pair of fields of the data, one kind pair...), each item fits, contradicts or can't tell, by the rules first then the
LLM once per group (bounded). Sorting writes supagent_triage rows only: never a value, a link or a tag."""
from __future__ import annotations

import datetime as dt
import json

import pytest

PARKED = "parked-0120"           # the waiting items of other tests, set aside while one of these runs


def _wipe_rows():
    from superset.extensions import db

    from supagent.models import Overview, Triage

    db.session.rollback()
    db.session.query(Triage).delete(synchronize_session=False)
    db.session.query(Overview).delete(synchronize_session=False)
    db.session.commit()


@pytest.fixture()
def parked(ctx):
    """Only this test's items wait: the ones other tests left waiting are set aside meanwhile, then put back."""
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    db.session.rollback()
    kept = {}
    for model in (Facet, Link, Tag):
        kept[model] = [i for (i,) in db.session.query(model.id).filter(model.status == "proposed")]
        if kept[model]:
            db.session.query(model).filter(model.id.in_(kept[model])).update({"status": PARKED},
                                                                              synchronize_session=False)
    db.session.commit()
    _wipe_rows()
    yield
    db.session.rollback()
    for model, ids in kept.items():
        if ids:
            db.session.query(model).filter(model.id.in_(ids)).update({"status": "proposed"},
                                                                      synchronize_session=False)
    db.session.commit()
    _wipe_rows()


def _wipe_world():
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    db.session.rollback()
    ids = [f.id for f in db.session.query(Facet).filter(Facet.value.like("tri-%"))]
    refs = [f"facet:{i}" for i in ids]
    db.session.query(Link).filter(Link.a_ref.in_(refs or ["-"]) | Link.b_ref.in_(refs or ["-"])).delete(
        synchronize_session=False)
    db.session.query(Tag).filter(Tag.facet_id.in_(ids or [-1])).delete(synchronize_session=False)
    db.session.query(Facet).filter(Facet.id.in_(ids or [-1])).delete(synchronize_session=False)
    db.session.commit()


def _facets(*specs):
    from superset.extensions import db

    from supagent.models import Facet

    f = {}
    for cat, name, status in specs:
        f[name] = Facet(facet=cat, value=name, status=status, source="admin")
        db.session.add(f[name])
    db.session.flush()
    return f


def _link(f, a, b, kind, status="proposed", source="llm", **kw):
    from superset.extensions import db

    from supagent.models import Link

    x = Link(a_ref=f"facet:{f[a].id}", b_ref=f"facet:{f[b].id}", kind=kind, status=status, source=source, **kw)
    db.session.add(x)
    db.session.flush()
    return x


def _structure(f, apart=True, linked=True):
    return {"projects": [
        {"key": "shop", "name": "tri-shop", "value_id": f["tri-shop"].id,
         "parts": [f["tri-cart"].id, f["tri-new"].id], "suggested": []},
        {"key": "ledger", "name": "tri-ledger", "value_id": f["tri-ledger"].id, "parts": [f["tri-books"].id]},
        {"key": "lone", "name": "tri-lone", "value_id": f["tri-lone"].id, "parts": []}],
        "links": [{"from": "shop", "to": "ledger", "what": "pays", "both_ways": False}] if linked else [],
        "apart": [["shop", "lone"]] if apart else [], "rules": [], "notes": ""}


@pytest.fixture()
def world(parked):
    """Three projects in a saved overview: shop (cart, and the waiting value new the admin ticked), ledger (books)
    linked from shop, lone kept apart from shop; tool and stray are in no project. Waiting: the value new, a link
    inside shop, one from shop to ledger, one from shop to lone, one from stray to tool (no rule), a tag."""
    from superset.extensions import db

    from supagent.knowledge import overview
    from supagent.models import Tag

    _wipe_world()
    f = _facets(("application", "tri-shop", "approved"), ("application", "tri-ledger", "approved"),
                ("application", "tri-lone", "approved"), ("component", "tri-cart", "approved"),
                ("component", "tri-books", "approved"), ("component", "tri-new", "proposed"),
                ("component", "tri-tool", "approved"), ("component", "tri-stray", "approved"))
    x = {"inside": _link(f, "tri-cart", "tri-new", "calls"),
         "joined": _link(f, "tri-books", "tri-cart", "calls"),
         "apart": _link(f, "tri-cart", "tri-lone", "calls"),
         "none": _link(f, "tri-stray", "tri-tool", "calls")}
    tag = Tag(ref="entry:987654", facet_id=f["tri-tool"].id, status="proposed", source="llm", confidence=0.5)
    db.session.add(tag)
    db.session.add(Tag(ref="entry:987655", facet_id=f["tri-new"].id, status="proposed", source="llm",
                       confidence=0.5))                   # under a waiting value: not in To review, not sorted
    db.session.commit()
    overview.save(_structure(f), "admin")
    yield {"f": {k: v.id for k, v in f.items()}, "links": {k: v.id for k, v in x.items()}, "tag": tag.id}
    _wipe_world()


@pytest.fixture()
def groups(parked):
    """A saved overview (one project) and 3 groups of 10 waiting data links between values in no project."""
    from superset.extensions import db

    from supagent.knowledge import overview

    _wipe_world()
    specs = [("application", "tri-shop", "approved"), ("component", "tri-cart", "approved"),
             ("application", "tri-ledger", "approved"), ("component", "tri-books", "approved"),
             ("component", "tri-new", "approved"), ("application", "tri-lone", "approved"),
             ("component", "tri-hub", "approved")]
    specs += [("component", f"tri-u{i}", "approved") for i in range(10)]
    f = _facets(*specs)
    for g in ("g1", "g2", "g3"):
        for i in range(10):
            _link(f, f"tri-u{i}", "tri-hub", f"k{g}", source="data", pattern=f"data|obj{g}|FA|FB|k{g}",
                  evidence=f"obj{g}: FA v{i} with FB hub in 3 documents")
    db.session.commit()
    overview.save(_structure(f, apart=False, linked=False), "admin")
    yield f
    _wipe_world()


class FakeLLM:
    def __init__(self, verdict="fits", fail=None, meanwhile=None):
        self.asked: list[str] = []
        self.verdict, self.fail, self.meanwhile = verdict, fail, meanwhile

    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
        self.asked.append(messages[-1]["content"])
        if self.meanwhile is not None:                # what happens while the LLM answers
            self.meanwhile()
            self.meanwhile = None
        if self.fail is not None:
            raise self.fail
        return {"content": json.dumps({"verdict": self.verdict, "reason": "the model says so"})}


def _rows():
    from superset.extensions import db

    from supagent.models import Triage

    db.session.expire_all()
    return {r.item_ref: r for r in db.session.query(Triage)}


def _map_state():
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    db.session.expire_all()
    return (sorted((f.id, f.facet, f.value, f.status, f.description, f.reviewed_by) for f in db.session.query(Facet)),
            sorted((x.id, x.a_ref, x.b_ref, x.kind, x.status, x.reviewed_by, x.pattern)
                   for x in db.session.query(Link)),
            sorted((t.id, t.ref, t.facet_id, t.status, t.reviewed_by) for t in db.session.query(Tag)))


@pytest.fixture()
def max_calls(monkeypatch):
    from supagent import settings

    real = settings.get
    bound = {"n": 40}
    monkeypatch.setattr(settings, "get", lambda key: bound["n"] if key == "triage.max_llm_calls" else real(key))
    return bound


# --------------------------------------------------------------------------------------------------------------- #
def test_group_key_of_a_data_link_from_its_pattern_and_from_old_evidence(world):
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Facet, Link, Tag

    f = world["f"]
    a, b = f"facet:{f['tri-stray']}", f"facet:{f['tri-tool']}"
    assert triage.group_key(Link(a_ref=a, b_ref=b, kind="part_of", source="data",
                                 pattern="data|jobs|NODE|APPLICATION|part_of")) == "data|jobs|NODE|APPLICATION|part_of"
    old = Link(a_ref=a, b_ref=b, kind="part_of", source="data",
               evidence="jobs-*: NODE web 01 with APPLICATION the shop in 42 documents")
    assert triage.group_key(old) == "data|jobs-*|NODE|APPLICATION|part_of"
    metric = Link(a_ref=a, b_ref=b, kind="runs_on", source="data",
                  evidence="node_cpu: instance web01:9100 with job node in 7 series")
    assert triage.group_key(metric) == "data|node_cpu|instance|job|runs_on"
    assert triage.group_key(Link(a_ref=a, b_ref=b, kind="calls", source="data",
                                 evidence="jobs: something else")) == "data|jobs|?|?|calls"
    assert triage.group_key(Link(a_ref=a, b_ref=b, kind="calls", source="data")) == "data|?|?|?|calls"
    assert triage.group_key(Link(a_ref=a, b_ref=f"facet:{f['tri-shop']}", kind="part_of",
                                 source="llm")) == "llm|component|application|part_of"
    assert triage.group_key(Link(a_ref="entry:3", b_ref=b, kind="about", source="docs")) == "docs|entry|component|about"
    assert triage.group_key(db.session.get(Facet, f["tri-new"])) == "value|component|admin"
    assert triage.group_key(db.session.get(Tag, world["tag"])) == f"tag|{f['tri-tool']}"
    assert triage.words("data|jobs|NODE|APPLICATION|part_of") == "NODE of jobs with APPLICATION: part of"


def test_rules_fit_a_link_inside_one_project(world):
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Facet, Link

    assert triage.rule_verdict(db.session.get(Link, world["links"]["inside"])) == ("fits", "both in tri-shop")
    # the waiting value the admin moved into shop's parts
    assert triage.rule_verdict(db.session.get(Facet, world["f"]["tri-new"])) == ("fits",
                                                                                 "you listed it under tri-shop")
    assert triage.rule_verdict(db.session.get(Link, world["links"]["none"])) is None


def test_rules_contradict_a_link_between_apart_projects(world):
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Link

    assert triage.rule_verdict(db.session.get(Link, world["links"]["apart"])) == (
        "contradicts", "you said tri-shop and tri-lone do not interact")


def test_rules_fit_a_link_the_overview_states(world):
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Link

    # books (ledger) -> cart (shop): the overview's link shop -> ledger joins them (either way)
    assert triage.rule_verdict(db.session.get(Link, world["links"]["joined"])) == (
        "fits", "tri-shop → tri-ledger in your overview")


def test_sort_writes_rows_only(world):
    from supagent.knowledge import triage

    before = _map_state()
    llm = FakeLLM("contradicts")
    out = triage.sort(llm=llm)
    assert _map_state() == before                                 # no value, link or tag changed
    rows = _rows()
    L, f = world["links"], world["f"]
    want = {f"link:{L['inside']}", f"link:{L['joined']}", f"link:{L['apart']}", f"link:{L['none']}",
            f"facet:{f['tri-new']}", f"tag:{world['tag']}"}
    assert set(rows) == want and out["items"] == 6         # the tag under the waiting value new: no row
    assert (rows[f"link:{L['inside']}"].verdict, rows[f"link:{L['inside']}"].by) == ("fits", "rules")
    assert rows[f"link:{L['apart']}"].verdict == "contradicts"
    assert (rows[f"link:{L['none']}"].verdict, rows[f"link:{L['none']}"].by) == ("contradicts", "llm")
    from supagent.knowledge import overview

    assert {r.overview_hash for r in rows.values()} == {overview.saved_hash()}
    assert out["fits"] == 3 and out["contradicts"] == 3 and out["unknown"] == 0
    # two groups had items without a rule verdict: the link stray -> tool (llm|component|component|calls also holds
    # the ruled ones) and the tag
    assert out["llm_calls"] == 2 == len(llm.asked)
    assert all("tri-shop" in a for a in llm.asked)                # the overview goes with each question
    again = triage.sort(llm=llm)                                  # sorted again: the same rows, the LLM not asked
    assert set(_rows()) == want and again["llm_calls"] == 0 and len(llm.asked) == 2


def test_sort_without_overview_does_nothing(parked):
    from superset.extensions import db

    from supagent.knowledge import overview, triage
    from supagent.models import Facet

    _wipe_world()
    try:
        db.session.add(Facet(facet="component", value="tri-alone", status="proposed", source="admin"))
        db.session.commit()
        overview.draft(llm=FakeLLM())                             # a draft never saved is no overview
        llm = FakeLLM()
        out = triage.sort(llm=llm)
        assert out["items"] == 0 and out["llm_calls"] == 0 and _rows() == {} and llm.asked == []
        got = triage.piles()
        assert got["piles"] == {"fits": [], "contradicts": [], "unknown": []} and got["stale"] is False
    finally:
        _wipe_world()


def test_llm_once_per_group_and_bounded(groups, max_calls):
    from supagent.knowledge import triage

    llm = FakeLLM("fits")
    out = triage.sort(llm=llm)
    assert out["items"] == 30 and out["groups"] == 3 and out["llm_calls"] == 3 == len(llm.asked)
    assert out["fits"] == 30
    assert sum("FA v" in a for a in llm.asked) == 3                # examples go with each question
    assert all(a.count("FA v") <= 5 for a in llm.asked)            # up to 5 examples
    from superset.extensions import db

    from supagent.models import Triage

    db.session.query(Triage).delete()
    db.session.commit()
    max_calls["n"] = 2
    llm = FakeLLM("fits")
    out = triage.sort(llm=llm)
    assert out["llm_calls"] == 2 == len(llm.asked) and out["fits"] == 20 and out["unknown"] == 10
    asked = [k for k in ("objg1", "objg2", "objg3") if any(k in a for a in llm.asked)]
    assert asked == ["objg1", "objg2"]                            # the same size: in the order of their keys
    rest = [r for r in _rows().values() if r.group_key == "data|objg3|FA|FB|kg3"]
    assert len(rest) == 10 and {(r.verdict, r.reason, r.by) for r in rest} == {
        ("unknown", "not looked at: the limit of this sort", "none")}
    piles = triage.piles()["piles"]
    assert [g["key"] for g in piles["unknown"]] == ["data|objg3|FA|FB|kg3"]
    g = piles["unknown"][0]
    assert g["count"] == 10 and g["words"] == "FA of objg3 with FB: kg3" and g["use"] == 0
    assert len(g["examples"]) == 3 and all("tri-u" in e and "tri-hub" in e for e in g["examples"])


def test_llm_failure_leaves_unknown(groups):
    from supagent.knowledge import triage
    from supagent.llm import LLMError

    llm = FakeLLM(fail=LLMError("connection refused"))
    out = triage.sort(llm=llm)
    assert len(llm.asked) == 1 and out["llm_calls"] == 1          # not asked again once it failed
    rows = _rows()
    assert len(rows) == 30 and {r.verdict for r in rows.values()} == {"unknown"}
    assert out["unknown"] == 30 and "llm_error" in out
    assert all(r.reason.startswith("not looked at: the LLM") and r.by == "none" for r in rows.values())


def test_rows_of_an_older_overview_are_stale(world):
    from superset.extensions import db

    from supagent.knowledge import overview, triage
    from supagent.models import Facet

    triage.sort(llm=FakeLLM())
    got = triage.piles()
    assert got["stale"] is False and got["overview_hash"] == overview.saved_hash()
    assert [g["reason"] for g in got["piles"]["contradicts"]] == ["you said tri-shop and tri-lone do not interact"]
    f = {k: db.session.get(Facet, v) for k, v in world["f"].items()}
    overview.save(_structure(f, apart=False), "admin")            # saved again with a change
    got = triage.piles()
    assert got["stale"] is True and got["overview_hash"] == overview.saved_hash()
    triage.sort(llm=FakeLLM("unknown"))
    got = triage.piles()
    assert got["stale"] is False and got["piles"]["contradicts"] == []


def test_a_decided_item_leaves_its_group(groups):
    from conftest import login
    from flask import current_app
    from superset.extensions import db

    from supagent.knowledge import triage

    triage.sort(llm=FakeLLM())
    key = "data|objg1|FA|FB|kg1"
    pile = {g["key"]: g for g in triage.piles()["piles"]["fits"]}
    assert pile[key]["count"] == 10
    one = sorted(int(ref.split(":")[1]) for ref, r in _rows().items() if r.group_key == key)[0]
    c = current_app.test_client()
    login(c, "admin")
    assert c.post(f"/supagent/admin/api/links/{one}", json={"status": "approved"}).status_code == 200
    from supagent.models import Link

    title = "tri-u0 (component) → tri-hub (component) (kg1)"
    assert db.session.get(Link, one).a_ref.endswith(str(groups["tri-u0"].id))
    before = _map_state()
    rows_before = set(_rows())
    pile = {g["key"]: g for g in triage.piles()["piles"]["fits"]}
    assert pile[key]["count"] == 9 and title not in pile[key]["examples"] and len(pile[key]["examples"]) == 3
    assert set(_rows()) == rows_before and _map_state() == before     # reading the piles writes nothing
    triage.sort(llm=FakeLLM())                                    # the next sort drops its row
    assert f"link:{one}" not in _rows() and len(_rows()) == 29


def test_an_item_decided_during_the_sort_gets_no_row(groups):
    """While the LLM answers, an admin decides an item (and its row is deleted): the sort ends without writing it back;
    the other items have their rows."""
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.knowledge.facets import after_decisions, decide_link
    from supagent.models import Link, Triage

    triage.sort(llm=FakeLLM("unknown"))                           # rows of an earlier sort
    db.session.query(Triage).filter(Triage.by == "llm").update({"by": "none"}, synchronize_session=False)
    db.session.commit()                                           # (not reused: asked again)
    one = min(int(ref.split(":")[1]) for ref, r in _rows().items() if r.group_key == "data|objg1|FA|FB|kg1")

    def decide():
        db.session.query(Triage).filter(Triage.item_ref == f"link:{one}").delete(synchronize_session=False)
        decide_link(db.session.get(Link, one), True, "admin")
        after_decisions()

    out = triage.sort(llm=FakeLLM("fits", meanwhile=decide))
    rows = _rows()
    assert f"link:{one}" not in rows and len(rows) == 29 and out["items"] == 29
    assert {r.verdict for r in rows.values()} == {"fits"}


def test_sort_is_a_run_and_never_beside_another(groups):
    from superset.extensions import db

    from supagent.knowledge import learner, triage
    from supagent.models import Run

    db.session.query(Run).filter(Run.status.in_(("running", "stopping"))).update({"status": "done"})
    db.session.commit()
    added = []
    try:
        out = triage.run_sort("manual")
        added.append(out["run"])
        run = db.session.get(Run, out["run"])
        assert (run.kind, run.reason, run.status) == ("triage", "manual", "done")
        assert [s["step"] for s in run.stats["steps"]] == ["sort against the overview"]
        assert run.stats["steps"][0]["items"] == 30 and run.stats["triage"]["items"] == 30
        busy = Run(kind="learn", reason="manual", status="running", stats={})
        db.session.add(busy)
        db.session.commit()
        added.append(busy.id)
        skipped = triage.run_sort("manual")
        assert skipped["status"] == "skipped" and f"run {busy.id} is still running" in skipped["reason"]
        busy.status = "done"
        mine = Run(kind="triage", reason="manual", status="running", stats={})
        db.session.add(mine)
        db.session.commit()
        added.append(mine.id)
        assert learner.running_run().id == mine.id                # a sort is a run like the others: none beside it
        skipped = learner.run_classification(reason="cli")
        assert skipped["status"] == "skipped" and f"run {mine.id} is still running" in skipped["reason"]
    finally:
        db.session.rollback()
        db.session.query(Run).filter(Run.id.in_(added or [-1])).delete(synchronize_session=False)
        db.session.commit()


def test_sort_endpoint_admins_only_and_never_beside_a_run(app, monkeypatch):
    """Each request in its own context (its own g): alice and a non-admin past the permission are refused; an admin
    starts the sort in the background, not while another run is running (409 with its id)."""
    from conftest import login

    from supagent import tasks, views
    from supagent.models import Run

    from supagent.knowledge import overview

    asked = []
    monkeypatch.setattr(tasks, "dispatch_triage", lambda reason="manual": asked.append(reason) or "thread")
    with app.app_context():
        from superset.extensions import db

        _wipe_rows()
        db.session.query(Run).filter(Run.status.in_(("running", "stopping"))).update({"status": "done"})
        db.session.commit()
    a = app.test_client()
    login(a, "admin")
    r = a.post("/supagent/admin/api/triage/sort", json={})        # no overview saved: nothing to sort, no run
    assert r.status_code == 200 and r.get_json() == {"sorting": False, "skipped": "no overview saved"}
    assert asked == []
    with app.app_context():
        overview.save({"projects": []}, "admin")
    alice = app.test_client()
    login(alice, "alice")
    assert alice.post("/supagent/admin/api/triage/sort", json={}).status_code == 403
    c = app.test_client()
    login(c, "admin")
    real = views._is_admin
    monkeypatch.setattr(views, "_is_admin", lambda: False)
    assert c.post("/supagent/admin/api/triage/sort", json={}).status_code == 403
    monkeypatch.setattr(views, "_is_admin", real)
    assert asked == []
    r = c.post("/supagent/admin/api/triage/sort", json={})
    assert r.status_code == 200 and r.get_json() == {"sorting": True} and asked == ["manual"]
    with app.app_context():
        from superset.extensions import db

        busy = Run(kind="learn", reason="manual", status="running", stats={})
        db.session.add(busy)
        db.session.commit()
        busy_id = busy.id
    try:
        r = c.post("/supagent/admin/api/triage/sort", json={})
        assert r.status_code == 409 and r.get_json()["running"] == busy_id and asked == ["manual"]
    finally:
        with app.app_context():
            from superset.extensions import db

            db.session.query(Run).filter(Run.id == busy_id).delete(synchronize_session=False)
            db.session.commit()
            _wipe_rows()


def test_classification_sorts_when_an_overview_is_saved(groups, monkeypatch):
    from superset.extensions import db

    from supagent.knowledge import index, learner, overview
    from supagent.models import Overview, Run

    monkeypatch.setattr(learner, "_categories", lambda *a, **k: {})
    monkeypatch.setattr(index, "sync", lambda *a, **k: {})
    monkeypatch.setattr("supagent.llm.LLM", lambda *a, **k: FakeLLM())
    db.session.query(Run).filter(Run.status.in_(("running", "stopping"))).update({"status": "done"})
    db.session.commit()
    added = []
    try:
        out = learner.run_classification(reason="cli")
        added.append(out["run"])
        steps = db.session.get(Run, out["run"]).stats["steps"]
        assert [s["step"] for s in steps] == ["sort against the overview", "update the search"]
        assert steps[0]["items"] == 30 and steps[0]["llm_calls"] == 3 and len(_rows()) == 30
        db.session.query(Overview).delete()                       # no overview saved: no sort
        db.session.commit()
        assert overview.saved_hash() is None
        out = learner.run_classification(reason="cli")
        added.append(out["run"])
        assert [s["step"] for s in db.session.get(Run, out["run"]).stats["steps"]] == ["update the search"]
    finally:
        db.session.rollback()
        db.session.query(Run).filter(Run.id.in_(added or [-1])).delete(synchronize_session=False)
        db.session.commit()


def test_an_item_proposed_after_a_sort_is_unsorted(world):
    """(0.12.0) A link proposed after the last sort is in no pile: the piles say how many wait unsorted (GET triage
    too), the piles themselves as they were; the next sort sorts it."""
    from conftest import login
    from flask import current_app
    from superset.extensions import db

    from supagent.knowledge import triage
    from supagent.models import Facet, Link

    triage.sort(llm=FakeLLM())
    before = triage.piles()
    assert before["unsorted"] == 0
    stray, books = (db.session.query(Facet).filter(Facet.value == v).one() for v in ("tri-stray", "tri-books"))
    db.session.add(Link(a_ref=f"facet:{stray.id}", b_ref=f"facet:{books.id}", kind="calls", status="proposed",
                        source="llm"))
    db.session.commit()
    after = triage.piles()
    assert after["unsorted"] == 1 and after["piles"] == before["piles"] and after["stale"] is False
    c = current_app.test_client()
    login(c, "admin")
    assert c.get("/supagent/admin/api/triage").get_json()["unsorted"] == 1
    triage.sort(llm=FakeLLM())
    assert triage.piles()["unsorted"] == 0
