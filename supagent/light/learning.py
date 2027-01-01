"""The learning: what the chat uses and nothing else, and a run that always ends.

    1. the dashboards of Superset, Grafana and Kibana (a step each);
    2. every name, in bulk: the metrics with their type and unit, the indices with their fields and types (a step per
       database; 100,000 names take seconds, written a thousand at a time);
    3. the details (labels, values, counts) of the metrics and indices the dashboards show, not of the others;
    4. the documents and the search index; 5. the finder's index, tried.

Each step runs in a thread of its own with learn.step_minutes at most: one that hangs or fails is left with its reason, in
the run's steps (the settings page) and in the log, and the next one begins. No LLM call: a slow model cannot hold it."""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from typing import Any, Callable

from superset import db

from supagent.light import NAMES, SYSTEMS, configured, setting, switched_on
from supagent.knowledge.store import NAME
from supagent.models import BoardCard, KObject, Run, Source

log = logging.getLogger(__name__)
BULK = 1000
LIST_PER_MINUTE = 1200       # requests a minute to read the mappings (one at a time, none reads documents)
GONE_SHARE = 0.5             # a listing that lost more than half of the names is a broken listing: nothing marked gone


# --------------------------------------------------------------------------------------------- #
# a step on its own
# --------------------------------------------------------------------------------------------- #
def isolated(run_id: int, username: str, work: Callable[[], dict[str, Any]], seconds: float) -> dict[str, Any]:
    """The step's counts, or {"error": why}: never raises but for a stop asked by an admin, never longer than `seconds`
    (a step that hangs is left to itself: its thread ends with its request or with the process)."""
    from flask import current_app

    from supagent.knowledge.stopping import LearningStopped, check, watching
    from supagent.security import acting_as

    app, box = current_app._get_current_object(), {}

    def go() -> None:
        with app.app_context():
            try:
                with watching(run_id), acting_as(username):
                    box["out"] = work() or {}
            except LearningStopped as ex:
                box["stopped"] = ex
            except BaseException as ex:  # pylint: disable=broad-except   (said on the page, the next step begins)
                box["error"] = f"{type(ex).__name__}: {str(ex)[:500]}"
                log.warning("supagent learn: run %s: a step failed", run_id, exc_info=True)
            finally:
                db.session.remove()

    t = threading.Thread(target=go, daemon=True, name="supagent-learn-step")
    t.start()
    end = time.time() + seconds
    while t.is_alive() and time.time() < end:
        t.join(1.0)
        check()
    if "stopped" in box:
        raise box["stopped"]
    if t.is_alive():
        return {"error": f"left after {round(seconds)} s without an end (learn.step_minutes); the next steps go on"}
    return {"error": box["error"]} if "error" in box else box.get("out") or {}


