"""The knowledge at its edges: settings written by hand, an overview that does not hold, what a question names by its link, the audit's
findings, a work queue, and what the tools say when the dictionary or a table does not answer."""
from __future__ import annotations

import contextlib
import datetime as dt
import types

import pytest

import sqlbox
from test_knowledge import world  # noqa: F401  (the fixture)


def boom(*_a, **_k):
    raise RuntimeError("it did not answer")


@pytest.mark.parametrize("kind, given, kept", [("list", '["a", 3]', ["a", "3"]), ("list", "a, b ,", ["a", "b"]), ("list", ("a", 1), ["a", "1"]), ("bool", "on", True), ("bool", "no", False), ("int", None, 5), ("json", '{"a": 1}', {"a": 1}), ("json", "", None),
                                               ("float", "1.5", 1.5), ("choice", "b", "b"), ("other", "as it is", "as it is")])
def test_a_setting_as_it_is_written(kind, given, kept):
    from supagent.settings import Spec, _coerce

    assert _coerce(Spec("x.y", 5, kind, "", choices=("a", "b")), given) == kept


def test_a_choice_that_is_none():
    from supagent.settings import Spec, _coerce

    with pytest.raises(ValueError, match="x.y: one of a, b"):
        _coerce(Spec("x.y", "a", "choice", "", choices=("a", "b")), "c")


P = {"key": "a"}


@pytest.mark.parametrize("structure, why", [
    ([], "an object with a list"), ({"projects": ["a"]}, "a project: an object"), ({"projects": [{}]}, "without its key"), ({"projects": [P, P]}, "two projects of key a"), ({"projects": [{**P, "value_id": True}]}, "value_id is an id"),
    ({"projects": [P], "links": [{"from": "a", "to": "z"}]}, "keys of the projects"), ({"projects": [P], "links": [{"from": "a", "to": "a"}]}, "between two projects"), ({"projects": [P], "apart": [["a", "a"]]}, "kept apart")])
def test_an_overview_that_does_not_hold(structure, why):
    from supagent.knowledge.overview import clean

    with pytest.raises(ValueError, match=why):
        clean(structure)


def test_an_overview_as_it_is_kept():
    from supagent.knowledge.overview import clean

    out = clean({"projects": [{"key": "a", "parts": [1, 2], "suggested": [2, 3], "value_id": 9}, {"key": "b"}], "links": [{"from": "a", "to": "b", "what": " feeds "}], "apart": [["a", "b"]], "rules": ["one"], "notes": " n "})
    assert out["projects"][0]["suggested"] == [3] and out["links"] == [{"from": "a", "to": "b", "what": "feeds", "both_ways": False}] and out["apart"] == [["a", "b"]] and out["notes"] == "n"


def test_the_charts_and_dashboards_a_question_names(ctx):
    from superset.extensions import db
    from superset.models.dashboard import Dashboard

    from supagent.knowledge import scope as S

    board = Dashboard(dashboard_title="Zqx nightly runs", slug="zqx-nightly")
    db.session.add(board)
    db.session.commit()
    try:
        assert S.references("  ") == ([], [])
        assert S.references(f"look at /superset/dashboard/{board.id}/ please")[1] == [board.id]
        assert S.references("look at /superset/dashboard/zqx-nightly/ and /superset/dashboard/zqx-unknown/")[1] == [board.id]
        assert S.references("why are the zqx nightly runs late?")[1] == [board.id]
        seen = []
        real = S.bind_charts
        S.bind_charts = lambda scope, charts, boards, why, names: seen.append((charts, boards)) or (boom() if boards == [8] else None)
        try:
            S.learn_from_call(S.Scope(), "chart_image", {"request": {"chart_id": "7"}})
            S.learn_from_call(S.Scope(), "chart_image", {"dashboard_id": 8})                    # what fails is no lost answer
            S.learn_from_call(S.Scope(), "find_data", {"chart_id": 1})
        finally:
            S.bind_charts = real
        assert seen == [([7], []), ([], [8])]
    finally:
        db.session.delete(board)
        db.session.commit()


def test_the_work_that_follows_a_save_is_kept_until_it_is_done(app, monkeypatch):
    from supagent.knowledge import apply as A

    monkeypatch.setattr(A, "_JOBS", {"catalog": None, "prefixes": set(), "objects": set(), "llm_context": False})
    monkeypatch.setattr(A, "_WORKER", {"thread": types.SimpleNamespace(is_alive=lambda: True)})
    monkeypatch.setattr(A, "_state", lambda **kw: None)
    with app.app_context():
        A.later("catalog", before={"a": "first"})
        A.later("catalog", before={"a": "second"})
        A.later("objects", ids=[3, 4])
        A.later("llm_context")
        A.later("chunks", prefix="memory:")
    assert A._JOBS == {"catalog": {"a": "first"}, "prefixes": {"memory:"}, "objects": {3, 4}, "llm_context": True}       # what the catalog said before the first of them


