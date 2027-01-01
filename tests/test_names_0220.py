"""(0.22.0) Names as people type them: of several words, with a slip of the fingers, and those that nobody here has."""
from __future__ import annotations

import pytest

from supagent.light import finder, meant, spelled


@pytest.fixture()
def named(monkeypatch, ctx):
    ix = finder.Index()
    ix.add("index", 1, 1, "parcel-runs", "", ["parcel", "run"], [])
    ix.add("board", 2, 0, "Market data feed", "", ["market", "data", "feed"], [])
    for value, name in (("night batch", "QUEUE"), ("BACK_OFFICE", "TEAM"), ("market data", "TEAM"), ("ORCHID", "APPLICATION"), ("TULIPS", "APPLICATION"), ("srv-1", "HOST")):
        ix.values.setdefault(value.lower(), []).append(("field", 1, name, "parcel-runs", value))
    ix.phrases = {"night batch": "night batch", "back office": "back_office", "market data": "market data"}
    ix.things = {6: {"orchid", "tulips"}}
    ix.done()
    monkeypatch.setattr(finder, "index", lambda: ix)
    return ix


def test_a_name_of_two_words_is_found(named):
    """Seen: "night batch vs day batch": only one word was looked up, and "batch" was read as something else."""
    got = named.places("night batch vs others, failed runs of back office")
    assert {w: p[0][4] for w, p in got.items()} == {"night batch": "night batch", "back office": "BACK_OFFICE"}
    assert named.places("night, batch") == {} and named.places("the market data feed") == {}      # (two things; the name of a dashboard)
    assert named.places("night batch", {2}) == {}               # (a database that this person may not read)


def test_a_slip_in_a_name_is_read_and_said(named):
    """Seen: "failed jobs of orien": the failures of every application, and nothing said that nobody has this name."""
    assert spelled.read("failed runs of orchd today") == ("failed runs of ORCHID today", {"orchd": "ORCHID"})
    assert spelled.read("erreurs de tulps hier")[1] == {"tulps": "TULIPS"}
    assert spelled.read("errors of ORCIHD")[1] == {"ORCIHD": "ORCHID"}
    assert spelled.read("orchd runs")[1] == {"orchd": "ORCHID"}
    assert spelled.read("we orchd them")[1] == {}              # (no place for a name)
    assert spelled.read("failed runs of orchid")[1] == {}


def test_two_names_as_near_are_no_answer(named):
    named.things[6].add("orchil")
    assert named.misspelt("orchi") is None and named.misspelt("tulps") == "tulips" and named.misspelt("tulip") is None and named.misspelt("abc") is None


def test_a_name_that_nobody_has_is_said(named):
    assert meant.strangers("failed runs of zephyr today") == ["zephyr"]
    assert meant.strangers("failed runs of the application Zephyr, by queue") == ["Zephyr"]
    assert meant.strangers("failed runs of orchid", ["orchid"]) == [] and meant.strangers("runs of parcels") == []
    assert meant.strangers("number of failures of last week") == [] and meant.strangers("runs of the moment") == []


def test_used_by_the_runs_is_of_the_runs(named):
    """Seen: "max memory used by the jobs": read as a line for each job, and answered with the memory of the servers."""
    for name in ("MEMORY_USED_BYTES", "QUEUE"):
        named.add("field", 9, 1, name, "parcel-runs", finder.name_tokens(name), [])
    named.done()
    assert spelled.in_plain_words("max memory used by the runs yesterday", False) == "max memory used of the runs yesterday"
    assert spelled.in_plain_words("max memory used by all the runs", False) == "max memory used of the runs"
    for q in ("memory used by run", "memory used by the servers", "disk used by the runs", "failed runs by the queues"):
        assert spelled.in_plain_words(q, False) == q


def test_an_everyday_word_is_no_slip_of_a_name(named):
    """Seen: "\u00e7a a pris combien de temps": read as the application PRISK."""
    named.things[5] = {"prisk"}
    named.things[4] = {"core"}
    for q in ("\u00e7a a pris combien de temps ?", "erreurs de prise hier", "failed runs of price", "one more run", "failed runs of store", "the number of more runs", "les runs de cure", "prise runs", "we had prsik"):
        assert spelled.read(q)[1] == {}, q
    assert spelled.read("failed runs of prsik")[1] == {"prsik": "prisk"} and spelled.read("failed runs of tulips and prsik")[1] == {"prsik": "prisk"}
    assert spelled.read("prissk runs")[1] == {"prissk": "prisk"}


def test_a_piece_of_a_server_is_no_name(named):
    """Seen: "failed runs on srv-par-002": "not limited to srv-", "par" being "by" in French."""
    for q in ("failed runs on srv-par-002 yesterday", "incidents on srv-par-003.corp.example", "runs of parcel-runs-2 today"):
        assert meant.strangers(q) == [], q
