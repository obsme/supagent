"""0.19.1: the records themselves ("the last 5 failed runs", "the 3 oldest"), and the time from one date to the other of a record ("how long do tickets stay open?")."""
import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, n, way", [
    ("the last 5 failed runs", 5, "new"), ("show me the 3 latest orders of robot-3", 3, "new"), ("last 10 trades of WOOL", 10, "new"), ("the last few errors", 5, "new"), ("the 10 oldest open tickets", 10, "old"),
    ("first 3 orders today", 3, "old"), ("the 5 longest runs yesterday", 5, "big"), ("the 3 smallest orders", 3, "low"), ("les 5 derniers jobs en échec", 5, "new"), ("les 3 tickets les plus anciens", 3, "old"),
    ("les cinq commandes les plus chères", 5, "big"), ("the last 500 runs", 50, "new"), ("the three slowest runs", 3, "big"),
    ("last 5 days", 0, ""), ("the last one", 0, ""), ("top 5 servers", 0, ""), ("last 2 weeks of orders", 0, ""), ("the last 5 minutes", 0, ""), ("the 2 last nights", 0, ""), ("les 3 derniers mois", 0, ""),
    ("the last 7 business days", 0, ""), ("the last run", 0, ""), ("the first two", 0, ""), ("the last 3 of them", 0, "")])
def test_how_many_records_and_from_which_end(q, n, way):
    from supagent.light import listed

    got = listed.asked(q)
    assert (got.n, got.way) == (n, way) if n else got is None, got


FAILED = dict(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])


def _lines(text):
    return [x for x in text.split("\n") if x.startswith("| ")][1:]


def test_the_last_records_one_line_each(data, monkeypatch):  # noqa: F811
    text, _t, a = _ask(monkeypatch, "the last 5 failed runs", Talk(form(**FAILED)))
    lines = _lines(text)
    assert text.startswith("**The last 5 failed runs**, the newest first:") and len(lines) == 5 and "| When | Robot |" in text and all("22:32" in x for x in lines), text
    assert "STATUS = FAILED" in text and "Not limited" not in text and "cannot be listed" not in text
    monkeypatch.undo()


def test_of_one_robot_and_one_day(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "show me the 3 latest failed runs of robot-3 yesterday", Talk(form(**{**FAILED, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})))
    assert len(_lines(text)) == 3 and all("23/09/2026" in x for x in _lines(text)) and "ROBOT = robot-3" in text and "yesterday (" in text, text


def test_in_french(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "les 5 derniers runs en échec", Talk(form(**{**FAILED, "name": "runs en échec"})))
    assert text.startswith("**Les 5 derniers runs en échec**, le plus récent d’abord :") and "| Quand |" in text and len(_lines(text)) == 5, text


def test_the_longest_ones_by_their_number(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "the 3 longest runs yesterday", Talk(form(source="S1", field="DURATION_S", calculate="maximum", name="longest runs")))
    values = [float(x.split("|")[2].strip().split()[0]) for x in _lines(text)]
    assert "highest duration" in text.split("\n")[0] and len(values) == 3 and values == sorted(values, reverse=True) and values[0] == max(values), text


def test_the_oldest_ones(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "the 3 oldest runs", Talk(form(**{**FAILED, "name": "oldest runs", "only": []})))
    assert text.startswith("**The 3 oldest runs**, the oldest first:") and len({x.split("|")[1] for x in _lines(text)} - {" 20/08/2026"}) >= 1 and "20/08" not in _lines(text)[0], text


def test_a_ranking_of_names_stays_a_ranking(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "the 2 slowest robots yesterday", Talk(form(source="S1", field="DURATION_S", calculate="average", name="slowest robots")))      # (the LLM forgot by what)
    assert "| When |" not in text and "robot-" in text and len(_lines(text)) == 2, text


def test_a_field_that_is_gone_from_the_index_does_not_stop_the_list(data, monkeypatch):  # noqa: F811
    from supagent.light import listed

    real = listed.columns
    monkeypatch.setattr(listed, "columns", lambda *a, **k: ["NO_SUCH_FIELD", *real(*a, **k)])
    text, _t, _a = _ask(monkeypatch, "the last 5 failed runs", Talk(form(**FAILED)))
    assert text.startswith("**The last 5 failed runs**") and len(_lines(text)) == 5, text


def test_when_nothing_is_there_it_is_said(data, monkeypatch):  # noqa: F811
    text, _t, _a = _ask(monkeypatch, "the last 5 failed runs of robot-1 on 1 january 2026", Talk(form(**{**FAILED, "only": ["STATUS=FAILED", "ROBOT=robot-1"]})))
    assert not _lines(text) and text.strip(), text


