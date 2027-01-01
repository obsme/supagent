"""0.21.0: a server name written as a regular expression, any one: a class, a choice, a count of digits, several with a bar. It is read as the servers it matches, or it is said that none is written so."""
from __future__ import annotations

import time

import pytest

pytestmark = pytest.mark.usefixtures("app")
NAMES = {**{f"srv-{c}-{n:03d}": (f"srv-{c}-{n:03d}", f"srv-{c}-{n:03d}.corp.example") for c in ("lon", "par") for n in range(1, 7)}, "srv-lon-010": ("srv-lon-010",), "srv-ber-001": ("srv-ber-001",), "db_ora_01": ("db_ora_01",),
         "app-1": ("app-1.paris.example", "app-1.london.example")}


@pytest.fixture()
def index(ctx, monkeypatch):
    from supagent.light import finder

    ix = finder.Index()
    ix.servers = dict(NAMES)
    ix.values = {w: [("label", 2 if "ber" in w else 1, "instance", "node_load1", w)] for ways in NAMES.values() for w in ways}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    return ix


@pytest.mark.parametrize("q, read", [
    ("cpu of srv-lon-00[1-3]", "cpu of srv-lon-001, srv-lon-002, srv-lon-003"), ("cpu of srv-lon-00[1-3]?", "cpu of srv-lon-001, srv-lon-002, srv-lon-003?"), ("cpu of srv-lon-00[13] today", "cpu of srv-lon-001, srv-lon-003 today"),
    ("cpu of srv-(lon|par)-.*", "cpu of srv-lon-*, srv-par-*"), ("cpu of srv-(?:lon|par)-00[1-2]", "cpu of srv-lon-001, srv-lon-002, srv-par-001, srv-par-002"), ("cpu of SRV-(LON|PAR)-00[1-2]", "cpu of SRV-LON-001, SRV-LON-002, SRV-PAR-001, SRV-PAR-002"),
    (r"cpu of ^srv-lon-\d{3}$", "cpu of srv-lon-*"), (r"cpu of srv-lon-\d\d\d\.corp\.example", "cpu of srv-lon-*.corp.example"), ("cpu of srv-lon-.*, any down?", "cpu of srv-lon-*, any down?"), ("load on srv-lon-.*.", "load on srv-lon-*."),
    ("cpu of srv-lon-001|srv-par-002", "cpu of srv-lon-001, srv-par-002"), ("cpu of srv-lon-.*|srv-ber-.*", "cpu of srv-lon-*, srv-ber-*"), ('INSTANCE=~"srv-lon-00[12]"', 'INSTANCE=~"srv-lon-001|srv-lon-002"'),
    ('INSTANCE=~"^(srv-lon-.*|srv-par-.*)$"', 'INSTANCE=~"^(srv-lon-*|srv-par-*)$"'), ("cpu of srv-lon-00*", "cpu of srv-lon-00*"), ("cpu of srv-lon-0[0-9]+", "cpu of srv-lon-0*"), (r"cpu of app-\d.paris.example", "cpu of app-*.paris.example")])
def test_a_regular_expression_is_the_servers_it_matches(index, q, read):
    from supagent.light import written

    assert written.groups(q) == read and written.unread(written.groups(q))[0] == ""


def test_what_stars_cannot_say_is_a_list_of_names(index):
    """srv-lon-0[0-9]0 is srv-lon-010 alone; two digits exactly is not the server with three."""
    from supagent.light import written

    index.servers["srv-lon-0011"] = ("srv-lon-0011",)
    index.values["srv-lon-0011"] = [("label", 1, "instance", "node_load1", "srv-lon-0011")]
    assert written.groups(r"cpu of srv-lon-00\d$") == "cpu of " + ", ".join(f"srv-lon-00{n}" for n in range(1, 7))


def test_no_name_of_a_source_that_is_closed(index):
    """The names that a pattern stands for are those of the sources that this person may query; the others stay a pattern."""
    from supagent.light import written

    index.servers["srv-ber-0011"] = ("srv-ber-0011",)
    index.values["srv-ber-0011"] = [("label", 2, "instance", "node_load1", "srv-ber-0011")]
    read = written.groups(r"cpu of srv-(ber|lon)-00\d", {1})
    assert "srv-lon-001" in read and "ber-001" not in read
    assert "001" not in written.groups(r"cpu of srv-ber-00\d", {1}) and "srv-ber-001" in written.groups(r"cpu of srv-ber-00\d", {2})


@pytest.mark.parametrize("q", ["cpu|memory of srv-lon-001", "rate(node_cpu_seconds_total[5m])", "is it (failed|done)?", "jobs(failed)", r"files in C:\data\new", "items[0]", "what is 2*3?", "a.*b", "cpu of srv-lon-*", "CORP\\dan logged in?", "load (1|5|15)"])
def test_other_signs_are_left_as_they_are(index, q):
    from supagent.light import written

    assert written.groups(q) == q and written.unread(q)[0] == ""


