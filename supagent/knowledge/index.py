"""The searchable pieces of knowledge (supagent_chunk), kept in step with what they come from:

  metric / index   one piece per metric or index (its labels or fields summarised in it; one
                   piece per field would cost hundreds of thousands of embeddings on OTel data)
  rule / note / glossary / formula   the catalog's text entries (notes cut into parts)
  recipe           the learned answers (marked Helpful or confirmed by an admin)
  memory           the preferences, rules and facts of a user or of the team (active ones)
  doc              the parts of the documents and sites (page by page, each with its address)

`sync()` writes the pieces whose text changed (and removes the ones whose origin is gone):
cheap, done after a learning run, a catalog change, an answer. `embed_pending()` gives the new
or changed pieces their vector (the embedding model), a batch at a time.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
import threading
import time
from typing import Any, Callable, Iterator

from sqlalchemy import or_
from sqlalchemy.orm import load_only
from superset import db

from supagent import settings
from supagent.models import Chunk, Doc, Entry, KObject, Memory, Recipe

log = logging.getLogger(__name__)
PART_CHARS = 1500
OVERLAP = 200


def _hash(*parts: Any) -> str:
    return hashlib.sha256("\x1f".join(str(p or "") for p in parts).encode()).hexdigest()[:40]


def split_text(text: str, size: int = PART_CHARS, overlap: int = OVERLAP) -> list[str]:
    """Parts of about `size` characters, cut at paragraph or sentence ends, overlapping a little (from a word's
    start)."""
    text = (text or "").strip()
    if len(text) <= size:
        return [text] if text else []
    parts, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = max(text.rfind("\n\n", start, end), text.rfind(". ", start, end))
            if cut > start + size // 2:
                end = cut + 1
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        nxt = max(end - overlap, start + 1)
        space = text.find(" ", nxt, end)
        start = space + 1 if space >= 0 else nxt
    return [p for p in parts if p]


HEADING = re.compile(r"^(#{1,6})[ \t]+(.+)$")   # (0.11.0) its closing #s taken off by _heading_text: as a
#                                                 pattern, a heading with a long run of spaces took minutes
HEADING_ATTRS = re.compile(r"\{[:#][^}]*\}\s*$")     # {: .label} {#an-id} after a heading (kramdown, Pandoc;
#                                                 the spaces before it stripped after: a long run took minutes)
FENCE = re.compile(r"^[ \t]*(```|~~~)")
SHORT_SECTION = 300      # a section shorter than this (a heading and a line) goes with the next one
PACK_SIBLINGS = True     # the sections that follow (siblings too) go together while they fit
SECTION_CHARS = 2000     # a section and the ones after it together, up to this (2,000 rather than 1,500: 26%
#                          fewer pieces, words scattered over a section found better, topics the same)


def _heading_text(rest: str) -> str:
    """A heading's text without its closing #s and the spaces around them ("## Title ##": Title), at least its first
    character (as the pattern (.+?)[ \t]*#*[ \t]*$ took it, without its backtracking)."""
    return rest.rstrip(" \t").rstrip("#").rstrip(" \t") or rest[:1]


def sections(text: str) -> list[tuple[list[str], str]]:
    """The sections of a Markdown text, in order: (the headings above it, the outermost first, its own last; its text
    from its heading line). A text with no heading is one section under none. A heading inside a code block is not
    one."""
    out: list[tuple[list[str], str]] = []
    path: list[tuple[int, str]] = []
    here: list[str] = []
    lines: list[str] = []
    fence = None
    for line in (text or "").split("\n"):
        m = None
        f = FENCE.match(line)
        if f:
            fence = None if fence == f.group(1) else (fence or f.group(1))
        elif fence is None:
            m = HEADING.match(line)
        if m:
            if "".join(lines).strip():
                out.append((here, "\n".join(lines).strip()))
            level, title = len(m.group(1)), HEADING_ATTRS.sub("", _heading_text(m.group(2))).strip()
            path = [(lv, t) for lv, t in path if lv < level] + [(level, title)]
            here, lines = [t for _lv, t in path], []
        lines.append(line)
    if "".join(lines).strip():
        out.append((here, "\n".join(lines).strip()))
    return out


def split_sections(text: str, size: int | None = None, overlap: int = OVERLAP) -> list[tuple[str, str]]:
    """Parts of a text cut at its sections (Markdown headings) first: (the headings of the part, "A \u203a B", ""
    for none; its text). A section and the sections under it go together while they fit in `size`; a section too long
    is cut as split_text cuts, each part under its headings; a short section (a heading and a line) goes with the
    next one. A text with no heading: split_text's parts."""
    size = size or SECTION_CHARS
    secs = sections(text)
    if len(secs) <= 1 and not (secs and secs[0][0]):
        return [("", p) for p in split_text(text, size, overlap)]
    out: list[tuple[str, str]] = []
    cur: list[tuple[list[str], str]] = []

    def flush() -> None:
        if not cur:
            return
        head = cur[0][0]
        others = [p[-1] for p, _t in cur[1:] if p and p[:len(head)] != head]     # a sibling taken along
        label = " \u203a ".join(head) + ("".join(f" \u00b7 {t}" for t in others[:3]) if others else "")
        out.append((label, "\n\n".join(t for _p, t in cur)))
        cur.clear()

    for path, body in secs:
        if len(body) > size:
            flush()
            for part in split_text(body, size, overlap):
                out.append((" \u203a ".join(path), part))
            continue
        if cur:
            length = sum(len(t) + 2 for _p, t in cur)
            head = cur[0][0]
            under = len(path) > len(head) and path[:len(head)] == head
            if length + len(body) > size or not (under or length < SHORT_SECTION or PACK_SIBLINGS):
                flush()
        cur.append((path, body))
    flush()
    return out


CODE_LANGS = {"python", "java", "kotlin", "scala", "groovy", "javascript", "typescript", "go", "rust", "csharp", "ruby",
              "php", "shell", "powershell"}


def split_code(text: str, symbols: list[dict[str, Any]], size: int = PART_CHARS) -> list[tuple[str, str]]:
    """A source file cut at its declarations (0.10): its top-level functions, classes and methods (from its outline),
    the lines before the first one (its imports, its constants) a part of their own; small neighbours go together
    while they fit in `size`, a long one is cut as split_text cuts; each part named by the symbols it holds."""
    lines = (text or "").split("\n")
    starts = []
    for sym in symbols or []:
        ln = int(sym.get("line") or 0)
        if sym.get("kind") in ("function", "class") and 1 <= ln <= len(lines):
            indent = len(lines[ln - 1]) - len(lines[ln - 1].lstrip())
            while ln > 1 and lines[ln - 2].lstrip().startswith(("@", "#", "//", "/*", "*", '"""')):
                ln -= 1                                  # its decorators and the comment above it go with it
            if indent <= 4:
                starts.append((ln, sym["name"]))
    starts = sorted(dict(sorted(starts, reverse=True)).items()) if starts else []
    if not starts:
        return [("", p) for p in split_text(text, size)]
    blocks: list[tuple[str, str]] = []
    if starts[0][0] > 1:
        head = "\n".join(lines[:starts[0][0] - 1]).strip()
        if head:
            blocks.append(("", head))
    for i, (ln, name) in enumerate(starts):
        end = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(lines)
        body = "\n".join(lines[ln - 1:end]).rstrip()
        if body.strip():
            blocks.append((name, body))
    out: list[tuple[str, str]] = []
    cur_names: list[str] = []
    cur: list[str] = []
    for name, body in blocks:
        if len(body) > size:
            if cur:
                out.append((", ".join(cur_names), "\n\n".join(cur)))
                cur, cur_names = [], []
            out += [(name, part) for part in split_text(body, size)]
            continue
        if cur and sum(len(x) + 2 for x in cur) + len(body) > size:
            out.append((", ".join(cur_names), "\n\n".join(cur)))
            cur, cur_names = [], []
        cur.append(body)
        if name:
            cur_names.append(name)
    if cur:
        out.append((", ".join(cur_names), "\n\n".join(cur)))
    return out


def _unit_context(doc_id: int) -> dict[str, Any]:
    """The units of a document as understood (0.10): their part and summary, by their key."""
    try:
        from supagent.models import KUnit

        return {u.ukey: {"owner": u.owner, "summary": u.summary, "lang": u.lang, "symbols": (u.outline or {}).get("symbols")}
                for u in db.session.query(KUnit).filter(KUnit.doc_id == doc_id)}
    except Exception:  # pylint: disable=broad-except   (an older schema: the pieces as before)
        db.session.rollback()
        return {}


# --------------------------------------------------------------------------- #
# the pieces
# --------------------------------------------------------------------------- #
def _object_pieces(only: set[int] | None = None) -> Iterator[dict[str, Any]]:
    """One piece per metric and index (`only`: of these ids)."""
    from supagent.knowledge.experience import COUNTER_SUFFIXES, counter_formulas

    tops = db.session.query(KObject).filter(KObject.kind.in_(("metric", "index")), KObject.gone_at.is_(None))
    if only is not None:
        tops = tops.filter(KObject.id.in_(list(only) or [-1]))
    tops = tops.all()
    kids_q = db.session.query(KObject).filter(KObject.kind.in_(("label", "field")), KObject.gone_at.is_(None))
    if only is not None:                                   # the children of these only
        kids_q = kids_q.filter(KObject.source_id.in_({o.source_id for o in tops} or {-1}),
                               KObject.parent.in_({o.name for o in tops} or {""}))
    children: dict[tuple[int, str], list[KObject]] = {}
    for o in kids_q:
        children.setdefault((o.source_id, o.parent), []).append(o)
    for o in tops:
        st = o.stats or {}
        kids = children.get((o.source_id, o.name), [])
        lines = [f"{o.kind} {o.name}" + (f" ({o.metric_type}{', ' + o.unit if o.unit else ''})" if o.metric_type
                                           else ""),
                 (o.description or "").strip()]
        if o.synonyms:
            lines.append("also called: " + ", ".join(map(str, o.synonyms)))
        if o.category:
            lines.append(f"category: {o.category}")
        # no counts here (series, documents: they change every run, and a changed text is embedded
        # again): the text changes when the meaning does
        if st.get("time_field"):
            lines.append(f"time field {st['time_field']}")
        if st.get("kind"):                   # logs and their shipper, spans... (0.9.5: found by what they are)
            from supagent.knowledge.indexkinds import line as kind_line

            lines.append(kind_line(st["kind"]))
        if st.get("data_stream"):
            lines.append("a data stream (rolled over into hidden backing indices)")
        others = [n["name"] for n in st.get("names") or []] + [p["name"] for p in st.get("parts") or []]
        if others:                           # its other names and the aliases on a part of it (0.9.5)
            lines.append("also reached as: " + ", ".join(others))
        same = sorted({m.group(1) for s in st.get("same_events") or [] for m in [re.search(r'also in "([^"]+)"', s)] if m})
        if same:
            lines.append("the same events as: " + ", ".join(same))
        said = st.get("data_says") or {}
        if said.get("increases_only"):
            lines.append("its values only increase: it counts (its increase over a period, never its value)")
        if said.get("goes_down"):
            lines.append("a level, not a count (its values go up and down)")
        kid_word = "labels" if o.kind == "metric" else "fields"
        from supagent.knowledge.values import learned_whole

        whole = learned_whole(st)
        described = []
        for k in sorted(kids, key=lambda x: x.name)[:120]:
            item = k.name
            if k.description:
                item += f" ({k.description[:120]})"
            elif (k.stats or {}).get("computed"):
                item += f" ({k.stats['computed']})"
            kst = k.stats or {}
            vals = kst.get("values") or []
            if vals and len(vals) <= 20 and not kst.get("partial"):     # every value, not a sample
                item += ": " + ", ".join(sorted(map(str, vals))[:8])
                if o.kind == "index" and not whole:   # (0.10.9) an index learned on a sample: the values seen there
                    item += " (seen in a sample; others may exist)"
            described.append(item)
        if described:
            lines.append(f"{kid_word}: " + "; ".join(described))
        if o.kind == "metric":
            if o.metric_type in ("counter", "histogram", "summary") or o.name.endswith(COUNTER_SUFFIXES):
                lines.append("SQL: a counter: use the column rate (per second) or increase (per time bucket); "
                             "value is cumulative, never SUM or AVG it")
            formulas = counter_formulas(o.name)
            if formulas:
                lines.append("formulas (catalog): " + " | ".join(formulas)[:900])
        yield {"ref": f"object:{o.id}", "kind": o.kind, "source_id": o.source_id, "title": f"{o.kind} {o.name}",
               "text": "\n".join(x for x in lines if x)[:4000]}


def _entry_pieces() -> Iterator[dict[str, Any]]:
    from supagent.knowledge.glossary import entry_terms

    for e in db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.enabled.is_(True),
                                            Entry.classification.in_(("rule", "guide", "glossary", "formula"))):
        # a formula the agent learned on a database: found only by the users who may query it
        database_id = (e.evidence or {}).get("database_id") if e.origin and e.classification == "formula" else None
        terms = entry_terms(e) if e.classification == "glossary" else []
        for ref, term, definition in terms:            # a term, its own piece: found for its own words
            yield {"ref": ref, "kind": "glossary", "database_id": None,
                   "title": f"{term} ({e.category or 'glossary'})", "text": f"{term}: {definition}"}
        if terms:
            continue
        for i, (where, part) in enumerate(split_sections(e.content or "")):
            yield {"ref": f"entry:{e.id}#{i}", "kind": e.classification, "database_id": database_id,
                   "title": _titled(e.title, where, f" ({e.category})" if e.category else ""), "text": part}


