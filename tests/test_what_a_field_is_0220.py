"""(0.22.0) What a field is, from its type and its values, and which date is the time of the records. Seen on a platform: an index of 300 fields, where a free text, a code written as a number,
a date to come and a state that one step of one job has were all "a field", and where the chat took one for the other."""
from __future__ import annotations

import datetime as dt
from collections import Counter
from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.usefixtures("app")
SEEN = {"profiled_on": "2026-09-24", "docs": 5000, "sampled_docs": 5000, "time_field": "SENT_AT"}


def words(*values, many=None, full=100.0, **more):
    return {"values": list(values), "cardinality": many or len(values), "filled_pct": full, **more}


@pytest.mark.parametrize("name, ty, stats, key, said", [
    ("STATUS", "keyword", words("FAILED", "OK"), "state", "how it ended or is going: FAILED, OK"),
    ("PARCEL_STATE", "keyword", words("LOST", "SENT", full=0.4), "state", "how it ended or is going: LOST, SENT; less than 1% of the records have it"),
    ("ERROR_CATEGORY", "keyword", words("", "JAM", "BATTERY"), "cause", "what went wrong: JAM, BATTERY"),
    ("DELAY_REASON", "keyword", words("RAIN", "SNOW", full=3.2), "cause", "what went wrong: RAIN, SNOW; only 3% of the records have it"),
    ("COUNTRY", "keyword", words("FR", "IT"), "category", "a category, 2 values: FR, IT"),
    ("SEVERITY", "keyword", words("critical", "minor"), "state", "how serious it is: critical, minor"),
    ("PRIORITY", "keyword", words("P1", "P2"), "category", "how serious it is: P1, P2"),
    ("SITE", "keyword", words("NORTH", full=100.0), "constant", "always NORTH"),
    ("PARCEL_ID", "keyword", words("a1", "a2", many=4990), "identifier", "one for each record: it names a record"),
    ("COMMENT", "text", {"text": "free", "sampled": 200, "filled_pct": 80.0, "values": []}, "text", "a free text: to show, not to split by"),
    ("SHELF", "text", {"text": "few", **words("low", "high")}, "category", "a category, 2 values: low, high"),
    ("DAY_LABEL", "keyword", words("D-1", "D-2"), "label", "a label of days: D-1, D-2"),
    ("BUSINESS_DATE", "keyword", words("20260922", "20260923"), "day", "a day written as a word: 20260922, 20260923"),
    ("FRAGILE", "boolean", {"filled_pct": 100.0}, "flag", "yes or no (true, false)"),
    ("EXIT_CODE", "integer", {"min": 0, "max": 137, "few": ["0", "1", "137"], "filled_pct": 97.0}, "code", "a code: 0, 1, 137"),
    ("PID", "integer", {"min": 1000, "max": 64000}, "identifier", "a number that names something: never added up"),
    ("CREATED_NUM", "long", {"min": 1.7853e12, "max": 1.7906e12}, "epoch", "a date written as a number"),
    ("WEIGHT_KG", "double", {"min": 0.25, "max": 1250}, "measure", "a measure in kg, from 0.25 to 1,250"),
    ("SENT_AT", "date", {"min": "2026-09-01 00:10", "max": "2026-09-24 22:00", "filled_pct": 100.0}, "time", "the time of the records"),
    ("PROMISED_DATE", "date", {"min": "2026-09-10 00:00", "max": "2026-11-30 00:00", "filled_pct": 100.0}, "planned", "a date to come (planned, due), not when it happened"),
    ("END_TIME", "date", {"min": "2026-09-01 00:20", "max": "2026-09-24 22:10", "filled_pct": 95.0}, "date", "when it ended"),
    ("STARTED", "date", {"min": "2026-09-01 00:20", "max": "2026-09-24 22:10", "filled_pct": 95.0}, "date", "when it started"),
    ("SCANNED", "date", {"min": "2026-09-01 00:20", "max": "2026-09-24 22:10", "filled_pct": 95.0}, "date", "another date of the record"),
    ("OLD_CODE", "keyword", {"filled_pct": 0.0, "cardinality": 0, "values": []}, "empty", "empty: no record has it"),
    ("DAY_LABEL_", "varchar", {"computed": "the day label: D for the records of today"}, "label", "the day label: D for the records of today")])
def test_each_field_is_said_as_what_it_holds(name, ty, stats, key, said):
    from supagent.knowledge import roles

    its = roles.role(name, ty, stats, SEEN, "kg" if name == "WEIGHT_KG" else "")
    assert (its.key, its.text) == (key, said)


