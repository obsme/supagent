"""Searching the knowledge for a question: words (PostgreSQL full-text search, built in) and
meaning (vectors of the embedding model, when one is set), ranks fused; with the knowledge store
(pgstore, 0.6) BM25, near spellings and pgvector in PostgreSQL instead. Only what the user may
see is searched: pieces about databases the user may query, the team's pieces and the user's
own (personal notes); the filter is applied before ranking.

Used by the chat for the names near a question by meaning (light/finder.by_meaning), by the Data dictionary's Search tab and by
`superset supagent search`."""

from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import and_, func, or_
from superset import db

from supagent.models import Chunk

log = logging.getLogger(__name__)
RRF = 60
VECTOR_FLOOR = 0.35     # a piece found by meaning only must be at least this close (cosine)...
# what is searched: the kinds of pieces made today (index.py). Those an older version left (its charts, memories, learned
# answers) stay in the table until the next learning removes them, and nobody finds them meanwhile
KINDS = ("metric", "index", "doc", "glossary", "rule", "guide", "formula", "teamnote")
VECTOR_MARGIN = 0.2     # ... and not far behind the closest one: a weak neighbour is noise, not knowledge


def _allowed_query(kinds: tuple[str, ...] | None = None) -> Any:
    from flask import g

    from supagent.knowledge.curated import sources_of_user
    from supagent.security import group_scopes, visible_databases

    user_id = getattr(getattr(g, "user", None), "id", None)
    sources = [s.id for s in sources_of_user()] or [-1]
    dbs = list(visible_databases()) or [-1]
    q = (db.session.query(Chunk)
         .filter(or_(Chunk.source_id.is_(None), Chunk.source_id.in_(sources)))
         .filter(or_(Chunk.database_id.is_(None), Chunk.database_id.in_(dbs)))
         .filter(or_(Chunk.scope == "team", and_(Chunk.scope == "user", Chunk.user_id == user_id),
                     Chunk.scope.in_(group_scopes() or ["-"]))))     # a group's notes: its members'
    return q.filter(Chunk.kind.in_(kinds or KINDS))


def _terms(query: str) -> list[str]:
    from supagent.knowledge.words import STOP, stem

    words = [stem(w) for w in re.findall(r"[a-z0-9_]+", (query or "").lower())]
    return [w for w in dict.fromkeys(words) if w not in STOP and len(w) > 1][:24]


def _lexical(q: Any, terms: list[str], limit: int = 50) -> list[int]:
    if not terms:
        return []
    if db.engine.dialect.name == "postgresql":
        doc = func.to_tsvector("simple", func.coalesce(Chunk.title, "") + " " + func.coalesce(Chunk.text, ""))
        tsq = func.to_tsquery("simple", " | ".join(f"{re.sub(r'[^a-z0-9_]', '', t)}:*" for t in terms))
        rows = (q.filter(doc.op("@@")(tsq)).with_entities(Chunk.id, func.ts_rank_cd(doc, tsq).label("r"))
                .order_by(func.ts_rank_cd(doc, tsq).desc()).limit(limit).all())
        return [r[0] for r in rows]
    scored = []                                   # other databases: words counted here
    for c in q.limit(20000):
        text = f"{c.title} {c.text}".lower()
        hits = sum(1 for t in terms if t in text)
        if hits:
            scored.append((hits, c.id))
    return [cid for _h, cid in sorted(scored, key=lambda x: -x[0])[:limit]]


ITEM_REF = re.compile(r"(object|entry|doc|note):\d+")


def link_of(ref: str) -> dict[str, str] | None:
    """Where a piece is read or edited: its place in the Data dictionary (#open/<ref>, which the page opens: an index or a
    metric, what the team wrote, a note, a document)."""
    from urllib.parse import quote

    kind, _, rest = (ref or "").partition(":")
    base = rest.split("#", 1)[0]
    if kind in ("object", "entry", "doc", "note") and base.split(":")[0].isdigit():
        return {"href": "#open/" + quote(f"{kind}:{base.split(':')[0]}", safe=""), "where": "dictionary"}
    return None


