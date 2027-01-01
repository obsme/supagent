"""0.21.0: what was asked is not dropped without a word: the disk of a follow-up, the last figure of a list, the period of a corrected question, whose memory it is."""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest


@pytest.mark.parametrize("q, only", [("and /data on srv-3.corp.example?", [["mountpoint", "=", ["/data"]]]), ("and /?", [["mountpoint", "=", ["/"]]]), ("et pour / ?", [["mountpoint", "=", ["/"]]]),
                                     ("and srv-4?", [["mountpoint", "=", ["/var"]]]), ("and yesterday?", [["mountpoint", "=", ["/var"]]])])
def test_the_disk_of_a_follow_up_takes_the_place_of_the_one_before(q, only):
    from supagent.light import resources

    how = {"agg": "resource", "resource": "disk", "way": 0, "only": [["mountpoint", "=", ["/var"]]]}
    assert resources.on_the_disk(q, how)["only"] == only and how["only"] == [["mountpoint", "=", ["/var"]]]      # (the answer before is not changed)
    assert resources.on_the_disk(q, {"agg": "resource", "resource": "cpu", "way": 0, "only": []})["only"] == [] and resources.on_the_disk(q, {"agg": "count", "only": []}) == {"agg": "count", "only": []}


@pytest.mark.parametrize("q, read", [("cpu memory disk down", {"cpu", "memory", "disk", "down"}), ("cpu memory disk", {"cpu", "memory", "disk"}), ("cpu", {"cpu"})])
def test_a_list_of_figures_of_a_server_is_not_cut(q, read):
    from supagent.light import finder, resources

    assert set(resources.about([finder.stem(w) for w in q.split()], True)[0]) == read


@pytest.mark.parametrize("q, before, whole", [
    ("sorry, failed transfers, not runs", "how many failed today?", "how many failed transfers today?"), ("oops, the transfers, not the runs", "runs yesterday?", "runs yesterday in the transfers?"),
    ("d\u00e9sol\u00e9, les transferts, pas les runs", "\u00e9checs hier ?", "\u00e9checs hier dans les transferts ?"), ("sorry, what is the cpu of srv-3?", "jobs today", ""), ("failed jobs, not killed", "jobs today", "")])
def test_sorry_this_not_that_is_a_correction(q, before, whole):
    from supagent.light import say, talk

    assert talk.corrected(q, before, say.is_french(q), lambda said: False) == whole


def test_a_figure_of_all_beside_a_figure_of_one_is_said(ctx, monkeypatch):
    """Seen: the timeouts of one job, and the memory of every server of another platform, side by side without a word."""
    from supagent.light import several

    names = {1: "grid_runs", 2: "node_memory_MemAvailable_bytes", 3: "shop_requests_total"}
    monkeypatch.setattr(several, "db", NS(session=NS(get=lambda model, ident: NS(name=names[ident]))))

    def of(ident, by=(), only=(), **how):
        return (ident, list(by), {"agg": "avg", "only": [list(c) for c in only], "part": [], **how})

    def said(measures, *called, **plan):
        return several.of_all_beside(measures, several.Plan(list(called), **plan))
    shop = of(1, only=[("APPLICATION", "=", ["SHOP"]), ("STATUS", "=", ["FAILED"])])
    assert said([shop, of(2)], "failed runs", "memory") == {1: ["SHOP"]}
    assert said([shop, of(2)], "failed runs", "total memory") == {} and said([shop, of(2, by=["instance"])], "failed runs", "memory") == {}      # (asked of all; of each server)
    assert said([shop, of(3)], "failed runs", "requests") == {}                                 # (its own name says SHOP)
    assert said([of(1, only=[("STATUS", "=", ["FAILED"])]), of(2)], "failed runs", "memory") == {}      # (a status is no thing)
    assert said([shop], "failed runs") == {} and said([shop, of(2)], "failed runs", "memory", formulas=[("a", "b")]) == {}


@pytest.mark.parametrize("name, by", [("srv-lon-*", "instance"), ("srv-lon-1", "")])
def test_a_group_of_servers_is_not_one_name(ctx, monkeypatch, name, by):
    """Seen: "cpu and memory of srv-lon-*" gave one average for all of them, because "by server" of one server is one line."""
    from supagent.light import agent, measures, several

    monkeypatch.setattr(measures, "field_of", lambda ident, k, v: ("instance", v))
    how = {"agg": "resource", "resource": "cpu", "only": [], "part": []}
    target = agent.Target(measures=[(1, ["server"], dict(how)), (2, ["server"], {**how, "resource": "memory"})], where={"server": name}, plan=several.Plan(["CPU usage", "Memory usage"], by=by or "instance"))
    agent.LightAgent._one_name(NS(), target)
    assert [m[1] for m in target.measures] == ([["server"]] * 2 if by else [[], []]) and target.plan.by == by


