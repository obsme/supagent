"""0.21.0: a condition written as a pattern, a source for each part of a question, and two sources that share no name."""

from __future__ import annotations

import pytest

HOSTS = ["srv-lon-001.corp.example:9100", "srv-lon-002:9100", "srv-ber-001:9100"]


def _card(key="S1", name="grid-runs", **fields):
    from supagent.light import asking

    fields = fields or {"INSTANCE": HOSTS, "JOB_NAME": ["LOAD_A", "LOAD_B", "PURGE_A"]}
    return asking.Card(key, "index", int(key[1:]), name, 1, fields={f: "word" for f in fields}, values=dict(fields), whole={f: True for f in fields}, docs=10, shown=0)


@pytest.mark.parametrize("given, op, values", [
    ('INSTANCE=~"srv-lon-.*"', "=", ["srv-lon-*"]), ('INSTANCE=~"^(srv-lon-.*|srv-ber-.*)$"', "=", ["srv-lon-*", "srv-ber-*"]), ("INSTANCE LIKE 'srv-lon-%'", "=", ["srv-lon-*"]),
    ("INSTANCE=srv-lon-*", "=", ["srv-lon-*"]), ('INSTANCE!~"srv-lon-.*"', "!=", ["srv-lon-*"]), ("JOB_NAME LIKE 'LOAD%'", "=", ["LOAD_A", "LOAD_B"]), ("JOB_NAME=~load_.*", "=", ["LOAD_A", "LOAD_B"]),
    ("JOB_NAME=PURGE_A", "=", ["PURGE_A"]), ("JOB_NAME not like 'LOAD%'", "!=", ["LOAD_A", "LOAD_B"])])
def test_a_condition_written_as_a_pattern(ctx, given, op, values):
    from supagent.light import asking

    got = asking.checked({"source": "S1", "calculate": "count", "only": [given]}, [_card()])["measure"][2]["only"]
    assert got == [[given.split("=")[0].split("!")[0].split(" ")[0], op, values]]


@pytest.mark.parametrize("given", ["JOB_NAME LIKE 'ZED%'", 'INSTANCE=~"srv-tok-.*"'])
def test_a_pattern_that_nothing_has_is_said(ctx, given):
    from supagent.light import asking

    with pytest.raises(asking.Wrong, match="has no value"):
        asking.checked({"source": "S1", "calculate": "count", "only": [given]}, [_card()])


def test_each_part_has_a_source_that_holds_the_thing(ctx, monkeypatch):
    from supagent.light import agent as A
    from supagent.light import asking, unclear

    files, far, runs = _card("S1", "desk-files", APPLICATION=["SHOP"]), _card("S2", "grid-tasks", APPLICATION=["RISK"]), _card("S1", "desk-runs", APPLICATION=["SHOP"])
    places = {"SHOP": [("field", 1, "APPLICATION", "desk-files", "SHOP")]}
    a = A.LightAgent.__new__(A.LightAgent)
    monkeypatch.setattr(a, "sources", lambda: {1}, raising=False)
    monkeypatch.setattr(unclear, "holds", lambda c, its: "SHOP" in c.values["APPLICATION"])
    monkeypatch.setattr(unclear, "that_have", lambda words, its, sources: ["desk-files"] if words == ["file"] else ["desk-runs"] if words == ["run"] else [])
    monkeypatch.setattr(asking, "cards", lambda *a_, also=(), **k: [runs] if list(also) == ["desk-runs"] else [])
    got = a._with_those_that_hold([files, far], "files and runs of SHOP", ["file", "run"], places, lambda n: True, [["file"], ["run"]])
    assert [(c.key, c.name) for c in got] == [("S1", "desk-files"), ("S2", "grid-tasks"), ("S3", "desk-runs")]
    many = [files, *[_card(f"S{n}", f"grid-{n}", APPLICATION=["RISK"]) for n in range(2, 12)]]
    from supagent.light import several

    many = many[:several.CARDS]
    got = a._with_those_that_hold(many, "files and runs of SHOP", ["file", "run"], places, lambda n: True, [["file"], ["run"]])
    assert len(got) == several.CARDS and got[-1].name == "desk-runs" and [c.key for c in got] == [f"S{n + 1}" for n in range(several.CARDS)]
    assert a._with_those_that_hold([files, far], "files of SHOP", ["file"], places, lambda n: True, [["file"]]) == [files, far]