def _recipe_pieces() -> Iterator[dict[str, Any]]:
    from supagent.knowledge.experience import USED

    for r in db.session.query(Recipe).filter(Recipe.status.in_(USED)):
        yield {"ref": f"recipe:{r.id}", "kind": "recipe", "database_id": r.database_id or 0,   # unknown: nobody
               "title": f"answered before ({r.status}): {(r.question or '')[:200]}",
               "text": f"{r.question}\n{r.tool}: {(r.query or '')[:2500]}"}


def _memory_pieces() -> Iterator[dict[str, Any]]:
    for m in db.session.query(Memory).filter(Memory.status == "active"):
        group = m.scope == "group" and m.group_id is not None
        yield {"ref": f"memory:{m.id}", "kind": "memory",
               "scope": f"g{m.group_id}" if group else m.scope,      # a group's: searched by its members (as notes)
               "user_id": m.user_id if m.scope == "user" else None,
               "title": f"{m.kind} ({'team' if m.scope == 'team' else 'group' if group else 'personal'})"
               + (f", {m.category}" if m.category else ""), "text": m.text}


def _doc_pages(d: Doc) -> list[tuple[str, str, str]] | None:
    """(address, title, text) of each page of a document read page by page (doc.pages with where each page's
    text starts in its content); None for an upload or a document read by an older version (one text)."""
    content, pages = d.content or "", d.pages or []
    if not pages or not all(isinstance(p, dict) and isinstance(p.get("at"), int) and isinstance(p.get("chars"), int)
                            for p in pages):
        return None
    out = []
    for p in pages:
        if p["at"] < 0 or p["at"] + p["chars"] > len(content):
            return None                               # the text changed without its pages: one text
        out.append((str(p.get("url") or ""), str(p.get("title") or ""), content[p["at"]:p["at"] + p["chars"]]))
    return out


