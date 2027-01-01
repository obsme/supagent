"""Several servers by one name: a star, a regular expression, or "the lon servers"."""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures("app")
NAMES = {"srv-lon-001": ("srv-lon-001", "srv-lon-001.corp.example"), "srv-lon-002": ("srv-lon-002",), "wsrv-lon-01": ("wsrv-lon-01.corp.example",), "srv-tok-001": ("srv-tok-001",), "srv-tok-002": ("srv-tok-002",),
         "db_ora_01": ("db_ora_01",), "db_ora_02": ("db_ora_02",)}


@pytest.fixture()
def index(ctx, monkeypatch):
    from supagent.light import finder

    ix = finder.Index()
    ix.servers = dict(NAMES)
    ix.values = {w: [("label", 1, "instance", "node_load1", w), ("field", 2, "EXEC_HOST", "runs", w)] for ways in NAMES.values() for w in ways}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    return ix


@pytest.mark.parametrize("q, read", [
    ("lon servers all up?", "servers *-lon-* all up?"), ("cpu of the servers in London", "cpu of the servers *-lon-*"), ("cpu des serveurs de tok", "cpu des serveurs srv-tok-*"), ("ora hosts memory", "hosts db_ora_* memory"),
    ("cpu of srv-lon-.*", "cpu of srv-lon-*"), (r"cpu of srv-lon-\d+", "cpu of srv-lon-*"), ("cpu of srv-lon-*", "cpu of srv-lon-*"), ("which servers are down?", "which servers are down?"), ("srv servers", "srv servers"),
    ("partner servers", "partner servers"), ("corp servers", "corp servers"), ("slow servers", "slow servers"), ("cpu of the servers of shop", "cpu of the servers of shop"), ("a.*b", "a.*b"),
    ("cpu of all srv-lon", "cpu of all srv-lon*"), ("the srv-lon servers", "the srv-lon* servers"), ("cpu of all srv-lon-001", "cpu of all srv-lon-001"), ("cpu of srv-lon", "cpu of srv-lon"), ("tous les serveurs db_ora", "tous les serveurs db_ora*")])
def test_a_group_of_servers_as_it_is_read(index, q, read):
    from supagent.light import written

    index.in_name = {"partner": [1]}
    index.servers = {k: v for k, v in NAMES.items() if q not in ("srv servers", "corp servers") or k.startswith("srv")} if q != "corp servers" else {k: (f"{k}.corp.example",) for k in NAMES}
    assert written.groups(q) == read


def test_where_they_are_written(index):
    found = index.places("cpu of srv-lon-* yesterday")
    assert found == {"srv-lon-*": [("label", 1, "instance", "node_load1", "srv-lon-*"), ("field", 2, "EXEC_HOST", "runs", "srv-lon-*")]}
    assert index.places("cpu of srv-lon-*", {1})["srv-lon-*"] == [("label", 1, "instance", "node_load1", "srv-lon-*")]
    assert index.places("cpu of srv-ber-*") == {} and index.servers_like("*-ber-*") == []


@pytest.mark.parametrize("name, stars, same", [("srv-lon-001", "srv-lon-*", True), ("SRV-LON-001.CORP.EXAMPLE:9100", "srv-lon-*", True), ("srv-tok-001", "srv-lon-*", False), ("wsrv-lon-01", "*-lon-*", True), ("srv-lon-001", "*-001", True),
                                               ("srv-lon-001.corp.example", "*-001", True), ("srv-lon-0011", "*-001", False)])
def test_a_name_and_a_pattern(name, stars, same):
    import re

    from supagent.light import hosts

    assert hosts.same(name, stars) is same and hosts.same(stars, name) is same
    assert (re.fullmatch(hosts.pattern([stars]), name) is not None) is same      # (as Prometheus reads it: whole)


def test_a_pattern_in_sql_and_in_opensearch():
    from supagent.light import hosts

    assert hosts.condition('"HOST"', ["srv_lon-*"]) == "(\"HOST\" ILIKE 'srv\\_lon-%' ESCAPE '\\')"
    assert hosts.condition('"HOST"', ["*-db"]) == "(\"HOST\" ILIKE '%-db' OR \"HOST\" ILIKE '%-db:%' OR \"HOST\" ILIKE '%-db.%')"
    assert hosts.condition('"HOST"', ["srv-lon-*"], "!=").startswith("NOT (")
    some = hosts.query(["HOST"], "srv-lon-*")["bool"]["should"]
    assert some == [{"wildcard": {"HOST": {"value": "srv-lon-*", "case_insensitive": True}}}] and len(hosts.query(["HOST"], "*-db")["bool"]["should"]) == 3


