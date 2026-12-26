"""All the names of the things that are watched (0.14.0).

The learning keeps the values of a label or a field up to 1,000; beyond, a sample or nothing: right for an id, wrong for
the servers of a big platform. Here every name of a kind of thing (servers, pods, applications...: light.entities) that was
cut is read once per learning, one request per label or field, and kept in one row: 5,000 servers are 60 KB, not once per
metric. The map lists and finds them, and the chat knows that srv-4242 is one."""

from __future__ import annotations

import datetime as dt
import logging
import time
from collections import defaultdict
from typing import Any

import sqlalchemy as sa
from superset import db

log = logging.getLogger(__name__)
LABEL_MOST, FIELD_MOST = 50_000, 10_000       # names kept of one label, of one field (the most frequent ones)
FIELDS, METRICS = 24, 20                      # fields read per database; metrics a label is read from


def wanted(source_id: int) -> tuple[dict[str, list[str]], list[tuple[str, str]]]:
    """({label: metrics to read it from}, [(index, field)]): the names of things the learning did not keep whole."""
    from supagent.light.entities import _number, is_thing
    from supagent.light.learning import on_dashboards
    from supagent.models import KObject

    known: dict[str, bool] = {}

    def thing(name: str) -> bool:
        if name not in known:
            known[name] = is_thing(name)
        return known[name]

    base = db.session.query(KObject.name, KObject.parent, KObject.stats).filter(KObject.source_id == source_id, KObject.gone_at.is_(None))
    shown = on_dashboards("metric")
    metrics: dict[str, list[str]] = defaultdict(list)
    cut: set[str] = set()
    for name, parent, stats in base.filter(KObject.kind == "label").yield_per(5000):
        if not thing(name):
            continue
        stats = stats or {}
        metrics[name].append(parent)
        if stats.get("partial") or stats.get("sample") or _number(stats.get("cardinality")) > len(stats.get("values") or []):
            cut.add(name)
    labels = {n: sorted(dict.fromkeys(metrics[n]), key=lambda m: -shown.get(str(m).lower(), 0))[:METRICS] for n in sorted(cut)}
    indices = on_dashboards("index")
    fields = [(parent, name) for name, parent, stats in base.filter(KObject.kind == "field").yield_per(5000)
              if thing(name) and _number((stats or {}).get("cardinality")) > len((stats or {}).get("values") or [])]
    fields.sort(key=lambda x: (-indices.get(str(x[0]).lower(), 0), x))
    return labels, fields[:FIELDS]


def needed(source_id: int) -> bool:
    """Something was cut, or a list kept earlier is of no more use (it would hide the fresh one)."""
    from supagent.models import Names

    return any(wanted(source_id)) or db.session.query(Names.id).filter(Names.source_id == source_id).first() is not None


def _of_label(conn: Any, name: str, metrics: list[str], now_ms: int) -> tuple[list[str], int]:
    got = conn.client.label_values(name, metrics or None, now_ms - 86_400_000, now_ms)
    return sorted(str(v) for v in got if v)[:LABEL_MOST], len(got)


def _of_field(database: Any, index: str, name: str, source_id: int, moment: dt.datetime) -> tuple[list[str], int]:
    from supagent.light.measures import _ident
    from supagent.models import KObject
    from supagent.sources import _run

    row = db.session.query(KObject.stats).filter_by(source_id=source_id, kind="index", name=index).first()
    t = ((row[0] if row else None) or {}).get("time_field")
    when = f" WHERE {_ident(t)} >= '{moment - dt.timedelta(days=30):%Y-%m-%d %H:%M:%S}'" if t else ""
    _c, rows, more = _run(database, f"SELECT {_ident(name)}, COUNT(*) AS v FROM {_ident(index)}{when} GROUP BY {_ident(name)} ORDER BY v DESC", FIELD_MOST, extract=False)
    got = [str(v) for v, _n in rows if v not in (None, "")]
    return got, len(got) + (1 if more else 0)


def read(source_id: int, database: Any, until: float, progress: Any = None) -> dict[str, Any]:
    """Reads and keeps them for one database; {} when nothing was cut. One that fails is said, the others go on."""
    from supagent.common import now
    from supagent.light.reading import _short
    from supagent.models import Names
    from supagent.sources import _promagg_connection

    labels, fields = wanted(source_id)
    todo: list[tuple[str, str, str]] = [("label", "", n) for n in labels] if database.backend == "promagg" else [("field", p, n) for p, n in fields]
    out: dict[str, Any] = {}
    if todo:
        kept, errors, last, moment = 0, 0, "", now()
        conn = _promagg_connection(database) if database.backend == "promagg" else None
        db.session.commit()
        try:
            for i, (how, parent, name) in enumerate(todo):
                if time.time() > until:
                    out["left"] = len(todo) - i
                    break
                try:
                    values, total = _of_label(conn, name, labels[name], conn.now_ms()) if how == "label" else \
                        _of_field(database, parent, name, source_id, moment)
                except Exception as ex:  # pylint: disable=broad-except   (the next label or field is read)
                    db.session.rollback()
                    errors, last = errors + 1, f"{name}: {_short(ex)}"
                    log.warning("supagent learn: the names of %s %s were not read: %s", how, name, ex)
                    continue
                row = db.session.query(Names).filter_by(source_id=source_id, how=how, parent=parent, name=name).one_or_none()
                if row is None:
                    row = Names(source_id=source_id, how=how, parent=parent, name=name)
                    db.session.add(row)
                row.held, row.total, row.read_at = values, total, dt.datetime.utcnow()
                db.session.commit()
                kept += len(values)
                if progress:
                    progress(names=kept)
        finally:
            if conn is not None:
                conn.close()
        out.update({"labels" if database.backend == "promagg" else "fields": len(todo), "names": kept, **({"errors": errors, "last_error": last} if errors else {})})
    keep = set(todo)
    for row in db.session.query(Names).filter(Names.source_id == source_id):      # no more cut, or gone
        if (row.how, row.parent, row.name) not in keep:
            db.session.delete(row)
    db.session.commit()
    return out


def kept() -> dict[tuple[str, int, str, str], tuple[list[str], int]]:
    """{(how, source, name, index or ""): (the names, how many there are)}; {} before the tables are upgraded."""
    from supagent.models import Names

    try:
        return {(r.how, r.source_id, r.name, r.parent or ""): (list(r.held or []), r.total or 0) for r in db.session.query(Names).filter(Names.source_id > 0)}
    except sa.exc.DatabaseError:
        db.session.rollback()
        return {}


def signature() -> str:
    from supagent.models import Names

    try:
        return "|".join(str(x) for x in db.session.query(sa.func.count(Names.id), sa.func.max(Names.read_at)).filter(Names.source_id > 0).one())      # (0: texts.py)
    except sa.exc.DatabaseError:
        db.session.rollback()
        return ""
