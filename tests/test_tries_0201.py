"""(0.20.1) Seen on a platform: "the cpu of the server srv-3" was asked of a metric that this server is not in, was empty, and nothing else was tried; "today's errors for position_label D, show
me their categories and their descriptions" ended with pages of the wiki, though every field was explained. What is typed is applied, what is refused does not lose the rest, a name is looked for
in the data, and no page takes the place of a figure."""
from __future__ import annotations

import datetime as dt
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import cards_of, data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401

COUNT = {"source": "S1", "calculate": "count"}


@pytest.fixture()
def labelled(data):  # noqa: F811
    """The runs, with what their error says and a field that the connector computes: SLOT_LABEL is a varchar, D today, D-1 yesterday."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    data.con.execute('ALTER TABLE "parcel-runs" ADD COLUMN "ERROR_TEXT" VARCHAR')
    data.con.execute('ALTER TABLE "parcel-runs" ADD COLUMN "SLOT_LABEL" VARCHAR')
    data.con.execute("""UPDATE "parcel-runs" SET "ERROR_TEXT" = CASE WHEN "ERROR_CATEGORY" IS NULL THEN NULL ELSE 'the arm stopped, code ' || CAST("DURATION_S" AS INTEGER) END""")
    data.con.execute(f"""UPDATE "parcel-runs" SET "SLOT_LABEL" = CASE date_diff('day', "STARTED_AT"::DATE, DATE '{NOW.date()}') WHEN 0 THEN 'D' ELSE 'D-' || date_diff('day', "STARTED_AT"::DATE, DATE '{NOW.date()}') END""")
    more = [KObject(source_id=data.source, kind="field", parent="parcel-runs", name="ERROR_TEXT", data_type="keyword", stats={"values": ["the arm stopped, code 100"], "cardinality": 36000}),
            KObject(source_id=data.source, kind="field", parent="parcel-runs", name="SLOT_LABEL", data_type="varchar(255)", stats={"values": ["D-1", "D-2"], "cardinality": 40})]
    db.session.add_all(more)
    db.session.commit()
    ids = [o.id for o in more]
    finder._STATE.update(index=None, checked=0.0)
    yield data
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


# --------------------------------------------------------------------------- the types of the fields
@pytest.mark.parametrize("ty, kind", [("varchar", "word"), ("varchar(255)", "word"), ("VARCHAR", "word"), ("keyword", "word"), ("a_new_type", "word"), ("", "word"), (None, "word"), ("decimal(18,2)", "number"),
                                      ("double", "number"), ("bigint", "number"), ("timestamp with time zone", "date"), ("datetime", "date"), ("date_nanos", "date"), ("object", ""), ("nested", ""), ("geo_point", ""),
                                      ("array(varchar)", ""), ("dense_vector", "")])
def test_a_type_that_is_not_known_is_a_word(ty, kind):
    """Seen: the fields that the connector computes are `varchar`, and none of them could be asked."""
    from supagent.light import asking

    assert asking.kind_of(ty) == kind


def test_a_field_that_is_computed_can_be_asked_and_is_shown_when_it_is_named(labelled):
    card = cards_of("failed runs for the slot label D", labelled)[0]
    assert card.fields["SLOT_LABEL"] == "word" and "SLOT_LABEL" in card.text
    assert "SLOT_LABEL" not in cards_of("failed runs of robot-1", labelled)[0].text      # (what the LLM reads stays as short as it was)


# --------------------------------------------------------------------------- one wrong condition loses nothing else
@pytest.mark.parametrize("only, kept", [
    (["STARTED_AT=today"], []), (["STARTED_AT>=2026-09-24"], []), (["STARTED_AT = 2026-09-24", "ROBOT=robot-1"], [["ROBOT", "=", ["robot-1"]]]), (["SLOT_LABEL=D"], [["SLOT_LABEL", "=", ["D"]]]),
    (["ERROR_CATEGORY!=null"], [["ERROR_CATEGORY", "is", ["set"]]]), (["ERROR_CATEGORY IS NOT NULL"], [["ERROR_CATEGORY", "is", ["set"]]]), (["ERROR_CATEGORY exists"], [["ERROR_CATEGORY", "is", ["set"]]]),
    (["ERROR_CATEGORY is null"], [["ERROR_CATEGORY", "is", ["empty"]]]), (["STATUS=FAILED", "ROBOT=robot-1"], [["STATUS", "=", ["FAILED"]], ["ROBOT", "=", ["robot-1"]]]),
    (["STATUS=FAILED", "STATUS=SUCCESS"], [["STATUS", "=", ["FAILED", "SUCCESS"]]])])
def test_a_condition_as_people_write_it_is_read(labelled, only, kept):
    from supagent.light import asking

    got = asking.checked({**COUNT, "only": only}, cards_of("failed runs by slot label", labelled))
    assert got["measure"][2]["only"] == kept


def test_what_is_wrong_is_said_at_once_and_the_rest_is_kept(labelled):
    from supagent.light import asking

    some = cards_of("failed runs by robot", labelled)
    wrong = {**COUNT, "only": ["STATUS=FAILED", "COLOUR=red", "WEIGHT=3", "ROBOT=robot-1"]}
    with pytest.raises(asking.Wrong) as ex:
        asking.checked(wrong, some)
    assert "COLOUR" in str(ex.value) and "WEIGHT" in str(ex.value)      # (one turn to put it right, not one for each)
    left = []
    got = asking.checked(wrong, some, mend=left)
    assert got["measure"][2]["only"] == [["STATUS", "=", ["FAILED"]], ["ROBOT", "=", ["robot-1"]]] and [x for x, _why in left] == ["COLOUR=red", "WEIGHT=3"]


def test_a_form_that_is_refused_twice_still_gives_the_figure_and_says_what_is_missing(labelled, monkeypatch):
    wrong = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "COLOUR=red"]})
    answer, _t, agent = _ask(monkeypatch, "how many failed runs yesterday?", Talk(wrong, wrong))
    assert agent.readings and "Without" in answer and "COLOUR" in answer and "SUCCESS" not in answer, answer
    assert any("FAILED" in sql for sql in labelled.asked)


# --------------------------------------------------------------------------- what the question states
@pytest.mark.parametrize("q, said", [
    ("runs with SLOT_LABEL = D", ["SLOT_LABEL=D"]), ("runs for slot_label D", ["SLOT_LABEL=D"]), ("runs for the slot label D-1", ["SLOT_LABEL=D-1"]), ("runs with SLOT_LABEL is D", ["SLOT_LABEL=D"]),
    ("STATUS=FAILED and ROBOT = 'robot-1'", ["STATUS=FAILED", "ROBOT=robot-1"]), ("STATUS != SUCCESS", ["STATUS!=SUCCESS"]), ("STATUS = FAILED or SUCCESS by robot", ["STATUS=FAILED|SUCCESS"]),
    ("failed runs by slot label", []), ("the status of the runs today", []), ("runs by robot and by zone", []), ("how many runs FAILED", []), ("ERROR_CATEGORY != null", []), ("COLOUR = red", []), ("", [])])
def test_a_condition_that_is_typed_is_read_by_the_code(labelled, q, said):
    from supagent.light import stated

    assert [s.text for s in stated.conditions(q)] == said


@pytest.mark.parametrize("q, asks, explained", [
    ("The fields of the errors are STATUS, ERROR_CATEGORY and ERROR_TEXT. give me today's errors", "give me today's errors", 1),
    ("The slot label 'D' corresponds to SLOT_LABEL = 'D' in the runs.\nHow many runs?", "How many runs?", 1),
    ("give me today's errors. The fields of the errors are STATUS, ERROR_CATEGORY", "give me today's errors.", 1),
    ("runs with STATUS = FAILED yesterday by robot", "runs with STATUS = FAILED yesterday by robot", 0),      # (a question, without a verb that defines)
    ("for us a bad run is a run that ended with STATUS = FAILED. How many yesterday?", "for us a bad run is a run that ended with STATUS = FAILED. How many yesterday?", 0),      # (light.agreed)
    ("For this kind of question I look at STATUS, ERROR_CATEGORY and SLOT_LABEL. Give me the errors of today", "Give me the errors of today", 1),
    ("What matters is STATUS, ERROR_CATEGORY and SLOT_LABEL. How many errors today?", "How many errors today?", 1),
    ("The fields which matter are STATUS and ERROR_CATEGORY. How many errors today?", "How many errors today?", 1),
    ("we use STATUS and ERROR_CATEGORY for the errors. How many today?", "How many today?", 1),
    ("Pour ce genre de question, ce qui compte c'est STATUS, ERROR_CATEGORY et SLOT_LABEL. Combien d'erreurs aujourd'hui ?", "Combien d'erreurs aujourd'hui ?", 1),
    ("Pour les erreurs on regarde STATUS et ERROR_CATEGORY. Combien hier ?", "Combien hier ?", 1),
    ("The fields are STATUS and ERROR_CATEGORY, which ones failed today", "The fields are STATUS and ERROR_CATEGORY, which ones failed today", 0),
    ("which runs have STATUS and ERROR_CATEGORY today", "which runs have STATUS and ERROR_CATEGORY today", 0),
    ("errors of today with STATUS, ERROR_CATEGORY and SLOT_LABEL. I got an alert", "errors of today with STATUS, ERROR_CATEGORY and SLOT_LABEL. I got an alert", 0),
    ("Hello. How many failed runs?", "Hello. How many failed runs?", 0), ("", "", 0)])
def test_a_sentence_that_explains_is_not_the_question(labelled, q, asks, explained):
    from supagent.light import stated

    got, told = stated.parted(q)
    assert got == asks and len(told) == explained


@pytest.mark.parametrize("q, rest, items", [
    ("today's errors, and show me their categories and their texts", "today's errors", ["categories", "texts"]), ("failed runs yesterday with ERROR_CATEGORY and ERROR_TEXT", "failed runs yesterday", ["ERROR_CATEGORY", "ERROR_TEXT"]),
    ("failed runs with STATUS = FAILED", "failed runs with STATUS = FAILED", []), ("failed runs and their duration", "failed runs and their duration", []),      # (a number is calculated)
    ("failed runs by robot", "failed runs by robot", []), ("show me the failed runs", "show me the failed runs", [])])
def test_what_is_to_be_shown_of_each_record(labelled, q, rest, items):
    from supagent.light import stated

    assert stated.to_show(q) == (rest, items)


# --------------------------------------------------------------------------- the question of the photo
EXPLAINED = "Relevant fields for the run errors are STATUS, ERROR_CATEGORY, SLOT_LABEL, ERROR_TEXT, and STARTED_AT. "
ASKED = "give me today's errors, for slot_label D, and show me their categories and their texts"


@pytest.mark.parametrize("first", ["", EXPLAINED])
@pytest.mark.parametrize("answers", [
    [form(name="errors", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2,                                                       # the LLM forgets the condition
    [form(name="errors", **{**COUNT, "only": ["STATUS=FAILED", "SLOT_LABEL=D", "STARTED_AT=today"]})] * 2,                     # writes the date as one
    [form(name="errors", by="ERROR_CATEGORY,ERROR_TEXT", **{**COUNT, "only": ["STATUS=FAILED", "SLOT_LABEL=D"]})] * 2,          # splits by two fields
    [form(name="errors", **{**COUNT, "only": ["KIND=ERROR", "SLOT_LABEL=D"]})] * 2,                                            # invents a field
    [{"content": "I cannot."}] * 2, [RuntimeError("timeout")] * 2])                                                          # or gives nothing
def test_the_errors_with_their_category_and_their_text(labelled, monkeypatch, first, answers):
    answer, _t, agent = _ask(monkeypatch, first + ASKED, Talk(*answers))
    assert agent.readings and any("\"SLOT_LABEL\" = 'D'" in sql or "'D'" in sql for sql in labelled.asked), (answer, labelled.asked)
    assert "JAM" in answer and "BATTERY" in answer and "the arm stopped" in answer, answer
    assert "Not answered" not in answer and "The the" not in answer and "Team pages" not in answer, answer


def test_a_label_that_moves_every_day_is_not_compared_with_last_week(labelled, monkeypatch):
    """Seen: "2,112, not there before": last week's records had the label D last week, and have D-7 now."""
    from supagent.light import kpis

    answer, _t, agent = _ask(monkeypatch, "how many failed runs today with SLOT_LABEL = D?", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2))
    assert agent.readings and "276" in answer and "not there before" not in answer and "usual" not in answer, answer
    assert kpis.moves({"only": [["POSITION_LABEL", "=", ["D-1"]]]}) and kpis.moves({}, {"business_day": "J"})
    assert not kpis.moves({"only": [["ZONE", "=", ["D"]]]}) and not kpis.moves({"only": [["POSITION_LABEL", "=", ["DESK"]]]}) and not kpis.moves("sum")


