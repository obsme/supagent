"""What the documents say of the names, read once for all (0.16.1).

Two things are asked of every page and file each time the map is made: what each name is said to be ("the server X", sorting.spoken)
and which names stand in one passage (evidence.mentions). On a large wiki with its repositories that is most of the map's time, and it was
done by each web process, cut after a few seconds: two processes could then say two things of one name.

It is read once in one pass, by the learning or by the first process that sees new documents, in the background, and kept in a row of
supagent_names that belongs to no database: the other processes load it. A small set of documents is read at once, as before."""

from __future__ import annotations

import base64
import datetime as dt
import json
import logging
import re
import threading
import time
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

import sqlalchemy as sa
from superset import db

log = logging.getLogger(__name__)
NUMBER = re.compile(r"[\d.,:/@+-]+")
INLINE, MOST = 1_500, 60_000               # pieces read while the map waits; at most
SECONDS = 120.0                            # in the background, or by the learning
ROW = {"source_id": 0, "how": "map", "parent": "", "name": "texts"}


@dataclass
class Texts:
    signature: str = ""
    said: dict[str, Counter[str]] = field(default_factory=dict)      # name -> {kind: documents that say it}
    pieces: dict[str, list[int]] = field(default_factory=dict)       # a precise name -> the pieces that hold it
    pages: list[int] = field(default_factory=list)                   # piece -> its page
    asked: set[str] | None = None                                    # the names `pieces` is kept for in this process (None: all)


_STATE: dict[str, Any] = {"texts": None, "thread": None, "alone": ""}      # "alone": what this process read and could not give the others
_LOCK = threading.Lock()


def _some() -> Any:
    from supagent.light.pages import KINDS
    from supagent.models import Chunk

    return db.session.query(Chunk).filter(Chunk.kind.in_(KINDS), Chunk.scope == "team")


def signature() -> tuple[str, int]:
    """(what the documents are now, how many pieces)."""
    from supagent.models import Chunk

    n, last, when = _some().with_entities(sa.func.count(Chunk.id), sa.func.max(Chunk.id), sa.func.max(Chunk.updated_at)).one()
    return f"{n}|{last}|{when}", int(n or 0)


def stamp() -> str:
    """What the map was made with: the documents, and the moment they were read when they are many."""
    from supagent.models import Names

    sign, n = signature()
    return sign if n <= INLINE else f"{sign}|{db.session.query(Names.read_at).filter_by(**ROW).scalar()}|{_STATE['alone']}"


def current(names: Iterable[str] = (), wait: bool = False) -> Texts:
    """The documents as they are now. Many of them and not read yet: what is known so far, and they are read in the background; `wait`:
    now (the learning). `names`: those of the map, the only ones a process keeps the passages of when the documents are many."""
    kept, names = _STATE["texts"], set(names)
    try:
        sign, n = signature()
        got = kept if kept is not None and kept.signature == sign and (kept.asked is None or names <= kept.asked) else None
        if got is None and n <= INLINE:
            got = read(sign)
        if got is None:
            got = _load(sign)
        if got is None and wait:
            got = read(sign)
            _keep(got)
        if got is None:
            _later()
            return kept or Texts()
        if n > INLINE and names and got.asked is None:
            from supagent.light.entities import _SHORT

            got.asked, got.pieces = names, {v: p for v, p in got.pieces.items() if _SHORT.get(v, v) in names}      # (srv-1.example.com, on the map srv-1)
    except Exception:  # pylint: disable=broad-except   (the names are judged on the other proofs, the map is drawn without the pages)
        db.session.rollback()
        log.warning("supagent: the documents were not read for the map", exc_info=True)
        return kept or Texts()
    _STATE["texts"] = got
    return got


def read(sign: str) -> Texts:
    from supagent.light.entities import _whole
    from supagent.light.evidence import GENERIC, PRECISE, TOKEN
    from supagent.light.sorting import spoken
    from supagent.models import Chunk

    t0, out = time.time(), Texts(sign)
    said: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    pages: dict[str, int] = {}
    for i, (ref, text) in enumerate(_some().with_entities(Chunk.ref, Chunk.text).order_by(Chunk.id.desc()).limit(MOST).yield_per(500)):
        if i % 50 == 49:
            time.sleep(0.001)                                 # (the requests of this process go first)
            if time.time() - t0 > SECONDS:
                log.warning("supagent: the map: %d pieces of the documents read in %d s, the older ones are left out", i, SECONDS)
                break
        page = pages.setdefault(str(ref).split("#")[0], len(pages))
        out.pages.append(page)
        for name, kind in spoken(text or ""):
            said[name][kind].add(page)
        here = set()
        for t in set(TOKEN.findall(text or "")):
            v = _whole(t)
            if 2 < len(v) < 90 and v not in GENERIC and v not in here and (PRECISE.search(v) or t.isupper()) and not NUMBER.fullmatch(v):
                here.add(v)
                out.pieces.setdefault(v, []).append(i)
    out.said = {n: Counter({k: len(p) for k, p in kinds.items()}) for n, kinds in said.items()}
    log.info("supagent: the map: %d pieces of the documents read in %.1f s", len(out.pages), time.time() - t0)
    return out


def _keep(got: Texts) -> bool:
    """For the other processes, and for this one after a restart. (A mapping: an older supagent that reads this row sees two words.)"""
    from supagent.models import Names

    try:
        data = json.dumps({"signature": got.signature, "said": got.said, "pieces": got.pieces, "pages": got.pages}, separators=(",", ":"))
        row = db.session.query(Names).filter_by(**ROW).one_or_none() or Names(**ROW)
        row.read_at = dt.datetime.utcnow()
        row.held, row.total = {"signature": got.signature, "data": base64.b64encode(zlib.compress(data.encode(), 6)).decode()}, len(got.pages)
        db.session.add(row)
        db.session.commit()
        return True
    except Exception:  # pylint: disable=broad-except   (each process reads them then)
        db.session.rollback()
        log.warning("supagent: what the documents say was not kept for the other processes", exc_info=True)
        return False


def _load(sign: str) -> Texts | None:
    from supagent.models import Names

    row = db.session.query(Names.held).filter_by(**ROW).first()
    if row is None or not isinstance(row[0], dict) or row[0].get("signature") != sign:
        return None
    d = json.loads(zlib.decompress(base64.b64decode(row[0]["data"])))
    return Texts(sign, {n: Counter(c) for n, c in d["said"].items()}, d["pieces"], d["pages"])


def _later() -> None:
    """Read in the background, one at a time for a process."""
    from flask import current_app

    app = current_app._get_current_object()                   # type: ignore[attr-defined]

    def work() -> None:
        try:
            with app.app_context():
                try:
                    sign = signature()[0]
                    if _load(sign) is None:                   # (another process may have read them)
                        got = read(sign)
                        if not _keep(got):                    # (this process has them all the same)
                            _STATE.update(texts=got, alone=sign)
                finally:
                    db.session.remove()
        except Exception:  # pylint: disable=broad-except
            log.warning("supagent: the documents were not read for the map", exc_info=True)
    with _LOCK:
        if _STATE["thread"] is None or not _STATE["thread"].is_alive():
            _STATE["thread"] = threading.Thread(target=work, daemon=True, name="supagent-map-texts")
            _STATE["thread"].start()
