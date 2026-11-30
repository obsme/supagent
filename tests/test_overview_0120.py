"""(0.12.0) Schema 21 and the overview: a description of the system (its projects, their parts, repositories, wiki
spaces and links) the AI drafts from what supagent learned and an admin corrects and saves. Drafting or saving it never
changes the map; it is an admin's only."""
from __future__ import annotations

import json

import pytest


def _wipe_overview():
    from superset.extensions import db

    from supagent.models import Overview

    db.session.rollback()
    db.session.query(Overview).delete(synchronize_session=False)
    db.session.commit()


@pytest.fixture()
def world(ctx):
    """Two projects: shop (described) with two approved parts, one waiting part, a repository and a wiki page; ledger
    (no description) with one described part; an approved link from a part of shop to a part of ledger."""
    from superset.extensions import db

    from supagent.models import Doc, Facet, KUnit, Link

    def wipe():
        db.session.rollback()
        ids = [f.id for f in db.session.query(Facet).filter(Facet.value.like("ovw-%"))]
        refs = [f"facet:{i}" for i in ids]
        db.session.query(Link).filter(Link.a_ref.in_(refs or ["-"]) | Link.b_ref.in_(refs or ["-"])).delete(
            synchronize_session=False)
        db.session.query(Facet).filter(Facet.id.in_(ids or [-1])).delete(synchronize_session=False)
        docs = [d.id for d in db.session.query(Doc).filter(Doc.title.like("ovw-%"))]
        db.session.query(KUnit).filter(KUnit.doc_id.in_(docs or [-1])).delete(synchronize_session=False)
        db.session.query(Doc).filter(Doc.id.in_(docs or [-1])).delete(synchronize_session=False)
        db.session.commit()
        _wipe_overview()

    wipe()
    f = {}
    for cat, name, status, desc in (("application", "ovw-shop", "approved", "The online shop"),
                                    ("component", "ovw-cart", "approved", "Holds the basket"),
                                    ("component", "ovw-pay", "approved", None),
                                    ("component", "ovw-new", "proposed", None),
                                    ("application", "ovw-ledger", "approved", None),
                                    ("component", "ovw-books", "approved", "Keeps the books"),
                                    ("application", "ovw-third", "approved", None),
                                    ("component", "ovw-tool", "approved", "A small tool")):
        f[name] = Facet(facet=cat, value=name, status=status, source="admin", description=desc)
        db.session.add(f[name])
    db.session.flush()

    def link(a, b, kind, status="approved", both=None):
        x = Link(a_ref=f"facet:{f[a].id}", b_ref=f"facet:{f[b].id}", kind=kind, status=status, source="admin",
                 both_ways=both)
        db.session.add(x)
        return x

    link("ovw-cart", "ovw-shop", "part_of")
    link("ovw-pay", "ovw-shop", "part_of")
    link("ovw-new", "ovw-shop", "part_of", status="proposed")
    link("ovw-books", "ovw-ledger", "part_of")
    link("ovw-tool", "ovw-third", "part_of")
    link("ovw-cart", "ovw-books", "calls")
    repo = Doc(kind="url", title="ovw-repo", url="https://git.example/ovw", reader="bitbucket", pages=[])
    other = Doc(kind="url", title="ovw-elsewhere", url="https://git.example/else", reader="bitbucket", pages=[])
    wiki = Doc(kind="url", title="ovw-wiki", url="https://wiki.example", reader="confluence",
               pages=[{"url": "https://wiki.example/p/1", "id": "1", "title": "Shop", "space": "SHOP"},
                      {"url": "https://wiki.example/p/2", "id": "2", "title": "Else", "space": "ELSE"}])
    db.session.add_all([repo, other, wiki])
    db.session.flush()
    db.session.add_all([
        KUnit(doc_id=repo.id, ukey="src/cart.py", kind="file", title="cart.py", owner="OVW-CART",
              summary="The basket service.\nMore lines."),
        KUnit(doc_id=other.id, ukey="src/x.py", kind="file", title="x.py", owner="ovw-somebody-else"),
        KUnit(doc_id=wiki.id, ukey="1", kind="page", title="Shop", url="https://wiki.example/p/1", owner="ovw-shop"),
        KUnit(doc_id=wiki.id, ukey="2", kind="page", title="Else", url="https://wiki.example/p/2", owner="nobody"),
    ])
    db.session.commit()
    yield {"ids": {k: v.id for k, v in f.items()}, "repo": repo.id, "other": other.id, "wiki": wiki.id}
    wipe()


