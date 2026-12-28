"""Is it ready? Everything an answer needs, really tried, in the order it is needed (0.14.0).

A setting that is saved proves nothing: here each source is asked, one real panel of each system is computed, the LLM fills
in one form. Each line is a state, what was found and, when something is missing, the one thing to do. All of it at the same
time, each under its own time limit: a source that hangs costs its line, never the page. Settings, "Check everything";
`superset supagent check`."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from superset import db

from supagent.light import NAMES, SYSTEMS, configured, setting, switched_on
from supagent.light.reading import first_of

log = logging.getLogger(__name__)
OK, WARN, BAD, OFF = "ok", "warn", "bad", "off"
SECONDS = 25.0
SLOW_LLM = 8.0               # an LLM that takes this long for one word makes every answer wait


@dataclass
class Line:
    key: str
    name: str
    state: str
    said: str
    do: str = ""             # what to do, when something is to be done
    seconds: float = 0.0

    def to_json(self) -> dict[str, Any]:
        return {"key": self.key, "name": self.name, "state": self.state, "said": self.said, "do": self.do, "seconds": self.seconds}


def _n(n: int, one: str, more: str = "") -> str:
    return f"{n:,} {one if n == 1 else more or one + 's'}"


def _when(at: dt.datetime | None) -> str:
    if at is None:
        return "never"
    hours = (dt.datetime.utcnow() - at).total_seconds() / 3600
    return "less than an hour ago" if hours < 1 else f"{hours:.0f} h ago" if hours < 48 else f"{hours / 24:.0f} days ago"


# --------------------------------------------------------------------------------------------- #
# the lines
# --------------------------------------------------------------------------------------------- #
def _version() -> Line:
    from supagent import __version__
    from supagent.models import SCHEMA_VERSION, Meta

    row = db.session.get(Meta, "schema_version")
    v = str(row.value) if row else "none"
    if v.isdigit() and int(v) >= SCHEMA_VERSION:
        return Line("version", "Version", OK, f"supagent {__version__}, tables v{v}")
    return Line("version", "Version", BAD, f"supagent {__version__} needs the tables v{SCHEMA_VERSION}, they are v{v}", "Run `superset supagent init` once, then restart Superset.")


def _clock() -> Line | None:
    fixed = str(setting("agent.now", "") or "").strip()
    return Line("clock", "Clock", WARN, f"set to {fixed}: every answer and report stops at that time", "Empty the setting agent.now, unless the data is a copy that ends there.") if fixed else None


def _llm() -> Line:
    if int(setting("light.max_llm_calls", 2) or 0) <= 0:
        return Line("llm", "LLM", OFF, "not used: the answers are the figures and the states read by the code (light.max_llm_calls is 0)")
    from supagent.llm import LLM, llm_task

    t0 = time.time()
    try:
        client = LLM()
        with llm_task("test"):
            client.chat([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=16)
    except Exception as ex:  # pylint: disable=broad-except   (its reason is the line)
        from supagent.light.agent import _why

        return Line("llm", "LLM", BAD, f"it does not answer: {_why(ex)}", "Settings, LLM: check the address and the token, then Test the LLM. Meanwhile the chat answers with the figures alone.")
    took = time.time() - t0
    said = f"{client.model} answers in {took:.1f} s"
    how, why, long_ = _form(client)
    if why:
        return Line("llm", "LLM", BAD, f"{said}, but {why}: no question can be asked of the metrics and the indices", "Its server or gateway must let one of these through: response_format (json_schema), tools, or a JSON answer. "
                    "The log of Superset has what it answered.")
    slow = max(took, long_ / 3) > SLOW_LLM
    return Line("llm", "LLM", WARN if slow else OK, f"{said}; it chooses a source and its conditions ({how}) in {long_:.1f} s" + (": busy or slow, each answer waits for it" if slow else ""))


def _form(client: Any) -> tuple[str, str, float]:
    """(0.20.0) (how the form is filled in, why it is not, seconds): what each question on the data asks of the LLM, really asked. "OK" was the only word tried until 0.19.1: a server
    that takes the tools out answered it, and the chat read dashboards."""
    from supagent import llm as L
    from supagent.light import asking, several
    from supagent.light.agent import _why

    card = asking.Card("S1", "index", 0, "example-jobs", 0, fields={"STATUS": "word", "NODE": "word", "DURATION": "number"}, values={"STATUS": ["SUCCESS", "FAILED", "RUNNING"]},
                       text="S1: index example-jobs (1,000 records). One record for each job.\n  fields: STATUS (word, 3 values): SUCCESS, FAILED, RUNNING; NODE (word, 40 values); DURATION (number, seconds)")
    t0 = time.time()
    try:
        with L.llm_task("test"):
            got = several.fill(client, "how many failed jobs today?", [card], [], [], "today", [])
    except several.NoForm:
        return "", "it writes a text instead of filling in the form", time.time() - t0
    except Exception as ex:  # pylint: disable=broad-except   (its reason is the line)
        return "", f"it does not fill in the form: {_why(ex)}", time.time() - t0
    only = got[0][0][0][2].get("only") if got and got[0] else None
    if not only or [str(v) for v in only[0][2]] != ["FAILED"]:
        return "", "it fills in the form with something else than \"failed jobs\"", time.time() - t0
    return "JSON form" if L._FORMS.get(client.base, True) and not client.reasons() else "tool call" if L._CALLS.get(client.base, True) else "text", "", time.time() - t0


def _system(system: str) -> Line:
    """One system: reached, its dashboards read, one panel really computed."""
    from supagent.light import cards
    from supagent.models import BoardCard

    name = NAMES[system]
    if not switched_on(system):
        return Line(system, name, OFF, "switched off in the settings")
    if not configured(system):
        return Line(system, name, OFF, "no address: not read", f"Settings, {name}: give its address, if you have one." if system != "superset" else "")
    if system != "superset":
        from supagent import grafana, osd

        got = (grafana if system == "grafana" else osd).check()
        if not got.get("ok"):
            return Line(system, name, BAD, str(got.get("said") or "it does not answer"), f"Settings, {name}: correct it, then Test the connection.")
    st = cards.state().get(system) or {}
    boards = db.session.query(BoardCard.id).filter(BoardCard.system == system, BoardCard.panel == "").count()
    if st.get("error"):
        return Line(system, name, BAD, f"it answers, its dashboards were not read: {st['error']}", "Settings, What the chat does: Refresh the dashboards.")
    if not boards:
        return Line(system, name, WARN, "it answers, no dashboard was read" + ("" if st.get("at") else " yet"),
                    "Settings, What the chat does: Refresh the dashboards." if not st.get("at") else "Check that the account used may read the dashboards.")
    said = _n(boards, "dashboard") + " read"
    less = [x for x in (f"{st['left']:,} still to read (goes on by itself)" if st.get("left") else "",
                        f"{st['failed']:,} could not be read ({st.get('why') or 'no reason given'})" if st.get("failed") else "") if x]
    panel = _one_panel(system)
    said += "".join(f", {x}" for x in less) + f"; {panel[1]}"
    return Line(system, name, WARN if less or not panel[0] else OK, said, panel[2])


def _source_of(card: Any) -> str:
    """What a panel reads: the index pattern of a Kibana one, the datasource of a Grafana one ("": not told apart)."""
    spec = card.spec or {}
    return str(spec.get("index") or next((x["index"] for x in spec.get("documents") or []), "") or next((q["datasource"] for q in spec.get("queries") or [] if isinstance(q, dict) and q.get("datasource")), ""))


def _one_panel(system: str, most: int = 8) -> tuple[bool, str, str]:
    """(one works, what was computed, what to do): the production dashboards' panels first."""
    from flask import g

    from supagent.common import now
    from supagent.light import window as W
    from supagent.light.agent import LightAgent
    from supagent.light.reading import Shared, read_cards
    from supagent.models import BoardCard

    username = g.user.username
    agent = LightAgent(username)
    agent.now = now()
    first = {(b.system, b.board) for b in agent._status_boards()}
    rows = db.session.query(BoardCard).filter(BoardCard.system == system, BoardCard.panel != "").order_by(BoardCard.place, BoardCard.id).limit(400).all()
    able: dict[str, list[Any]] = {}
    for c in rows:
        if not (c.spec or {}).get("why"):
            able.setdefault(c.board, []).append(c)
    each = sorted(able.values(), key=lambda some: (some[0].system, some[0].board) not in first)       # (one of each dashboard: one that
    rows = [some[i] for i in range(most) for some in each if i < len(some)]                           # reads a lost index says little)
    seen: dict[str, int] = {}                                                                         # ... then one of each source first
    turn: dict[int, int] = {}
    for c in rows:
        turn[c.id] = seen.get(_source_of(c), 0)
        seen[_source_of(c)] = turn[c.id] + 1
    rows = sorted(rows, key=lambda c: turn[c.id])[:most]
    if not rows:
        return False, "no panel that can be computed", "Its panels are of a sort that is not read (only Prometheus, Mimir, OpenSearch and Elasticsearch panels are computed for Grafana)." if system == "grafana" else ""
    rows_of = {c.id: c.spec or {} for c in rows}
    got = read_cards(username, rows, Shared(W.default(agent.now), agent.now, where={}), 15, usual=False)
    good = next((r for r in got if r.status == "ok" and r.lines), None)
    lost = [r for r in got if r.status not in ("empty", "ok", "quiet")]
    if good is not None:
        from supagent.light.reading import human

        x = good.lines[0]
        said = f"\"{good.title}\" computed: {x.name + ' ' if x.name and x.name != good.title else ''}{human(x.value, good.unit)}"
        if lost:                                                                  # one works: the ones that do not are said all the same
            said += f"; {len(lost)} of {len(got)} tried could not be: \"{lost[0].title}\", {lost[0].reason or lost[0].status}"
        return 2 * len(lost) <= len(got), said, "Ask the chat about one of these dashboards: it names each panel not read, and why." if lost else ""
    if not lost:
        return False, f"{_n(len(got), 'panel')} tried, no data in the last 24 hours", "Check that data still arrives, and the clock (agent.now)."
    bad = lost[0]
    return False, f"\"{bad.title}\" was not computed: {bad.reason or bad.status}", "Settings, " + ("Grafana: grafana.datasource, the UID of the Prometheus or Mimir datasource." if system == "grafana" and not (rows_of.get(bad.ident) or {}).get("documents") else
                                                                                                "the databases: an osagg database of Superset must reach these indices." if system != "superset" else "the chart's own database.")


