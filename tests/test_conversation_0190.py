"""(0.19.0) The conversation itself: summed up on demand; what a person may not see is never named; the nearest things by meaning, when the words find none."""
from __future__ import annotations

import datetime as dt

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_chat_data_first_0161 import quiet, servers  # noqa: F401
from tests.test_chat_data_first_0161 import talk as _talk
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401

DAY = dt.timedelta(days=1)
FAILED = ["STATUS=FAILED"]


# ---- summed up
def test_the_conversation_is_summed_up_from_what_was_said(data, monkeypatch):  # noqa: F811
    """By the program: each question with its result, as it was written. No LLM is asked, nothing is read again."""
    table = "\n\n| Robot | Failed |\n|---|---|\n| robot-3 | 210 |\n\n"
    history = [{"role": "user", "content": "failed runs yesterday"}, {"role": "assistant", "content": f"**288** failed runs, most of them of robot-3.{table}**Unusual**: robot-3 (+90%).\n\nSource: runs"},
               {"role": "user", "content": "what did I ask you first?"}, {"role": "assistant", "content": "Your first question: \"failed runs yesterday\""},
               {"role": "user", "content": "failed runs by robot"}, {"role": "assistant", "content": f"Failed runs by robot, yesterday:{table}**robot-3** has the most: **210**."},
               {"role": "user", "content": "and this one?"}, {"role": "assistant", "content": ""},
               {"role": "user", "content": "recap our chat"}, {"role": "assistant", "content": "**This conversation in short**: x"}]
    llm = Talk()
    answer, _t, agent = _ask(monkeypatch, "summarize what we found so far in this conversation", llm, history=history)
    assert answer == ("**This conversation in short**:\n\n- *failed runs yesterday*: **288** failed runs, most of them of robot-3. **Unusual**: robot-3 (+90%).\n"
                      "- *failed runs by robot*: **robot-3** has the most: **210**."), answer
    assert not llm.asked and agent.read == []


def test_a_long_conversation_and_one_without_an_answer():
    from supagent.light import talk

    many = [m for n in range(15) for m in ({"role": "user", "content": f"question {n}"}, {"role": "assistant", "content": f"**{n}** jobs, " + "of a long list " * 40})]
    out = talk.summary(many, False)
    assert "(the last 12 questions)" in out and "question 2*" not in out and "question 14*" in out and out.count("\n- ") == 12 and all(len(x) < 360 for x in out.split("\n"))
    assert "les 12 derni\u00e8res questions" in talk.summary(many, True)
    assert talk.summary([{"role": "user", "content": "failed jobs"}], False) == "No question of this chat has an answer yet."
    assert "Aucune r\u00e9ponse" in talk.summary([], True)
    assert talk._result("**srv-1 " + "is a very long name " * 20 + "**").count("**") == 2                    # a bold name cut in two is closed


@pytest.mark.parametrize("q,begun,new", [
    ("summarize what we found so far in this conversation", True, True), ("recap our chat", True, True), ("sum it up", True, False), ("Can you give me a summary please?", True, False),
    ("summarize everything so far", True, True), ("résume notre conversation", True, True), ("fais moi un résumé", True, False),
    ("summary of the failed jobs so far today", False, False), ("summarize the errors of STOCK yesterday", False, False), ("production summary", False, False), ("give me a summary of the production", False, False),
    ("failed jobs yesterday, then summarize", False, False)])
def test_what_is_asked_of_the_conversation_and_what_of_the_data(q, begun, new):
    from supagent.knowledge.words import norm
    from supagent.light import talk

    assert talk.of_chat(norm(q)) is begun and talk.of_chat(norm(q), False) is new
    if new:
        assert talk.asked_before(q, [], False) == "This is your first question in this chat."


# ---- what a follow-up leaves out is understood as in a whole question
def test_a_split_is_found_by_its_word_in_a_follow_up_too():
    from supagent.light.measures import _splits

    fields = ["APPLICATION", "SHOP_SALES_REGION", "JOB_TYPE", "STATUS_INFO", "NODE"]
    assert [_splits(x, fields) for x in ("region", "status", "server", "app", "job", "color")] == ["SHOP_SALES_REGION", "STATUS_INFO", "NODE", "APPLICATION", None, None]
    assert _splits("region", [*fields, "SALES_REGION"]) is None                                              # two of them: the answer says it, none is guessed


@pytest.mark.parametrize("text,french,said", [
    ("avg duration by application", False, "average duration by application"), ("AVG. latency", False, "average latency"), ("nb of failed jobs", False, "number of failed jobs"),
    ("nb jobs", False, "number of jobs"), ("nb de jobs en erreur", True, "nombre de jobs en erreur"), ("dur\u00e9e avg des jobs", True, "dur\u00e9e moyenne des jobs"), ("pct of failed jobs", False, "percent of failed jobs"),
    ("avg(node_load1)", False, "avg(node_load1)"), ("avg by (node) (node_load1)", False, "avg by (node) (node_load1)"), ("node_load_avg", False, "node_load_avg"), ("server avg-01", False, "server avg-01")])
def test_words_written_short(text, french, said):
    from supagent.light import spelled

    assert spelled.whole(text, french) == said