def test_a_value_that_no_record_has_is_said_with_the_ones_there_are(labelled, monkeypatch):
    """Never the figure without the condition."""
    answer, _t, _a = _ask(monkeypatch, "how many failed runs yesterday with SLOT_LABEL = D-9?", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2))
    assert "SLOT_LABEL = D-9" in answer and "D-1 (" in answer, answer


def test_a_condition_is_never_lost_in_a_follow_up(labelled, monkeypatch):
    llm = [form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2
    _a1, trace, _a = _ask(monkeypatch, "how many failed runs this week with SLOT_LABEL = D-1?", Talk(*llm))
    labelled.asked.clear()
    answer, _t, agent = _ask(monkeypatch, "and with SLOT_LABEL = D-2?", Talk(*llm), earlier=[Said(trace)])
    assert agent.readings and any("'D-2'" in sql for sql in labelled.asked) and not any("'D-1'" in sql for sql in labelled.asked), (answer, labelled.asked)


# --------------------------------------------------------------------------- the CPU of a server
class Series(NS):
    def __init__(self, **labels):
        super().__init__(labels=labels, value=1.0)


@pytest.fixture()
def servers(data, monkeypatch):  # noqa: F811
    """A Prometheus where "server" is an application, whose application metric has the words of the question, and whose list of servers was cut when it was learned: srv-north-9 is not in it."""
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.light import entities, finder, lookup
    from supagent.models import KObject

    made = []

    def keep(kind, name, parent=None, values=(), many=None, **more):
        db.session.add(o := KObject(source_id=data.source, kind=kind, name=name, parent=parent, stats={"values": list(values), "cardinality": many or len(values)} if values else {"series": 3}, **more))
        db.session.flush()
        made.append(o.id)
        return o
    keep("metric", "node_cpu_seconds_total", metric_type="counter", description="Seconds the CPUs spent in each mode")
    keep("label", "instance", "node_cpu_seconds_total", ["srv-north-3:9100"], many=4000)
    keep("label", "mode", "node_cpu_seconds_total", ["idle", "user"])
    keep("label", "cpu", "node_cpu_seconds_total", ["0", "1"])
    keep("metric", "system_cpu_usage", metric_type="gauge", description="The CPU of the system that the application runs on")
    keep("label", "application", "system_cpu_usage", ["server", "orders-api"])
    keep("label", "instance", "system_cpu_usage", ["orders-api-1:8080"], many=300)
    db.session.commit()

    def reset():
        finder._STATE.update(index=None, checked=0.0)
        lookup._KEPT.clear()
        for f in (getattr(entities, "_STATE", None),):
            if isinstance(f, dict):
                f.update({k: None if k != "checked" else 0.0 for k in f})
    reset()
    world = NS(there={"srv-north-9": "srv-north-9:9100", "srv-north-3": "srv-north-3:9100"}, holds={"node_cpu_seconds_total": "instance", "node_load1": "instance"}, asked=[], read=[])

    def find(name, username, sources, seconds=4.0):
        world.asked.append(name)
        short = name.lower().split(".")[0]
        out = lookup.Found()
        if short in world.there:
            v = world.there[short]
            out.where, out.metrics = {"instance": v}, sorted(world.holds)
            out.places = [("label", data.source, "instance", sorted(world.holds)[0], v)]
            out.held = {(data.source, "instance"): set(world.holds)}
        return out
    monkeypatch.setattr(lookup, "_find", find)
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: (_ for _ in ()).throw(RuntimeError("not asked here")))
    yield world
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(made)).delete()
    db.session.commit()
    reset()


