"""(0.16.1) The chat asks the data first: the CPU, the memory, the disk of a server from the metrics, without the LLM and without a
dashboard; a dashboard when the question asks for one. A follow-up is made whole by the questions before it. Invented names."""
from __future__ import annotations

import re
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Said, Talk, _ask, light  # noqa: F401

NODES = ("srv-001", "srv-002", "srv-003")
USE = {"node_cpu_seconds_total": .60, "node_memory_MemAvailable_bytes": .30, "node_filesystem_avail_bytes": .80, "node_load5": 2.0, "node_network_receive_bytes_total": 4096.0,
       "node_network_transmit_bytes_total": 1024.0}


class Nodes:
    """A played Prometheus of three servers: srv-002 uses more than srv-001, srv-003 more than both."""

    def __init__(self):
        self.asked, self.zone, self.client = [], NS(utc_ms=lambda d: int(d.timestamp() * 1000)), self

    def query(self, expr, ms):
        self.asked.append(expr)
        base = next(v for k, v in USE.items() if k in expr)
        want = re.search(r'node=~?"([^"]+)"', expr)
        some = [n for n in NODES if want is None or re.fullmatch(want.group(1).replace("\\\\", "\\"), n)]
        split = [x.strip() for x in m.group(1).split(",")] if (m := re.search(r"by \(([^)]+)\)", expr)) else []
        if "node" in split:
            return [NS(labels={"node": n}, points=[(ms, base + .05 * NODES.index(n))]) for n in some]
        if "mountpoint" in split:
            return [NS(labels={"mountpoint": p}, points=[(ms, base - d)]) for p, d in (("/data", 0), ("/", .5))]
        return [NS(labels={}, points=[(ms, base + .05 * NODES.index(some[0]) if some else base)])]

    query_range = lambda self, expr, a, b, step: self.query(expr, b)  # noqa: E731

    def close(self):
        pass


@pytest.fixture()
def servers(data, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.light import entities, finder
    from supagent.models import KObject

    made = []
    for m in (*USE, "node_memory_MemTotal_bytes", "node_filesystem_size_bytes"):
        made.append(KObject(source_id=data.source, kind="metric", name=m, metric_type="counter" if m.endswith("total") else "gauge", stats={"series": 3}))
        made.append(KObject(source_id=data.source, kind="label", parent=m, name="node", stats={"values": list(NODES), "cardinality": 3}))
        made.append(KObject(source_id=data.source, kind="label", parent=m, name="region", stats={"values": ["EAST", "WEST"], "cardinality": 2}))
    db.session.add_all(made)
    db.session.commit()
    ids = [o.id for o in made]
    prom = Nodes()
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: prom)
    finder._STATE.update(index=None, checked=0.0)
    entities.atlas(fresh=True) if "fresh" in entities.atlas.__code__.co_varnames else None
    data.prom = prom
    yield data
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)


