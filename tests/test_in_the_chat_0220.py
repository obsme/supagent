"""(0.22.0) Dates with a meaning, fields by families, texts that few records have: asked through the whole chat."""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401
from tests.test_tries_0201 import labelled  # noqa: F401

STEPS = [f"{a}_STEPS_o.{s}_o.duration_d" for a in ("ORCHID", "TULIPS") for s in ("load", "price", "send")]


@pytest.fixture()
def claims(labelled):  # noqa: F811
    """Claims opened every hour and closed two days later, written by two applications, each with a duration for each of its steps; one in fifty has a remark."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    cols = ", ".join(f"CASE WHEN app = '{f.split('_')[0]}' THEN {10 * n + 10.0} END AS \"{f}\"" for n, f in enumerate(STEPS))
    labelled.con.execute(f"""CREATE TABLE "claims" AS SELECT t AS "OPENED_ON", t + INTERVAL 2 DAY AS "CLOSED_ON", app AS "APPLICATION", CASE WHEN k % 50 = 0 THEN 'remark ' || k END AS "REMARK", k AS "MEMORY_USED_BYTES_l", {cols}
        FROM (SELECT t, CASE WHEN row_number() OVER (ORDER BY t) % 2 = 0 THEN 'ORCHID' ELSE 'TULIPS' END AS app, row_number() OVER (ORDER BY t) AS k
              FROM generate_series(TIMESTAMP '{NOW}' - INTERVAL 40 DAY, TIMESTAMP '{NOW}' - INTERVAL 1 HOUR, INTERVAL 1 HOUR) a(t))""")
    fields = [("OPENED_ON", "date", {}), ("CLOSED_ON", "date", {}), ("APPLICATION", "keyword", {"values": ["ORCHID", "TULIPS"], "cardinality": 2, "filled_pct": 100}),
              ("REMARK", "keyword", {"values": ["remark 50"], "cardinality": 36000, "filled_pct": 2}), ("MEMORY_USED_BYTES_l", "long", {"filled_pct": 100}), *((f, "double", {"filled_pct": 50}) for f in STEPS)]
    more = [KObject(source_id=labelled.source, kind="index", name="claims", description="Claims of the customers", stats={"time_field": "OPENED_ON", "docs": 960}),
            *(KObject(source_id=labelled.source, kind="field", parent="claims", name=n, data_type=ty, stats=st) for n, ty, st in fields)]
    db.session.add_all(more)
    db.session.commit()
    ids = [o.id for o in more]
    finder._STATE.update(index=None, checked=0.0)
    labelled.asked.clear()
    yield labelled
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def one(name, **kw):
    return [form(name=name, **{"source": "S1", "calculate": "count", **kw})] * 2


@pytest.mark.parametrize("q, name, only, field", [
    ("claims closed yesterday", "claims closed", ["STATUS=CLOSED"], "CLOSED_ON"), ("how many claims were opened yesterday", "claims opened", [], "OPENED_ON"), ("claims of yesterday", "claims", [], "OPENED_ON")])
def test_closed_yesterday_is_read_by_the_date_of_the_end(claims, monkeypatch, q, name, only, field):
    answer, _t, agent = _ask(monkeypatch, q, Talk(*one(name, only=only)))
    assert agent.readings and all(f'"{field}" >=' in s for s in claims.asked), (answer, claims.asked)
    assert "ot limited" not in answer and "ithout" not in answer and f"dated by {field}" in answer, answer


def test_the_date_stays_for_the_next_question(claims, monkeypatch):
    _a1, trace, _a = _ask(monkeypatch, "claims closed yesterday", Talk(*one("claims closed")))
    claims.asked.clear()
    answer, _t, _a = _ask(monkeypatch, "and today?", Talk(*one("claims closed")), earlier=[Said(trace)])
    assert claims.asked and all('"CLOSED_ON" >=' in s for s in claims.asked), (answer, claims.asked)


def test_one_figure_for_each_step_of_the_application(claims, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "average duration of ORCHID by step yesterday", Talk(*one("average duration", calculate="average", field=STEPS[1], only=["APPLICATION=ORCHID"])))
    assert [round(r.lines[0].value) for r in agent.readings] == [10, 20, 30], answer
    assert all(f"({s})" in answer for s in ("load", "price", "send")) and not any("TULIPS" in s for s in claims.asked), answer


def test_a_large_family_says_what_is_left(claims, monkeypatch):
    from supagent.light import several

    monkeypatch.setattr(several, "FAMILY", 2)
    answer, _t, agent = _ask(monkeypatch, "average duration of ORCHID by step yesterday", Talk(*one("average duration", calculate="average", field=STEPS[1], only=["APPLICATION=ORCHID"])))
    assert len(agent.readings) == 2 and "1 more have such a field (step)" in answer, answer


def test_the_llm_reads_the_fields_of_the_application_only(claims, monkeypatch):
    llm = Talk(*one("average duration", calculate="average", field=STEPS[0], only=["APPLICATION=ORCHID"]))
    _ask(monkeypatch, "average load duration of ORCHID claims yesterday", llm)
    seen = json.dumps(llm.__dict__, default=str)
    assert STEPS[0] in seen and STEPS[3] not in seen


def test_the_remarks_of_the_records_that_have_one(claims, monkeypatch):
    answer, _t, _a = _ask(monkeypatch, "claims of the last 7 days, show me the REMARK of each", Talk(*one("claims", show=["REMARK"])))
    assert "have REMARK, one by one" in answer and "| - |" not in answer and answer.count("| remark ") >= 2, answer


def test_memory_used_by_the_claims_is_their_own(claims, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "max memory used by the claims yesterday", Talk(*one("max memory used", calculate="maximum", field="MEMORY_USED_BYTES_l")))
    assert len(agent.readings) == 1 and agent.readings[0].unit == "bytes" and any("MAX(\"MEMORY_USED_BYTES_l\")" in s for s in claims.asked), (answer, claims.asked)


def test_by_what_is_asked_in_the_chat(claims, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "no, by application", Talk())
    assert answer.startswith("What should I show by **application**?") and agent.state == "unclear" and not claims.asked
    assert any(c.startswith("claims") and c.endswith("by application") for c in agent.choices), agent.choices


def test_the_few_numbers_of_a_code_are_learned(ctx, monkeypatch):
    """EXIT_CODE: 0, 1, 137: what the LLM reads beside the field. A number with many values keeps its range only."""
    from supagent.knowledge import learn_indices as LI

    fields = {n: NS(name=n, os_type="long", sql_type="BIGINT", virtual=None, agg_field=n, is_date=False, is_numeric=True) for n in ("EXIT_CODE", "ROWS", "LEVEL")}

    class Transport:
        def search(self, index, body):
            aggs, out = body.get("aggs") or {}, {"_seen": {"doc_count": 1000}}
            for k in aggs:
                f = k[2:]
                if k[:2] == "n:":
                    out[k] = {"value": 1000}
                elif k[:2] == "s:":
                    out[k] = {"count": 1000, "min": 0, "max": 137, "avg": 9.0}
                elif k[:2] == "c:":
                    out[k] = {"value": {"EXIT_CODE": 3, "ROWS": 900, "LEVEL": 4}[f]}
                elif k[:2] == "t:":
                    out[k] = {"buckets": [{"key": v, "doc_count": 5} for v in ((137, 0, 1) if f == "EXIT_CODE" else range(40))]}
            return {"aggregations": {**out, "_s": out}, "hits": {"total": {"value": 1000}, "hits": []}}

    monkeypatch.setattr(LI.settings, "get", lambda key: {"learn.sample_docs": 1000, "learn.fields_per_request": 20}.get(key, 30))
    _info, got = LI.profile_index(NS(transport=Transport(), tz=None), "runs", NS(name="runs", indices=["runs"], fields=fields))
    assert got["EXIT_CODE"].get("few") == ["0", "1", "137"], got
    assert "few" not in got["ROWS"] and "few" not in got["LEVEL"]      # (many values; more came back than were counted)


# --------------------------------------------------------------------------- what the exam of 0.22.0 showed
def test_the_period_that_was_read_is_always_said():
    """Seen: an index whose last record is 57 minutes old: the 24 hours before that record were counted, and "23:30 to 23:30" was said."""
    import datetime as dt

    from supagent.light import reading
    from supagent.light.reading import Window

    now = dt.datetime(2026, 9, 24, 23, 30)
    r = NS(until="", moved="")
    w = reading._fit(r, Window(now - dt.timedelta(days=1), now, "last 24 hours", False), now - dt.timedelta(minutes=57))
    assert r.moved == f"{w.start:%d/%m %H:%M}|{w.end:%d/%m %H:%M}" and w.end < now
    r = NS(until="", moved="")
    assert reading._fit(r, Window(now - dt.timedelta(days=1), now, "last 24 hours", False), now - dt.timedelta(minutes=3)).end == now and not r.moved


@pytest.mark.parametrize("q", ["what about the slot label D-1?", "and for the business-day label D-1?", "what about D-1?"])
def test_a_value_after_what_about_goes_into_the_answer_before(claims, monkeypatch, q):
    """Seen: "any errors of ORCHID?", then "what about the business-day label D-1?": every record of D-1, of all the applications, without a word."""
    _a1, trace, _a = _ask(monkeypatch, "failed runs of robot-3 in the last 7 days", Talk(*one("failed runs", only=["STATUS=FAILED", "ROBOT=robot-3"])))
    claims.asked.clear()
    answer, _t, _a = _ask(monkeypatch, q, Talk(*one("runs", only=["SLOT_LABEL=D-1"])), earlier=[Said(trace)])
    read = [s for s in claims.asked if "COUNT(*)" in s]
    assert read and all("robot-3" in s and "FAILED" in s and "D-1" in s for s in read), (answer, read)




def test_the_values_of_a_code_and_every_index_that_has_the_field(claims):
    from superset.extensions import db

    from supagent.light import finder, ops
    from supagent.models import KObject

    more = []
    for n in range(7):
        more += [KObject(source_id=claims.source, kind="index", name=f"steps-{n}", stats={"time_field": "AT"}), KObject(source_id=claims.source, kind="field", parent=f"steps-{n}", name="STEP_STATE", data_type="keyword", stats={"values": ["KO", "OK"] if n < 6 else ["KO", "OK", "WAITING"], "cardinality": 2 if n < 6 else 3})]
    more.append(KObject(source_id=claims.source, kind="field", parent="steps-6", name="EXIT_CODE", data_type="long", stats={"few": ["0", "1", "137"], "min": 0, "max": 137}))
    more.append(KObject(source_id=claims.source, kind="field", parent="steps-6", name="EXIT_ROWS", data_type="long", stats={"min": 0, "max": 9000}))
    db.session.add_all(more)
    db.session.commit()
    ids = [o.id for o in more]
    finder._STATE.update(index=None, checked=0.0)
    try:
        said = ops.values_of("what values can STEP_STATE take?", [finder.stem(w) for w in ("step", "state")], {claims.source}, False)
        assert "WAITING" in said and "and 3 more" in said and len(said.split("\n")) == 2, said      # (six indices that hold the same: one line)
        said = ops.values_of("exit codes list", [finder.stem(w) for w in ("exit", "codes")], {claims.source}, False, asked=True)
        assert said == "**EXIT_CODE** (`steps-6`): 0, 1, 137.", said
    finally:
        db.session.query(KObject).filter(KObject.id.in_(ids)).delete()
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_a_condition_of_the_answer_before_is_no_invention():
    """"Any errors of ORCHID?", then a question that goes on: the LLM repeats APPLICATION = ORCHID, and every application was counted."""
    from supagent.light import several

    before = "the user asked: any errors of ORCHID?\nthe last answer read: claims, count, only STATE=KO, APPLICATION=ORCHID, last 24 hours"
    assert several._of_the_last(["APPLICATION", "=", ["ORCHID"]], NS(name="claims"), before)
    assert not several._of_the_last(["APPLICATION", "=", ["TULIPS"]], NS(name="claims"), before) and not several._of_the_last(["APPLICATION", "=", ["ORCHID"]], NS(name="runs"), before)
    assert not several._of_the_last(["APPLICATION", "!=", ["ORCHID"]], NS(name="claims"), before) and not several._of_the_last(["APPLICATION", "=", ["ORCHID"]], NS(name="claims"), "")


def several_(*figures, by=""):
    whole = {"asks": "figures", "figures": [{"source": "S1", "calculate": "count", "field": "", "only": [], **f} for f in figures], "by": by}
    return [{"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "ask_figures", "arguments": json.dumps(whole)}}]}] * 2


@pytest.mark.parametrize("figures", [[{"name": "claims opened or closed"}], [{"name": "claims opened"}, {"name": "claims closed"}], [{"name": "claims", "only": ["STATE=OPEN|CLOSED"]}]])
def test_opened_or_closed_are_two_figures_of_one_index(claims, monkeypatch, figures):
    """Seen: the ones from the tickets and the others from the incidents; then the closed ones alone."""
    answer, _t, agent = _ask(monkeypatch, "claims opened or closed this week", Talk(*several_(*figures)))
    read = [s for s in claims.asked if "COUNT(*)" in s]
    assert all('"claims"' in s for s in read) and {d for s in read for d in ("OPENED_ON", "CLOSED_ON") if f'"{d}" >=' in s} == {"OPENED_ON", "CLOSED_ON"}, (answer, read)
    assert "Claims opened" in answer and "Claims closed" in answer and "dated by OPENED_ON and CLOSED_ON" in answer, answer


def test_a_split_that_one_figure_asks_is_its_own(claims, monkeypatch):
    """Seen: "average job duration and biggest memory user?": the average of each user, and the average nowhere."""
    answer, _t, agent = _ask(monkeypatch, "average memory and biggest memory application yesterday?",
                             Talk(*several_({"name": "average memory", "calculate": "average", "field": "MEMORY_USED_BYTES_l"}, {"name": "biggest memory application", "calculate": "maximum", "field": "MEMORY_USED_BYTES_l"}, by="APPLICATION")))
    assert any('AVG("' in s and "GROUP BY" not in s for s in claims.asked) and any("MAX(" in s and 'GROUP BY "APPLICATION"' in s for s in claims.asked), (answer, claims.asked)


@pytest.mark.parametrize("q, said", [("failed runs of robot-3 by zone yesterday, same for the claims", True), ("failed runs of robot-3 by zone yesterday", False), ("failed parcels of robot-3 by zone yesterday", False)])
def test_an_index_that_is_named_and_not_read_is_said(claims, monkeypatch, q, said):
    """Seen: the errors of a batch, "no, by host", then "same for the deals": the batch again, and not a word of the deals."""
    llm = [form(name="failed runs", source=s, calculate="count", only=["STATUS=FAILED", "ROBOT=robot-3"], by="ZONE") for s in ("S1", "S2", "S1", "S2")]
    for forms in (llm, llm[1:]):
        claims.asked.clear()
        answer, _t, agent = _ask(monkeypatch, q, Talk(*forms))
        if agent.readings and "parcel-runs" in answer:
            break
    assert "SOUTH" in answer and ("claims" in answer.split("Source")[0]) == said, answer


def test_only_an_index_that_nothing_says_is_not_read(claims):
    from supagent.light import finder
    from supagent.light.agent import LightAgent as A

    def words(*some):
        return [finder.stem(w) for w in some]
    q, runs = "for the night batch; by host, same for the claims", NS(said="parcel-runs: runs of the sorting robots")
    own = words("night", "batch", "host", "claims")
    assert A._named_not_read(q, own, {"night", "batch", "host"}, [runs]) == ["claims"]
    assert A._named_not_read(q, own, {finder.stem("claims")}, [runs]) == [] and A._named_not_read(q, own, {"host"}, [NS(said="claims of the customers")]) == [] and A._named_not_read(q, own, set(), [None]) == []
    assert A._named_not_read("slowest claims", words("slowest", "claims"), set(), [runs]) == []      # (one thing is asked, and it is what was read)


@pytest.mark.parametrize("q, split", [("which application is the slowest and how many failures does it have?", 2), ("average memory and biggest memory application", 1), ("average memory and biggest memory by application", 2),
                                      ("average memory and max memory", 2), ("biggest memory application and its average memory", 2)])
def test_whose_split_it_is(claims, q, split):
    """Seen: "which pricer is the slowest and how many errors does it have?": the errors of all of them."""
    from supagent.light import several

    got = several._its_own_split([((1, ["APPLICATION"], {"agg": "avg"}), None), ((2, ["APPLICATION"], {"agg": "max"}), None)], several.Plan(["average memory", "biggest memory"], "APPLICATION"), q, [])
    assert sum(bool(m[1]) for m, _c in got) == split


def test_the_index_that_is_called_so_wins_when_it_has_the_date(claims, monkeypatch):
    """Seen: "avis ferm\u00e9s cette semaine", and the LLM took the tickets, which have a state CLOSED."""
    for only in (["STATUS=FAILED"], []):
        claims.asked.clear()
        runs = form(name="claims closed", source="S2", calculate="count", only=only)
        answer, _t, _a = _ask(monkeypatch, "claims closed this week", Talk(runs, runs))
        assert all('"claims"' in s and '"CLOSED_ON" >=' in s for s in claims.asked if "COUNT(*)" in s) and "documents in claims" in answer, (answer, claims.asked)


def test_what_happened_to_it_is_not_the_name_of_an_index(claims, monkeypatch):
    """Seen: "the last report delivered this week", read from the shipments: "delivered" is said of them."""
    from supagent.light import asking, several

    chosen, other = asking.Card("S1", "index", 1, "papers", 1), asking.Card("S2", "index", 2, "closed-files", 1, fields={"CLOSED_ON": "date"})
    f = {"calculate": "count", "field": ""}
    assert several.of_its_name(f, "the last letter closed this week", chosen, [chosen, other]) is None
    assert several.of_its_name(f, "the files closed this week", chosen, [chosen, other]) is other
    assert several.of_its_name({**f, "field": "X"}, "the files closed this week", chosen, [chosen, other]) is None and several.of_its_name(f, "papers and files closed this week", chosen, [chosen, other]) is None


@pytest.mark.parametrize("q", ["claims of robot-3 by zone yesterday", "claims by zone yesterday"])
def test_an_index_that_is_here_is_never_said_to_be_missing(claims, monkeypatch, q):
    """Seen: "same for the deals", by host: the runs were called deals, with "deals: nothing here has this name"."""
    from supagent.light import finder

    runs = [form(name="claims", source=s, calculate="count", only=[], by="ZONE") for s in ("S1", "S2", "S1", "S2")]
    for forms in (runs, runs[1:]):
        claims.asked.clear()
        answer, _t, _a = _ask(monkeypatch, q, Talk(*forms))
        assert "nothing here has this name" not in answer, answer
        if "SOUTH" in answer:
            assert "not in claims" in answer.split("Source")[0] or "Not about claims" in answer, answer
            assert "most claims" not in answer and "Claims by zone" not in answer, answer
    assert finder.index().called(finder.stem("claims"), {claims.source}) == ["claims"] and finder.index().called("zebra", {claims.source}) == []


@pytest.mark.parametrize("q, by, said", [
    ("claims by robot yesterday", "ROBOT", "**By robot**: claims has no field for it, so this is the total. It can be split by application."), ("claims by robot yesterday", "APPLICATION", "**By robot**: claims has no field for it, so it is split by **application**."),
    ("claims by host yesterday", "APPLICATION", "**By host**: claims has no field for it, so it is split by **application**."), ("d\u00e9coupe les claims par robot hier", "", "**Par robot** : claims n\u2019a pas de champ pour cela"),
    ("claims by app yesterday", "APPLICATION", ""), ("claims by application yesterday", "APPLICATION", ""), ("claims by day this week", "", ""), ("claims yesterday", "APPLICATION", "")])
def test_a_split_that_is_asked_and_not_there_is_said(claims, monkeypatch, q, by, said):
    """Seen: "deals by host": by desk, and not a word about the host."""
    answer, _t, agent = _ask(monkeypatch, q, Talk(*[form(name="claims", source="S1", calculate="count", only=[], by=by)] * 2))
    assert "claims" in answer and (said in answer if said else "no field for it" not in answer), answer
    assert not said or agent.partly and answer.startswith("**By ") or answer.startswith("**Par ")      # (before the figures: they are not what was asked)


def test_a_field_that_may_be_meant_is_never_said_to_be_missing():
    """"By error", and there are ERROR_CODE and ERROR_CATEGORY: none is chosen, and it is not said that there is no such field."""
    from supagent.light import asking, several

    plan = several.Plan(["runs"], "")
    for fields, what, missing in (({"ERROR_CODE": "word", "ERROR_CATEGORY": "word"}, "error", False), ({"EXIT_CODE": "number"}, "code", False), ({"ZONE": "word"}, "robot", True), ({"SERVER": "word"}, "host", False)):
        card = asking.Card("S1", "index", 1, "runs", 1, fields=fields)
        got = several.split_not_held("runs", [what], [((1, [], {"agg": "count"}), card)], plan, False)
        assert (got is not None) == missing, (fields, what, got)
    noted = asking.Card("S1", "index", 1, "runs", 1, fields={"ZONE": "word"}, notes={"ZONE": "where the robot works"})
    assert several.split_not_held("runs", ["robot"], [((1, [], {"agg": "count"}), noted)], plan, False) is None
    plain = asking.Card("S1", "index", 1, "runs", 1, fields={"ZONE": "word", "VALUE": "number"})
    for q, what, missing in (("best zone of the month by profit", "profit", False), ("best zone by P&L", "P", False), ("runs by P", "P", False), ("runs by profit", "profit", True)):
        assert (several.split_not_held(q, [what], [((1, ["ZONE"], {"agg": "sum"}), plain)], plan, False) is not None) == missing, q
    assert several.split_not_held("runs", ["robot", "zone"], [((1, [], {"agg": "count"}), card)], plan, False) is None
