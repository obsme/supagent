"""The map is followed: "the cpu of SHOP" is read on the servers that SHOP runs on, whatever the words of the link; a condition is said once; the word itself comes before its synonym."""
from __future__ import annotations

import datetime as dt
import re

import pytest
from test_map_0140 import HOSTS, NOW, acting, world  # noqa: F401   pylint: disable=unused-import

pytestmark = pytest.mark.usefixtures("app")


@pytest.mark.parametrize("q, plain", [
    ("memory of the servers where the job NIGHT_LOAD runs", "memory of the servers of NIGHT_LOAD"),
    ("are the servers that run SHOP up?", "are the servers of SHOP up?"),
    ("cpu of the servers where NIGHT_LOAD runs, yesterday", "cpu of the servers of NIGHT_LOAD, yesterday"),
    ("cpu of machines hosting SHOP", "cpu of machines of SHOP"),
    ("cpu of the servers SHOP runs on", "cpu of the servers of SHOP"),
    ("servers used by SHOP with a high cpu", "servers of SHOP with a high cpu"),
    ("disk of the hosts on which the application SHOP is deployed", "disk of the hosts of SHOP"),
    ("which servers running SHOP are down?", "which servers of SHOP are down?"),
    ("la m\u00e9moire des serveurs o\u00f9 tourne SHOP hier", "la m\u00e9moire des serveurs de SHOP hier"),
    ("cpu des serveurs qui h\u00e9bergent SHOP", "cpu des serveurs de SHOP"),
    ("which servers run SHOP?", "which servers run SHOP?"),                                                             # about the link itself
    ("cpu of the servers where errors appear", "cpu of the servers where errors appear"),                               # nothing known is named
    ("cpu of the servers of SHOP", "cpu of the servers of SHOP")])
def test_the_words_of_the_link(q, plain):
    from supagent.light import linked

    assert linked.plain(q, {"shop", "night_load"}, lambda rest: len(re.findall(r'\w+', rest)) > 1) == plain


@pytest.fixture()
def linked_world(world, monkeypatch):  # noqa: F811
    """ALPHA ran on three servers by the jobs, and on a fourth one by nothing that is read."""
    from supagent.light import entities as E

    asked = []

    def pair(via, own, other, value, moment, spans=(1, 30)):
        asked.append((via.parent, own, other, value, spans))
        return [(HOSTS[1], 5.0), (HOSTS[2], 3.0), (HOSTS[3], 1.0)], False, "documents", f"index {via.parent}, last 30 days"

    E._PAIRS.clear()
    monkeypatch.setattr(E, "_read_pair", pair)
    return asked


def test_the_servers_of_an_application(linked_world):
    from supagent.light import entities as E

    with acting("admin"):
        some, where = E.servers_of("ALPHA", "admin", NOW)
    assert some == HOSTS[1:4] and "jobs" in where and all(x[4] == (30,) for x in linked_world)      # the whole month: one day may know a part of them


def test_a_server_has_no_servers(linked_world):
    from supagent.light import entities as E

    with acting("admin"):
        assert E.servers_of(HOSTS[1], "admin", NOW) == ([], "") and E.servers_of("NOBODY", "admin", NOW) == ([], "") and not linked_world


def test_a_list_that_is_cut_is_no_list(linked_world, monkeypatch):
    from supagent.light import entities as E

    monkeypatch.setattr(E, "_read_pair", lambda *a: ([(HOSTS[1], 1.0)], True, "documents", "index jobs, last 30 days"))
    with acting("admin"):
        assert E.servers_of("ALPHA", "admin", NOW) == ([], "")


def test_who_may_not_read_the_source_learns_no_server(linked_world, monkeypatch):
    from supagent.light import entities as E

    with acting("admin"):
        assert E.Viewer("admin").sources
        monkeypatch.setattr("supagent.security.can_use_database", lambda *_a, **_k: False)
        assert E.servers_of("ALPHA", "admin", NOW) == ([], "") and not linked_world


def test_never_an_error(ctx, monkeypatch):
    from supagent.light import entities as E
    from supagent.light import measures

    def broken(*_a, **_k):
        raise RuntimeError("no")

    monkeypatch.setattr(E, "servers_of", broken)
    assert measures.servers_of("SHOP", dt.datetime(2026, 9, 24), "admin") == ([], "")


@pytest.mark.parametrize("where, only, left", [
    ({"SERVER": "SRV-3.CORP.EXAMPLE"}, [["SERVER", "=", ["srv-3"]]], []), ({"SERVER": "srv-3"}, [["SERVER", "=", ["srv-4"]]], [["SERVER", "=", ["srv-4"]]]),
    ({"APP": "SHOP"}, [["APP", "=", ["shop"]], ["STATUS", "=", ["FAILED"]]], [["STATUS", "=", ["FAILED"]]]), ({"APP": "SHOP"}, [["APP", "!=", ["SHOP"]]], [["APP", "!=", ["SHOP"]]]),
    ({"SERVER": "srv-3"}, [["SERVER", "=", ["srv-3", "srv-4"]]], [["SERVER", "=", ["srv-3", "srv-4"]]])])
def test_a_condition_is_said_once(where, only, left):
    from supagent.light import measures

    assert measures._once(where, only) == left


def test_many_values_are_counted():
    from supagent.light import measures

    assert measures.told_of([["node", "=", ["a", "b"]]]) == "node = a or b" and measures.told_of([["node", "=", list("abcdefgh")]]) == "node = a, b, c and 5 more"


def test_the_busiest_server_is_its_cpu_and_its_memory():
    from supagent.light import resources
    from supagent.light.finder import stem

    assert resources.about([stem("busiest"), "server"], True, ["server"]) == (["cpu", "memory"], False)
    assert resources.about([stem("busiest"), "queue"], True, ["queue"]) is None
    assert resources.about([stem("up"), "server"], True, ["server"]) == (["down"], False) and resources.about([stem("up")], True, ["queue"]) is None      # "are the servers of SHOP up?"
