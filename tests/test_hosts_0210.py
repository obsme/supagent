"""One server, however it is written: with or without its domain, any case, any port, in the metrics, the indices, the charts and Kibana."""
from __future__ import annotations

import re
from types import SimpleNamespace as NS

import pytest

from supagent.light import entities as E
from supagent.light import hosts

FULLS = ["srv-3.lan.example", "srv-33.lan.example", "app-1.north.example", "app-1.south.example"]


@pytest.fixture(autouse=True)
def known(monkeypatch):
    short = E.short_names(FULLS)
    monkeypatch.setattr(E, "_SHORT", short)
    monkeypatch.setattr(E, "_FULLS", {s: f for f, s in short.items()})
    monkeypatch.setattr(E, "_TWINS", E.twin_names(FULLS))


CASES = [
    ("srv-3", ["srv-3", "SRV-3:9100", "srv-3.lan.example", "SRV-3.LAN.EXAMPLE:9100"], ["srv-33", "srv-3b", "asrv-3", "srv-3-db", "srv-3-db.lan.example"]),
    ("SRV-3.lan.example", ["srv-3", "srv-3.lan.example:9100", "srv-3:9100"], ["srv-3.other.example", "srv-33.lan.example", "srv-3xlan.example"]),
    ("srv-3:9100", ["srv-3", "srv-3:9200", "srv-3.lan.example"], ["srv-33"]),
    ("srv-3.other.example", ["srv-3.other.example", "srv-3.other.example:9100"], ["srv-3", "srv-3.lan.example"]),      # another machine than the one that is known
    ("new-7.lan.example", ["new-7", "new-7.lan.example"], ["new-7.other.example", "new-77"]),                            # nothing known: its name alone is the same
    ("app-1.north.example", ["app-1.north.example:9100", "APP-1.north.example"], ["app-1.south.example", "app-1"]),
    ("10.0.0.4", ["10.0.0.4", "10.0.0.4:9100"], ["10.0.0.41", "10.0.0.4.lan.example", "10a0b0c4"]),
    ("db_ora_1", ["db_ora_1", "DB_ORA_1.lan.example"], ["dbxora_1", "db_ora_11"]),
]


def _sql(said: str, v: str) -> bool:
    """The condition read as SQL does, on one value."""
    def one(m):
        like = re.sub(r"\\(.)|(%)|(.)", lambda x: re.escape(x[1]) if x[1] else ".*" if x[2] else re.escape(x[3]).replace("_", "."), m[2])
        return str(re.fullmatch(like, v.lower() if m[1].startswith("LOWER") else v, 0 if m[1].startswith("LOWER") else re.I) is not None)
    return eval(re.sub(r"""(LOWER\("H"\) LIKE|"H" ILIKE) '([^']*)'(?: ESCAPE '\\')?""", one, said).replace(" OR ", " or ").replace("NOT ", "not "))


def _query(q, v: str) -> bool:
    (kind, body), = q.items()
    if kind == "bool":
        return any(_query(x, v) for x in body["should"])
    if kind == "multi_match":
        return body["query"].lower() == v.lower()
    want = next(iter(body.values()))["value"].lower()
    return v.lower() == want if kind == "term" else v.lower().startswith(want)


@pytest.mark.parametrize("asked, yes, no", CASES)
def test_the_same_server_in_every_source(asked, yes, no):
    label = re.fullmatch(r'instance=~"(.*)"', hosts.matcher("instance", [asked]))[1].replace("\\\\", "\\")
    for ilike in (True, False):
        sql = hosts.condition('"H"', [asked], ilike=ilike)
        assert [v for v in yes if not _sql(sql, v)] == [] and [v for v in no if _sql(sql, v)] == [], sql
    assert [v for v in yes if not re.fullmatch(label, v)] == [] and [v for v in no if re.fullmatch(label, v)] == []
    assert [v for v in yes if not _query(hosts.query(["H"], asked), v)] == [] and [v for v in no if _query(hosts.query(["H"], asked), v)] == []
    assert all(hosts.same(asked, v) for v in yes) and not any(hosts.same(asked, v) for v in no)


def test_those_that_are_left_out():
    assert hosts.matcher("host", ["srv-3", "srv-4"], "!=").startswith('host!~"(?i:srv') and _sql(hosts.condition('"H"', ["srv-3"], "!="), "srv-4")
    assert not _sql(hosts.condition('"H"', ["srv-3"], "!="), "SRV-3.lan.example")
    assert "O''Hara" in hosts.condition('"H"', ["O'Hara"])


@pytest.mark.parametrize("name, yes", [("instance", True), ("EXEC_HOST", True), ("source_server", True), ("hostname", True), ("STATUS", False), ("application", False), ("kubernetes.pod_name", False)])
def test_which_fields_hold_servers(name, yes):
    assert hosts.is_server(name) is yes


def test_a_field_that_a_person_put_with_the_servers(monkeypatch):
    monkeypatch.setitem(E._STATE, "atlas", NS(server_names=frozenset({"equipment"})))
    assert hosts.is_server("EQUIPMENT") and not hosts.is_server("CHANNEL")


def test_several_machines_with_one_name():
    assert hosts.twins("app-1") == ["app-1.north.example", "app-1.south.example"] and hosts.twins("app-1.north.example") == [] and hosts.twins("srv-3") == []
    assert hosts.written_in_ways(["srv-3", "SRV-3.lan.example"]) and not hosts.written_in_ways(["srv-3", "srv-33"])


def test_one_line_for_each_server():
    rx = re.search(r"'(\^.*\$)', '(.*)'\)$", hosts.one_name('"H"'))
    for v, name in (("SRV-3.LAN.example:9100", "srv-3"), ("srv-3", "srv-3"), ("srv-3:9100", "srv-3"), ("10.0.0.4", "10.0.0.4"), ("db_ora_1.lan.example", "db_ora_1")):
        assert re.sub(rx[1], rx[2], v.lower()) == name


def test_a_name_looked_for_in_some_places_only_is_not_said_unknown(ctx, monkeypatch):
    from supagent.light import lookup

    some = [("label", 1, f"l{i}", "") for i in range(3)]
    monkeypatch.setattr(lookup, "_all_places", lambda sources: some)
    monkeypatch.setattr(lookup, "_ask", lambda place, name, moment: ("", [], ""))
    assert lookup._find("srv-9", "admin", {1}, 3.0).whole is True
    monkeypatch.setattr(lookup, "LABELS", 2)
    assert lookup._find("srv-9", "admin", {1}, 3.0).whole is False


def test_distinct_servers_are_counted_once_whatever_their_writing(ctx, monkeypatch):
    from supagent.light import measures

    x = measures.OnIndex.__new__(measures.OnIndex)
    x.ways = frozenset(["HOST"])
    assert "regexp_replace" in x.col("HOST") and x.col("STATUS") == '"STATUS"'