def _names_read(agent):
    from superset.extensions import db

    from supagent.models import KObject

    state = agent.trace[0]["args"]["state"]
    return [db.session.get(KObject, m[0]).name for m in state["measures"]], state["where"]


@pytest.mark.parametrize("q", ["give me the cpu usage during the day of the server srv-north-9", "cpu of srv-north-9", "cpu usage of the server srv-north-9.lan.example today", "le cpu du serveur srv-north-9 aujourd'hui",
                               "give me the cpu usage of the server srv-north-3"])
def test_the_cpu_of_a_server_is_read_in_a_metric_that_has_it(servers, monkeypatch, q):
    _answer, _t, agent = _ask(monkeypatch, q, Talk())
    names, where = _names_read(agent)
    assert names == ["node_cpu_seconds_total"] and "application" not in where and any("srv-north-" in str(v) for v in where.values()), (names, where)


def test_the_same_question_for_another_server(servers, monkeypatch):
    _a, trace, _agent = _ask(monkeypatch, "cpu usage of the server srv-north-3 today", Talk())
    _answer, _t, agent = _ask(monkeypatch, "and for this one srv-north-9 ?", Talk(), earlier=[Said(trace)])
    names, where = _names_read(agent)
    assert names == ["node_cpu_seconds_total"] and any("srv-north-9" in str(v) for v in where.values()) and not any("srv-north-3" in str(v) for v in where.values()), (names, where)


def test_a_server_that_nobody_knows_then_one_that_is_there(servers, monkeypatch):
    first, trace, _agent = _ask(monkeypatch, "cpu usage of the server srv-south-77 today", Talk())
    assert "srv-south-77" in first and "Team pages" not in first, first
    _answer, _t, agent = _ask(monkeypatch, "and for srv-north-9 ?", Talk(), earlier=[Said(trace)])
    names, where = _names_read(agent)
    assert names == ["node_cpu_seconds_total"] and any("srv-north-9" in str(v) for v in where.values()), (names, where)


class Played:
    """A Prometheus that has data for some metrics only, and keeps what it was asked."""

    def __init__(self, *there):
        self.there, self.asked, self.zone, self.client = there, [], NS(utc_ms=lambda d: int(d.timestamp() * 1000)), self

    def query(self, expr, ms):
        self.asked.append(expr)
        return [NS(labels={}, points=[(ms - 60000 * i, 42.0) for i in range(3)])] if any(x in expr for x in self.there) else []

    query_range = lambda self, expr, a, b, step: self.query(expr, b)  # noqa: E731

    def close(self):
        pass


def _more_metrics(data, *names):  # noqa: F811
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    for n in names:
        db.session.add(KObject(source_id=data.source, kind="metric", name=n, metric_type="gauge", stats={"series": 3}))
        db.session.add(KObject(source_id=data.source, kind="label", name="instance", parent=n, stats={"values": ["srv-north-3:9100"], "cardinality": 4000}))
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


def _gone(data, *names):  # noqa: F811
    from superset.extensions import db

    from supagent.models import KObject

    db.session.query(KObject).filter(KObject.source_id == data.source, (KObject.name.in_(names)) | (KObject.parent.in_(names))).delete(synchronize_session=False)
    db.session.commit()


@pytest.mark.parametrize("holds, there, said, unsaid", [
    ({"node_cpu_seconds_total", "node_load1"}, ("node_cpu_seconds_total",), "CPU usage (srv-north-3), today: **", "No data"),                                            # an exporter that is known
    ({"acme_host_cpu_busy", "acme_host_cpu_cores", "node_load1"}, ("acme_host_cpu_busy",), "read in `acme_host_cpu_busy`", "No data"),      # one that nobody knows: the answer names it
    ({"acme_host_cpu_cores", "node_load1"}, (), "It is only in", "Team pages"),                                                      # it is there, without this figure
    (set(), (), "No metric has srv-north-3", "Team pages")])
def test_an_empty_reading_is_followed_by_one_that_the_data_can_answer(data, servers, monkeypatch, holds, there, said, unsaid):  # noqa: F811
    """srv-north-3 was learned long ago: the first metric is chosen, and empty."""
    from supagent import sources as tools

    _more_metrics(data, "acme_host_cpu_busy", "acme_host_cpu_cores")
    try:
        servers.holds = dict.fromkeys(holds, "instance")
        if not holds:
            servers.there = {}
            monkeypatch.setattr("supagent.light.lookup._find", lambda *a, **k: __import__("supagent.light.lookup", fromlist=["Found"]).Found(whole=True))
        prom = Played(*there)
        monkeypatch.setattr(tools, "_promagg_connection", lambda d: prom)
        answer, _t, _a = _ask(monkeypatch, "cpu usage of the server srv-north-3 today", Talk())
        assert said in answer and unsaid not in answer, (answer, prom.asked)
    finally:
        _gone(data, "acme_host_cpu_busy", "acme_host_cpu_cores")


def test_a_figure_of_a_database_that_this_person_may_not_query_is_said_at_once(servers, data, monkeypatch):  # noqa: F811
    """Seen: 36 seconds, then a field of another index with "cpu" in its name."""
    from superset.extensions import db

    from supagent.light import agent as A
    from supagent.light import finder
    from supagent.models import KObject, Source

    db.session.add(src := Source(database_id=987654, database_name="orders only", backend="osagg"))
    db.session.flush()
    more = [KObject(source_id=src.id, kind="index", name="billing", description="What each parcel costs, by queue"), KObject(source_id=src.id, kind="field", parent="billing", name="ORDERS_CPU_COST", data_type="double"),
            KObject(source_id=src.id, kind="field", parent="billing", name="SERVER", data_type="keyword")]
    db.session.add_all(more)
    db.session.commit()
    sid = src.id
    try:
        finder._STATE.update(index=None, checked=0.0)
        monkeypatch.setattr(A.LightAgent, "sources", lambda self: {sid})
        llm = Talk()
        answer, _t, agent = _ask(monkeypatch, "cpu usage of srv-north-3 today", llm)
        assert not llm.asked and not agent.readings and "**CPU usage is measured in asking lab, which you may not query**" in answer, answer
        llm = Talk()
        for q in ("cpu of the server srv-north-3", "cpu and memory of the server srv-north-3", "cpu, memory of the servers"):      # (0.21.0) (their field SERVER is no figure of it)
            answer, _t, agent = _ask(monkeypatch, q, llm)
            assert not llm.asked and "which you may not query**" in answer, (q, answer)
        llm = Talk()
        answer, _t, agent = _ask(monkeypatch, "parcel?", llm)
        assert not llm.asked and "**parcel is measured in asking lab, which you may not query**" in answer and agent.state != "not_found", answer      # (0.21.0) no "nothing here is about it"
        assert agent.state == "not_allowed"      # (a program that is told "not found" asks again in other words)
        db.session.query(KObject).filter_by(source_id=sid, name="ORDERS_CPU_COST").update({"name": "HOST_CPU_PCT"})      # (an index of theirs says it: it is asked)
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)
        answer, _t, _a = _ask(monkeypatch, "cpu usage of srv-north-3 today", Talk({"content": "no"}, {"content": "no"}, "x"))
        assert "may not query" not in answer, answer
    finally:
        db.session.rollback()
        db.session.query(KObject).filter(KObject.source_id == sid).delete()
        db.session.query(Source).filter(Source.id == sid).delete()
        db.session.commit()
        finder._STATE.update(index=None, checked=0.0)