# --------------------------------------------------------------------------------------------- #
# the names, in bulk
# --------------------------------------------------------------------------------------------- #
def write_names(source_id: int, kind: str, rows: dict[tuple[str, str], dict[str, Any]], full: bool,
                parents: set[str] | None = None) -> dict[str, int]:
    """The names of one kind of a source written at once: {(parent, name): facts}. New ones inserted, facts that changed
    updated, the ones back alive, the ones no longer listed marked gone (only after a full listing, or among `parents`)."""
    now = dt.datetime.utcnow()
    # as the table holds them: a longer name (a mapping that made fields of its data) was "new" again at each run
    rows = {(parent[:NAME], name[:NAME]): {**f, **{k: str(f[k])[:n] for k, n in (("data_type", 64), ("metric_type", 32), ("unit", 64)) if f.get(k)}}
            for (parent, name), f in rows.items()}
    known: dict[tuple[str, str], tuple] = {}
    for o in db.session.query(KObject.id, KObject.parent, KObject.name, KObject.data_type, KObject.metric_type, KObject.unit,
                              KObject.backend_help, KObject.gone_at).filter(
            KObject.source_id == source_id, KObject.kind == kind).yield_per(5000):
        known[(o[1] or "", o[2])] = o
    new = [(k, f) for k, f in rows.items() if k not in known]
    for i in range(0, len(new), BULK):
        db.session.bulk_insert_mappings(KObject, [{
            "source_id": source_id, "kind": kind, "parent": parent, "name": name, "data_type": f.get("data_type"),
            "metric_type": f.get("metric_type"), "unit": f.get("unit"), "backend_help": f.get("backend_help"),
            "description": f.get("backend_help"), "description_source": "backend" if f.get("backend_help") else None,
            "stats": f.get("stats") or {}, "first_seen": now, "last_seen": now, "updated_at": now} for (parent, name), f in new[i:i + BULK]])
        db.session.commit()
    changed, back, same = [], [], []
    for key, o in known.items():
        f = rows.get(key)
        if f is None:
            continue
        facts = {k: f[k] for i, k in ((3, "data_type"), (4, "metric_type"), (5, "unit"), (6, "backend_help"))
                 if f.get(k) and f[k] != o[i] and not (k == "metric_type" and f[k] == "unknown")
                 and not (k == "metric_type" and o[i] not in (None, "", "unknown") and not f.get("said"))}
        if facts:
            changed.append({"id": o[0], **facts, "updated_at": now})
        if o[7] is not None:
            back.append(o[0])
        same.append(o[0])
    for i in range(0, len(changed), BULK):
        db.session.bulk_update_mappings(KObject, changed[i:i + BULK])
        db.session.commit()
    returned = _back(back)
    for i in range(0, len(same), BULK):                 # (updated_at kept: nothing they say changed)
        db.session.query(KObject).filter(KObject.id.in_(same[i:i + BULK])).update(
            {"last_seen": now, "updated_at": KObject.updated_at}, synchronize_session=False)
        db.session.commit()
    gone = [o[0] for key, o in known.items() if key not in rows and o[7] is None and (parents is None or key[0] in parents)]
    alive = sum(1 for o in known.values() if o[7] is None)
    if not full or (alive > 20 and len(gone) > GONE_SHARE * alive):
        if full and gone:
            log.warning("supagent learn: %d of %d %ss are not in the listing: taken for a broken listing, kept", len(gone), alive, kind)
        gone = []
    for i in range(0, len(gone), BULK):
        db.session.query(KObject).filter(KObject.id.in_(gone[i:i + BULK])).update(
            {"gone_at": now, "updated_at": now}, synchronize_session=False)
        db.session.commit()
    return {"new": len(new), "changed": len(changed), "back": returned, "gone": len(gone)}


def _back(ids: list[int]) -> int:
    """Listed again: alive, unless the team deactivated them."""
    from supagent.knowledge.deactivate import alive

    n = 0
    for i in range(0, len(ids), BULK):
        for o in db.session.query(KObject).filter(KObject.id.in_(ids[i:i + BULK])):
            alive(o)
            n += o.gone_at is None
        db.session.commit()
    return n


RATED = re.compile(r"\b(?:rate|irate|increase|resets)\s*\(\s*(?:\{\s*__name__\s*=\s*[\"']([\w:]+)|([a-zA-Z_:][\w:]*))")


def types_on_dashboards() -> dict[str, str]:
    """{metric: "counter" | "gauge"}: how the teams' own panels read a metric says what it is, when no metadata does. One
    inside rate() or increase() counts (its name may not say it: nginx_requests); one always read as it is, is a level."""
    from supagent.light.cards import metric_names as named

    counts: set[str] = set()
    levels: set[str] = set()
    for (spec,) in db.session.query(BoardCard.spec).filter(BoardCard.panel != "", BoardCard.system == "grafana"):
        for q in (spec or {}).get("queries") or []:
            expr = str(q.get("expr") or "")
            rated = {a or b for a, b in RATED.findall(expr)}
            counts |= rated
            levels |= set(named(expr)) - rated
    return {**{n: "gauge" for n in levels - counts}, **{n: "counter" for n in counts}}


