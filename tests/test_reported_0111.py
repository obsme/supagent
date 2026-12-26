"""The defects the 0.11.0 review reported only: each test fails without its fix."""

from __future__ import annotations

import pytest




def test_a_whole_catalog_of_the_wrong_shape_is_refused_not_a_server_error(ctx):
    """POST /api/catalog with indices: [a] (a list where a mapping is expected) raised AttributeError, a 500:
    refused with a CatalogError (a 400) as an entry of the wrong shape is, nothing saved."""
    from superset.extensions import db

    from supagent.knowledge.catalog import CatalogError, import_catalog
    from supagent.models import Entry

    before = db.session.query(Entry).count()
    for text in ("indices: [orders_ix]", "metrics: [up]", "metrics:\n  tables: [up, node_load1]",
                 "indices: some sentence"):
        with pytest.raises(CatalogError):
            import_catalog(text, by="tester")
    assert db.session.query(Entry).count() == before


def test_a_limit_that_is_no_whole_number_is_a_tool_error():
    """LIMIT 1.5 raised ValueError (an internal error to the model) instead of a ToolError it can act on."""
    from supagent.sources import ToolError, _check_select

    for sql in ("SELECT a FROM t LIMIT 1.5", "SELECT a FROM t LIMIT 1e3"):
        with pytest.raises(ToolError, match="whole number"):
            _check_select(sql, 10)
    assert _check_select("SELECT a FROM t LIMIT 5", 10)[1] == 5


def test_the_schema_version_is_never_lowered(ctx):
    """An older supagent started on a newer one's database (a rollback) wrote its own lower version: the newer one,
    upgraded again, re-ran the migrations of the versions in between. The stored version now never goes down."""
    from superset.extensions import db

    from supagent.models import SCHEMA_VERSION, Meta, create_or_upgrade

    row = db.session.get(Meta, "schema_version")
    row.value = str(SCHEMA_VERSION + 5)
    db.session.commit()
    try:
        assert create_or_upgrade() == (SCHEMA_VERSION + 5, SCHEMA_VERSION + 5)
        assert db.session.get(Meta, "schema_version").value == str(SCHEMA_VERSION + 5)
    finally:
        db.session.rollback()
        db.session.get(Meta, "schema_version").value = str(SCHEMA_VERSION)
        db.session.commit()
    assert create_or_upgrade() == (SCHEMA_VERSION, SCHEMA_VERSION)


def test_a_token_in_an_extra_header_is_masked_where_secrets_are(ctx, capsys):
    """llm.extra_headers is no secret, yet a token put in a header was printed by `superset supagent settings`, shown
    by describe() and kept in backups: its values are masked there, written back masked they keep the value stored,
    and the LLM calls still send it."""
    import json

    from supagent import settings
    from supagent.cli import _print_settings
    from supagent.knowledge.backup import _settings_rows

    token = "Bearer tok-7f3a9c2e51"
    settings.set_value("llm.extra_headers", {"Authorization": token, "X-Tenant": "blue"})
    try:
        shown = {r["key"]: r for r in settings.describe()}["llm.extra_headers"]["value"]
        assert "tok-7f3a9c2e51" not in json.dumps(shown) and set(shown) == {"Authorization", "X-Tenant"}
        _print_settings()
        printed = capsys.readouterr().out
        assert "llm.extra_headers" in printed and "tok-7f3a9c2e51" not in printed
        assert "tok-7f3a9c2e51" not in json.dumps(_settings_rows())
        settings.set_value("llm.extra_headers", shown)                 # the settings page saved as shown
        assert settings.get("llm.extra_headers") == {"Authorization": token, "X-Tenant": "blue"}
        settings.set_value("llm.extra_headers", {"Authorization": settings.MASKED, "X-Tenant": "green",
                                                 "X-Unknown": settings.MASKED})
        assert settings.get("llm.extra_headers") == {"Authorization": token, "X-Tenant": "green"}
    finally:
        settings.set_value("llm.extra_headers", None)


def test_the_llm_test_shows_nothing_of_the_middleware_token(monkeypatch):
    """`superset supagent test-llm` and the admin page's test button printed the token's first 6 characters."""
    import json

    from supagent import llm as L

    token = "Zq8Xw3mKp9Lr2Tv"
    monkeypatch.setattr(L, "middleware_token", lambda cfg: token)
    monkeypatch.setattr(L.LLM, "chat", lambda self, messages, **kw: {"content": "OK"})
    monkeypatch.setattr(L.LLM, "probe", lambda self: {})
    monkeypatch.setattr(L, "adapt", lambda base, model: None)
    out = L.LLM(L.LLMConfig(base_url="http://llm.invalid/v1", model="m1", auth="middleware")).check()
    said = json.dumps(out)
    assert out["answer"] == "OK" and "token" in out
    assert not any(token[:n] in said for n in range(3, len(token) + 1)), out


