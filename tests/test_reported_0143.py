"""What the first day on a real platform showed (0.14.3): answers 15 s late, a repository cut to one file, documents that the
learning never read, a server's name cut in two, a question about the method taken for the name of a metric, an empty dashboard
that did not say why, identifiers shown as servers. Every test runs with the settings as they are installed."""
from __future__ import annotations

import datetime as dt
import json

import pytest

from test_docs_0961 import SECRET, Repo, _doc, env, servers  # noqa: F401
from test_light_mode import Said, Talk, _ask, light  # noqa: F401
from test_superset_values import DAY, NOW, lab, read  # noqa: F401
from test_map_0140 import acting, world  # noqa: F401

FILES = {"README.md": "# Deploy", "inventory/prod/hosts": "[shop]\nabcd3shopw01.lan.example ansible_user=x\nabcd3shopw02\n\n[shop_db]\nabcd3shopdb1\n\n[web:children]\nshop\n",
         "group_vars/shop.yml": "app: shop\n", "site.yml": "- hosts: shop\n  roles: [web]\n", "roles/web/tasks/main.yml": "- name: install\n  package: {name: nginx}\n"}


# ---- the documents
def test_a_repository_is_read_whole_when_a_wiki_gives_one_page(env, servers):  # noqa: F811
    from supagent.knowledge import docs as D

    env["docs.single_page"] = True
    s = servers(Repo(FILES, "c1").route)
    d = _doc(f"{s.base}/bb/projects/OPS/repos/app/browse", max_pages=1, auth={"type": "bearer", "files": "code"}, secret=SECRET)
    assert D.refresh(d)["status"] == "ok" and {p["path"] for p in d.pages} == set(FILES)
    assert D._max_pages(_doc("https://wiki.example.com/x", max_pages=40)) == 1
    env["docs.repo_files"] = 2
    d2 = _doc(f"{s.base}/bb/projects/OPS/repos/app/browse", max_pages=1, auth={"type": "bearer", "files": "code"}, secret=SECRET)
    assert D.refresh(d2)["pages"] == 2