def metric_names(source_id: int, database: Any, progress: Any) -> dict[str, Any]:
    """Every metric's name, type, unit and help: two requests whatever their number."""
    from supagent.knowledge.learn_metrics import family_part, kind_from_name
    from supagent.knowledge.store import matches, unit_from_name
    from supagent.sources import _promagg_connection

    include, exclude, limit = setting("learn.metrics", []), setting("learn.metrics_exclude", []), int(setting("learn.max_objects", 300000))
    conn = _promagg_connection(database)
    out: dict[str, Any] = {}
    try:
        progress(phase="listing the metrics")
        names = [n for n in conn.list_tables() if matches(n, include, exclude)]
        full = len(names) <= limit
        if not full:
            shown = on_dashboards("metric")             # the ones on the dashboards are never those left out
            out["left_out"], names = len(names) - limit, sorted(names, key=lambda n: (n.lower() not in shown, n))[:limit]
        try:
            said = conn.client.metadata() or {}
        except Exception as ex:  # pylint: disable=broad-except   (a server that keeps none: types from the names)
            said, out["note"] = {}, f"no metadata ({str(ex)[:120]}): types from the names"
    finally:
        conn.close()
    rows, used, listed = {}, types_on_dashboards(), set(names)
    for n in names:
        md = (said.get(n) or [{}])[0]
        if md.get("type") == "unknown":
            md = {k: v for k, v in md.items() if k != "type"}
        guess = kind_from_name(n)
        # a name alone is a guess: the panels that read the metric decide (not for the parts of a histogram or a summary)
        shown = used.get(n) if guess in ("gauge", "counter") or not family_part(n, listed) else None
        kind = "histogram" if n.endswith("_bucket") else md.get("type") or shown or guess
        rows[("", n)] = {"metric_type": kind, "said": bool(md.get("type") or shown), "unit": md.get("unit") or unit_from_name(n),
                         "backend_help": md.get("help") or None}
    progress(phase=f"writing {len(rows):,} names")
    return {"metrics": len(rows), **out, **write_names(source_id, "metric", rows, full and bool(rows))}


def index_names(source_id: int, database: Any, progress: Any, deadline: float) -> dict[str, Any]:
    """Every index (one per family: logs-2026.12.* is one) and its fields with their types, from the mappings: one light
    request per index. The ones never read first; the time over, the rest at the next run."""
    from supagent.knowledge.containers import one_table_each
    from supagent.knowledge.learn_indices import _dataset_tables, _family_info, _field_facts, _said, computed_text, group_indices, time_of, times_of_the_team, times_told, votes_for
    from supagent.knowledge.store import matches
    from supagent.knowledge.throttle import Proxy, SourceStopped, Throttle
    from supagent.sources import _connection

    include, exclude, limit = setting("learn.indices", []), setting("learn.indices_exclude", []), int(setting("learn.max_objects", 300000))
    conn = _connection(database, extract=False)
    throttle = Throttle(LIST_PER_MINUTE, int(setting("learn.stop_after_errors", 5)), name=database.database_name)
    conn.transport = Proxy(conn.transport, throttle, ("search", "count", "get_mapping", "list_tables"))
    out: dict[str, Any] = {}
    try:
        progress(phase="listing the indices")
        names = [n for n in conn.list_tables() if matches(n, include, exclude) and not any(c in n for c in "*?[")]
        objects, families = group_indices(names) if setting("learn.group_rollover", True) else ({n: n for n in names}, {})
        known = {o.name: o for o in db.session.query(KObject).filter_by(source_id=source_id, kind="index")}
        said: dict[str, dict[str, Any]] = {}
        if setting("learn.one_table_each", True):
            try:
                objects, said = one_table_each(conn, objects, families, {n for n, o in known.items() if o.gone_at is None},
                                               _dataset_tables(database.id))
            except SourceStopped:
                raise
            except Exception as ex:  # pylint: disable=broad-except   (each name a table)
                log.warning("supagent learn: one table each: %s", ex)
        told, votes = times_told(database.id), times_of_the_team()
        rows: dict[tuple[str, str], dict[str, Any]] = {}
        fields: dict[tuple[str, str], dict[str, Any]] = {}
        read: set[str] = set()
        errors: dict[str, str] = {}
        cut = False
        order = sorted(objects, key=lambda n: (n in known and bool((known[n].stats or {}).get("fields_on")),
                                               str((known[n].stats or {}).get("fields_on") or "") if n in known else ""))
        today = dt.date.today().isoformat()
        for i, name in enumerate(order):
            if i % 25 == 0:
                progress(phase="fields", indices=i, of=len(order), fields=len(fields))
            stats = dict(known[name].stats or {}) if name in known else _said(dict(_family_info(name, families, objects[name])),
                                                                              said.get(name))
            rows[("", name)] = {"stats": stats}
            if cut or time.time() >= deadline or len(fields) > limit:
                cut = True
                continue
            try:
                meta = conn.table_meta(objects[name])
            except SourceStopped:
                raise
            except Exception as ex:  # pylint: disable=broad-except
                errors[name] = str(ex)[:200]
                continue
            if meta is None:
                continue
            read.add(name)
            for f in meta.fields.values():
                if f.name == "_id":
                    continue
                if f.virtual:
                    fields[(name, f.name)] = _field_facts(f.sql_type.lower(), {"computed": computed_text(f)})
                elif f.agg_field or getattr(f, "is_text", False):                 # (0.22.0) (a text without a keyword is a field too: it can be shown, and filtered by)
                    fields[(name, f.name)] = {"data_type": f.os_type, "stats": {}}
            stats["fields_on"] = today
            time_of(stats, [f.name for f in meta.fields.values() if f.is_date and not f.virtual], told.get(name) or told.get(objects[name]), votes_for(votes, name, objects[name]))
        res = write_names(source_id, "index", rows, bool(rows))
        for name in read:                               # when its fields were read, its family's latest index
            if name in known:
                fam = _family_info(name, families, objects[name])
                known[name].stats = {**(known[name].stats or {}), **rows[("", name)]["stats"], **fam}
        db.session.commit()
        progress(phase=f"writing {len(fields):,} fields")
        lost = {n for (n,) in db.session.query(KObject.name).filter(KObject.source_id == source_id, KObject.kind == "index",
                                                                    KObject.gone_at.isnot(None))}
        got = write_names(source_id, "field", fields, bool(fields), parents=read | lost)     # (the fields of an index gone go with it)
        out = {"indices": len(rows), "fields": len(fields), "new": res["new"] + got["new"], "gone": res["gone"] + got["gone"],
               "changed": got["changed"]}
        if cut:
            out["left"] = len(order) - len(read) - len(errors)
        if errors:
            out["errors"] = len(errors)
            out["last_error"] = next(iter(errors.values()))
    except SourceStopped as ex:
        db.session.commit()
        out["error"] = str(ex)
    finally:
        conn.close()
    return out