def test_a_server_that_only_a_page_names_has_no_page_for_its_cpu(servers, monkeypatch):
    """Seen: "Team pages: ..." under a CPU that was not read. "Who looks after it?" is still answered by the page."""
    from supagent.light import pages

    page = NS(title="Servers of the south", ref="wiki:1", text="srv-south-77 is looked after by the south team", url="", kind="doc", source="wiki", score=9.0)
    monkeypatch.setattr(pages, "find", lambda names, words, own=False, **k: [page] if "srv-south-77" in names else [])
    monkeypatch.setattr(pages, "sources", lambda some: "Servers of the south")
    llm = Talk("the page says it is fine")
    answer, _t, _a = _ask(monkeypatch, "cpu usage of srv-south-77 today", llm)
    assert not llm.asked and answer.startswith("**No metric has srv-south-77**") and "Servers of the south" in answer, answer


@pytest.mark.parametrize("w, kind", [("server", True), ("servers", True), ("serveur", True), ("serveurs", True), ("host", True), ("application", True), ("job", True), ("orders", False), ("failed", False), ("cpu", False)])
def test_the_word_of_a_kind_is_no_name(w, kind):
    from supagent.light import finder

    assert finder.names_a_kind(w) is kind


def test_a_kind_that_is_written_as_a_value_is_one(servers):
    from supagent.light import finder

    ix = finder.index()
    assert "server" not in ix.places("the cpu of the server srv-north-3") and "server" in ix.places("cpu with application = server")


@pytest.mark.parametrize("q, app, server", [
    ("did we sell more on the app or on the website this week?", True, False),      # a channel is the name of no thing
    ("orders of the app yesterday", True, False),
    ("cpu per server today", False, False), ("which server has the highest cpu?", False, False), ("cpu of the server SRVNORTH today", False, False), ("le cpu du serveur srv-3 hier", False, False),
    ("orders of the app SHOP yesterday", False, False), ("orders of the SHOP app yesterday", False, False)])
def test_the_word_of_a_kind_is_a_value_only_where_no_thing_is_named(q, app, server):
    from supagent.light import finder

    ix = finder.Index()
    ix.values = {"app": [("field", 1, "CHANNEL", "shop-orders", "APP")], "server": [("label", 2, "application", "system_cpu_usage", "server")]}
    got = ix.places(q)
    assert ("app" in got, "server" in got) == (app, server), got


@pytest.mark.parametrize("name, yes, no", [
    ("srv-3", ["srv-3", "SRV-3:9100", "srv-3.lan.example", "srv-3.lan.example:9100"], ["srv-33", "srv-3b", "asrv-3"]),
    ("srv-3.lan.example", ["srv-3.lan.example", "srv-3:9100", "SRV-3.LAN.example:9100"], ["srv-3.other.example", "srv-33.lan.example", "srv-3xlan.example"]),
    ("srv-3:9100", ["srv-3:9100", "srv-3", "srv-3.lan.example:9200"], ["srv-3x"])])
def test_a_name_with_or_without_its_domain_and_its_port(name, yes, no):
    import re

    from supagent.light import hosts

    rx = re.compile(hosts.pattern([name]))
    assert all(rx.fullmatch(x) for x in yes) and not any(rx.fullmatch(x) for x in no)


def test_a_server_with_several_ports_is_asked_without_any():
    from supagent.light import lookup

    assert lookup._one_way({"srv-3:9100", "srv-3:3000", "srv-3.lan.example:9080"}) == "srv-3" and lookup._one_way({"srv-3:9100"}) == "srv-3:9100" and lookup._one_way(set()) == ""


def test_what_was_asked_of_the_data_is_not_believed_for_ever(monkeypatch):
    from supagent.light import finder

    ix, clock = finder.Index(), [100.0]
    monkeypatch.setattr(finder.time, "monotonic", lambda: clock[0])
    ix.learn("srv-3", [("label", 1, "instance", "up", "srv-3:9100")], {(1, "instance"): {"up"}})
    ix.learn("srv-3", [("label", 1, "instance", "up", "srv-3:9100")], {(1, "instance"): {"up"}})
    assert ix.values["srv-3"] == [("label", 1, "instance", "up", "srv-3:9100")] and ix.held_by(1, "INSTANCE", ["srv-3"]) == {"up"} and ix.held_by(1, "instance", ["srv-4"]) is None
    clock[0] += 3601
    assert ix.held_by(1, "instance", ["srv-3"]) is None
    for i in range(5001):
        ix.learn(f"srv-x{i}", [], {(1, "instance"): set()})
    ix.learn("srv-last", [("label", 1, "instance", "up", "srv-last")], {(1, "instance"): {"up"}})
    assert "srv-3" not in ix.values and "srv-last" in ix.values and len(ix.asked) < 10


# --------------------------------------------------------------------------- the letters of a value
@pytest.mark.parametrize("q", ["how many runs with STATUS = failed today?", "how many runs with status=Failed today?", "how many runs with STATUS = 'failed' today?"])
def test_a_value_in_other_letters_is_the_one_of_the_data(labelled, monkeypatch, q):
    """Seen in a review: "STATUS = failed" was asked as it is typed, and the answer was 0."""
    right, _t, _a = _ask(monkeypatch, "how many runs with STATUS = FAILED today?", Talk(*[form(name="runs", **COUNT)] * 2))
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="runs", **COUNT)] * 2))
    assert "**0**" not in right and answer.split("today: ")[1].split(",")[0] == right.split("today: ")[1].split(",")[0], (right, answer)


def test_a_value_that_was_not_learned_is_looked_for_in_the_data_in_other_letters(labelled, monkeypatch):
    """The lists of the learning are cut: ERROR_TEXT has thousands of values. 0 is not said before the data are asked for this one."""
    labelled.con.execute("""UPDATE "parcel-runs" SET "ERROR_TEXT" = 'JAMMED' WHERE "ERROR_CATEGORY" IS NOT NULL""")
    answer, _t, _a = _ask(monkeypatch, "how many runs with ERROR_TEXT = jammed today?", Talk(*[form(name="runs", **COUNT)] * 2))
    assert "**0**" not in answer and "No record" not in answer and any("JAMMED" in x for x in labelled.asked), answer


def test_a_value_that_is_there_and_rare_is_not_denied(labelled, monkeypatch):
    """600 values, the lines of a field are cut at 40: the value is asked by its name. No record has both conditions, one has this value: 0, and nothing is denied."""
    labelled.con.execute("""UPDATE "parcel-runs" SET "ERROR_TEXT" = 'code ' || CAST("DURATION_S" AS INTEGER) || '-' || "ROBOT" WHERE "STATUS" <> 'SUCCESS'""")
    labelled.con.execute("""UPDATE "parcel-runs" SET "ERROR_TEXT" = 'RARE-1' WHERE "STATUS" = 'SUCCESS' AND "STARTED_AT" = (SELECT MAX("STARTED_AT") FROM "parcel-runs" WHERE "STATUS" = 'SUCCESS')""")
    answer, _t, _a = _ask(monkeypatch, "how many runs with ERROR_TEXT = RARE-1 and STATUS = FAILED today?", Talk(*[form(name="runs", **COUNT)] * 2))
    assert "**0**" in answer and "No record" not in answer, answer
    answer, _t, _a = _ask(monkeypatch, "how many runs with ERROR_TEXT = RARE-2 today?", Talk(*[form(name="runs", **COUNT)] * 2))
    assert "**No record has ERROR_TEXT = RARE-2**" in answer and " more." in answer, answer