@pytest.fixture()
def no_llm(monkeypatch):
    """No LLM configured: LLM() raises LLMError, as it does without llm.base_url."""
    from supagent import llm as L

    def refuse(*a, **k):
        raise L.LLMError("the LLM is not configured")

    monkeypatch.setattr(L, "LLM", refuse)


class CountingLLM:
    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
        self.calls += 1
        return {"content": json.dumps({"what": f"written by the model {self.calls}"})}


def _project(out, key):
    return next(p for p in out["projects"] if p["key"] == key)


def _map_state():
    from superset.extensions import db

    from supagent.models import Facet, Link, Tag

    db.session.expire_all()
    return (sorted((f.id, f.facet, f.value, f.status, f.description) for f in db.session.query(Facet)),
            sorted((x.id, x.a_ref, x.b_ref, x.kind, x.status) for x in db.session.query(Link)),
            sorted((t.id, t.ref, t.facet_id, t.status) for t in db.session.query(Tag)))


# --------------------------------------------------------------------------------------------------------------- #
def test_schema_21_tables_and_column(ctx):
    import sqlalchemy as sa
    from superset.extensions import db

    from supagent import models
    from supagent.models import SCHEMA_VERSION, Link, Overview, Triage, create_or_upgrade

    assert SCHEMA_VERSION == 21
    assert Overview in models.TABLES and Triage in models.TABLES
    assert Overview.__tablename__ == "supagent_overview" and Triage.__tablename__ == "supagent_triage"
    create_or_upgrade()
    insp = sa.inspect(db.engine)
    have = {c["name"] for c in insp.get_columns("supagent_overview")}
    assert {"id", "structure", "content", "author", "structure_hash", "draft", "draft_at", "saved_at", "saved_by",
            "llm_calls"} <= have
    have = {c["name"] for c in insp.get_columns("supagent_triage")}
    assert {"id", "item_ref", "verdict", "group_key", "reason", "overview_hash", "by", "at"} <= have
    col = next(c for c in insp.get_columns("supagent_link") if c["name"] == "pattern")
    assert col["nullable"] and Link.__table__.c.pattern.type.length == 255
    assert Triage.__table__.c.item_ref.unique and Triage.__table__.c.group_key.index


def test_draft_lists_approved_parts_and_suggests_waiting_ones(world, no_llm):
    from supagent.knowledge import overview

    ids = world["ids"]
    counts = overview.draft()
    assert counts["projects"] >= 3
    got = overview.get()
    assert got["author"] == "agent" and got["saved_at"] is None
    s = got["structure"]
    shop = _project(s, "ovw-shop")
    assert shop["name"] == "ovw-shop" and shop["value_id"] == ids["ovw-shop"]
    assert sorted(shop["parts"]) == sorted([ids["ovw-cart"], ids["ovw-pay"]])
    assert shop["suggested"] == [ids["ovw-new"]]
    assert shop["repos"] == [world["repo"]]                       # the owner of a unit is one of its parts
    assert world["other"] not in shop["repos"] and world["wiki"] not in shop["repos"]
    assert shop["spaces"] == ["SHOP"]                             # the page owned by the project, not the whole wiki
    ledger = _project(s, "ovw-ledger")
    assert ledger["parts"] == [ids["ovw-books"]] and ledger["repos"] == [] and ledger["spaces"] == []
    link = next(x for x in s["links"] if x["from"] == "ovw-shop" and x["to"] == "ovw-ledger")
    assert "calls" in link["what"] and link["both_ways"] is False
    assert "## ovw-shop" in got["content"] and "ovw-cart" in got["content"]