def test_one_server_with_several_writings_is_no_choice(ctx, monkeypatch):
    """ "Is it ok on lon-001?": three writings of one server were three choices."""
    from supagent.light import finder, written

    ix = finder.Index()
    ix.values = {w.lower(): [("label", 1, "instance", "node_load1", w)] for w in ("srv-lon-001", "SRV-LON-001.CORP.EXAMPLE", "srv-lon-001.corp.example:9100")}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    assert written.in_short("ok on lon-001?") == [("lon-001", ["srv-lon-001"])]


@pytest.mark.parametrize("q, read", [
    ("cpu of server where most jobs failed", "jobs failed and cpu by server"), ("incidents sur applications avec le plus d'échecs ?", "échecs et incidents par applications"),
    ("cpu of server where LOAD_1 failed most", "LOAD_1 failed jobs and cpu by server"), ("memory of server where LOAD_1 runs most", "LOAD_1 jobs and memory by server"),     ("what is the memory of the servers with the most failed jobs yesterday?", "failed jobs and memory by servers yesterday"), ("which server has the most failed jobs?", "which server has the most failed jobs?"),
    ("memory of the 5 servers with the most failures", "memory of the 5 servers with the most failures"), ("jobs of the day with the most errors", "jobs of the day with the most errors"), ("cpu of srv-3", "cpu of srv-3"),
    ("incidents sur les serveurs qui échouent le plus ?", "échecs et incidents par serveurs"), ("incidents of the servers that fail the most", "failures and incidents by servers"), ("jobs that fail the most", "jobs that fail the most")])
def test_what_the_things_are_chosen_by_is_a_figure_too(ctx, q, read):
    from supagent.light import several

    assert several.of_the_most(q) == read


def test_transfers_and_runs_are_records(ctx):
    from supagent.light import linked

    assert linked.LINKS.search(linked._THE_RUNS.sub(" ", "shop transfers and runs side by side")) is None and linked.LINKS.search(linked._THE_RUNS.sub(" ", "what runs on srv-3")) is not None


def test_a_question_in_french_without_a_small_word(ctx):
    from supagent.light import say

    assert say.is_french("SHOP incidents ouverts ?") and say.is_french("transferts SHOP") and not say.is_french("SHOP open incidents ?")


def test_a_name_that_begins_with_a_vowel(ctx):
    from supagent.light import say

    assert say.elided("**Aucun** : pas de incidents ouverts, nombre de jobs, moyenne de UPTIME") == "**Aucun** : pas d\u2019incidents ouverts, nombre de jobs, moyenne de UPTIME"


def test_a_correction_without_its_comma(index):
    from supagent.light import written

    index.values["orders.in"] = [("label", 1, "queue", "mq_depth", "ORDERS.IN")]
    assert written.no_first("non la semaine dernière") == "non, la semaine dernière" and written.no_first("no ORDERS.IN") == "no, ORDERS.IN" and written.no_first("no, the runs") == "no, the runs"
    assert written.no_first("no jobs today?") == "no jobs today?" and written.no_first("non traités hier") == "non traités hier"


@pytest.mark.parametrize("name, read", [("server with most failures", "failures"), ("top failed job server", "failed job"), ("failed jobs", "failed jobs"), ("serveur avec le plus d'échecs", "échecs"), ("failed runs by server", "failed runs by server"), ("top jobs", "top jobs")])
def test_the_name_of_a_figure_is_not_who_has_the_most(ctx, name, read):
    from supagent.light import several

    assert several._WHO_HAS.sub("", several._WHO_HAS.sub("", name)).strip() == read