def test_a_summary_of_the_data_is_no_report_on_a_dashboard(data, monkeypatch):  # noqa: F811
    from supagent.light import reports

    monkeypatch.setattr(reports, "compose", lambda *a, **k: "A REPORT")
    answer, _t, _a = _ask(monkeypatch, "summary of the failed runs so far today", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    assert "No dashboard" not in answer and "A REPORT" not in answer and "**" in answer, answer
    answer, _t, _a = _ask(monkeypatch, "summary of the zorglub", Talk())
    assert "No dashboard is called \"zorglub\"" in answer                                                    # nothing knows it: said


# ---- a dashboard of Superset one may not open
def test_a_dashboard_is_only_told_to_who_may_open_it(ctx, monkeypatch):
    from superset import security_manager
    from superset.extensions import db
    from superset.models.dashboard import Dashboard

    from supagent.light import agent as A
    from supagent.security import acting_as

    board = Dashboard(dashboard_title="Zq secret plans", published=True)
    db.session.add(board)
    db.session.commit()
    i = str(board.id)

    def refused(dashboard=None, **_k):
        raise PermissionError("not yours")

    try:
        with acting_as("admin"):
            ag = A.LightAgent("admin", llm=Talk())
            monkeypatch.setattr(ag, "systems", lambda: ["superset"])
            assert ag.may_open("superset", i) and not ag.may_open("superset", "987654") and not ag.may_open("superset", "a-word") and not ag.may_open("grafana", i)
            monkeypatch.setattr(security_manager, "raise_for_access", refused)
            other = A.LightAgent("admin", llm=Talk())
            monkeypatch.setattr(other, "systems", lambda: ["superset"])
            assert not other.may_open("superset", i)
    finally:
        db.session.rollback()
        db.session.delete(db.session.get(Dashboard, int(i)))
        db.session.commit()


# ---- by meaning
def test_the_nearest_things_by_meaning(ctx, monkeypatch):
    import time

    from supagent.knowledge import embeddings as E
    from supagent.knowledge import search as S
    from supagent.light import finder
    from supagent.security import acting_as

    monkeypatch.setattr(E, "enabled", lambda: False)
    assert finder.by_meaning("broken machines") == []
    monkeypatch.setattr(E, "enabled", lambda: True)
    monkeypatch.setattr(S, "search", lambda q, k, kinds: [{"ref": "object:12#1"}, {"ref": "doc:3"}, {"ref": "object:7"}])
    with acting_as("admin"):
        assert finder.by_meaning("broken machines") == [12, 7]

        def broken(*_a):
            raise RuntimeError("no embedding server")
        monkeypatch.setattr(S, "search", broken)
        assert finder.by_meaning("broken machines") == []
        monkeypatch.setattr(S, "search", lambda *_a: time.sleep(1.5) or [{"ref": "object:12"}])
        t = time.time()
        assert finder.by_meaning("broken machines", seconds=0.2) == [] and time.time() - t < 1.2                       # (it is never waited for longer)


# ---- a pronoun is a name of the answer before
@pytest.mark.parametrize("q,last,status,said", [
    ("show me its errors", {"first": ["SHOP", "STOCK"]}, False, "show me errors of SHOP"), ("and its duration?", {"first": ["SHOP"]}, False, "duration of SHOP?"),
    ("and their memory?", {"first": ["srv-1", "srv-2", "srv-3"]}, False, "memory of srv-1, srv-2 and srv-3?"), ("any problem on it?", {"first": ["SHOP"]}, True, "any problem on SHOP?"),
("since when is it down?", {"first": ["srv-1"]}, False, "since when is srv-1 down?"),
    ("what runs on this server?", {"first": ["srv-1"]}, False, "what runs on srv-1?"), ("errors of these applications", {"first": ["A", "B"]}, False, "errors of A and B"),
    ("et sa m\u00e9moire ?", {"first": ["srv-1"]}, False, "m\u00e9moire de srv-1 ?"), ("un probl\u00e8me sur celui-ci ?", {"first": ["srv-1"]}, True, "un probl\u00e8me sur srv-1 ?"),
    ("since when is it so long?", {"first": ["POOL_03"]}, False, "since when is POOL_03?"), ("why is it so slow?", {"things": [{"node": "srv-9"}]}, False, "why is it?"),
    ("is it normal?", {"first": ["SHOP"]}, True, "is it normal?"), ("the failed jobs and their duration", {"first": ["SHOP", "STOCK"]}, False, "the failed jobs and their duration"),
    ("any problem on it?", {"things": [{"node": "srv-7"}, {"node": "srv-9"}]}, True, "any problem on srv-9?"), ("and its memory?", {"things": [{"node": "srv-9"}]}, False, "and its memory?"),
    ("any problem on it?", {"linked": "WEB", "first": ["X"]}, True, "any problem on WEB?"), ("how is it?", {"linked": "srv-7", "things": [{"node": "srv-7"}]}, True, "how is srv-7?"), ("show me its errors", {}, False, "show me its errors"), ("and yesterday?", {"first": ["A"]}, False, "and yesterday?")])
def test_a_pronoun_is_the_name_it_stands_for(q, last, status, said):
    from supagent.light import talk

    assert talk.meant(q, last, status, lambda x: [w for w in ("jobs", "failed") if w in x]) == said


def test_its_is_the_first_of_the_ranking_before(servers, monkeypatch):
    got = _talk(monkeypatch, "which server uses the most cpu yesterday?", "and its memory?", "any problem on it?")
    first = got[0][0].split("**")[1]
    assert first.startswith("srv-00") and first in got[1][0] and "Memory" in got[1][0] and "yesterday" in got[1][0], got[1][0]                # its period is kept too
    assert first in got[2][0] and "Memory usage" in got[2][0] and "CPU usage" in got[2][0], got[2][0]                                  # how it is: all its figures, not the last one again
    assert all(calls == 0 for _a, _s, calls in got)


def test_their_is_the_few_that_were_shown(servers, monkeypatch):
    got = _talk(monkeypatch, "top 2 servers by cpu", "and their memory?")
    names = [n for n in ("srv-001", "srv-002", "srv-003") if f"| {n} |" in got[0][0]]
    assert len(names) == 2 and all(n in got[1][0] for n in names) and not any(n in got[1][0] for n in {"srv-001", "srv-002", "srv-003"} - set(names)), got[1][0]


@pytest.mark.parametrize("q", ["same for robot-3", "the same for robot-3", "the same thing for robot-3 please", "and for robot-3?"])
def test_the_same_for_another_asks_no_llm(data, monkeypatch, q):  # noqa: F811
    first, trace, _a = _ask(monkeypatch, "failed runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    llm = Talk()
    answer, _t, _a = _ask(monkeypatch, q, llm, earlier=[Said(trace)], history=[{"role": "user", "content": "failed runs yesterday"}, {"role": "assistant", "content": first}])
    assert "ROBOT = robot-3" in answer and "STATUS = FAILED" in answer and "yesterday" in answer and not llm.asked, answer


def test_a_new_subject_in_a_conversation_is_asked_of_the_data_first(data, monkeypatch):  # noqa: F811
    """Seen: "and its average duration?" was answered with the p95 of a dashboard, called an average."""
    first, trace, _a = _ask(monkeypatch, "failed runs by robot yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="ROBOT")))
    for q in ("and its average duration?", "and the average duration?"):
        llm = Talk(form(source="S1", calculate="average", field="DURATION_S"))
        answer, t, _a = _ask(monkeypatch, q, llm, earlier=[Said(trace)], history=[{"role": "user", "content": "failed runs by robot yesterday"}, {"role": "assistant", "content": first}])
        assert "read_dashboard" not in [s["tool"] for s in t] and "average" in answer.lower() and "yesterday" in answer, (q, answer)
        winner = first.split("**")[1]
        assert (winner in answer) is ("its" in q), (first, answer)


@pytest.mark.parametrize("name, things, wanted", [
    ("average duration of SHOP", ["SHOP"], "average duration"), ("dur\u00e9e moyenne SHOP", ["SHOP"], "dur\u00e9e moyenne"), ("SHOP errors", ["SHOP"], "errors"), ("SHOP's failed jobs", ["SHOP"], "failed jobs"),
    ("average duration (APPLICATION = SHOP)", ["SHOP"], "average duration"), ("failed jobs of SHOP and STOCK", ["SHOP", "STOCK"], "failed jobs"), ("SHOP", ["SHOP"], "SHOP"),
    ("disk of srv-1", ["srv-10", "srv-1"], "disk"), ("SHOP_REPORT jobs", ["SHOP"], "SHOP_REPORT jobs"), ("nombre d'erreurs de STOCK", ["STOCK"], "nombre d'erreurs"), ("queue", [], "queue"),
    ("SHOP or STOCK jobs", ["SHOP"], "STOCK jobs"), ("jobs of SHOP or STOCK", ["SHOP", "STOCK"], "jobs")])
def test_the_name_of_a_figure_does_not_hold_whose_it_is(name, things, wanted):
    """Seen: "same for STOCK" after "its average duration" of PARCEL: "average duration PARCEL (STOCK)"."""
    from supagent.light import several

    assert several.of_all(name, things) == wanted


@pytest.mark.parametrize("q, last, wanted", [
    ("which one is the slowest?", {"measures": [[1, ["APPLICATION"], {}]]}, "which application is the slowest?"), ("which ones are late?", {"plan": {"by": "node"}, "measures": [[1, [], {}]]}, "which server are late?"),
    ("lequel est le plus lent ?", {"measures": [[1, ["node"], {}]], "french": True}, "quel serveur est le plus lent ?"), ("which one?", {"measures": [[1, ["APPLICATION"], {}]]}, "which one?"),
    ("which one of them is late?", {"measures": [[1, ["APPLICATION"], {}]]}, "which one of them is late?"), ("which one is late?", {"measures": [[1, ["@day"], {}]]}, "which one is late?"),
    ("which one is late?", {"measures": [[1, ["APPLICATION"], {}]], "things": [{"application": "A"}, {"application": "B"}]}, "which one is late?")])
def test_which_one_is_what_the_answer_before_listed(q, last, wanted):
    from supagent.light import talk

    assert talk.meant(q, last, False, lambda _q: []) == wanted


@pytest.mark.parametrize("q, things, wanted", [
    ("who uses this pool the most?", [{"pool": "POOL_3"}], "who uses POOL_3 the most?"), ("what runs on it?", [{"node": "srv-1"}], "what runs on srv-1?"), ("is this machine used by SHOP?", [{"node": "srv-1"}], "is srv-1 used by SHOP?"),
    ("who uses this pool the most?", [{"node": "srv-1"}], "who uses this pool the most?"), ("qui utilise cette application ?", [{"APPLICATION": "SHOP"}], "qui utilise SHOP ?"), ("the queue of it", [{"pool": "POOL_3"}], "the queue of it"),
    ("restart this app", [{"application": "SHOP"}], "restart SHOP")])
def test_this_pool_is_the_one_of_the_conversation(q, things, wanted):
    from supagent.light import talk

    assert talk.meant(q, {"things": things}, False, lambda _q: []) == wanted


@pytest.mark.parametrize("q, wanted", [
    ("who receives it?", "who receives DAILY_SALES?"), ("was it late yesterday?", "was DAILY_SALES late yesterday?"), ("how often is it late?", "how often is DAILY_SALES late?"), ("who owns it?", "who owns DAILY_SALES?"),
    ("is it normal?", "is it normal?"), ("when did it start?", "when did it start?"), ("sum it up", "sum it up"), ("why does it happen?", "why does it happen?"), ("est-il en retard ?", "est-DAILY_SALES en retard ?"),
    ("is it still increasing?", "is it still increasing?")])
def test_it_is_the_first_of_the_ranking_when_it_is_no_figure(q, wanted):
    """Seen: "what is the slowest report?", then "who receives it?": answered for another report, that nobody had named."""
    from supagent.light import talk

    assert talk.meant(q, {"first": ["DAILY_SALES"], "measures": [[1, ["REPORT"], {}]]}, False, lambda _q: []) == wanted


@pytest.mark.parametrize("q, called, wanted", [
    ("which one is the slowest?", "average duration", "same"), ("which one is the worst?", "failed jobs", "same"), ("which one is the slowest?", "failed jobs", "which application is the slowest?"),
    ("which one is the fastest?", "average duration", "which application is the fastest?"), ("which one has the most errors?", "average duration", "which application has the most errors?")])
def test_which_one_is_the_worst_is_the_ranking_itself(q, called, wanted):
    from supagent.light import talk

    assert talk.meant(q, {"measures": [[1, ["APPLICATION"], {"called": called}]], "question": "x"}, False, lambda _q: []) == wanted
    assert talk.meant("laquelle est la plus lente ?", {"measures": [[1, ["APPLICATION"], {"called": "dur\u00e9e moyenne"}]], "french": True}, False, lambda _q: []) == "pareil"


def test_a_name_that_nobody_said_is_no_condition(data):  # noqa: F811
    from supagent.light import several

    c = ["REPORT", "=", ["DAILY_SALES_FLASH"]]
    assert several.invented(c, "who receives it?")
    assert not several.invented(c, "who receives the flash report?") and not several.invented(c, "who receives it?", ["the flash is DAILY_SALES_FLASH"]) and not several.invented(c, "who receives the second one?")
    assert not several.invented(["RUN_STATUS", "=", ["IN_PROGRESS"]], "the running jobs") and not several.invented(["ERROR_CODE", "=", ["OUT_OF_MEMORY"]], "jobs that lacked RAM")
    assert not several.invented(["CHANNEL", "=", ["web"]], "online orders")


def test_after_nothing_found_the_next_questions_are_still_about_it(data, monkeypatch):  # noqa: F811
    """Seen: "how many alerts today?" (nothing here), then "which ones are critical?": 42 seconds, and a figure of something else."""
    first, trace, a = _ask(monkeypatch, "how many unicorns today?", Talk({"figures": []}))
    assert "nothing here about **unicorns**" in first and a.last == {}
    for q in ("which ones are critical?", "and last week?", "on which servers?", "since when?"):
        llm = Talk()
        answer, trace, a = _ask(monkeypatch, q, llm, earlier=[Said(trace)])
        assert "still about **unicorns**" in answer and "Teach" in answer and not llm.asked and a.read == [], (q, answer)
    answer, _t, a = _ask(monkeypatch, "failed runs by robot yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="ROBOT")), earlier=[Said(trace)])
    assert "robot-" in answer
    answer, _t, a = _ask(monkeypatch, "et la semaine derni\u00e8re ?", Talk(), earlier=[Said([{"tool": "find", "args": {"state": {"nothing": "licornes", "french": True}}}])])
    assert "Il s'agit toujours de **licornes**" in answer


def test_a_complete_form_is_read_whatever_kind_it_says(data, monkeypatch):  # noqa: F811
    """Seen: "who receives it?": the form held the report and its recipients, and said "what_exists": its own figures were not shown."""
    answer, trace, a = _ask(monkeypatch, "which status did robot-3 have?", Talk(form("what_exists", source="S1", calculate="count", only=["ROBOT=robot-3"], by="STATUS")))
    assert "robot-3" in answer and "What I can read" not in answer and a.readings, answer
    state = {"first": ["robot-3"], "measures": [], "cards": []}
    answer, trace, a = _ask(monkeypatch, "what do the parcel runs hold?", Talk(form("what_exists", source="S1", calculate="count")), earlier=[Said([{"tool": "find", "args": {"state": state}}])])
    assert trace[0]["args"]["state"]["first"] == ["robot-3"], (answer, trace)      # (the names go on, for "and its errors?")


def _then(monkeypatch, first, q, *forms, **kw):
    """The answer to q after `first` was answered (a trace), and what was read."""
    answer, trace, a = _ask(monkeypatch, q, Talk(*forms), earlier=[Said(first)], **kw)
    return answer, trace, a


def test_the_oldest_one_after_a_count_is_of_the_same_records(data, monkeypatch):  # noqa: F811
    _text, first, _a = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    for q, has in (("the oldest one?", "**The oldest one: "), ("and the latest?", "**The last time: "), ("le plus ancien ?", "**The oldest one: ")):
        answer, trace, _a = _then(monkeypatch, first, q)
        assert has in answer or "Le plus ancien" in answer, (q, answer)
        assert "plan" not in [s["tool"] for s in trace]
    answer, _t, _a = _ask(monkeypatch, "the oldest failed run?", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    assert "**The oldest one: " in answer
    answer, _t, _a = _ask(monkeypatch, "how often do the runs fail?", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    assert "% of the time**: " in answer and "The last time: " in answer, answer


def test_a_name_that_only_the_records_have(data, monkeypatch):  # noqa: F811
    """Seen: "how is robot-3?": "I do not know robot-3", a value of an index that was learned."""
    answer, trace, a = _ask(monkeypatch, "how is robot-3?", Talk())
    assert answer.startswith("**robot-3: ") and "I do not know" not in answer and a.calls == 0, answer


def test_the_errors_of_another_day_are_told_the_same_way(data, monkeypatch):  # noqa: F811
    """Seen: "errors", then "the ones of yesterday": twelve figures one under the other, "Down: 100 %"."""
    text, first, _a = _ask(monkeypatch, "errors", Talk())
    assert " above " in text.split("\n")[0].lower() or "Nothing" in text, text
    for q in ("the ones of yesterday", "and yesterday?"):
        answer, trace, a = _then(monkeypatch, first, q)
        assert "- **" not in answer and "yesterday" in answer.split("\n")[0] and a.calls == 0, (q, answer)
    answer, trace, _a = _then(monkeypatch, first, "only robot-3")
    assert answer.startswith("**robot-3: "), answer
    answer, trace, _a = _then(monkeypatch, first, "by robot?")
    assert "robot-3" in answer and "for all together" not in answer, answer


def test_whose_the_answer_was_when_every_figure_is_limited_to_one_name(data, monkeypatch):  # noqa: F811
    from supagent.light.agent import LightAgent, Target

    a = LightAgent.__new__(LightAgent)
    a._subject = []
    night = ["JOB_NAME", "=", ["NIGHT_LOAD"]]
    how = {"agg": "count", "only": [night, ["STATUS", "=", ["LATE"]]], "part": []}
    assert a._first_ones(Target(measures=[(1, ["NODE"], how)]), []) == ["NIGHT_LOAD"]


def test_a_state_after_a_number_of_names_counts_the_records():
    from supagent.light.agent import LightAgent

    who = {"agg": "distinct", "only": [["REPORT", "=", ["NIGHT_LOAD"]]], "part": []}
    assert LightAgent._instead(who, {"status": "LATE"})["agg"] == "count" and LightAgent._instead(who, {"report": "DAY_LOAD"})["agg"] == "distinct"


def test_who_gives_names_and_how_many_a_number(data):  # noqa: F811
    from supagent.light import asking

    card = next(c for c in asking.cards("robots of the parcel runs", ["robot", "parcel"], {data.source}, lambda _s: True) if c.name == "parcel-runs")
    ask = {"source": card.key, "calculate": "distinct", "field": "ROBOT"}
    assert asking.checked(ask, [card], [], "which robots ran?")["measure"][1:] == [["ROBOT"], {"agg": "count", "only": [], "part": []}]
    assert asking.checked(ask, [card], [], "how many robots ran?")["measure"][2]["agg"] == "distinct"


def test_what_a_follow_up_asks_that_the_answer_does_not_say():
    from supagent.light.agent import LightAgent

    last = {"question": "tickets open now", "measures": [[1, [], {"agg": "count", "only": [["STATUS", "=", ["OPEN"]]]}]], "plan": {"names": ["open tickets"]}}
    assert LightAgent._not_in(["handle"], last) == ["handle"] and LightAgent._not_in(["ticket", "open"], last) == []


@pytest.mark.parametrize("q, name, wanted", [("returns of FR?", "fr returns of", "FR returns"), ("the retours de la France", "retours de la", "retours")])
def test_the_name_of_a_figure_ends_with_a_word(q, name, wanted):
    from supagent.light import several

    assert several.own_name(q, name, {}) == wanted


def test_only_a_value_is_named(data, monkeypatch):  # noqa: F811
    """Seen: "how many are critical?": three slow servers of a dashboard, and 15 seconds."""
    answer, trace, a = _ask(monkeypatch, "how many are SUCCESS?", Talk())
    assert "SUCCESS" in answer and "read_dashboard" not in [s["tool"] for s in trace] and a.readings, answer
    _text, first, _a = _ask(monkeypatch, "parcel runs by robot yesterday", Talk(form(source="S1", calculate="count", name="runs", by="ROBOT")))
    answer, trace, a = _then(monkeypatch, first, "how many are SUCCESS?")
    assert "yesterday" in answer and "SUCCESS" in answer, answer


@pytest.mark.parametrize("q, wanted", [
    ("which country has the most?", "and by country?"), ("which country has the least?", "and by country (lowest)?"), ("quel pays a le plus ?", "et par pays ?"), ("which country has the most returns?", "which country has the most returns?"),
    ("and which country is the highest?", "and by country?")])
def test_who_has_the_most_of_what_was_just_read(q, wanted):
    from supagent.light import talk

    assert talk.meant(q, {"measures": [[1, [], {"agg": "sum", "called": "revenue"}]]}, False, lambda _q: []) == wanted


def test_by_robot_the_lowest_first(data, monkeypatch):  # noqa: F811
    _text, first, _a = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    high, _t, _a = _then(monkeypatch, first, "which robot has the most?")
    low, _t, _a = _then(monkeypatch, first, "which robot has the least?")
    assert "most" in high.split("\n")[0] and "fewest" in low.split("\n")[0], (high, low)
    assert high.split("**")[1] != low.split("**")[1]


def test_after_a_list_the_first_one_is_a_line_of_it(data, monkeypatch):  # noqa: F811
    """Seen: "which applications have problems?", then "show me the first one": "The oldest one: 01/06/2026"."""
    _text, first, _a = _ask(monkeypatch, "failed parcel runs by robot yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="ROBOT")))
    for q in ("the last one?", "show me the first one", "the oldest one?"):
        assert "oldest one:" not in _then(monkeypatch, first, q)[0] and "last time:" not in _then(monkeypatch, first, q)[0]


def test_what_says_nothing_after_an_answer_is_never_the_state_of_production(data, monkeypatch):  # noqa: F811
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(LightAgent, "_overview", lambda *_a, **_k: pytest.fail("the overview"))
    _text, first, _a = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))
    answer, _t, a = _then(monkeypatch, first, "the top 3")
    assert "I do not see what **the top 3** asks" in answer and "failed parcel runs yesterday" in answer and a.state == "unclear", answer


def test_by_cpu_in_a_region_is_no_field(app, monkeypatch):
    """Seen: "the top 3 servers by cpu in emea": "cpu in" was found in node_cpu_info."""
    from supagent.light import agent, finder

    with app.app_context():
        monkeypatch.setattr(finder.index(), "by_name", {"node_cpu_info": [0], "error_category": [1]}, raising=False)
        assert agent._is_figure("cpu", "in") and not agent._is_figure("error", "category")


@pytest.mark.parametrize("q, wanted", [("which sites do not answer?", ""), ("the site is down", "state"), ("is the site down?", "state")])
def test_the_sites_that_are_checked_are_no_application(data, q, wanted):  # noqa: F811
    from supagent.light import finder, kpis, resources

    words = [w for w in finder.text_tokens(q) if w not in finder.EMPTY]
    got = kpis.asked(q, words, {}, [])
    assert (got == "") is (wanted == ""), got
    assert "probes" in (resources.about(["site"], False, []) or ([], 0))[0]
    assert resources.about(["site", "not", "answer"], False, [])[0] == ["probes"]


def test_sites_that_do_not_answer_when_nothing_probes_them(data, monkeypatch):  # noqa: F811
    """Seen: a field SITE of another index was counted instead."""
    from supagent.light import finder

    monkeypatch.setattr(finder.Index, "search", lambda self, words, *a, **k: [1] if "site" in words else [])
    answer, _t, _a = _ask(monkeypatch, "the sites that do not answer", Talk())
    assert "Nothing measures it here" in answer and "probe_success" in answer, answer


def test_a_split_that_no_figure_has_gives_no_table(app):
    """Seen: "running and capacity of POOL_10", "for which application?": a table "Application" whose only line was POOL_10."""
    from supagent.light import several
    from supagent.light.reading import Reading

    with app.app_context():
        one = [Reading(system="metric", board="", board_title="", title=n, called=n, every={"POOL_10": v}, unsplit=True) for n, v in (("running", 95.5), ("capacity", 160.0))]
        columns, shown, alone = several.side_by_side(one, several.Plan(["running", "capacity"], by="application"))
        assert not columns and not shown and alone == one


def test_compared_with_is_no_report():
    from supagent.light import reports

    assert reports.from_chat("admin", "par rapport \u00e0 la semaine derni\u00e8re ?", True, None) is None


@pytest.mark.parametrize("field, value, q, made_up", [
    ("pool", "POOL_00", "is that pool full?", True), ("pool", "POOL_00", "is pool 0 full?", False), ("node", "srv-emea-029", "what runs on the emea servers", True), ("node", "srv-emea-029", "cpu of srv-emea-29", False),
    ("application", "SHOP", "errors of the shop", False), ("application", "SHOP", "errors", True), ("node", "db7", "is db7 up?", False), ("node", "db7", "is the db up?", True)])
def test_a_number_of_a_name_must_be_said(field, value, q, made_up):
    from supagent.light import several

    assert several.invented([field, "=", [value]], q) is made_up


def test_what_changed_for_one_thing(data, monkeypatch):  # noqa: F811
    """Seen: "what changed for SHOP?": the returns of a shop whose reason is CHANGED_MIND."""
    from supagent.light import kpis

    asked = {}
    monkeypatch.setattr(kpis, "holding", lambda some, where: asked.setdefault("where", where) and some)
    answer, trace, _a = _ask(monkeypatch, "what changed for robot-3?", Talk())
    assert asked.pop("where") == {"robot": "robot-3"} and answer.startswith("**robot-3: "), answer
    state = {"cards": [], "measures": [], "where": {"application": "SHOP"}, "things": [{"application": "SHOP"}]}
    answer, trace, _a = _then(monkeypatch, [{"tool": "find", "args": {"state": state}}], "what changed?")
    assert asked["where"] == {"application": "SHOP"} and answer.startswith("Not limited to SHOP") and answer.split("\n\n")[1].startswith("**SHOP: "), (asked, answer)      # (0.19.1: said first)
    asked.clear()
    _then(monkeypatch, [{"tool": "find", "args": {"state": state}}], "what changed in production?")
    assert not asked.get("where")


def test_a_field_is_called_without_its_type():
    from supagent.light.reading import said_by

    assert [said_by(x) for x in ("RUN_DURATION_d", "APP_NAME_s", "DURATION_S", "wait_ms", "ERROR_CATEGORY", "START_dt", "load_s")] == [
        "run duration", "app name", "duration", "wait", "error category", "start", "load"]


def test_an_operation_is_not_asked_again_by_another_question():
    """Seen: "since when is it so long?", then "and yesterday?" and "who uses this pool the most?": "since when" three times."""
    from supagent.light import several
    from supagent.light.window import Window

    day = Window(dt.datetime(2026, 9, 23), dt.datetime(2026, 9, 24), "yesterday", True)
    last = {"plan": {"names": ["queue"], "asks": "since_when"}, "period": ["2026-09-24T00:00:00", "2026-09-25T00:00:00", "today", True]}
    assert several.follows(last, day, False, True, True).asks == ""
    assert several.follows(last, day, False, True, False).asks == "since_when" and several.follows(last, day, False, False, False).asks == ""
    last["plan"]["asks"] = "why"
    assert several.follows(last, day, False, True, True).asks == "why" and several.follows(last, day, False, False).asks == ""


# ---- a word that is not read is said, on the way without the LLM too
def test_the_servers_of_a_technology_are_not_all_the_servers_in_silence(servers, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "disk space of the oracle servers", quiet())
    assert "Not limited to \u201coracle\u201d" in answer and "Disk" in answer and agent.calls == 0, answer
    answer, _t, _a = _ask(monkeypatch, "oracle disk usage of srv-001", quiet())
    assert "Disk" in answer and "80%" in answer and "Oracle" in answer and "nothing measures it here (it is read from `oracledb_" in answer, answer
    answer, _t, _a = _ask(monkeypatch, "disk space of the servers", quiet())
    assert "Not limited" not in answer and "nothing measures" not in answer, answer


def test_whose_servers():
    from supagent.light import resources as R

    assert R.whose("disk space of the oracle servers", R._stems("disk space oracle servers"), False) == "oracle", (R._stems("oracle"), R.ENGINES["oracle"][1])
    assert R.whose("cpu des serveurs oracle", R._stems("cpu serveurs oracle"), False) == "oracle"
    assert R.whose("are the oracle servers up", R._stems("oracle servers up"), False) == "" and R.whose("disk of the servers", R._stems("disk servers"), False) == ""


def test_a_metric_without_a_name_is_named_by_its_words():
    from supagent.light import asking, proof

    card = asking.Card("S1", "metric", 1, "grid_queue_pending_tasks", 1, "")
    assert proof.plain((1, [], {"agg": "sum"}), card, False) == "grid queue pending tasks"
    card.name = "app_job_duration_seconds_bucket"
    assert proof.plain((1, [], {"agg": "avg"}), card, False) == "app job duration"


def test_a_list_or_a_table_told_in_one_line():
    from supagent.light import talk

    assert talk._result("- **Failed jobs**: **810**, usually 830\n- **Duration**: 5 min\n\nSource: jobs") == "**Failed jobs**: **810**, usually 830; **Duration**: 5 min"
    assert talk._result("| | Today | Change |\n|---|---|---|\n| failed jobs | 810 | -1.7% |\n| a | 1 | |\n| b | 2 | |\n| c | 3 | |\n\nSource: jobs") == "failed jobs: 810, -1.7%; a: 1; b: 2 \u2026"
    assert talk._result("Source: jobs") == ""
    assert talk._result("**All normal**: 3 figures read, none unusual. **Job duration p95**:\n\n- PARCEL: 4 min") == "**All normal**: 3 figures read, none unusual."


def test_a_figure_without_a_calculation_is_followed(data, monkeypatch):  # noqa: F811
    """Seen: "is that pool full?" read a metric by its name alone, then "since when?": AttributeError. One rule says what such a measure holds."""
    from supagent.light import measures

    assert measures.form_of("p95")["agg"] == "p95" and measures.form_of(None) == {"agg": None, "only": [], "part": []} and measures.form_of({"agg": "sum"}) == {"agg": "sum"}
    _t, first, _a = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=["STATUS=FAILED"])))
    state = first[0]["args"]["state"]
    state.update(measures=[[m[0], m[1], None] for m in state["measures"]], plan=None)
    answer, _t, _a = _ask(monkeypatch, "since when?", Talk(), earlier=[Said(first)])
    assert state["measures"] and "since" in answer and "| Day |" in answer, answer


@pytest.mark.parametrize("ex, french, said", [
    (AttributeError("'NoneType' object has no attribute 'get'"), False, ("the error is in the agent, not in your question", "AttributeError in ", "answer 7")),
    (KeyError("x"), True, ("l\u2019erreur est dans l\u2019agent", "KeyError")), (RuntimeError("connection refused"), False, ("I could not answer this now**: its server cannot be reached. Ask again",))])
def test_an_error_nobody_caught_is_told_as_a_person_reads_it(ex, french, said):
    from supagent.light import say

    try:
        raise ex
    except Exception as got:  # pylint: disable=broad-except
        text = say.crashed(got, french, 7)
    assert all(x in text for x in said) and "NoneType" not in text, text


def test_a_crash_in_the_chat_is_told_so(data, monkeypatch):  # noqa: F811
    from superset.extensions import db, security_manager

    from supagent import runner
    from supagent.light import agent as A
    from supagent.models import Conversation, Message

    monkeypatch.setattr(A.LightAgent, "ask", lambda self, q, h: {}["nothing"])
    c = Conversation(user_id=security_manager.find_user("admin").id, title="t")
    db.session.add(c)
    db.session.flush()
    db.session.add(Message(conversation_id=c.id, role="user", content="failed runs", status="done"))
    m = Message(conversation_id=c.id, role="assistant", content="", status="pending")
    db.session.add(m)
    db.session.commit()
    mid = m.id
    assert runner.run_answer(mid)
    m = db.session.get(Message, mid)
    assert m.status == "error" and f"answer {mid}, KeyError" in m.content and "not in your question" in m.content, m.content


@pytest.mark.parametrize("q, last, whole", [
    ("is that pool full?", {"first": ["SHOP"], "where": {"application": "SHOP"}, "measures": [[1, ["POOL"], {}]], "names": ["POOL_3", "POOL_5"]}, "is POOL_3 full?"),
    ("is that server full?", {"first": ["SHOP"], "where": {"application": "SHOP"}, "measures": [[1, ["POOL"], {}]], "names": ["POOL_3"]}, "is that server full?"),
    ("is this application slow?", {"first": ["SHOP"], "where": {"application": "SHOP"}, "measures": [[1, ["POOL"], {}]], "names": ["POOL_3"]}, "is SHOP slow?"),
    ("which one has the most failed jobs?", {"question": "top 3 servers by memory", "measures": [[1, ["node"], {}]], "names": ["srv-1", "srv-2", "srv-3", "srv-4"]}, "which servers has the most failed jobs of srv-1, srv-2 and srv-3?"),
    ("which one has the most failed jobs?", {"question": "memory by server", "measures": [[1, ["node"], {}]], "names": ["srv-1", "srv-2"]}, "which servers has the most failed jobs?")])
def test_a_pronoun_with_its_kind_is_a_thing_of_this_kind(app, q, last, whole):
    """Seen: "which pool?" of an application, then "is that pool full?": "is SHOP full?". And of the top 5, the one with the most failures was looked for among all the servers."""
    from supagent.light import talk

    got = talk.meant(q, last, True, lambda x: [])
    assert got.replace("which server ", "which servers ") == whole, got


def test_by_a_name_of_the_data_is_no_split(app, monkeypatch):
    """Seen: "any limit breached by RATES_EUR?": "it has no RATES_EUR to split by"."""
    from supagent.light import agent, finder

    ix = finder.Index()
    ix.values, ix.by_name = {"rates_eur": [("field", 1, "DESK", "limits", "RATES_EUR")], "region": [("field", 1, "KIND", "x", "region")]}, {"region": [1]}
    monkeypatch.setattr(finder, "index", lambda: ix)
    split = agent.LightAgent._split
    assert split("any limit breached by RATES_EUR?", []) == [] and split("limits by desk", []) == ["desk"] and split("orders by region", []) == ["region"]


def test_a_count_never_takes_the_name_of_a_state_the_data_do_not_say(data, monkeypatch):  # noqa: F811
    """Seen: "what about the pending ones?" after the failed jobs: "Pending failed: 810", the failed ones."""
    llm = Talk(form(source="S1", calculate="count", name="pending failed runs", only=["STATUS=FAILED"]), form(source="S1", calculate="count", name="pending failed runs", only=["STATUS=FAILED"]))
    answer, _t, _a = _ask(monkeypatch, "pending failed parcel runs yesterday", llm)
    assert "pending" in answer.split("Not limited to")[1].split("\n")[0] and answer.split("\n\n")[1].startswith("Failed runs"), answer
    again, _t, _a = _ask(monkeypatch, "pending failed parcel runs yesterday", llm)      # (the second one who asks reads the same)
    assert "**Not limited to" in again and again.split("\n\n")[1].startswith("Failed runs"), again


@pytest.mark.parametrize("q, whole", [
    ("show me the first one", "show me SHOP"), ("what runs on the first?", "what runs on SHOP?"), ("the second?", "STOCK?"), ("is the third one down?", "is PARCEL down?"), ("montre le premier", "montre SHOP"),
    ("pourquoi la deuxième est lente ?", "pourquoi STOCK est lente ?"), ("and the first server?", "and SHOP?"), ("the fifth one", "the fifth one"), ("the first time it failed?", "the first time it failed?"),
    ("the first two", "the first two"), ("which one will be full first?", "which one will be full first?"), ("the last one?", "the last one?"),
    ("compare the top two", "compare SHOP and STOCK"), ("latency of the first 3?", "latency of SHOP and STOCK and PARCEL?"), ("compare les deux premiers", "compare SHOP and STOCK"), ("the top two", "the top two"),
    ("compare the top 5", "compare the top 5"), ("compare the top two servers by cpu", "compare the top two servers by cpu"), ("duration of the first hour", "duration of the first hour")])
def test_the_first_of_a_list_is_its_name(app, q, whole):
    """Seen: "show me the first one" was right three times of four: the LLM wrote "the first application with problems"."""
    from supagent.light import talk

    names = ["SHOP", "STOCK", "PARCEL"]
    assert talk.of_the_list(q, names) == whole and talk.of_the_list(q, ["SHOP"]) == q and talk.of_the_list(q, []) == q


@pytest.mark.parametrize("q, label", [
    ("how long does it take normally?", "last 30 days"), ("how long does it usually take?", "last 30 days"), ("combien de temps ça prend d'habitude ?", "last 30 days"), ("what is the usual duration?", "last 30 days"),
    ("how many are there normally on Monday?", "Mon"), ("did it end normally?", ""), ("and normally?", "last 30 days"), ("et d'habitude ?", "last 30 days"), ("is that more than usual?", ""), ("is it the usual one?", ""), ("did it finish at the usual time?", ""), ("higher than usual today?", "today"), ("did it run normally again?", "")])
def test_what_is_usual_is_of_a_month(q, label):
    """Seen: "how long does it take normally?" was the duration of today, a day that was not over."""
    from supagent.light import window

    w = window.read(q, dt.datetime(2026, 9, 24, 23, 30))
    assert (w.label if w else "")[:len(label) or None] == label


def test_the_seven_days_that_were_read_are_the_period_of_what_follows(data, monkeypatch):  # noqa: F811
    """Seen: "which carrier is the worst?" read over 7 days as the last 24 hours have nothing, then "show me only that one": 0 in the last 24 hours."""
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" >= TIMESTAMP '{NOW - 2 * DAY}'")
    data.con.execute(f"DELETE FROM \"parcel-runs\" WHERE \"STATUS\" = 'FAILED' AND \"STARTED_AT\" < TIMESTAMP '{NOW - 7 * DAY}'")
    text, first, _a = _ask(monkeypatch, "failed parcel runs per robot", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED, by="ROBOT")))
    assert "Nothing in the last 24 hours" in text, text
    text, _t, _a = _then(monkeypatch, first, "only robot-1")
    assert "last 7 days" in text and "**0**" not in text, text