def test_draft_changes_nothing_on_the_map(world, no_llm):
    from superset.extensions import db

    from supagent.knowledge import overview

    before = _map_state()
    overview.draft()
    s = overview.get()["structure"]
    shop = _project(s, "ovw-shop")
    shop["parts"] = shop["parts"] + shop["suggested"]            # the admin ticks the waiting part
    shop["suggested"] = []
    overview.save(s, "admin")
    db.session.commit()
    overview.draft()
    assert _map_state() == before


def test_saving_makes_it_the_admins(world, no_llm):
    from superset.extensions import db

    from supagent.knowledge import overview

    overview.draft()
    assert overview.saved_hash() is None and overview.project_of() == {}    # a draft is no saved overview
    assert overview.get()["hash"] is None
    s = overview.get()["structure"]
    _project(s, "ovw-shop")["what"] = "Where people buy"
    got = overview.save(s, "admin")
    db.session.commit()
    assert got["author"] == "admin" and got["saved_by"] == "admin" and got["saved_at"] is not None
    h = overview.saved_hash()
    assert h and got["hash"] == h
    assert overview.project_of()[world["ids"]["ovw-cart"]] == {"ovw-shop"}
    overview.draft()                                             # a later draft waits beside it
    got = overview.get()
    assert got["author"] == "admin" and _project(got["structure"], "ovw-shop")["what"] == "Where people buy"
    assert got["draft"] is not None and _project(got["draft"], "ovw-shop")["what"] == "The online shop"
    assert overview.saved_hash() == h


def test_a_gone_part_is_ignored(world, no_llm):
    from superset.extensions import db

    from supagent.knowledge import overview
    from supagent.models import Facet

    ids = world["ids"]
    overview.draft()
    overview.save(overview.get()["structure"], "admin")
    db.session.commit()
    db.session.get(Facet, ids["ovw-pay"]).status = "rejected"
    db.session.commit()
    of = overview.project_of()
    assert ids["ovw-pay"] not in of and of[ids["ovw-cart"]] == {"ovw-shop"} and of[ids["ovw-shop"]] == {"ovw-shop"}
    got = overview.get()
    shop = _project(got["structure"], "ovw-shop")
    assert ids["ovw-pay"] in shop["parts"]                       # the saved ids are kept as they were
    seen = {v["id"]: v for v in shop["values"]}
    assert seen[ids["ovw-pay"]]["gone"] is True and seen[ids["ovw-cart"]]["gone"] is False
    assert "no longer on the map" in got["content"]
    db.session.query(Facet).filter(Facet.id == ids["ovw-cart"]).delete(synchronize_session=False)   # deleted
    db.session.commit()
    assert ids["ovw-cart"] not in overview.project_of()
    shop = _project(overview.get()["structure"], "ovw-shop")
    assert {v["id"]: v for v in shop["values"]}[ids["ovw-cart"]]["gone"] is True