# --------------------------------------------------------------------------------------------- #
# the details: labels, fields and values
# --------------------------------------------------------------------------------------------- #
def on_dashboards(kind: str) -> dict[str, int]:
    """{name: number of panels} of the metrics or the indices the dashboards use (the indices a pattern reads, each)."""
    from supagent.light import indices

    out: dict[str, int] = {}
    spread = indices.known().spread
    for (uses,) in db.session.query(BoardCard.uses):
        for u in spread(uses):
            k, _s, name = u.partition(":")
            if k == kind and name:
                out[name] = out.get(name, 0) + 1
    return out


LEAST_OTHERS = {"metric": 100, "index": 60}                    # (0.22.0) and so many of them at least: with 20 indices on the dashboards, no other one was ever read, and the chat knew the names of their fields but no value
OTHERS = {"metric": 300, "index": 100}      # read in detail each time beside what is always read: the names never read first, a big source is known little by little


def to_detail(source_id: int, kind: str) -> tuple[list[str], int]:
    """(0.19.0) (the names whose labels, fields and values are read, how many of them are always read): what the dashboards show, the metrics of the ready
    figures (the CPU of a server is asked whether a dashboard shows it or not), what the team routed or confirmed. Then some of the others."""
    from supagent.knowledge.learn_indices import FACTS
    from supagent.light import resources, routing
    from supagent.light.finder import ITSELF

    shown, everybody = on_dashboards(kind), resources.all_metrics() if kind == "metric" else frozenset()
    routed = {r.name.lower() for r in routing.current()[1] if r.kind == kind}
    first, others = [], []
    for name, sure, read, facts in db.session.query(KObject.name, KObject.verified, KObject.stats["profiled_on"].as_string(), KObject.stats["facts"].as_string()).filter(
            KObject.source_id == source_id, KObject.kind == kind, KObject.gone_at.is_(None)).yield_per(5000):
        if name.lower() in shown or name in everybody or sure or name.lower() in routed:
            first.append((-shown.get(name.lower(), 0), name))
        else:
            read = "" if kind == "index" and str(facts) != str(FACTS) else read      # (0.22.0) (by an older version: what its fields are was not looked at)
            others.append((kind == "metric" and bool(ITSELF.match(name)), read or "", name))
    others = sorted(others)[:max(LEAST_OTHERS[kind], OTHERS[kind] - len(first))]
    return [n for _k, n in sorted(first)] + [x[-1] for x in others], len(first)