def test_the_learning_reads_the_documents_and_says_each(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.light import learning as L
    from supagent.models import Doc

    now = dt.datetime.utcnow()
    db.session.query(Doc).filter(Doc.kind == "url").delete()
    db.session.add_all([Doc(id=770, kind="url", url="https://wiki.example.com/pay", title="Payments runbook", enabled=True, status="ok", fetched_at=now, refresh_days=7),
                        Doc(id=771, kind="url", url="https://git.example.com/projects/OPS/repos/app/browse", title="OPS/app", enabled=True, status="ok", fetched_at=now, refresh_days=7)])
    db.session.commit()
    got = []
    monkeypatch.setattr(D, "refresh", lambda d: got.append(d.id) or {"id": d.id, "status": "ok" if d.id == 770 else "error", "pages": 3, "skipped": 0, "changed": True, "error": None if d.id == 770 else "HTTP 401"})
    out = L.documents(True, 60)
    assert got == [770, 771] and out["read"] == 1 and out["files"] == 3 and out["errors"] == 1 and "OPS/app: HTTP 401" in out["last_error"]
    got.clear()
    assert L.documents(False, 60).get("read", 0) == 0 and not got                       # a daily run: those due only


# ---- a name
def test_a_servers_name_is_never_cut_in_two(light):  # noqa: F811
    from superset.extensions import db

    from supagent.light import pages as P
    from supagent.models import Chunk, Doc

    assert P.names_in("abcd3apxyz002?") == ["abcd3apxyz002"] and P.names_in("SRV-003, POOL12 and PRICE_REQUEST2") == ["SRV-003", "POOL12", "PRICE_REQUEST2"]
    db.session.add(Doc(id=770, kind="url", url="https://git.example.com/x", title="OPS/scripts", enabled=True, content="x", status="ok"))
    db.session.add(Chunk(ref="doc:770#0", kind="doc", scope="team", title="OPS/scripts", text="Deploy scripts\nssh abcd3qqqqq017 then run deploy.sh\nssh abcd3apxyz0021"))
    db.session.commit()
    assert not P.find(["abcd3apxyz002"], []) and not P.find(["abcd3"], []) and P.find(["abcd3qqqqq017"], [])


def test_a_server_nobody_names_is_said_unknown_without_the_llm(light, monkeypatch):  # noqa: F811
    from supagent.light import agent as A

    monkeypatch.setattr(A, "known_names", lambda *a: ["abcd3apxyz001", "abcd3apxyz003", "efgh9web01"])
    llm = Talk("never asked")
    answer, _t, _a = _ask(monkeypatch, "abcd3apxyz002?", llm)
    assert not llm.asked and "abcd3apxyz002" in answer and "abcd3apxyz001" in answer and "efgh9web01" not in answer and "TEAM PAGES" not in answer
    assert "no dashboard" in answer.lower()


def test_the_label_of_the_prompt_never_reaches_the_answer(light, monkeypatch):  # noqa: F811
    from supagent.light import agent as A

    for label in ("TEAM PAGES", "TEAM DOCUMENTS"):
        assert A.tidy(f"abcd3 is not listed in the {label}. No data available.") == "abcd3 is not listed in the team's documents. No data available."
        assert "les documents de l'équipe" in A.tidy(f"abcd3 n'est pas dans les {label}.", True)


# ---- the inventory of a repository
@pytest.fixture()
def inventory(light, env, servers):  # noqa: F811
    from supagent.knowledge import docs as D
    from supagent.light import inventory as I

    s = servers(Repo(FILES, "c1").route)
    d = _doc(f"{s.base}/bb/projects/OPS/repos/app/browse", max_pages=1, title="OPS/app", auth={"type": "bearer", "files": "code"}, secret=SECRET)
    D.refresh(d)
    I._STATE.clear()
    yield I
    I._STATE.clear()


def test_the_servers_and_the_groups_of_an_ansible_inventory(inventory, monkeypatch):
    got = inventory.known()
    assert set(got.hosts) == {"abcd3shopw01", "abcd3shopw02", "abcd3shopdb1"} and got.hosts["abcd3shopw01"].groups == ["shop", "web"]
    llm = Talk("never asked")
    answer, _t, _a = _ask(monkeypatch, "abcd3shopw02?", llm)
    assert not llm.asked and "shop" in answer and "inventory/prod/hosts" in answer and "OPS/app" in answer


def test_a_server_without_figures_is_told_from_git(inventory, monkeypatch):
    """(0.14.4) Every panel empty: the inventory still knows it."""
    from supagent.light import pages
    from supagent.light import window as W
    from supagent.light.agent import Target
    from supagent.light.reading import Reading

    llm = Talk("never asked")
    _a, _t, agent = _ask(monkeypatch, "abcd3shopw02?", llm)
    empty = [Reading(system="superset", board="1", board_title="Hosts", title=t, status="empty", reason="no data in this period") for t in ("CPU", "Memory")]
    monkeypatch.setattr(pages, "find", lambda names, words, *a: [])
    target = Target(where={"server": "abcd3shopw01"}, window=W.default(NOW))
    out = agent._answer("abcd3shopw01?", [], target, list(empty))
    assert "No data in this period" in out and "in the groups shop, web" in out and "inventory/prod/hosts" in out and not llm.asked
    target.where = {"server": "zq-unknown-1"}
    assert "inventory" not in agent._answer("zq-unknown-1?", [], target, list(empty))


# ---- the method
@pytest.mark.parametrize("q", ["how you get the usual number to compare with ?", "How do you calculate the usual value?", "what is normal for you?", "compared to what?",
                               "comment tu calcules la valeur habituelle ?", "what does usually mean?", "where does this number come from?"])
def test_a_question_on_the_method_is_answered_from_what_was_done(light, monkeypatch, q):  # noqa: F811
    _answer, trace, _a = _ask(monkeypatch, "How is production?")
    llm = Talk("never asked")
    answer, _t, agent = _ask(monkeypatch, q, llm, earlier=[Said(trace)])
    assert not llm.asked and not agent.read and "median" in answer.replace("médiane", "median") and "Payment errors" in answer and "dashboard or metric for" not in answer


def test_the_method_is_not_taken_for_other_questions(light, monkeypatch):  # noqa: F811
    for q in ("How is production?", "orders per hour usual?", "is the queue length normal?"):
        assert _ask(monkeypatch, q)[2].read, q


def test_a_sentence_after_an_answer_is_about_it_not_a_list_of_metrics(light, monkeypatch):  # noqa: F811
    _answer, trace, _a = _ask(monkeypatch, "How is production?")
    llm = Talk("CARDPAY had the most errors, 31.4% at 04:15.")
    answer, _t, agent = _ask(monkeypatch, "could you tell somebody new here who should be worried first", llm, earlier=[Said(trace)])
    assert agent.read and "I found nothing" not in answer and "31.4%" in answer


# ---- a dashboard without data in the last hours
def test_an_empty_chart_is_read_by_its_own_time_column_and_period(read, lab):  # noqa: F811
    from superset.extensions import db
    from superset.models.slice import Slice

    ids, base = lab
    base.execute("create table if not exists delays (loaded timestamp, position timestamp, team text)")
    base.execute("delete from delays")
    base.executemany("insert into delays values (?, ?, ?)", [("2019-01-01 00:00:00", f"{NOW - k * DAY - dt.timedelta(hours=2):%Y-%m-%d %H:%M:%S}", "blue") for k in range(30)])
    base.commit()
    from superset.connectors.sqla.models import SqlaTable, SqlMetric, TableColumn

    ds = SqlaTable(table_name="delays", database_id=ids["base"], main_dttm_col="loaded", columns=[
        TableColumn(column_name="loaded", is_dttm=True, type="TIMESTAMP"), TableColumn(column_name="position", is_dttm=True, type="TIMESTAMP"), TableColumn(column_name="team", type="VARCHAR")], metrics=[SqlMetric(metric_name="count", expression="COUNT(*)")])
    db.session.add(ds)
    db.session.flush()
    own = {"clause": "WHERE", "expressionType": "SIMPLE", "operator": "TEMPORAL_RANGE", "subject": "position", "comparator": "Last month"}
    a = Slice(slice_name="By team", viz_type="pie", datasource_id=ds.id, datasource_type="table", params=json.dumps({"metric": "count", "groupby": ["team"], "adhoc_filters": [own]}))
    b = Slice(slice_name="All loads", viz_type="pie", datasource_id=ds.id, datasource_type="table", params=json.dumps({"metric": "count", "groupby": ["team"], "time_range": "No filter"}))
    db.session.add_all([a, b])
    db.session.commit()
    ds_id, one, other = ds.id, str(a.id), str(b.id)
    try:
        r = read(one)                                                               # its records are dated by "position"
        assert r.status == "ok" and [(x.name, x.value) for x in r.lines] == [("blue", 1.0)] and r.compared and not r.own
        base.execute("update delays set position = '2020-05-05 00:00:00'")
        base.commit()
        r = read(other, back=True)                                                    # nothing recent: what the dashboard shows
        assert [(x.name, x.value) for x in r.lines] == [("blue", 30.0)] and r.own and r.state == "normal" and not r.compared
        r = read(other)                                                               # the state of production: nothing new, and why
        assert r.status in ("quiet", "empty") and "loaded" in r.reason and "5 weeks" in r.reason
        assert read(other, named=True, back=True).status in ("quiet", "empty")       # a period asked is never replaced
    finally:
        for model, x in ((Slice, int(one)), (Slice, int(other)), (SqlaTable, ds_id)):
            db.session.delete(db.session.get(model, x))
        db.session.commit()


def test_a_moment_however_a_database_writes_it():
    from supagent.light.reading import _moment

    want = dt.datetime(2026, 9, 24, 21, 30)
    ms = int(want.replace(tzinfo=dt.timezone.utc).timestamp() * 1000)
    for v in (ms, ms / 1000, ms * 1000, str(ms), "2026-09-24T21:30:00.0Z", "2026-09-24 21:30:00", "2026-09-24T21:30:00.12+0000", "Thu, 24 Sep 2026 21:30:00 GMT"):
        got = _moment(v)
        assert got is not None and got.replace(microsecond=0) == want, v
    assert _moment("20260924") == dt.datetime(2026, 9, 24) and _moment("soon") is None and _moment(None) is None and _moment(True) is None


def test_the_weeks_before_are_looked_at_once_for_a_dataset(monkeypatch):
    from supagent.light import reading as R
    from supagent.light.window import Window

    s, asked = R.Shared(Window(NOW - DAY, NOW, "last 24 hours", False), NOW), []
    for _ in range(9):
        assert s.once(("had", 1, "ts", 1), lambda: asked.append(1) or False) is False
    assert len(asked) == 1


# ---- the names of the map: what each one is
def _held(**kinds):
    """{name: {(kind, source, label)}} from Servers__instance=[...]: the label after the kind, one source for each entry."""
    out = {}
    for n, (key, names) in enumerate(kinds.items()):
        kind, label = key.split("__")
        for v in names:
            out.setdefault(v, set()).add((kind, n, label))
    return out


@pytest.fixture()
def know(ctx, monkeypatch):
    from supagent.light import sorting as S

    def do(git=None, texts=None):
        told = S.Told("x", {k: (v, "OPS/app: hosts") for k, v in (git or {}).items()}, {k: S.Counter(v) for k, v in (texts or {}).items()})
        monkeypatch.setattr(S, "told", lambda: told)
        return S
    return do


@pytest.mark.parametrize("names", [[f"abcd9lin10{n:04d}" for n in range(30)], [f"web-paris-{n:02d}" for n in range(30)], [f"NODE{n:03d}X".lower() for n in range(30)]])
def test_whatever_their_names_the_servers_are_told_from_the_rest(know, names):
    """Three ways to name servers that nothing in the code knows: 8 of 30 are in git, the others are judged by their form."""
    S = know(git={v: "Servers" for v in names[:8]})
    got = S.verdicts(_held(Servers__instance=names + ["billing", f"{names[3]}_proxy_1", "checkout"], Applications__app=["billing", "PRICE_REQUEST".lower()]))
    assert all(got[v].kind == "Servers" and got[v].proof.level == "sure" for v in names)
    assert got["billing"].kind == "Applications" and got["billing"].proof.level == "likely"      # held by app too, written like no server
    assert got["checkout"].kind == "Servers" and got["checkout"].proof.level == "weak" and "not written like" in got["checkout"].proof.why
    assert (got[f"{names[3]}_proxy_1"].kind, got[f"{names[3]}_proxy_1"].on) == ("Containers", names[3])
    assert got["price_request"].proof.level == "likely"


def test_what_a_document_says_decides_and_a_shared_name_is_kept(know):
    S = know(texts={"grid9": {"Applications": 2}, "orders": {"Databases": 1}}, git={"srv-1": "Servers", "srv-2": "Servers", "srv-3": "Servers"})
    got = S.verdicts(_held(Servers__host=["grid9", "srv-4"], Applications__app=["orders", "srv-1"], Databases__db=["orders"]))
    assert got["grid9"].kind == "Applications" and "2 documents" in got["grid9"].proof.why
    assert got["srv-4"].kind == "Servers" and "written like 3 known servers" in got["srv-4"].proof.why and "serveurs" in got["srv-4"].proof.fr
    assert got["srv-1"].kind == "Servers"                                                # a server in the label of the applications
    assert got["orders"].proof.level != "weak"                                           # an application and its database: one name, two things
    assert not S.machine(got["orders"].kind)


def test_without_git_nor_documents_nothing_is_moved(know):
    S = know()
    got = S.verdicts(_held(Servers__instance=["web1", "web2", "facade"], Applications__app=["shop", "pay"]))
    assert {v: x.kind for v, x in got.items()} == {"web1": "Servers", "web2": "Servers", "facade": "Servers", "shop": "Applications", "pay": "Applications"}
    assert all(x.proof.level == "likely" for x in got.values())


@pytest.mark.parametrize("text,want", [
    ("The server ab-12 is down", {("ab-12", "Servers")}), ("connect with ssh -p 22 root@zz9web01 first", {("zz9web01", "Servers")}),
    ("PRICE_REQUEST is a small application of the desk", {("price_request", "Applications")}), ("the GRID9 application and the `job_eod2` job", {("grid9", "Applications"), ("job_eod2", "Jobs")}),
    ("le serveur ab-12 héberge l'application FACADE", {("ab-12", "Servers"), ("facade", "Applications")}), ("the server is down and the application restarts", set()),
    ("| Host | Component |\n|---|---|\n| ab-12, ab-13 | pay-gate |\n| ab-14 | pay-back |", {("ab-12", "Servers"), ("ab-13", "Servers"), ("ab-14", "Servers"), ("pay-gate", "Components"), ("pay-back", "Components")})])
def test_the_word_beside_a_name_says_what_it_is(text, want):
    from supagent.light.sorting import spoken

    assert spoken(text) == want


def test_identifiers_are_no_names_and_brackets_hold_the_server(ctx):
    from supagent.light import entities as E

    got = E._names(["1b4e28ba-2fa1-41d2-883f-0016d3cca427", "3f2a9c1b7d4e", "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08", "relay-1 (abcd9lin4021.lan.example)", "10.20.30.40:9100",
                    "PRICE_REQUEST", "facade", "deadbeef", "added", "srv-3"])
    assert set(E.unwrapped(got)) == {"abcd9lin4021.lan.example", "price_request", "facade", "deadbeef", "added", "srv-3"}


def test_the_map_is_sorted_and_says_why(world, env, servers):  # noqa: F811
    """From the labels to the page: a UUID nowhere, a container on its server, an application out of the servers, git's groups."""
    from superset.extensions import db

    from supagent.light import entities as E
    from supagent.knowledge import docs as D
    from supagent.light import inventory as I
    from supagent.models import KObject, Source

    d = _doc(f"{servers(Repo(FILES, 'c1').route).base}/bb/projects/OPS/repos/app/browse", max_pages=1, title="OPS/app", auth={"type": "bearer", "files": "code"}, secret=SECRET)
    D.refresh(d)
    I._STATE.clear()
    with acting():
        source = db.session.get(Source, world["source"])
        values = ["abcd3shopw01:9100", "abcd3shopw02:9100", "abcd3shopdb1:9100", "abcd3shopw03:9100", "abcd3shopw01_proxy_1", "1b4e28ba-2fa1-41d2-883f-0016d3cca427", "relay (abcd3shopw04.lan.example)"]
        db.session.add(KObject(source_id=source.id, kind="label", name="nodename", parent="node_uname_info", stats={"values": values, "cardinality": len(values)}))
        db.session.commit()
        at = E.atlas(fresh=True)
        k = next(k for k in at.of("abcd3shopw03") if k.label.startswith("Servers"))
        assert {"abcd3shopw01", "abcd3shopw04"} <= set(k.values) and not any("proxy" in v or "1b4e2" in v for v in k.values)
        assert at.what.verdicts["abcd3shopw01"].proof.level == "sure" and "git" in at.what.verdicts["abcd3shopw01"].proof.why
        box = next(k for k in at.kinds.values() if k.label == "Containers")
        d = E.about(f"{box.key}/abcd3shopw01_proxy_1", "admin")
        assert d["groups"][0]["items"][0]["name"] == "abcd3shopw01" and "runs on" in d["text"].lower()
        d = E.about(f"{k.key}/abcd3shopw01", "admin")
        assert d["inventory"]["groups"] == ["shop", "web"] and "groups shop, web" in d["text"] and d["proof"]["level"] == "sure"
        counts = at.what.counts()
        assert counts["not_servers_containers"] == 1 and counts["servers"] >= 4


# ---- a name asked of the data themselves
class Series:
    def __init__(self, **labels):
        self.labels, self.points = {("__name__" if k == "metric" else k): v for k, v in labels.items()}, [(0, 1.0)]


class Prom:
    """A promagg connection that answers what it is told, and keeps what it was asked."""

    def __init__(self, got):
        self.got, self.asked, self.client, self.closed = got, [], self, False
        self.zone = self

    def utc_ms(self, d):
        return 0

    def query(self, expr, ms):
        self.asked.append(expr)
        if isinstance(self.got, Exception):
            raise self.got
        return self.got

    def close(self):
        self.closed = True


@pytest.fixture()
def lookup(world, monkeypatch):  # noqa: F811
    from supagent import sources as tools
    from supagent.light import lookup as K

    def do(places, prom=(), rows=()):
        K._KEPT.clear()
        conn = Prom(prom if isinstance(prom, Exception) else list(prom))
        sqls = []

        def run(database, sql, most, extract=False):
            sqls.append(sql)
            if isinstance(rows, Exception):
                raise rows
            return ["a", "v"], list(rows), False
        monkeypatch.setattr(tools, "_promagg_connection", lambda d: conn)
        monkeypatch.setattr(tools, "_run", run)
        monkeypatch.setattr(K, "_places", lambda sources: [(how, world["source"], name, parent) for how, name, parent in places])
        with acting():
            return K.find("abcd3web002", "admin", {world["source"]}), conn, sqls
    return do


def test_the_metrics_and_the_indices_say_if_they_hold_a_name(lookup):
    found, conn, sqls = lookup([("label", "instance", ""), ("field", "HOST", "logs-app")], [Series(metric="node_load1", instance="abcd3web002.lan.example:9100"), Series(metric="up", instance="abcd3web002.lan.example:9100")], [("ABCD3WEB002", 1200)])
    assert found.whole and found.where == {"instance": "abcd3web002.lan.example:9100", "host": "ABCD3WEB002"} and found.metrics == ["node_load1", "up"]
    assert "2 metrics (label instance)" in found.said[0] and "1,200 records of logs-app" in found.said[1]
    assert conn.closed and "abcd3web002" in conn.asked[0] and "ILIKE 'abcd3web002.%'" in sqls[0]


def test_a_source_that_fails_is_never_taken_for_a_no(lookup):
    found, _c, _s = lookup([("label", "instance", ""), ("field", "HOST", "logs-app")], RuntimeError("down"), [])
    assert not found.whole and not found.where
    found, _c, _s = lookup([("label", "instance", "")], [])
    assert found.whole and not found.where


def test_the_places_asked_are_those_of_the_servers(world):  # noqa: F811
    from supagent.light import lookup as K

    with acting():
        got = K._places({world["source"]})
        assert got and len([p for p in got if p[0] == "field"]) <= K.INDICES and K._places(set()) == []


def test_a_name_found_in_the_data_is_read_or_said(light, monkeypatch):  # noqa: F811
    from supagent.light import agent as A
    from supagent.light import lookup as K

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {1})
    monkeypatch.setattr(K, "find", lambda *a, **k: K.Found({"instance": "abcd3web002:9100"}, ["2 metrics (label instance)"], ["node_load1", "up"], True))
    llm = Talk("never asked")
    answer, _t, _a = _ask(monkeypatch, "abcd3web002?", llm)
    assert not llm.asked and "2 metrics (label instance)" in answer and "node_load1" in answer and "I do not know" not in answer
    monkeypatch.setattr(A.LightAgent, "_of_value", lambda self, places, where, ix, allowed: self._allowed_cards([c.id for c in self._panels([("grafana", "b1")])]))
    _answer, _t, agent = _ask(monkeypatch, "abcd3web002?")
    assert agent.read                                                                    # its panels, limited to it
    monkeypatch.setattr(K, "find", lambda *a, **k: K.Found(whole=False))
    assert "did not answer in time" in _ask(monkeypatch, "abcd3web002?", Talk("never asked"))[0]