@pytest.mark.parametrize("q, what", [("cpu of srv-tok-00[1-3]", "srv-tok-00[1-3]"), ("cpu of srv-(tok|osa)-.* yesterday", "srv-(tok|osa)-.*"), (r"cpu of web-\d+?", r"web-\d+"), ("cpu of srv-lon-.*", "")])
def test_a_pattern_that_no_server_has(index, q, what):
    from supagent.light import written

    assert written.unread(written.groups(q))[:2] == (what, 0)


def test_a_star_after_a_digit_is_no_name_of_one_server(index):
    """Seen in the last check: srv-lon-00* was "I do not know srv-lon-00", srv-lon-* was right."""
    from supagent.light import agent

    assert agent.LightAgent._precise("cpu of srv-lon-00*") == [] and agent.LightAgent._precise("cpu of srv-lon-00* and srv-osa-001") == ["srv-osa-001"]
    assert agent.LightAgent._precise("cpu of srv-tok-00*") == ["srv-tok-00"]


def test_a_hard_expression_takes_no_time(index):
    from supagent.light import written

    index.servers.update({f"a{'a' * 40}-{n}": (f"a{'a' * 40}-{n}",) for n in range(3000)})
    at = time.monotonic()
    for q in ("cpu of a" + ".*a" * 30 + "b", "cpu of " + "*" * 400 + "x", "cpu of a" + "[a-z]+" * 30 + "1", "cpu of " + "(a|b)" * 200, "x" * 5000 + "[1-3]", "a|" * 2000 + "b"):
        written.unread(written.groups(q))
    assert time.monotonic() - at < 3


def test_other_names_of_the_data_are_no_server_that_is_missing(index):
    """Seen by the reviewer: POOL_0[0-2] and JOB_NAME=~"LOAD_(A|B)" were "No server has a name written so"."""
    from supagent.light import written

    index.values.update({v.lower(): [("field", 2, f, "runs", v)] for f, some in {"POOL": ("POOL_00", "POOL_01", "POOL_05"), "JOB_NAME": ("LOAD_A", "LOAD_B")}.items() for v in some})
    assert written.groups("queue of POOL_0[0-2]") == "queue of POOL_00, POOL_01" and written.groups('runs where JOB_NAME=~"LOAD_(A|B)"') == 'runs where JOB_NAME=~"LOAD_A|LOAD_B"'
    assert written.groups("runs of load_a|load_b") == "runs of LOAD_A, LOAD_B" and written.groups("runs of load_a|other") == "runs of load_a|other"
    assert written.unread('runs where JOB_NAME=~"ZED_(A|B)"') == ("", 0, "") and written.unread('cpu where instance=~"zed-(a|b)"')[:2] == ("zed-(a|b)", 0)
    assert written.groups("queue of POOL_0[0-2]", {1}) == "queue of POOL_0[0-2]"      # (of a source that this person may not query)


def test_too_many_names_are_counted_and_never_none(index):
    from supagent.light import written

    index.servers.update({f"srv-ams-{n:03d}": (f"srv-ams-{n:03d}",) for n in range(150)} | {"srv-ams-db-01": ("srv-ams-db-01",)})
    index.values.update({n: [("label", 1, "instance", "node_load1", n)] for n in index.servers if "ams" in n})
    q = r"cpu of srv-ams-\d{3}"
    assert written.groups(q) == q and written.unread(q) == (r"srv-ams-\d{3}", 150, "srv-ams-*")
    assert written.groups("cpu of srv-ams-0[0-4][1-9]").count(",") == 44      # 45 names, all of them


def test_a_choice_that_holds_other_signs_is_said(index):
    from supagent.light import written

    assert written.unread(written.groups("cpu of srv-(lon-.*|par-00[1-3]) now")) == ("srv-(lon-.*|par-00[1-3])", -1, "")


def test_a_long_list_is_read_whole(ctx):
    """Seen by the reviewer: "are srv-0[0-4][1-9] up?" read six of 36 servers, and said that none is down."""
    from supagent.light import agent as A

    a = A.LightAgent.__new__(A.LightAgent)
    places = {f"srv-{n}": [("label", 1, "instance", "up", f"srv-{n}")] for n in range(45)}
    assert len(a._several(places)["instance"]) == 45 and len(a._each_named(places, [])["instance"]) == 45


def test_an_expression_is_never_looked_up_as_a_word(index, monkeypatch):
    """Seen one time in eight: the LLM was asked what `srv-` means and said "servers", and the figures of something else were given for "cpu of srv-(lon|par)-..."."""
    from supagent.light import agent as A
    from supagent.light import meant, written

    asked = []
    monkeypatch.setattr(meant, "unknown", lambda *a, **k: asked.append(a) or "")
    monkeypatch.setattr(written, "in_short", lambda *a, **k: asked.append(a) or [])
    agent = A.LightAgent.__new__(A.LightAgent)
    agent.sources = lambda: {1}
    for q in (r"cpu of srv-tok-\d{3}", "cpu of srv-(lon-.*|par-00[1-3]) now"):
        assert agent._in_our_words(q) == (q, None) and not asked
    agent._in_our_words("cpu of the servers")
    assert asked