def details(run: Any, source: Any, database: Any, deadline: float, progress: Any) -> dict[str, Any]:
    from supagent.knowledge.learn_indices import learn_indices
    from supagent.knowledge.learn_metrics import learn_metrics

    kind = "metric" if database.backend == "promagg" else "index"
    names, always = to_detail(source.id, kind)
    if not names:
        return {"note": "no name was learned in this database"}
    res = (learn_metrics if kind == "metric" else learn_indices)(run, source, database, deadline, progress=progress, only=names)
    keys = ("profiled", "not_due", "labels", "fields", "requests", "errors", "last_error", "stopped")
    return {"always read": always, **({"others": len(names) - always} if len(names) > always else {}), **{k: len(res[k]) if isinstance(res.get(k), dict) else res[k] for k in keys if res.get(k)}}


# --------------------------------------------------------------------------------------------- #
# the documents and the repositories
# --------------------------------------------------------------------------------------------- #
def documents(every: bool, seconds: float, progress: Any = None) -> dict[str, Any]:
    """(0.14.3) The wiki pages, the sites and the git repositories that were added read again: all of them when a person
    asks to learn (one at the same commit costs one request), else those due, and the repositories an older version cut to one
    file. Each one on its own; what could not be read is said with its reason."""
    from supagent.knowledge import docs as D
    from supagent.models import Doc

    end = time.time() + seconds
    due = {d.id for d in D.due_docs()}
    rows = [(d.id, d.title or d.url or str(d.id)) for d in db.session.query(Doc).filter(Doc.kind == "url", Doc.enabled.is_(True)).order_by(Doc.id)
            if every or d.id in due or (D.reader_of(d) == "bitbucket" and len(d.pages or []) == 1)]
    db.session.commit()
    if not rows:
        return {"note": "none is due"} if due or db.session.query(Doc.id).filter(Doc.kind == "url").first() else {
            "note": "no page and no repository is added (Teach)"}
    out: dict[str, Any] = {"read": 0, "files": 0}
    lost: list[str] = []
    for n, (ident, title) in enumerate(rows):
        if time.time() > end:
            out["left"] = len(rows) - n
            break
        said = f"{title} ({n + 1} of {len(rows)})"
        if progress is not None:
            progress(said)
        d = db.session.get(Doc, ident)
        if d is None:
            continue
        token = D.TELL.set((lambda how, said=said: progress(f"{said}: {how}")) if progress is not None else None)
        try:
            got = D.refresh(d)
        except Exception as ex:  # pylint: disable=broad-except   (one document never stops the others)
            if type(ex).__name__ in ("SoftTimeLimitExceeded", "TimeLimitExceeded"):
                raise
            db.session.rollback()
            log.warning("supagent learn: document %s (%s) was not read", ident, title, exc_info=True)
            got = {"status": "error", "error": f"{type(ex).__name__}: {ex}"[:200]}
        finally:
            D.TELL.reset(token)
        if got["status"] == "ok":
            out["read"] += 1
            out["files"] += int(got.get("pages") or 0)
            out["changed"] = out.get("changed", 0) + bool(got.get("changed"))
            log.info("supagent learn: document %s (%s): %s page(s) or file(s)", ident, title, got.get("pages"))
        elif got["status"] not in ("busy", "deleted"):
            lost.append(f"{title}: {got.get('error') or got['status']}")
    from supagent.light import inventory

    inventory._STATE.clear()
    if servers := len(inventory.known().hosts):
        out["servers_in_inventories"] = servers
    if lost:
        out.update(errors=len(lost), last_error="; ".join(lost)[:600])
    return out


