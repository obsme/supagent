"""0.19.1: "what time did the batch finish last night?": the hour that the records carry (ENDED_AT, DELIVERED_AT), beside the usual one; no "nothing tracks it"."""
import datetime as dt

import pytest

from supagent.light import hours
from supagent.light.hours import Bucket
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import Said
from tests.test_light_mode import NOW, Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, name, rule", [
    ("what time did the batch finish last night?", "end", False), ("when did the batch finish?", "end", False), ("when does the batch finish?", "end", True), ("when does it usually end?", "end", True),
    ("when is the loading over?", "end", True), ("when did the loading start yesterday?", "start", False), ("at what time do the runs begin?", "start", True), ("when was the report delivered?", "delivered", False),
    ("when do the reports arrive usually?", "delivered", True), ("when is the report due?", "due", True), ("when is the batch supposed to finish?", "due", True), ("when was the ticket closed?", "resolved", False),
    ("a quelle heure a fini le batch hier ?", "end", False), ("le batch a fini \u00e0 quelle heure ?", "end", False), ("quand finit le batch d'habitude ?", "end", True), ("quand commence le batch ?", "start", True),
    ("le rapport est livr\u00e9 quand ?", "delivered", False), ("and when did it start?", "start", False), ("can you tell me when the batch finished?", "end", False)])
def test_what_asks_for_an_hour(q, name, rule):
    got = hours.asked(q)
    assert got is not None and (got[0].name, got[1]) == (name, rule), got


@pytest.mark.parametrize("q", ["when did the runs start failing?", "since when does the batch finish late?", "how many runs were over when the batch finished?", "when will the disk be full?", "when did it start to be slow?",
                               "did the batch finish?", "how long did it take to finish?", "when was the last time it finished?", "when did it happen?", "quand a-t-il commenc\u00e9 \u00e0 \u00e9chouer ?", "what broke?", "failed runs when the load ends", ""])
def test_what_asks_for_something_else(q):
    assert hours.asked(q) is None, hours.asked(q)


def test_the_words_of_the_moments_are_no_subject(data):  # noqa: F811
    assert "parcel" in hours.words_of("when did the parcel runs finish?", ["parcel", "run", "finish"]) and "finish" not in hours.words_of("when did the parcel runs finish?", ["parcel", "run", "finish"])
    assert hours.words_of("when does it usually start?", ["usually", "start"]) == []
    assert hours.bare("at what time?") and hours.bare("and \u00e0 quelle heure ?") and not hours.bare("at what time does it start?")


def _b(day, hour, moment, have=1, n=1):
    at = dt.datetime(2026, 9, day, hour)
    return Bucket(at, moment, have, n)


def test_where_a_day_of_work_begins():
    night = [_b(d, h, None) for d in range(1, 11) for h in (22, 23, 0, 1, 2, 3)]
    assert hours.cut_of(night) == 13                          # (between 03:00 and 22:00)
    assert hours.cut_of([_b(d, h, None) for d in range(1, 11) for h in range(24)]) is None
    assert hours.cut_of([_b(d, 9, None) for d in range(1, 11)]) == 22 and hours.cut_of([]) == 0