def test_the_audit_says_what_waits_or_is_not_used(ctx, monkeypatch):
    from superset.extensions import db

    from supagent import settings
    from supagent.agent import RULE_CHARS, RULES_GIVEN
    from supagent.knowledge import catalog, embeddings
    from supagent.knowledge.audit import audit
    from supagent.models import Chunk, Doc, Memory

    rows = [Memory(scope="team", text="Zqx: always in UTC", status="proposed"), Doc(kind="url", title="Zqx guide", enabled=True, status="error", content="x"), Doc(kind="url", title="Zqx empty", enabled=True, status="ok", content=" ")]
    db.session.add_all(rows)
    db.session.commit()
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda k: False if k == "search.enabled" else real(k))
    monkeypatch.setattr(catalog, "rules", lambda: [{"title": f"rule {i}", "text": "x" * (RULE_CHARS + 1 if i == 0 else 9)} for i in range(RULES_GIVEN + 1)])
    monkeypatch.setattr(embeddings, "enabled", lambda: True)
    monkeypatch.setattr(embeddings, "model", lambda: "zqx-model")
    monkeypatch.setattr("supagent.knowledge.index.sync", lambda **kw: {"added": 1, "changed": 0, "removed": 0})
    extra = Chunk(ref="doc:zqx", kind="document", title="t", text="x", content_hash="h")
    db.session.add(extra)
    db.session.commit()
    try:
        said = " | ".join(audit()["problems"])
        for words in ("1 searchable pieces are out of step", "no vector of zqx-model yet", "are always given", "rule 'rule 0' is longer", "team memories wait for an admin", "'Zqx guide' could not be read", "'Zqx empty' has no text", "the knowledge search is off"):
            assert words in said, (words, said)
    finally:
        for r in rows + [extra]:
            db.session.delete(r)
        db.session.commit()


def test_the_size_of_the_vectors(ctx, monkeypatch):
    from supagent.knowledge import embeddings, pgstore

    assert pgstore._dims(None) is None
    monkeypatch.setattr(embeddings, "embed", lambda texts: [types.SimpleNamespace(shape=(384,))])
    assert pgstore._dims("zqx-unknown-model") == 384
    monkeypatch.setattr(embeddings, "embed", boom)
    assert pgstore._dims("zqx-unknown-model") is None


def test_the_alerts_a_table_records(world, monkeypatch):  # noqa: F811
    """Still firing at the agent's time, by their status or by no end; a table that may not or cannot be read hides nothing."""
    from superset.extensions import db, security_manager

    from supagent import tools as T
    from supagent.knowledge.store import upsert
    from supagent.models import KObject, Run

    at = dt.datetime(2026, 9, 24, 12, 0)
    run = db.session.query(Run).first()
    for name, more in (("alerts-status", {"status": "state"}), ("alerts-end", {"end": "until"}), ("alerts-hidden", {}), ("alerts-broken", {}), ("alerts-nostart", {"start": None})):
        upsert(run, world["s_jobs"], "index", "", name, {"stats": {"kind": {"kind": "alerts", "start": "since", **more}}})
    db.session.commit()
    monkeypatch.setattr("supagent.agent.now", lambda: at)
    monkeypatch.setattr(security_manager, "raise_for_access", lambda database=None, sql="", **kw: boom() if "hidden" in sql else None)
    monkeypatch.setattr(T, "_table_database", lambda table, ref: world["jobs"])
    ago = lambda h: at - dt.timedelta(hours=h)  # noqa: E731
    sqlbox.install(monkeypatch, {"alerts-status": (("since", "state", "name", "_id"), [(ago(2), "firing", "Disk full", "x"), (ago(3), "resolved", "CPU", "y"), (ago(-1), "firing", "Later", "z")]),
                                 "alerts-end": (("since", "until", "name"), [(ago(5), ago(1), "Over"), (ago(4), None, "Open")])}, refuse=["alerts-broken"])
    monkeypatch.setattr(T, "_rls_connection", lambda d: T._db_connection(d, extract=False))
    out = {x["table"]: x for x in T._recorded_alerts()}
    assert set(out) == {"alerts-status", "alerts-end"}
    assert out["alerts-status"]["alerts"] == [{"since": "2026-09-24 10:00", "state": "firing", "name": "Disk full"}] and [a["name"] for a in out["alerts-end"]["alerts"]] == ["Open"]
    for o in db.session.query(KObject).filter(KObject.name.like("alerts-%")):
        db.session.delete(o)
    db.session.commit()


