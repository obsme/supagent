"""0.9.5: one table for each set of documents. A family of rolled-over indices and an alias on all of them are one
table; an alias on the newest index only (a write alias) is a part of it, never a table of its own; a data stream
is said to be one (its backing indices, its generations deleted by retention); an alias with a filter (fewer
documents) and an alias on several unrelated indices stay tables of their own."""

from __future__ import annotations

from test_knowledge import world  # noqa: F401  (the fixture)


class Meta:
    def __init__(self, indices):
        self.indices = indices


class Conn:
    """The connector as the learner sees it: the indices each name reads (its mapping) and its documents."""

    def __init__(self, reads, docs):
        self.reads, self.docs, self.asked = reads, docs, []
        conn = self

        class Transport:
            @staticmethod
            def count(name, query):
                conn.asked.append(name)
                return conn.docs[name]

        self.transport = Transport()

    def table_meta(self, name):
        return Meta(self.reads[name]) if name in self.reads else None


SPANS = ["jaeger-span-000001", "jaeger-span-000002", "jaeger-span-000003"]
BACKING = [f".ds-ss4o_logs-default-namespace-00000{g}" for g in range(2, 8)]


def _run(monkeypatch, kinds, objects, families, reads, docs, known=(), datasets=()):
    from supagent.knowledge import containers

    monkeypatch.setattr(containers, "container_kinds", lambda conn: kinds)
    return containers.one_table_each(Conn(reads, docs), objects, families, set(known), set(datasets))


def test_a_family_its_read_alias_and_its_write_alias_are_one_table(world, monkeypatch):  # noqa: F811
    kinds = {**{i: "index" for i in SPANS}, "jaeger-span-read": "alias", "jaeger-span-write": "alias",
             "ss4o_logs-default-namespace": "data_stream"}
    objects = {"jaeger-span-*": SPANS[-1], "jaeger-span-read": "jaeger-span-read", "jaeger-span-write": "jaeger-span-write",
               "ss4o_logs-default-namespace": "ss4o_logs-default-namespace"}
    reads = {"jaeger-span-read": SPANS, "jaeger-span-write": SPANS[-1:], "ss4o_logs-default-namespace": BACKING}
    docs = {"jaeger-span-*": 26222, "jaeger-span-read": 26222, "jaeger-span-write": 4222}
    left, said = _run(monkeypatch, kinds, objects, {"jaeger-span-*": SPANS}, reads, docs)
    assert sorted(left) == ["jaeger-span-read", "ss4o_logs-default-namespace"]          # one table for the spans
    assert said["jaeger-span-read"]["names"] == [{"name": "jaeger-span-*", "kind": "pattern"}]
    part = said["jaeger-span-read"]["parts"][0]
    assert (part["name"], part["indices"], part["of"], part["docs"], part["newest"]) == \
        ("jaeger-span-write", ["jaeger-span-000003"], 3, 4222, True)
    ds = said["ss4o_logs-default-namespace"]["data_stream"]
    assert (ds["backing"], ds["first"], ds["latest"], ds["gone_before"]) == (6, BACKING[0], BACKING[-1], 2)
    # the pattern already learned (or a dataset on it) keeps its name; the alias is then its other name
    left, said = _run(monkeypatch, kinds, objects, {"jaeger-span-*": SPANS}, reads, docs, datasets={"jaeger-span-*"})
    assert "jaeger-span-*" in left and "jaeger-span-read" not in left
    assert said["jaeger-span-*"]["names"] == [{"name": "jaeger-span-read", "kind": "alias"}]
    assert said["jaeger-span-*"]["parts"][0]["name"] == "jaeger-span-write"


def test_an_alias_with_a_filter_or_on_unrelated_indices_stays_a_table(world, monkeypatch):  # noqa: F811
    kinds = {"app-logs": "index", "sys-logs": "index", "all-logs": "alias", "app-errors": "alias",
             "customers_v3": "index", "customers": "alias"}
    objects = {k: k for k in kinds}
    reads = {"all-logs": ["app-logs", "sys-logs"], "app-errors": ["app-logs"], "customers": ["customers_v3"]}
    docs = {"app-logs": 900, "sys-logs": 300, "all-logs": 1200, "app-errors": 40, "customers_v3": 77, "customers": 77}
    left, said = _run(monkeypatch, kinds, objects, {}, reads, docs)
    assert sorted(left) == ["all-logs", "app-errors", "app-logs", "customers", "sys-logs"]   # the filter: fewer docs
    assert said["customers"]["names"] == [{"name": "customers_v3", "kind": "index"}]
    assert said["all-logs"]["alias"] == {"indices": 2, "first": "app-logs", "latest": "sys-logs"}
    assert "parts" not in said.get("all-logs", {}) and "names" not in said.get("app-logs", {})
    # names only, no alias nor data stream: nothing asked, nothing said
    from supagent.knowledge import containers

    monkeypatch.setattr(containers, "container_kinds", lambda conn: {})
    conn = Conn({}, {})
    assert containers.one_table_each(conn, {"a": "a", "b-*": "b-2"}, {"b-*": ["b-1", "b-2"]}, set(), set()) == \
        ({"a": "a", "b-*": "b-2"}, {}) and conn.asked == []