def _doc_pieces(only: set[int] | None = None) -> Iterator[dict[str, Any]]:
    """The parts of the documents: page by page (a part never mixes two pages), each named after its document
    and its page and starting with the page's address, for the agent to say where it read it. (0.10.9.2) `only`:
    these documents' alone (a page removed, a document saved: never every document read again)."""
    q = db.session.query(Doc.id).filter(Doc.enabled.is_(True), Doc.content.isnot(None))
    if only is not None:
        q = q.filter(Doc.id.in_(sorted(only) or [-1]))
    for (doc_id,) in q.order_by(Doc.id).all():   # (0.11.1) one document's content in memory at a time (a wiki's
        d = db.session.get(Doc, doc_id)          # whole text each): never every document's at once
        if d is None:
            continue
        name = d.title or d.url or f"document {d.id}"
        category = f" ({d.category})" if d.category else ""
        pages = _doc_pages(d)
        if pages is None:
            for i, (where, part) in enumerate(split_sections(d.content or "")):
                yield {"ref": f"doc:{d.id}#{i}", "kind": "doc", "title": _titled(name, where, category), "text": part}
            continue
        units = _unit_context(d.id)
        meta = {str(p.get("url") or ""): p for p in (d.pages or []) if isinstance(p, dict)}
        for url, title, text in pages:
            named = f"{name} \u203a {title}" if title and title != name else name
            key = hashlib.sha1((url or title).encode("utf-8")).hexdigest()[:10]
            m = meta.get(url) or {}
            u = units.get(str(m.get("path") or m.get("id") or url)) or {}
            head = text.split("\n", 1)[1] if text.startswith(f"# {title}\n") else text
            # what the piece is part of, said in its text (the search reads it with the piece: its words and meaning)
            about = []
            if m.get("path"):
                about.append(f"File {m['path']}" + (f" ({u['lang']})" if u.get("lang") and u["lang"] != "text" else "")
                             + (f" of {name}" if name else "") + (f", the code of {u['owner']}" if u.get("owner") else ""))
            elif u.get("owner"):
                about.append(f"About {u['owner']}")
            if u.get("summary"):
                about.append(str(u["summary"]).strip().split("\n")[0][:300])
            context = (". ".join(about) + ".\n") if about else ""
            parts = split_code(head, u.get("symbols") or []) if u.get("lang") in CODE_LANGS else split_sections(text)
            for j, (where, part) in enumerate(parts):           # named after its page (0.9.6.1): a page changed
                yield {"ref": f"doc:{d.id}#{key}-{j}", "kind": "doc",      # makes again its pieces only
                       "title": _titled(named, where, category),
                       "text": (f"Source: {url}\n" if url else "") + context + part}


def _titled(name: str, where: str, category: str = "") -> str:
    """A piece's title: its document (and page), the headings of its section, its category; the piece's title
    column holds 512 characters (the section's headings cut first)."""
    if where and where.split(" \u203a ")[0].strip().lower() == name.rsplit(" \u203a ", 1)[-1].strip().lower():
        where = " \u203a ".join(where.split(" \u203a ")[1:])      # the page's own title as its first heading
    full = f"{name} \u203a {where}" if where else name
    return full[:480 - len(category)] + category


CATALOG_COPIES = ("glossary", "rules-and-facts")       # Context pages that gather catalog entries and memories
LLM_CONTEXT_PAGES = ("llm-context", "llm-context-light")   # (0.10.9.1) given whole with every question: not searched


def _context_pieces() -> Iterator[dict[str, Any]]:
    """The Context pages (search filters them by the databases each one draws from)."""
    from supagent.models import ContextPage

    for p in db.session.query(ContextPage):
        if p.kind == "facts" and p.slug in CATALOG_COPIES or p.slug in LLM_CONTEXT_PAGES:
            continue                                    # the catalog's own pieces are searched; (0.10.9.1) the LLM
        #                                                 context is given whole, its pieces are the others'
        if p.kind == "rejected":
            continue                                    # a new page a person refused: not searched
        ai = p.kind == "summary" and (p.author or "agent") == "agent"
        label = "Context (AI-written overview)" if ai else "Context"
        for i, (where, part) in enumerate(split_sections(p.content or "")):
            yield {"ref": f"context:{p.id}#{i}", "kind": "context", "title": _titled(f"{label}: {p.title}", where),
                   "text": part}


_MAP_CHANGED = [True]        # (0.10) a value or a link of the map changed since its pieces were written (at start: yes)
MAP_KEY = "map_changed"      # (0.10.1) supagent_meta: when a value or a link last changed, for every process
MAP_READ_S = 2.0             # the stamp read at most this often per process
_MAP_SEEN: dict[str, Any] = {"stamp": None, "at": 0.0, "value": ""}


def _mark_map(session: Any, _ctx: Any, _instances: Any) -> None:
    """Before a flush: a value or a link of the System map added, changed or removed marks the map's pieces stale, in
    this process at once and, once the change is committed, in every process (the stamp below)."""
    try:
        from supagent.models import Facet, Link

        if any(isinstance(o, (Facet, Link)) for o in (*session.new, *session.dirty, *session.deleted)):
            _MAP_CHANGED[0] = True
            session.info["supagent_map_changed"] = True
    except Exception:  # pylint: disable=broad-except
        pass


def _stamp_map(session: Any) -> None:
    """After a commit that changed the map: the stamp written in a short transaction of its own (not in the change's:
    a long learning run would hold the row and keep every approval waiting), so that the Celery workers, where the
    chat's answers run, write the map's pieces again before their next search."""
    if not session.info.pop("supagent_map_changed", False):
        return
    import time

    import sqlalchemy as sa

    value = f"{time.time():.6f}"
    try:
        bind = session.get_bind()
        with bind.begin() as con:
            done = con.execute(sa.text("UPDATE supagent_meta SET value = :v WHERE key = :k"),
                               {"v": value, "k": MAP_KEY}).rowcount
            if not done:
                con.execute(sa.text("INSERT INTO supagent_meta (key, value) VALUES (:k, :v)"), {"k": MAP_KEY, "v": value})
    except Exception as ex:  # pylint: disable=broad-except   (another process wrote it at the same time, or no table)
        log.debug("supagent: the map's stamp: %s", ex)