def test_a_full_sync_reads_one_documents_text_at_a_time(ctx):
    """_doc_pieces read every document with its whole text (a wiki's pages joined) in one query, all held in memory
    at once on a full sync: the texts are now read one document at a time, the pieces the same."""
    import re

    from sqlalchemy import event
    from superset.extensions import db

    from supagent.knowledge.index import _doc_pieces
    from supagent.models import Doc

    docs = [Doc(kind="upload", title=f"Runbook {c}", content=f"# Runbook {c}\n\nRestart the {c} queue first.",
                enabled=True) for c in ("amber", "cobalt", "violet")]
    db.session.add_all(docs)
    db.session.commit()
    ids = {d.id for d in docs}
    seen: list[str] = []

    def heard(_conn, _cursor, statement, *_args):
        if re.search(r"supagent_doc\.content\b", statement) and re.search(r"\bSELECT\b", statement, re.I):
            seen.append(statement)

    engine = db.session.get_bind()
    event.listen(engine, "before_cursor_execute", heard)
    try:
        db.session.expire_all()
        pieces = [p for p in _doc_pieces(ids)]
    finally:
        event.remove(engine, "before_cursor_execute", heard)
        for d in db.session.query(Doc).filter(Doc.id.in_(ids)):
            db.session.delete(d)
        db.session.commit()
    assert sorted(p["title"] for p in pieces) == ["Runbook amber", "Runbook cobalt", "Runbook violet"], pieces
    texts = [s for s in seen if re.search(r"\bSELECT\b[\s\S]*supagent_doc\.content[\s\S]*\bFROM\b", s, re.I)
             and not re.search(r"supagent_doc\.content IS NOT NULL", s.split("FROM", 1)[0], re.I)]
    assert texts and all(re.search(r"WHERE supagent_doc\.id = ", s) for s in texts), seen


def test_grafana_panels_under_an_open_row_are_that_rows():
    """(a) Grafana puts the panels of an open (not collapsed) row after it, at the top level: they are that row's."""
    from supagent.grafana import _panels

    got = _panels([{"id": 1, "type": "stat", "title": "Before any row"},
                   {"id": 2, "type": "row", "title": "Queues", "collapsed": False, "panels": []},
                   {"id": 3, "type": "timeseries", "title": "Queue depth"},
                   {"id": 4, "type": "row", "title": "Workers", "collapsed": True,
                    "panels": [{"id": 5, "type": "timeseries", "title": "Busy workers"}]},
                   {"id": 6, "type": "row", "title": "Disks", "collapsed": False},
                   {"id": 7, "type": "gauge", "title": "Disk use"}])
    assert [(p["title"], p.get("row")) for p in got] == [("Before any row", None), ("Queue depth", "Queues"),
                                                         ("Busy workers", "Workers"), ("Disk use", "Disks")]


def test_a_role_given_through_a_group_opens_grafana_and_osd(ctx, monkeypatch):
    """grafana.roles / osd.roles: a user who has the role only through a Superset group was refused (only the user's
    own roles were read)."""
    from flask_appbuilder.security.sqla.models import Group
    from superset.extensions import db, security_manager as sm

    from supagent import grafana as GR
    from supagent import osd as O

    conf = {"grafana.roles": ["Zqx Grafana readers"], "osd.roles": ["Zqx Grafana readers"]}
    monkeypatch.setattr(GR, "_setting", lambda k, d=None: conf.get(k, d))
    monkeypatch.setattr(O, "_setting", lambda k, d=None: conf.get(k, d))
    role = sm.find_role("Zqx Grafana readers") or sm.add_role("Zqx Grafana readers")
    user = sm.find_user(username="rp_grouped") or sm.add_user("rp_grouped", "rp", "grouped", "rp_grouped@example.com",
                                                              [sm.find_role("Gamma")], password="test-password-1")
    group = Group(name="zqx-observers", label="Zqx observers", roles=[role], users=[user])
    db.session.add(group)
    db.session.commit()
    try:
        assert GR.allowed(user) and O.allowed(user)
        assert not GR.allowed(sm.find_user(username="bob")) and not O.allowed(sm.find_user(username="bob"))
        assert not GR.allowed(None)
    finally:
        db.session.delete(group)
        db.session.commit()
