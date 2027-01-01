"""Pages and JSON API inside Superset (Flask-AppBuilder views, Superset's login, CSRF and
permissions):

  /supagent/                 chat, the tab "Chat" (permission "can read / can write on AIAgent")
  /supagent/dictionary/      the learned data dictionary ("can read / can write on AIAgentDictionary")
  /supagent/admin/           settings, LLM test, learning runs, catalog (admins only)

`superset supagent init` creates the roles AI Viewer, AI Editor and AI Admin (roles.py); Superset's
admins have everything. The API answers only with the caller's own conversations, and the dictionary
only shows the databases the caller may query.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import re
import time
from typing import Any

import sqlalchemy as sa
from flask import Response, g, redirect, request, url_for
from flask_appbuilder import BaseView, expose
from flask_appbuilder.security.decorators import has_access, has_access_api
from sqlalchemy.orm import defer

log = logging.getLogger(__name__)

HERE = os.path.dirname(os.path.abspath(__file__))
ADMIN_VIEW = "AIAgentAdmin"
SAFE_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "b", "i", "strong", "em", "p", "br", "span", "div", "blockquote",
             "code", "pre", "hr", "ul", "ol", "li", "dd", "dt", "dl", "a", "table", "thead", "tbody", "tr", "th",
             "td", "del", "sup", "sub"}
SAFE_ATTRS = {"a": {"href", "title"}, "th": {"align"}, "td": {"align"}}


def _json(data: Any, status: int = 200) -> Response:
    return Response(json.dumps(data, default=str, ensure_ascii=False), status=status, mimetype="application/json")


MARKDOWN_CHARS = 60_000      # an answer's Markdown drawn at most (0.10.11.1)
RESULTS_INLINE = 2           # the answers of a chat whose rows come with it; the earlier ones' when asked
INLINE_BYTES = 4_000_000     # an answer's stored rows sent with its chat at most (bounded answers are 3 MB at most)


def _page_results(m: Any) -> list:
    """An answer's rows for the page, bounded (pagekeep); an answer kept before 0.10.11.1 is bounded now and
    saved so, once: the next opening of its chat reads the bounded rows."""
    from superset import db

    from supagent.models import Message
    from supagent.pagekeep import fit_results

    results, changed = fit_results(m.results)
    if changed:
        try:
            db.session.query(Message).filter(Message.id == m.id).update({"results": results},
                                                                       synchronize_session=False)
            db.session.commit()
        except Exception:  # pylint: disable=broad-except   (shown bounded all the same)
            db.session.rollback()
            log.warning("supagent: the bounded rows of answer %s: not saved", m.id, exc_info=True)
    return results


def render_markdown(text: str) -> str:
    """Answer Markdown -> safe HTML (tables and code blocks kept, anything else stripped)."""
    import markdown
    import nh3

    from supagent.export import list_breaks

    html = markdown.markdown(list_breaks(text), extensions=["tables", "fenced_code", "sane_lists"])
    return nh3.clean(html, tags=SAFE_TAGS, attributes=SAFE_ATTRS, link_rel="noopener noreferrer")


class NotFound(Exception):
    """An object that does not exist or is not the caller's: answered 404."""


def _not_found(_ex: Exception) -> Response:
    return _json({"error": "not found"}, 404)


def abort(code: int) -> None:
    raise NotFound()


def _sync_chunks(prefix: str) -> None:
    """The searchable pieces follow a change: in the background of this process (knowledge.apply), the save
    answering at once; without the background (tests, knowledge.apply_background off): now."""
    try:
        _apply("chunks", prefix=prefix)
    except Exception:  # pylint: disable=broad-except
        from superset import db

        db.session.rollback()
        log.warning("supagent: the search pieces of %s: not written", prefix, exc_info=True)


LOCK_WAIT = "15s"   # (0.11.8.3) how long a document's Delete or a page's Remove waits for the rows a learning holds
BUSY = "a learning is writing what this document states right now; nothing was {}: try again in a minute"


READING_NOW = "this document is being read now: that reading reads its pages as they are now"


def _read_after_current(d: Any) -> bool:
    """(0.11.9) A document another process reads now: a new reading asked for when that one ends (ask_again), True.
    Looked at again after the ask: a reading that ended in between may not have seen it, then False (dispatch it)."""
    from superset import db

    from supagent.knowledge.docs import ask_again, reading_now

    if not reading_now(d):
        return False
    ask_again(d.id)
    db.session.refresh(d)
    return reading_now(d)


def _lock_wait() -> None:
    """(0.11.8.3) This transaction's wait for a lock bounded (PostgreSQL): a Delete waited for the whole understanding
    of its document (minutes, hours with the LLM's reading), the browser or a proxy gave up first, nothing was said."""
    from superset import db

    if db.engine.dialect.name == "postgresql":
        db.session.execute(sa.text(f"SET LOCAL lock_timeout = '{LOCK_WAIT}'"))


def _lock_timed_out(ex: Exception) -> bool:
    return getattr(getattr(ex, "orig", None), "pgcode", None) == "55P03"     # lock_not_available


def _apply(kind: str, **kw: Any) -> dict:
    from supagent import settings
    from supagent.knowledge import apply

    if settings.get("knowledge.apply_background"):
        apply.later(kind, **kw)
        return {"applying": True}
    jobs = {"catalog": kw.get("before") if kind == "catalog" else None,
            "prefixes": {kw["prefix"]} if kind == "chunks" else set(),
            "objects": set(kw.get("ids") or []) if kind == "objects" else set()}
    return apply.run(jobs).get("catalog") or {}


def _catalog_changed(before: dict) -> dict:
    """After a change of the catalog: the dictionary and the searchable pieces in step (knowledge.apply)."""
    try:
        return _apply("catalog", before=before)
    except Exception:  # pylint: disable=broad-except
        from superset import db

        db.session.rollback()
        log.warning("supagent: catalog applied to the dictionary: failed", exc_info=True)
        return {}


MAX_DOC_PAGES = 50000   # pages or files of one document at most (0.10.12: a wiki of 6,000 pages and more; was 5,000)
DOC_PAGES_LISTED = 300  # a document's pages sent with the list of documents at most (more: their number)
DOC_OPTIONS = ("verify_tls", "ca_bundle", "files")      # a document's certificate check, CA file, repository files

def _like(word: str) -> str:
    """A word inside a LIKE pattern, its wildcards escaped (escape character: backslash)."""
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _is_admin() -> bool:
    """The settings (the LLM, the learning, the backups, the usage): the same rule as the agent's (0.12.1), Superset's
    Admin role or a role that can write on AIAgentAdmin."""
    from flask import g

    from supagent import roles

    try:                                               # (0.12.1) fail-closed: any failure (no app context too)
        username = getattr(getattr(g, "user", None), "username", None)
        return bool(username) and bool(roles.is_ai_admin(username))
    except Exception:  # pylint: disable=broad-except
        return False


def _can_edit() -> bool:
    """The knowledge written (what the team wrote, documents, notes of others, the dictionary): an admin, or can edit on
    AIAgentAdmin (role AI Editor, 0.9.6)."""
    from superset.extensions import security_manager

    try:
        return _is_admin() or bool(security_manager.can_access("can_edit", ADMIN_VIEW))
    except Exception:  # pylint: disable=broad-except
        return False


def _can_share() -> bool:
    """A note for everyone or for a group (0.9.6): can share on AIAgent (the earlier role AI Agent, AI Editor,
    AI Admin); an AI Viewer writes for themselves only."""
    from superset.extensions import security_manager

    try:
        return _can_edit() or bool(security_manager.can_access("can_share", ChatView.class_permission_name))
    except Exception:  # pylint: disable=broad-except
        return False


def _groups_json(every: bool = False) -> list[dict]:
    """The groups (teams) a note may be for: the user's own (an admin: every group)."""
    from supagent.security import user_groups

    groups = user_groups()
    if every:
        try:
            from flask_appbuilder.security.sqla.models import Group
            from superset import db

            groups = db.session.query(Group).order_by(Group.name).all()
        except Exception:  # pylint: disable=broad-except   (no groups in this Superset)
            pass
    return [{"id": x.id, "name": x.name} for x in groups]


def _can_delete() -> bool:
    """The knowledge deleted (an approved value rejected or merged away, a category removed, a catalog entry, a
    document, someone else's note or memory, a learned answer): an admin, or can delete on AIAgentAdmin."""
    from superset.extensions import security_manager

    try:
        return _is_admin() or bool(security_manager.can_access("can_delete", ADMIN_VIEW))
    except Exception:  # pylint: disable=broad-except
        return False


def _boards_state() -> dict[str, Any]:
    """(0.13.0) For the settings page: each system's dashboards read (how many, when, the error) and every title."""
    from superset import db

    from supagent.light import NAMES, SYSTEMS, cards, configured, switched_on
    from supagent.models import BoardCard

    try:
        st = cards.state()
        busy = cards._claims(st)
        panel = (BoardCard.panel != "").label("is_panel")
        kept = {(s, bool(p)): n for s, p, n in db.session.query(BoardCard.system, panel, sa.func.count()).group_by(BoardCard.system, panel)}
        titles = [t for (t,) in db.session.query(BoardCard.board_title).filter(BoardCard.panel == "").distinct().order_by(
            BoardCard.board_title).limit(3000) if t]
        return {"titles": titles, "systems": [
            {"system": s, "name": NAMES[s], "on": switched_on(s), "configured": configured(s),
             "dashboards": kept.get((s, False), 0), "panels": kept.get((s, True), 0), "reading": s in busy,
             **{k: (st.get(s) or {}).get(k) for k in ("at", "error", "listed", "failed", "why", "left", "over", "broken")}} for s in SYSTEMS]}
    except Exception as ex:  # pylint: disable=broad-except   (the settings are shown all the same)
        db.session.rollback()
        return {"titles": [], "systems": [], "error": str(ex)[:300]}


def _light_questions() -> list[str]:
    """(0.13.0) The questions the empty chat offers: what this user can ask here."""
    try:
        from supagent.light.agent import LightAgent

        return LightAgent(g.user.username).first_questions()
    except Exception:  # pylint: disable=broad-except   (never an empty page for a suggestion)
        return []


def _remove_doc(doc_id: int) -> Response:
    """A document and its pieces: from the Data dictionary, and from Teach."""
    from superset import db

    from supagent.models import Doc

    d = db.session.get(Doc, doc_id)
    if d is None:
        abort(404)
    from supagent.knowledge.docs import AGAIN_KEY, READ_LOG_KEY
    from supagent.knowledge.index import DOC_PIECES
    from supagent.models import Meta

    try:
        _lock_wait()
        # (0.11.9) its pieces mark and its read-again mark go with it
        db.session.query(Meta).filter(Meta.key.in_([READ_LOG_KEY.format(doc_id), DOC_PIECES.format(doc_id),
                                                    AGAIN_KEY.format(doc_id)])).delete(synchronize_session=False)
        db.session.delete(d)
        db.session.commit()
    except sa.exc.OperationalError as ex:
        db.session.rollback()
        if not _lock_timed_out(ex):
            raise
        return _json({"error": BUSY.format("deleted")}, 409)
    _sync_chunks(f"doc:{doc_id}#")                   # (0.10.9.2) this document's pieces only
    return _json({"deleted": doc_id})


def _nav(active: str) -> dict:
    from superset.extensions import security_manager

    from supagent import __version__
    from supagent.theme import superset_theme

    return {"active": active, "user": g.user.username if getattr(g, "user", None) else "", "version": __version__,
            "can_chat": security_manager.can_access("can_read", ChatView.class_permission_name),
            "can_dictionary": security_manager.can_access("can_read", KnowledgeView.class_permission_name),
            "is_admin": _is_admin(), "can_edit": _can_edit(), "can_delete": _can_delete(), "can_share": _can_share(),
            "theme": superset_theme()}


STALE_MINUTES = {"running": 6, "pending": 35}     # (0.19.0) no progress for this long: the worker died (an answer has at most five minutes; one that waits for a busy worker, more)
_SIGNS: dict[int, tuple[Any, float]] = {}         # {answer: (its last sign, when this process first saw it)}: the clocks of two servers are never compared


