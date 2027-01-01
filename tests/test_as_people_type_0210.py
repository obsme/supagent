"""Short, sloppy questions as people type them: the names in them, a correction, the values a field can have, a disk by its path, the word itself before its synonym."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.usefixtures("app")


@pytest.mark.parametrize("q, french", [
    ("mem % on SRV-PAR-003.CORP.EXAMPLE?", False), ("load avg now on srv-par-001.corp.example", False), ("disk of SRV-LES-DB", False), ("cpu sur srv-3", True), ("comment va le cpu de srv-par-003 ?", True),
    ("les erreurs de srv-lon-001 hier", True), ("errors of app.sur.example yesterday", False)])
def test_the_pieces_of_a_name_are_no_words(q, french):
    from supagent.light import say

    assert say.is_french(q) is french


def test_a_name_alone_keeps_the_language():
    from supagent.light import say

    assert say.is_french("srv-par-003 ?", True) is True and say.is_french("srv-par-003 ?") is False


@pytest.mark.parametrize("q, before, whole", [
    ("i mean the compute grid tasks, not the job runs", "tasks on srv-3?", "compute grid tasks on srv-3?"),
    ("I meant the file transfers, not the queue", "size for EASTSIDE", "size for EASTSIDE in the file transfers"),
    ("je veux dire les runs de calcul, pas les transferts", "echecs sur SHOP ?", "echecs sur SHOP dans les runs de calcul ?"),
    ("no, i mean grid tasks", "average tasks per pool; tasks on srv-3", "grid tasks on srv-3"),
    ("the message queue, not the grid one", "how big is the queue?", "how big is the message queue?"),
    ("I mean how many jobs failed", "failures", "how many jobs failed"), ("i mean srv-4", "cpu of srv-3", "srv-4"),
    ("the jobs that did not finish", "jobs today", ""), ("I mean the ones that failed", "jobs today", ""), ("jobs, not finished", "jobs today", "")])
def test_a_correction_is_the_question_before_as_it_was_meant(q, before, whole):
    from supagent.light import say, talk

    assert talk.corrected(q, before, say.is_french(q), lambda said: said == "srv-4") == whole


def test_a_correction_chooses_what_was_offered():
    from supagent.light import talk

    two = ["how big is the queue in grid_queue_tasks?", "how big is the queue in mq_queue_depth?"]
    assert talk.picked("I mean the grid, not the mq", two) == two[0]


@pytest.mark.parametrize("q, key, path", [
    ("disk / on srv-3:9100", "disk", "/"), ("disk /data on srv-3", "disk", "/data"), ("is /var/lib full on srv-3?", "disk", "/var/lib"), ("cpu/memory of srv-3", "disk", None), ("disk / memory of srv-3", "disk", None),
    ("disk of http://srv-3/data", "disk", None), ("cpu of srv-3 /data", "cpu", None)])
def test_a_disk_by_its_path(q, key, path):
    from supagent.light import resources

    assert resources.path_said(q, key, 0) == (None if path is None else ["mountpoint", "=", [path]])


def test_a_drive_of_windows():
    from supagent.light import resources

    way = next(n for n, w in enumerate(resources.RESOURCES["disk"].ways) if w.each == "volume")
    assert resources.path_said("space on d: of wsrv-1", "disk", way) == ["volume", "=", ["D:"]] and resources.path_said("space on wsrv-1", "disk", way) is None


@pytest.mark.parametrize("q", ["what statuses can a run have?", "job status values?", "what values does STATUS_INFO have?", "possible values of STATUS", "quelles valeurs peut prendre STATUS_INFO ?",
                               "quels sont les statuts possibles d'un job ?", "which error categories can the transfers have?"])
def test_the_values_of_a_field_are_asked(q):
    from supagent.light import form

    assert form.asks_said(q) == "what_exists"


@pytest.mark.parametrize("q", ["what is the value of the queue?", "what does the job SHOP do", "average value per day", "which job ran longest?", "what is the status of SHOP?", "how many statuses failed"])
def test_no_values_are_asked(q):
    from supagent.light import form

    assert form.asks_said(q) != "what_exists"


def test_the_load_over_one_minute_when_it_is_the_only_one():
    from supagent.light import resources

    ways = resources.RESOURCES["load"].ways
    one = next(n for n, w in enumerate(ways) if "node_load1{" in w.expr)
    assert resources.measure(1, "load", one, [], False, False)[2]["title"] == "Load (1 minute)" and resources.measure(1, "load", one, [], False, True)[2]["title"] == "Charge (1 minute)"
    assert resources.measure(1, "load", 0, [], False, False)[2]["title"] == "Load (5 minutes)"


def test_the_word_itself_before_its_synonym():
    from supagent.light import unclear

    tickets, incidents, other = NS(name="shop-tickets"), NS(name="ops-incidents"), NS(name="old-incidents")
    said = {"incident"}
    assert unclear.named_so(said, [tickets, incidents]) is incidents
    assert unclear.named_so(said, [incidents, tickets]) is None and unclear.named_so(said, [tickets, incidents, other]) is None and unclear.named_so(set(), []) is None


def test_the_box_that_runs_a_job():
    from supagent.light import linked

    assert linked.plain("memory on the box running SHOP_LOAD?", {"shop_load"}, lambda rest: True) == "memory on the server of SHOP_LOAD?"


def test_the_size_is_said_by_the_field(ctx, monkeypatch):
    from supagent.light import asking, finder, proof

    monkeypatch.setattr(finder, "index", lambda *a, **k: finder.Index())
    card = asking.Card("S1", "index", 1, "transfers", 1, fields={"SIZE_BYTES": "number"}, idents={"SIZE_BYTES": 7})
    assert proof.nearest("transfer size", (7, [], {"agg": "sum", "only": []}), card, []) == ("", "")


def test_the_values_that_were_learned_are_said(ctx, monkeypatch):
    from supagent.light import asking, finder, ops

    cards = {"batch-runs": asking.Card("S1", "index", 1, "batch-runs", 1, fields={"STATUS_INFO": "word", "REGION": "word"}, values={"STATUS_INFO": ["OK", "FAILED"], "REGION": ["NORTH"]}, many={"STATUS_INFO": 2, "REGION": 40}),
             "node_up": asking.Card("S2", "metric", 2, "node_up", 1, fields={"job": "word"}, values={"job": ["node"]}), "orders": asking.Card("S3", "index", 3, "orders", 1, fields={"STATUS": "word"}, values={"STATUS": ["PAID"]})}
    ix = finder.Index()
    monkeypatch.setattr(ix, "rank", lambda *a, **k: [(1, c.kind, n, 1.0) for n, c in cards.items()])
    monkeypatch.setattr(ix, "named", lambda *a, **k: [])
    monkeypatch.setattr(finder, "index", lambda *a, **k: ix)
    monkeypatch.setattr(ops, "_object", lambda source, what, name: NS(name=name))
    monkeypatch.setattr(asking, "_card", lambda key, o, *a, **k: cards[o.name])
    assert ops.values_of("what statuses can a run have?", [finder.stem("status"), "run"], {1}, False) == "**STATUS_INFO** (`batch-runs`): OK, FAILED."
    assert ops.values_of("quelles valeurs peut prendre REGION ?", [finder.stem("region")], {1}, True) == "**REGION** (`batch-runs`) : NORTH et 39 de plus."
    assert ops.values_of("possible values of the colour", ["colour"], {1}, False) is None and ops.values_of("failed runs", ["run"], {1}, False) is None
