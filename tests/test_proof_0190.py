"""(0.19.0) A figure says what its name says: the LLM's title proves nothing, in the answer and in what is kept for everybody."""
from __future__ import annotations

import pytest

from supagent.light import asking, proof

CARD = asking.Card("S1", "index", 1, "shop-orders", 1, fields={"STATUS": "word", "LATE": "word", "POOL": "word", "NOTIONAL": "number", "LATENCY_MS": "number", "MAX_ORDERS_COUNT": "number", "DELIVERY_DAYS": "number"},
                   idents={"STATUS": 2, "LATE": 3, "NOTIONAL": 4, "LATENCY_MS": 5, "MAX_ORDERS_COUNT": 6, "DELIVERY_DAYS": 7, "POOL": 8},
                   values={"STATUS": ["PAID", "CANCELLED", "ERROR", "TIMEOUT"], "LATE": ["Y", "N"], "POOL": ["P1", "P2"]}, said="Orders of the shop, one record for each, with their latency and their errors")


def made(agg="count", only=(), ident=1):
    return ident, [], {"agg": agg, "only": [list(c) for c in only], "part": []}


@pytest.mark.parametrize("name, q, measure, becomes", [
    # the three that were kept wrong for everybody
    ("order errors", "average latency and number of order errors", made("avg", ident=5), (1, "count", [["STATUS", "=", ["ERROR"]]])),
    ("cancelled orders", "orders and cancelled orders by country", made(only=[["STATUS", "!=", ["CANCELLED"]]]), (1, "count", [["STATUS", "=", ["CANCELLED"]]])),
    ("orders", "orders and cancelled orders by country", made(only=[["STATUS", "!=", ["CANCELLED"]]]), (1, "count", [])),
    # what is right stays
    ("cancelled orders", "cancelled orders", made(only=[["STATUS", "=", ["CANCELLED"]]]), (1, "count", [["STATUS", "=", ["CANCELLED"]]])),
    ("orders not cancelled", "orders not cancelled", made(only=[["STATUS", "!=", ["CANCELLED"]]]), (1, "count", [["STATUS", "!=", ["CANCELLED"]]])),
    ("average latency of the orders in error", "average latency of the orders in error", made("avg", [["STATUS", "=", ["ERROR"]]], 5), (5, "avg", [["STATUS", "=", ["ERROR"]]])),
    ("order latency", "order latency", made("avg", ident=5), (5, "avg", [])),
    ("late orders", "late orders by pool", made(), (1, "count", [["LATE", "=", ["Y"]]])),
    # a number of records, said after its limit, limits no field
    ("cancelled orders", "pools above 100 cancelled orders", made(only=[["STATUS", "=", ["CANCELLED"]], ["MAX_ORDERS_COUNT", ">", ["100"]]]), (1, "count", [["STATUS", "=", ["CANCELLED"]]])),
    ("orders", "orders with a notional above 100", made(only=[["NOTIONAL", ">", ["100"]]]), (1, "count", [["NOTIONAL", ">", ["100"]]])),
    # a word that only the title has
    ("failed orders in error", "orders and latency", made(), (1, "count", []))])
def test_a_figure_is_put_right_by_its_own_words(ctx, monkeypatch, name, q, measure, becomes):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    ident, _by, how = proof.settled(name, measure, CARD, q, [])
    assert (ident, how["agg"], how["only"]) == becomes


def test_a_rule_of_the_team_is_never_taken_out(ctx, monkeypatch):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    rule = ["- Orders: an order is counted when STATUS <> 'CANCELLED'"]
    assert proof.settled("orders", made(only=[["STATUS", "!=", ["CANCELLED"]]]), CARD, "orders", rule)[2]["only"] == [["STATUS", "!=", ["CANCELLED"]]]
    assert proof.proved(["order"], made(only=[["STATUS", "!=", ["CANCELLED"]]]), CARD, "orders", rule) and not proof.proved(["order"], made(only=[["STATUS", "!=", ["CANCELLED"]]]), CARD, "orders", [])


@pytest.mark.parametrize("words, part, measure, kept", [
    (["order"], "orders", made(), True), (["order", "cancel"], "cancelled orders", made(only=[["STATUS", "=", ["CANCELLED"]]]), True), (["order", "latency"], "order latency", made("avg", ident=5), True),
    (["order", "error"], "order errors", made("avg", ident=5), False), (["order", "cancel"], "cancelled orders", made(only=[["STATUS", "!=", ["CANCELLED"]]]), False), (["notional"], "notional", made(), False),
    (["order", "error"], "order errors", made(), False), (["cancel"], "cancelled", made(only=[["STATUS", "=", ["CANCELLED"]]]), False), (["order", "resolution"], "resolution of the orders", made("avg", ident=5), False)])
def test_only_what_is_proved_is_kept_for_everybody(ctx, monkeypatch, words, part, measure, kept):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    assert proof.proved(words, measure, CARD, part, []) == kept


def test_a_number_that_was_counted_is_asked_again(ctx, monkeypatch):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    assert "NOTIONAL" in proof.doubt("notional", made(), CARD, "notional by pool") and proof.doubt("orders", made(), CARD, "orders by pool") == ""
    assert proof.doubt("late deliveries", made(), CARD, "how many late deliveries") == "" and proof.doubt("notional", made("sum", ident=4), CARD, "notional by pool") == ""


@pytest.mark.parametrize("name, only, noun", [("ABC jobs fail", [["S", "=", ["FAILED"]]], "failed ABC jobs"), ("failed jobs", [["S", "=", ["FAILED"]]], "failed jobs"), ("orders", [], "orders"), ("jobs fail", [], "jobs fail")])
def test_a_figure_has_the_name_of_a_thing(ctx, name, only, noun):
    from supagent.light import several

    assert several.as_noun(name, {"only": only}) == noun and several.as_noun(name, {"only": only}, True) == name


