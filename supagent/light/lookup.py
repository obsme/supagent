"""One exact name asked of the data themselves (0.14.3): the metrics (promagg) and the indices (osagg) say in a second or two
whether they hold it. The names learned are lists, and a long list is cut: "I do not know this server" is said only after the
sources were asked. A few small queries at the same time, under one time limit, as the person who asks."""

from __future__ import annotations

import datetime as dt
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from superset import db

log = logging.getLogger(__name__)
LABELS, INDICES, DAYS = 4, 4, 7


@dataclass
class Found:
    where: dict[str, str] = field(default_factory=dict)       # {label or field: the name as written there}
    said: list[str] = field(default_factory=list)             # "38 metrics (label instance)", "12,400 records of logs-app (field host)"
    metrics: list[str] = field(default_factory=list)          # the metrics that hold it, the first ones
    whole: bool = True                                        # every place that could hold it answered


def _places(sources: set[int]) -> list[tuple[str, int, str, str]]:
    """Where the servers and the other things with long lists are held: (how, source, name, index), the labels first."""
    from supagent.light import entities as E
    from supagent.light.evidence import weak

    out: dict[tuple[str, int, str, str], int] = {}
    for k in E.atlas().kinds.values():
        servers = k.label.split(" (")[0] == "Servers"
        for h in k.holders:
            if h.source in sources and (servers or h.cut) and not h.role:
                out[(h.how, h.source, h.name, h.parent)] = (not servers) + 2 * weak(h)
    ranked = sorted(out, key=lambda p: (out[p], p[3], p[2]))
    return [p for p in ranked if p[0] == "label"][:LABELS] + [p for p in ranked if p[0] == "field"][:INDICES]


def _ask(place: tuple[str, int, str, str], name: str, moment: dt.datetime) -> tuple[str, list[str], str]:
    """(the name as written there or "", the metrics that hold it, what is said of it)."""
    from superset.models.core import Database

    from supagent.light.measures import _ident, _text
    from supagent.models import KObject, Source
    from supagent.security import can_use_database
    from supagent.tools import _promagg_connection, _run

    how, sid, own, parent = place
    source = db.session.get(Source, sid)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        raise PermissionError("you may not query its database")
    if how == "label":
        conn = _promagg_connection(database)
        db.session.commit()
        try:
            rx = "(?i:" + re.escape(name).replace("\\", "\\\\").replace('"', '\\"') + ")([.].*)?(:[0-9]+)?"
            got = [s for s in conn.client.query(f'count by (__name__, {own}) ({{{own}=~"{rx}"}})', conn.zone.utc_ms(moment)) if s.labels.get(own)]
        finally:
            conn.close()
        metrics = sorted({s.labels.get("__name__") or "" for s in got} - {""})
        return (got[0].labels[own] if got else ""), metrics, f"{len(metrics):,} metric{'s' if len(metrics) > 1 else ''} (label {own})" if got else ""
    head = db.session.query(KObject.stats).filter_by(source_id=sid, kind="index", name=parent).first()
    t = ((head[0] if head else None) or {}).get("time_field")
    since = f"{_ident(t)} >= '{moment - dt.timedelta(days=DAYS):%Y-%m-%d %H:%M:%S}' AND " if t else ""
    written = ", ".join(_text(x) for x in dict.fromkeys((name, name.lower(), name.upper())))
    _c, rows, _more = _run(database, f"SELECT {_ident(own)}, COUNT(*) AS v FROM {_ident(parent)} WHERE {since}{_ident(own)} IN ({written}) "
                                     f"GROUP BY {_ident(own)} ORDER BY v DESC", 3, extract=False)
    rows = [(str(a), float(b)) for a, b in rows if a not in (None, "")]
    return (rows[0][0], [], f"{int(rows[0][1]):,} records of {parent} in {DAYS} days (field {own})") if rows else ("", [], "")


def find(name: str, username: str, sources: set[int], seconds: float = 4.0) -> Found:
    from flask import current_app

    from supagent.agent import now
    from supagent.security import acting_as

    out, places, moment = Found(), _places(sources), now()
    got: dict[int, tuple[str, list[str], str] | None] = {}
    app = current_app._get_current_object()
    db.session.commit()

    def work(i: int, place: tuple[str, int, str, str]) -> None:
        with app.app_context():
            try:
                with acting_as(username):
                    got[i] = _ask(place, name, moment)
            except Exception as ex:  # pylint: disable=broad-except   (the other places are asked)
                db.session.rollback()
                log.info("supagent: %s was not looked for in %s: %s", name, "/".join(str(x) for x in place[1:]), ex)
                got[i] = None
            finally:
                db.session.remove()

    threads = [threading.Thread(target=work, args=x, daemon=True, name=f"supagent-lookup-{x[0]}") for x in enumerate(places)]
    for th in threads:
        th.start()
    end = time.time() + seconds
    for th in threads:
        th.join(max(0.0, end - time.time()))
    for i, place in enumerate(places):
        hit = got.get(i)
        if hit is None:
            out.whole = False
        elif hit[0]:
            out.where.setdefault(place[2].lower(), hit[0])
            out.said += [hit[2]] if hit[2] not in out.said else []      # (two databases on the same metrics)
            out.metrics += [m for m in hit[1] if m not in out.metrics]
    return out
