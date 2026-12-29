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

from superset import db

log = logging.getLogger(__name__)
LABELS, INDICES, DAYS = 4, 4, 7


@dataclass
class Found:
    where: dict[str, str] = field(default_factory=dict)       # {label or field: the name as written there}
    said: list[str] = field(default_factory=list)             # "38 metrics (label instance)", "12,400 records of logs-app (field host)"
    metrics: list[str] = field(default_factory=list)          # the metrics that hold it, the first ones
    whole: bool = True                                        # every place that could hold it answered
    places: list[tuple[str, int, str, str, str]] = field(default_factory=list)      # (0.20.1) as finder.Index.values keeps them: ("label" | "field", source, its name, metric or index, as written)
    held: dict[tuple[int, str], set[str]] = field(default_factory=dict)      # (source, label) -> the metrics that hold it; an empty set: it was asked, and none does


def _ways(name: str) -> tuple[str, str]:
    """(the name as the metrics may write it, in a pattern; the name alone). "srv-3" is srv-3.example.com too, and "srv-3.example.com" is srv-3 where nobody writes the domain; never
    srv-3 of another domain."""
    from supagent.light.entities import DOMAIN, PORT

    name = PORT.sub("", name.strip())
    m = DOMAIN.match(name.lower())
    short = name[:len(m.group(1))] if m and re.search(r"\d|-", m.group(1)) else ""

    def quoted(x: str) -> str:
        return re.escape(x).replace("\\", "\\\\").replace('"', '\\"')
    return (f"(?i:{quoted(name)}|{quoted(short)})(:[0-9]+)?" if short else f"(?i:{quoted(name)})([.].*)?(:[0-9]+)?"), short


def _one_way(written: set[str]) -> str:
    """How the metrics write it. (0.20.1) A server has a port for each of its exporters (srv-3:9100, srv-3:3000): its name without any, else its CPU is asked with the port of another one."""
    from supagent.light.entities import PORT

    return next(iter(written)) if len(written) == 1 else min((PORT.sub("", x) for x in written), key=lambda x: (len(x), x), default="")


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
    from supagent.sources import _promagg_connection, _run

    how, sid, own, parent = place
    source = db.session.get(Source, sid)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        raise PermissionError("you may not query its database")
    if how == "label":
        conn = _promagg_connection(database)
        db.session.commit()
        try:
            rx, _short = _ways(name)
            got = [s for s in conn.client.query(f'count by (__name__, {own}) ({{{own}=~"{rx}"}})', conn.zone.utc_ms(moment)) if s.labels.get(own)]
        finally:
            conn.close()
        metrics = sorted({s.labels.get("__name__") or "" for s in got} - {""})
        return _one_way({s.labels[own] for s in got}), metrics, f"{len(metrics):,} metric{'s' if len(metrics) > 1 else ''} (label {own})" if got else ""
    head = db.session.query(KObject.stats).filter_by(source_id=sid, kind="index", name=parent).first()
    t = ((head[0] if head else None) or {}).get("time_field")
    since = f"{_ident(t)} >= '{moment - dt.timedelta(days=DAYS):%Y-%m-%d %H:%M:%S}' AND " if t else ""
    written = ", ".join(_text(x) for n in (name, _ways(name)[1]) if n for x in dict.fromkeys((n, n.lower(), n.upper())))
    _c, rows, _more = _run(database, f"SELECT {_ident(own)}, COUNT(*) AS v FROM {_ident(parent)} WHERE {since}{_ident(own)} IN ({written}) "
                                     f"GROUP BY {_ident(own)} ORDER BY v DESC", 3, extract=False)
    rows = [(str(a), float(b)) for a, b in rows if a not in (None, "")]
    return (rows[0][0], [], f"{int(rows[0][1]):,} records of {parent} in {DAYS} days (field {own})") if rows else ("", [], "")


_KEPT: dict[tuple[str, str, tuple[int, ...]], tuple[float, Found]] = {}
KEPT_FOR = 300.0                                             # seconds that an answer is kept for the same person: a follow-up asks the same name


def find(name: str, username: str, sources: set[int], seconds: float = 4.0) -> Found:
    """(0.20.1) The answer of `_find`, kept a few minutes for this person, and learned by the finder: from then on the name is one like the others."""
    from supagent.light import finder

    key, at = (name.strip().lower(), username, tuple(sorted(sources))), time.monotonic()
    before = _KEPT.get(key)
    if before is not None and at - before[0] < KEPT_FOR:
        out = before[1]
    else:
        out = _find(name, username, sources, seconds)
        if len(_KEPT) > 2000:
            _KEPT.clear()
        if out.whole and out.where:
            _KEPT[key] = (at, out)
    if out.places:
        for n in dict.fromkeys((name, *(p[4] for p in out.places))):
            finder.index().learn(n, out.places, out.held)
    return out


def _find(name: str, username: str, sources: set[int], seconds: float) -> Found:
    from flask import current_app

    from supagent.common import now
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
        if hit is not None and place[0] == "label":
            out.held.setdefault((place[1], place[2]), set()).update(hit[1])
        if hit is None:
            out.whole = False
        elif hit[0]:
            out.places.append((place[0], place[1], place[2], place[3] or next(iter(hit[1]), ""), hit[0]))
            out.where.setdefault(place[2].lower(), hit[0])
            out.said += [hit[2]] if hit[2] not in out.said else []      # (two databases on the same metrics)
            out.metrics += [m for m in hit[1] if m not in out.metrics]
    return out