# ---- the whole way, on records with a business date and the hours at which they started and ended
@pytest.fixture()
def loads(data):  # noqa: F811
    """"night-loads", three a day for 36 days, dated by their day alone: they start at 18:00 and the last one ends at 04:20 of the next morning; the ones of three days ago 2 h 35 later;
    of those of today, one has ended. A table of deliveries has no hour at all."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    data.con.execute('CREATE TABLE "night-loads" ("LOAD_DATE" TIMESTAMP, "STARTED_AT" TIMESTAMP, "ENDED_AT" TIMESTAMP, "LOAD" VARCHAR, "STATUS" VARCHAR, "SENT_DATE" TIMESTAMP)')
    today = dt.datetime.combine(NOW.date(), dt.time())
    for n in range(36):
        day = today - dt.timedelta(days=n)
        for i, load in enumerate(("ALPHA", "BETA", "GAMMA")):
            end = day + dt.timedelta(days=1, hours=2 + i, minutes=20 + n % 3) + (dt.timedelta(hours=2, minutes=35) if n == 3 else dt.timedelta())
            end = end if n > 1 else (NOW - dt.timedelta(minutes=10) if i == 0 else None) if n == 1 and NOW.hour < 1 else end if n else None
            data.con.execute('INSERT INTO "night-loads" VALUES (?, ?, ?, ?, ?, ?)', [day, day + dt.timedelta(hours=18, minutes=5 * i), end, load, "FAILED" if i == 0 and n % 7 == 3 else "OK", day])
    made = [KObject(source_id=data.source, kind="index", name="night-loads", description="The loads of the night, one document per load", stats={"time_field": "LOAD_DATE", "docs": 108, "fields": [
        "LOAD_DATE", "STARTED_AT", "ENDED_AT", "LOAD", "STATUS", "SENT_DATE"]})]
    for name, kind, stats in (("LOAD_DATE", "date", {}), ("STARTED_AT", "date", {}), ("ENDED_AT", "date", {}), ("SENT_DATE", "date", {}), ("STATUS", "keyword", {"values": ["OK", "FAILED"], "cardinality": 2}),
                              ("LOAD", "keyword", {"values": ["ALPHA", "BETA", "GAMMA"], "cardinality": 3, "top": [["ALPHA", 36], ["BETA", 36], ["GAMMA", 36]]})):
        made.append(KObject(source_id=data.source, kind="field", parent="night-loads", name=name, data_type=kind, stats=stats))
    db.session.add_all(made)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    yield data
    for o in made:
        db.session.delete(o)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


@pytest.mark.parametrize("q, said", [
    ("when did the loads finish 3 days ago?", "**Night-loads of Mon 21/09/2026: ended on Tue 22/09/2026 at 06:55**, the last of the 3 (GAMMA). Usually at about 04:21: **2 h 34 min later than usual**."),
    ("did the loads finish late 3 days ago?", "**Yes.** **Night-loads of Mon 21/09/2026: ended on Tue 22/09/2026 at 06:55**, the last of the 3 (GAMMA). Usually at about 04:21: **2 h 34 min later than usual**."),
    ("were the loads on time yesterday?", "**Yes.** **Night-loads of Wed 23/09/2026: ended on Thu 24/09/2026 at 04:21**, the last of the 3 (GAMMA). Usually at about 04:21."),
    ("when do the loads usually finish?", "**Night-loads: usual end at about 04:21** (28 days), between 04:20 and 04:22 on most days. The last one: Thu 24/09/2026 at 04:21."),
    ("when did the loads finish?", "**Night-loads of Wed 23/09/2026: ended on Thu 24/09/2026 at 04:21**, the last of the 3 (GAMMA). Usually at about 04:21."),
    ("when did the loads finish today?", "**Night-loads: not ended yet**, none of the 3. Usually at about 04:21."),
    ("when did the loads start yesterday?", "**Night-loads: started on Wed 23/09/2026 at 18:00**, the first of the 3 (ALPHA). Usually at about 18:00."),
    ("when did BETA finish 3 days ago?", "**Night-loads (BETA) of Mon 21/09/2026: ended on Tue 22/09/2026 at 05:55**. Usually at about 03:21: **2 h 34 min later than usual**."),
    ("quand finissent les loads d'habitude ?", "**Night-loads : fin d\u2019habitude vers 04:21** (28 jours), entre 04:20 et 04:22 la plupart des jours."),
    ("when did the runs of robot-1 start yesterday?", "**Parcel-runs (robot-1): started on Wed 23/09/2026 at 00:32**, the first of the 240."),
    ("when do the runs start usually?", "**Parcel-runs: no usual hour**, they come all day long. The last one: Thu 24/09/2026 at 00:32.")])
def test_the_hour_is_read_from_the_records_and_no_llm_is_asked(loads, monkeypatch, q, said):
    text, _t, a = _ask(monkeypatch, q, Talk())
    assert text.startswith(said) and a.calls == 0, text


def test_several_days_are_said_day_by_day_and_the_one_that_goes_on_is_no_end(loads, monkeypatch):
    text, trace, a = _ask(monkeypatch, "when did the loads finish this week?", Talk())
    assert text.startswith("**Night-loads: ended between 04:21 and 06:55**, day by day. Usually at about") and "| Mon 21/09/2026 | 06:55 | 2 h 34 min later than usual |" in text, text
    loads.con.execute("""UPDATE "night-loads" SET "ENDED_AT" = TIMESTAMP '2026-09-24 21:00:00' WHERE "LOAD_DATE" = TIMESTAMP '2026-09-24' AND "LOAD" = 'ALPHA'""")
    text, _t, _a = _ask(monkeypatch, "when did the loads finish this week?", Talk())
    assert "ended between 04:21 and 06:55" in text and "| Thu 24/09/2026 | 21:00 | so far |" in text, text
    text, _t, _a = _ask(monkeypatch, "when did the loads finish today?", Talk())
    assert text.startswith("**Night-loads: still going on**, 1 of the 3 ended so far, the last one on Thu 24/09/2026 at 21:00. Usually at about 04:21."), text
    text, _t, _a = _ask(monkeypatch, "when did the loads finish?", Talk())
    assert text.startswith("**Night-loads of Wed 23/09/2026: ended on Thu 24/09/2026 at 04:21**"), text


def test_some_that_have_no_end_are_said(loads, monkeypatch):
    loads.con.execute("""UPDATE "night-loads" SET "ENDED_AT" = NULL WHERE "LOAD_DATE" = TIMESTAMP '2026-09-22' AND "LOAD" = 'GAMMA'""")
    text, _t, _a = _ask(monkeypatch, "when did the loads finish the day before yesterday?", Talk())
    assert "at 03:22**, the last of the 3 (BETA)" in text and "1 of them: not ended yet." in text, text


def test_a_few_days_say_nothing_usual_and_nothing_that_period_is_said(loads, monkeypatch):
    loads.con.execute("""DELETE FROM "night-loads" WHERE "LOAD_DATE" < TIMESTAMP '2026-09-22'""")
    text, _t, _a = _ask(monkeypatch, "when do the loads usually finish?", Talk())
    assert text.startswith("**Night-loads: no usual hour yet**: too few days of it. The last one: Thu 24/09/2026 at 04:21."), text
    text, _t, _a = _ask(monkeypatch, "when did the loads finish 10 days ago?", Talk())
    assert "ended" not in text and "no data in this period" in text, text


def test_a_date_without_hours_says_no_hour(loads, monkeypatch):
    text, _t, _a = _ask(monkeypatch, "when were the loads sent yesterday?", Talk())
    assert "**The hour cannot be read from this source**" in text and "00:00" not in text.split("Source")[0], text


def test_the_conversation_goes_on_with_its_hours(loads, monkeypatch):
    _x, trace, _a = _ask(monkeypatch, "what time did the loads finish 3 days ago?", Talk())
    text, trace, a = _ask(monkeypatch, "and when did they start?", Talk(), earlier=[Said(trace)])
    assert text.startswith("**Night-loads: started on Mon 21/09/2026 at 18:00**") and a.calls == 0, text
    text, _t, a = _ask(monkeypatch, "and yesterday?", Talk(), earlier=[Said(trace)])
    assert text.startswith("**Night-loads: started on Wed 23/09/2026 at 18:00**") and a.calls == 0, text      # (still the start)


def test_at_what_time_after_did_it_finish(loads, monkeypatch):
    _x, trace, _a = _ask(monkeypatch, "did the loads finish 3 days ago?", Talk())
    text, _t, a = _ask(monkeypatch, "at what time?", Talk(), earlier=[Said(trace)])
    assert text.startswith("**Night-loads of Mon 21/09/2026: ended on Tue 22/09/2026 at 06:55**") and a.calls == 0, text


def test_the_condition_of_the_llm_is_kept(loads, monkeypatch):
    """"When did the failed loads finish?": its form holds the condition, the hour is read of these records only."""
    key = "S1"
    for key in ("S1", "S2"):
        text, _t, a = _ask(monkeypatch, "when did the failed loads finish 3 days ago?", Talk(*[form(source=key, field="", calculate="count", name="failed loads finish time", only=["STATUS=FAILED"])] * 2))
        if "Night-loads" in text:
            break
    assert text.startswith("**Night loads (FAILED) of Mon 21/09/2026: ended on Tue 22/09/2026 at 04:55**"), text


def test_was_it_late_by_the_hour_it_ended(loads, monkeypatch):  # noqa: F811
    """Seen: "not limited to late: 3 failed of the 36", and the batch had ended 2 h 27 min later than usual."""
    from supagent.light import hours
    from supagent.light.finder import norm

    for q in ("late", "retard"):
        assert not hours.words_of(f"was it {q}?" if q == "late" else "c'etait en retard ?", [norm(q)])
    assert hours.asked("was the batch on time?")[0].name == "end" and hours.asked("did it start on time?")[0].name == "start" and hours.asked("how late was it?") is None


@pytest.mark.parametrize("fields, values, late", [({"LATE_MINUTES": "number"}, {}, True), ({"STATUS": "word"}, {"STATUS": ["LATE", "DONE"]}, True), ({"STATUS": "word", "ENDED_AT": "date"}, {"STATUS": ["FAILED", "DONE"]}, False)])
def test_records_that_say_late_are_read_there(monkeypatch, fields, values, late):
    from types import SimpleNamespace as NS

    from supagent.light import asking, hours

    monkeypatch.setattr(asking, "card_of", lambda _o: NS(fields=fields, values=values))
    assert hours.says_late(None) is late


# ---- whether it came: of one thing by its name
@pytest.mark.parametrize("q, name", [
    ("is the PNL_DAILY report out?", "delivered"), ("is PNL_DAILY out yet?", "delivered"), ("did the PNL_DAILY report go out?", "delivered"), ("has PNL_DAILY gone out?", "delivered"), ("was PNL_DAILY delivered?", "delivered"),
    ("is PNL_DAILY ready?", "delivered"), ("did NIGHT_RUN finish last night?", "end"), ("is NIGHT_RUN done?", "end"), ("did NIGHT_RUN start?", "start"), ("le rapport PNL_DAILY est-il parti ?", "delivered"),
    ("NIGHT_RUN a fini ?", None), ("est-ce que NIGHT_RUN est termin\u00e9 ?", "end"),
    ("is srv-3 out of memory?", None), ("when did NIGHT_RUN finish?", None), ("did NIGHT_RUN finish late?", None), ("how long did NIGHT_RUN take to finish?", None), ("is srv-3 down?", None), ("NIGHT_RUN runs that finished", None),
    ("is the report due?", None), ("did NIGHT_RUN go over its cap?", None), ("is NIGHT_RUN close to its limit?", None), ("will NIGHT_RUN finish?", None), ("does NIGHT_RUN finish?", None), ("will we run out?", None),
    ("did NIGHT_RUN finish okay last night?", None), ("did NIGHT_RUN finish successfully?", None), ("did NIGHT_RUN finish without errors?", None), ("est-ce que NIGHT_RUN est bien fini ?", None), ("is NIGHT_RUN over?", "end"), ("did NIGHT_RUN fail over the last 7 days and finish?", None)])
def test_what_asks_whether_it_came(q, name):
    got = hours.there(q)
    assert (got.name if got else None) == name


def _day_said(n):
    return f"{NOW.date() - dt.timedelta(days=n):%d/%m/%Y}"


def test_it_came_or_it_failed_or_it_is_of_another_day(loads, monkeypatch):
    """Seen: "Normal: nothing unusual" of a panel, for "is the report out?" on a day it was late: when it came, against its usual hour, and how it went."""
    off = Talk(RuntimeError("no LLM here"))
    said = _ask(monkeypatch, "did GAMMA finish yesterday?", off)[0]
    assert said.startswith("**Yes.** **GAMMA of ") and "ended on" in said and "Its STATUS: **OK**." in said and "Usually at about 04:2" in said, said
    said = _ask(monkeypatch, f"did ALPHA finish on {_day_said(3)}?", off)[0]
    assert said.startswith("**No.** **ALPHA of ") and "Its STATUS: **FAILED**." in said and "later than usual" in said, said      # (a run that ended may have failed)
    assert not off.asked
    loads.con.execute("""DELETE FROM "night-loads" WHERE "LOAD" = 'GAMMA' AND "LOAD_DATE" >= ?""", [dt.datetime.combine(NOW.date(), dt.time()) - dt.timedelta(days=1)])
    said = _ask(monkeypatch, "is GAMMA done?", off)[0]
    assert said.startswith("**Nothing today yet.** The last one: **GAMMA of ") and "Yes" not in said, said
    loads.con.execute("""UPDATE "night-loads" SET "ENDED_AT" = NULL WHERE "LOAD" = 'BETA' AND "LOAD_DATE" = ?""", [dt.datetime.combine(NOW.date(), dt.time()) - dt.timedelta(days=1)])
    said = _ask(monkeypatch, "did BETA finish yesterday?", off)[0]
    assert said.startswith("**No.** **BETA: not ended yet**"), said


def test_many_of_one_day_are_not_one_yes_and_a_part_of_it_is_no_name(loads, monkeypatch):
    off, day = Talk(RuntimeError("no LLM here")), dt.datetime.combine(NOW.date(), dt.time()) - dt.timedelta(days=1)
    for n in range(24):
        loads.con.execute('INSERT INTO "night-loads" VALUES (?, ?, ?, ?, ?, ?)', [day, day + dt.timedelta(hours=18), day + dt.timedelta(hours=19, minutes=n), "GAMMA", "FAILED" if n < 4 else "OK", day])
    said = _ask(monkeypatch, "did GAMMA finish yesterday?", off)[0]
    assert said.startswith("**GAMMA of ") and "the last of the 25" in said and "Its STATUS: OK 21, FAILED 4 (the last one: **OK**)." in said, said
    assert "Its STATUS" not in _ask(monkeypatch, "did NORTH finish yesterday?", off)[0]      # (a zone: how its runs went)