def _data() -> list[Line]:
    """The databases the learning reads: rights, what is known, how old."""
    from supagent.knowledge.learner import databases_to_learn
    from supagent.models import KObject, Source

    left: dict[str, str] = {}
    found = databases_to_learn(why=left)
    known = {s.database_id: s for s in db.session.query(Source)}
    out = []
    for d in found:
        s = known.get(d.id)
        kind = "metric" if d.backend == "promagg" else "index"
        n = db.session.query(KObject.id).filter(KObject.source_id == s.id, KObject.kind == kind, KObject.gone_at.is_(None)).count() if s else 0
        what = _n(n, "metric") if kind == "metric" else _n(n, "index", "indices")
        why = _asked(d)
        if why:
            out.append(Line(f"data:{d.id}", d.database_name, BAD, f"it does not answer: {why}" + (f" ({what} known from before)" if n else ""), "Test this database's connection in Superset."))
        elif not n:
            out.append(Line(f"data:{d.id}", d.database_name, WARN, "it answers, nothing is learned yet", "Settings, Daily learning: Learn now."))
        else:
            old = s.last_learned_at is None or (dt.datetime.utcnow() - s.last_learned_at).days >= 3
            works, said = _one_query(s, kind)
            out.append(Line(f"data:{d.id}", d.database_name, WARN if old or not works else OK, f"it answers; {what} known, learned {_when(s.last_learned_at)}; {said}",
                            "The daily learning does not run: see Background work." if old else "" if works else "Try this query in SQL Lab: the chat asks this database in the same way."))
    out += [Line(f"data:{name}", name, WARN, why, "") for name, why in left.items() if not why.startswith("not in ")]
    return out or [Line("data", "Data", BAD, "no Prometheus / Mimir (promagg) or OpenSearch (osagg) database in Superset", "Superset, Settings, Database Connections: add one.")]