@pytest.fixture()
def beside(labelled):
    """Another index whose field is named CATEGORY and LEVEL: here it is ERROR_CATEGORY, and no field says a level."""
    from superset.extensions import db

    from supagent.light import finder
    from supagent.models import KObject

    more = [KObject(source_id=labelled.source, kind="index", name="parcel-claims", description="The claims of the customers", stats={"time_field": "MADE_AT"}),
            *(KObject(source_id=labelled.source, kind="field", parent="parcel-claims", name=n, data_type="keyword", stats={"values": ["BROKEN", "LOST"], "cardinality": 2}) for n in ("CATEGORY", "LEVEL"))]
    db.session.add_all(more)
    db.session.commit()
    ids = [o.id for o in more]
    finder._STATE.update(index=None, checked=0.0)
    yield labelled
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete()
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


@pytest.mark.parametrize("q, only, has, says", [
    ("how many runs with CATEGORY = jam today?", [], "\"ERROR_CATEGORY\" = 'JAM'", ""),      # (one field alone holds the word: it is this one)
    ("how many runs with CATEGORY = JAM today?", ["CATEGORY=JAM"], "\"ERROR_CATEGORY\" = 'JAM'", ""),
    ("how many runs with LEVEL = JAM today?", ["ERROR_CATEGORY=JAM"], "\"ERROR_CATEGORY\" = 'JAM'", ""),      # (the form found where this value is)
    ("how many runs with LEVEL = LOST today?", [], "", "not only LOST")])
def test_a_field_by_a_part_of_its_name(beside, monkeypatch, q, only, has, says):
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="runs", **{**COUNT, "source": "parcel-runs", "only": only})] * 2))
    assert has in beside.asked[-1] and (says in answer if says else "Without" not in answer), (answer, beside.asked[-1])


# --------------------------------------------------------------------------- the records, with what is asked of them: one list
@pytest.mark.parametrize("q, n, heads", [
    ("Show me the last 7 failures for robot-3 with error category, error text and zone.", 7, "| When | Error category | Error text | Zone |"),
    ("show me the last 5 failed runs of robot-3 with their error text and robot", 5, "| When | Error text | Robot |"),
    ("last 5 errors of robot-3 with the error message", 5, "| When | Error text |"),      # (the text of an error has a name of its own in each index)
    ("last 5 errors of robot-3 with their reason", 5, "| When | Error text |"),
    ("last 5 errors of robot-3", 5, "| When | Error category |"),
    ("the last failures of robot-3 with their details", 10, "| When | Error category | Error text |"),
    ("Les derniers échecs de robot-3, avec les détails.", 10, "| Quand | Error category | Error text |"),
    ("list the failed runs of robot-3 yesterday with ERROR_TEXT and ZONE", 10, "| When | Error text | Zone |")])
def test_the_records_come_in_one_list_with_the_fields_that_are_asked(labelled, monkeypatch, q, n, heads):
    """Seen in practice questions: two lists of the same records, the one asked for without its fields; "with the details" had none; "error message" was not ERROR_DESCRIPTION."""
    answer, _t, agent = _ask(monkeypatch, q, Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})] * 2))
    assert heads in answer and answer.count("\n|---") == 1 and answer.count("24/09/2026") + answer.count("23/09/2026") in (n, n + 1), answer
    assert len(agent.listed["rows"] if agent.listed else []) == n or "last 5 errors of robot-3" == q, agent.listed


def test_the_details_of_what_is_counted(labelled, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "show me the details of the failed runs of robot-3 today", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})] * 2))
    assert "today: **207**" in answer and "| Error category | Failed runs |" in answer and "| When | Error category | Error text |" in answer and len(agent.listed["rows"]) == 10, answer      # how many, of which kind, the last ones


@pytest.mark.parametrize("q, rest, items", [
    ("failed runs with errors today", "failed runs with errors today", []), ("jobs with errors and warnings", "jobs with errors and warnings", []), ("runs with zone NORTH", "runs with zone NORTH", []),
    ("the errors of today with the reason", "the errors of today", ["reason"]), ("the errors of today in detail", "the errors of today", ["details"]),
    ("the errors of today with their category, message and robot", "the errors of today", ["category", "message", "robot"]),
    ("cpu and memory of srv-3 with details", "cpu and memory of srv-3", ["details"]), ("give me the details about the failures of today", "give me the failures of today", ["details"])])
def test_what_is_to_be_shown_and_what_is_asked(labelled, q, rest, items):
    from supagent.light import stated

    assert stated.to_show(q) == (rest, items)


# --------------------------------------------------------------------------- what the practice questions showed
@pytest.mark.parametrize("q", ["Use SLOT_LABEL D-1.", "and for the slot label D-1?", "only SLOT_LABEL = D-1", "ok now with SLOT_LABEL=D-1 please", "et pour SLOT_LABEL D-1 ?"])
def test_a_condition_alone_is_added_to_the_question_before(labelled, monkeypatch, q):
    """Seen: "Use POSITION_LABEL D-68" after the failed jobs of one application counted those of all of them: the LLM made another question of it."""
    first, trace, _a = _ask(monkeypatch, "failed runs of robot-3 by error category this week", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], "by": "ERROR_CATEGORY"})] * 2))
    history = [{"role": "user", "content": "failed runs of robot-3 by error category this week"}, {"role": "assistant", "content": first}]
    labelled.asked.clear()
    llm = Talk(*[form(name="runs", **{**COUNT, "only": ["STATUS=FAILED", "SLOT_LABEL=D-1"]})] * 2)
    answer, _t, agent = _ask(monkeypatch, q, llm, earlier=[Said(trace)], history=history)
    sql = [x for x in labelled.asked if "COUNT" in x]
    assert not llm.asked and sql and all("'robot-3'" in x and "'D-1'" in x and "'FAILED'" in x and "ERROR_CATEGORY" in x for x in sql), (answer, sql)


@pytest.mark.parametrize("q, alone", [("Use STATUS = FAILED", 1), ("STATUS = FAILED?", 1), ("runs with STATUS = FAILED", 0), ("and with STATUS = FAILED yesterday?", 0), ("only robot-3", 0), ("compare with STATUS = FAILED", 0)])
def test_a_message_that_is_only_a_condition(labelled, q, alone):
    from supagent.light import stated

    assert len(stated.alone(q)) == alone


@pytest.mark.parametrize("q, by, split, shown", [
    ("list the failed runs of robot-3 yesterday", "ZONE", False, True),      # (nobody said by zone; the records are what is asked)
    ("list the failed runs of robot-3 yesterday by zone", "ZONE", True, False), ("list the zones with failed runs yesterday", "ZONE", True, False),
    ("tu me sors les runs en erreur de robot-3 hier", "ZONE", False, True), ("failed runs of robot-3 yesterday", "ZONE", True, False)])
def test_a_list_is_the_records_and_no_split_that_nobody_asked(labelled, monkeypatch, q, by, split, shown):
    answer, _t, agent = _ask(monkeypatch, q, Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], "by": by})] * 2))
    assert (agent.target.measures[0][1] == [by]) is split and (agent.listed is not None) is shown and ("78" in answer or split), answer