def _forget_map_mark(session: Any) -> None:
    session.info.pop("supagent_map_changed", None)


try:
    from sqlalchemy import event as _event
    from sqlalchemy.orm import Session as _Session

    _event.listen(_Session, "before_flush", _mark_map)
    _event.listen(_Session, "after_commit", _stamp_map)
    _event.listen(_Session, "after_rollback", _forget_map_mark)
except Exception:  # pylint: disable=broad-except
    log.warning("supagent: the map's search pieces are refreshed at the indexing only", exc_info=True)


def _map_stamp() -> str:
    """The last change of the map ("" before any), as the database has it (read at most every MAP_READ_S)."""
    import time

    now = time.time()
    if now - float(_MAP_SEEN["at"]) < MAP_READ_S:
        return str(_MAP_SEEN["value"])
    from supagent.models import Meta

    try:
        value = db.session.query(Meta.value).filter(Meta.key == MAP_KEY).scalar() or ""
    except Exception:  # pylint: disable=broad-except   (tables not created yet)
        db.session.rollback()
        value = ""
    _MAP_SEEN.update(at=now, value=value)
    return value


def refresh_map() -> dict[str, Any] | None:
    """(0.10) The map's search pieces written again when a value or a link changed (an approval, an edit on the map,
    a learning run), before the next search, for the map's pieces only (a few thousand at most): a change made in this
    process at once, one made in another (the web server for a Celery worker) once its stamp is read (0.10.1)."""
    stamp = _map_stamp()
    if not _MAP_CHANGED[0] and stamp == _MAP_SEEN["stamp"]:
        return None
    _MAP_CHANGED[0] = False
    _MAP_SEEN["stamp"] = stamp
    try:
        out = sync(("map:",))
        embed_few(out)
        return out
    except Exception as ex:  # pylint: disable=broad-except   (the next indexing writes them)
        db.session.rollback()
        _MAP_CHANGED[0] = True
        log.warning("supagent: the map's search pieces: %s", str(ex)[:300])
        return None


def _map_pieces() -> Iterator[dict[str, Any]]:
    """(0.10) The System map in the search: each approved value of a category, with its description, its other names,
    the category it is drawn inside, what it is part of, and every approved link it has, both ways, with the link's
    short and long explanations, so that a search for a part, or for how parts connect, finds the map's own words."""
    from supagent.knowledge.facets import PART_OF, inside, part_of_map
    from supagent.models import Facet, Link

    values = {f.id: f for f in db.session.query(Facet).filter(Facet.status == "approved")}
    if not values:
        return
    nest = inside()
    parents = part_of_map()
    links: dict[int, list[tuple[Any, int, bool]]] = {}
    for x in db.session.query(Link).filter(Link.status == "approved", Link.kind != PART_OF,
                                           Link.a_ref.like("facet:%"), Link.b_ref.like("facet:%")).order_by(Link.id):
        try:
            a, b = int(x.a_ref.split(":", 1)[1]), int(x.b_ref.split(":", 1)[1])
        except (ValueError, IndexError):
            continue
        if a in values and b in values and a != b:
            links.setdefault(a, []).append((x, b, True))
            links.setdefault(b, []).append((x, a, False))
    for fid, f in values.items():
        cat = f.facet
        lines = [f"{cat} {f.value}" + (f" (a {cat} inside a {nest[cat]})" if nest.get(cat) else "")]
        if (f.description or "").strip():
            lines.append(f.description.strip())
        others = [str(x) for x in (f.synonyms or []) if str(x).strip()]
        if others:
            lines.append("Also called: " + ", ".join(others[:20]))
        ups = [values[i].value for i in parents.get(fid, []) if i in values]
        if ups:
            lines.append("Part of: " + ", ".join(ups[:20]))
        downs = [values[i].value for i, ps in parents.items() if fid in ps and i in values]
        if downs:
            lines.append("Has as parts: " + ", ".join(sorted(downs)[:40]))
        for x, other, out in links.get(fid, [])[:80]:
            o = values[other]
            verb = str(x.kind).replace("_", " ")
            head = f"{f.value} {verb} {o.value}" if out else f"{o.value} {verb} {f.value}"
            if x.both_ways:
                head += " (both ways)"
            words = " ".join(t for t in ((x.note or "").strip(), (x.detail or "").strip()) if t)
            lines.append(f"- {head}" + (f": {words}" if words else ""))
        yield {"ref": f"map:{fid}", "kind": "map", "title": f"System map: {cat} {f.value}", "text": "\n".join(lines)}
    from supagent.knowledge.facets import about

    said = about(True)                               # (0.10.6) each category with its values: "which applications..."
    by_cat: dict[str, list[str]] = {}
    for f in values.values():
        by_cat.setdefault(f.facet, []).append(f.value)
    for cat, names in sorted(by_cat.items()):
        names = sorted(names, key=str.lower)
        head = f"category {cat}" + (f" (inside a {nest[cat]})" if nest.get(cat) else "") + f": {len(names)} values"
        lines = [head] + ([said[cat]] if said.get(cat) else []) + \
            ["Its values: " + ", ".join(names[:30]) + (f" and {len(names) - 30} more (system_links of the category's "
                                                       f"name lists them)" if len(names) > 30 else "")]
        yield {"ref": f"map:category:{cat}", "kind": "map", "title": f"System map: the category {cat}",
               "text": "\n".join(lines)}


def _filters_text(params: dict) -> str:
    out = []
    for f in params.get("adhoc_filters") or []:
        if isinstance(f, dict) and f.get("expressionType") == "SIMPLE":
            out.append(f"{f.get('subject')} {f.get('operator')} {f.get('comparator')}")
        elif isinstance(f, dict) and f.get("sqlExpression"):
            out.append(str(f["sqlExpression"])[:120])
    return "; ".join(out)


def _metric_names(params: dict) -> list[str]:
    out = []
    for m in (params.get("metrics") or []) + ([params["metric"]] if params.get("metric") else []):
        if isinstance(m, str):
            out.append(m)
        elif isinstance(m, dict):
            out.append(str(m.get("label") or m.get("sqlExpression") or
                           f"{m.get('aggregate')}({(m.get('column') or {}).get('column_name')})"))
    return out