def test_nothing_is_said_of_a_field_that_nobody_looked_at():
    from supagent.knowledge import roles

    assert roles.role("ANY", "keyword", {}) is None and roles.role("BOX", "object", {}) is None and roles.role("WEIGHT", "double", None) is None
    assert roles.role("ROUTE", "keyword", {"cardinality": 900}).text == "many values (900)"


# --------------------------------------------------------------------------- the time of the records
DAY = {"min": "2026-09-01 00:10", "max": "2026-09-24 22:00", "filled_pct": 100.0}


@pytest.mark.parametrize("dates, field", [
    ({"@timestamp": DAY, "CREATED": DAY}, "@timestamp"), ({"closed_on": {**DAY, "filled_pct": 60.0}, "created_on": DAY, "due_on": {**DAY, "max": "2026-10-20 00:00"}}, "created_on"),
    ({"@timestamp_date": DAY, "UPDATED": DAY}, "@timestamp_date"), ({"BUSINESS_DAY": {"min": "2026-09-01 00:00", "max": "2026-09-24 00:00", "filled_pct": 100.0}, "SENT": DAY}, "SENT"),
    ({"DUE_DATE": DAY}, "DUE_DATE")])
def test_the_time_of_the_records_by_what_the_dates_hold(dates, field):
    from supagent.knowledge import roles

    assert roles.time_field_of(dates, None, dt.datetime(2026, 9, 24, 22, 30)) == (field, "")


def test_the_date_that_the_teams_panels_use_comes_first():
    """@timestamp is when the night load wrote the records; every chart of the team reads them by SENT_AT."""
    from supagent.knowledge import roles

    dates = {"@timestamp": DAY, "SENT_AT": DAY, "PAID_AT": {**DAY, "filled_pct": 12.0}}
    assert roles.time_field_of(dates, Counter({"SENT_AT": 3, "@timestamp": 1})) == ("SENT_AT", "dashboards (3 panels)")
    assert roles.time_field_of(dates, Counter({"SENT_AT.keyword": 1})) == ("SENT_AT", "dashboards (1 panel)")
    assert roles.time_field_of(dates, Counter({"PAID_AT": 5}))[0] == "@timestamp"                    # (few records have it)
    assert roles.time_field_of(dates, Counter({"GONE": 5}))[0] == "@timestamp" and roles.time_field_of({}) == (None, "")
    assert roles.time_field_of({"@timestamp_date": DAY, "CREATED": DAY}, Counter({"@timestamp": 2}))[0] == "@timestamp_date"      # (the copy that the connector keeps)


@pytest.mark.parametrize("told, votes, now, before", [
    (("@timestamp", "dataset"), {"SENT_AT": 2}, "SENT_AT", "dashboards (2 panels)"), (("@timestamp", "catalog"), {"SENT_AT": 2}, "@timestamp", "catalog"), (("@timestamp", "dataset"), None, "@timestamp", "dataset"),
    (("DUE", "dataset"), None, "@timestamp", None), (("RARE", "dataset"), None, "@timestamp", None), (("NEVER", "dataset"), None, "@timestamp", None), (("NOT_THERE", "dataset"), None, "@timestamp", None)])
def test_who_says_the_time_of_an_index(ctx, told, votes, now, before):
    """The catalog, then the panels of the team, then the dataset (Superset puts the first date there by itself), then what the dates hold."""
    from supagent.knowledge import learn_indices as LI

    stats = {"profiled_on": "2026-09-24"}
    LI.time_of(stats, {"@timestamp": DAY, "SENT_AT": DAY, "DUE": {**DAY, "max": "2026-12-24 00:00"}, "RARE": {**DAY, "filled_pct": 3.0}, "NEVER": {"filled_pct": 0.0}}, told, Counter(votes) if votes else None)
    assert (stats["time_field"], stats.get("time_field_from")) == (now, before)


def test_the_panels_of_each_system_say_by_which_date_they_read(ctx):
    from superset.extensions import db

    from supagent.knowledge import learn_indices as LI
    from supagent.models import BoardCard

    made = [BoardCard(system="superset", board="77", panel="1", title="Parcels", board_title="B", uses=["index:Parcels-*"], spec={"chart": 1, "time": "SENT_AT"}),
            BoardCard(system="osd", board="k", panel="2", title="Lost", board_title="B", uses=[], spec={"index": "parcels-*", "time": "SENT_AT"}),
            BoardCard(system="grafana", board="g", panel="3", title="By site", board_title="B", uses=[], spec={"documents": [{"index": "parcels-*", "time": "@timestamp"}, "?"]}),
            BoardCard(system="osd", board="k", panel="", title="B", board_title="B", uses=["index:parcels-*"], spec={"time": "NOT_A_PANEL"})]
    db.session.add_all(made)
    db.session.commit()
    try:
        votes = LI.times_of_the_team()
        assert votes["parcels-*"] == Counter({"SENT_AT": 2, "@timestamp": 1})
        assert LI.votes_for(votes, "parcels-*") == votes["parcels-*"] and not LI.votes_for(votes, "trucks")
        assert LI.votes_for(votes, "parcels-2026.09.24")["SENT_AT"] == 2                              # (one of the indices of the pattern)
    finally:
        for b in made:
            db.session.delete(b)
        db.session.commit()


