"""A metric no dashboard shows is known by its name only (the light learning): what is asked of it, a server, a split, is
found live or said; the figure of all the servers is never given as the figure of one."""
from __future__ import annotations

import datetime as dt
import re
from types import SimpleNamespace as NS

import pytest

HELD = {"instance": ["srv-1:9100", "srv-2:9100"], "job": ["node"], "env": ["prod"]}

pytestmark = pytest.mark.usefixtures("ctx")


class Conn:
    """A played Prometheus: node_load5 of two servers."""

    def __init__(self, held=None):
        self.held, self.asked, self.zone, self.client = HELD if held is None else held, [], NS(utc_ms=lambda d: int(d.timestamp() * 1000)), self

    def label_names(self, match, a, b):
        self.asked.append(("names", match))
        return ["__name__", *self.held]

    def label_values(self, name, match, a, b):
        return self.held[name]

    def query_range(self, expr, a, b, step):
        self.asked.append(expr)
        if not self.held:
            return []
        return [NS(labels={}, points=[(a + i * step, 2.0) for i in range(12)])]


def read(where=None, by=None, conn=None, labels=None, name="node_load5"):
    from supagent.light import measures as M
    from supagent.light.reading import Reading, Shared
    from supagent.light.window import Window

    now = dt.datetime(2026, 9, 24, 23, 30)
    conn = conn or Conn()
    r = M._metric(conn, Reading(system="metric", board="", board_title="lab", title=name), (name, "gauge", None, None), labels or {},
                  Shared(window=Window(now - dt.timedelta(days=1), now, "last 24 hours"), now=now, where=where or {}), by, None, False)
    return r, [x for x in conn.asked if isinstance(x, str)]


def test_a_server_known_as_node_is_found_under_the_label_that_names_it_here(app):
    r, asked = read({"node": "srv-1"})
    assert asked[0] == 'node_load5{instance=~"(?i:srv\\\\-1([.][a-z0-9.-]+)?)(:[0-9]+)?"}' and "for all" not in r.title and not r.note


def test_the_label_of_the_same_name_is_used_as_it_is(app):
    _r, asked = read({"node": "srv-1"}, conn=Conn({"node": ["srv-1"], "instance": ["srv-1:9100"]}))
    assert asked[0] == 'node_load5{node=~"(?i:srv\\\\-1([.][a-z0-9.-]+)?)(:[0-9]+)?"}'


@pytest.mark.parametrize("where, said", [({"node": "srv-9"}, "not only srv-9: it has no node"), ({"application": "RISK"}, "not only RISK: it has no application")])
def test_what_it_cannot_be_read_for_is_said_with_the_figure(app, where, said):
    from supagent.light import say
    from supagent.light.window import Window

    r, asked = read(where)
    assert "{" not in asked[0] and said in r.title and r.note
    w = Window(dt.datetime(2026, 9, 23, 23), dt.datetime(2026, 9, 24, 23), "last 24 hours")
    assert said in say.brief([r], w, False) and said in say.for_llm([r], w, 2000)


def test_a_split_by_server_uses_the_label_that_names_them_and_an_unknown_one_is_said(app):
    r, asked = read(by=["server"])
    assert asked[0] == "avg by (instance) (node_load5)" and r.title.endswith("by instance")
    r, _asked = read(by=["desk"])
    assert "it has no desk to split by" in r.title


def test_a_metric_without_data_says_no_data_not_a_missing_label(app):
    r, _asked = read({"node": "srv-1"}, conn=Conn({}))
    assert r.status == "empty" and "no data in this period for node = srv-1" in r.reason and "for all" not in r.title


def test_learned_labels_cost_no_request(app):
    conn = Conn()
    read({"pool": "P1"}, conn=conn, labels={"pool": 3})
    assert not [x for x in conn.asked if isinstance(x, tuple)] and 'pool="P1"' in conn.asked[0]


# ---- the same for the fields of an index
@pytest.fixture()
def index(ctx, monkeypatch):
    """A played index `jobs`; the fields and the servers each holds are the test's."""
    from superset.extensions import db
    from superset.models.core import Database

    from supagent import sources as tools
    from supagent.models import KObject, Source

    made, asked, held = [], [], {}

    def keep(o):
        db.session.add(o)
        db.session.flush()
        made.append((type(o), o.id))
        return o

    base = keep(Database(database_name="unlearned lab", sqlalchemy_uri="sqlite://"))
    source = keep(Source(database_id=base.id, database_name="unlearned lab", backend="osagg"))

    def run(database, sql, most, extract=False):
        asked.append(sql)
        if "MIN(" in sql:
            return [], [("2026-08-01 00:00:00", "2026-09-24 23:30:00")], False
        m = re.search(r'AND \(?"(\w+)" (?:=|ILIKE) \'([^\']+)\'', sql)
        return [], [(5 if m is None or m.group(2) in held.get(m.group(1), ()) else 0,)], False

    monkeypatch.setattr(tools, "_run", run)
    monkeypatch.setattr("supagent.security.can_use_database", lambda d: True)

    def ask(fields, where=None, by=None):
        from supagent.light import measures as M
        from supagent.light.reading import Shared
        from supagent.light.window import Window

        held.update(fields)
        ob = keep(KObject(source_id=source.id, kind="index", name="jobs", stats={"time_field": "@timestamp"}))
        for f in fields:
            keep(KObject(source_id=source.id, kind="field", name=f, parent="jobs", data_type="keyword"))
        db.session.commit()
        now = dt.datetime(2026, 9, 24, 23, 30)
        r = M.read_field(ob, Shared(window=Window(now - dt.timedelta(days=1), now, "last 24 hours"), now=now, where=where or {}), by, None, False)
        return r, asked

    yield ask
    db.session.rollback()
    for model, i in reversed(made):
        db.session.query(model).filter(model.id == i).delete()
    db.session.commit()


def test_an_index_with_the_field_itself_is_filtered_by_it_without_a_check(index):
    r, asked = index({"NODE": ["srv-1"], "HOST": []}, {"node": "srv-1"})
    assert "where NODE = srv-1" in r.title and "\"NODE\" ILIKE 'srv-1'" in r.query and not [q for q in asked if '"HOST"' in q]


def test_the_field_that_holds_the_server_is_used_not_the_first_that_could(index):
    r, _asked = index({"HOST": ["gateway-1"], "SERVER": ["srv-1"]}, {"node": "srv-1"})
    assert "where SERVER = srv-1" in r.title and "\"SERVER\" ILIKE 'srv-1'" in r.query and '"HOST"' not in r.query


@pytest.mark.parametrize("fields", [{"HOST": ["gateway-1"]}, {"STATUS": ["OK"]}])
def test_an_index_that_does_not_know_the_server_says_the_figure_is_for_all(index, fields):
    r, _asked = index(fields, {"node": "srv-1"})
    assert "not only srv-1" in r.title and "srv-1" not in r.query


def test_an_index_is_split_by_the_field_that_names_its_servers(index):
    r, _asked = index({"SERVER": ["srv-1"]}, by=["server"])
    assert r.title == "documents in jobs by SERVER"


def test_a_split_an_index_does_not_have_is_said(index):
    r, _asked = index({"SERVER": ["srv-1"]}, by=["desk"])
    assert "it has no desk to split by" in r.title