def test_a_limit_is_no_repetition_and_a_plural_name_is_which_ones(ctx, monkeypatch):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    assert asking.which_names("pools with more than 90 cancelled orders").startswith("which pools with") and asking.split_in("list the pools having more than 90 cancelled orders", CARD) == "POOL"
    assert asking.which_names("orders with more than 3 items") == "orders with more than 3 items"


@pytest.mark.parametrize("word, field", [("status", "STATUS_INFO"), ("statut", "STATUS_INFO"), ("region", "SALES_REGION"), ("job", None), ("error", None), ("user", None)])
def test_one_field_alone_holds_the_word(ctx, word, field):
    card = asking.Card("S1", "index", 1, "runs", 1, fields={f: "word" for f in ("STATUS_INFO", "SALES_REGION", "JOB_EXEC_TYPE", "ERROR_CATEGORY", "ERROR_TEXT")}, idents={})
    assert asking.held(word, card) == field


def test_the_nearest_field_is_never_passed_off_as_the_one_asked(ctx, monkeypatch):
    from supagent.light import finder

    monkeypatch.setattr(finder.index(), "subjects", {"order"}, raising=False)
    days = made("avg", ident=7)
    assert proof.nearest("average resolution time", days, CARD, []) == ("resolution", "DELIVERY_DAYS") and proof.nearest("average delivery time", days, CARD, []) == ("", "") == proof.nearest("orders", made(), CARD, [])
    assert proof.nearest("average resolution time", days, CARD, ["- Resolution: the days until the delivery"]) == ("", "")
    assert proof.plain(days, CARD, False) == "average delivery days" and proof.plain(days, CARD, True) == "moyenne de delivery days" and proof.plain(made(), CARD, False) == "records"


@pytest.mark.parametrize("rule, op, yes", [
    ("CANCELLED orders are never sales.", "!=", True), ("Orders have a STATUS (PAID, CANCELLED). The test channel is never counted.", "!=", False), ("Revenue: STATUS PAID", "=", True), ("Exclude them (STATUS <> 'CANCELLED')", "!=", True)])
def test_what_a_rule_says(rule, op, yes):
    assert proof.taught(["STATUS", op, ["PAID" if op == "=" else "CANCELLED"]], [rule]) == yes


BATCH = asking.Card("S2", "index", 9, "night-batch", 1, fields={"STATUS": "word", "JOB": "word", "RUN_LATE_MIN": "number", "PRIORITY": "word", "CHANNEL": "word"},
                    idents={"STATUS": 10, "JOB": 11, "RUN_LATE_MIN": 12, "PRIORITY": 13, "CHANNEL": 14},
                    values={"STATUS": ["FAILED", "SUCCESS"], "JOB": ["CLOSE", "OPEN"], "PRIORITY": ["P1", "P2"], "CHANNEL": ["WEB", "TEST"]}, said="The runs of the night, failed or late.", whole={"STATUS": True})


@pytest.mark.parametrize("text, only, said", [
    # seen: "late batches", 770 in 23 days: all of them; and the 3 that failed under the name of late ones
    ("late batches", [], ["late"]), ("late batches", [["STATUS", "=", ["FAILED"]]], ["late"]), ("batches en retard", [["STATUS", "=", ["FAILED"]]], ["retard"]), ("failed batches", [], ["failed"]),
    ("late batches", [["JOB", "=", ["CLOSE"]], ["CHANNEL", "!=", ["TEST"]]], ["late"]),
    # what counts it, or may: the LLM's reading stands
    ("failed batches", [["STATUS", "=", ["FAILED"]]], []), ("batches in error", [["STATUS", "=", ["FAILED"]]], []), ("late batches", [["RUN_LATE_MIN", ">", ["10"]]], []), ("critical batches", [["PRIORITY", "=", ["P1"]]], []),
    ("failed batches", [["STATUS", "!=", ["SUCCESS"]]], []), ("batches that did not fail", [["STATUS", "=", ["SUCCESS"]]], []), ("batches", [], []), ("failed batches late last night", [["STATUS", "=", ["FAILED"]]], [])])
def test_a_delay_is_no_failure_and_all_the_records_are_neither(ctx, text, only, said):
    assert proof.not_applied(text, made(only=only, ident=9), BATCH, []) == said


def test_the_team_may_say_that_a_delay_is_this_status(ctx):
    rule = ["- A late batch is one with STATUS = 'FAILED': it is run again in the morning."]
    assert proof.not_applied("late batches", made(only=[["STATUS", "=", ["FAILED"]]], ident=9), BATCH, rule) == [] and proof.not_applied("late batches", made(ident=9), BATCH, rule) == ["late"]


def test_the_llm_is_told_which_source_says_it(ctx):
    said = proof.doubt("late batches", made(only=[["STATUS", "=", ["FAILED"]]], ident=9), BATCH, "which batches were late?", [BATCH, CARD])
    assert "STATUS" in said and "S1 says it with LATE = Y" in said
    assert "name the figure by what it counts" in proof.doubt("late batches", made(ident=9), BATCH, "which batches were late?", [BATCH])
    assert proof.doubt("late orders", made(), CARD, "late orders") == ""                 # (the code puts LATE = Y in by itself)


def test_a_word_of_the_split_is_no_failure(ctx):
    measure = (9, ["ERROR_CATEGORY"], {"agg": "count", "only": [], "part": []})
    assert proof.not_applied("runs per error category", measure, BATCH, []) == [] and proof.not_applied("late runs per error category", measure, BATCH, []) == ["late"]