@pytest.mark.parametrize("known, said", [((["ALPHA", "BETA"], ["GAMMA", "DELTA"]), True), ((["ALPHA", "BETA", "GAMMA", "DELTA"],) * 2, False), ((["ALPHA", "BETA"], []), False), ((["ALPHA", "BETA"], ["GAMMA", "BETA"]), False)])
def test_two_sources_that_share_no_name_say_so(ctx, monkeypatch, known, said):
    """Of the names that each one knows, not of the rows of this period: SHOP failed and had no incident is a 0, and it is true."""
    import datetime as dt
    from types import SimpleNamespace as NS

    from supagent.light import measures, several
    from supagent.light.reading import Line, Reading
    from supagent.light.window import Window

    def of(name, some):
        r = Reading("index", "", "", name)
        r.lines, r.every, r.status, r.called, r.adds = [Line(k, v) for k, v in some.items()], dict(some), "ok", name, True
        return r

    monkeypatch.setattr(measures, "field_of", lambda ident, name, value: (name, value))
    monkeypatch.setattr(several, "known_values", lambda ident, key, how: known[int(ident) - 1])
    monkeypatch.setattr(several.db, "session", NS(query=lambda *a: NS(filter=lambda *b: [])))
    w = Window(dt.datetime(2026, 3, 2), dt.datetime(2026, 3, 3), "yesterday")
    plan = several.Plan(["failures", "incidents"], "APPLICATION")
    plan.held = several.names_held([(1, ["APPLICATION"], {}), (2, ["APPLICATION"], {})], plan)
    text, _table = several.answer([of("failures", {"ALPHA": 9.0, "BETA": 4.0}), of("incidents", {"GAMMA": 3.0, "DELTA": 2.0})], plan, w, "failures and incidents by application", False)
    assert plan.strangers is said and text.startswith("**No name is in both**") is said, text
    assert ("| ALPHA | 9 | \u2013 |" in text) is said and ("| ALPHA | 9 | 0 |" in text) is not said and ("incidents 0" in text) is not said, text


@pytest.mark.parametrize("source, read", [(1, "load on all tokyo servers"), (7, "load on all servers *toky*")])
def test_a_region_of_another_source_is_no_region_of_these_servers(ctx, monkeypatch, source, read):
    from supagent.light import finder, written

    ix = finder.Index()
    ix.servers = {n: (n,) for n in ("srv-toky-1", "srv-toky-2", "srv-lon-1")}
    ix.values = {n: [("label", 1, "instance", "node_load1", n)] for n in ix.servers} | {"tokyo": [("label", source, "site", "trades_total", "TOKYO")]}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    assert written.groups("load on all tokyo servers").replace("servers toky*", "servers *toky*").replace("srv-toky-*", "*toky*") == read


@pytest.mark.parametrize("more, read", [((), "load on servers srv-tok-*"), (("app-01.tokyo.example",), "load on servers *tok*"), (("app-01.tokyo.example", "oratok1"), "load on servers *tok*"),
                                        (("app-01.tokyo.example", "token-1"), "load on tokyo servers")])
def test_the_servers_of_a_town_however_they_are_named(ctx, monkeypatch, more, read):
    from supagent.light import finder, written

    ix = finder.Index()
    ix.servers = {n.split(".")[0]: (n,) for n in ("srv-tok-1", "srv-tok-2", "srv-lon-1", *more)}
    ix.values = {w: [("label", 1, "instance", "node_load1", w)] for ways in ix.servers.values() for w in ways} | {"tokyo": [("field", 2, "SITE", "runs", "TOKYO")]}
    ix.in_text = {"tokyo": [1]}
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    assert written.groups("load on tokyo servers") == read


def _counted(c, by=(), **only):
    return (c.ident, list(by), {"agg": "count", "only": [[k, "=", v] for k, v in only.items()], "part": []})