# --------------------------------------------------------------------------- learned from the records
class Transport:
    """A played OpenSearch: what it was asked is kept."""

    def __init__(self, fields, docs, terms, latest=None):
        self.fields, self.docs, self.terms, self.latest, self.asked = fields, docs, terms, latest or {}, []

    def search(self, index, body):
        self.asked.append(body)
        if body.get("_source"):
            return {"hits": {"hits": [{"_source": d} for d in self.docs[:body["size"]]]}}
        out, recent = {}, "query" in body
        for name, a in (body.get("aggs") or {}).items():
            how, _s, field = name.partition(":")
            values = [v for d in self.docs for v in [d.get(field)] if v is not None]
            if name in ("lo", "hi"):
                out[name] = {"value": 1.7885e12 if name == "lo" else 1.7903e12}
            elif name == "days":
                out[name] = {"buckets": [{"hi": {"value": 1.7903e12}}]}
            elif "terms" in a:
                got = (self.latest if recent else self.terms).get(field, Counter(values))
                out[name] = {"buckets": [{"key": k, "doc_count": n} for k, n in Counter(got).most_common(a["terms"]["size"])]}
            elif "cardinality" in a:
                out[name] = {"value": len(set(self.terms.get(field, values)))}
            elif "stats" in a:
                nums = [v for v in values if isinstance(v, (int, float))]
                out[name] = {"count": len(nums), "min": min(nums, default=None), "max": max(nums, default=None), "avg": sum(nums) / len(nums) if nums else None}
            elif name == "_seen":
                out[name] = {"doc_count": len(self.docs)}
            else:
                out[name] = {"doc_count": len(values), "value": len(values), "count": len(values)}
        return {"hits": {"total": {"value": len(self.docs) * 100}, "hits": []}, "aggregations": out}


def test_the_texts_without_a_keyword_are_read_from_the_latest_records(ctx):
    from supagent.knowledge import learn_indices as LI

    docs = [{"COMMENT": f"The box {n} was left at the door of number {n * 7}", "SHELF": ("low", "high")[n % 2], "in": {"note": "ok" if n % 5 else None}} for n in range(60)]
    texts = [NS(name=n, source_path=p, os_type="text", agg_field=None) for n, p in (("COMMENT", None), ("SHELF", None), ("in.note", "in.note"), ("NEVER", None))]
    t, fstats = Transport(texts, docs, {}), {}
    LI._texts(NS(transport=t), "parcels", texts, fstats, NS(agg_field="SENT_AT", name="SENT_AT"))
    assert fstats["COMMENT"] == {"type": "text", "text": "free", "sampled": 60, "filled_pct": 100.0}      # (no text of a record is kept)
    assert (fstats["SHELF"]["text"], fstats["SHELF"]["values"], fstats["SHELF"]["cardinality"]) == ("few", ["high", "low"], 2)
    assert fstats["in.note"]["values"] == ["ok"] and fstats["NEVER"]["filled_pct"] == 0.0
    assert t.asked[0]["sort"] == [{"SENT_AT": {"order": "desc", "unmapped_type": "date"}}] and len(t.asked) == 2
    LI._texts(NS(transport=t), "parcels", [], fstats, None)
    assert len(t.asked) == 2                                                                         # (nothing to read: nothing asked)


def test_the_values_of_the_last_days_are_added_to_those_of_the_sample(ctx):
    """The first records of each shard are those of one morning: "no parcel is LOST", when some of today are."""
    from supagent.knowledge import learn_indices as LI

    field, at = NS(name="STATE", agg_field="STATE"), NS(name="SENT_AT", agg_field="SENT_AT")
    fstats = {"STATE": {"values": ["SENT"], "cardinality": 1}}
    t = Transport([], [], {}, {"STATE": Counter(SENT=50, LOST=3)})
    LI._latest(NS(transport=t), "parcels", [field], fstats, {"docs": 9_000_000, "sampled_docs": 5000}, at, 10)
    assert fstats["STATE"]["values"] == ["LOST", "SENT"] and fstats["STATE"]["top"] == [["SENT", 50], ["LOST", 3]] and fstats["STATE"]["cardinality"] == 2
    window = t.asked[-1]["query"]["range"]["SENT_AT"]
    assert window["lte"] - window["gte"] <= 7 * 86_400_000 and t.asked[-1]["track_total_hits"] is False
    before = len(t.asked)
    LI._latest(NS(transport=t), "parcels", [field], fstats, {"docs": 100, "sampled_docs": 5000}, at, 10)      # (every record was read already)
    LI._latest(NS(transport=t), "parcels", [field], fstats, {"docs": 9_000_000, "sampled_docs": 5000}, None, 10)
    assert len(t.asked) == before


