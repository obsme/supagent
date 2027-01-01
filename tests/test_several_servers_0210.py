"""0.21.0: several names in one question are all kept: by the figure that says whether they answer, and when the LLM makes a line for each server and forgets which ones."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace as NS

import pytest

from tests.test_asking_0150 import cards_of, data, form  # noqa: F401
from tests.test_light_mode import NOW, Said, Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q", ["failed runs of robot-1, robot-3 today", "failed runs of robot-1 and robot-3 today", "failed runs by robot of robot-1, robot-3 today"])
@pytest.mark.parametrize("only", [["STATUS=FAILED"], ["STATUS=FAILED", "ROBOT=robot-1"], ["STATUS=FAILED", "ROBOT=robot-1|robot-3"]])
def test_the_names_that_the_llm_forgot_are_put_back(data, monkeypatch, q, only):  # noqa: F811
    """Seen: "failed runs of srv-lon-001, srv-lon-002 yesterday" listed every server, and srv-lon-003 first."""
    said = form(name="failed runs", source="S1", calculate="count", only=only, by="ROBOT")
    answer, _t, agent = _ask(monkeypatch, q, Talk(said, said))
    names = {x.name for r in agent.readings for x in r.lines}
    assert names and names <= {"robot-1", "robot-3"} and "robot-2" not in answer, (answer, names)


def test_all_the_servers_are_up_or_which_one_is_not(ctx, monkeypatch):
    """Seen: "are srv-1 and srv-2 up?" said of the first one alone that it answers."""
    from supagent.light import agent as A

    a = A.LightAgent.__new__(A.LightAgent)
    a.last, a.now, a.french, a._follows = {}, NOW, False, False
    places = {n: [("label", 1, "instance", "up", n)] for n in ("srv-1", "srv-2")}
    asked = []
    monkeypatch.setattr(a, "_ways", lambda got, where, by, first=(): asked.append((got, where)) or [(7, [], {"agg": "avg", "only": [], "part": [], "resource": "down", "title": "Servers that answer"})], raising=False)
    monkeypatch.setattr(a, "_made", lambda t: t, raising=False)
    monkeypatch.setattr(a, "_split", lambda q, named: [], raising=False)
    t = a._carried("are srv-1 and srv-2 up?", "are srv-1 and srv-2 up?", {}, ["up"], {"instance": "srv-1"}, None, True, places)
    assert asked[0][0] == (["down"], False) and t.measures == [(7, ["instance"], {"agg": "avg", "only": [], "part": [], "resource": "down", "title": "Servers that answer", "among": {"instance": ["srv-1", "srv-2"]}})]
    assert a._carried("are SHOP and STOCK up?", "are shop and stock up?", {}, ["up"], {"APPLICATION": "SHOP"}, None, True, {n: [("field", 1, "APPLICATION", "runs", n)] for n in ("SHOP", "STOCK")}) is None


@pytest.mark.parametrize("names, words, kept", [
    (["CPU usage", "runs", "cpu busy cores"], ["run", "cpu"], ["CPU usage", "runs"]), (["CPU usage", "runs", "cpu tasks"], ["run", "cpu", "task"], ["CPU usage", "runs", "cpu tasks"]),
    (["CPU usage", "runs", "grid load"], ["run", "cpu", "grid"], ["CPU usage", "runs", "grid load"])])
def test_a_known_figure_is_not_read_twice(ctx, names, words, kept):
    from supagent.light import several as V

    how = {"agg": "avg", "only": [], "part": []}
    got = ([((1, [], {**how, "resource": "cpu"}), None), ((2, [], how), NS(kind="index")), ((3, [], how), NS(kind="metric"))], V.Plan(list(names)), [])
    measures, plan, _lost = V._once_each(got, words)
    assert plan.names == kept and [m[0] for m, _c in measures] == [1, 2, 3][:len(kept)]


def test_the_cpu_beside_the_runs_is_of_the_same_server(ctx, monkeypatch):
    """Seen: "runs and cpu of srv-1 yesterday": the runs of srv-1, and the CPU of every server."""
    from supagent.light import agent as A

    a = A.LightAgent.__new__(A.LightAgent)
    a.french = False
    places = {"srv-1": [("label", 1, "instance", "up", "srv-1"), ("field", 2, "HOST", "runs", "srv-1")]}
    runs, cpu = (2, [], {"agg": "count", "only": [["HOST", "=", ["SRV-1.EXAMPLE"]]], "part": []}), (1, [], {"agg": "avg", "only": [], "part": [], "resource": "cpu"})
    assert a._not_held([runs, cpu], "runs and cpu of srv-1", places) == {"instance": "srv-1"} and a._not_held([runs], "runs of srv-1", places) == {}
    assert a._not_held([runs, (1, ["instance"], cpu[2])], "runs of srv-1 and cpu by server", places) == {}
    star = {"srv-*": [("label", 1, "instance", "up", "srv-*"), ("field", 2, "HOST", "runs", "srv-*")]}
    each = (1, ["instance"], cpu[2])
    assert a._not_held([(2, ["HOST"], {**runs[2], "only": [["HOST", "=", ["srv-*"]]]}), each], "runs and cpu of srv-*", star) == {"instance": "srv-*"}
    assert a._not_held([(2, [], {**runs[2], "only": [["HOST", "=", ["srv-*"]]]})], "runs of srv-*", star) == {}


def test_the_llm_sees_one_name_of_a_long_list():
    """Seen: "failed runs of srv-(lon|par)-0\\d\\d", 14 names, was read in the incidents."""
    from supagent.light import written

    names = [f"srv-lon-{n:03d}" for n in range(1, 15)]
    assert written.one_of_many(f"failed runs of {', '.join(names)} yesterday", names) == "failed runs of srv-lon-001 yesterday"
    assert written.one_of_many(f"failed runs of {', '.join(names[:-1])} and {names[-1]} yesterday, by job", names) == "failed runs of srv-lon-001 yesterday, by job"
    assert written.one_of_many('runs where HOST=~"' + "|".join(names) + '"', names) == 'runs where HOST=~"srv-lon-001"'
    few = f"runs of {', '.join(names[:6])}"
    assert written.one_of_many(few, names[:6]) == few and written.one_of_many("runs yesterday", names) == "runs yesterday"


@pytest.mark.parametrize("only, got", [([["HOST", "=", ["SRV-1.EXAMPLE"]], ["STATUS", "=", ["FAILED"]]], [["STATUS", "=", ["FAILED"]], ["HOST", "=", ["SRV-1.EXAMPLE", "SRV-2.EXAMPLE"]]]), ([["STATUS", "=", ["FAILED"]]], None),
                                       ([["HOST", "=", ["srv-1", "srv-2"]]], [["HOST", "=", ["srv-1", "srv-2"]]])])
def test_a_figure_that_the_llm_limited_to_one_of_them(ctx, monkeypatch, only, got):
    from supagent.light import agent as A
    from supagent.light import measures as M

    monkeypatch.setattr(M, "field_of", lambda ident, k, v: ("HOST", f"{v.upper()}.EXAMPLE"))
    how = A.LightAgent._all_of((1, [], {"agg": "count", "only": only}), "instance", ["srv-1", "srv-2"])
    assert (how and how["only"]) == got
    how = A.LightAgent._all_of((1, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": [["HOST", "=", ["SRV-1.EXAMPLE"]]]}), "instance", ["srv-1", "srv-2"])
    assert how["only"] == [["STATUS", "=", ["FAILED"]], ["HOST", "=", ["SRV-1.EXAMPLE", "SRV-2.EXAMPLE"]]] and how["part"] == []      # (the thing that was asked is kept apart)


def test_a_long_list_and_the_llm_that_says_one_of_them(data, monkeypatch):  # noqa: F811
    """Fourteen names, of which the LLM is shown one: the figure is of all of them, a line for each."""
    from supagent.light import written

    monkeypatch.setattr(written, "FEW", 1)
    said = form(name="failed runs", source="S1", calculate="count", only=["STATUS=FAILED", "ROBOT=robot-1"])
    talk_ = Talk(said, said)
    answer, _t, agent = _ask(monkeypatch, "failed runs of robot-1, robot-2, robot-3 today", talk_)
    names = {x.name for r in agent.readings for x in r.lines}
    assert names == {"robot-1", "robot-2", "robot-3"}, (answer, names)


@pytest.mark.parametrize("fields, compute, titles", [
    (("ROBOT=robot-1", "ROBOT=robot-3"), [], ["documents in parcel-runs where ROBOT = robot-1", "documents in parcel-runs where ROBOT = robot-3"]),
    (("ROBOT=robot-1", "ROBOT=robot-3;STATUS=FAILED"), [], ["documents in parcel-runs where ROBOT = robot-1", "documents in parcel-runs where ROBOT = robot-3 and STATUS = FAILED"])])
def test_two_figures_of_two_names_stay_of_their_own(data, monkeypatch, fields, compute, titles):  # noqa: F811
    """Seen: "runs of srv-1 and srv-2 yesterday", two figures of the LLM: each one was made of both, and both said 52."""
    from supagent.light import agent as A

    said = form()
    said["tool_calls"][0]["function"]["arguments"] = json.dumps({"asks": "figures", "by": "", "compute": compute, "figures": [
        {"name": ("failed " if "FAILED" in f else "") + f"runs {f[6:13]}", "source": "S1", "calculate": "count", "field": "", "only": f.split(";")} for f in fields]})
    monkeypatch.setattr(A.LightAgent, "_several", lambda self, places: {"ROBOT": ["robot-1", "robot-3"]})      # (they are servers)
    q = "parcel runs of robot-1 and failed runs of robot-3 today" if "FAILED" in fields[1] else "parcel runs of robot-1 and robot-3 today"
    answer, _t, agent = _ask(monkeypatch, q, Talk(said, said))
    assert sorted(re.sub(r"where (STATUS = FAILED) and (ROBOT = robot-3)", r"where \2 and \1", r.title) for r in agent.readings) == titles, (answer, [r.title for r in agent.readings])
    assert "nothing in it says" not in answer, answer


def test_figures_that_are_compared_stay_two(app):
    from supagent.light import several as V

    def one(n):
        return (1, [], {"agg": "count", "only": [["STATUS", "=", ["FAILED"]]], "part": [["HOST", "=", [f"{n.upper()}.EXAMPLE"]]]})

    names = ["srv-1", "srv-2"]
    plan = V.Plan(["runs srv-1", "runs of srv-2"], "", [("difference", "A - B")])
    assert len(V.one_for_each([one("srv-1"), one("srv-2")], plan, names)[0]) == 2 and len(plan.names) == 2
    plan = V.Plan(["runs srv-1", "runs of srv-2", "cpu"])
    got, whose = V.one_for_each([one("srv-1"), one("srv-2"), (2, [], {"agg": "avg", "resource": "cpu"})], plan, names)
    assert plan.names == ["runs", "cpu"] and whose == [{"srv-1", "srv-2"}, set()] and [m[0] for m in got] == [1, 2]


def test_a_long_list_is_shortened_for_the_llm_only(data, monkeypatch):  # noqa: F811
    """The LLM reads one name of the list; the question back, what is kept and what is read are of all of them."""
    from supagent.light import agent as A
    from supagent.light import known, written
    from supagent.light import several as V

    monkeypatch.setattr(written, "FEW", 1)
    q, read, asked_back, kept = "parcel runs of robot-1, robot-3 today", [], [], []
    fill, which = V.fill, A.LightAgent._which_source
    monkeypatch.setattr(V, "fill", lambda llm, q_, *a, **k: (read.append(q_), fill(llm, q_, *a, **k))[1])
    monkeypatch.setattr(A.LightAgent, "_which_source", lambda self, q_, *a, **k: (asked_back.append(q_), which(self, q_, *a, **k))[1])
    monkeypatch.setattr(A.LightAgent, "_several", lambda self, places: {"ROBOT": ["robot-1", "robot-3"]})
    monkeypatch.setattr(known, "keep", lambda text, *a, **k: kept.append(text))
    said = form(name="runs", source="S1", calculate="count", only=["ROBOT=robot-1"])
    answer, _t, agent = _ask(monkeypatch, q, Talk(said, said))
    assert read and all("robot-1" in x and "robot-3" not in x for x in read), read
    assert asked_back and all("robot-1" in x and "robot-3" in x for x in asked_back), asked_back
    assert not kept and "robot-3" in str([(r.title, r.lines) for r in agent.readings]).lower(), (kept, answer)


def test_a_line_for_each_server_is_of_this_question_alone(app):
    from supagent.light import agent as A

    assert A.LightAgent._named_in([(1, ["HOST"], {"agg": "count", "only": [], "among": {"HOST": ["SRV-1*"]}})], {}, "runs of {host}")
    assert not A.LightAgent._named_in([(1, ["REGION"], {"agg": "count", "only": []})], {}, "runs of {host}")