@pytest.mark.parametrize("q, formulas, left", [
    ("FAILED transfers by application", [], ["failed transfers"]), ("FAILED transfers and jobs by application", [], ["failed transfers", "failed jobs"]),
    ("FAILED transfers by application", [("a / b", "A / B")], ["failed transfers", "failed jobs"]), ("failures by application", [], ["failed transfers", "failed jobs"])])
def test_one_figure_is_asked_and_one_is_read(ctx, monkeypatch, q, formulas, left):
    """A local LLM gives a figure for each source that it sees: "failed jobs", a column that nobody asked for."""
    from supagent.light import finder, several

    ix = finder.Index()
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    from dataclasses import replace

    files = _card("S1", "desk-transfers", APPLICATION=["SHOP", "RISK"], TRANSFER_STATUS=["FAILED", "OK"])
    runs = replace(_card("S2", "grid-jobs", APPLICATION=["SHOP", "RISK"], STATUS_INFO=["FAILED", "OK"]), said="Runs of the grid, and the transfers they wait for")
    plan = several.Plan(["failed transfers", "failed jobs"], "APPLICATION")
    plan.formulas = formulas
    got = several._not_asked([(_counted(files, ["APPLICATION"], TRANSFER_STATUS=["FAILED"]), files), (_counted(runs, ["APPLICATION"], STATUS_INFO=["FAILED"]), runs)], plan, q)
    assert [n for i, n in enumerate(plan.names) if i not in got] == left


def test_the_name_of_a_figure_splits_nothing(ctx):
    from supagent.light.agent import LightAgent
    from supagent.light.resources import RESOURCES, without_titles

    named = [r.fr for r in RESOURCES.values() if " par " in f" {r.fr} "]
    assert named and all(LightAgent._split(f"{x} par serveur", []) == ["serveur"] and LightAgent._split(x, []) == [] for x in named)
    assert without_titles("failed jobs by application") == "failed jobs by application"


def test_a_limit_and_what_is_used_of_it_are_both_read(ctx, monkeypatch):
    """Seen in the replay: "close to the licence limit?" lost the tokens in use, and gave the total."""
    from dataclasses import replace

    from supagent.light import finder, several

    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    ix = finder.Index()
    used, total = (replace(_card(k, n, FEATURE=["GRID"]), kind="metric", metric_type="gauge") for k, n in (("S1", "license_tokens_in_use"), ("S2", "license_tokens_total")))
    plan = several.Plan(["tokens in use", "token limit"], "FEATURE")
    both = [((c.ident, ["FEATURE"], {"agg": "avg", "only": [], "part": []}), c) for c in (used, total)]
    assert several._not_asked(both, plan, "are we close to the license limit?") == set()


def test_a_figure_that_can_be_split_comes_before_one_that_cannot(ctx, monkeypatch):
    """Seen: the failures of a pricing index, "of all", beside the incidents by application; the failed jobs by application were in the form too."""
    from supagent.light import finder, several

    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    ix = finder.Index()
    tickets, pricing, jobs = _card("S1", "desk-incidents", APPLICATION=["SHOP"]), _card("S2", "desk-pricing", STATUS=["ERROR"]), _card("S3", "grid-jobs", APPLICATION=["SHOP"], STATUS_INFO=["FAILED"])
    three = [(_counted(tickets, ["APPLICATION"]), tickets), (_counted(pricing, STATUS=["ERROR"]), pricing), (_counted(jobs, ["APPLICATION"], STATUS_INFO=["FAILED"]), jobs)]
    q = "failures and incidents by application"
    assert several._unsplit(three, ["incidents", "pricing failures", "job failures"], q) == {1}
    assert several._unsplit(three[:2], ["incidents", "pricing failures"], q) == set()            # (nothing else says the failures: it stays, and its total is said)
    plan = several.Plan(["incidents", "pricing failures", "job failures"], "APPLICATION")
    got = several._put_right((three, plan, []), q, [tickets, pricing, jobs], ["application"])
    assert [c.name for _m, c in got[0]] == ["desk-incidents", "grid-jobs"] and got[1].names == ["incidents", "job failures"]