@pytest.mark.parametrize("q, asks", [
    ("Show me the failed runs of today by zone. I recieved the alert this morning.", "Show me the failed runs of today by zone."),
    ("I got an alert this morning. How many failed runs today?", "How many failed runs today?"),
    ("Combien d'erreurs aujourd'hui ? J'ai eu une alerte ce matin.", "Combien d'erreurs aujourd'hui ?"),
    ("How many failed runs yesterday? I only look at robot-3.", "How many failed runs yesterday? I only look at robot-3."),      # (a condition)
    ("We call a red run one with STATUS = FAILED. How many red runs?", "We call a red run one with STATUS = FAILED. How many red runs?"),
    ("I got an alert this morning.", "I got an alert this morning.")])
def test_what_happened_to_the_person_is_no_part_of_the_question(labelled, q, asks):
    """Seen: "... for one application today. I recieved the alert this morning." was answered for this morning."""
    from supagent.light import stated

    assert stated.parted(q)[0] == asks


@pytest.mark.parametrize("q", [
    "Pour les runs, ce qui compte c'est ROBOT, STATUS, ERROR_CATEGORY et SLOT_LABEL. Hier, pour robot-3, combien de runs STATUS = FAILED par ERROR_CATEGORY ? Montre ERROR_CATEGORY.",
    "For runs, what counts is ROBOT, STATUS, ERROR_CATEGORY and SLOT_LABEL. How many runs of robot-3 with STATUS = FAILED yesterday by ERROR_CATEGORY? Show ERROR_CATEGORY.",
    "Note that the useful fields are ROBOT, STATUS and ERROR_CATEGORY. How many runs of robot-3 with STATUS = FAILED yesterday by ERROR_CATEGORY? Thanks."])
def test_what_explains_and_asks_is_answered_never_only_noted(labelled, monkeypatch, q):
    """Seen: "Noted for this conversation: what counts = ..., with the question itself inside the meaning, and no figure."""
    llm = Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], "by": "ERROR_CATEGORY"})] * 2)
    answer, _t, _a = _ask(monkeypatch, q, llm)
    assert "Noted" not in answer and "Not\u00e9" not in answer and "BATTERY" in answer and "| Error category |" in answer, answer


@pytest.mark.parametrize("message, term, rest", [
    ("A bad run is one with STATUS = FAILED. How many bad runs yesterday? Show the zone.", "bad run", "How many bad runs yesterday? Show the zone."),
    ("By late we mean over 2 hours.", "late", ""), ("Pour nous, un gros run c'est plus de 2 heures. Combien hier ? Merci.", "gros run", "Combien hier ? Merci."), ("What counts is STATUS and ZONE.", None, None)])
def test_a_definition_is_one_sentence(message, term, rest):
    from supagent.light import agreed

    got, _cond, left = agreed.said(message)
    assert (got.term if got else None) == term and (rest is None or left == rest), (got, left)