def test_a_join_key_with_several_rows(world, monkeypatch):  # noqa: F811
    """How many values repeat, also on an engine without HAVING (by the counts), asked once every while."""
    from superset.extensions import security_manager

    from supagent import tools as T

    monkeypatch.setattr(security_manager, "raise_for_access", lambda **kw: None)
    monkeypatch.setattr(T, "_REPEATS", {})
    asked = sqlbox.install(monkeypatch, {"runs": (("job", "app"), [("a", "x"), ("a", "x"), ("b", "y"), ("b", "y"), ("c", "z")])})
    monkeypatch.setattr(T, "_rls_connection", lambda d: T._db_connection(d, extract=False))
    monkeypatch.setattr(T, "_rls_refusal", lambda *a, **k: None)
    assert T.repeated_keys(world["jobs"], "runs", "job") == 2 and T.repeated_keys(world["jobs"], "runs", "job") == 2 and len(asked) == 1

    class NoHaving:
        def execute(self, sql):
            if "HAVING" in sql or "unknown" in sql:
                boom()

        fetchall = staticmethod(lambda: [(5, 3)])

    monkeypatch.setattr(T, "_rls_connection", lambda d: contextlib.nullcontext(types.SimpleNamespace(cursor=NoHaving)))
    monkeypatch.setattr(T, "_REPEATS", {})
    assert T.repeated_keys(world["jobs"], "runs", "job") == 1 and T.repeated_keys(world["jobs"], "runs", "unknown") is None


def test_the_values_of_the_fields_a_word_names(world):  # noqa: F811
    from supagent.knowledge.ambiguity import db_values_of

    assert db_values_of("node") == {"NODE": ["srv-1", "srv-2", "srv-3", "srv-4"]} and db_values_of("stat") == {"STATUS": ["FAILED", "SUCCESS"]} and db_values_of("zq") == {}


def test_a_written_querys_database_and_what_the_late_rows_waited_for(world, monkeypatch):  # noqa: F811
    from supagent import settings
    from supagent.agent import Agent
    from supagent.knowledge import brief

    one = types.SimpleNamespace(chat_history=[{"queries": [{"database_id": 77, "query": 'SELECT 1 FROM "runs"'}]}], _upstream_logs=lambda found, req, content: " Their logs: none.")
    assert Agent._database_of(one, "runs") == 77 and Agent._database_of(one, "jobs") == world["jobs"].id and Agent._database_of(one, "zqx") is None
    monkeypatch.setattr(brief, "inputs_of", lambda names: [("rates", "application", names[0])])
    real, on = settings.get, {"agent.inputs_walk": True}
    monkeypatch.setattr(settings, "get", lambda k: on.get(k, real(k)))
    said = Agent._inputs_note(one, {"request": {"where": "app = 'risk'"}})
    assert "rates (application), which risk takes in" in said and said.endswith("Their logs: none.") and Agent._inputs_note(one, {"where": "x > 3"}) == ""
    monkeypatch.setattr(brief, "inputs_of", boom)
    assert Agent._inputs_note(one, {"where": "app = 'risk'"}) == ""
    on["agent.inputs_walk"] = False
    assert Agent._inputs_note(one, {"where": "app = 'risk'"}) == ""


def test_the_datasets_of_the_catalogs_metrics(ctx, monkeypatch, capsys):
    """The saved metrics of catalog.yaml: one dataset each, made, then updated; a metric without one makes none."""
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db
    from superset.models.core import Database

    from supagent import tools as T

    base = Database(database_name="zqx metrics", sqlalchemy_uri="sqlite://")
    db.session.add(base)
    db.session.commit()
    spec = {"metrics": {"tables": {"zqx_requests_total": {"description": " Requests. ", "saved_metrics": {"rate": {"sql": "SUM(value)", "label": "Rate"}}}, "zqx_plain": {}}}}
    monkeypatch.setattr(T, "_catalog", lambda: spec)
    monkeypatch.setattr(T, "_database", lambda ref, backend=None: db.session.get(Database, base.id))
    monkeypatch.setattr(T, "_as_user", contextlib.nullcontext)
    monkeypatch.setattr(SqlaTable, "fetch_metadata", lambda self: self.columns.append(_ts()))

    def _ts():
        from superset.connectors.sqla.models import TableColumn

        return TableColumn(column_name="ts", type="TIMESTAMP")

    try:
        T.push_metrics()
        T.push_metrics()
        said = capsys.readouterr().out
        assert "(created): rate" in said and "(updated): rate" in said
        t = db.session.query(SqlaTable).filter_by(database_id=base.id).one()
        assert (t.table_name, t.main_dttm_col, t.description, [m.expression for m in t.metrics], t.columns[0].is_dttm) == ("zqx_requests_total", "ts", "Requests.", ["SUM(value)"], True)
    finally:
        db.session.rollback()
        for t in db.session.query(SqlaTable).filter_by(database_id=base.id):
            db.session.delete(t)
        db.session.delete(db.session.get(Database, base.id))
        db.session.commit()