def silent(m: Any) -> bool:
    """A running answer whose last sign has not changed for runner.SILENT_S, since this process first saw it."""
    from supagent.runner import SILENT_S

    if m.status != "running":
        _SIGNS.pop(m.id, None)
        return False
    if (seen := _SIGNS.get(m.id)) is None or seen[0] != m.updated_at:
        if len(_SIGNS) > 500:
            _SIGNS.clear()
        _SIGNS[m.id] = (m.updated_at, time.monotonic())
        return False
    return time.monotonic() - seen[1] > SILENT_S


def expire_stale(messages: list) -> bool:
    """Answers stuck in pending / running (worker restarted, task lost) are begun again or become errors, and a
    stop that nobody honours becomes cancelled; True when one changed."""
    from supagent.runner import AGAIN_S, begin_again, lost

    now = dt.datetime.utcnow()
    changed = False
    for m in messages:
        last = m.updated_at or m.created_at or now
        gone = silent(m)
        if gone and begin_again(m, AGAIN_S):
            changed = True
        elif gone or m.status in STALE_MINUTES and now - last > dt.timedelta(minutes=STALE_MINUTES[m.status]):
            m.content = (m.content or "") + ("\n\n" if m.content else "") + lost(m)
            m.status, m.finished_at = "error", now
            changed = True
        elif m.status == "cancelling" and now - last > dt.timedelta(minutes=2):
            m.status, m.finished_at, m.content = "cancelled", now, m.content or "(stopped)"
            changed = True
    return changed


SEARCH_ALL = 500        # the Data dictionary's search lists at most this many pieces (page by page)


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _int(value: Any, default: Any) -> Any:
    """(0.11.0) A number sent by the page (a query argument, a field of the body): `default` when it is missing or
    not a number (a 400 rather than a server error)."""
    if value is None or value == "":
        return default
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _page_count() -> Any:
    """(0.11.0) The number of pages of a document, counted by the database (its pages' list never loaded)."""
    from superset import db

    from supagent.models import Doc

    if db.engine.dialect.name == "postgresql":
        return sa.case((sa.func.json_typeof(Doc.pages) == "array", sa.func.json_array_length(Doc.pages)), else_=0)
    return sa.case((sa.func.json_type(Doc.pages) == "array", sa.func.json_array_length(Doc.pages)), else_=0)