def _superset_pieces() -> Iterator[dict[str, Any]]:
    """Superset's charts and dashboards: what each shows (its dataset, metrics, dimensions, filters, time
    range, the dashboards it is on), found for a question about a subject ("what is happening now with
    the gateway"). Each piece is about one database: seen only by the users who may query it."""
    import json

    try:
        from superset.connectors.sqla.models import SqlaTable
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice
    except Exception:  # pylint: disable=broad-except
        return
    from superset.models.core import Database

    tables = {t.id: t for t in db.session.query(SqlaTable)}
    db_names = {i: n for i, n in db.session.query(Database.id, Database.database_name)}
    try:                                     # what the nightly look found and wrote (0.7): no figure here
        from supagent.knowledge.charts import summary_line
        from supagent.models import ChartScan

        scans = {r.chart_id: r for r in db.session.query(ChartScan)}
    except Exception:  # pylint: disable=broad-except   (the table comes with superset supagent init)
        db.session.rollback()
        scans, summary_line = {}, None
    boards: dict[int, list[Any]] = {}
    for d in db.session.query(Dashboard):
        for sl in d.slices or []:
            boards.setdefault(sl.id, []).append(d)
    per_board: dict[tuple[int, int], list[str]] = {}
    for sl in db.session.query(Slice):
        t = tables.get(sl.datasource_id) if sl.datasource_type == "table" else None
        if t is None:
            continue
        try:
            params = json.loads(sl.params or "{}")
        except ValueError:
            params = {}
        dims = [str(x if isinstance(x, str) else (x or {}).get("label") or "") for x in
                (params.get("groupby") or []) + ([params["x_axis"]] if params.get("x_axis") else [])]
        where = " (a query: " + " ".join((t.sql or "").split())[:300] + ")" if t.sql else ""
        lines = [f"chart {sl.slice_name} ({sl.viz_type}) on the dataset {t.table_name} (id {t.id}) of database "
                 f'{t.database_id} "{db_names.get(t.database_id, "")}"{where}',
                 "metrics: " + ", ".join(_metric_names(params)[:8]) if _metric_names(params) else "",
                 "by: " + ", ".join(d for d in dims if d)[:300] if any(dims) else "",
                 "filters: " + _filters_text(params) if _filters_text(params) else "",
                 f"time range: {params.get('time_range')}" if params.get("time_range") else "",
                 "on the dashboards: " + ", ".join(sorted({b.dashboard_title for b in boards.get(sl.id, [])}))
                 if boards.get(sl.id) else "",
                 f"chart id {sl.id}"]
        scan = scans.get(sl.id)
        if scan is not None and scan.understanding:
            lines.append("what it shows (AI-written): " + " ".join(scan.understanding.split())[:600])
        if scan is not None and summary_line is not None and summary_line(scan):
            lines.append(summary_line(scan))
        yield {"ref": f"superset:chart:{sl.id}", "kind": "chart", "database_id": t.database_id,
               "title": f"chart {sl.slice_name}", "text": "\n".join(x for x in lines if x)}
        for b in boards.get(sl.id, []):
            per_board.setdefault((b.id, t.database_id), []).append(f"{sl.slice_name} ({sl.viz_type}, "
                                                                    f"{', '.join(_metric_names(params)[:3])})")
    titles = {d.id: d for d in db.session.query(Dashboard)}
    for (board_id, database_id), charts in per_board.items():
        d = titles.get(board_id)
        if d is None:
            continue
        yield {"ref": f"superset:dashboard:{board_id}:{database_id}", "kind": "dashboard", "database_id": database_id,
               "title": f"dashboard {d.dashboard_title}",
               "text": f"dashboard {d.dashboard_title} (dashboard id {board_id}), its charts on database {database_id} "
                       f'"{db_names.get(database_id, "")}": ' + "; ".join(charts[:40])}


def _note_pieces() -> Iterator[dict[str, Any]]:
    """The notes users write (0.7): the team's for everyone, a personal one for its author only."""
    from supagent.knowledge.notes import pieces as note_pieces

    yield from note_pieces()


def _mcp_pieces() -> Iterator[dict[str, Any]]:
    """The tools of the other MCP servers (mcp.servers): the decider routes questions to them."""
    try:
        from supagent import mcp_sources

        if mcp_sources.servers():
            yield from mcp_sources.pieces()
    except Exception:  # pylint: disable=broad-except   (a server down: its pieces stay as they were)
        log.warning("supagent index: MCP tools not read", exc_info=True)


KINDS = (("object:", _object_pieces), ("entry:", _entry_pieces), ("recipe:", _recipe_pieces),
         ("memory:", _memory_pieces), ("doc:", _doc_pieces), ("context:", _context_pieces),
         ("superset:", _superset_pieces), ("mcp:", _mcp_pieces), ("note:", _note_pieces), ("map:", _map_pieces))


ONE_DOC = re.compile(r"^doc:(\d+)#$")   # (0.10.9.2) the refs of one document's pieces


def pieces(prefixes: tuple[str, ...] | None = None) -> Iterator[dict[str, Any]]:
    """Every piece (`prefixes`: only the kinds of these refs: a memory saved does not read the
    whole dictionary again; (0.10.9.2) "doc:<id>#": that document's pieces only)."""
    for prefix, make in KINDS:
        if prefixes is None or any(p.startswith(prefix) or prefix.startswith(p) for p in prefixes):
            docs = [p for p in prefixes or () if p.startswith("doc:")]
            if prefix == "doc:" and docs and all(ONE_DOC.match(p) for p in docs):
                yield from _doc_pieces({int(ONE_DOC.match(p).group(1)) for p in docs})
                continue
            yield from make()


# --------------------------------------------------------------------------- #
# keeping the chunks in step
# --------------------------------------------------------------------------- #
def sync(prefixes: tuple[str, ...] | None = None, dry_run: bool = False,
         beat: Callable[..., None] | None = None) -> dict[str, Any]:
    """Write the pieces that changed, remove the ones whose origin is gone. `prefixes` limits
    the work to some kinds of refs (e.g. ("recipe:",) after an answer); `dry_run`: only count
    (and name a few of) what would be written (the knowledge check); `beat`: told how far it is (the reading's)."""
    q = db.session.query(Chunk)
    if prefixes is not None:                             # (0.10.9.2) only those pieces read from the database
        q = q.filter(or_(*[Chunk.ref.like(p.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",
                                          escape="\\") for p in prefixes]))
    q = q.options(load_only(Chunk.id, Chunk.ref, Chunk.content_hash, Chunk.title))   # (0.11.0) not their texts
    existing = {c.ref: c for c in q if prefixes is None or c.ref.startswith(prefixes)}   # and vectors (GBs an hour)
    wanted = (p for p in pieces(prefixes) if prefixes is None or p["ref"].startswith(prefixes))
    return _write(existing, wanted, dry_run, scope=prefixes, beat=beat)


def sync_objects(ids: list[int] | set[int]) -> dict[str, int]:
    """The pieces of these metrics and indices, or of the metric or index of these labels and
    fields, at once (after a person's edit: not the whole dictionary)."""
    tops: set[int] = set()
    for o in db.session.query(KObject).filter(KObject.id.in_(list(ids) or [-1])):
        if o.kind in ("metric", "index"):
            tops.add(o.id)
            continue
        parent = (db.session.query(KObject.id).filter(KObject.source_id == o.source_id, KObject.name == o.parent,
                                                       KObject.kind == ("metric" if o.kind == "label" else "index"))
                  .first())
        if parent is not None:
            tops.add(parent[0])
    refs = [f"object:{i}" for i in tops]
    existing = {c.ref: c for c in db.session.query(Chunk).options(
        load_only(Chunk.id, Chunk.ref, Chunk.content_hash, Chunk.title)).filter(Chunk.ref.in_(refs or ["-"]))}
    return _write(existing, _object_pieces(only=tops), scope=tuple(refs) or None)