@pytest.mark.parametrize("q", ["Montre-moi les erreurs de robot-3 d'hier, r\u00e9parties par zone.", "errors of robot-3 yesterday, broken down by zone", "errors of robot-3 yesterday, grouped by zone", "erreurs de robot-3 hier ventil\u00e9es par zone"])
def test_the_verb_of_a_split_is_no_figure(labelled, monkeypatch, q):
    answer, _t, _a = _ask(monkeypatch, q, Talk(*[form(name="erreurs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], "by": "ZONE"})] * 2))
    assert "Not answered" not in answer and "Sans r" not in answer and "SOUTH" in answer, answer


def test_the_last_one_is_not_looked_for_among_the_most_frequent_ones(labelled, monkeypatch):
    """Seen: the last failure "by ERROR_DESCRIPTION" was the last one of the texts that come most often: an hour too early, and nobody was told."""
    from supagent.light import measures

    labelled.con.execute("""UPDATE "parcel-runs" SET "ERROR_TEXT" = 'text ' || CAST("DURATION_S" AS INTEGER) || CAST("STARTED_AT" AS VARCHAR) || "ROBOT" WHERE "STATUS" = 'FAILED'""")
    monkeypatch.setattr(measures, "ALL", 20)
    answer, _t, _a = _ask(monkeypatch, "when was the last failed run?", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"], "by": "ERROR_TEXT"})] * 2))
    assert "**The last time: Thu 24/09/2026 22:32**" in answer, answer


@pytest.mark.parametrize("first, then", [
    ("Les derniers \u00e9checs de robot-3, avec les d\u00e9tails.", "et la m\u00eame chose pour robot-1 ?"), ("the last failed runs of robot-3, with the details", "and the same for robot-1?"),
    ("the last failed runs of robot-3, with the details", "and robot-1?"), ("last 5 failed runs of robot-3 with their error text", "same for robot-1"), ("list the failed runs of robot-3 yesterday", "and for robot-1?")])
def test_the_same_list_for_another_one(labelled, monkeypatch, first, then):
    """Seen: the last failures of one application, one by one, then "the same for that one": a count."""
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})
    g = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-1"]})
    answer, trace, one = _ask(monkeypatch, first, Talk(f, f))
    assert one.listed is not None, answer
    llm = Talk(g, g)
    again, _t, two = _ask(monkeypatch, then, llm, earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
    assert two.listed is not None and two.listed["columns"] == one.listed["columns"] and len(two.listed["rows"]) == len(one.listed["rows"]) and "robot-1" in again and "robot-3" not in again, (len(llm.asked), again)


def test_the_title_keeps_the_conditions_that_stay(labelled, monkeypatch):
    """Seen: "errors (SHOP, D-1)", then "do the same for STOCK": D-1 was applied, and the title did not say it any more."""
    first, f = "failed runs of robot-3 yesterday for SLOT_LABEL D-1", form(name="failed runs (robot-3, D-1)", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3", "SLOT_LABEL=D-1"]})
    answer, trace, _one = _ask(monkeypatch, first, Talk(f, f))
    again, _t, _two = _ask(monkeypatch, "do the same for robot-1", Talk(f, f), earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
    title = again.split("**")[0]
    assert "D-1" in title and "robot-1" in title and "robot-3" not in again and "'D-1'" in " ".join(labelled.asked), again


@pytest.mark.parametrize("q", [
    "The useful fields are ROBOT, STATUS, ERROR_CATEGORY. How many runs of robot-3 with STATUS = FAILED yesterday, and show me their categories and their texts?",
    "failed runs of robot-3 by error category yesterday", "last 5 failed runs of robot-3 with their error text"])
def test_the_same_message_the_next_morning_needs_no_llm(labelled, monkeypatch, q):
    """Seen on the lab: a message that explains its fields, or whose words are the title of a panel, went to the LLM each time, also for the program that sends it every five minutes."""
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], **({"by": "ERROR_CATEGORY"} if "by error" in q else {})})
    first, _t, _a = _ask(monkeypatch, q, Talk(f, f))
    llm = Talk(f, f)
    again, _t, _b = _ask(monkeypatch, q, llm)
    assert not llm.asked and again.split("Source:")[0] == first.split("Source:")[0], (len(llm.asked), first, again)


def test_another_explanation_is_another_question(labelled, monkeypatch):
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})
    asks = " How many runs of robot-3 with STATUS = FAILED yesterday?"
    _ask(monkeypatch, "The useful fields are ROBOT and STATUS." + asks, Talk(f, f))
    for other in ("The useful fields are ROBOT, STATUS and ZONE." + asks, asks.strip()):
        llm = Talk(f, f)
        _ask(monkeypatch, other, llm)
        assert llm.asked, other


def test_what_a_question_is_known_by():
    from supagent.light import known

    assert known.beside("# job", "", *[]) == "# job" and known.beside("", "a hint") == "" and known.beside("# job", "A, B") == known.beside("# job", "a,  b") != known.beside("# job", "A, C")


@pytest.mark.parametrize("text, plain", [("CPU Usage", "cpu usage"), ("\u00c9checs de l'\u00e9t\u00e9", "echecs de l'ete"), ("", ""), (None, ""), ("\u2460 \ufb01n", "1 fin")])
def test_words_without_accents(text, plain):
    from supagent.knowledge.words import norm

    assert norm(text) == plain


def test_the_next_questions_after_the_same(labelled, monkeypatch):
    """Seen in the browser: "Why so many same of STOCK today?" """
    first, f = "how many failed runs of robot-3 today for SLOT_LABEL D", form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3", "SLOT_LABEL=D"]})
    answer, trace, one = _ask(monkeypatch, first, Talk(f, f))
    again, _t, two = _ask(monkeypatch, "do the same for robot-1", Talk(f, f), earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
    assert "robot-1" in again.split("**")[0] and "SLOT_LABEL = D" in again.split("**")[0] and not [x for x in two.next or [] if "same" in x.lower()], (again, two.next)


THE_SAME = ["same for robot-1", "the same for robot-1?", "and the same thing for robot-1", "do the same for robot-1", "do the same thing for robot-1 please", "same question for robot-1", "same with robot-1", "ditto for robot-1", "likewise for robot-1", "can you do the same for robot-1?",
            "give me the same for robot-1", "show me the same thing for robot-1", "now robot-1", "and robot-1?", "what about robot-1?", "same but for robot-1", "I want the same for robot-1", "repeat for robot-1", "same request for robot-1", "same query for robot-1", "same info for robot-1",
            "same list for robot-1", "la m\u00eame chose pour robot-1", "et la m\u00eame chose pour robot-1 ?", "pareil pour robot-1", "idem pour robot-1", "idem robot-1", "m\u00eame question pour robot-1", "fais pareil pour robot-1", "fais la m\u00eame chose pour robot-1",
            "donne-moi la m\u00eame chose pour robot-1", "tu peux faire pareil pour robot-1 ?", "peux-tu faire la m\u00eame chose pour robot-1 ?", "et robot-1 ?", "m\u00eame chose avec robot-1", "je veux la m\u00eame chose pour robot-1", "refais-le pour robot-1", "m\u00eame demande pour robot-1",
            "et celui-ci : robot-1 ?", "and for this one robot-1 ?", "et pour celui-ci robot-1 ?"]


def test_every_way_to_say_the_same(labelled, monkeypatch):
    """Seen: "same for robot-1" was understood, "do the same for robot-1" gave how robot-1 goes, "la meme chose pour robot-1" went to the LLM and lost the list."""
    first, f = "the last failed runs of robot-3, with the details", form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})
    answer, trace, one = _ask(monkeypatch, first, Talk(f, f))
    for then in THE_SAME:
        llm = Talk(f, f)
        again, _t, two = _ask(monkeypatch, then, llm, earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
        assert not llm.asked and two.listed is not None and len(two.listed["columns"]) == len(one.listed["columns"]) and "robot-1" in again and "robot-3" not in again, (then, again)


@pytest.mark.parametrize("then, held, title", [
    ("same but yesterday", ["robot-3", "FAILED"], "yesterday"), ("do the same for yesterday", ["robot-3", "FAILED"], "yesterday"), ("can you do the same for robot-1 but yesterday?", ["robot-1", "FAILED"], "yesterday"), ("fais pareil pour robot-1 hier", ["robot-1", "FAILED"], "hier"),
    ("same by zone", ["robot-3", "FAILED", "ZONE"], "SOUTH"), ("give me the same by zone", ["robot-3", "FAILED", "ZONE"], "SOUTH"), ("same for robot-1 and STATUS = SUCCESS", ["robot-1", "SUCCESS"], "SUCCESS"), ("same for all robots", ["FAILED", "BY \"ROBOT\""], "has the most failed runs"),
    ("pareil pour tous les robots", ["FAILED", "BY \"ROBOT\""], "a le plus de failed runs"), ("same for each zone", ["robot-3", "FAILED", "ZONE"], "SOUTH"), ("again", ["robot-3", "FAILED"], "today")])
@pytest.mark.parametrize("first, by", [("how many failed runs of robot-3 today?", ""), ("failed runs of robot-3 by error category today", "ERROR_CATEGORY")])
def test_the_same_with_something_else(labelled, monkeypatch, first, by, then, held, title):
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"], **({"by": by} if by else {})})
    answer, trace, _one = _ask(monkeypatch, first, Talk(f, f))
    labelled.asked.clear()
    llm = Talk(f, f)
    again, _t, _two = _ask(monkeypatch, then, llm, earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
    assert not llm.asked and title in again and "Noted" not in again and any(all(h in x for h in held) for x in labelled.asked), (again, labelled.asked)


@pytest.mark.parametrize("then", ["same by zone", "m\u00eame chose par zone"])
def test_the_last_ones_then_by_something_is_a_count(labelled, monkeypatch, then):
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})
    first = "last 5 failed runs of robot-3 with their error text"
    answer, trace, _one = _ask(monkeypatch, first, Talk(f, f))
    again, _t, two = _ask(monkeypatch, then, Talk(f, f), earlier=[Said(trace)], history=[{"role": "user", "content": first}, {"role": "assistant", "content": answer}])
    assert "| Zone |" in again and "216" in again and two.listed is None, again


@pytest.mark.parametrize("q", ["same day last week", "the same day", "the same server failed twice?", "same robots as yesterday?", "how many failed at the same time?", "this is not the same"])
def test_what_is_no_follow_up_is_left_as_it_is(q):
    from supagent.light import talk

    assert talk.the_same(q, False, lambda rest: False) == q