@pytest.mark.parametrize("doc, path, found", [({"a": {"b": 1}}, "a.b", [1]), ({"a.b": 1}, "a.b", [1]), ({"a": [{"b": 1}, {"b": 2}]}, "a.b", [1, 2]), ({"a": 3}, "a.b", []), ({"a": {"b": None}}, "a.b", []), ({"x": 1}, "a", [])])
def test_a_value_is_found_however_the_document_writes_its_path(doc, path, found):
    from supagent.knowledge import learn_indices as LI

    assert LI._inside(doc, path) == found


# --------------------------------------------------------------------------- said to people and to programs
@pytest.fixture()
def parcels(ctx):
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject, Source

    source = Source(database_id=9911, database_name="post", backend="osagg")
    db.session.add(source)
    db.session.commit()
    made = [KObject(source_id=source.id, kind="index", name="parcels", stats={**SEEN, "time_field_from": "dashboards (3 panels)"})] + [
        KObject(source_id=source.id, kind="field", parent="parcels", name=n, data_type=ty, stats=st, description=text, description_source=src) for n, ty, st, text, src in (
            ("SENT_AT", "date", DAY, None, None), ("STATUS", "keyword", words("LOST", "SENT"), "where the parcel is", "curated"), ("COMMENT", "text", {"text": "free", "filled_pct": 50.0}, "AI words", "llm"),
            ("OLD", "keyword", {"filled_pct": 0.0, "values": []}, None, None), *((f"STEP_{n}.state", "keyword", words("ko", "ok", full=0.5), None, None) for n in range(9)))]
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    yield NS(source=source, index=made[0], fields=made[1:])
    db.session.rollback()
    for o in made:
        db.session.delete(o)
    db.session.delete(source)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def test_the_fields_of_an_index_in_a_few_words_the_useful_ones_first(parcels):
    from supagent.knowledge import roles

    some, more = roles.fields_of(parcels.index)
    assert [n for n, _s in some[:3]] == ["STATUS", "SENT_AT", "COMMENT"] and dict(some)["STATUS"] == "where the parcel is (how it ended or is going: LOST, SENT)"
    assert dict(some)["COMMENT"] == "a free text: to show, not to split by"                          # (what the AI wrote is no proof)
    assert "OLD" not in dict(some) and len([n for n, _s in some if n.startswith("STEP_")]) == roles.FEW_RARE and more == 9 - roles.FEW_RARE


def test_another_program_is_told_what_the_fields_of_an_index_are(parcels, monkeypatch):
    from supagent.light import entities

    viewer = NS(sources={parcels.source.id}, user="u", agent=None, total=lambda k: 0)
    monkeypatch.setattr(entities, "_panel_rows", lambda *a: ([], 0))
    monkeypatch.setattr(entities, "_near", lambda *a: [])
    monkeypatch.setattr(entities, "_by_hand", lambda *a: [])
    got = entities._data(viewer, NS(kinds={}, links={}, hand=NS(metrics=lambda *a: [])), "index", "parcels")
    assert "5,000 records. Dated by SENT_AT (dashboards (3 panels))." in got["text"] and "STATUS = where the parcel is (how it ended or is going: LOST, SENT)" in got["text"]
    assert f"and {9 - 4} others" in got["text"]
    parcels.index.stats = {"docs": 3}
    assert entities._dated(parcels.index) == "3 records. No time field."


def test_the_dictionary_page_says_what_a_field_holds(parcels, app, monkeypatch):
    from conftest import login

    from supagent.views import KnowledgeView

    monkeypatch.setattr(KnowledgeView, "_sources", staticmethod(lambda: {parcels.source.id: parcels.source}))
    with app.test_client() as c:
        login(c, "admin")
        rows = c.get("/supagent/dictionary/api/objects?parent=parcels").get_json()["objects"]
        whole = c.get(f"/supagent/dictionary/api/objects/{parcels.index.id}").get_json()
    said = {r["name"]: r["holds"] for r in rows}
    assert said["SENT_AT"] == "the time of the records" and said["COMMENT"].startswith("a free text")
    assert {c["name"]: c["holds"] for c in whole["children"]}["SENT_AT"] == "the time of the records" and whole["holds"] == ""