def _write(existing: dict[str, Chunk], wanted: Iterator[dict[str, Any]], dry_run: bool = False,
           scope: tuple[str, ...] | None = None, beat: Callable[..., None] | None = None) -> dict[str, Any]:
    """The chunks of `existing` made like the pieces `wanted` (new, changed, removed); `scope`: the refs' prefixes
    this write was about, given to the knowledge store as they are (0.10.12: one document's pieces made the store
    read every document's, a wiki of thousands of pages, for one page removed); `beat`: told every BEAT_PIECES."""
    from supagent.knowledge.embeddings import qdrant_delete

    seen: set[str] = set()
    out: dict[str, Any] = {"added": 0, "changed": 0, "removed": 0, "unchanged": 0}
    touched = False                                  # the dictionary or the catalog changed
    for p in wanted:
        seen.add(p["ref"])
        if beat is not None and len(seen) % BEAT_PIECES == 0:
            beat(detail=f"{len(seen):,} read")
        h = _hash(p.get("title"), p.get("text"), p.get("source_id"), p.get("database_id"), p.get("scope"),
                  p.get("user_id"))
        c = existing.get(p["ref"])
        if c is not None and c.content_hash == h:
            out["unchanged"] += 1
            continue
        if dry_run:
            out["added" if c is None else "changed"] += 1
            out.setdefault("examples", []).append(p.get("title") or p["ref"])
            continue
        if c is None:
            c = Chunk(ref=p["ref"])
            db.session.add(c)
            out["added"] += 1
        else:
            out["changed"] += 1
        touched = touched or p["ref"].startswith(("object:", "entry:"))
        c.kind, c.title, c.text = p["kind"], (p.get("title") or "")[:512], p.get("text") or ""
        c.source_id, c.database_id = p.get("source_id"), p.get("database_id")
        c.scope, c.user_id = p.get("scope") or "team", p.get("user_id")
        c.content_hash, c.vector, c.embed_model = h, None, None     # a new text needs a new vector
        c.updated_at = dt.datetime.utcnow()
    gone = [c for ref, c in existing.items() if ref not in seen]
    if dry_run:
        out["removed"] = len(gone)
        out["examples"] = (out.get("examples") or [])[:8] + [f"(gone) {c.title}" for c in gone[:4]]
        db.session.rollback()
        return out
    for c in gone:
        db.session.delete(c)
    out["removed"] = len(gone)
    if touched or any(c.ref.startswith(("object:", "entry:")) for c in gone):
        from supagent.knowledge.freshness import touch

        touch()                                      # every process: its caches made again
    db.session.commit()
    if gone:
        try:
            qdrant_delete([c.id for c in gone])
        except Exception as ex:  # pylint: disable=broad-except
            log.warning("supagent: qdrant delete: %s", ex)
    if out["added"] or out["changed"] or out["removed"]:
        from supagent.knowledge.facets import forget_live

        forget_live()                                # this process's map: what exists read again at once
        _store_sync(tuple(sorted(scope)) if scope else
                    tuple(sorted({ref.split(":")[0] + ":" for ref in seen} | {c.ref.split(":")[0] + ":" for c in gone})))
    return out


def _store_sync(prefixes: tuple[str, ...] | None) -> None:
    """The knowledge store (pgstore) in step with the pieces just written (their kinds only)."""
    try:
        from supagent.knowledge import pgstore

        if pgstore.active():
            pgstore.sync(prefixes=prefixes, chats=False)
    except Exception as ex:  # pylint: disable=broad-except   (the hourly sync catches up)
        log.warning("supagent: the knowledge store was not updated: %s", str(ex)[:300])


def embed_few(out: dict[str, int]) -> None:
    """After a change of a few pieces (`out` of sync): their vectors at once, so that the search
    finds them by meaning too (more pieces: at the next indexing, hourly)."""
    if 0 < out.get("added", 0) + out.get("changed", 0) <= 64:
        try:
            embed_pending(limit=64)
        except Exception as ex:  # pylint: disable=broad-except   (found by words meanwhile)
            db.session.rollback()
            log.warning("supagent: vectors of the new pieces: %s", ex)


SKIPPED = "!"       # (0.11.9) embed_model "!<model>", no vector: the embedding server rejected this text for that model
REJECTED = (400, 413, 422)      # (0.11.9) the statuses that mean "this text is refused"
#                                 (not an outage: 401, 403, 429, 5xx)


def pending(model: str):
    """(0.11.9) The pieces that need a vector of `model`: none yet (and not skipped for it), or another model's."""
    return (((Chunk.vector.is_(None)) & (or_(Chunk.embed_model.is_(None), Chunk.embed_model != SKIPPED + model)))
            | (Chunk.vector.isnot(None) & (Chunk.embed_model != model)))


def _embed_part(E, part: list[Chunk], model: str) -> tuple[list[Chunk], list[Any], int]:
    """(0.11.9) (pieces, vectors, skipped) of a batch. A batch the server rejects (400, 413, 422) is embedded one piece
    at a time: a piece rejected alone is marked skipped (it blocked every batch it was in, for good); any other error
    (an outage) is raised, nothing is marked."""
    try:
        return part, E.embed([f"{c.title}\n{c.text}" for c in part]), 0
    except E.EmbedError as ex:
        if ex.status not in REJECTED:
            raise
    kept: list[Chunk] = []
    vectors: list[Any] = []
    skipped = 0
    for c in part:
        try:
            vectors.extend(E.embed([f"{c.title}\n{c.text}"]))
            kept.append(c)
        except E.EmbedError as ex:
            if ex.status not in REJECTED:
                raise
            c.vector, c.embed_model = None, SKIPPED + model
            skipped += 1
            log.warning("supagent: piece %s not embedded (%s): skipped for %s", c.ref, str(ex)[:200], model)
    return kept, vectors, skipped