def _one_query(source: Any, kind: str) -> tuple[bool, str]:
    """(0.20.0) (it works, what was read): the query of a question, really run, on the largest index of this database, or on the metric that the dashboards read the most."""
    from flask import g

    from supagent.common import now
    from supagent.light import finder
    from supagent.light import window as W
    from supagent.light.measures import read_named
    from supagent.light.reading import Shared, human
    from supagent.models import KObject

    if source.id not in {s.id for s in _mine()}:
        return False, "this person may not query it"
    rows = db.session.query(KObject).filter(KObject.source_id == source.id, KObject.kind == kind, KObject.gone_at.is_(None)).limit(5000).all()
    used = finder.index().used
    best = sorted(rows, key=lambda o: (-float(d if isinstance(d := (o.stats or {}).get("docs"), (int, float)) else 0), -len(used.get(f"{o.kind}:{o.name}".lower(), ())), o.id))[:3]
    at = now()
    got = read_named(g.user.username, [(o.id, [], "count" if kind == "index" else None) for o in best], Shared(W.default(at), at, where={}), 12)
    good = next(((o, r) for o, r in zip(best, got) if r.status == "ok" and r.lines and r.lines[0].value is not None), None)
    if good is not None:
        return True, f"{good[0].name} read: {human(good[1].lines[0].value, good[1].unit)}{' records' if kind == 'index' else ''}, last 24 hours"
    lost = next(((o, r) for o, r in zip(best, got) if r.status not in ("empty", "ok", "quiet")), None)
    return lost is None, f"a query on {lost[0].name} fails: {lost[1].reason or lost[1].status}" if lost is not None else f"no data in the last 24 hours in {best[0].name}" if best else "nothing to query"