@pytest.fixture()
def exporters(data, monkeypatch):  # noqa: F811
    """The same metrics as many platforms have them: no label `node`, the server is `instance`, with its domain and its port."""
    from superset.extensions import db

    from supagent import sources as tools
    from supagent.light import entities, finder
    from supagent.models import KObject

    whole = {n: f"{n}.lan.example:9100" for n in ("ab3web001", "ab3web002", "ab3web003")}

    class Instances(Nodes):
        def query(self, expr, ms):
            self.asked.append(expr)
            base, want = next(v for k, v in USE.items() if k in expr), re.search(r'instance(=~?)"([^"]+)"', expr)
            some = [v for v in whole.values() if want is None or (v == want.group(2) if want.group(1) == "=" else re.fullmatch(want.group(2).replace("\\\\", "\\"), v))]
            split = (m := re.search(r"by \(([^)]+)\)", expr)) and "instance" in m.group(1)
            return [NS(labels={"instance": v} if split else {}, points=[(ms, base + .05 * list(whole.values()).index(v))]) for v in some[:None if split else 1]]

        def label_values(self, label, metrics, a, b):
            return list(whole.values()) if label == "instance" else []

    made = []
    for m in (*USE, "node_memory_MemTotal_bytes", "node_filesystem_size_bytes"):
        made.append(KObject(source_id=data.source, kind="metric", name=m, metric_type="counter" if m.endswith("total") else "gauge", stats={"series": 3}))
        made.append(KObject(source_id=data.source, kind="label", parent=m, name="instance", stats={"values": list(whole.values()), "cardinality": 3}))
    db.session.add_all(made)
    db.session.commit()
    ids = [o.id for o in made]
    data.prom = Instances()
    monkeypatch.setattr(tools, "_promagg_connection", lambda d: data.prom)
    finder._STATE.update(index=None, checked=0.0)
    entities._STATE.update(atlas=None, checked=0.0)
    yield data
    db.session.rollback()
    db.session.query(KObject).filter(KObject.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()
    finder._STATE.update(index=None, checked=0.0)
    entities._STATE.update(atlas=None, checked=0.0)


@pytest.mark.parametrize("asked", ["ab3web002", "ab3web002.lan.example", "ab3web002.lan.example:9100", "AB3WEB002"])
def test_a_server_of_an_exporter_is_found_by_any_way_to_write_it(exporters, monkeypatch, asked):
    answer, trace, agent = _ask(monkeypatch, f"cpu usage of {asked}", quiet())
    assert steps(trace) == ["find", "read_metric"] and agent.calls == 0, answer
    assert "CPU usage" in answer and "**65%**" in answer and answer.startswith("CPU usage (ab3web002.lan.example), "), (answer, exporters.prom.asked[-1])


def test_two_servers_of_an_exporter_then_their_memory(exporters, monkeypatch):
    got = talk(monkeypatch, "cpu of ab3web001 and ab3web003", "and their memory?", "which one is higher?")
    for answer, *_t in got:
        assert "ab3web001" in answer and "ab3web003" in answer and "ab3web002" not in answer and ":9100" not in answer, (answer, exporters.prom.asked[-3:])
    assert "CPU" in got[0][0] and "Memory" in got[1][0]


def quiet():
    return Talk(RuntimeError("never asked"))


def steps(trace):
    return [t["tool"] for t in trace]


def talk(monkeypatch, *questions):
    """The questions of one chat, each with the answers before it: [(answer, steps, LLM calls)]."""
    out, said, history = [], [], []
    for q in questions:
        answer, trace, agent = _ask(monkeypatch, q, quiet(), earlier=list(said), history=list(history))
        said.append(Said(trace))
        history += [{"role": "user", "content": q}, {"role": "assistant", "content": answer}]
        out.append((answer, steps(trace), agent.calls))
    return out


# ---- a figure of a server
@pytest.mark.parametrize("q, has, metric", [
    ("cpu usage of srv-001", "**60%**", "node_cpu_seconds_total"), ("memory of srv-001", "**30%**", "node_memory_MemAvailable_bytes"), ("utilisation mémoire de srv-002", "**35%**", "node_memory_MemAvailable_bytes"),
    ("load of srv-001", "**2**", "node_load5"), ("network of srv-001", "4 KiB/s", "node_network_receive_bytes_total")])
def test_a_figure_of_a_server_is_asked_to_the_metrics(servers, monkeypatch, q, has, metric):
    answer, trace, agent = _ask(monkeypatch, q, quiet())
    assert has in answer and "srv-00" in answer, answer
    assert "read_metric" in steps(trace) and "read_dashboard" not in steps(trace) and agent.calls == 0
    assert any(metric in e and 'node=~"(?i:srv' in e for e in servers.prom.asked)


def test_the_disks_of_one_server_are_told_apart_and_the_free_space_is_what_is_left(servers, monkeypatch):
    answer, _t, agent = _ask(monkeypatch, "disk usage of srv-001", quiet())
    assert "/data" in answer and "80%" in answer and agent.calls == 0 and any("by (mountpoint)" in e and "tmpfs" in e for e in servers.prom.asked)
    answer, _t, _a = _ask(monkeypatch, "free disk space on srv-001", quiet())
    assert "srv-001" in answer                                # by mountpoint, and of whom is said too
    assert "Free disk space" in answer and any("(1 - (" in e or e.startswith("1 - (") for e in servers.prom.asked), servers.prom.asked[-1]


def test_every_server_is_a_table_with_the_highest_first(servers, monkeypatch):
    answer, trace, agent = _ask(monkeypatch, "cpu usage by server", quiet())
    assert "**srv-003** has the highest CPU usage" in answer and "| srv-001 |" in answer and agent.calls == 0 and "read_dashboard" not in steps(trace)


def test_a_dashboard_is_read_when_the_question_asks_for_one(servers, monkeypatch):
    _answer, trace, _a = _ask(monkeypatch, "show me the dashboard Warehouse robots", quiet())
    assert "read_dashboard" in steps(trace) and "read_metric" not in steps(trace)


def test_a_name_nobody_knows_is_said(servers, monkeypatch):
    answer, _t, _a = _ask(monkeypatch, "failed runs of ZZTOP yesterday", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    assert "**ZZTOP**: no source" in answer and "failed" in answer.lower() and "yesterday" in answer, answer


def test_a_source_that_gives_nothing_is_said_so(servers, monkeypatch):
    monkeypatch.setattr(servers.prom, "query", lambda expr, ms: [])
    monkeypatch.setattr(Nodes, "query_range", lambda self, expr, a, b, step: [])
    answer, _t, _a = _ask(monkeypatch, "cpu usage by server", quiet())
    assert answer.startswith("**No data**: CPU usage by server, last 24 hours") and "history" not in answer


def test_a_word_of_another_language_shows_the_value_it_means(data):  # noqa: F811
    """"Quel robot a le plus d'échecs ?": the status FAILED of the records is shown to the LLM, so the index is asked."""
    from supagent.light import asking, finder
    from supagent.light import form as form_

    q = "quel robot a le plus d'\u00e9checs hier ?"
    assert "FAILED" in next(c for c in asking.cards(q, finder.words_of(q), {data.source}, lambda d: True, least=.1) if c.kind == "index").text.split("; ")[0]
    assert "The same things in an index and in a counter (runs, failures, orders): the index." in form_.SYSTEM


# ---- the conversation
def test_what_a_question_leaves_out_is_in_the_ones_before(servers, monkeypatch):
    got = talk(monkeypatch, "cpu usage of srv-001", "and memory?", "and srv-002?", "yesterday?", "which one is higher?")
    assert all(calls == 0 and "read_dashboard" not in tools for _a, tools, calls in got), got
    texts = [a for a, _s, _c in got]
    assert "CPU" in texts[0] and "srv-001" in texts[0]
    assert "Memory" in texts[1] and "srv-001" in texts[1]
    assert "Memory" in texts[2] and "srv-002" in texts[2] and "srv-001" not in texts[2]
    assert "yesterday" in texts[3] and "srv-002" in texts[3]
    assert "srv-001" in texts[4] and "**srv-002**" in texts[4] and "srv-003" not in texts[4]


def test_split_after_one_server_is_of_every_server(servers, monkeypatch):
    got = talk(monkeypatch, "cpu usage of srv-001", "and by server?")
    assert "srv-003" in got[1][0] and got[1][2] == 0


def test_the_period_named_before_holds_for_a_question_the_llm_plans(servers, monkeypatch):
    first = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"]))
    answer, trace, _a = _ask(monkeypatch, "how many failed runs yesterday?", first)
    assert "yesterday" in answer
    then = Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"], by="ERROR_CATEGORY"))
    history = [{"role": "user", "content": "how many failed runs yesterday?"}, {"role": "assistant", "content": answer}]
    answer, _t, agent = _ask(monkeypatch, "what is the main error of them?", then, earlier=[Said(trace)], history=history)
    assert "ERROR_CATEGORY" in answer and "yesterday" in answer, answer
    if agent.calls:
        assert "how many failed runs yesterday?" in str(then.asked[0][0]) and "the last answer read: parcel-runs" in str(then.asked[0][0])


def test_what_did_i_ask_is_answered_from_the_chat(servers, monkeypatch):
    got = talk(monkeypatch, "cpu usage of srv-001", "and memory?", "what did I ask you first?", "what was my last question?", "what were my questions?")
    assert '"cpu usage of srv-001"' in got[2][0] and "what did I ask you first?" in got[3][0]
    assert "1. cpu usage of srv-001" in got[4][0] and "2. and memory?" in got[4][0]


# ---- the pieces
def test_the_words_of_a_figure_of_a_server():
    from supagent.light import finder, resources

    def about(q, thing=True, rest=()):
        return resources.about(finder.words_of(q), thing, rest)
    assert about("cpu usage") == (["cpu"], False) and about("free disk space") == (["disk"], True) and about("network traffic") == (["network in", "network out"], False)
    assert about("cpu errors of the jobs") is None and about("load", thing=False) is None and about("cpu", thing=False) == (["cpu"], False)


def test_the_formula_of_each_exporter_takes_the_conditions_and_the_split(ctx):
    from supagent.light import resources

    for key, r in resources.RESOURCES.items():
        for n, way in enumerate(r.ways):
            how = {"resource": key, "way": n, "free": False}
            expr, _unit, split = resources.written(how, ['node="srv-001"'], [], True)
            assert expr.count('node="srv-001"') == way.expr.count("{+") and "$" not in expr and "{+" not in expr, expr
            assert split == ([way.each] if way.each else [])
            expr, _unit, split = resources.written(how, [], ["node"], False)
            assert "by (node" in expr and split == ["node"] and "{, " not in expr and "{}" not in expr, expr
    assert resources.written({"resource": "memory", "way": 0, "free": True}, [], [], False)[0].startswith("1 - (1 - sum")


def test_the_conversation_told_in_short():
    from supagent.light import talk as T

    history = [{"role": "user", "content": "how many failed runs?"}, {"role": "assistant", "content": "**216**, usually 72."}, {"role": "user", "content": "per robot?"}, {"role": "assistant", "content": "robot-3 is first: 200."}]
    short = T.for_llm(history)
    assert "robot-3 is first" in short and "216" not in short and "how many failed runs?" in short      # an older answer's figure is never given again as the one of now
    assert T.for_form([], {}, "x") == "" and T.compared("which one is higher", {"things": []}, {}) is None
    assert T.asked_before("how many failed runs?", history, False) is None and "première question" in T.asked_before("quelle était ma première question ?", history, True)
    assert "first question in this chat" in T.asked_before("what did I ask?", [], False) and "Vos questions" in T.asked_before("quelles sont mes questions ?", history, True)
    assert T.subject(["higher", "memory"]) == ["memory"]


def test_two_servers_named_in_one_question_are_both_read(servers, monkeypatch):
    got = talk(monkeypatch, "cpu usage of srv-001 and srv-002", "which one is higher, srv-001 or srv-003?", "and their memory?")
    assert all(calls == 0 and "read_dashboard" not in tools for _a, tools, calls in got), got
    assert "srv-001" in got[0][0] and "srv-002" in got[0][0] and "srv-003" not in got[0][0]
    assert "CPU" in got[1][0] and "**srv-003**" in got[1][0] and "srv-001" in got[1][0] and "srv-002" not in got[1][0]
    assert "Memory" in got[2][0] and "srv-001" in got[2][0] and "srv-003" in got[2][0] and "srv-002" not in got[2][0]


def test_an_unknown_name_after_an_answer_is_said_never_answered_for_another(servers, monkeypatch):
    _a, trace, _g = _ask(monkeypatch, "how many failed runs yesterday?", Talk(form(source="S1", calculate="count", only=["STATUS=FAILED"])))
    history = [{"role": "user", "content": "how many failed runs yesterday?"}, {"role": "assistant", "content": "**150**"}]
    answer, _t, agent = _ask(monkeypatch, "and for ZZTOP?", quiet(), earlier=[Said(trace)], history=history)
    assert "ZZTOP" in answer and "150" not in answer and agent.calls == 0, answer
    answer, _t, agent = _ask(monkeypatch, "and for robot-3?", quiet(), earlier=[Said(trace), Said(_t)], history=history)      # the subject goes on
    assert "ROBOT = robot-3" in answer and "STATUS = FAILED" in answer and "yesterday" in answer and agent.calls == 0, answer