def embed_pending(limit: int | None = None, deadline: float | None = None, beat: Callable[..., None] | None = None,
                  yield_to: Callable[[], bool] | None = None) -> dict[str, Any]:
    """Vectors for the pieces that have none (or another model's), the newest first. (0.11.1.1) No batch begun after
    `deadline` (a time.time()): the pieces left get theirs at the next reading (an embedding model on CPUs took hours
    for a whole wiki read again, and the learning waited for them); `beat`: told after each batch; `yield_to()` true
    after a batch, YIELD_AFTER_S into the embeddings: stop there (a document read meanwhile gets its pieces first,
    found by their words at once)."""
    from supagent.knowledge import embeddings as E

    if not E.enabled():
        return {"embedded": 0, "note": "no embedding model (embed.model): search by words only"}
    model = E.model()
    rounds = limit is None and deadline is not None    # (0.11.8.3) a reading: round after round until its time is up
    limit = int(limit or settings.get("embed.per_run"))
    needs = pending(model)
    waiting = db.session.query(Chunk.id).filter(needs).count() if rounds else None
    done, skipped, batch = 0, 0, max(1, int(settings.get("embed.batch")))
    qdrant = settings.get("search.vector_store") == "qdrant"
    timed_out = yielded = False
    started = time.time()
    from supagent.knowledge.stopping import check

    while True:
        todo = (db.session.query(Chunk).filter(needs).order_by(Chunk.updated_at.desc(), Chunk.id).limit(limit).all())
        of = waiting or len(todo)
        for i in range(0, len(todo), batch):
            check()                                # an admin stopped the learning run
            if deadline is not None and time.time() >= deadline:
                timed_out = True
                break
            part = todo[i:i + batch]
            part, vectors, rejected = _embed_part(E, part, model)
            skipped += rejected
            for c, v in zip(part, vectors):
                c.vector = E.to_bytes(v)
                c.embed_model = model
            if qdrant and part:
                E.qdrant_upsert([(c.id, v) for c, v in zip(part, vectors)])
            db.session.commit()
            done += len(part)
            if beat is not None:
                beat(detail=f"{done:,} of {of:,}")
            if yield_to is not None and done < of and time.time() - started >= YIELD_AFTER_S and yield_to():
                yielded = True
                break
        if not rounds or timed_out or yielded or len(todo) < limit:   # (0.11.8.3) embed.per_run pieces a round
            break                                  # (0.11.1.1: a reading; a wiki of 40,000 pieces took 20 hours)
    left = db.session.query(Chunk).filter(needs).count()
    if done:
        _store_sync(None)                          # the new vectors into the store
    out: dict[str, Any] = {"embedded": done, "left": left}
    if skipped:
        out["skipped"] = skipped
    if timed_out:
        out["note"] = "the reading's time is up (embed.max_minutes): the next reading embeds the pieces left"
    elif yielded:
        out["note"] = "a reading asked meanwhile is done first: the embeddings go on after it"
    return out


INDEX_LEASE, INDEX_AGAIN = "index:lease", "index:again"
DOC_PIECES = "doc_pieces:{}"   # (0.11.8.3) supagent_meta: the text (content_hash) a document's search pieces were made of
UNDERSTAND_SHARE = 0.5         # (0.11.8.3) the understanding's share of a reading's time (the rest: pieces, embeddings)
UNDERSTAND_MIN_S = 300         # and at least this (a reading of 10 minutes: 5 for the understanding)
LEASE_S = 1800                 # a reading's lease (a process that died with it: free after this many seconds)
RENEW_S = 300                  # (0.11.1.1) the lease renewed this often while the reading runs
BEAT_PIECES = 2000             # the pieces written between two beats of a reading
YIELD_AFTER_S = 60             # embeddings stop for a reading asked meanwhile after this many seconds (not before)
_INDEX = threading.Lock()
TIME_LIMITS = ("SoftTimeLimitExceeded", "TimeLimitExceeded")    # a Celery worker's time limits