def _mine() -> list[Any]:
    from supagent.knowledge.curated import sources_of_user

    return sources_of_user()


def _rights() -> Line | None:
    """(0.20.0) Who has the chat and not the data: these people are answered by the dashboards alone, whatever they ask."""
    from superset.extensions import security_manager as sm
    from superset.models.core import Database

    from supagent.models import Source

    sources = [(s, d) for s in db.session.query(Source) if (d := db.session.get(Database, s.database_id)) is not None]
    if not sources:
        return None
    mine = {s.id for s in _mine()}
    closed = [d.database_name for s, d in sources if s.id not in mine]
    if closed:
        return Line("rights", "Rights", BAD if len(closed) == len(sources) else WARN, f"this person may not query {first_of(closed, 4, False)}: questions on it find no data",
                    "Superset, Settings, List Roles: give one of their roles \"database access on\" this database.")
    lacking: dict[str, list[str]] = {}
    for role in db.session.query(sm.role_model):
        held = {(p.permission.name, p.view_menu.name) for p in role.permissions if p.permission is not None and p.view_menu is not None}
        if ("can_read", "AIAgent") not in held or held & {("all_database_access", "all_database_access"), ("all_datasource_access", "all_datasource_access")}:
            continue
        if no := [d.database_name for _s, d in sources if ("database_access", d.perm) not in held]:
            lacking[role.name] = no
    if lacking:
        return Line("rights", "Rights", WARN, "roles that have the chat and may not query the data by themselves: " + first_of([f"{r} ({first_of(no, 3, False)})" for r, no in lacking.items()], 4, False, "; "),
                    "Who has only such a role gets no figure of its own query: give the role \"database access on\" these databases, or a second role that has it.")
    return Line("rights", "Rights", OK, "each role that has the chat may query the data")


def _asked(database: Any) -> str:
    """Why the source of this database does not answer ("": it does)."""
    from supagent.light.reading import _short

    try:
        if database.backend == "promagg":
            from supagent.sources import _promagg_connection

            conn = _promagg_connection(database)
            try:
                conn.client.query("vector(1)", conn.now_ms())
            finally:
                conn.close()
        else:
            with database.get_sqla_engine() as engine:
                import sqlalchemy as sa

                sa.inspect(engine).get_table_names()
    except Exception as ex:  # pylint: disable=broad-except   (its reason is the line)
        db.session.rollback()
        return _short(ex)
    return ""


def _work() -> Line:
    """Who does what is not a question: the daily learning, the reports."""
    from supagent.light import reports
    from supagent.models import Run
    from supagent.workers import live_workers

    n = len(live_workers(fresh=True))
    if not n:
        return Line("work", "Background work", BAD, "no Celery worker is seen: no daily learning, no report; the chat answers all the same", "Start Superset's Celery worker (and Celery beat) with the same configuration.")
    if not reports.running():
        return Line("work", "Background work", WARN, f"{_n(n, 'worker')}, and nothing starts the daily learning and the reports", "Start Celery beat, or restart the worker: it looks for them every 5 minutes too.")
    last = db.session.query(Run).filter(Run.kind == "learn", Run.finished_at.isnot(None)).order_by(Run.id.desc()).first()
    failed = (last.stats or {}).get("failed_steps") if last is not None else None
    if failed:
        return Line("work", "Background work", WARN, f"{_n(n, 'worker')}; the last learning ended without: {', '.join(str(x) for x in list(failed)[:3])}", "Settings, Daily learning: its steps say why.")
    return Line("work", "Background work", OK, f"{_n(n, 'worker')}; the last learning ended {_when(last.finished_at if last is not None else None)}")