def test_a_name_only_a_page_writes_is_answered_from_it(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.models import Chunk, Doc

    db.session.add(Doc(id=770, kind="url", url="https://wiki.example.com/x", title="Runbook", enabled=True, content="x", status="ok"))
    db.session.add(Chunk(ref="doc:770#0", kind="doc", scope="team", title="Runbook", text="abcd3web002 is the server of the night batch. Restart it with batchctl."))
    db.session.commit()
    llm = Talk("It is the server of the night batch, per the TEAM DOCUMENTS.")
    answer, _t, _a = _ask(monkeypatch, "what is abcd3web002?", llm)
    assert len(llm.asked) == 1 and "night batch" in answer and "Runbook" in answer and "TEAM DOCUMENTS" not in answer


def test_a_question_from_the_command_line(light, app, monkeypatch):  # noqa: F811
    from supagent.cli import supagent as command
    from supagent.light import agent as A

    monkeypatch.setattr(A, "read_cards", lambda *a, **k: [])
    out = app.test_cli_runner().invoke(command, ["ask", "how do you get the usual number?", "--user", "admin"])
    assert out.exit_code == 0 and "median" in out.output, out.output


def test_an_unknown_name_is_never_read_by_its_parts(light, monkeypatch):  # noqa: F811
    """"srv-orders-999?" has "orders" in it, the word of a panel: the panel was the answer."""
    from supagent.light import agent as A
    from supagent.light import lookup as K

    monkeypatch.setattr(A.LightAgent, "sources", lambda self: {1})
    monkeypatch.setattr(K, "find", lambda *a, **k: K.Found())
    for q in ("srv-orders-999?", "orders of srv-orders-999", "queue length on srv-orders-999?"):
        llm = Talk("never asked")
        answer, _t, agent = _ask(monkeypatch, q, llm)
        assert not llm.asked and not agent.read and "do not know **srv-orders-999**" in answer, (q, answer)
    monkeypatch.setattr(K, "find", lambda *a, **k: K.Found({"node": "srv-orders-999"}, ["1 metric (label node)"], ["up"]))
    _answer, trace, agent = _ask(monkeypatch, "queue length on srv-orders-999?")
    assert [r[0] for r in agent.read] == ["Queue length"] and trace[0]["args"]["state"]["where"] == {"node": "srv-orders-999"}
    _answer, trace, agent = _ask(monkeypatch, "and on srv-orders-999?", earlier=[Said(trace)])
    assert [r[0] for r in agent.read] == ["Queue length"]


def test_an_ordinary_word_of_a_sentence_is_no_value():
    from supagent.light.finder import Index

    ix = Index()
    ix.values = {"new": [("field", 1, "STATUS", "orders", "NEW")], "risk": [("field", 1, "APPLICATION", "orders", "RISK")]}
    assert not ix.places("could you tell somebody new here what to look at") and ix.places("new?") and ix.places("orders NEW since this morning on the web shop")
    assert set(ix.places("how many orders with the status new since yesterday")) == {"new"} and set(ix.places("what happened to the risk application this night")) == {"risk"}


def test_a_place_after_in_is_a_place_whatever_the_texts_say():
    """Seen: "cpu by server in emea" (five words, "emea" in the text of a dashboard) was of all the regions."""
    from supagent.light.finder import Index

    ix = Index()
    ix.values = {"emea": [("field", 1, "region", "up", "emea")], "web": [("field", 1, "CHANNEL", "orders", "WEB")], "failed": [("field", 1, "STATUS", "orders", "FAILED")]}
    ix.in_text = {"emea": 1, "web": 1, "fail": 1}
    for q, held in (("cpu by server in emea", {"emea"}), ("the top 3 servers by cpu in emea", {"emea"}), ("number of orders by country from web yesterday", {"web"}), ("combien de commandes par pays en emea hier", {"emea"}),
                    ("what is the response time of the web services", set()), ("how many of the orders are on failed today", set())):
        assert set(ix.places(q)) == held, q


# ---- what git and the documents say, and what fails on the way
CODE = {"docker-compose.yml": "services:\n  pay-gate:\n    image: x\n  pay_back:\n    image: y\nvolumes:\n  data:\n", "k8s/web.yaml": "kind: Deployment\nmetadata:\n  labels:\n    a: b\n  name: shop-front\n---\nkind: CronJob\nmetadata:\n  name: night-close\n",
        "roles/grid_engine/tasks/main.yml": "- name: x\n  shell: y\n", "README.md": "# Shop\nThe application GRID9 runs on the server abcd3shopw09."}


def test_what_the_code_and_the_pages_declare(ctx, env, servers):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.light import inventory as I
    from supagent.light import sorting as S
    from supagent.models import Chunk

    d = _doc(f"{servers(Repo(CODE, 'c1').route).base}/bb/projects/OPS/repos/app/browse", max_pages=1, title="OPS/shop", auth={"type": "bearer", "files": "code"}, secret=SECRET)
    D.refresh(d)
    db.session.add(Chunk(ref=f"doc:{d.id}#0", kind="doc", scope="team", title="Shop", text=CODE["README.md"]))
    db.session.commit()
    I._STATE.clear()
    S._STATE.clear()
    try:
        got = S.told()
        assert {n: got.git[n][0] for n in ("pay-gate", "pay_back", "shop-front", "night-close", "grid_engine")} == {
            "pay-gate": "Services", "pay_back": "Services", "shop-front": "Services", "night-close": "Jobs", "grid_engine": "Components"}
        assert got.texts["grid9"]["Applications"] == 1 and got.texts["abcd3shopw09"]["Servers"] == 1 and S.told() is got
    finally:
        db.session.query(Chunk).filter(Chunk.ref == f"doc:{d.id}#0").delete()
        db.session.commit()
        I._STATE.clear()
        S._STATE.clear()


def test_documents_that_cannot_be_looked_at_leave_the_other_proofs(ctx, monkeypatch):
    from supagent.light import inventory as I
    from supagent.light import sorting as S

    def broken(*_a):
        raise RuntimeError("the database is away")
    S._STATE.clear()
    monkeypatch.setattr(S, "_of_code", broken)
    assert isinstance(S.told().git, dict)
    S._STATE.clear()
    I._STATE.clear()
    monkeypatch.setattr(I, "signature", broken)
    assert not I.known().hosts                                                           # said in the log, never an error
    I._STATE.clear()


def test_a_field_known_by_its_name_only_is_confirmed_by_what_its_names_are(know):
    from supagent.light import entities as E

    fleet = [f"abcd9lin10{n:04d}" for n in range(20)]
    S = know(git={v: "Servers" for v in fleet[:6]})
    label = E.Holder("label", 1, "node", "", {v: v for v in fleet[:10]}, 10)
    field = E.Holder("field", 2, "HOST", "logs", {v: v for v in [*fleet[10:], "visitor"]}, 11)
    what = S.sort([label, field])
    kinds = E._kinds([label, field])
    assert len(kinds) == 2                                                               # not one name in common
    S.join(kinds, what)
    for k in kinds:
        E.evidence.of_holders(k, E.plain_name)
        S.settle(k, what)
    assert len(kinds) == 1
    k = kinds[0]
    assert field.proof.level == "likely" and "10 of its 11 names are known servers" in field.proof.why and k.doubt == {"visitor"}


def test_the_run_reads_the_documents_and_says_what_failed(light, monkeypatch):  # noqa: F811
    from superset.extensions import db

    from supagent.knowledge import docs as D
    from supagent.light import learning as L
    from supagent.models import Doc

    db.session.query(Doc).filter(Doc.kind == "url").delete()
    db.session.commit()
    assert "no page and no repository" in L.documents(True, 60)["note"]
    db.session.add_all([Doc(id=770, kind="url", url="https://wiki.example.com/a", title="A", enabled=True), Doc(id=771, kind="url", url="https://wiki.example.com/b", title="B", enabled=True)])
    db.session.commit()

    def refresh(d):
        D.TELL.get()("3 of 9 files")
        if d.id == 770:
            raise ValueError("boom")
        return {"status": "busy"}
    said = []
    monkeypatch.setattr(D, "refresh", refresh)
    out = L.documents(True, 60, said.append)
    assert out["errors"] == 1 and "A: ValueError: boom" in out["last_error"] and "A (1 of 2): 3 of 9 files" in said and out["read"] == 0
    assert L.documents(True, -1)["left"] == 2                                            # no time: said, read by the next run

    class SoftTimeLimitExceeded(Exception):
        pass

    def ended(d):
        raise SoftTimeLimitExceeded()
    monkeypatch.setattr(D, "refresh", ended)
    with pytest.raises(SoftTimeLimitExceeded):
        L.documents(True, 60)


def test_figures_over_another_period_say_it_in_both_languages():
    from supagent.light import say
    from supagent.light import window as W
    from supagent.light.reading import Line, Reading

    r = Reading(system="superset", board="1", board_title="Trades", title="All loads", lines=[Line(name="blue", value=30.0)], own="its last records, up to 2026-09-20 10:00")
    w = W.default(NOW)
    assert "are over its last records, up to 2026-09-20 10:00" in say.sources([r], w, False) and "NO RECORD IN THE PERIOD" in say.for_llm([r], w, 500)
    assert "ses derniers enregistrements, jusqu’au 2026-09-20" in say.sources([r], w, True)
    assert "sans comparaison" in say.sources([r], w, True)


def test_the_method_after_days_and_with_panels_not_compared():
    from supagent.light import say

    last = {"period": ["2026-09-23T23:30:00", "2026-09-24T23:30:00", "last 24 hours", False], "basis": {"weeks": [], "days": ["Queue"], "none": ["Robots"]}}
    text = say.method(last, False)
    assert "same hours of the days before" in text and "Not compared: Robots" in text and "Queue" in text and "23/09" in text
    assert "jours précédents" in say.method(last, True) and "semaines" in say.method({}, True)