def test_words_that_say_nothing_after_any_answer_are_no_first_visit(data, monkeypatch):  # noqa: F811
    """Seen: "since when?" after what runs on a server (read on the map): the text of the first visit."""
    first = [{"tool": "find", "args": {"state": {"question": "what runs on srv-1?", "things": [{"node": "srv-1"}], "french": False}}}]
    text, _t, a = _then(monkeypatch, first, "since when?")
    assert "what runs on srv-1" in text and "How is production?" not in text and a.calls == 0, text


@pytest.mark.parametrize("q", ["split it by robot", "break it down by robot", "can you group them by robot?", "same but by robot", "breakdown by robot", "how much is that per robot?", "give me the same by robot",
                               "r\u00e9partis par robot", "ventile par robot", "d\u00e9taille \u00e7a par robot", "pareil par robot", "and now split that per robot please"])
def test_a_split_is_a_split_whatever_the_verb(data, monkeypatch, q):  # noqa: F811
    """Seen: "split it by channel" after the revenue: one time in two the number of records, as the LLM was asked."""
    first = _ask(monkeypatch, "failed parcel runs yesterday", Talk(form(source="S1", calculate="count", name="failed runs", only=FAILED)))[1]
    text, _t, a = _then(monkeypatch, first, q)
    assert a.calls == 0 and "robot-3" in text.split("\n")[0] and ("yesterday" in text or "m\u00eame p\u00e9riode" in text and "23/09" in text), text


def test_three_failures_of_what_never_fails_are_news(app):
    """Seen: "All normal: 2 figures read ... NIGHT_LOAD: 3, usually 0", of a panel of failed attempts."""
    from supagent.light.reading import Line, Reading, _settle

    def verdict(title, v, before, whole=None):
        r = Reading(system="superset", board="", board_title="", title=title)
        table = {"job": Line(name="NIGHT_LOAD", value=v), "other": Line(name="B", value=50.0), **{f"x{i}": Line(name=f"x{i}", value=9.0) for i in range(8)}}
        _settle(r, table, [{"other": 50.0, **{f"x{i}": 9.0 for i in range(8)}, **({"job": b} if b else {})} for b in before], lambda k: True, whole)
        return table["job"].verdict
    assert verdict("Failed attempts per job", 3.0, [0, 0, 0]) == "new" and verdict("Failed attempts per job", 2.0, [0, 0, 0]) == "normal"
    assert verdict("Orders per job", 3.0, [0, 0, 0]) == "normal" and verdict("Failed attempts per job", 3.0, [0, 2.0, 0]) == "normal"
    assert verdict("Failed attempts per job", 3.0, [0]) == ""      # (one week says nothing of what is usual)