def _production() -> Line:
    """What "How is production?" reads."""
    from flask import g

    from supagent.light import cards
    from supagent.light.agent import LightAgent
    from supagent.models import BoardCard

    agent = LightAgent(g.user.username)
    boards = agent._status_boards()
    chosen = [str(x) for x in setting("light.status_boards", []) or [] if str(x).strip()]
    if not boards and not cards.state() and not db.session.query(BoardCard.id).first():
        return Line("production", "Production", WARN, "no dashboard was read yet", "Settings, What the chat does: Refresh the dashboards, then choose the production ones.")
    if not boards:
        return Line("production", "Production", BAD, "no dashboard says what production is" if not chosen else f"none of the dashboards chosen was read: {', '.join(chosen[:3])}",
                    "Settings, What the chat does: choose the production dashboards.")
    names = ", ".join(dict.fromkeys(b.board_title for b in boards))
    if not chosen:
        return Line("production", "Production", WARN, f"\"How is production?\" reads {names}: taken by their titles", "Choose them in Settings, What the chat does.")
    from supagent.knowledge.words import norm

    lost = [x for x in chosen if norm(x) not in {norm(b.board_title) for b in boards}]
    return Line("production", "Production", WARN if lost else OK, f"\"How is production?\" reads {names}" + (f"; not found: {', '.join(lost[:3])}" if lost else ""), "Write the titles as the dashboards have them." if lost else "")


def _taught() -> Line | None:
    """(0.19.0) The figures the team taught: an index that was renamed, a field that is gone, and the chat would answer something else."""
    from supagent.light import routing

    some = [r for r in routing.current()[1] if not r.off]
    if not some:
        return None
    lost = [f"{r.words[0]} ({why})" for r in some if (why := routing.lost(r))]
    if not lost:
        return Line("taught", "Teach", OK, f"{_n(len(some), 'figure')} taught by the team, each has its source")
    return Line("taught", "Teach", WARN, f"{len(lost)} of {_n(len(some), 'figure')} taught by the team can no longer be used: " + first_of(lost, 3, False, "; "),
                "Teach: edit these lines, or remove them.")


def _map() -> Line:
    from supagent.light.entities import atlas

    at = atlas()
    if not at.kinds:
        return Line("map", "Map", WARN, "nothing to draw yet", "It comes with the first learning.")
    first = [at.kinds[x] for x in at.shown[:4]]
    return Line("map", "Map", OK, f"{_n(len(at.kinds), 'kind')} of things found: " + ", ".join(f"{k.total:,} {k.label.lower()}" for k in first))


# --------------------------------------------------------------------------------------------- #
# all of them
# --------------------------------------------------------------------------------------------- #
def check(username: str, seconds: float = SECONDS) -> list[Line]:
    """Every line, in the order things are needed, each tried at the same time as the others."""
    from flask import current_app

    from supagent.light.reading import _short
    from supagent.security import acting_as

    app = current_app._get_current_object()
    what: list[tuple[str, str, Callable[[], Any]]] = [("version", "Version", _version), ("clock", "Clock", _clock), ("data", "Data", _data), ("rights", "Rights", _rights)] + [
        (s, NAMES[s], lambda s=s: _system(s)) for s in SYSTEMS] + [("production", "Production", _production), ("llm", "LLM", _llm), ("work", "Background work", _work), ("map", "Map", _map), ("taught", "Teach", _taught)]
    found: dict[str, Any] = {}

    def one(key: str, name: str, fn: Callable[[], Any]) -> None:
        t0 = time.time()
        with app.app_context():
            try:
                with acting_as(username):
                    got = fn()
            except Exception as ex:  # pylint: disable=broad-except   (said on its line)
                db.session.rollback()
                log.warning("supagent: check: %s", name, exc_info=True)
                got = Line(key, name, BAD, f"the check itself failed: {_short(ex)}")
            finally:
                db.session.remove()
        lines = got if isinstance(got, list) else [got] if got is not None else []
        for x in lines:
            x.seconds = round(time.time() - t0, 1)
        found[key] = lines

    db.session.commit()
    threads = [threading.Thread(target=one, args=w, daemon=True, name=f"supagent-check-{w[0]}") for w in what]
    for t in threads:
        t.start()
    end = time.time() + seconds
    for t in threads:
        t.join(max(0.0, end - time.time()))
    out = []
    for key, name, _fn in what:
        out += found.get(key, [Line(key, name, BAD, f"no answer in {seconds:.0f} seconds", "Its address or its load: try it alone.", seconds)])
    return out


def summary(lines: list[Line]) -> str:
    bad, warn = [x.name for x in lines if x.state == BAD], [x.name for x in lines if x.state == WARN]
    if not bad and not warn:
        return "Everything is ready."
    return ". ".join(x for x in (f"To correct: {', '.join(bad)}" if bad else "Nothing blocks it", f"To look at: {', '.join(warn)}" if warn else "") if x) + "."


def text(lines: list[Line]) -> str:
    mark = {OK: "ok  ", WARN: "look", BAD: "BAD ", OFF: "off "}
    out = [f"[{mark[x.state]}] {x.name}: {x.said}" + (f"\n       -> {x.do}" if x.do else "") for x in lines]
    return "\n".join(out + ["", summary(lines)])