def test_a_slip_in_the_details(labelled, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "last 5 errors of robot-3, with their detials", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED", "ROBOT=robot-3"]})] * 2))
    assert "| When | Error category | Error text |" in answer and len(agent.listed["rows"]) == 5, answer


# --------------------------------------------------------------------------- figures are asked: no page answers
def test_no_page_answers_when_figures_are_asked(labelled, monkeypatch):
    from supagent.light import pages

    monkeypatch.setattr(pages, "find", lambda *a, **k: [NS(title="Runs of the robots", ref="wiki:1", text="the runs of the robots...", url="", kind="doc", source="wiki", score=9.0)])
    monkeypatch.setattr(pages, "sources", lambda some: "Runs of the robots")
    answer, _t, agent = _ask(monkeypatch, "how many zorglub transitions of the gizmo yesterday?", Talk({"content": "no"}, {"content": "no"}, "The wiki says..."))
    assert "The wiki says" not in answer and "The the" not in answer, answer


def test_when_the_llm_is_silent_nothing_was_looked_at_and_the_answer_does_not_say_it_was(labelled, monkeypatch):
    from supagent.light import tries

    said = tries.not_read(NS(trace=[{"tool": "plan", "args": {"sources": ["runs"]}}], _silent=True, _faults=["runs: no field ZONE"], _say=lambda k, **kw: f"{k} {kw}", _own_words=lambda q: [], _of_teach=lambda *x: None, links=[]), "how many?", "The LLM did not answer")
    assert said == "The LLM did not answer"


def test_a_message_that_only_explains_is_noted_and_used_after(labelled, monkeypatch):
    first, trace, _a = _ask(monkeypatch, EXPLAINED.strip(), Talk())
    assert "Noted" in first and not labelled.asked
    llm = Talk(*[form(name="errors", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2)
    history = [{"role": "user", "content": EXPLAINED}, {"role": "assistant", "content": first}]
    answer, _t, agent = _ask(monkeypatch, "how many errors by zone in the 3 days before yesterday?", llm, earlier=[Said(trace)], history=history)
    assert agent.readings and "ERROR_TEXT" in llm.asked[0][0][-1]["content"], answer


@pytest.mark.parametrize("q, today", [("les erreurs du jour", True), ("donne moi les erreurs du jour de SHOP", True), ("today's errors", True), ("erreurs en fin du jour", False), ("les erreurs du jour precedent", False), ("erreurs par jour", False)])
def test_du_jour_is_today(q, today):
    from supagent.light import window as W

    got = W.read(q, NOW, True)
    assert (got is not None and got.start == dt.datetime(2026, 9, 24) and got.end == NOW) is today, got


def test_one_field_that_gives_the_lines_is_not_listed_again(labelled, monkeypatch):
    answer, _t, _a = _ask(monkeypatch, "today's failed runs with STATUS = FAILED and their category", Talk(*[form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2))
    assert "JAM" in answer and "one by one" not in answer, answer


def test_a_program_gets_the_records_too(labelled, monkeypatch):
    """The API and the MCP server ask the same agent: the figures, the records with the fields that are asked, never a page in their place."""
    from supagent.light import agent as A
    from supagent.light import api
    from supagent.security import acting_as

    real = A.LightAgent.__init__
    monkeypatch.setattr(A.LightAgent, "__init__", lambda self, *a, **k: real(self, *a, **{**k, "llm": Talk(*[form(name="errors", **{**COUNT, "only": ["STATUS=FAILED"]})] * 2)}))
    monkeypatch.setattr(A, "read_cards", lambda *a, **k: [])
    with acting_as("admin"):
        got = api.ask("admin", EXPLAINED + ASKED)
    assert got["data"]["asks"] == "records" and got["data"]["table"]["columns"][1:] == ["error category", "error text"] and len(got["data"]["table"]["rows"]) == 10, got["data"]
    assert "why so many errors with SLOT_LABEL = D today?" in got["data"]["next"][0].lower().replace("slot_label = d", "SLOT_LABEL = D"), got["data"]["next"]
    assert "status: answered" in got["text"] and any(r["name"] == "JAM" for r in got["data"]["rows"]) and "Team pages" not in got["text"], got["text"]


# --------------------------------------------------------------------------- after the exam of 0.20.1: four that were wrong without a word
@pytest.mark.parametrize("q, all_", [
    ("the runs for SLOT_LABEL D of robot-1, by ERROR_CATEGORY", True), ("donne-moi les runs pour SLOT_LABEL D-1, par ERROR_CATEGORY", True), ("the failed runs for SLOT_LABEL D by ERROR_CATEGORY", False),
    ("the errors for SLOT_LABEL D by ERROR_CATEGORY", False), ("the stuck runs for SLOT_LABEL D", False), ("these runs by ERROR_CATEGORY", False), ("and by ERROR_CATEGORY?", False), ("the runs of robot-1", False), ("the runs for SLOT_LABEL D by error category", False)])
def test_the_name_of_a_field_is_no_state(labelled, q, all_):
    from supagent.light import stated

    assert stated.of_everything(q) is all_


@pytest.mark.parametrize("name", ["runs", "failed runs", "runs by ERROR_CATEGORY"])
def test_all_the_runs_are_counted_when_nothing_says_that_they_failed(labelled, monkeypatch, name):
    """Seen: "the jobs for the label D-1 by ERROR_CATEGORY" counted the failed ones, and only the title said it."""
    f = form(name=name, by="ERROR_CATEGORY", **{**COUNT, "only": ["STATUS=FAILED", "SLOT_LABEL=D"]})
    answer, _t, agent = _ask(monkeypatch, "the runs for SLOT_LABEL D by ERROR_CATEGORY", Talk(f, f))
    assert agent.readings and "FAILED" not in answer and "failed" not in answer.lower() and "Runs (SLOT_LABEL = D) by error category" in answer, (answer, labelled.asked)
    assert not any("FAILED" in sql for sql in labelled.asked) and any("'D'" in sql for sql in labelled.asked)
    assert "Not limited to" not in answer and "Without the condition" not in answer, answer
    labelled.asked.clear()
    kept, _t, _a = _ask(monkeypatch, "the failed runs for SLOT_LABEL D by ERROR_CATEGORY", Talk(f, f))
    assert any("FAILED" in sql for sql in labelled.asked), kept


@pytest.mark.parametrize("typed, real", [("faileds", "FAILED"), ("fail", "FAILED")])
def test_another_form_of_a_value_is_this_value(labelled, monkeypatch, typed, real):
    """Seen: "ERROR_CATEGORY = timeouts" was 0, and the data write TIMEOUT."""
    f = form(name="runs", **{**COUNT, "only": [f"STATUS={typed}"]})
    answer, _t, agent = _ask(monkeypatch, f"how many runs with STATUS = {typed} yesterday?", Talk(f, f))
    assert f"{typed} = {real}" in answer and "No record has" not in answer and agent.readings[0].lines[0].value > 0, answer


def test_a_value_that_is_not_there_is_not_replaced(labelled, monkeypatch):
    from supagent.light import tries

    f = form(name="runs", **{**COUNT, "only": ["STATUS=PURPLE"]})
    answer, _t, _a = _ask(monkeypatch, "how many runs with STATUS = PURPLE yesterday?", Talk(f, f))
    assert "**No record has STATUS = PURPLE**" in answer, answer
    assert tries._forms("D-1") == [] and tries._forms("robot-1") == [] and "memory" in tries._forms("memories")


@pytest.mark.parametrize("q", ["Today, how many with STATUS FAILED, show ERROR_CATEGORY and ERROR_TEXT.", "how many with STATUS = FAILED today, show ERROR_CATEGORY and ERROR_TEXT", "today with STATUS FAILED: show me ERROR_CATEGORY and ERROR_TEXT"])
def test_the_field_of_a_condition_is_not_the_figure(labelled, monkeypatch, q):
    """Seen: "how many with STATUS_INFO FAILED, show ERROR_CATEGORY and REGION" gave the number alone: the question went to the field of its condition."""
    f = form(name="failed runs", **{**COUNT, "only": ["STATUS=FAILED"]})
    answer, _t, _a = _ask(monkeypatch, q, Talk(f, f))
    assert "| When | Error category | Error text |" in answer, answer


def test_what_cannot_be_shown_is_said(labelled, monkeypatch):
    import json

    whole = {"asks": "figures", "by": "", "figures": [{"name": "failed runs", "field": "", **COUNT, "only": ["STATUS=FAILED"]}, {"name": "runs", "field": "", **COUNT, "only": []}]}
    two = {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "ask_figures", "arguments": json.dumps(whole)}}]}
    answer, _t, _a = _ask(monkeypatch, "failed runs and all the runs yesterday, with their ERROR_TEXT", Talk(two, two))
    assert "**Not shown: ERROR_TEXT.**" in answer, answer


@pytest.mark.parametrize("q, whole", [
    ("and for this server yesterday?", "and for srv-3 yesterday?"), ("et pour ce serveur hier ?", "et pour srv-3 hier ?"), ("and this server yesterday?", "and srv-3 yesterday?"), ("what about that machine last week?", "what about srv-3 last week?"),
    ("and for this application yesterday?", "and for SHOP yesterday?"), ("and for this pool yesterday?", "and for this pool yesterday?"), ("and for this server srv-9 yesterday?", "and for this server srv-9 yesterday?")])
def test_this_server_is_the_one_that_was_spoken_of(q, whole):
    """Seen: "disk space on srv-3?", then "et pour ce serveur hier ?": the disks of all the servers."""
    from supagent.light import talk

    last = {"question": "disk space on srv-3", "measures": [[1, [], {"agg": "resource"}]], "where": {"node": "srv-3"}, "things": [{"application": "SHOP"}, {"node": "srv-3"}]}
    assert talk.meant(q, last, False, lambda x: []) == whole