# --------------------------------------------------------------------------------------------- #
# the run
# --------------------------------------------------------------------------------------------- #
def run_steps(run_id: int, username: str, databases: list[str] | None, steps: Any, stats: dict[str, Any], deadline: float, reason: str = "manual") -> str:
    """The steps of a run (learner.run_learning made it and closes it): "done", or "partial" when one failed."""
    from supagent.knowledge.learner import _flat, changes_by_type, databases_to_learn, in_order
    from supagent.knowledge.store import source_for
    from supagent.light import names as all_names

    most = 60.0 * max(1, int(setting("learn.step_minutes", 10) or 10))
    failed: list[str] = []

    def step(name: str, work: Callable[[], dict[str, Any]], database: str | None = None, at_most: float = most) -> dict[str, Any]:
        steps.begin(name, database)
        log.info("supagent learn: run %s: %s%s: started", run_id, name, f" ({database})" if database else "")
        res = isolated(run_id, username, work, max(30.0, min(at_most, most)))
        if res.get("error") or res.get("errors") or res.get("stopped"):
            failed.append(f"{name}{f' ({database})' if database else ''}")
        steps.end(**_flat(res))
        return res

    if not databases:
        stats["now"] = "dashboards"
        from supagent.light import cards

        for system in SYSTEMS:
            if switched_on(system) and configured(system):
                step(f"dashboards of {NAMES[system]}", lambda s=system: cards.sync([s], seconds=most - 20).get(s) or {})
    skipped: dict[str, str] = {}
    targets = [(d.id, d.database_name, d.backend) for d in in_order(databases_to_learn(databases, why=skipped))]
    if skipped:
        stats["skipped"] = skipped
    if not targets:
        stats["note"] = "no osagg or promagg database to learn (or none this user may read)"
    stats["plan"] = [n for _i, n, _b in targets]

    def of(database_id: int) -> tuple[Any, Any]:
        from superset.models.core import Database

        database = db.session.get(Database, database_id)
        source = source_for(database)
        db.session.commit()
        return database, source

    def names(database_id: int) -> dict[str, Any]:
        database, source = of(database_id)
        sid = source.id
        res = metric_names(sid, database, steps.update) if database.backend == "promagg" else \
            index_names(sid, database, steps.update, time.time() + most - 30)
        source = db.session.get(Source, sid)
        source.last_learned_at, source.stats = dt.datetime.utcnow(), {**res, "complete": not res.get("left") and not res.get("error")}
        db.session.commit()
        return res

    def more(database_id: int, until: float) -> dict[str, Any]:
        database, source = of(database_id)
        return details(db.session.get(Run, run_id), source, database, until, steps.update)

    for did, name, _b in targets:
        stats["now"] = name
        stats["databases"][name] = step("names, types and units", lambda d=did: names(d), name)
    if not databases:
        stats["now"] = "documents"
        stats["documents"] = step("wiki pages and git repositories", lambda: documents(reason != "schedule", most - 20, steps.progress))
    for i, (did, name, _b) in enumerate(targets):
        stats["now"] = name
        share = min(most, max(30.0, (deadline - time.time()) / (len(targets) - i)))
        if time.time() >= deadline:
            steps.begin("details: labels, fields and values", name)
            steps.end(note="no time left (learn.max_minutes): the next run begins with it")
            continue
        res = step("details: labels, fields and values", lambda d=did, u=time.time() + share - 10: more(d, u), name, share)
        stats["databases"][name] = {**stats["databases"].get(name, {}), **{f"details_{k}": v for k, v in res.items()}}
        with db.session.no_autoflush:
            source = db.session.query(Source).filter(Source.database_id == did).first()
        if source is not None:
            stats["databases"][name]["changes"] = changes_by_type(run_id, source.id)
        sid = source.id if source is not None else 0
        if sid and time.time() < deadline and all_names.needed(sid):
            res = step("all the names of servers, applications...", lambda d=did, s=sid, u=time.time() + min(share, 300) - 10:
                       all_names.read(s, of(d)[0], u, steps.update), name, min(share, 300))
            stats["databases"][name].update({f"all_{k}": v for k, v in res.items()})
    stats["now"] = "search"

    def search() -> dict[str, Any]:
        from supagent.knowledge.curated import apply_catalog
        from supagent.knowledge.index import index_knowledge

        apply_catalog()
        return index_knowledge(seconds=max(30.0, most - 60), progress=steps.progress)

    stats["index"] = step("documents, catalog and search index", search)

    def finder_index() -> dict[str, Any]:
        from supagent.light import finder

        ix = finder.index(fresh=True)
        return {"names": len(ix.names), "dashboards_and_panels": len(ix.boards)}

    step("the chat's finder", finder_index)

    def sorted_names() -> dict[str, Any]:
        from supagent.light import entities, texts

        texts.current(wait=True)                              # (0.16.1) read once, here, for every web process
        at = entities.atlas(fresh=True)
        return {**(at.what.counts() if at.what else {}), "kinds": len(at.kinds), "links": len(at.ties)}

    step("what each name is (server, application, component...)", sorted_names)
    if failed:
        stats["failed_steps"] = failed
    return "partial" if failed else "done"