def test_overview_admins_only(app, monkeypatch):
    """Each request in its own context (its own g): alice is refused, and so is a person past the page's permission
    who is no admin (_is_admin() says no); an admin reads, drafts and saves."""
    from conftest import login

    from supagent import tasks, views

    with app.app_context():
        _wipe_overview()
    started = []
    monkeypatch.setattr(tasks, "_dispatch", lambda task, fn, *a: started.append(task.name) or "thread")

    def three(c):
        return (c.get("/supagent/admin/api/overview").status_code,
                c.post("/supagent/admin/api/overview", json={"structure": {"projects": []}}).status_code,
                c.post("/supagent/admin/api/overview/draft", json={}).status_code)

    alice = app.test_client()
    login(alice, "alice")
    assert three(alice) == (403, 403, 403)
    a = app.test_client()
    login(a, "admin")
    real = views._is_admin
    monkeypatch.setattr(views, "_is_admin", lambda: False)        # past the permission, no admin: refused by the view
    assert three(a) == (403, 403, 403)
    monkeypatch.setattr(views, "_is_admin", real)
    assert started == []
    try:
        r = a.get("/supagent/admin/api/overview")
        assert r.status_code == 200 and r.get_json()["overview"] is None
        r = a.post("/supagent/admin/api/overview/draft", json={})
        assert r.status_code == 200 and r.get_json() == {"drafting": True} and started == ["supagent.overview"]
        s = {"projects": [{"key": "ovw-shop", "name": "Shop", "what": "w", "value_id": None, "parts": [],
                           "suggested": [], "repos": [], "spaces": []}],
             "links": [], "apart": [], "rules": ["one rule"], "notes": ""}
        r = a.post("/supagent/admin/api/overview", json={"structure": s})
        assert r.status_code == 200 and r.get_json()["overview"]["author"] == "admin"
        bad = {"projects": [{"key": "a", "name": "A"}], "links": [{"from": "a", "to": "nowhere"}]}
        assert a.post("/supagent/admin/api/overview", json={"structure": bad}).status_code == 400
        assert three(alice) == (403, 403, 403)                    # saved: still none of hers
    finally:
        with app.app_context():
            _wipe_overview()


def test_draft_without_llm(world, no_llm):
    from supagent.knowledge import overview

    counts = overview.draft()
    assert counts["llm_calls"] == 0
    s = overview.get()["structure"]
    assert _project(s, "ovw-shop")["what"] == "The online shop"            # its own description
    assert "Keeps the books" in _project(s, "ovw-ledger")["what"]          # none: its parts' descriptions


def _undescribed_before(key):
    """The approved applications without a description that the draft asks the LLM about before `key` (others'
    tests may have left some)."""
    from superset.extensions import db

    from supagent.models import Facet

    apps = (db.session.query(Facet).filter(Facet.facet == "application", Facet.status == "approved")
            .order_by(Facet.value, Facet.id).all())
    return len([f for f in apps if f.value.strip().lower() < key and not str(f.description or "").strip()])


def test_draft_llm_bounded(world, ctx):
    from supagent import settings
    from supagent.knowledge import overview

    bound = _undescribed_before("ovw-ledger") + 1                # the last call allowed is ovw-ledger's
    settings.set_value("overview.max_llm_calls", bound)
    try:
        fake = CountingLLM()
        counts = overview.draft(fake)
        assert fake.calls == bound and counts["llm_calls"] == bound
        s = overview.get()["structure"]
        assert _project(s, "ovw-shop")["what"] == "The online shop"        # described: no call for it
        assert _project(s, "ovw-ledger")["what"] == f"written by the model {bound}"
        assert _project(s, "ovw-third")["what"] == "ovw-tool: A small tool"   # past the bound: the rules' text
    finally:
        settings.set_value("overview.max_llm_calls", None)
    assert settings.get("overview.max_llm_calls") == 20


def test_an_unreachable_llm_is_asked_once(world, ctx):
    from supagent.knowledge import overview
    from supagent.llm import LLMError

    class Down:
        calls = 0

        def chat(self, messages, tools=None, max_tokens=None, tool_choice=None):
            Down.calls += 1
            raise LLMError("connection refused")

    counts = overview.draft(Down())
    assert Down.calls == 1 and counts["llm_calls"] == 1
    s = overview.get()["structure"]                               # the draft is written all the same
    assert _project(s, "ovw-ledger")["what"] == "ovw-books: Keeps the books"
    assert _project(s, "ovw-third")["what"] == "ovw-tool: A small tool"