def test_the_source_that_has_the_servers_of_a_pattern(ctx, monkeypatch):
    """The load of the lon servers was read in another Prometheus, because it has the first of the usual metrics."""
    from supagent.light import entities, finder

    monkeypatch.setattr(entities, "_SHORT", {"srv-lon-001.corp.example": "srv-lon-001"})
    ix = finder.Index()
    ix.servers = dict(NAMES)
    assert set(ix.writings("srv-lon-*")) == {"srv-lon-001", "srv-lon-001.corp.example", "srv-lon-002"} and ix.writings("SRV-LON-001.corp.example:9100")[1:] == NAMES["srv-lon-001"] and ix.writings("SHOP") == ("shop",)
    import time

    ix.asked = {(1, "instance", "srv-lon-001"): (time.monotonic(), frozenset({"up"})), (1, "instance", "srv-lon-002"): (time.monotonic(), frozenset({"load"}))}
    assert ix.held_by(1, "instance", ["srv-lon-001", "srv-lon-002"]) == {"up", "load"} and ix.held_by(1, "instance", ["srv-tok-001"]) is None


@pytest.mark.parametrize("q", ["tu sais quoi sur les transferts ?", "t'as quoi comme données sur les jobs ?", "what fields for the runs?", "quels champs pour les runs ?"])
def test_what_there_is_asked_as_people_do(ctx, q):
    from supagent.light import form

    assert form.asks_said(q) == "what_exists"


def test_the_servers_of_a_town_whose_name_one_server_has_whole(index):
    from supagent.light import written

    index.servers = {**NAMES, "app-01": ("app-01.tokyo.example",)}
    index.values["tokyo"] = [("field", 2, "SITE", "runs", "TOKYO")]
    index.servers |= {"srv-toky-1": ("srv-toky-1",), "srv-toky-2": ("srv-toky-2",)}
    index.values |= {w: [("label", 1, "instance", "node_load1", w)] for w in ("srv-toky-1", "srv-toky-2", "app-01.tokyo.example")}
    del index.servers["srv-tok-001"], index.servers["srv-tok-002"]
    assert written.groups("load on all tokyo servers") == "load on all servers *toky*"
    index.values["tokyo"].append(("label", 1, "site", "node_load1", "tokyo"))
    assert written.groups("load on all tokyo servers") == "load on all tokyo servers"


@pytest.mark.parametrize("q", ["le serveur srv-lon-001 est-il encore en panne ?", "cpu of the server srv-lon-001", "cpu usage during the day of the server srv-lon-001.corp.example", "is the host db_ora_01 up?", "the server srv-lon-001:9100",
                               "servers srv-lon-001 and srv-tok-002", "is srv-lon servers-list ok", "node wsrv-lon-01 memory"])
def test_the_server_beside_its_kind_is_no_group(index, q):
    """Seen in the replay: "the server srv-lon-001" was read as the servers srv-*, as soon as another server has another name."""
    from supagent.light import written

    assert written.groups(q) == q


@pytest.mark.parametrize("q, read", [
    *((q, q) for q in ("cpu par serveur", "server load", "the server load of srv-par-1", "host cpu", "server batch jobs", "server disk usage", "server backup failed", "which job server failed", "top failed job server", "sql server sessions",
                       "grid server jobs", "node cpu usage", "machine load on monday", "host disk full?", "cpu of the batch server", "server cpu and load by server", "server file size", "all servers cpu", "servers with failed batch")),
    ("web servers up?", "servers web-* up?"), ("the servers of web", "the servers web-*"), ("batch servers load", "servers batch-* load"), ("load of the servers in paris", "load of the servers srv-par-*"), ("load of the srv-par servers", "load of the srv-par* servers"), ("paris servers", "servers srv-par-*"),
    ("jobs par serveurs", "jobs par serveurs")])
def test_what_is_measured_is_no_group_of_servers(ctx, monkeypatch, q, read):
    """Servers named load-01, batch-01, disk-01: "server load" still asks the load of the servers."""
    from supagent.light import finder, written

    ix = finder.Index()
    ix.servers = {n: (n,) for w in ("srv-par", "batch", "load", "web", "cpu-node", "backup", "disk", "job", "sql", "file", "grid") for n in (f"{w}-01", f"{w}-02")}
    ix.values = {n: [("label", 1, "instance", "node_load1", n)] for n in ix.servers}
    ix.in_name = {w: [1] for w in ("batch", "load", "web", "cpu", "backup", "disk", "job", "sql", "file", "grid")}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    assert written.groups(q) == read