def test_the_servers_that_are_down_are_said_first():
    from supagent.light import say
    from supagent.light.reading import Line, Reading

    def of(**last):
        r = Reading("metric", "", "", "x")
        r.lines = [Line(k, 0.9, last=v) for k, v in last.items()]
        r.every = {k: 0.9 for k in last}
        return r
    cpu, down = (1, ["server"], {"agg": "resource", "resource": "cpu"}), (2, ["server"], {"agg": "resource", "resource": "down"})
    assert say.who_is_down([of(web=0.0), of(web=0.0, db=1.0, app=1.0)], [cpu, down], False) == "**web** is down now (1 of 3).\n\n"
    assert say.who_is_down([of(web=0.0, db=0.0)], [down], True).startswith("**web, db** ne r\u00e9pondent plus (2 sur 2)")
    assert say.who_is_down([of(web=0.0), of(web=1.0)], [cpu, down], False) == "" == say.who_is_down([of(web=0.0)], [cpu], False)


@pytest.mark.parametrize("q, one", [("cpu and memory by server", True), ("which servers are full?", False), ("is any server too busy?", False)])
def test_several_figures_of_the_servers_are_one_table_without_a_limit(ctx, monkeypatch, q, one):
    """"Which servers are full?" is answered by those that are, not by a table of 200 servers (seen in the replay of the older questions)."""
    from supagent.light import agent, asking

    a = agent.LightAgent.__new__(agent.LightAgent)
    a.__dict__.update(french=False, now=__import__("datetime").datetime(2026, 3, 2), question=q, _form_notes=[], window=None)
    two = [(n, ["instance"], {"agg": "resource", "resource": k, "way": 0, "only": [], "part": [], "title": k}) for n, k in enumerate(("cpu", "memory"))]
    for name, value in (("sources", lambda: {1}), ("_split", lambda *x: ["server"]), ("_ways", lambda *x: two), ("_undated", lambda *x: None), ("_made", lambda t: t), ("_precise", lambda *x: [])):
        monkeypatch.setattr(a, name, value, raising=False)
    monkeypatch.setattr(agent, "setting", lambda name, default=None: default)
    words = [w for w in agent.finder.words_of(agent.norm(q)) if not w.isdigit()]
    target = a._figures(q, words, {}, None, {})
    assert (target.plan is not None) is one and (one or asking.limits_said(q) or asking.meant_limit(q, "percentunit"))


def test_a_path_after_another_figure_is_its_disk():
    """Seen on the page: "cpu of srv-3", then "and /data?" gave the CPU again."""
    from supagent.light import resources

    def after(q, *keys):
        return resources.and_its_disk(q, {"measures": [(1, [], {"resource": k, "way": 0}) for k in keys]})
    assert after("and /data?", "cpu") == "and disk /data?" and after("and /data on srv-4?", "cpu", "memory") == "and disk /data on srv-4?" and after("and D:?", "cpu") == "and disk D:?"
    assert after("/data on srv-4 yesterday", "cpu") == "disk /data on srv-4 yesterday" and after("et /data sur srv-4 hier ?", "cpu") == "et disk /data sur srv-4 hier ?"
    for own in ("failed requests on /api/orders yesterday?", "errors of /api/orders?", "how many calls to /api/orders?", "is /data/export slow?", "http requests by path for /login"):      # (it has its own subject)
        assert after(own, "cpu") == "", own
    assert after("and /data?", "disk") == after("and yesterday?", "cpu") == after("and the memory of /data?", "cpu") == after("and /data?") == ""


def test_the_names_and_the_lists_of_an_answer_are_drawn_as_they_are_written():
    """Seen on the page: srv-lon-* lost its star when it was written twice, and what a metric is split by stood beside it, not under it."""
    import markdown

    from supagent.export import list_breaks

    def drawn(text):
        return markdown.markdown(list_breaks(text), extensions=["tables", "fenced_code", "sane_lists"])
    assert drawn("CPU by instance, srv-lon-* (A), memory by instance, srv-lon-* (A)").count("srv-lon-*") == 2 and "<em>" not in drawn("*-lon-* and *-lon-*")
    assert "<strong>srv-lon-*</strong>" in drawn("**srv-lon-***: two") and drawn("*Read as: cpu of srv-3?*") == "<p><em>Read as: cpu of srv-3?</em></p>" and "<strong>a-b</strong>" in drawn("**a-b** c")
    assert "<code>srv-*</code>" in drawn("`srv-*` and x") and "srv-lon-*" in drawn("| Server |\n|---|\n| srv-lon-* |")
    nested = drawn("It has:\n\n- **depth** (a level)\n  - split by: queue\n- **wait**")
    assert nested.count("<ul>") == 2 and nested.index("split by") < nested.index("</ul>") < nested.index("wait")