def test_two_long_names_stay_two_keys(world, no_llm):
    from superset.extensions import db

    from supagent.knowledge import overview
    from supagent.models import Facet

    a = Facet(facet="application", value="ovw-" + "x" * 124, status="approved", source="admin", description="a")
    b = Facet(facet="application", value="OVW-" + "X" * 124, status="approved", source="admin", description="b")
    db.session.add_all([a, b])
    db.session.commit()
    try:
        overview.draft()
        keys = [p["key"] for p in overview.get()["structure"]["projects"] if p["value_id"] in (a.id, b.id)]
        assert len(keys) == 2 and len(set(keys)) == 2 and all(len(k) <= 128 for k in keys)
        got = overview.save(overview.get()["structure"], "admin")       # through clean(): still two
        assert len({p["key"] for p in got["structure"]["projects"] if p["value_id"] in (a.id, b.id)}) == 2
    finally:
        db.session.rollback()
        db.session.query(Facet).filter(Facet.id.in_([a.id, b.id])).delete(synchronize_session=False)
        db.session.commit()


def test_a_ticked_part_no_longer_waits(world, no_llm):
    from supagent.knowledge import overview

    ids = world["ids"]
    overview.draft()
    s = overview.get()["structure"]
    shop = _project(s, "ovw-shop")
    shop["parts"] = shop["parts"] + [ids["ovw-new"]]           # ticked, left in suggested by the page
    assert ids["ovw-new"] in shop["suggested"]
    shop = _project(overview.save(s, "admin")["structure"], "ovw-shop")
    assert ids["ovw-new"] in shop["parts"] and shop["suggested"] == []


def test_the_overview_is_in_the_backup(world, no_llm, tmp_path):
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import backup, overview
    from supagent.models import Overview, Triage

    overview.draft()
    s = overview.get()["structure"]
    _project(s, "ovw-shop")["what"] = "Where people buy"
    saved = overview.save(s, "admin")
    settings.set_value("backup.dir", str(tmp_path))
    try:
        out = backup.make(by="admin")
        assert out["parts"]["categories"]["supagent_overview"] == 1
        assert Triage.__tablename__ not in out["parts"]["categories"]       # derived: not kept
        db.session.query(Overview).delete(synchronize_session=False)
        db.session.commit()
        assert overview.get() is None
        back = backup.restore(out["name"], ["categories"], by="admin", safety=False)
        assert "error" not in back and back["parts"]["categories"]["supagent_overview"] == 1
        db.session.expire_all()
        got = overview.get()
        assert got["author"] == "admin" and got["saved_by"] == "admin" and got["saved_at"] == saved["saved_at"]
        assert _project(got["structure"], "ovw-shop")["what"] == "Where people buy"
        assert got["structure"] == saved["structure"] and overview.saved_hash() == saved["hash"]
    finally:
        settings.set_value("backup.dir", None)


def test_the_four_settings(ctx):
    from supagent.settings import SPECS

    d = {s.key: (s.default, s.kind) for s in SPECS}
    assert d["overview.max_llm_calls"] == (20, "int") and d["triage.max_llm_calls"] == (40, "int")
    assert d["agent.overview_block"] == (False, "bool") and d["agent.overview_chars"] == (4000, "int")


# --- the pattern of a link read from the data ------------------------------------------------------------- #
from test_datalinks_096 import cats  # noqa: E402,F401  (the categories and values of the data links' tests)


def test_datalinks_sets_the_pattern(app, cats):
    from superset.extensions import db

    from supagent.knowledge import datalinks
    from supagent.models import KObject, Link

    with app.app_context():
        pairs = datalinks.label_pairs([{"instance": "srvdl-1", "component": "kafkadl"}])
        db.session.add(KObject(source_id=cats["source"], kind="metric", name="dl_metric_total", parent="",
                               stats={"category_pairs": pairs}))
        db.session.add(KObject(source_id=cats["source"], kind="index", name="dl-jobs", parent="", stats={
            "category_pairs": [{"parent": ["application", "APPLICATION"], "child": ["component", "JOB"],
                                "pairs": [["PAYMENTSDL", "apidl", 40]]}]}))
        db.session.commit()
        datalinks.apply()                       # the metric's pair linked at once, the index's proposed
        db.session.commit()
        ids = cats["ids"]
        rows = {(x.a_ref, x.kind, x.b_ref): x for x in db.session.query(Link).filter(Link.source == "data")}
        proposed = rows[(f"facet:{ids['apidl']}", "part_of", f"facet:{ids['PAYMENTSDL']}")]
        assert proposed.status == "proposed" and proposed.pattern == "data|dl-jobs|APPLICATION|JOB|part_of"
        linked = rows[(f"facet:{ids['kafkadl']}", "runs_on", f"facet:{ids['srvdl-1']}")]
        assert linked.status == "approved" and linked.pattern.startswith("data|dl_metric_total|")
        assert linked.pattern.endswith("|runs_on") and linked.pattern.count("|") == 4


