"""Which indices a panel reads: one rule for the chat, the map, the documentation and the learning (light/indices.py)."""
from __future__ import annotations

import pytest


@pytest.mark.parametrize("pattern, name, yes", [
    ("logs-*", "logs-app-*", True), ("logs-*", "logs-app-2026.12", True), ("logs-app-2026*", "logs-app-*", True), ("LOGS-*", "logs-app", True), ("orders", "orders", True),
    ("orders", "orders-old", False), ("logs-*,-logs-test*", "logs-test-1", False), ("logs-*,-logs-test*", "logs-app", True), ("a,b", "b", True), ("", "b", False), ("orders", "logs-*", False)])
def test_a_pattern_and_an_index(app, pattern, name, yes):
    from supagent.light.indices import fits

    assert fits(pattern, name) is yes


def test_what_a_panels_uses_say_of_the_known_indices(app):
    from supagent.light.indices import WIDE, Known

    k = Known(["logs-app-*", "Logs-Web", "orders", "orders-2026*", *[f"m-{i}" for i in range(WIDE + 1)]])
    assert k.spread(["index:logs-*", "field:logs-*/app", "metric:up"]) == [
        "index:logs-*", "index:logs-app-*", "index:logs-web", "field:logs-*/app", "field:logs-app-*/app", "field:logs-web/app", "metric:up"]
    assert k.of("orders") == ["orders"] and k.of("orders-2026.09") == ["orders-2026*"] and k.of("nothing") == []
    assert k.of("m-*") == [] and k.spread(None) == []                 # a pattern over everything says nothing of each
    assert Known([f"m-{i}" for i in range(99)] + ["m-*"]).of("m-*") == ["m-*"]


def test_the_chat_the_map_and_the_learning_follow_a_pattern(ctx):
    from superset.extensions import db

    from supagent.light import finder, learning
    from supagent.models import BoardCard, KObject, Source

    db.session.query(BoardCard).delete()
    s = Source(database_id=9301, database_name="patterns", backend="osagg")
    db.session.add(s)
    db.session.flush()
    db.session.add_all([KObject(source_id=s.id, kind="index", name="zlogs-app-*", parent="", stats={}),
                        KObject(source_id=s.id, kind="field", name="POOL", parent="zlogs-app-*", data_type="keyword", stats={"values": ["POOL_Z1"]}),
                        BoardCard(system="osd", board="b", panel="", title="Pools", board_title="Pools", uses=[], spec={}),
                        BoardCard(system="osd", board="b", panel="1", title="By pool", board_title="Pools", uses=["index:zlogs-*", "field:zlogs-*/POOL"], spec={}),
                        BoardCard(system="grafana", board="g", panel="1", title="By node", board_title="G", uses=[], spec={"queries": [{"expr": 'x{zpool="a"}'}]})])
    db.session.commit()
    sid = s.id
    try:
        ix = finder.build()
        assert [h.name for h in ix.panels_of("index:zlogs-app-*")] == ["By pool"] == [h.name for h in ix.panels_of("field:zlogs-app-*/POOL")]
        assert [h.name for h in ix.panels_of("label:zpool")] == ["By node"]
        assert learning.on_dashboards("index")["zlogs-app-*"] == 1 and learning.on_dashboards("metric") == {}
    finally:
        db.session.rollback()
        db.session.query(BoardCard).delete()
        db.session.query(KObject).filter(KObject.source_id == sid).delete()
        db.session.query(Source).filter(Source.id == sid).delete()
        db.session.commit()