@pytest.mark.parametrize("q, end", [
    ("how long do tickets stay open?", "resolved"), ("how long does it take to resolve a ticket?", "resolved"), ("average resolution time by team", "resolved"), ("what is the average delivery time?", "delivered"),
    ("combien de temps pour résoudre un ticket ?", "resolved"), ("temps de livraison moyen", "delivered"), ("how long have the tickets been open?", ""), ("how long did the batch take?", ""), ("how many tickets were resolved?", ""),
    ("when was it closed?", "")])
def test_which_questions_ask_for_the_time_between_two_dates(q, end):
    from supagent.light import derived
    from supagent.light.finder import norm

    plain = norm(q)
    assert (next((k for k, rx in derived._ENDS if rx.search(plain)), "") if derived._TIME_TO.search(plain) else "") == end


def test_the_same_list_of_another_day(data, monkeypatch):  # noqa: F811
    """Seen: "the 3 longest batch runs this week", then "and yesterday?": one figure, "the records cannot be listed"."""
    llm = Talk(form(**{**FAILED, "only": ["STATUS=FAILED"]}))
    _first, trace, a = _ask(monkeypatch, "the last 4 failed runs today", llm)
    from supagent.light import talk

    state = trace[-1]["args"].get("state") or next(x["args"]["state"] for x in trace[::-1] if x["args"].get("state"))
    assert state["measures"][0][2].get("listed") == [4, "new"] and state["plan"]["asks"] == "listed", state


def test_the_biggest_by_their_own_number_are_records(data, monkeypatch):  # noqa: F811
    """Seen: "the 5 biggest orders", split by ORDER_ID: "35 more, 120 others were read"."""
    from supagent.light import listed

    assert listed.own_key("ORDER_ID", "shop-orders") and listed.own_key("ticket_ref", "tickets") and not listed.own_key("ORDER_ID", "shop-tickets") and not listed.own_key("ID", "runs") and not listed.own_key("TEAM", "teams")
    text, _t, _a = _ask(monkeypatch, "the 3 longest parcel runs yesterday", Talk(form(source="S1", field="DURATION_S", calculate="maximum", name="longest parcel runs", by="ERROR_CATEGORY")))
    assert "highest duration" in text.split("\n")[0] and "| When |" in text and len(_lines(text)) == 3, text      # (nobody asked by what)


@pytest.mark.parametrize("q, word", [("average resolution time by team", ""), ("what is the voyage time?", ""), ("how many voyages yesterday?", "voyages")])
def test_a_length_of_time_is_no_unknown_word(data, q, word):  # noqa: F811
    from supagent.light import meant

    assert meant.unknown(q) == word


@pytest.mark.parametrize("q, way, bare", [
    ("did the batch finish late last night?", "late", False), ("was the batch on time?", "on time", False), ("was it late?", "late", True), ("did it end earlier than usual?", "early", False), ("le batch a fini en retard ?", "late", False),
    ("c'était en retard ?", "late", True), ("how late was the batch?", "", False), ("the late jobs", "", False), ("which jobs were late?", "", False), ("at what time?", "", True), ("are there late shipments and open tickets?", "", False),
    ("les 3 derniers rapports en retard", "", False), ("were the late reports sent?", "", False), ("are they late?", "late", True), ("les rapports sont en retard ?", "late", False), ("were the reports on time this week?", "on time", False)])
def test_yes_or_no_by_the_usual_hour(q, way, bare):
    from supagent.light import hours

    assert hours.in_time(q) == way and hours.bare(q) is bare and (not way or bare or hours.asked(q) is not None)


def test_the_oldest_of_all_that_is_kept_and_not_of_the_last_month(data, monkeypatch):  # noqa: F811
    """Seen: "the 3 oldest runs": those of the 35 last days."""
    from supagent.light import listed, ops

    seen = []
    real = listed._records
    monkeypatch.setattr(listed, "_records", lambda obj, w, *a: seen.append((w.end - w.start).days) or real(obj, w, *a))
    _ask(monkeypatch, "the 3 oldest runs", Talk(form(**{**FAILED, "name": "oldest runs", "only": []})))
    assert seen[0] >= ops.LONG and len(seen) == 1, seen
    seen.clear()
    text, _t, _a = _ask(monkeypatch, "the 3 longest runs", Talk(form(source="S1", field="DURATION_S", calculate="maximum", name="longest runs")))
    assert seen[0] >= ops.LONG and " to 24/09" in text.split("\n")[0], text


def test_dates_without_hours_say_no_order_in_a_day(data, monkeypatch):  # noqa: F811
    """Seen: "the last 10 trades": ten of the same day, in no order, as "the newest first"."""
    from supagent.light import listed

    real = listed._records

    def days(*a):
        x, cols, at, rows = real(*a)
        return x, cols, at, [(str(r[0])[:10], *r[1:]) for r in rows]
    monkeypatch.setattr(listed, "_records", days)
    text, _t, _a = _ask(monkeypatch, "the last 5 failed runs", Talk(form(**FAILED)))
    assert "Their dates have no hour: the order within one day is not known." in text and "22:32" not in text, text