class ChatView(BaseView):
    route_base = "/supagent"
    default_view = "index"
    class_permission_name = "AIAgent"
    method_permission_name = {
        "index": "read", "conversations": "read", "conversation": "read", "message": "read", "file": "read", "result_xlsx": "read",
        "search_chats": "read", "notes": "read", "reports": "read", "prepare_boards": "read", "production_now": "read", "map_page": "read",
        "map_read": "read", "map_checks": "read", "map_edits": "read", "map_find": "read", "map_names": "read", "map_doc": "read",
        "map_doc_file": "read", "routing_page": "read", "teach_page": "read", "teach_list": "read", "teach_read": "read",
        "delete_conversation": "write", "ask": "write", "feedback": "write", "cancel": "write", "add_note": "write", "change_note": "write",
        "delete_note": "write", "promote_note": "write", "map_edit": "write", "map_restore": "write", "teach_keep": "write", "teach_remove": "write",
        "routing_suggest": "write", "add_report": "write", "change_report": "write", "delete_report": "write", "run_report": "write",
        "sharing": "share"}
    template_folder = os.path.join(HERE, "templates")

    @expose("/")
    @has_access
    def index(self) -> Any:
        from supagent.light.agent import prepare

        prepare(g.user.username)
        return self.render_template("supagent/chat.html", nav=_nav("chat"), light_ask=_light_questions())

    @expose("/map")
    @has_access
    def map_page(self) -> Any:
        """(0.14.0) The map: the kinds of things that are watched, one thing and what it is linked to (light.entities)."""
        from supagent.light.agent import prepare

        prepare(g.user.username)                                    # its colours: the production dashboards' state
        return self.render_template("supagent/map.html", nav=_nav("map"))

    @expose("/api/map", methods=("GET",))
    @has_access_api
    def map_read(self) -> Response:
        from supagent.light import entities

        ref = (request.args.get("ref") or "").strip()[:300]
        if not entities.ready():                               # (0.16.1: the page asks again)
            return _json({"making": True})
        if not ref:
            asks = entities.atlas().what.asks if entities.atlas().what else []
            return _json({**entities.overview(g.user.username), "can_edit": _can_edit(), "questions": len(asks) if _can_edit() else 0})
        got = entities.about(ref, g.user.username, asks=request.args.get("now") == "1")      # (drawn at once, then with its links)
        if got is None:
            return _json({"message": " ".join(("The map has nothing of this name that you may see.", entities.unlisted(entities.Viewer(g.user.username)))).strip(), "can_edit": _can_edit()}, 404)
        if not (edit := _can_edit()):
            for x in ("alike", "hand"):                       # (for the forms only)
                got.pop(x, None)
        return _json({**got, "can_edit": edit})

    @expose("/api/map/checks", methods=("GET",))
    @has_access_api
    def map_checks(self) -> Response:
        """(0.16.0) The metrics somebody set for a thing, read now for it, with this user's rights."""
        from supagent.light import edits

        return _json({"checks": edits.checks((request.args.get("ref") or "").strip()[:300], g.user.username)})

    @expose("/api/map/edits", methods=("GET",))
    @has_access_api
    def map_edits(self) -> Response:
        """(0.16.0) What people changed on the map: every change that holds, the last versions, what the forms offer."""
        from supagent.light import edits, entities

        if not _can_edit():
            return _json({"error": "your role may not change the map"}, 403)
        at, viewer = entities.atlas(), entities.Viewer(g.user.username)
        some = {k.key: k.named for k in at.kinds.values() if viewer.kind(k)}
        for _c, label, _n in entities.FAMILIES:
            some.setdefault(entities.plain_name(label), label)
        return _json({"changes": edits.listed(edits.current(), at), "versions": edits.versions(), "verbs": sorted(edits.BACK), **edits.learned(at, viewer),
                      "kinds": [{"kind": k, "label": label} for k, label in sorted(some.items(), key=lambda x: x[1].lower())]})

    def _map_change(self, make: Any) -> Response:
        from supagent.light.edits import Refused

        if not _can_edit():
            return _json({"error": "your role may not change the map"}, 403)
        try:
            return _json(make())
        except Refused as ex:
            return _json({"error": str(ex)}, 409 if "meanwhile" in str(ex) else 400)

    @expose("/api/map/edit", methods=("POST",))
    @has_access_api
    def map_edit(self) -> Response:
        """(0.16.0) One change by hand: {"op": place | like | describe | add | new_kind | kind | holder | link | forget, ...} (light.edits)."""
        from supagent.light import edits

        return self._map_change(lambda: edits.change(_body(), g.user.username))

    @expose("/api/map/restore", methods=("POST",))
    @has_access_api
    def map_restore(self) -> Response:
        from supagent.light import edits

        return self._map_change(lambda: edits.restore(_int(_body().get("version"), 0), g.user.username, _int(_body().get("live"), 0)))

    @expose("/api/map/find", methods=("GET",))
    @has_access_api
    def map_find(self) -> Response:
        from supagent.light import entities

        return _json({"found": entities.find(
            (request.args.get("q") or "")[:100], g.user.username, 60 if request.args.get("kind") else 12, (request.args.get("kind") or "")[:80])})

    @expose("/api/map/names", methods=("GET",))
    @has_access_api
    def map_names(self) -> Response:
        """(0.16.1) The names of the map in one list: ?which=confirm|hand|all &q= &kind= &in=<a label or a field> &offset=."""
        from supagent.light import entities, listing

        if not _can_edit():
            return _json({"error": "your role may not change the map"}, 403)
        if not entities.ready():
            return _json({"making": True})
        return _json(listing.names(g.user.username, request.args.to_dict(), max(0, _int(request.args.get("offset"), 0))))

    @expose("/teach")
    @has_access
    def teach_page(self) -> Any:
        """(0.18.0) One box, one sentence, one list: what the words of the team mean (light.teach)."""
        return self.render_template("supagent/teach.html", nav=_nav("teach"))

    @expose("/routing")
    @has_access
    def routing_page(self) -> Any:
        """The page of 0.17.0: what it held is in Teach."""
        return redirect(url_for("ChatView.teach_page"))

    @expose("/api/teach", methods=("GET",))
    @has_access_api
    def teach_list(self) -> Response:
        from supagent.light import teach

        got = teach.listed()
        if not _can_edit():
            got["said"] = []                                  # (what a colleague wrote is for those who can put it right)
        return _json({**got, "can_edit": _can_edit()})

    @expose("/api/teach/read", methods=("POST",))
    @has_access_api
    def teach_read(self) -> Response:
        """What a sentence teaches, or where a question goes: nothing is kept. {"text": ..., "as_said": true: an explanation, whatever it could be}."""
        from supagent.light import teach

        body = _body()
        text = str(body.get("text") or "")
        if not _can_edit() and not text.strip().endswith("?"):
            return _json({"error": "your role may ask, not teach"}, 403)
        try:
            return _json(teach.read(text, g.user.username, bool(body.get("as_said")), str(body.get("instead_of") or "")))
        except teach.Refused as ex:
            return _json({"error": str(ex)}, 400)

    @expose("/api/teach", methods=("POST",))
    @has_access_api
    def teach_keep(self) -> Response:
        """{"keep": what was understood, "instead_of": the line of the list it was changed from}."""
        from supagent.knowledge.curated import catalog_texts
        from supagent.light import teach

        if not _can_edit():
            return _json({"error": "your role may ask, not teach"}, 403)
        body = _body()
        what, instead_of = body.get("keep") if isinstance(body.get("keep"), dict) else {}, str(body.get("instead_of") or "")
        try:
            if what.get("page"):
                return self._teach_page(str(what["page"]), str(what.get("title") or ""), instead_of)
            before = catalog_texts()
            got = teach.keep(what, g.user.username, instead_of)
        except teach.Refused as ex:
            return _json({"error": str(ex)}, 400)
        _catalog_changed(before)
        return _json(got)

    @staticmethod
    def _teach_page(address: str, title: str, instead_of: str) -> Response:
        """One page, never the ones under it; read in the background. A line changed: the same page at its new address."""
        from superset import db

        from supagent.knowledge.docs import DocError, check_url, configure, refuse_space
        from supagent.models import Doc
        from supagent.tasks import dispatch_doc

        d = db.session.get(Doc, _int(instead_of[5:], 0)) if instead_of.startswith("page:") else None
        there = db.session.query(Doc.id).filter(Doc.url == address).first()
        if there is not None and (d is None or d.id != there[0]):
            return _json({"error": "this page is in the list already"}, 400)
        try:
            check_url(address)
            refuse_space(address)
            if d is None:
                d = Doc(kind="url", created_by=g.user.username, max_pages=1, refresh_days=7)
                d.url = address
                configure(d, {})
                db.session.add(d)
            d.url, d.title = address, title or d.title
        except DocError as ex:
            db.session.rollback()
            return _json({"error": str(ex)}, 400)
        db.session.commit()
        dispatch_doc(d.id)
        return _json({"id": f"page:{d.id}"})

    @expose("/api/teach/remove", methods=("POST",))
    @has_access_api
    def teach_remove(self) -> Response:
        """{"id": a line of the list} -> {"back": what POST api/teach takes to put it back; null for a page}."""
        from supagent.knowledge.curated import catalog_texts
        from supagent.light import teach

        if not _can_edit():
            return _json({"error": "your role may ask, not teach"}, 403)
        ident = str(_body().get("id") or "")
        if re.fullmatch(r"page:\d+", ident):
            return _remove_doc(int(ident[5:]))
        before = catalog_texts()
        try:
            back = teach.take_out(ident, g.user.username)
        except teach.Refused as ex:
            return _json({"error": str(ex)}, 400)
        _catalog_changed(before)
        return _json({"removed": ident, "back": back or None})

    @expose("/api/routing/suggest", methods=("POST",))
    @has_access_api
    def routing_suggest(self) -> Response:
        """{}: the sources no route names yet. {"ask": "index:..."}: what the LLM proposes for that one; nothing is saved."""
        from supagent.light import routing, teach
        from supagent.light.reading import _short

        if not _can_edit():
            return _json({"error": "your role may not change the routing"}, 403)
        ask = str(_body().get("ask") or "").strip()
        if not ask:
            return _json({"sources": routing.unrouted(g.user.username)})
        try:
            got = routing.suggest(ask, g.user.username)
            return _json({**got, "routes": [{**r, "said": teach.sentence(routing.route(r))} for r in got["routes"]]})
        except routing.Refused as ex:
            return _json({"error": str(ex)}, 400)
        except Exception as ex:  # pylint: disable=broad-except   (the LLM is away: said on the page)
            log.warning("supagent: routing: nothing suggested for %s", ask[:100], exc_info=True)
            return _json({"error": f"The LLM did not answer: {_short(ex)}"}, 502)

    @expose("/api/map/doc", methods=("GET",))
    @has_access_api
    def map_doc(self) -> Response:
        """The documentation, written now from the map and the dashboards for what this user may see (light.docs)."""
        from supagent.light import docs, entities

        if not entities.ready():
            return _json({"making": True})
        sections, about = docs.kept(g.user.username)
        return _json({"about": about, "sections": [{"key": s.key, "title": s.title, "html": render_markdown(s.markdown),
                                                    "parts": [{"title": t, "html": render_markdown(m)} for t, m in s.parts]} for s in sections]})

    @expose("/api/map/doc.<fmt>", methods=("GET",))
    @has_access_api
    def map_doc_file(self, fmt: str) -> Response:
        from supagent import export as X
        from supagent.light import docs
        from supagent.textsafe import content_disposition

        if fmt not in ("md", "docx", "pdf"):
            abort(404)
        title, now = "Monitoring documentation", dt.datetime.now()
        sections, _about = docs.kept(g.user.username)
        if fmt == "md":
            data, mime = docs.markdown(sections, title).encode(), "text/markdown; charset=utf-8"
        else:
            doc = docs.document(sections, title, g.user.username, now)
            data, mime = (X.to_pdf(doc), "application/pdf") if fmt == "pdf" else (
                X.to_docx(doc), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        return Response(data, mimetype=mime, headers={"Content-Disposition": content_disposition("attachment", f"monitoring-{now:%Y-%m-%d}.{fmt}"),
                                                      "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @expose("/api/prepare", methods=("POST",))
    @has_access_api
    def prepare_boards(self) -> Response:
        """The chat page is still open: the production dashboards are kept ready for its next question (light mode)."""
        from supagent.light.agent import prepare

        prepare(g.user.username)
        return _json({"ok": True})

    @expose("/api/now", methods=("GET",))
    @has_access_api
    def production_now(self) -> Response:
        """(0.14.0) Production at a glance, for the empty chat: from what is ready, nothing is read and the LLM is not asked."""
        from supagent.light.agent import prepare
        from supagent.light.glance import glance

        prepare(g.user.username)
        return _json(glance(g.user.username))

    # ---- conversations of the caller only
    @staticmethod
    def _conversation(cid: int) -> Any:
        from superset import db

        from supagent.models import Conversation

        conv = db.session.get(Conversation, cid)
        if conv is None or conv.user_id != g.user.id:
            abort(404)
        return conv

    @staticmethod
    def _message_json(m: Any, with_results: bool = True) -> dict:
        from superset import db

        from supagent.models import File
        from supagent.pagekeep import fit_steps

        files = []
        ids = [f["id"] for f in m.files or [] if isinstance(f, dict) and f.get("id")]
        kept = {i for (i,) in db.session.query(File.id).filter(File.id.in_(ids))} if ids else set()   # (0.11.0) not
        for f in m.files or []:                                                     # the files' data (MBs each)
            item = dict(f)
            if f.get("id") in kept:
                item["url"] = f"api/files/{f['id']}"
            files.append(item)
        final = m.status in ("done", "error", "cancelled")
        content = m.content or ""
        if len(content) > MARKDOWN_CHARS:             # an answer that ran on and on: the page shows its beginning
            content = content[:MARKDOWN_CHARS] + "\n\n… (cut here: Copy answer gives all of it)"
        return {"id": m.id, "role": m.role, "status": m.status, "content": m.content or "",
                "html": render_markdown(content) if m.role == "assistant" else None,
                "steps": fit_steps(m.steps), "files": files, "feedback": m.feedback, "feedback_reason": m.feedback_reason,
                "results": _page_results(m) if final and with_results else [],
                "created_at": m.created_at, "finished_at": m.finished_at if final else None, "topic": m.topic}

    @expose("/api/conversations", methods=("GET",))
    @has_access_api
    def conversations(self) -> Response:
        from superset import db

        from supagent.models import Conversation

        rows = (db.session.query(Conversation).filter_by(user_id=g.user.id)
                .order_by(Conversation.updated_at.desc()).limit(100).all())
        return _json({"conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in rows]})

    @expose("/api/conversations/<int:cid>", methods=("GET",))
    @has_access_api
    def conversation(self, cid: int) -> Response:
        from superset import db

        from supagent.models import Message

        conv = self._conversation(cid)
        # (0.10.11.1) the rows of the last answers only: an earlier answer's come when asked (results_later)
        msgs = (db.session.query(Message).options(defer(Message.results)).filter_by(conversation_id=conv.id)
                .order_by(Message.id).all())
        if expire_stale(msgs):
            db.session.commit()
        sizes = dict(db.session.query(Message.id, sa.func.length(sa.cast(Message.results, sa.Text)))
                     .filter(Message.conversation_id == conv.id).all())
        inline = {m.id for m in msgs if m.role == "assistant"}
        # an answer's rows kept before 0.10.11.1 can weigh tens of megabytes: never read to open the chat, only when
        # asked (the message's own request bounds them then, once)
        inline = {i for i in sorted(inline)[-RESULTS_INLINE:] if (sizes.get(i) or 0) <= INLINE_BYTES}
        out = []
        for m in msgs:
            item = self._message_json(m, with_results=m.id in inline)
            if m.id not in inline and m.role == "assistant" and (sizes.get(m.id) or 0) > 4 and \
                    m.status in ("done", "error", "cancelled"):
                item["results_later"] = True
            out.append(item)
        return _json({"id": conv.id, "title": conv.title, "messages": out})

    @expose("/api/conversations/<int:cid>", methods=("DELETE",))
    @has_access_api
    def delete_conversation(self, cid: int) -> Response:
        from supagent.chats import delete

        conv = self._conversation(cid)
        delete([conv.id])
        return _json({"deleted": cid})

    @expose("/api/ask", methods=("POST",))
    @has_access_api
    def ask(self) -> Response:
        from superset import db

        from supagent.models import Conversation, Message
        from supagent.tasks import dispatch_answer

        body = _body()
        question = str(body.get("question") or "").strip()
        if not question:
            return _json({"error": "empty question"}, 400)
        if len(question) > 8000:
            return _json({"error": "question too long (8000 characters at most)"}, 400)
        cid = body.get("conversation_id")
        if cid:
            conv = self._conversation(_int(cid, 0))
            db.session.query(Conversation.id).filter(Conversation.id == conv.id).with_for_update().first()   # (0.11.0)
            #   one question at a time: a double click waits for the first one's row, then sees it busy
            busy = db.session.query(Message).filter(Message.conversation_id == conv.id,
                                                    Message.status.in_(("pending", "running", "cancelling"))).all()
            if expire_stale(busy):
                db.session.commit()
                busy = [m for m in busy if m.status in ("pending", "running", "cancelling")]
            if busy:
                return _json({"error": "the previous question of this conversation is still being answered"}, 409)
        else:
            conv = Conversation(user_id=g.user.id, title=question[:120])
            db.session.add(conv)
            db.session.flush()
        db.session.add(Message(conversation_id=conv.id, role="user", content=question, status="done"))
        answer = Message(conversation_id=conv.id, role="assistant", status="pending", steps=[])
        db.session.add(answer)
        conv.updated_at = dt.datetime.utcnow()
        db.session.commit()
        where = dispatch_answer(answer.id)
        return _json({"conversation_id": conv.id, "message_id": answer.id, "executor": where})

    @expose("/api/messages/<int:mid>", methods=("GET",))
    @has_access_api
    def message(self, mid: int) -> Response:
        from superset import db

        from supagent.models import Message

        m = db.session.get(Message, mid)
        if m is None:
            abort(404)
        self._conversation(m.conversation_id)
        if expire_stale([m]):
            db.session.commit()
        return _json(self._message_json(m))

    @expose("/api/messages/<int:mid>/cancel", methods=("POST",))
    @has_access_api
    def cancel(self, mid: int) -> Response:
        """Stop an answer, at once: the conversation takes the next question right away. A step
        already running (an LLM call, a query) ends on its own; its result is thrown away and
        the agent does nothing more."""
        from superset import db

        from supagent.models import Message

        m = db.session.get(Message, mid)
        if m is None:
            abort(404)
        self._conversation(m.conversation_id)
        now = dt.datetime.utcnow()
        # only an answer still being answered: one that has just finished keeps its answer
        (db.session.query(Message).filter(Message.id == mid, Message.status.in_(("pending", "running", "cancelling")))
         .update({"status": "cancelled", "content": "(stopped)", "finished_at": now, "updated_at": now},
                 synchronize_session=False))
        db.session.commit()
        status = db.session.query(Message.status).filter(Message.id == mid).scalar()
        return _json({"status": status})

    @expose("/api/messages/<int:mid>/results/<int:n>.xlsx", methods=("GET",))
    @has_access_api
    def result_xlsx(self, mid: int, n: int) -> Response:
        """One query result of an answer as an Excel file (the rows the page shows)."""
        import tempfile

        from superset import db

        from supagent.files import write_xlsx
        from supagent.models import Message

        m = db.session.get(Message, mid)
        if m is None:
            abort(404)
        self._conversation(m.conversation_id)
        results = m.results or []
        if not 0 <= n < len(results):
            abort(404)
        res = results[n]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "result.xlsx")
            write_xlsx(path, res.get("columns") or [], [tuple(r) for r in res.get("rows") or []],
                       {"generated": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}", "by": g.user.username,
                        "database": res.get("database") or "", "rows": len(res.get("rows") or []),
                        "truncated": "yes" if res.get("truncated") else "no", "query": res.get("sql") or ""})
            with open(path, "rb") as fh:
                data = fh.read()
        return Response(data, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="result-{mid}-{n + 1}.xlsx"',
                                 "X-Content-Type-Options": "nosniff"})

    @expose("/api/chats/search", methods=("GET",))
    @has_access_api
    def search_chats(self) -> Response:
        """The user's own chats like ?q= (the knowledge store: by words and meaning; else the words in the
        messages), newest conversation first among the closest: [{conversation_id, message_id, title, question,
        snippet, at}]."""
        from sqlalchemy import func as sa_func
        from superset import db

        from supagent.models import Conversation, Message

        q = " ".join((request.args.get("q") or "").split())[:200]
        if len(q) < 2:
            return _json({"results": [], "by": None})
        me = g.user.id
        hits: list[dict[str, Any]] = []
        by = "words"
        try:
            from supagent.knowledge import pgstore

            if pgstore.active():
                from supagent import settings

                for h in pgstore.chats(q, me, k=30, min_cos=float(settings.get("search.chat_box_similarity") or 0)):
                    hits.append({"conversation_id": h.get("conversation_id"), "message_id": h.get("message_id"),
                                 "question": h.get("question") or "", "snippet": (h.get("answer") or "")[:220],
                                 "at": h.get("at")})
                by = "store"
        except Exception:  # pylint: disable=broad-except   (the words below)
            log.warning("supagent: chat search in the store", exc_info=True)
        if not hits:
            by = "words"
            words = [w for w in re.findall(r"\w{2,}", q.lower())][:6]
            rows = db.session.query(Message).join(Conversation, Conversation.id == Message.conversation_id).filter(
                Conversation.user_id == me)
            for w in words:
                rows = rows.filter(sa_func.lower(Message.content).like(f"%{_like(w)}%", escape="\\"))
            for m in rows.order_by(Message.id.desc()).limit(60):
                text_ = m.content or ""
                at = text_.lower().find(words[0]) if words else 0
                start = max(0, at - 80)
                hits.append({"conversation_id": m.conversation_id, "message_id": m.id,
                             "question": text_[:200] if m.role == "user" else "",
                             "snippet": ("\u2026" if start else "") + text_[start:start + 220].replace("\n", " "),
                             "at": m.created_at.isoformat(timespec="minutes") if m.created_at else None})
        titles = {c.id: c.title for c in db.session.query(Conversation).filter(
            Conversation.user_id == me, Conversation.id.in_({h["conversation_id"] for h in hits if h["conversation_id"]}
                                                          or {-1}))}
        seen: set[int] = set()
        out = []
        for h in hits:                           # one per conversation (its closest), only conversations still there
            cid = h["conversation_id"]
            if cid not in titles or cid in seen:
                continue
            seen.add(cid)
            out.append({**h, "title": titles[cid] or f"Conversation {cid}"})
        return _json({"results": out[:20], "by": by})


    # ---- (0.13.0) the daily reports of the caller
    @staticmethod
    def _report(rid: int) -> Any:
        from superset import db

        from supagent.models import Report

        r = db.session.get(Report, rid)
        if r is None or r.user_id != g.user.id:
            abort(404)
        return r

    @expose("/api/reports", methods=("GET",))
    @has_access_api
    def reports(self) -> Response:
        from supagent.light import reports as R
        from supagent.light import setting

        return _json({"reports": [R.to_json(r) for r in R.of_user(g.user.id)], "running": R.running(),
                      "enabled": bool(setting("reports.enabled", True)),
                      "can_email": bool(R._address(g.user.id)), "server_time": dt.datetime.now().strftime("%H:%M")})

    @expose("/api/reports", methods=("POST",))
    @has_access_api
    def add_report(self) -> Response:
        """A report from the page's form: {time: "08:00", days: [0..6], email: true}; it reads the production dashboards."""
        from supagent.light import reports as R

        body = _body()
        at = R.time_of(str(body.get("time") or "08:00"))
        if at is None:
            return _json({"error": "write the time like 08:00"}, 400)
        days = [int(d) for d in body.get("days") or [] if str(d).isdigit() and int(d) < 7]
        try:
            r, _again = R.create(g.user.id, at[0], at[1], days, [], body.get("language") == "French",
                                 R._address(g.user.id) if body.get("email") else None)
        except ValueError as ex:
            return _json({"error": str(ex)}, 400)
        return _json({"report": R.to_json(r)})

    @expose("/api/reports/<int:rid>", methods=("POST",))
    @has_access_api
    def change_report(self, rid: int) -> Response:
        from superset import db

        from supagent.light import reports as R

        r, body = self._report(rid), _body()
        if "enabled" in body:
            r.enabled = bool(body["enabled"])
        if body.get("time"):
            at = R.time_of(str(body["time"]))
            if at is None:
                return _json({"error": "write the time like 08:00"}, 400)
            r.hour, r.minute = at
            now = dt.datetime.now()
            r.last_day = now.date().isoformat() if (now.hour, now.minute) >= at else None
        if "email" in body:
            r.email = R._address(g.user.id) if body["email"] else None
        db.session.commit()
        return _json({"report": R.to_json(r)})

    @expose("/api/reports/<int:rid>", methods=("DELETE",))
    @has_access_api
    def delete_report(self, rid: int) -> Response:
        """The schedule goes; the reports already made stay in their conversation."""
        from superset import db

        db.session.delete(self._report(rid))
        db.session.commit()
        return _json({"deleted": rid})

    @expose("/api/reports/<int:rid>/run", methods=("POST",))
    @has_access_api
    def run_report(self, rid: int) -> Response:
        from supagent.light import reports as R
        from supagent.tasks import dispatch_answer

        r = self._report(rid)
        mid = R.open_message(r)
        dispatch_answer(mid)
        return _json({"conversation_id": r.conversation_id, "message_id": mid})

    # ---- notes (0.7): written in a few seconds by any user, for the team or for themselves; read in the chat's
    # Notes drawer and the Data dictionary; found by the agent with their author and day (not verified)
    @expose("/api/notes", methods=("GET",))
    @has_access_api
    def notes(self) -> Response:
        """A page of the notes this user may read (?q= every word, ?offset=, ?limit=, ?mine=1, ?tag=), pinned
        first then the newest; on the first page, the catalog's notes with the same words (read only)."""
        from supagent.knowledge import notes as N

        args = request.args
        try:
            offset, limit = max(0, int(args.get("offset") or 0)), max(1, min(100, int(args.get("limit") or 20)))
        except ValueError:
            return _json({"error": "offset and limit are numbers"}, 400)
        q = (args.get("q") or "").strip()
        rows, total = N.listing(g.user.id, q, offset, limit, mine=args.get("mine") == "1", tag=args.get("tag") or None,
                                every_group=_is_admin())
        admin = _can_edit()
        names = N.authors({n.user_id for n in rows if n.user_id})
        out: dict[str, Any] = {"notes": [N.to_json(n, g.user.id, admin, names) for n in rows], "total": total,
                               "offset": offset, "limit": limit, "is_admin": admin, "can_share": _can_share(),
                               "can_delete": _can_delete(), "groups": _groups_json(every=_is_admin())}
        if not offset:
            out["catalog"] = N.catalog_notes(q, 5)
        return _json(out)

    @expose("/api/sharing", methods=("GET",))
    @has_access_api
    def sharing(self) -> Response:
        """What this user may share (0.9.6): its permission, "can share on AIAgent", is declared here so that Superset
        keeps it; notes and memories for everyone or a group check it."""
        return _json({"can_share": _can_share(), "groups": _groups_json(every=_is_admin())})

    @expose("/api/notes", methods=("POST",))
    @has_access_api
    def add_note(self) -> Response:
        from supagent.knowledge import notes as N

        body = _body()
        scope = str(body.get("scope") or ("team" if _can_share() else "user"))
        if scope in ("team", "group") and not _can_share():
            return _json({"error": "your role (AI Viewer) writes notes for yourself only"}, 403)
        try:
            group = N.group_of(body.get("group_id") or body.get("group"), g.user, admin=_is_admin()) \
                if scope == "group" else None
            n = N.add(g.user.id, str(body.get("text") or ""), title=body.get("title"),
                      scope=scope, tags=body.get("tags"), meeting_on=body.get("meeting_on"),
                      source="command" if body.get("source") == "command" else "page", by=g.user.username,
                      group_id=group.id if group is not None else None)
        except N.NoteError as ex:
            return _json({"error": str(ex)}, 400)
        _sync_chunks("note:")
        return _json({"note": N.to_json(n, g.user.id, _can_edit(), N.authors({n.user_id}))})

    def _note(self, note_id: int) -> Any:
        """The note if this user may change it (its author; an admin for a team note), else 404."""
        from superset import db

        from supagent.knowledge import notes as N
        from supagent.models import Note

        n = db.session.get(Note, note_id)
        if n is None or not N.can_change(n, g.user.id, _can_edit()):
            abort(404)
        return n

    @expose("/api/notes/<int:note_id>", methods=("POST",))
    @has_access_api
    def change_note(self, note_id: int) -> Response:
        from superset import db

        from supagent.knowledge import notes as N

        n = self._note(note_id)
        body = _body()
        changes = {k: v for k, v in body.items() if k in ("text", "title", "tags", "meeting_on", "scope")}
        scope = changes.get("scope")
        if scope is not None and scope != n.scope:      # (0.11.0) shared as when it is made: by a role that shares,
            if scope in ("team", "group") and not _can_share():    # a group of the author's
                return _json({"error": "your role (AI Viewer) writes notes for yourself only"}, 403)
            if scope == "group":
                try:
                    group = N.group_of(body.get("group_id") or body.get("group"), g.user, admin=_is_admin())
                except N.NoteError as ex:
                    return _json({"error": str(ex)}, 400)
                if group is None:
                    return _json({"error": "a note for a group needs the group"}, 400)
                n.group_id = group.id
        try:
            N.update(n, changes, by=g.user.username)
        except N.NoteError as ex:
            return _json({"error": str(ex)}, 400)
        if "pinned" in body and _can_edit():               # pinned for everyone: an editor's
            n.pinned = bool(body.get("pinned"))
            db.session.commit()
        _sync_chunks("note:")
        return _json({"note": N.to_json(n, g.user.id, _can_edit(), N.authors({n.user_id}))})

    @expose("/api/notes/<int:note_id>", methods=("DELETE",))
    @has_access_api
    def delete_note(self, note_id: int) -> Response:
        from superset import db

        from supagent.knowledge import notes as N
        from supagent.models import Note

        n = db.session.get(Note, note_id)
        if n is None or not N.can_change(n, g.user.id, _can_delete()):   # another's note: a deletion (AI Admin)
            abort(404)
        N.remove(n)
        _sync_chunks("note:")
        return _json({"deleted": note_id})

    @expose("/api/notes/<int:note_id>/promote", methods=("POST",))
    @has_access_api
    def promote_note(self, note_id: int) -> Response:
        """An admin makes a catalog entry (a verified note) of a team note."""
        from supagent.knowledge import notes as N
        from supagent.knowledge.catalog import CatalogError
        from supagent.knowledge.curated import catalog_texts

        if not _can_edit():
            abort(404)
        n = self._note(note_id)
        before = catalog_texts()
        try:
            e = N.promote(n, by=g.user.username)
        except (N.NoteError, CatalogError) as ex:
            return _json({"error": str(ex)}, 400)
        return _json({"entry_id": e.id, "applied": _catalog_changed(before),
                      "note": N.to_json(n, g.user.id, True, N.authors({n.user_id}))})

    @expose("/api/messages/<int:mid>/feedback", methods=("POST",))
    @has_access_api
    def feedback(self, mid: int) -> Response:
        """Helpful (+1), Not right (-1) or taken back (0): counted, with what the person says is right (`reason`), for the people
        who teach the chat; the answer gives the sentence of Teach it leads to."""
        from superset import db

        from supagent.light import known
        from supagent.models import Message

        m = db.session.get(Message, mid)
        if m is None or m.role != "assistant":
            abort(404)
        self._conversation(m.conversation_id)
        body = _body()
        value = _int(body.get("value"), 0)
        reason = " ".join(str(body.get("reason") or "").split())[:1000]
        again = bool(reason) and value == -1 and m.feedback == -1          # the reason of a Not right given before
        m.feedback = value if value in (-1, 1) else None
        m.feedback_reason = (reason or None) if value == -1 else None
        if value == -1 and not again:
            known.forget(m.steps or [])              # (0.18.0) the same question will be chosen again
        db.session.commit()
        return _json({"feedback": m.feedback, "feedback_reason": m.feedback_reason,
                      **({"teach": self._to_teach(m) if value else ""} if not again else {})})

    @staticmethod
    def _to_teach(m: Any) -> str:
        """(0.18.0) The sentence of Teach an answer leads to: the way it was read, to keep (Helpful) or to change (Not helpful)."""
        from superset import db

        from supagent.light import teach
        from supagent.models import Message

        q = db.session.query(Message.content).filter(Message.conversation_id == m.conversation_id, Message.id < m.id, Message.role == "user").order_by(Message.id.desc()).first()
        if q is None:
            return ""
        return (teach.from_answer if m.feedback == 1 else teach.to_correct)(q[0] or "", m.steps or [])

    @expose("/api/files/<int:fid>", methods=("GET",))
    @has_access_api
    def file(self, fid: int) -> Response:
        from superset import db

        from supagent.models import File, Message

        f = db.session.get(File, fid)
        if f is None:
            abort(404)
        m = db.session.get(Message, f.message_id)
        if m is None:
            abort(404)
        self._conversation(m.conversation_id)
        inline = (f.mime or "").startswith("image/") and not request.args.get("download")
        from supagent.textsafe import content_disposition

        headers = {"Content-Disposition": content_disposition("inline" if inline else "attachment", f.name or "file"),
                   "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"}
        return Response(f.data, mimetype=f.mime or "application/octet-stream", headers=headers)


def _page_args(default_size: int = 50) -> tuple[int, int]:
    """The page (from 0) and its size asked by a list of the pages."""
    return max(0, _int(request.args.get("page"), 0)), min(200, max(5, _int(request.args.get("size"), default_size)))


def _visible_databases() -> set[int]:
    from supagent.security import visible_databases

    return visible_databases()


class KnowledgeView(BaseView):
    route_base = "/supagent/dictionary"
    default_view = "index"
    class_permission_name = "AIAgentDictionary"
    method_permission_name = {
        "index": "read", "summary": "read", "objects": "read", "obj": "read", "search": "read", "item": "read", "knowledge": "read",
        "edit": "write"}

    @expose("/api/search", methods=("GET",))
    @has_access_api
    def search(self) -> Response:
        """What was learned and written, for a query: the pieces found (at most SEARCH_ALL), each with where it is read or
        edited ("link")."""
        from supagent.knowledge.search import link_of, search
        from supagent.knowledge.spelling import correct

        q = (request.args.get("q") or "").strip()
        kind = request.args.get("kind") or None
        if not q:
            return _json({"results": []})
        kinds = (kind,) if kind else None
        found = search(q, SEARCH_ALL, kinds)
        out = [{"ref": r["ref"], "kind": r["kind"], "title": r["title"], "via": r.get("via"),
                "text": (r.get("text") or "")[:700] + ("…" if len(r.get("text") or "") > 700 else ""),
                "link": link_of(r["ref"])} for r in found]
        return _json({"results": out, "total": len(out), "capped": len(out) >= SEARCH_ALL,
                      "read": correct(q)["changes"]})           # the words read otherwise (cached: no second look)

    @expose("/api/item", methods=("GET",))
    @has_access_api
    def item(self) -> Response:
        """One piece of the knowledge (?ref=note:5), for a user who may search it: the page's links open it."""
        from supagent.knowledge.search import item

        got = item(request.args.get("ref") or "")
        return _json(got) if got else _json({"error": "not found, or not yours to read"}, 404)
    template_folder = os.path.join(HERE, "templates")

    @expose("/")
    @has_access
    def index(self) -> Any:
        return self.render_template("supagent/dictionary.html", nav=_nav("dictionary"))

    @staticmethod
    def _sources() -> dict[int, Any]:
        from supagent.knowledge.curated import sources_of_user

        return {s.id: s for s in sources_of_user()}

    @expose("/api/summary", methods=("GET",))
    @has_access_api
    def summary(self) -> Response:
        from sqlalchemy import func
        from superset import db

        from supagent.models import KObject, Run

        sources = self._sources()
        out = []
        for sid, s in sources.items():
            counts = dict(db.session.query(KObject.kind, func.count(KObject.id))
                          .filter(KObject.source_id == sid, KObject.gone_at.is_(None)).group_by(KObject.kind).all())
            described = (db.session.query(func.count(KObject.id))
                         .filter(KObject.source_id == sid, KObject.gone_at.is_(None),
                                 KObject.description.isnot(None), KObject.description != "").scalar())
            unverified = (db.session.query(func.count(KObject.id))
                          .filter(KObject.source_id == sid, KObject.description_source == "llm",
                                  KObject.verified.is_(False), KObject.gone_at.is_(None)).scalar())
            out.append({"id": sid, "database_id": s.database_id, "database": s.database_name, "backend": s.backend,
                        "last_learned_at": s.last_learned_at, "counts": counts, "described": described,
                        "unverified": unverified, "stats": s.stats or {}})
        runs = db.session.query(Run).order_by(Run.id.desc()).limit(5).all()
        return _json({"sources": out, "is_admin": _can_edit(), "can_delete": _can_delete(),
                      "runs": [{"id": r.id, "reason": r.reason, "status": r.status, "started_at": r.started_at,
                                "finished_at": r.finished_at} for r in runs]})

    @expose("/api/objects", methods=("GET",))
    @has_access_api
    def objects(self) -> Response:
        from superset import db

        from supagent.models import KObject

        sources = self._sources()
        q = db.session.query(KObject).filter(KObject.source_id.in_(list(sources) or [-1]))
        args = request.args
        if args.get("source"):
            q = q.filter(KObject.source_id == _int(args["source"], -1))
        if args.get("kind"):
            q = q.filter(KObject.kind == args["kind"])
        if args.get("parent"):
            q = q.filter(KObject.parent == args["parent"])
        show = args.get("show", "")
        if show == "unverified":
            q = q.filter(KObject.description_source == "llm", KObject.verified.is_(False))
        elif show == "undescribed":
            q = q.filter((KObject.description.is_(None)) | (KObject.description == ""))
        elif show == "gone":
            from supagent.knowledge.deactivate import DEACTIVATED

            q = q.filter(KObject.gone_at.isnot(None), KObject.gone_at != DEACTIVATED)
        elif show == "deactivated":              # (0.10.9.1) what the team deactivated
            from supagent.knowledge.deactivate import DEACTIVATED

            q = q.filter(KObject.gone_at == DEACTIVATED)
        if show not in ("gone", "deactivated"):
            q = q.filter(KObject.gone_at.is_(None))
        text = (args.get("q") or "").strip()
        if text:
            like = f"%{text}%"
            q = q.filter(KObject.name.ilike(like) | KObject.description.ilike(like) | KObject.parent.ilike(like))
        total = q.count()
        page = max(0, _int(args.get("page"), 0))
        size = min(200, max(10, _int(args.get("size"), 50)))
        from sqlalchemy import case, func

        group = func.coalesce(func.nullif(KObject.parent, ""), KObject.name)     # an index, then its fields
        head = case((KObject.kind.in_(("index", "metric", "family")), 0), else_=1)
        rows = q.order_by(group, head, KObject.name).offset(page * size).limit(size).all()
        return _json({"total": total, "page": page, "size": size, "objects": [_obj_row(o, sources, of) for of in [_indices_of(rows)] for o in rows]})

    @expose("/api/objects/<int:oid>", methods=("GET",))
    @has_access_api
    def obj(self, oid: int) -> Response:
        from superset import db

        from supagent.models import Change, KObject

        sources = self._sources()
        o = db.session.get(KObject, oid)
        if o is None or o.source_id not in sources:
            abort(404)
        row = _obj_row(o, sources, _indices_of([o]))
        row.update(stats=o.stats or {}, synonyms=o.synonyms or [], backend_help=o.backend_help,
                   first_seen=o.first_seen, last_seen=o.last_seen, gone_at=o.gone_at)
        kids_kind = {"metric": "label", "index": "field"}.get(o.kind)
        if kids_kind:
            kids = (db.session.query(KObject).filter_by(source_id=o.source_id, kind=kids_kind, parent=o.name)
                    .order_by(KObject.name).limit(500).all())
            row["children"] = [_obj_row(k, sources, {(o.source_id, o.name): o.stats or {}}) for k in kids]
        if o.kind == "label":
            others = (db.session.query(KObject.parent).filter(KObject.source_id == o.source_id, KObject.kind == "label",
                                                              KObject.name == o.name, KObject.id != o.id,
                                                              KObject.gone_at.is_(None)).limit(300).all())
            row["also_on"] = sorted(p for (p,) in others)
        changes = db.session.query(Change).filter_by(object_id=o.id).order_by(Change.id.desc()).limit(30).all()
        row["changes"] = [{"at": c.at, "change": c.change, "detail": c.detail or {}, "run": c.run_id} for c in changes]
        return _json(row)

    @expose("/api/objects/<int:oid>", methods=("POST",))
    @has_access_api
    def edit(self, oid: int) -> Response:
        """Admins: write or approve a description (it becomes curated: the learner never changes it)."""
        from superset import db

        from supagent.models import KObject

        if not _can_edit():
            return _json({"error": "only editors may change the dictionary"}, 403)
        o = db.session.get(KObject, oid)
        if o is None or o.source_id not in self._sources():
            abort(404)
        body = _body()
        if "description" in body:
            text = str(body.get("description") or "").strip()
            o.description = text or None
            o.description_source = "curated" if text else None
            o.verified = bool(text)
        if body.get("approve") and o.description:
            o.verified = True
        if "category" in body:
            o.category = str(body.get("category") or "").strip()[:64] or None
        if "unit" in body:
            o.unit = str(body.get("unit") or "").strip()[:64] or None
        if "synonyms" in body:
            syn = body.get("synonyms")
            o.synonyms = [s.strip() for s in (syn if isinstance(syn, list) else str(syn or "").split(","))
                          if str(s).strip()] or None
        changed_ids = [o.id]
        if "active" in body:                     # (0.10.9.1) deactivated: the agent and the search never use it
            from supagent.knowledge.deactivate import CHILD_KIND, set_active

            set_active(o, bool(body.get("active")))
            if o.kind in CHILD_KIND:
                changed_ids += [k.id for k in db.session.query(KObject).filter(
                    KObject.source_id == o.source_id, KObject.parent == o.name,
                    KObject.kind == CHILD_KIND[o.kind])]
        from supagent.knowledge.freshness import touch

        touch()                                  # every server: the next answer uses it
        db.session.commit()
        try:                                     # and the agent's search finds it in a moment
            _apply("objects", ids=changed_ids)
        except Exception:  # pylint: disable=broad-except
            db.session.rollback()
            log.warning("supagent: search pieces of %s: not written", o.name, exc_info=True)
        return _json({**_obj_row(o, self._sources()), "changed": changed_ids})


    @expose("/api/knowledge", methods=("GET",))
    @has_access_api
    def knowledge(self) -> Response:
        """What the team gave the agent, read only (the settings page changes it): what it wrote, the documents and
        sites. A formula of one database is shown only to the users who may query that database."""
        from superset import db

        from supagent.knowledge.catalog import AGENT
        from supagent.models import Doc, Entry

        dbs = _visible_databases()
        entries = []
        for e in (db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.enabled.is_(True), Entry.classification.notin_(("map", "routing")))
                  .order_by(Entry.classification, Entry.category, Entry.title)):
            database_id = (e.evidence or {}).get("database_id")
            if database_id is not None and int(database_id) not in dbs:
                continue
            entries.append({"id": e.id, "title": e.title, "classification": e.classification, "category": e.category,
                            "fmt": e.fmt, "content": e.content or "", "updated_at": e.updated_at,
                            "by": "the agent" if e.updated_by == AGENT else (e.updated_by or e.created_by or "")})
        pieces = AdminView._doc_pieces()
        rows = (db.session.query(Doc, sa.func.length(Doc.content), sa.func.substr(Doc.content, 1, 1500), _page_count())
                .options(defer(Doc.content), defer(Doc.pages))      # (0.11.0) a wiki's text and pages never loaded
                .filter(Doc.enabled.is_(True)).order_by(Doc.title).all())
        docs = [{"id": d.id, "title": d.title or d.url or f"document {d.id}", "kind": d.kind, "url": d.url,
                 "category": d.category, "status": d.status, "pages": int(n_pages or 0) or None,
                 "chars": int(chars or 0), "excerpt": head or "", "fetched_at": d.fetched_at, "pieces": pieces.get(d.id)}
                for d, chars, head, n_pages in rows]
        return _json({"entries": entries, "docs": docs})


def _indices_of(some: Any) -> dict[tuple[int, str], dict]:
    """What was learned of the indices of these fields: a field is described with its index (which date is the time of the records)."""
    from superset import db

    from supagent.models import KObject

    names = {(o.source_id, o.parent) for o in some if o.kind == "field"}
    return {(s, n): st or {} for s, n, st in db.session.query(KObject.source_id, KObject.name, KObject.stats).filter(
        KObject.kind == "index", KObject.name.in_({n for _s, n in names}))} if names else {}


def _obj_row(o: Any, sources: dict[int, Any], indices: dict[tuple[int, str], dict] | None = None) -> dict:
    from supagent.knowledge import roles
    from supagent.knowledge.deactivate import DEACTIVATED

    st = o.stats or {}
    its = roles.role(o.name, o.data_type, st, (indices or {}).get((o.source_id, o.parent)), str(o.unit or "")) if o.kind == "field" else None
    src = sources.get(o.source_id)
    return {"id": o.id, "kind": o.kind, "parent": o.parent or None, "name": o.name, "database": src.database_name
            if src else None, "source_id": o.source_id, "data_type": o.data_type, "metric_type": o.metric_type,
            "unit": o.unit, "description": o.description, "description_source": o.description_source,
            "verified": bool(o.verified), "category": o.category, "holds": its.text if its is not None else "",
            "gone": o.gone_at is not None and o.gone_at != DEACTIVATED, "deactivated": o.gone_at == DEACTIVATED,
            "series": st.get("series"), "cardinality": st.get("cardinality"), "docs": st.get("docs")}


class AdminView(BaseView):
    route_base = "/supagent/admin"
    default_view = "index"
    class_permission_name = ADMIN_VIEW
    # (0.9.6) write: the settings (an admin's); read: the knowledge the dictionary's pages read (an editor's too);
    # edit: the knowledge written (an editor's); delete: the knowledge deleted (an admin's)
    method_permission_name = {
        "index": "write", "refresh_boards": "write", "check_everything": "write", "get_settings": "write", "put_settings": "write",
        "test_llm": "write", "test_source": "write", "hosts_data": "write", "learn": "write", "backups": "write", "backup_file": "write",
        "backup_restore": "write", "backup_upload": "write", "stop_learning": "write", "runs": "write", "usage": "write",
        "usage_data": "write", "dashlist_set": "write", "dashlist_matching": "write", "dashlist_all": "write", "dashlist_default": "write",
        "dashlist_list_now": "write",
        "entries": "read", "entry_history": "read", "export_catalog": "read", "docs": "read", "doc_pages": "read", "apply_status": "read",
        "dashlist_sources": "read", "dashlist_rows": "read", "dashlist_children": "read",
        "doc_page_remove": "delete", "delete_entry": "delete", "delete_doc": "delete",
        "doc_page_restore": "edit", "create_entry": "edit", "update_entry": "edit", "restore_entry": "edit", "put_catalog": "edit",
        "add_doc": "edit", "edit_doc": "edit", "refresh_doc": "edit"}


    # ---- documents and sites
    @staticmethod
    def _doc_json(d: Any, pieces: dict[int, int] | None = None, chars: int | None = None,
                  page_count: int | None = None) -> dict:
        """A document for the page: never its secret (describe_auth says whether one is set). (0.10.12) Its pages
        listed when they are few (a wiki of thousands: their number; the list of its pages is its own page; (0.11.0)
        counted by the database when `page_count` is given, the list then read only when it is short)."""
        from supagent.knowledge.docs import describe_auth, read_log, reader_of

        last = read_log(d.id) if d.kind == "url" else {}
        if page_count is None:
            page_count = len(d.pages or [])
        pages = (d.pages or []) if page_count <= DOC_PAGES_LISTED else []
        return {"id": d.id, "kind": d.kind, "title": d.title, "url": d.url, "category": d.category,
                "pages": [{k: p.get(k) for k in ("url", "title", "chars")} for p in pages if isinstance(p, dict)],
                "page_count": page_count,
                "chars": chars if chars is not None else len(d.content or ""), "max_pages": d.max_pages,
                "refresh_days": d.refresh_days, "enabled": d.enabled, "status": d.status, "error": d.error,
                "fetched_at": d.fetched_at, "created_by": d.created_by, "reader": d.reader or "",
                "reads_as": reader_of(d) if d.kind == "url" else "upload", "auth": describe_auth(d),
                "pieces": (pieces or {}).get(d.id),
                # (0.10.7) the last reading: pages not read, and the limit reached with pages left unread
                "read": {k: last.get(k) for k in ("not_read", "left", "limit_reached")} if last else None}

    @staticmethod
    def _doc_pieces() -> dict[int, int]:
        """The pieces of each document in the agent's search (supagent_chunk refs doc:<id>#<n>)."""
        from superset import db

        from supagent.models import Chunk

        out: dict[int, int] = {}
        if db.engine.dialect.name == "postgresql":     # (0.11.0) counted by the database: a wiki's 500,000 pieces
            head = sa.func.split_part(Chunk.ref, "#", 1)   # were read one by one
        else:
            head = sa.case((sa.func.instr(Chunk.ref, "#") > 0, sa.func.substr(Chunk.ref, 1, sa.func.instr(Chunk.ref, "#") - 1)),
                           else_=Chunk.ref)
        for ref, n in db.session.query(head, sa.func.count()).filter(Chunk.kind == "doc").group_by(head):
            ident = str(ref or "").split(":", 1)[-1]
            if ident.isdigit():
                out[int(ident)] = out.get(int(ident), 0) + int(n or 0)
        return out

    @expose("/api/docs", methods=("GET",))
    @has_access_api
    def docs(self) -> Response:
        from superset import db

        from supagent.models import Doc

        pieces = self._doc_pieces()
        rows = (db.session.query(Doc, sa.func.length(Doc.content), _page_count())                 # (0.10.12) a wiki's
                .options(defer(Doc.content), defer(Doc.pages)).order_by(Doc.id.desc()).all())    # text, (0.11.0) and its
        from supagent.knowledge.docs import single_page

        return _json({"single_page": single_page(),
                      "docs": [self._doc_json(d, pieces, int(n or 0), int(k or 0)) for d, n, k in rows]})   # pages'
        #                                                                                       list when it is long

    @expose("/api/docs", methods=("POST",))
    @has_access_api
    def add_doc(self) -> Response:
        from superset import db

        from supagent.knowledge.docs import DocError, check_url, html_to_text
        from supagent.models import Doc

        body = _body()
        kind = "url" if body.get("url") else "upload"
        d = Doc(kind=kind, title=(str(body.get("title") or "").strip() or None), category=body.get("category"),
                created_by=g.user.username, max_pages=max(1, min(_int(body.get("max_pages"), 1), MAX_DOC_PAGES)),
                refresh_days=max(1, _int(body.get("refresh_days"), 7)))
        if kind == "url":
            from supagent.knowledge.docs import configure, refuse_space

            d.url = str(body["url"]).strip()
            try:
                check_url(d.url)
                refuse_space(d.url)
                configure(d, body)                         # how it is read, its sign-in (the secret encrypted)
            except DocError as ex:
                return _json({"error": str(ex)}, 400)
        else:
            text = str(body.get("content") or "")
            if not text.strip():
                return _json({"error": "empty document"}, 400)
            if len(text) > 20_000_000:
                return _json({"error": "document too large (20 MB of text at most)"}, 400)
            if (body.get("name") or "").lower().endswith((".html", ".htm")) or text.lstrip()[:15].lower().startswith(
                    ("<!doctype html", "<html")):
                title, text, _links = html_to_text(text)
                d.title = d.title or title or body.get("name")
            d.title = d.title or body.get("name") or "document"
            from supagent.knowledge.docs import mask_secrets

            d.content, d.status = mask_secrets(text)[0], "ok"          # an upload's secrets masked too (0.10)
            d.content_hash = hashlib.sha256(d.content.encode()).hexdigest()[:40]
            d.fetched_at = dt.datetime.utcnow()
        db.session.add(d)
        db.session.commit()
        if kind == "url":
            from supagent.tasks import dispatch_doc

            dispatch_doc(d.id)
        else:
            _sync_chunks(f"doc:{d.id}#")                  # (0.10.9.2) this document's pieces only
        return _json({"doc": self._doc_json(d)})

    @expose("/api/docs/<int:doc_id>", methods=("POST",))
    @has_access_api
    def edit_doc(self, doc_id: int) -> Response:
        """Change a document: its category, its title, how often it is read, how many pages, its address, how it is
        read and its sign-in (an empty secret keeps the saved one; a site read with a sign-in is read again)."""
        from superset import db

        from supagent.knowledge.docs import DocError, check_url, configure, refuse_space
        from supagent.models import Doc

        d = db.session.get(Doc, doc_id)
        if d is None:
            abort(404)
        body = _body()
        before = d.url
        try:
            if "title" in body:
                d.title = str(body.get("title") or "").strip()[:255] or d.title
            if "category" in body:
                d.category = str(body.get("category") or "").strip()[:128] or None
            if "max_pages" in body:
                d.max_pages = max(1, min(_int(body.get("max_pages"), 1), MAX_DOC_PAGES))
            if "refresh_days" in body:
                d.refresh_days = max(1, _int(body.get("refresh_days"), 7))
            if "enabled" in body:
                d.enabled = bool(body.get("enabled"))
            if d.kind == "url":
                if str(body.get("url") or "").strip():
                    d.url = str(body["url"]).strip()
                    check_url(d.url)
                    refuse_space(d.url)
                if any(k in body for k in ("reader", "auth", "secret") + DOC_OPTIONS) or d.url != before:
                    configure(d, body, previous_url=before)
        except (DocError, ValueError) as ex:
            db.session.rollback()
            return _json({"error": str(ex)}, 400)
        db.session.commit()
        after = False
        if d.kind == "url" and (d.url != before or any(k in body for k in ("reader", "auth", "secret", "max_pages")
                                                         + DOC_OPTIONS)):
            after = _read_after_current(d)             # (0.11.9) being read now: read again right after that reading
            if not after:
                from supagent.tasks import dispatch_doc

                dispatch_doc(d.id)                         # read again with what changed
        else:
            _sync_chunks(f"doc:{d.id}#")                  # (0.10.9.2) this document's pieces only
        return _json({"doc": self._doc_json(d, self._doc_pieces()), **({"read_after_current": True} if after else {})})

    @expose("/api/docs/<int:doc_id>/pages", methods=("GET",))
    @has_access_api
    def doc_pages(self, doc_id: int) -> Response:
        """(0.10.7) Every page of a document, with what each holds, and its last reading: the pages not read and why,
        the limit (max_pages) reached with pages left unread."""
        from superset import db

        from supagent.knowledge.docs import excluded_pages, read_log
        from supagent.models import Doc

        d = db.session.get(Doc, doc_id)
        if d is None:
            abort(404)
        pages = [{"url": p.get("url"), "title": p.get("title"), "chars": p.get("chars"), "space": p.get("space"),
                  "page_id": p.get("id"), "version": p.get("version"), "path": p.get("path"),
                  "modified": p.get("modified"),            # (0.11.4) when its source says it was last changed
                  "links": len(p.get("links") or []), "images": len(p.get("images") or []),
                  "diagrams": len(p.get("diagram_edges") or [])}
                 for p in (d.pages or []) if isinstance(p, dict)]
        return _json({"id": d.id, "title": d.title, "url": d.url, "status": d.status, "error": d.error,
                      "fetched_at": d.fetched_at, "max_pages": d.max_pages, "pages": pages,
                      "last_reading": read_log(d.id) if d.kind == "url" else {},
                      "excluded": [{k: e.get(k) for k in ("key", "url", "title", "by", "at")}   # (0.11.8.3) not
                                   for e in excluded_pages(d)],          # the links a removal keeps (KBs each)
                      "can_remove": _can_delete()})

    @expose("/api/docs/<int:doc_id>/pages/remove", methods=("POST",))
    @has_access_api
    def doc_page_remove(self, doc_id: int) -> Response:
        """(0.10.9.1) A page removed from a document ({"page_id"} or {"path"} or {"url"}): never read again, its text,
        its search pieces and what the understanding read from it deleted now."""
        from superset import db

        from supagent.knowledge.docs import exclude_page
        from supagent.models import Doc

        if not _can_delete():
            return _json({"error": "your role may not remove what was read (Admin)"}, 403)
        d = db.session.get(Doc, doc_id)
        if d is None or d.kind != "url":
            abort(404)
        body = _body()
        if isinstance(body.get("pages"), list):        # (0.10.11.1) several at once: [{page_id|path|url}, ...]
            from supagent.knowledge.docs import exclude_pages

            refs = [r for r in body["pages"] if isinstance(r, dict)][:MAX_DOC_PAGES]
            try:
                _lock_wait()
                out = exclude_pages(d, g.user.username, refs)
                if not out["removed"]:
                    db.session.rollback()
                    return _json({"error": "none of these pages is in this document", **out}, 400)
                db.session.commit()
            except sa.exc.OperationalError as ex:
                db.session.rollback()
                if not _lock_timed_out(ex):
                    raise
                return _json({"error": BUSY.format("removed")}, 409)
            _sync_chunks(f"doc:{d.id}#")
            return _json(out)
        try:
            _lock_wait()
            out = exclude_page(d, g.user.username, url=str(body.get("url") or ""),
                               page_id=str(body.get("page_id") or ""), path=str(body.get("path") or ""))
            db.session.commit()
        except ValueError as ex:
            db.session.rollback()
            return _json({"error": str(ex)}, 400)
        except sa.exc.OperationalError as ex:
            db.session.rollback()
            if not _lock_timed_out(ex):
                raise
            return _json({"error": BUSY.format("removed")}, 409)
        _sync_chunks(f"doc:{d.id}#")                     # (0.10.9.2) this document's pieces only, never every one
        return _json(out)

    @expose("/api/docs/<int:doc_id>/pages/restore", methods=("POST",))
    @has_access_api
    def doc_page_restore(self, doc_id: int) -> Response:
        """(0.10.9.1) A removed page given back ({"key"}): read again at the document's next reading."""
        from superset import db

        from supagent.knowledge.docs import include_page
        from supagent.models import Doc

        d = db.session.get(Doc, doc_id)
        if d is None or d.kind != "url":
            abort(404)
        key = str(_body().get("key") or "")
        if not include_page(d, key):
            return _json({"error": "no such removed page"}, 400)
        db.session.commit()
        return _json({"restored": key})

    @expose("/api/docs/<int:doc_id>/refresh", methods=("POST",))
    @has_access_api
    def refresh_doc(self, doc_id: int) -> Response:
        from superset import db

        from supagent.knowledge.docs import reading_now
        from supagent.models import Doc
        from supagent.tasks import dispatch_doc

        d = db.session.get(Doc, doc_id)
        if d is None or d.kind != "url":
            abort(404)
        if reading_now(d):                             # (0.11.9) a second reading at once: said; nothing changed, so
            return _json({"error": READING_NOW, "busy": True}, 409)   # no reading asked after that one
        dispatch_doc(d.id)
        return _json({"refreshing": doc_id})

    @expose("/api/docs/<int:doc_id>", methods=("DELETE",))
    @has_access_api
    def delete_doc(self, doc_id: int) -> Response:
        return _remove_doc(doc_id)

    # ---- (0.10.10) the dashboards and visualizations of Grafana and OpenSearch Dashboards the agent reads
    @expose("/api/dashlist", methods=("GET",))
    @has_access_api
    def dashlist_sources(self) -> Response:
        """Each source: set up or not, its counts (read / all), when it was listed, its job, its default."""
        from supagent import dashlist

        return _json({"sources": [dashlist.summary(s) for s in dashlist.sources()], "can_change": _is_admin()})

    @expose("/api/dashlist/<source>", methods=("GET",))
    @has_access_api
    def dashlist_rows(self, source: str) -> Response:
        """A page of a source's list: ?kind=dashboard|kids &q= &state=read|unread &sort=updated|title|folder
        &offset= &limit=."""
        from supagent import dashlist

        a = request.args
        try:
            return _json(dashlist.rows(source, q=a.get("q", ""), kind=a.get("kind", "dashboard"),
                                       state=a.get("state", ""), sort=a.get("sort", "updated"),
                                       offset=int(a.get("offset") or 0), limit=int(a.get("limit") or 200)))
        except (dashlist.ListError, ValueError) as ex:
            return _json({"error": str(ex)}, 400)

    @expose("/api/dashlist/<source>/children", methods=("GET",))
    @has_access_api
    def dashlist_children(self, source: str) -> Response:
        """A dashboard's panels (Grafana) or visualizations (OpenSearch Dashboards): ?ref=<its UID or id>."""
        from supagent import dashlist

        try:
            return _json({"rows": dashlist.children(source, str(request.args.get("ref") or ""))})
        except dashlist.ListError as ex:
            return _json({"error": str(ex)}, 400)

    def _dashlist_change(self, source: str, how: str) -> Response:
        from supagent import dashlist

        if not _is_admin():
            return _json({"error": "only an admin decides what the agent reads"}, 403)
        body = _body()
        active = body.get("active")
        if how != "list" and not isinstance(active, bool):
            return _json({"error": "active: true or false"}, 400)
        by = g.user.username
        try:
            if how == "list":
                if not dashlist.configured(source):
                    return _json({"error": f"{dashlist.NAMES.get(source, source)} is not set up (Settings)"}, 400)
                if dashlist.job(source).get("running"):
                    return _json({"listing": "already", "job": dashlist.job(source)})
                from supagent.tasks import dispatch_dash

                return _json({"listing": dispatch_dash(source, "list")})
            if how == "set":
                ids = body.get("ids")
                if not isinstance(ids, list) or not ids or not all(isinstance(i, int) for i in ids):
                    return _json({"error": "ids: a list of the items' ids"}, 400)
                done = dashlist.set_active(source, ids, active, by)
            elif how == "matching":
                done = dashlist.set_matching(source, active, by, q=str(body.get("q") or ""),
                                             kind=str(body.get("kind") or "dashboard"),
                                             state=str(body.get("state") or ""))
            elif how == "all":
                done = dashlist.set_all(source, active, by)
            else:
                done = dashlist.set_default(source, active, by)
        except dashlist.ListError as ex:
            from superset import db

            db.session.rollback()
            return _json({"error": str(ex)}, 400)
        if how != "default":
            done.update(dashlist.pages_follow(source, done))
        return _json(done)

    @expose("/api/dashlist/<source>/set", methods=("POST",))
    @has_access_api
    def dashlist_set(self, source: str) -> Response:
        """{"ids": [...], "active": true|false}: these items read or not (an OpenSearch Dashboards dashboard: with
        its visualizations); their pages follow at once."""
        return self._dashlist_change(source, "set")

    @expose("/api/dashlist/<source>/matching", methods=("POST",))
    @has_access_api
    def dashlist_matching(self, source: str) -> Response:
        """{"q", "kind", "state", "active"}: every item these filters show (all its pages) read or not."""
        return self._dashlist_change(source, "matching")

    @expose("/api/dashlist/<source>/all", methods=("POST",))
    @has_access_api
    def dashlist_all(self, source: str) -> Response:
        """{"active": true|false}: everything of the source read or not, and its new items from now on."""
        return self._dashlist_change(source, "all")

    @expose("/api/dashlist/<source>/default", methods=("POST",))
    @has_access_api
    def dashlist_default(self, source: str) -> Response:
        """{"active": true|false}: whether a new dashboard (or visualization) is read when it is first listed."""
        return self._dashlist_change(source, "default")

    @expose("/api/dashlist/<source>/list", methods=("POST",))
    @has_access_api
    def dashlist_list_now(self, source: str) -> Response:
        """The list read now from the source, in the background (no LLM, no page)."""
        return self._dashlist_change(source, "list")
    template_folder = os.path.join(HERE, "templates")

    @expose("/")
    @has_access
    def index(self) -> Any:
        return self.render_template("supagent/admin.html", nav=_nav("admin"))

    @expose("/usage")
    @has_access
    def usage(self) -> Any:
        """The LLM usage page (admins): tokens, calls, context sizes, per person, per task, over time."""
        return self.render_template("supagent/usage.html", nav=_nav("usage"))

    @expose("/api/usage", methods=("GET",))
    @has_access_api
    def usage_data(self) -> Response:
        """?start=&end= (ISO, UTC; default the last 24 hours) &grain=hour|day &tz= (the browser's offset in
        minutes, for the buckets)."""
        from supagent.knowledge.usage import report

        def when(name: str, default: dt.datetime) -> dt.datetime:
            text = str(request.args.get(name) or "").strip().replace("Z", "")
            try:
                return dt.datetime.fromisoformat(text) if text else default
            except ValueError:
                return default

        end = when("end", dt.datetime.utcnow())
        start = when("start", end - dt.timedelta(days=1))
        if start >= end:
            start = end - dt.timedelta(days=1)
        grain = request.args.get("grain") or ("day" if end - start > dt.timedelta(days=3) else "hour")
        tz = request.args.get("tz", type=int) or 0
        return _json(report(start, end, grain, tz_offset_minutes=max(-900, min(900, tz)),
                            tz_name=request.args.get("tzname") or None))

    @expose("/api/hosts", methods=("GET",))
    @has_access_api
    def hosts_data(self) -> Response:
        """(0.10.11.1) The servers Superset runs on: per host its components and its CPU, load, memory, swap, disks,
        the Superset processes, and a day of history (supagent.hoststats)."""
        from supagent.hoststats import GONE_S, hosts

        return _json({"hosts": hosts(), "gone_after_s": GONE_S})

    @expose("/api/settings", methods=("GET",))
    @has_access_api
    def get_settings(self) -> Response:
        from supagent import settings

        with settings.memo():                          # (0.10.9.1) the stored settings read once
            return _json({"settings": settings.describe(), "boards": _boards_state()})

    @expose("/api/boards", methods=("POST",))
    @has_access_api
    def refresh_boards(self) -> Response:
        """(0.13.0) Read the lists of dashboards again now: what each system answers, in words."""
        from supagent.light import cards

        cards.sync(seconds=45)
        return _json({"boards": _boards_state()})

    @expose("/api/check", methods=("POST",))
    @has_access_api
    def check_everything(self) -> Response:
        """(0.14.0) Is it ready? Every source really asked, one panel of each system computed (light.ready)."""
        if not _is_admin():
            return _json({"error": "only an admin checks the sources"}, 403)
        from supagent.light import ready

        lines = ready.check(g.user.username)
        return _json({"summary": ready.summary(lines), "ready": all(x.state != ready.BAD for x in lines), "lines": [x.to_json() for x in lines]})

    @expose("/api/settings", methods=("POST",))
    @has_access_api
    def put_settings(self) -> Response:
        from supagent import settings

        body = _body().get("settings") or {}
        if not isinstance(body, dict):                  # (0.11.0) {"settings": {key: value}} only
            return _json({"error": "settings: an object of setting: value"}, 400)
        errors, saved = {}, []
        for key, value in body.items():
            spec = settings.BY_KEY.get(key)
            if spec is None:
                errors[key] = "unknown setting"
                continue
            if spec.secret and value in (None, "") and not _body().get("clear_secrets"):
                continue                               # an empty password box keeps the secret
            try:
                settings.set_value(key, None if value == "" and spec.kind not in ("str",) else value,
                                   by=g.user.username)
                saved.append(key)
            except (ValueError, TypeError) as ex:
                errors[key] = str(ex)
        with settings.memo():
            return _json({"saved": saved, "errors": errors, "settings": settings.describe()}, 400 if errors and not saved else 200)

    @expose("/api/test-llm", methods=("POST",))
    @has_access_api
    def test_llm(self) -> Response:
        from supagent.llm import LLM

        try:
            from supagent.llm import llm_task

            with llm_task("test", user_id=g.user.id):
                return _json({"ok": True, **LLM().check()})
        except Exception as ex:  # pylint: disable=broad-except
            return _json({"ok": False, "error": f"{type(ex).__name__}: {str(ex)[:800]}"})

    @expose("/api/test-source/<source>", methods=("POST",))
    @has_access_api
    def test_source(self, source: str) -> Response:
        """(0.10.11) The Settings page's test of Grafana (its MCP server) or OpenSearch Dashboards, with the settings
        saved: whether it answers, and what is wrong when not."""
        if not _is_admin():
            return _json({"error": "only an admin tests the sources"}, 403)
        if source == "grafana":
            from supagent import grafana as module
        elif source == "osd":
            from supagent import osd as module  # type: ignore[no-redef]
        else:
            return _json({"error": "grafana or osd"}, 404)
        if not module.configured():
            key = "grafana.mcp_url" if source == "grafana" else "osd.url"
            return _json({"ok": False, "said": f"not set up: save {key} first"})
        try:
            return _json(module.check())
        except Exception as ex:  # pylint: disable=broad-except
            return _json({"ok": False, "said": f"{type(ex).__name__}: {str(ex)[:500]}"})

    @expose("/api/learn", methods=("POST",))
    @has_access_api
    def learn(self) -> Response:
        from supagent.knowledge.learner import running_run
        from supagent.tasks import dispatch_learning

        busy = running_run()
        if busy is not None:
            what = "is stopping: try again in a moment" if busy.status == "stopping" else "is still running"
            return _json({"error": f"learning run {busy.id} {what}", "running": busy.id}, 409)
        databases = _body().get("databases") or None
        return _json({"started": dispatch_learning("manual", databases)})


    @expose("/api/backups", methods=("GET", "POST"))
    @has_access_api
    def backups(self) -> Response:
        """The backups of the knowledge on this server (the latest first, with what each part holds); POST: make
        one now (a run listed with the others)."""
        from supagent.knowledge import backup
        from supagent.knowledge.learner import running_run

        if request.method == "POST":
            busy = running_run()
            if busy is not None:
                return _json({"error": f"run {busy.id} ({busy.kind}) is still {busy.status}: the backup is made after it",
                              "running": busy.id}, 409)
            from supagent.tasks import dispatch_backup

            return _json({"started": dispatch_backup(g.user.username)})
        try:
            files = backup.listing()
        except OSError as ex:
            return _json({"backups": [], "directory": backup.directory(), "error": str(ex)[:300], "parts": list(backup.PARTS)})
        return _json({"backups": files, "directory": backup.directory(), "parts": list(backup.PARTS)})

    @expose("/api/backups/upload", methods=("POST",))
    @has_access_api
    def backup_upload(self) -> Response:
        """(0.11.0) A backup file brought from elsewhere (multipart, field "file"): kept in the directory as
        supagent-knowledge-<now>-uploaded.zip when it is a backup this version can restore; then restored like the
        others (Restore)."""
        from supagent.knowledge import backup

        f = request.files.get("file")
        if f is None or not f.filename:
            return _json({"error": "no file sent (field \"file\")"}, 400)
        try:
            saved = backup.save_upload(f.stream, f.filename)
        except ValueError as ex:
            return _json({"error": str(ex)[:300]}, 400)
        except OSError as ex:
            return _json({"error": f"the file could not be written in {backup.directory()}: {str(ex)[:200]}"}, 500)
        return _json({"saved": saved})

    @expose("/api/backups/<name>", methods=("GET",))
    @has_access_api
    def backup_file(self, name: str) -> Any:
        """A backup, as a file to keep elsewhere."""
        from flask import send_file

        from supagent.knowledge import backup

        try:
            path = backup.path_of(name)
        except ValueError as ex:
            return _json({"error": str(ex)}, 404)
        return send_file(path, mimetype="application/zip", as_attachment=True, download_name=name)

    @expose("/api/backups/<name>/restore", methods=("POST",))
    @has_access_api
    def backup_restore(self, name: str) -> Response:
        """{"parts": ["categories", "catalog"]} put back as they were in that backup (none given: all of it). The
        present state is saved first in a backup of its own. A run listed with the others."""
        from supagent.knowledge import backup
        from supagent.knowledge.learner import running_run

        try:
            path = backup.path_of(name)
            have = list((backup.manifest_of(path).get("parts") or {}))
        except (ValueError, OSError, KeyError) as ex:
            return _json({"error": str(ex)[:300]}, 404)
        parts = [str(p) for p in (_body().get("parts") or [])]
        unknown = [p for p in parts if p not in have]
        if unknown:
            return _json({"error": f"not in this backup: {', '.join(unknown)} (it has: {', '.join(have)})"}, 400)
        busy = running_run()
        if busy is not None:
            return _json({"error": f"run {busy.id} ({busy.kind}) is still {busy.status}: restore after it", "running": busy.id}, 409)
        from supagent.tasks import dispatch_restore

        return _json({"started": dispatch_restore(name, parts or None, g.user.username), "parts": parts or have})

    @expose("/api/learn/stop", methods=("POST",))
    @has_access_api
    def stop_learning(self) -> Response:
        """Stop the running learning run, at once: it keeps what it learned, and a new run can
        start right away (the request or LLM call in progress ends in the background)."""
        from superset import db

        from supagent.knowledge.learner import KINDS
        from supagent.knowledge.stopping import request_stop
        from supagent.models import Run

        going = (db.session.query(Run).filter(Run.kind.in_(KINDS), Run.status.in_(("running", "stopping")))
                 .order_by(Run.id.desc()).first())
        if going is not None and going.kind in ("backup", "restore"):     # (0.11.0) they never look for a stop:
            return _json({"error": f"a {going.kind} cannot be stopped: it ends by itself (a few minutes); "
                                   "a restore can be undone with the backup it made first"}, 409)   # said so
        run_id = request_stop()
        if run_id is None:
            return _json({"error": "no learning run is running"}, 409)
        return _json({"stopped": run_id})

    @expose("/api/runs", methods=("GET",))
    @has_access_api
    def runs(self) -> Response:
        from sqlalchemy import func
        from superset import db

        from supagent.models import Change, Run

        from supagent.models import KObject

        page, size = _page_args(6)
        total = db.session.query(Run).count()
        rows = db.session.query(Run).order_by(Run.id.desc()).offset(page * size).limit(size).all()
        counts = dict(db.session.query(Change.run_id, func.count(Change.id))
                      .filter(Change.run_id.in_([r.id for r in rows] or [-1])).group_by(Change.run_id).all())
        progress = {}
        for r in rows:                                   # a run in progress: what it found so far
            if r.status in ("running", "stopping") and r.started_at is not None:
                progress[r.id] = {"new_objects": db.session.query(KObject)
                                  .filter(KObject.first_seen >= r.started_at).count()}
        return _json({"runs": [{"id": r.id, "kind": r.kind, "reason": r.reason, "status": r.status,
                                "started_at": r.started_at, "finished_at": r.finished_at, "stats": r.stats or {},
                                "error": r.error, "changes": counts.get(r.id, 0), "progress": progress.get(r.id)}
                               for r in rows], "total": total, "page": page, "size": size,
                      "running": db.session.query(Run.id).filter(Run.status.in_(("running", "stopping")))
                      .order_by(Run.id.desc()).limit(1).scalar()})

    # ---- the catalog, as separate entries
    @staticmethod
    def _entry_json(e: Any, content: bool = True) -> dict:
        from supagent.knowledge.catalog import AGENT

        out = {"id": e.id, "title": e.title, "classification": e.classification, "category": e.category,
               "fmt": e.fmt, "enabled": bool(e.enabled), "version": e.version, "updated_at": e.updated_at,
               "updated_by": e.updated_by, "created_by": e.created_by, "size": len(e.content or ""),
               "origin": e.origin, "evidence": e.evidence or None, "agent": e.updated_by == AGENT}
        if content:
            out["content"] = e.content or ""
        return out

    @expose("/api/entries", methods=("GET",))
    @has_access_api
    def entries(self) -> Response:
        from superset import db

        from supagent.knowledge.catalog import CLASSIFICATIONS, conflicts
        from supagent.models import Entry

        q = db.session.query(Entry).filter(Entry.deleted_at.is_(None))
        rows = q.order_by(Entry.classification, Entry.category, Entry.title).all()
        categories = sorted({e.category for e in rows if e.category})
        return _json({"entries": [self._entry_json(e) for e in rows], "classifications": CLASSIFICATIONS,
                      "categories": categories, **conflicts()})

    @expose("/api/entries", methods=("POST",))
    @has_access_api
    def create_entry(self) -> Response:
        return self._save_entry(None)

    @expose("/api/entries/<int:eid>", methods=("PUT",))
    @has_access_api
    def update_entry(self, eid: int) -> Response:
        return self._save_entry(eid)

    def _save_entry(self, eid: int | None) -> Response:
        from supagent.knowledge.catalog import CatalogError, save_entry
        from supagent.knowledge.curated import catalog_texts

        body = _body()
        before = catalog_texts()
        try:
            e = save_entry(body, by=g.user.username, entry_id=eid, expected_version=body.get("version"))
        except CatalogError as ex:
            return _json({"error": str(ex)}, 409 if "changed meanwhile" in str(ex) else 400)
        return _json({"entry": self._entry_json(e), "applied": _catalog_changed(before)})

    @expose("/api/entries/<int:eid>", methods=("DELETE",))
    @has_access_api
    def delete_entry(self, eid: int) -> Response:
        from supagent.knowledge.catalog import CatalogError, delete_entry
        from supagent.knowledge.curated import catalog_texts

        before = catalog_texts()
        try:
            delete_entry(eid, by=g.user.username, expected_version=request.args.get("version", type=int))
        except CatalogError as ex:
            return _json({"error": str(ex)}, 409 if "changed meanwhile" in str(ex) else 404)
        _catalog_changed(before)
        return _json({"deleted": eid})

    @expose("/api/entries/<int:eid>/history", methods=("GET",))
    @has_access_api
    def entry_history(self, eid: int) -> Response:
        from superset import db

        from supagent.models import EntryVersion

        rows = (db.session.query(EntryVersion).filter_by(entry_id=eid).order_by(EntryVersion.version.desc())
                .limit(100).all())
        return _json({"versions": [{"version": v.version, "title": v.title, "classification": v.classification,
                                    "category": v.category, "enabled": v.enabled, "deleted": v.deleted,
                                    "changed_at": v.changed_at, "changed_by": v.changed_by,
                                    "content": v.content or ""} for v in rows]})

    @expose("/api/entries/<int:eid>/restore", methods=("POST",))
    @has_access_api
    def restore_entry(self, eid: int) -> Response:
        from supagent.knowledge.catalog import CatalogError, restore_entry
        from supagent.knowledge.curated import catalog_texts

        before = catalog_texts()
        try:
            e = restore_entry(eid, _int(_body().get("version"), 0), by=g.user.username)
        except CatalogError as ex:
            return _json({"error": str(ex)}, 404)
        return _json({"entry": self._entry_json(e), "applied": _catalog_changed(before)})

    @expose("/api/catalog/export", methods=("GET",))
    @has_access_api
    def export_catalog(self) -> Response:
        from supagent.knowledge.catalog import export_catalog

        return Response(export_catalog(), mimetype="application/x-yaml",
                        headers={"Content-Disposition": 'attachment; filename="catalog.yaml"'})

    @expose("/api/catalog", methods=("POST",))
    @has_access_api
    def put_catalog(self) -> Response:
        """A whole catalog (YAML): split into entries (merge by title, or replace)."""
        from supagent.knowledge.catalog import CatalogError, import_catalog
        from supagent.knowledge.curated import catalog_texts

        body = _body()
        if body.get("mode") == "replace" and not _can_delete():   # (0.11.0) it deletes the entries the file lacks
            return _json({"error": "your role may not delete catalog entries: import without replacing"}, 403)
        before = catalog_texts()
        try:
            counts = import_catalog(str(body.get("content") or ""), by=g.user.username,
                                    mode="replace" if body.get("mode") == "replace" else "merge")
        except CatalogError as ex:
            return _json({"error": str(ex)}, 400)
        return _json({"imported": counts, "applied": _catalog_changed(before)})


    @expose("/api/apply", methods=("GET",))
    @has_access_api
    def apply_status(self) -> Response:
        from supagent.knowledge.apply import status

        return _json(status())