def test_the_thread_drafts_in_the_background(ctx, monkeypatch):
    """Without a worker the draft runs in a thread of this process: its LLM calls wait for the answers, as in the
    worker (llm.background)."""
    from supagent import llm as L
    from supagent import tasks
    from supagent.knowledge import overview

    seen = []
    monkeypatch.setattr(overview, "draft", lambda llm=None: seen.append(getattr(L._BACKGROUND, "on", False)) or {})
    monkeypatch.setattr(tasks, "_dispatch", lambda task, fn, *a: fn(*a) or "thread")
    tasks.dispatch_overview()
    assert seen == [True]


def test_a_backup_without_the_overview_keeps_it(world, no_llm, tmp_path):
    """A backup made before 0.12.0 holds no overview: restoring its categories leaves the present one as it is; a
    backup that holds one puts it back."""
    import os
    import zipfile

    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import backup, overview

    overview.draft()
    s = overview.get()["structure"]
    _project(s, "ovw-shop")["what"] = "In the backup"
    overview.save(s, "admin")
    settings.set_value("backup.dir", str(tmp_path))
    try:
        made = backup.make(by="admin")
        old = os.path.join(str(tmp_path), "supagent-knowledge-20200101-000000.zip")
        with zipfile.ZipFile(made["path"]) as src, zipfile.ZipFile(old, "w") as dst:
            for n in src.namelist():                              # the same backup, as before 0.12.0
                if n != "categories/supagent_overview.jsonl":
                    dst.writestr(n, src.read(n))
        _project(s, "ovw-shop")["what"] = "Saved after the backup"
        overview.save(s, "admin")
        back = backup.restore(os.path.basename(old), ["categories"], by="admin", safety=False)
        assert "error" not in back and "supagent_overview" not in back["parts"]["categories"]
        db.session.expire_all()
        assert _project(overview.get()["structure"], "ovw-shop")["what"] == "Saved after the backup"   # untouched
        back = backup.restore(made["name"], ["categories"], by="admin", safety=False)
        assert back["parts"]["categories"]["supagent_overview"] == 1
        db.session.expire_all()
        assert _project(overview.get()["structure"], "ovw-shop")["what"] == "In the backup"           # replaced
    finally:
        settings.set_value("backup.dir", None)


def test_restoring_the_categories_drops_the_sort(world, no_llm, tmp_path):
    """(0.12.0) The sort's rows are derived from the values, links and tags: restoring the categories deletes them all
    (the next sort writes them again for what waits then), with the restore."""
    from superset.extensions import db

    from supagent import settings
    from supagent.knowledge import backup
    from supagent.models import Triage

    settings.set_value("backup.dir", str(tmp_path))
    try:
        made = backup.make(by="admin")
        db.session.add_all([Triage(item_ref="link:987001", verdict="fits", group_key="k", reason="r", by="rules"),
                            Triage(item_ref="facet:987002", verdict="unknown", group_key="k", reason="r", by="none")])
        db.session.commit()
        assert db.session.query(Triage).count() >= 2
        back = backup.restore(made["name"], ["categories"], by="admin", safety=False)
        assert "error" not in back
        db.session.expire_all()
        assert db.session.query(Triage).count() == 0
    finally:
        db.session.rollback()
        db.session.query(Triage).delete(synchronize_session=False)
        db.session.commit()
        settings.set_value("backup.dir", None)