def index_knowledge(seconds: float | None = None, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """What the documents state read (the units whose text changed), proposed, synchronized and embedded. (0.10.7)
    One reading at a time, in this process and the others: two documents fetched together read the same units at the
    same time and proposed the same values, links and search pieces twice (the database refused one of them, its
    proposals or pieces lost until the next reading). A reading asked meanwhile is done by the running one, once
    more when it ends.

    (0.11.1.1) Within `seconds` (else embed.max_minutes): the embeddings stop there, and a reading asked meanwhile is
    done once more only while time is left, else by the next reading (hourly). A learning's step waited hours: its
    reading embedded a whole wiki again on CPUs, its lease ran out after 30 minutes, the hourly tick and the documents
    read started readings of their own at the same time, and each one asked meanwhile made it read once more. The lease
    is now renewed while the reading runs. `progress(text)`: what it does now (the learning's step shows it)."""
    budget = 60.0 * max(1, int(settings.get("embed.max_minutes") or 45)) if seconds is None else max(0.0, seconds)
    deadline = time.time() + budget
    out: dict[str, Any] = {}
    done = {"passes": 0, "embedded": 0}
    while True:
        if not _INDEX.acquire(blocking=False):
            _again(True)
            return _summed(out, done) if out else {
                "queued": "a reading of the documents is running: it reads them again when it ends"}
        try:
            if not _lease(True):
                _again(True)
                return _summed(out, done) if out else {
                    "queued": "a reading of the documents is running elsewhere: it reads them again when it ends"}
            keeper = _Keeper()
            try:
                while True:                        # once more for each reading asked meanwhile, while time is left
                    _again(False)
                    out = _index_once(deadline, progress)
                    done["passes"] += 1
                    done["embedded"] += int((out.get("embed") or {}).get("embedded") or 0)
                    if not _again() or time.time() >= deadline:
                        break
            finally:
                keeper.stop()
                _lease(False)
        finally:
            _INDEX.release()
        if not _again():
            return _summed(out, done)
        if time.time() >= deadline:                # asked meanwhile, no time left: the next reading does it
            out["again"] = "a reading asked meanwhile: done by the next one (hourly)"
            return _summed(out, done)
        # asked between the last check and the end: read again now


def _summed(out: dict[str, Any], done: dict[str, int]) -> dict[str, Any]:
    """A reading's result: its last pass's, with the number of passes and all their embeddings when it read more than
    once."""
    if done["passes"] > 1:
        out["passes"] = done["passes"]
        if isinstance(out.get("embed"), dict) and "embedded" in out["embed"]:
            out["embed"]["embedded"] = done["embedded"]
    return out


def _me() -> str:
    """This process, as the lease names its holder."""
    import os
    import socket

    return f"{socket.gethostname()}:{os.getpid()}"


class _Keeper:
    """(0.11.1.1) The reading's lease renewed every RENEW_S seconds by a thread of its own while the reading works (a
    part of it may take longer than the lease: a whole wiki understood again, its pieces embedded on CPUs)."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.thread: threading.Thread | None = None
        try:
            from flask import current_app

            app = current_app._get_current_object()  # pylint: disable=protected-access
        except RuntimeError:                         # no application: not renewed (as before 0.11.1.1)
            return
        me = _me()

        def run() -> None:
            while not self.done.wait(RENEW_S):
                with app.app_context():
                    if not _renew(me):
                        log.warning("supagent: the reading's lease is not this process's any more")

        self.thread = threading.Thread(target=run, name="supagent-index-lease", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.done.set()
        if self.thread is not None:
            self.thread.join(timeout=15)


def _renew(me: str) -> bool:
    """(0.11.1.1) This process's lease made LEASE_S seconds longer, through a connection of its own: the reading's
    session holds its work in progress, never committed or rolled back here. False when the lease is not its own."""
    from sqlalchemy import select, text

    from supagent.models import Meta

    t = Meta.__table__
    try:
        with db.engine.begin() as con:
            if con.dialect.name == "postgresql":
                con.execute(text("SET LOCAL lock_timeout = '10s'"))
            value = con.execute(select(t.c.value).where(t.c.key == INDEX_LEASE)).scalar()
            if (value or "").rpartition("|")[0] != me:
                return False
            con.execute(t.update().where(t.c.key == INDEX_LEASE, t.c.value == value)
                        .values(value=f"{me}|{time.time() + LEASE_S:.0f}"))
        return True
    except Exception as ex:  # pylint: disable=broad-except   (renewed at the next turn)
        log.info("supagent: the reading's lease was not renewed: %s", str(ex)[:200])
        return True


def _lease(take: bool) -> bool:
    """The reading's lease taken for this process (unless another one holds it), or given back."""
    from sqlalchemy.exc import IntegrityError

    from supagent.models import Meta

    me, now = _me(), time.time()
    try:
        if take and db.session.get(Meta, INDEX_LEASE) is None:
            try:
                db.session.add(Meta(key=INDEX_LEASE, value=""))
                db.session.commit()
            except IntegrityError:                 # made by another process meanwhile
                db.session.rollback()
        row = db.session.query(Meta).filter(Meta.key == INDEX_LEASE).with_for_update().first()
        holder, _, until = (row.value or "").rpartition("|") if row is not None else ("", "", "")
        try:
            held = float(until or 0) > now
        except ValueError:
            held = False
        if take:
            if holder and holder != me and held:
                db.session.rollback()
                return False
            row.value = f"{me}|{now + LEASE_S:.0f}"
        elif row is not None and holder == me:
            row.value = ""
        db.session.commit()
        return True
    except Exception:  # pylint: disable=broad-except   (no lease to be had: read anyway, as before 0.10.7)
        db.session.rollback()
        return take


def _again(value: bool | None = None) -> bool:
    """Whether a reading was asked while one ran (value: asked, or cleared)."""
    from supagent.models import Meta

    try:
        row = db.session.get(Meta, INDEX_AGAIN)
        if value is None:
            return bool(row is not None and row.value)
        if row is None:
            db.session.add(Meta(key=INDEX_AGAIN, value="1" if value else ""))
        else:
            row.value = "1" if value else ""
        db.session.commit()
        return value
    except Exception:  # pylint: disable=broad-except
        db.session.rollback()
        return False


def _index_once(deadline: float | None = None, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    beat = _beat(progress)
    out: dict[str, Any] = {}
    try:                                       # (0.11.8.3) the pieces of the documents read since theirs were made,
        fresh = _docs_read_since()             # first: found by their words at once (a wiki of 8,390 pages waited
        if fresh:                              # for the understanding of every page, hours: "In the search: not yet")
            beat("the search's pieces of the documents read", f"{len(fresh)} document(s)")
            out["sync_read"] = sync(prefixes=tuple(f"doc:{i}#" for i in fresh), beat=beat)
            _pieces_made(fresh)
    except Exception as ex:  # pylint: disable=broad-except   (the whole sync below writes them)
        _time_limit(ex)
        db.session.rollback()
        log.warning("supagent: the pieces of the documents read: %s", ex)
    try:                                       # what the documents state (0.10): the units whose text changed
        from supagent.knowledge import understand
        from supagent.light.learning import essential

        if settings.get("knowledge.understand") and not essential():    # (0.13.0) the light mode reads no such fact
            beat("what the documents state")
            now = time.time()                  # (0.11.8.3) within its share of the reading's time: the units left
            until = now + max(UNDERSTAND_MIN_S, UNDERSTAND_SHARE * ((deadline or now) - now)) if deadline else None
            out["understand"] = understand.run(reason="index", until=until, beat=beat)   # read at the next one
            if settings.get("knowledge.propose"):    # what they state, proposed for the categories and the map
                from supagent.knowledge.proposals import propose

                beat("what they state, proposed")
                out["proposed"] = propose()
                if str(settings.get("learn.merge_duplicates") or "propose") != "off":   # (0.10.9.2) its names written
                    from supagent.knowledge.consolidate import run as merge_names    # differently: one value (no
                                                                                     # LLM here: the learning asks it)
                    beat("one value per thing")
                    out["merged"] = {k: v for k, v in merge_names(llm_calls=0).items() if k != "examples"}
    except Exception as ex:  # pylint: disable=broad-except   (the search's pieces go on)
        _time_limit(ex)
        db.session.rollback()
        log.warning("supagent: the documents' facts: %s", ex)
        out["understand"] = {"error": str(ex)[:300]}
    beat("the search's pieces")
    out["sync"] = sync(beat=beat)
    try:
        _pieces_made(None)                     # (0.11.8.3) every document's pieces as its text is now
    except Exception as ex:  # pylint: disable=broad-except
        db.session.rollback()
        log.warning("supagent: the documents' pieces not marked made: %s", ex)
    try:
        beat("embeddings")
        out["embed"] = embed_pending(deadline=deadline, beat=beat, yield_to=_again)
    except Exception as ex:  # pylint: disable=broad-except
        _time_limit(ex)
        db.session.rollback()
        out["embed"] = {"error": str(ex)[:300]}
    return out


def _docs_read_since() -> list[int]:
    """(0.11.8.3) The documents whose text is not the one their search pieces were made of (read since, a page
    removed): their pieces are written first, before the understanding."""
    from supagent.models import Meta

    made = {k: v for k, v in db.session.query(Meta.key, Meta.value).filter(Meta.key.like("doc_pieces:%"))}
    return [i for i, h in db.session.query(Doc.id, Doc.content_hash).filter(Doc.enabled.is_(True),
                                                                            Doc.content.isnot(None))
            if made.get(DOC_PIECES.format(i)) != (h or "")]


def _pieces_made(ids: list[int] | None) -> None:
    """(0.11.8.3) These documents' pieces (None: every document's) made of their text as it is now."""
    from supagent.models import Meta

    q = db.session.query(Doc.id, Doc.content_hash).filter(Doc.enabled.is_(True), Doc.content.isnot(None))
    texts = {i: h or "" for i, h in (q if ids is None else q.filter(Doc.id.in_(ids or [-1])))}
    rows = {r.key: r for r in db.session.query(Meta).filter(Meta.key.in_([DOC_PIECES.format(i) for i in texts] or
                                                                         ["-"]))}
    for i, h in texts.items():
        key = DOC_PIECES.format(i)
        if key not in rows:
            db.session.add(Meta(key=key, value=h))
        elif rows[key].value != h:
            rows[key].value = h
    db.session.commit()


def _beat(progress: Callable[[str], None] | None) -> Callable[..., None]:
    """(0.11.1.1) A reading's beat: an admin's stop of the learning seen, and what the reading does now told to
    `progress` ("embeddings: 400 of 2,000"): the learning's step shows it, and its run is never taken for dead."""
    from supagent.knowledge.stopping import check

    now = {"phase": ""}

    def beat(phase: str | None = None, detail: str | None = None) -> None:
        check()
        if phase:
            now["phase"] = phase
        if progress is not None and now["phase"]:
            try:
                progress(now["phase"] + (f": {detail}" if detail else ""))
            except Exception:  # pylint: disable=broad-except   (the reading goes on)
                log.debug("supagent: the reading's progress", exc_info=True)

    return beat


def _time_limit(ex: BaseException) -> None:
    """(0.11.1.1) A Celery worker's time limit raised again, never taken for the error of one part of the reading: the
    reading went on to the hard limit, which killed the worker with its learning run still "running"."""
    if type(ex).__name__ in TIME_LIMITS:
        raise ex