def _piece_order(c: Any) -> tuple:
    """A piece's place in its item: doc:4#7 (its number), doc:4#<page>-7 (its page, then its number in it)."""
    tail = c.ref.rsplit("#", 1)[-1] if "#" in c.ref else ""
    if tail.isdigit():
        return ("", int(tail))
    page, _, n = tail.rpartition("-")
    return (page, int(n) if n.isdigit() else 0)


def item(ref: str) -> dict[str, Any] | None:
    """One piece of the knowledge as the search sees it (its parts joined), for a user who may search it."""
    ref = (ref or "").strip()
    if not ITEM_REF.fullmatch(ref):
        return None
    q = _allowed_query().filter(or_(Chunk.ref == ref, Chunk.ref.like(f"{ref}#%")))
    rows = sorted(q.limit(200).all(), key=lambda c: (len(c.ref), c.ref))
    if not rows:
        return None
    first = rows[0]
    parts = sorted(rows, key=_piece_order)
    return {"ref": ref, "kind": first.kind, "title": first.title, "text": "\n\n".join(c.text or "" for c in parts),
            "link": link_of(ref)}


def search(query: str, k: int = 12, kinds: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
    """The pieces for a query, best first (those of `kinds` only), each with how it was found ("via")."""
    from supagent.knowledge import embeddings as E, pgstore
    from supagent.knowledge.spelling import correct

    words_query = correct(query)["query"]          # a misspelled word read as the knowledge spells it (0.9.6)
    if pgstore.active():                          # the knowledge store (0.6): BM25, near spellings, pgvector
        try:
            return pgstore.search(query, k, kinds=kinds, n=k, words_query=words_query)
        except Exception as ex:  # pylint: disable=broad-except   (the search of 0.5 answers)
            log.warning("supagent search: the store failed, searched without it: %s", str(ex)[:300])
    q = _allowed_query(kinds)
    found: list[tuple[int, int, str]] = []                # (chunk, rank, list)
    by_words = _lexical(q, _terms(words_query), max(50, k))
    found += [(cid, rank, "words") for rank, cid in enumerate(by_words)]
    by_meaning: set[int] = set()
    if E.enabled():
        try:
            allowed = {cid for (cid,) in q.with_entities(Chunk.id)}
            qv = E.embed([query])[0]
            hits = E.nearest(qv, allowed, max(50, k))
            floor = max(VECTOR_FLOOR, (hits[0][1] - VECTOR_MARGIN) if hits else 0.0)
            words = set(by_words)
            for rank, (cid, score) in enumerate(hits):
                if score < floor and cid not in words:       # a weak neighbour found by meaning only
                    continue
                by_meaning.add(cid)
                found.append((cid, rank, "meaning"))
        except Exception as ex:  # pylint: disable=broad-except   (words still work)
            log.warning("supagent search: vectors not used: %s", ex)
    ranks: dict[int, float] = {}
    if found:
        for cid, rank, _list in found:
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (RRF + rank)
    best = sorted(ranks.items(), key=lambda x: -x[1])[:k + 10]
    if not best:
        return []
    rows = {c.id: c for c in db.session.query(Chunk).filter(Chunk.id.in_([cid for cid, _s in best]))}
    best = [(cid, sc) for cid, sc in best if cid in rows][:k]
    words_found = set(by_words)
    out = []
    for cid, score in best:
        c = rows.get(cid)
        if c is not None:
            via = "words and meaning" if cid in words_found and cid in by_meaning else \
                ("words" if cid in words_found else "meaning")
            out.append({"ref": c.ref, "kind": c.kind, "title": c.title, "text": c.text, "score": round(score, 4),
                        "via": via})
    return out
