"""Pages and JSON API inside Superset (Flask-AppBuilder views, Superset's login, CSRF and
permissions):

  /supagent/                 chat, the tab "Chat" (permission "can read / can write on AIAgent")
  /supagent/dictionary/      the learned data dictionary ("can read / can write on AIAgentDictionary")
  /supagent/admin/           settings, LLM test, learning runs, catalog (admins only)

`superset supagent init` creates the role "AI Agent" with the chat and the dictionary; admins
have everything. The API answers only with the caller's own conversations, and the dictionary
only shows the databases the caller may query.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import contextlib
import json
import logging
import os
import re
from typing import Any, Iterator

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
            "objects": set(kw.get("ids") or []) if kind == "objects" else set(),
            "llm_context": kind == "llm_context"}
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

# what a running run is called in a 409 (another run cannot start beside it)
RUN_NAMES = {"context": "context build", "classify": "classification", "triage": "sort of To review"}  # (0.12.0)


def _ref_titles(refs: Any) -> dict[str, str]:
    """What knowledge refs are, in words (entry:3 -> the entry's title), one query per kind of ref."""
    from superset import db

    from supagent.models import ContextPage, Doc, Entry, Facet, KObject, Memory, Recipe

    models = {"entry": Entry, "memory": Memory, "doc": Doc, "context": ContextPage, "recipe": Recipe,
              "object": KObject, "facet": Facet}
    out: dict[str, str] = {}
    wanted: dict[str, dict[int, list[str]]] = {}
    for ref in set(refs or ()):
        kind, _, rest = (ref or "").partition(":")
        if kind == "data":
            out[ref] = rest.split(":", 1)[1] if ":" in rest else rest
        elif kind == "family":
            out[ref] = (rest.split(":", 1)[1] if ":" in rest else rest) + "_* metrics"
        else:
            ident = rest.split("#", 1)[0]
            out[ref] = ref
            if kind in models and ident.isdigit():
                wanted.setdefault(kind, {}).setdefault(int(ident), []).append(ref)
    for kind, ids in wanted.items():
        model = models[kind]
        try:
            for o in db.session.query(model).filter(model.id.in_(list(ids))):
                title = str(getattr(o, "title", None) or getattr(o, "name", None) or getattr(o, "question", None)
                            or getattr(o, "text", "") or "")[:160]
                if kind == "object" and getattr(o, "parent", None):
                    title = f"{o.parent} › {title}"
                if kind == "facet":                    # a part of the system: its name and its category
                    title = f"{o.value} ({o.facet})"
                for ref in ids.get(o.id, []):
                    out[ref] = title or ref
        except Exception:  # pylint: disable=broad-except
            db.session.rollback()
    return out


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
    """The knowledge written (catalog, documents, categories and values, the map, memory, notes of others, learned
    answers, the dictionary): an admin, or can edit on AIAgentAdmin (role AI Editor, 0.9.6)."""
    from superset.extensions import security_manager

    try:
        return _is_admin() or bool(security_manager.can_access("can_edit", ADMIN_VIEW))
    except Exception:  # pylint: disable=broad-except
        return False


def _can_share() -> bool:
    """A note or a memory for everyone or for a group (0.9.6): can share on AIAgent (the earlier role AI Agent, AI Editor,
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

    from supagent.light import NAMES, SYSTEMS, cards, configured, enabled, switched_on
    from supagent.models import BoardCard

    try:
        st = cards.state()
        busy = cards._claims(st)
        panel = (BoardCard.panel != "").label("is_panel")
        kept = {(s, bool(p)): n for s, p, n in db.session.query(BoardCard.system, panel, sa.func.count()).group_by(BoardCard.system, panel)}
        titles = [t for (t,) in db.session.query(BoardCard.board_title).filter(BoardCard.panel == "").distinct().order_by(
            BoardCard.board_title).limit(3000) if t]
        return {"light": enabled(), "titles": titles, "systems": [
            {"system": s, "name": NAMES[s], "on": switched_on(s), "configured": configured(s),
             "dashboards": kept.get((s, False), 0), "panels": kept.get((s, True), 0), "reading": s in busy,
             **{k: (st.get(s) or {}).get(k) for k in ("at", "error", "listed", "failed", "why", "left", "over", "broken")}} for s in SYSTEMS]}
    except Exception as ex:  # pylint: disable=broad-except   (the settings are shown all the same)
        db.session.rollback()
        return {"light": False, "titles": [], "systems": [], "error": str(ex)[:300]}


def _light_questions() -> list[str]:
    """(0.13.0) The questions the empty chat offers: about the dashboards this user may see."""
    try:
        from supagent.light.agent import LightAgent

        agent = LightAgent(g.user.username)
        boards = agent._status_boards() or agent._boards(most=2)
        names = [b.board_title for b in boards[:2]]
        return ["How is production?"] + [f"Analyse {n}" for n in names] + (
            [f"What was unusual on {names[0]} yesterday?"] if names else []) + \
            ["Which dashboards do you know?", "Send me the production report every day at 8:00"]
    except Exception:  # pylint: disable=broad-except   (never an empty page for a suggestion)
        return ["Which dashboards do you know?"]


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

    from supagent import __version__, light
    from supagent.theme import superset_theme

    return {"active": active, "light": light.enabled(), "user": g.user.username if getattr(g, "user", None) else "", "version": __version__,
            "can_chat": security_manager.can_access("can_read", ChatView.class_permission_name),
            "can_dictionary": security_manager.can_access("can_read", KnowledgeView.class_permission_name),
            "is_admin": _is_admin(), "can_edit": _can_edit(), "can_delete": _can_delete(), "can_share": _can_share(),
            "theme": superset_theme()}


STALE_MINUTES = 35          # no progress for this long: the worker died (the Celery task's limit is 30)


def expire_stale(messages: list) -> bool:
    """Answers stuck in pending / running (worker restarted, task lost) become errors, and a
    stop that nobody honours becomes cancelled; True when one changed."""
    now = dt.datetime.utcnow()
    changed = False
    for m in messages:
        last = m.updated_at or m.created_at or now
        if m.status in ("pending", "running") and now - last > dt.timedelta(minutes=STALE_MINUTES):
            m.status, m.finished_at = "error", now
            m.content = (m.content or "") + ("\n\n" if m.content else "") + \
                f"(no progress for {STALE_MINUTES} minutes: the answer was lost, e.g. a worker restarted. Ask again.)"
            changed = True
        elif m.status == "cancelling" and now - last > dt.timedelta(minutes=2):
            m.status, m.finished_at, m.content = "cancelled", now, m.content or "(stopped)"
            changed = True
    return changed


SEARCH_ALL = 500        # the Data dictionary's search lists at most this many pieces (page by page)
BRIEF_VALUES = 5000          # values in a "part of" list at most (names only)


def _body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@contextlib.contextmanager
def _as_this_person() -> Iterator[None]:
    """(0.11.0) The tools called inside act as the person of this request (security.current_actor reads the flag the
    agent's own context sets), not as the service user; in the request's own context and session."""
    before = getattr(g, "supagent_acting", False)
    g.supagent_acting = True
    try:
        yield
    finally:
        g.supagent_acting = before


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


def _budget_report() -> dict | None:
    """(0.10.9.1) What the agent gives the LLM in each context profile, for the Settings page (supagent.budget)."""
    try:
        from supagent.budget import report

        return report()
    except Exception:  # pylint: disable=broad-except
        log.exception("supagent: context sizes not described")
        return None


class ChatView(BaseView):
    route_base = "/supagent"
    default_view = "index"
    class_permission_name = "AIAgent"
    method_permission_name = {"index": "read", "conversations": "read", "conversation": "read",
                              "delete_conversation": "write", "ask": "write", "message": "read",
                              "feedback": "write", "file": "read", "cancel": "write", "result_xlsx": "read",
                              "memory": "read", "add_memory": "write", "delete_memory": "write", "edit_memory": "write",
                              "search_chats": "read", "notes": "read", "add_note": "write", "change_note": "write",
                              "delete_note": "write", "promote_note": "write", "sharing": "share",
                              # (0.13.0) the daily reports: each user's own
                              "reports": "read", "prepare_boards": "read", "production_now": "read", "map_page": "read", "map_read": "read", "map_checks": "read", "map_edits": "read", "map_edit": "write", "map_restore": "write", "map_find": "read", "map_names": "read", "map_doc": "read", "map_doc_file": "read", "routing_page": "read", "teach_page": "read", "teach_list": "read", "teach_read": "read", "teach_keep": "write", "teach_remove": "write", "routing_suggest": "write", "add_report": "write", "change_report": "write", "delete_report": "write",
                              "run_report": "write"}
    template_folder = os.path.join(HERE, "templates")

    @expose("/")
    @has_access
    def index(self) -> Any:
        from supagent import light

        if light.enabled():
            from supagent.light.agent import prepare

            prepare(g.user.username)
        return self.render_template("supagent/chat.html", nav=_nav("chat"), light=light.enabled(),
                                    light_ask=_light_questions() if light.enabled() else [])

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
        from supagent import light

        if light.enabled():
            from supagent.light.agent import prepare

            prepare(g.user.username)
        return _json({"ok": True})

    @expose("/api/now", methods=("GET",))
    @has_access_api
    def production_now(self) -> Response:
        """(0.14.0) Production at a glance, for the empty chat: from what is ready, nothing is read and the LLM is not asked."""
        from supagent import light

        if not light.enabled():
            return _json({"level": "off"})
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
                "created_at": m.created_at, "finished_at": m.finished_at, "topic": m.topic}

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

        from supagent.models import Message
        from supagent.tools import _write_xlsx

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
            _write_xlsx(path, res.get("columns") or [], [tuple(r) for r in res.get("rows") or []],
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

    @staticmethod
    def _memory_json(m: Any, me: int) -> dict:
        return {"id": m.id, "scope": m.scope, "kind": m.kind, "text": m.text, "category": m.category,
                "status": m.status, "source": m.source, "mine": m.user_id == me, "created_at": m.created_at}

    @expose("/api/memory", methods=("GET",))
    @has_access_api
    def memory(self) -> Response:
        from superset import db

        from supagent.models import Memory

        from supagent.security import user_groups

        me = g.user.id
        groups = [x.id for x in user_groups()] or [-1]
        shared = sa.or_(Memory.scope == "team", sa.and_(Memory.scope == "group", Memory.group_id.in_(groups)))
        mine = (db.session.query(Memory).filter(Memory.scope == "user", Memory.user_id == me,
                                                Memory.status != "disabled").order_by(Memory.id.desc()).all())
        team = (db.session.query(Memory).filter(shared, Memory.status == "active")      # (0.11.0) and the groups'
                .order_by(Memory.id.desc()).limit(200).all())
        proposed = (db.session.query(Memory).filter(shared, Memory.status == "proposed",
                                                    Memory.user_id == me).all())
        return _json({"mine": [self._memory_json(m, me) for m in mine],
                      "team": [self._memory_json(m, me) for m in team],
                      "proposed": [self._memory_json(m, me) for m in proposed], "is_admin": _can_edit(),
                      "can_delete": _can_delete()})

    @expose("/api/memory", methods=("POST",))
    @has_access_api
    def add_memory(self) -> Response:
        from supagent.knowledge.memory import add

        body = _body()
        scope = str(body.get("scope") or "user")
        if scope in ("team", "everyone", "group") and not _can_share():
            return _json({"error": "your role (AI Viewer) keeps memories for yourself only"}, 403)
        group = None
        if scope == "group":
            from supagent.knowledge import notes as N

            try:
                group = N.group_of(body.get("group_id") or body.get("group"), g.user, admin=_is_admin())
            except N.NoteError as ex:
                return _json({"error": str(ex)}, 400)
        m = add(g.user.id, str(body.get("text") or ""), scope=scope,
                kind=str(body.get("kind") or "preference"), category=body.get("category"), source="manual",
                approved_by=g.user.username if _can_edit() and scope in ("team", "group") else None,
                group_id=group.id if group is not None else None)
        if m is None:
            return _json({"error": "empty, or already remembered"}, 400)
        _sync_chunks("memory:")
        return _json({"memory": self._memory_json(m, g.user.id)})

    @expose("/api/memory/<int:mem_id>", methods=("PUT",))
    @has_access_api
    def edit_memory(self, mem_id: int) -> Response:
        """(0.10.9.1) A memory edited: its text (kept as written), its kind (rule, preference, fact), its category.
        One's own memory by its author; a team's or a group's by an editor or an admin (still approved), or by its
        author while it waits for approval."""
        from superset import db

        from supagent.knowledge.memory import SAVED_CHARS
        from supagent.models import Memory

        m = db.session.get(Memory, mem_id)
        mine = m is not None and m.user_id == g.user.id
        if m is None or not (m.scope == "user" and mine or m.scope != "user" and (_can_edit() or
                                                                                 mine and m.status == "proposed")):
            abort(404)
        body = _body()
        text = str(body.get("text") if body.get("text") is not None else m.text or "").strip()
        if not text:
            return _json({"error": "a memory needs a text"}, 400)
        m.text = text[:SAVED_CHARS]
        if body.get("kind") in ("preference", "rule", "fact"):
            m.kind = body["kind"]
        if "category" in body:
            m.category = str(body.get("category") or "").strip() or None
        if m.scope != "user" and _can_edit():
            m.approved_by = g.user.username
        db.session.commit()
        _sync_chunks("memory:")
        return _json({"memory": self._memory_json(m, g.user.id)})

    @expose("/api/memory/<int:mem_id>", methods=("DELETE",))
    @has_access_api
    def delete_memory(self, mem_id: int) -> Response:
        from superset import db

        from supagent.models import Memory

        m = db.session.get(Memory, mem_id)
        if m is None or (not _can_delete() and not (m.user_id == g.user.id and (m.scope == "user" or
                                                                              m.status == "proposed"))):
            abort(404)
        db.session.delete(m)                     # removed (Disable keeps a team one without using it)
        db.session.commit()
        _sync_chunks("memory:")
        return _json({"deleted": mem_id})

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
                      "enabled": bool(setting("reports.enabled", True)) and bool(setting("light.enabled", True)),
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
        """Helpful (+1) makes a learned answer of it (in the background: the LLM writes its generic
        question), for an admin to confirm or reject; Not helpful (-1) or 0 takes it back. With Not
        helpful, `reason` (what was wrong) is kept for the admins (superset supagent gaps) and what it
        says about the data is proposed to the memory (a team point waits for an admin)."""
        from superset import db

        from supagent.models import Example, Message

        m = db.session.get(Message, mid)
        if m is None or m.role != "assistant":
            abort(404)
        self._conversation(m.conversation_id)
        body = _body()
        value = _int(body.get("value"), 0)
        reason = " ".join(str(body.get("reason") or "").split())[:1000]
        if reason and value == -1 and m.feedback == -1:          # the reason of a Not helpful given before
            m.feedback_reason = reason
            db.session.commit()
            from supagent import light
            from supagent.tasks import dispatch_memory

            if not light.enabled():
                dispatch_memory(m.id)                # what it says about the data: to the memory
            return _json({"feedback": m.feedback, "feedback_reason": m.feedback_reason, "example_kept": False,
                          "recipes": 0})
        m.feedback = value if value in (-1, 1) else None
        m.feedback_reason = (reason or None) if value == -1 else None
        if value == -1:
            from supagent.light import known

            known.forget(m.steps or [])              # (0.18.0) the same question will be chosen again
        db.session.query(Example).filter_by(message_id=m.id).delete(synchronize_session=False)
        kept = False
        if value == 1:
            sql = [s for s in (m.steps or []) if s.get("tool") == "execute_sql" and s.get("status") == "done"]
            question = (db.session.query(Message).filter(Message.conversation_id == m.conversation_id,
                                                         Message.id < m.id, Message.role == "user")
                        .order_by(Message.id.desc()).first())
            if sql and question is not None:
                from supagent.knowledge.paths import is_investigation

                req = (sql[-1].get("args") or {}).get("request") or sql[-1].get("args") or {}
                # an investigation's last query is one check among many, no example of how to answer it: its
                # path is kept instead (knowledge.paths)
                if req.get("sql") and not is_investigation(question.content or "", m.id):
                    db.session.add(Example(question=question.content, sql=req.get("sql"),
                                           database_id=req.get("database_id"), message_id=m.id,
                                           tools=[s.get("tool") for s in m.steps or [] if s.get("tool") != "understood"]))
                    kept = True
        db.session.commit()
        from supagent import light

        if light.enabled():                          # (0.13.0) counted; nothing is learned from it, no LLM call
            return _json({"feedback": m.feedback, "feedback_reason": m.feedback_reason, "example_kept": False, "recipes": 0, "teach": self._to_teach(m) if value and _can_edit() else ""})
        from supagent.governed.gate import confirm

        confirm(m.id, {1: "helpful", -1: "not_helpful"}.get(value))   # the decider's route of it teaches (Helpful)
        from supagent.knowledge.experience import feedback as recipe_feedback
        from supagent.tasks import dispatch_catalog, dispatch_helpful, dispatch_memory

        recipes = 0
        if value == 1:
            dispatch_helpful(m.id)                   # a learned answer, for an admin to confirm or reject
            dispatch_memory(m.id)                    # what is worth remembering from this exchange
        else:
            recipes = recipe_feedback(m.id, value)   # its Helpful taken back
            if recipes:
                _sync_chunks("recipe:")
                dispatch_catalog()                   # a formula no longer certain
            if value == -1:
                from supagent.knowledge.experience import forget_associations

                forget_associations(m.id)            # nor where its data was
                if m.feedback_reason:
                    dispatch_memory(m.id)
        return _json({"feedback": m.feedback, "feedback_reason": m.feedback_reason, "example_kept": kept,
                      "recipes": recipes})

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


class _RecipesMixin:
    @expose("/api/recipes", methods=("GET",))
    @has_access_api
    def recipes(self) -> Response:
        from superset import db

        from supagent.models import Recipe

        visible, admin = _visible_databases(), _can_edit()
        q = db.session.query(Recipe).order_by(Recipe.last_used_at.desc())
        status = request.args.get("status")
        if status:
            q = q.filter(Recipe.status == status)
        else:
            q = q.filter(Recipe.status != "auto")    # saved by themselves by 0.2.1 and before
        from supagent.knowledge.ranking import adjust, demoted, reasons, usefulness

        rows = [r for r in q.limit(500) if admin or (r.database_id and r.database_id in visible)]
        use = usefulness([f"recipe:{r.id}" for r in rows])      # what the discussions said of them
        out = []
        from supagent.knowledge.paths import of_recipe, path_text

        for r in rows:
            u = use.get(f"recipe:{r.id}")
            out.append({"id": r.id, "question": r.question, "tool": r.tool, "database_id": r.database_id,
                        "target": r.target, "query": r.query, "path": path_text(of_recipe(r)),
                        "title": r.title, "description": r.description, "how": r.how or [], "tasks": r.tasks or [],
                        "summary_by": r.summary_by,
                        "seconds": r.seconds, "rows": r.rows,
                        "steps": r.steps, "status": r.status, "uses": r.uses, "created_at": r.created_at,
                        "helpful": len(r.confirmations or []), "last_used_at": r.last_used_at,
                        "use": u, "why": reasons(u), "rank": round(adjust(u), 3), "demoted": demoted(u),
                        "edited_by": r.edited_by, "edited_at": r.edited_at,
                        "previous": r.previous if admin else None})
        if request.args.get("sort", "useful") == "useful":  # the most useful first, then the least tried
            out.sort(key=lambda x: (x["status"] == "rejected", x["demoted"], -x["rank"], -(x["use"] or {}).get("given", 0)))
        return _json({"recipes": out, "is_admin": admin})

    @expose("/api/recipes/<int:rid>", methods=("POST", "DELETE"))
    @has_access_api
    def set_recipe(self, rid: int) -> Response:
        from superset import db

        from supagent.models import Recipe

        if not (_can_delete() if request.method == "DELETE" else _can_edit()):
            return _json({"error": "your role may not " + ("delete" if request.method == "DELETE" else "change") +
                                   " the learned answers"}, 403)
        r = db.session.get(Recipe, rid)
        if r is None:
            abort(404)
        if request.method == "DELETE":
            db.session.delete(r)
            db.session.commit()
            _sync_chunks("recipe:")
            return _json({"deleted": rid})
        body = _body()
        status = str(body.get("status") or "")
        if status and status not in ("helpful", "confirmed", "rejected"):
            return _json({"error": "status: helpful, confirmed or rejected"}, 400)
        if any(k in body for k in ("title", "description", "how", "tasks")):   # what to keep, in a person's words
            from supagent.knowledge import helpful

            lines = lambda v: [x for x in (v if isinstance(v, list) else str(v or "").splitlines()) if str(x).strip()]  # noqa: E731
            helpful.keep(r, {"title": str(body.get("title") if "title" in body else r.title or "")[:120],
                             "description": str(body.get("description") if "description" in body else r.description or ""),
                             "how": helpful._clean(lines(body["how"]) if "how" in body else r.how, helpful.STEPS * 2),
                             "tasks": helpful._clean(lines(body["tasks"]) if "tasks" in body else r.tasks,
                                                     helpful.TASKS * 2)}, by=g.user.username)
        if "question" in body or "query" in body or "path" in body:   # an admin's correction, before confirming it
            from supagent.knowledge.experience import RecipeError, check_recipe_query, edit_recipe

            try:
                if status == "confirmed" and "query" in body and str(body["query"] or "").strip() != (r.query or "").strip():
                    with _as_this_person():              # (0.11.0) a PromQL one too, not as the service user
                        check_recipe_query(r, str(body["query"]))      # a changed query is confirmed only if it runs
                edit_recipe(r, body.get("question"), body.get("query"), by=g.user.username, path=body.get("path"))
            except RecipeError as ex:
                db.session.rollback()
                return _json({"error": str(ex)}, 400)
        if not status:
            db.session.commit()
            _sync_chunks("recipe:")
            return _json({"id": rid, "status": r.status, "question": r.question, "query": r.query})
        r.status = status
        db.session.commit()
        if r.message_id:                             # the decider's route of the answer: confirmed or not
            from supagent.governed.gate import confirm

            confirm(r.message_id, {"confirmed": "confirmed", "rejected": "not_helpful"}.get(status, "helpful"))
        _sync_chunks("recipe:")
        from supagent.tasks import dispatch_catalog

        dispatch_catalog()                           # the formulas it supports (agent catalog)
        return _json({"id": rid, "status": status})

    @expose("/api/recipes/<int:rid>/check", methods=("POST",))
    @has_access_api
    def check_recipe(self, rid: int) -> Response:
        """An admin checks a learned answer's query (its own, or the one being written: {"query"}) on the data, with
        their own permissions: {ok, rows, columns, sample, seconds} or {error}."""
        from superset import db

        from supagent.knowledge.experience import RecipeError, check_recipe_query
        from supagent.models import Recipe

        if not _can_edit():
            return _json({"error": "only admins may change the learned answers"}, 403)
        r = db.session.get(Recipe, rid)
        if r is None:
            abort(404)
        query = str(_body().get("query") or r.query or "")
        try:
            with _as_this_person():                     # (0.11.0) with their own permissions, a PromQL one too
                return _json(check_recipe_query(r, query))
        except RecipeError as ex:
            return _json({"error": str(ex)}, 400)

    @expose("/api/timings", methods=("GET",))
    @has_access_api
    def timings(self) -> Response:
        from sqlalchemy import false, or_
        from superset import db

        from supagent.models import QueryStat

        visible, admin = _visible_databases(), _can_edit()
        page, size = _page_args()
        q = db.session.query(QueryStat).filter(or_(QueryStat.database_id.in_(list(visible) or [-1]),
                                                   QueryStat.database_id.is_(None) if admin else false()))
        rows = q.order_by(QueryStat.max_seconds.desc(), QueryStat.id).offset(page * size).limit(size).all()
        return _json({"timings": [{"target": r.target, "database_id": r.database_id, "pattern": r.pattern,
                                   "calls": r.calls, "errors": r.errors, "avg_seconds": round((r.total_seconds or 0) /
                                                                                          max(r.calls or 1, 1), 2),
                                   "max_seconds": r.max_seconds, "last_error": r.last_error, "last_at": r.last_at,
                                   "last_query": r.last_query if admin else None} for r in rows],
                      "total": q.count(), "page": page, "size": size, "is_admin": admin})


class KnowledgeView(_RecipesMixin, BaseView):
    route_base = "/supagent/dictionary"
    default_view = "index"
    class_permission_name = "AIAgentDictionary"
    method_permission_name = {"index": "read", "summary": "read", "objects": "read", "obj": "read",
                              "changes": "read", "relations": "read", "edit": "write", "recipes": "read",
                              "set_recipe": "write", "timings": "read", "search": "read", "item": "read",
                              "set_relation": "write", "check_recipe": "write",
                              "knowledge": "read", "agent_knowledge": "read", "context": "read",
                              "context_page": "read", "context_edit": "write", "context_build": "write",
                              "context_export": "read",
                              "where_data": "read", "forget_where": "write", "add_where": "write",
                              "where_tables": "read", "system_map": "read", "edit_system_map": "write",
                              "map_pdf": "read", "value_links": "read", "map_missing": "read"}

    @expose("/api/search", methods=("GET",))
    @has_access_api
    def search(self) -> Response:
        """The knowledge for a query, as the agent searches it. ?all=1 (the Data dictionary's search): every
        piece found (at most SEARCH_ALL), each with where it is read or edited ("link"); else the best k."""
        from supagent.knowledge.search import link_of, search, search_all
        from supagent.knowledge.spelling import correct

        q = (request.args.get("q") or "").strip()
        kind = request.args.get("kind") or None
        if not q:
            return _json({"results": []})
        kinds = (kind,) if kind else None
        if request.args.get("all"):
            found = search_all(q, kinds=kinds, cap=SEARCH_ALL)
            out = [{"ref": r["ref"], "kind": r["kind"], "title": r["title"], "via": r.get("via"),
                    "text": (r.get("text") or "")[:700] + ("…" if len(r.get("text") or "") > 700 else ""),
                    "link": link_of(r["ref"])} for r in found]
            return _json({"results": out, "total": len(out), "capped": len(out) >= SEARCH_ALL,
                          "read": correct(q)["changes"]})       # the words read otherwise (cached: no second look)
        return _json({"results": search(q, k=min(_int(request.args.get("k"), 12), 30), kinds=kinds),
                      "read": correct(q)["changes"]})

    @expose("/api/item", methods=("GET",))
    @has_access_api
    def item(self) -> Response:
        """One piece of the knowledge (?ref=memory:5), for a user who may search it: the page's links open it."""
        from supagent.knowledge.search import item

        got = item(request.args.get("ref") or "")
        return _json(got) if got else _json({"error": "not found, or not yours to read"}, 404)
    template_folder = os.path.join(HERE, "templates")

    @expose("/")
    @has_access
    def index(self) -> Any:
        from supagent.light import enabled

        return self.render_template("supagent/dictionary.html", nav=_nav("dictionary"), light=enabled())

    @staticmethod
    def _sources() -> dict[int, Any]:
        from supagent.knowledge.curated import sources_of_user

        return {s.id: s for s in sources_of_user()}

    @expose("/api/summary", methods=("GET",))
    @has_access_api
    def summary(self) -> Response:
        from sqlalchemy import func
        from superset import db

        from supagent.models import KObject, Relation, Run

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
        ids = list(sources)
        rels = 0
        if ids:
            obj_ids = db.session.query(KObject.id).filter(KObject.source_id.in_(ids))
            rels = (db.session.query(func.count(Relation.id))
                    .filter(Relation.a_id.in_(obj_ids), Relation.relation != "family_part",
                            Relation.rejected_at.is_(None)).scalar())
        runs = db.session.query(Run).order_by(Run.id.desc()).limit(5).all()
        return _json({"sources": out, "relations": rels, "is_admin": _can_edit(), "can_delete": _can_delete(),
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
        return _json({"total": total, "page": page, "size": size, "objects": [_obj_row(o, sources) for o in rows]})

    @expose("/api/objects/<int:oid>", methods=("GET",))
    @has_access_api
    def obj(self, oid: int) -> Response:
        from superset import db

        from supagent.knowledge.describe import _relation_text
        from supagent.models import Change, KObject, Relation

        sources = self._sources()
        o = db.session.get(KObject, oid)
        if o is None or o.source_id not in sources:
            abort(404)
        row = _obj_row(o, sources)
        row.update(stats=o.stats or {}, synonyms=o.synonyms or [], backend_help=o.backend_help,
                   first_seen=o.first_seen, last_seen=o.last_seen, gone_at=o.gone_at)
        rels = (db.session.query(Relation).filter((Relation.a_id == o.id) | (Relation.b_id == o.id))
                .filter(Relation.rejected_at.is_(None)).all())
        ends = {r.a_id for r in rels} | {r.b_id for r in rels}
        objs = {x.id: x for x in db.session.query(KObject).filter(KObject.id.in_(ends))} if ends else {}
        row["relations"] = []
        for r in rels:
            a, b = objs.get(r.a_id), objs.get(r.b_id)
            if a is None or b is None or a.source_id not in sources or b.source_id not in sources:
                continue
            other = b if a.id == o.id else a
            row["relations"].append({"relation": r.relation, "origin": r.origin, "confidence": r.confidence,
                                     "evidence": r.evidence or {}, "text": _relation_text(r, a, b),
                                     "other": _obj_row(other, sources)})
        kids_kind = {"metric": "label", "index": "field"}.get(o.kind)
        if kids_kind:
            kids = (db.session.query(KObject).filter_by(source_id=o.source_id, kind=kids_kind, parent=o.name)
                    .order_by(KObject.name).limit(500).all())
            row["children"] = [_obj_row(k, sources) for k in kids]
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
        if "active" in body:                     # (0.10.9.1) the LLM context written again without (or with) it:
            try:                                 # (0.10.9.2) in the background, the save answering at once (it
                _apply("llm_context")            # reads the whole dictionary: seconds on a big one)
            except Exception:  # pylint: disable=broad-except
                db.session.rollback()
                log.warning("supagent: the LLM context: not written again", exc_info=True)
        return _json({**_obj_row(o, self._sources()), "changed": changed_ids})

    @expose("/api/changes", methods=("GET",))
    @has_access_api
    def changes(self) -> Response:
        from supagent.knowledge.describe import changes

        page, size = _page_args()
        total: dict[str, int] = {}
        rows = changes(_int(request.args.get("days"), 7), limit=size, offset=page * size, total=total)
        return _json({"changes": rows, "total": total.get("total", 0), "page": page, "size": size})

    @expose("/api/knowledge", methods=("GET",))
    @has_access_api
    def knowledge(self) -> Response:
        """What the team gave the agent, read only (the settings page changes it): the catalog
        entries, the documents and sites, the team memory (approved). A formula the agent learned
        on a database is shown only to the users who may query that database."""
        from superset import db

        from supagent.knowledge.catalog import AGENT
        from supagent.models import Doc, Entry, Memory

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
        team = [{"id": m.id, "kind": m.kind, "text": m.text, "category": m.category, "created_at": m.created_at}
                for m in (db.session.query(Memory).filter(Memory.scope == "team", Memory.status == "active")
                          .order_by(Memory.created_at.desc()))]
        return _json({"entries": entries, "docs": docs, "team_memory": team})

    @expose("/api/where_data", methods=("GET",))
    @has_access_api
    def where_data(self) -> Response:
        """Where the data of the questions was, learned from the answers, one row per table: the words of the
        questions that led there (each with its uses and the other tables and databases it also led to), how many
        answers (Helpful among them), the last one; ?q= a word or a table, ?database= an id, a page (?offset=,
        ?limit=). The questions themselves are not shown (each user's chats are their own)."""
        from collections import defaultdict

        from superset import db
        from superset.models.core import Database

        from supagent.models import Association, Message

        if any(request.args.get(k) not in (None, "") and _int(request.args.get(k), None) is None
               for k in ("offset", "limit", "database")):
            return _json({"error": "offset, limit and database are numbers"}, 400)
        offset, limit = max(0, _int(request.args.get("offset"), 0)), max(1, min(100, _int(request.args.get("limit"), 25)))
        only_db = _int(request.args.get("database"), None)
        q = " ".join((request.args.get("q") or "").lower().split())
        dbs = _visible_databases()
        names = {i: n for i, n in db.session.query(Database.id, Database.database_name).filter(Database.id.in_(dbs or [-1]))}
        rows = db.session.query(Association).filter(Association.database_id.in_(dbs or [-1])).all()
        tables: dict[tuple, dict[str, Any]] = defaultdict(lambda: {"words": [], "uses": 0, "messages": set(),
                                                                   "updated_at": None})
        leads: dict[str, set[tuple]] = defaultdict(set)
        for a in rows:
            key = (a.database_id, a.kind, a.parent or "", a.name)
            t = tables[key]
            t["words"].append(a)
            t["uses"] += a.uses or 0
            t["messages"] |= set(a.messages or [])
            if a.updated_at is not None and (t["updated_at"] is None or a.updated_at > t["updated_at"]):
                t["updated_at"] = a.updated_at
            leads[a.word].add(key)
        if q:
            from supagent.knowledge.describe import stem

            stems = {stem(w) for w in q.split()}
            tables = {k: t for k, t in tables.items() if q in k[3].lower()
                      or any(a.word in stems or a.word.startswith(q) for a in t["words"])}
        if only_db is not None:
            tables = {k: t for k, t in tables.items() if k[0] == only_db}
        items = sorted(tables.items(), key=lambda kv: (-kv[1]["uses"], kv[0][3]))
        page = items[offset:offset + limit]
        ids = sorted(set().union(*[t["messages"] for _k, t in page])) if page else []
        helpful: set[int] = set()
        for i in range(0, len(ids), 500):
            helpful |= {m for (m,) in db.session.query(Message.id).filter(Message.id.in_(ids[i:i + 500]),
                                                                          Message.feedback == 1)}
        out = []
        for (dbid, kind, parent, name), t in page:
            words = sorted(t["words"], key=lambda a: -(a.uses or 0))[:12]
            out.append({"database_id": dbid, "database": names.get(dbid, str(dbid)), "kind": kind, "parent": parent,
                        "name": name, "uses": t["uses"], "answers": len(t["messages"]),
                        "helpful": len(t["messages"] & helpful), "updated_at": t["updated_at"],
                        "words": [{"word": a.word, "uses": a.uses or 0,
                                   "elsewhere": len(leads[a.word]) - 1, "manual": a.source == "admin",
                                   "added_by": a.added_by if a.source == "admin" else None,
                                   "other_databases": sorted({names.get(k[0], str(k[0])) for k in leads[a.word]
                                                              if k[0] != dbid})} for a in words]})
        return _json({"tables": out, "total": len(items), "offset": offset, "limit": limit,
                      "databases": [{"id": i, "name": n} for i, n in sorted(names.items(), key=lambda x: x[1])],
                      "is_admin": _can_edit(), "can_delete": _can_delete()})

    @expose("/api/where_data/forget", methods=("POST",))
    @has_access_api
    def forget_where(self) -> Response:
        """An admin: this word does not lead to this table (the association goes; it is learned again only from
        new answers)."""
        from superset import db

        from supagent.models import Association

        if not _can_delete():
            abort(404)
        b = _body()
        n = (db.session.query(Association).filter(Association.word == str(b.get("word") or ""),
                                                  Association.database_id == int(b.get("database_id") or -1),
                                                  Association.kind == str(b.get("kind") or ""),
                                                  Association.parent == str(b.get("parent") or ""),
                                                  Association.name == str(b.get("name") or ""))
             .delete(synchronize_session=False))
        db.session.commit()
        return _json({"forgotten": n})

    @expose("/api/where_data/add", methods=("POST",))
    @has_access_api
    def add_where(self) -> Response:
        """An admin puts words on a table by hand ({"words": "rejects, failed runs", "database_id": 1, "name": "jobs"}):
        the team's own words for its data, stemmed like the learned ones, never fading."""
        from supagent.knowledge.experience import RecipeError, add_associations

        if not _can_edit():
            abort(404)
        b = _body()
        try:
            out = add_associations(str(b.get("words") or ""), int(b.get("database_id") or 0), str(b.get("name") or ""),
                                   by=g.user.username)
        except (RecipeError, ValueError) as ex:
            return _json({"error": str(ex)}, 400)
        return _json(out)

    @expose("/api/where_data/tables", methods=("GET",))
    @has_access_api
    def where_tables(self) -> Response:
        """The indices and metrics the dictionary knows in a database this user may query (?database=)."""
        from superset import db

        from supagent.models import KObject, Source

        dbid = _int(request.args.get("database"), 0)
        if dbid not in _visible_databases():
            return _json({"tables": []})
        src = db.session.query(Source).filter(Source.database_id == dbid).first()
        if src is None:
            return _json({"tables": []})
        rows = (db.session.query(KObject.kind, KObject.name).filter(KObject.source_id == src.id,
                                                                  KObject.kind.in_(("index", "metric")),
                                                                  KObject.gone_at.is_(None))
                .order_by(KObject.name).limit(5000).all())
        return _json({"tables": [{"kind": k, "name": n} for k, n in rows]})

    @expose("/api/agent_knowledge", methods=("GET",))
    @has_access_api
    def agent_knowledge(self) -> Response:
        """What the agent learned by itself, on the databases this user may query: its catalog
        entries (with their evidence), where the data is from the answers (a word of the questions
        and the metric or index that answered them), the AI descriptions still to verify, the
        relations it measured."""
        from sqlalchemy import func
        from superset import db

        from supagent.knowledge.catalog import AGENT
        from supagent.models import Association, Entry, KObject, Relation, Source

        dbs = _visible_databases()
        names = {s.id: s for s in db.session.query(Source).filter(Source.database_id.in_(dbs or [-1]))}
        entries = []
        for e in db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.updated_by == AGENT) \
                .order_by(Entry.updated_at.desc()):
            database_id = (e.evidence or {}).get("database_id")
            if database_id is not None and int(database_id) not in dbs:
                continue
            entries.append({"id": e.id, "title": e.title, "classification": e.classification, "category": e.category,
                            "content": e.content or "", "origin": e.origin, "evidence": e.evidence or {},
                            "enabled": bool(e.enabled), "updated_at": e.updated_at})
        from supagent.knowledge.ranking import adjust, reasons, usefulness

        use = usefulness([f"entry:{e['id']}" for e in entries])
        for e in entries:
            u = use.get(f"entry:{e['id']}")
            e.update(use=u, why=reasons(u), rank=round(adjust(u), 3))
        entries.sort(key=lambda e: (-e["rank"], -(e["use"] or {}).get("given", 0)))
        by_db = {s.database_id: s.database_name for s in names.values()}
        words = [{"word": a.word, "database": by_db.get(a.database_id, a.database_id), "kind": a.kind,
                  "parent": a.parent, "name": a.name, "uses": a.uses, "updated_at": a.updated_at}
                 for a in (db.session.query(Association).filter(Association.database_id.in_(dbs or [-1]))
                           .order_by(Association.uses.desc(), Association.updated_at.desc()).limit(300))]
        unverified = (db.session.query(KObject.source_id, func.count(KObject.id))
                      .filter(KObject.source_id.in_(list(names) or [-1]), KObject.description_source == "llm",
                              KObject.verified.is_(False), KObject.gone_at.is_(None))
                      .group_by(KObject.source_id).all())
        measured = (db.session.query(func.count(Relation.id)).join(KObject, KObject.id == Relation.a_id)
                    .filter(Relation.origin == "learned", Relation.rejected_at.is_(None),
                            KObject.source_id.in_(list(names) or [-1])).scalar())
        return _json({"entries": entries, "associations": words,
                      "to_verify": [{"source_id": sid, "database": names[sid].database_name, "count": n}
                                    for sid, n in unverified if sid in names],
                      "relations_measured": int(measured or 0)})

    @expose("/api/context", methods=("GET",))
    @has_access_api
    def context(self) -> Response:
        """The Context pages this user may read (each database of a page is one they may query), and
        the last build."""
        from superset import db

        from supagent import settings
        from supagent.knowledge.context import visible_pages
        from supagent.models import Run

        full = request.args.get("full") == "1"
        pages = []
        for p in visible_pages():
            row = {"id": p.id, "section": p.section, "slug": p.slug, "title": p.title, "kind": p.kind,
                   "author": p.author or "agent", "ai": p.kind == "summary" and (p.author or "agent") == "agent",
                   "version": p.version, "updated_at": p.updated_at,
                   "waiting": "remove" if p.proposed_drop else "change" if p.proposed_content else None,
                   "reviewed_by": p.reviewed_by, "edited_by": p.edited_by}
            if full:                                      # the reader: every page at once (and its words, to find)
                row.update(html=render_markdown(p.content or ""), text=p.content or "", sources=p.sources or [],
                           content=p.content or "" if _can_edit() else None)
            pages.append(row)
        from supagent.knowledge.context import book

        shape = book(visible_pages())                  # the book's numbers, chapters and related pages (0.9.6)
        chapter_of = {e["page"].id: (ch["number"], ch["title"]) for part in shape["parts"] for ch in part["chapters"]
                      for e in ch["pages"]}
        for row in pages:
            row["number"] = shape["numbers"].get(row["id"])
            row["chapter"] = " ".join(chapter_of.get(row["id"], ("", "")))
            row["related"] = shape["related"].get(row["id"], [])
        rank = {pid: i for i, pid in enumerate(e["page"].id for part in shape["parts"] for ch in part["chapters"]
                                               for e in ch["pages"])}
        pages.sort(key=lambda x: rank.get(x["id"], len(rank)))
        last = db.session.query(Run).filter(Run.kind == "context").order_by(Run.id.desc()).first()
        return _json({"pages": pages, "enabled": bool(settings.get("context.enabled")),
                      "hour": settings.get("context.hour"),
                      "last_build": {"id": last.id, "status": last.status, "started_at": last.started_at,
                                     "finished_at": last.finished_at} if last else None})

    @expose("/api/context/export.<fmt>", methods=("GET",))
    @has_access_api
    def context_export(self, fmt: str) -> Response:
        """The Context as a Word document or a PDF (?page=<id>: that page; else every page this user may read)."""
        from supagent import export as X
        from supagent.knowledge.context import visible_pages

        if fmt not in ("docx", "pdf"):
            abort(404)
        pages = visible_pages()
        one = request.args.get("page", type=int)
        if one:
            pages = [p for p in pages if p.id == one]
            if not pages:
                abort(404)
        from supagent.knowledge.context import book

        everything = visible_pages()
        shape = book(everything)                       # numbers and related pages: of the whole Context
        numbers, related = shape["numbers"], shape["related"]
        titles = {p.id: p.title for p in everything}

        def page_of(p: Any) -> Any:
            note = " · ".join(x for x in ("AI-written: check before relying on it"
                                          if p.kind == "summary" and (p.author or "agent") == "agent" else
                                          (f"edited by {p.author}" if (p.author or "agent") != "agent" else ""),
                                          f"updated {p.updated_at:%d %b %Y}" if p.updated_at else "",
                                          f"version {p.version}") if x)
            body = p.content or ""
            near = [f"{numbers.get(r, '')} {titles[r]}".strip() for r in related.get(p.id, []) if r in titles]
            if near:                                   # the pages it relates to, by their numbers in the book
                body = body.rstrip() + "\n\n---\n\n**Related pages:** " + "; ".join(near)
            return X.Page(title=f"{numbers[p.id]} {p.title}" if p.id in numbers else p.title, markdown=body, note=note,
                          sources=[f"{x.get('title')} ({x.get('ref')})" for x in (p.sources or [])][:30])

        sections = []
        if one:
            sections.append(X.Section(title="Functional" if pages[0].section == "functional" else "Technical",
                                      pages=[page_of(pages[0])]))
        else:                                          # the book: a summary, then its parts and numbered chapters
            sections.append(X.Section(title="Summary", pages=[X.Page(title="This book in short",
                                                                     markdown=shape["summary"])]))
            for k, part in enumerate(shape["parts"]):
                sections.append(X.Section(title=f"Part {'I' * (k + 1) if k < 3 else k + 1} - {part['title']}",
                                          pages=[]))
                for ch in part["chapters"]:
                    sections.append(X.Section(title=f"{ch['number']} {ch['title']}",
                                              pages=[page_of(e["page"]) for e in ch["pages"]]))
        now = dt.datetime.now()
        title = pages[0].title if one else "Context"
        chapters = sum(len(part["chapters"]) for part in shape["parts"])
        doc = X.Document(title=title, subtitle="" if one else "What the system is, functionally and technically",
                         sections=sections, toc=not one and len(pages) > 1,
                         meta=[f"Exported {now:%d %b %Y %H:%M} by {g.user.username}",
                               f"{len(pages)} page{'s' if len(pages) != 1 else ''}" +
                               ("" if one else f" in {chapters} chapter{'s' if chapters != 1 else ''}")])
        data = X.to_docx(doc) if fmt == "docx" else X.to_pdf(doc)
        from supagent.textsafe import content_disposition

        name = re.sub(r"[^\w.-]+", "-", (title or "context").strip()).strip("-")[:60] or "context"
        mime = ("application/vnd.openxmlformats-officedocument.wordprocessingml.document" if fmt == "docx"
                else "application/pdf")
        return Response(data, mimetype=mime, headers={"Content-Disposition": content_disposition(
            "attachment", f"{name}.{fmt}"), "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @expose("/api/context/<int:pid>", methods=("GET",))
    @has_access_api
    def context_page(self, pid: int) -> Response:
        from supagent.knowledge.context import visible_pages

        p = next((x for x in visible_pages() if x.id == pid), None)
        if p is None:
            abort(404)
        return _json({"id": p.id, "section": p.section, "title": p.title, "kind": p.kind, "author": p.author or "agent",
                      "ai": p.kind == "summary" and (p.author or "agent") == "agent", "content": p.content or "",
                      "html": render_markdown(p.content or ""), "sources": p.sources or [], "version": p.version,
                      "updated_at": p.updated_at, "llm_calls": p.llm_calls, "tokens": p.tokens})

    @expose("/api/context/<int:pid>", methods=("POST",))
    @has_access_api
    def context_edit(self, pid: int) -> Response:
        """Admins: correct a page (it is then theirs: the agent never writes over it), or give it
        back to the agent ({"reset": true}: written again at the next build)."""
        import datetime as dt

        from superset import db

        from supagent.knowledge.context import visible_pages
        from supagent.models import ContextPage

        if not _can_edit():
            return _json({"error": "only editors may change a Context page"}, 403)
        if next((x for x in visible_pages() if x.id == pid), None) is None:
            abort(404)
        p = db.session.get(ContextPage, pid)
        body = _body()
        if body.get("reset"):
            p.author, p.input_hash = "agent", None
        else:
            text = str(body.get("content") or "").strip()
            if not text:
                return _json({"error": "empty page"}, 400)
            p.content, p.author = text, g.user.username
            p.version, p.updated_at = (p.version or 0) + 1, dt.datetime.utcnow()
        db.session.commit()
        _sync_chunks("context:")
        return _json({"id": p.id, "author": p.author, "version": p.version})

    @expose("/api/context/build", methods=("POST",))
    @has_access_api
    def context_build(self) -> Response:
        """Admins: build the Context now (a run of kind "context" in the runs list)."""
        from supagent.knowledge.learner import running_run
        from supagent.tasks import dispatch_context

        if not _is_admin():                            # a run with LLM calls: as the learning, an admin's
            return _json({"error": "only admins build the Context (AI Admin)"}, 403)
        busy = running_run()
        if busy is not None:
            name = "a " + RUN_NAMES.get(busy.kind, "learning run")   # (0.12.0) the names of the runs, once
            return _json({"error": f"{name} is running (run {busy.id}): the Context is built after it"}, 409)
        return _json({"started": dispatch_context("manual")})

    @expose("/api/map", methods=("GET",))
    @has_access_api
    def system_map(self) -> Response:
        """The system map (knowledge.sysmap): the categories' values this user may see, what each is part of, its
        explanation, the interactions an admin drew, the places of the boxes."""
        from supagent import settings
        from supagent.knowledge.sysmap import map_data

        with settings.memo():                            # (0.10.9.1) the settings read once for the whole map
            return _json({**map_data(_can_edit()), "can_delete": _can_delete()})

    @expose("/api/map/missing", methods=("GET",))
    @has_access_api
    def map_missing(self) -> Response:
        """(0.10.9.1) What an investigation still lacks (knowledge.readiness), for the map's chip: asked once the map is
        drawn (it was most of the map's time), kept until the knowledge changes (pagecache). Who edits the map."""
        if not _can_edit():
            return _json({"missing": []})
        from superset import db

        from supagent import settings
        from supagent.knowledge import pagecache
        from supagent.knowledge.sysmap import missing_points

        try:
            with settings.memo():
                return _json({"missing": pagecache.cached("missing", missing_points)})
        except Exception:  # pylint: disable=broad-except   (the map without it)
            log.warning("supagent map: what is missing for investigations: not read", exc_info=True)
            db.session.rollback()
            return _json({"missing": []})

    @expose("/api/map", methods=("POST",))
    @has_access_api
    def edit_system_map(self) -> Response:
        """Admins: {"layout": {...}} the places of the boxes; {"interaction": {"a", "b", "kind", "note", "detail"?,
        "id"?}} draws or changes one (note: its short explanation, detail: its long one); {"remove_interaction": id}; {"describe": {"id", "description"}} what a part is;
        {"describe_category": {"name", "about"}} what a category is. 0.9.6.9: {"add_value": {"facet", "value",
        "inside"?}}; {"inside": {"id", "parent", "mode": move|copy|out}}; {"remove_value": id} (who may delete);
        {"add_category": {"name", "inside"?}}; {"category_inside": {"name", "inside"}}. (0.11.4) in bulk, from the
        Categories page: {"move_values": {"ids", "facet"}}; {"link_many": {"ids", "to", "note", "detail"?,
        "way": out|in|both}}; {"describe_links": {"ids", "note"?, "detail"?}}; {"remove_links": {"ids"}} (who may
        delete)."""
        from superset import db

        from supagent.knowledge import sysmap
        from supagent.knowledge.freshness import touch
        from supagent.models import Facet

        if not _can_edit():
            return _json({"error": "only editors may change the map"}, 403)
        body = _body()
        try:
            if isinstance(body.get("layout"), dict):
                return _json({"layout": sysmap.save_layout(body["layout"], g.user.username)})
            if isinstance(body.get("interaction"), dict):     # a link: what it is, what it does, its direction
                x = body["interaction"]
                out = sysmap.save_interaction(int(x.get("a") or 0), int(x.get("b") or 0), str(x.get("kind") or "") or None,
                                              str(x["note"]) if x.get("note") is not None else None, g.user.username,
                                              link_id=int(x["id"]) if str(x.get("id") or "").isdigit() else None,
                                              detail=str(x["detail"]) if x.get("detail") is not None else None,
                                              both_ways=bool(x["both"]) if x.get("both") is not None else None,
                                              reverse=bool(x.get("reverse")))
                touch()
                db.session.commit()
                return _json({"interaction": out})
            if body.get("remove_interaction"):
                if not _can_delete():                     # an editor proposes it (the link stays until decided)
                    return _json({"error": "your role may not remove a link: propose its removal (AI Admin "
                                           "decides)"}, 403)
                ok = sysmap.delete_interaction(_int(body.get("remove_interaction"), 0))
                touch()
                db.session.commit()
                return _json({"removed": ok})
            if isinstance(body.get("propose_removal"), dict):
                x = body["propose_removal"]
                out = sysmap.propose_removal(int(x.get("id") or 0), str(x.get("why") or ""), g.user.username)
                return _json({"proposed": out})
            if isinstance(body.get("removal"), dict):    # the answer to a proposed removal
                if not _can_delete():
                    return _json({"error": "your role may not remove a link (AI Admin)"}, 403)
                x = body["removal"]
                ok = sysmap.decide_removal(int(x.get("id") or 0), bool(x.get("remove")), g.user.username)
                touch()
                db.session.commit()
                return _json({"decided": ok})
            if isinstance(body.get("describe"), dict):
                f = db.session.get(Facet, _int((body.get("describe") or {}).get("id"), 0))
                if f is None:
                    abort(404)
                f.description = str(body["describe"].get("description") or "").strip()[:2000] or None
                if isinstance(f.suggested, dict) and "description_by" in f.suggested:   # (0.10.5) a person's now
                    f.suggested = {k: v for k, v in f.suggested.items() if k != "description_by"} or None
                f.reviewed_by = g.user.username
                db.session.commit()
                touch()
                db.session.commit()
                return _json({"id": f.id, "description": f.description})
            if isinstance(body.get("describe_category"), dict):   # what a category is, in a sentence
                from supagent.knowledge.facets import set_about

                name = str(body["describe_category"].get("name") or "")
                return _json({"name": name, "about": set_about(name, str(body["describe_category"].get("about") or ""),
                                                               g.user.username)})
            # (0.9.6.9) the map edited where it is drawn, each change saved at once
            if isinstance(body.get("add_value"), dict):       # a value, inside another one when given
                x = body["add_value"]
                inside = str(x.get("inside") or "")
                return _json(sysmap.add_value(str(x.get("facet") or ""), str(x.get("value") or ""),
                                              int(inside) if inside.isdigit() else None, g.user.username,
                                              str(x.get("description") or "")))
            if isinstance(body.get("move_value"), dict):      # (0.10.9.1) a value dropped into another category
                x = body["move_value"]
                return _json(sysmap.move_value(int(x.get("id") or 0), str(x.get("facet") or ""), g.user.username))
            if isinstance(body.get("inside"), dict):          # a value moved or copied inside another, or taken out
                x = body["inside"]
                return _json(sysmap.put_inside(int(x.get("id") or 0), int(x.get("parent") or 0),
                                               str(x.get("mode") or "move"), g.user.username))
            if body.get("remove_value"):                      # a value taken off the map
                if not _can_delete():
                    return _json({"error": "your role may not remove a value (Admin)"}, 403)
                return _json(sysmap.remove_value(_int(body.get("remove_value"), 0), g.user.username))
            if isinstance(body.get("add_category"), dict):    # a category, a subcategory when inside another
                x = body["add_category"]
                return _json(sysmap.add_category(str(x.get("name") or ""), str(x.get("inside") or ""),
                                                 g.user.username))
            if isinstance(body.get("category_inside"), dict):  # a category moved inside another, or out of it
                from supagent.knowledge.facets import set_inside

                x = body["category_inside"]
                name = " ".join(str(x.get("name") or "").lower().split())
                return _json({"name": name, "inside": set_inside(name, str(x.get("inside") or ""), g.user.username)})
            # (0.11.4) the values chosen in Categories, at once: each one said when it cannot be done
            if isinstance(body.get("move_values"), dict):     # put in a category (a subcategory, another one)
                x = body["move_values"]
                return _json(sysmap.move_values(x.get("ids"), str(x.get("facet") or ""), g.user.username))
            if isinstance(body.get("link_many"), dict):       # one link from each to one other value
                x = body["link_many"]
                return _json(sysmap.link_many(x.get("ids"), _int(x.get("to"), 0), str(x.get("note") or ""),
                                              str(x.get("detail") or ""), str(x.get("way") or "out"), g.user.username))
            if isinstance(body.get("describe_links"), dict):  # the same description on many links
                x = body["describe_links"]
                return _json(sysmap.describe_links(x.get("ids"), str(x.get("note") or ""), str(x.get("detail") or ""),
                                                   g.user.username))
            if isinstance(body.get("remove_links"), dict):    # many links taken off (who may delete)
                if not _can_delete():
                    return _json({"error": "your role may not remove a link: propose its removal (AI Admin "
                                           "decides)"}, 403)
                return _json(sysmap.remove_links((body["remove_links"] or {}).get("ids")))
        except (ValueError, TypeError) as ex:
            db.session.rollback()
            return _json({"error": str(ex)}, 400)
        return _json({"error": "layout, interaction, remove_interaction, propose_removal, removal, describe, "
                               "describe_category, add_value, inside, remove_value, add_category, category_inside, "
                               "move_values, link_many, describe_links or remove_links"}, 400)

    @expose("/api/map/links", methods=("GET",))
    @has_access_api
    def value_links(self) -> Response:
        """The links of one part (?id=), both ways, with the other part: the Categories page shows and edits them."""
        from supagent.knowledge import sysmap

        fid = request.args.get("id") or ""
        if not fid.isdigit():
            return _json({"error": "id: the part's id"}, 400)
        from superset.extensions import db

        data: list[dict[str, Any]] = []
        try:                                  # (0.10.2) where it is in the data the user may query, written as there
            from supagent.knowledge.valueindex import places
            from supagent.models import Facet

            f = db.session.get(Facet, int(fid))
            data = places([f.value] + [str(x) for x in (f.synonyms or [])]) if f is not None else []
        except Exception:  # pylint: disable=broad-except   (the links are shown without it)
            db.session.rollback()
            log.warning("supagent: where a value is in the data: not read", exc_info=True)
        links = sysmap.links_of_value(int(fid))
        if not _can_edit():                             # (0.11.0) a viewer: the parts their map shows, or found
            visible = {v["id"] for v in sysmap.map_data(False).get("values") or []}   # in the data they may query
            if int(fid) not in visible and not data:
                abort(404)
            links = [x for x in links if (x.get("other") or {}).get("id") in visible]
        return _json({"links": links, "data": data, "can_edit": _can_edit(), "can_delete": _can_delete()})

    @expose("/api/map/export.pdf", methods=("POST",))
    @has_access_api
    def map_pdf(self) -> Response:
        """The map as a PDF: the page sends the picture it drew (PNG, base64) and its title."""
        import base64

        from supagent import export as X
        from supagent.textsafe import content_disposition

        body = _body()
        try:
            png = base64.b64decode(str(body.get("png") or "").split(",", 1)[-1], validate=True)
        except ValueError:
            return _json({"error": "png: a base64 PNG"}, 400)
        if not png.startswith(b"\x89PNG") or len(png) > 30 * 1024 * 1024:
            return _json({"error": "png: a PNG of 30 MB at most"}, 400)
        title = " ".join(str(body.get("title") or "System map").split())[:120]
        note = f"Exported {dt.datetime.now():%d %b %Y %H:%M} by {g.user.username}"
        try:
            scale = max(0.5, min(8.0, float(body.get("scale") or 1)))
        except (TypeError, ValueError):
            scale = 1.0
        try:
            data = X.image_pdf(png, title, note, dpi=96.0 * scale)
        except Exception as ex:  # pylint: disable=broad-except   (not an image Pillow reads)
            return _json({"error": f"png: {type(ex).__name__}"}, 400)
        return Response(data, mimetype="application/pdf", headers={
            "Content-Disposition": content_disposition("attachment", "system-map.pdf"),
            "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})

    @expose("/api/relations", methods=("GET",))
    @has_access_api
    def relations(self) -> Response:
        from superset import db

        from supagent.knowledge.describe import _relation_text
        from supagent.models import KObject, Relation

        sources, admin = self._sources(), _can_edit()
        ids = db.session.query(KObject.id).filter(KObject.source_id.in_(list(sources) or [-1]),
                                                  KObject.gone_at.is_(None))
        q = db.session.query(Relation).filter(Relation.a_id.in_(ids), Relation.b_id.in_(ids),
                                              Relation.relation != "family_part")
        if not admin:
            q = q.filter(Relation.rejected_at.is_(None))
        page, size = _page_args()
        total = q.count()
        rels = q.order_by(Relation.origin, Relation.confidence.desc(), Relation.id).offset(page * size).limit(size).all()
        ends = {r.a_id for r in rels} | {r.b_id for r in rels}
        objs = {x.id: x for x in db.session.query(KObject).filter(KObject.id.in_(ends))} if ends else {}
        out = []
        for r in rels:
            a, b = objs.get(r.a_id), objs.get(r.b_id)
            if a is None or b is None:
                continue
            out.append({"id": r.id, "relation": r.relation, "origin": r.origin, "confidence": r.confidence,
                        "evidence": r.evidence or {}, "text": _relation_text(r, a, b),
                        "rejected": r.rejected_at is not None, "rejected_by": r.rejected_by,
                        "a": _obj_row(a, sources), "b": _obj_row(b, sources)})
        return _json({"relations": out, "total": total, "page": page, "size": size, "is_admin": admin})

    @expose("/api/relations/<int:rid>", methods=("POST",))
    @has_access_api
    def set_relation(self, rid: int) -> Response:
        """An admin marks a measured relation wrong (never measured again, never shown to the
        agent) or restores it. A relation from the catalog changes with its catalog entry."""
        import datetime as _dt

        from superset import db

        from supagent.models import Relation

        if not _can_edit():
            return _json({"error": "only editors may change the relations"}, 403)
        r = db.session.get(Relation, rid)
        if r is None:
            abort(404)
        if r.origin == "curated":
            return _json({"error": "this relation comes from the catalog: change or delete its catalog entry"}, 400)
        wrong = bool(_body().get("rejected"))
        r.rejected_at = _dt.datetime.utcnow() if wrong else None
        r.rejected_by = (g.user.username if wrong else None)
        db.session.commit()
        return _json({"id": rid, "rejected": wrong})


# the Context's pages in reading order: the overviews first, then the applications, the glossary, the rules; the
# technical side: its overview, the data sources, the inventories, the links between databases


def _obj_row(o: Any, sources: dict[int, Any]) -> dict:
    from supagent.knowledge.deactivate import DEACTIVATED

    st = o.stats or {}
    src = sources.get(o.source_id)
    return {"id": o.id, "kind": o.kind, "parent": o.parent or None, "name": o.name, "database": src.database_name
            if src else None, "source_id": o.source_id, "data_type": o.data_type, "metric_type": o.metric_type,
            "unit": o.unit, "description": o.description, "description_source": o.description_source,
            "verified": bool(o.verified), "category": o.category,
            "gone": o.gone_at is not None and o.gone_at != DEACTIVATED, "deactivated": o.gone_at == DEACTIVATED,
            "series": st.get("series"), "cardinality": st.get("cardinality"), "docs": st.get("docs")}


class AdminView(BaseView):
    route_base = "/supagent/admin"
    default_view = "index"
    class_permission_name = ADMIN_VIEW
    # (0.9.6) write: the settings (an admin's); read: the knowledge the dictionary's pages read (an editor's too);
    # edit: the knowledge written (an editor's); delete: the knowledge deleted (an admin's)
    method_permission_name = {
        "index": "write", "refresh_boards": "write", "check_everything": "write", "get_settings": "write", "put_settings": "write", "test_llm": "write", "test_source": "write", "hosts_data": "write", "learn": "write",
        "classify_now": "write", "backups": "write", "backup_file": "write", "backup_restore": "write", "backup_upload": "write",
        "stop_learning": "write", "runs": "write", "status": "write", "usage": "write", "usage_data": "write",
        "entries": "read", "entry_history": "read", "export_catalog": "read", "team_memory": "read", "docs": "read",
        "doc_pages": "read", "doc_page_remove": "delete", "doc_page_restore": "edit",
        "review": "read", "review_refused": "read", "overview": "read", "save_overview": "read",
        "draft_overview": "read", "triage_sort": "read", "triage_piles": "read", "triage_decide": "read",
        # (0.12.0) the overview and the triage: admins only, _is_admin() in each
        "facets": "read", "facet_map": "read", "facet_categories": "read", "apply_status": "read",
        "create_entry": "edit", "update_entry": "edit", "restore_entry": "edit", "put_catalog": "edit",
        "set_memory": "edit", "add_doc": "edit", "edit_doc": "edit", "refresh_doc": "edit", "add_facet": "edit",
        "approve_found": "edit", "merge_same": "delete", "set_facet": "edit", "set_tag": "edit", "set_link": "edit", "set_route": "edit",
        "delete_entry": "delete", "delete_doc": "delete",
        "context_proposals": "read", "context_review": "edit", "context_diff": "read", "lint_dismiss": "edit",
        "fields_decide": "edit", "grafana_decide": "write",   # (0.10.10) an alert rule for Grafana: an admin's
        "dashlist_sources": "read", "dashlist_rows": "read", "dashlist_children": "read",   # (0.10.10) what the
        "dashlist_set": "write", "dashlist_matching": "write", "dashlist_all": "write",     # agent reads of
        "dashlist_default": "write", "dashlist_list_now": "write"}                         # the dashboards: an admin's

    # ---- team memory
    @expose("/api/memory", methods=("GET",))
    @has_access_api
    def team_memory(self) -> Response:
        from superset import db
        from superset.extensions import security_manager

        from supagent.models import Memory

        rows = (db.session.query(Memory).filter(Memory.scope.in_(("team", "group")))    # (0.11.0) the groups' too
                .order_by(Memory.status.desc(), Memory.id.desc()).limit(500).all())
        names: dict[int, str] = {}
        out = []
        # a memory "in the catalog": the entry that replaced it (the page opens it to edit it)
        from supagent.models import Entry

        moved = [f"memory:{m.id}" for m in rows if m.status == "catalog"]
        entries = {o: i for o, i in db.session.query(Entry.origin, Entry.id).filter(
            Entry.origin.in_(moved or ["-"]), Entry.deleted_at.is_(None))}
        for m in rows:
            if m.user_id not in names:
                u = security_manager.get_user_by_id(m.user_id) if m.user_id else None
                names[m.user_id] = u.username if u is not None else "?"
            out.append({"id": m.id, "text": m.text, "kind": m.kind, "category": m.category, "status": m.status,
                        "source": m.source, "by": names[m.user_id], "created_at": m.created_at, "scope": m.scope,
                        "approved_by": m.approved_by, "entry_id": entries.get(f"memory:{m.id}")})
        return _json({"memory": out})

    @expose("/api/memory/<int:mem_id>", methods=("POST",))
    @has_access_api
    def set_memory(self, mem_id: int) -> Response:
        from superset import db

        from supagent.models import Memory

        m = db.session.get(Memory, mem_id)
        if m is None or (m.scope == "user" and m.user_id != g.user.id and not _is_admin()):
            abort(404)                                  # (0.11.0) a person's own memory: theirs and an admin's
        body = _body()
        status = body.get("status")
        if status in ("active", "disabled", "proposed"):
            m.status = status
            if status == "active":
                m.approved_by = g.user.username
        if body.get("text"):
            from supagent.knowledge.memory import SAVED_CHARS

            m.text = str(body["text"]).strip()[:SAVED_CHARS]       # (0.10.9.1) kept as written (was cut at 1,000)
        if "category" in body:
            m.category = str(body.get("category") or "").strip() or None
        db.session.commit()
        _sync_chunks("memory:")
        return _json({"id": m.id, "status": m.status, "text": m.text})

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
        from supagent import light

        return self.render_template("supagent/admin.html", nav=_nav("admin"), light=light.enabled())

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
            return _json({"settings": settings.describe(), "budget": _budget_report(), "boards": _boards_state()})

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
            return _json({"saved": saved, "errors": errors, "settings": settings.describe(),
                          "budget": _budget_report()}, 400 if errors and not saved else 200)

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
            name = RUN_NAMES.get(busy.kind, "learning run")
            return _json({"error": f"{name} {busy.id} {what}", "running": busy.id}, 409)
        databases = _body().get("databases") or None
        return _json({"started": dispatch_learning("manual", databases)})

    @expose("/api/classify", methods=("POST",))
    @has_access_api
    def classify_now(self) -> Response:
        """The categories now, as a run of its own listed with the learning runs (its steps, its counts, its LLM
        use): the values read in the data's fields, what waits settled, the items that changed classified by the
        LLM, the interactions the documents state. {"minutes": 15}: the LLM's time at most."""
        from supagent.knowledge.learner import running_run
        from supagent.tasks import dispatch_classification

        busy = running_run()
        if busy is not None:
            what = "is stopping: try again in a moment" if busy.status == "stopping" else "is still running"
            name = RUN_NAMES.get(busy.kind, "learning run")
            return _json({"error": f"{name} {busy.id} {what}", "running": busy.id}, 409)
        minutes = _body().get("minutes")
        minutes = max(1, min(int(minutes), 240)) if str(minutes or "").isdigit() else None
        return _json({"started": dispatch_classification("manual", minutes)})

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

    # ---- (0.12.0) the overview: the system as its admin describes it (drafted by the AI, corrected and saved by the
    # admin); an admin's only (_is_admin): never shown to another person, drafting and saving change nothing on the map
    @expose("/api/overview", methods=("GET",))
    @has_access_api
    def overview(self) -> Response:
        from supagent.knowledge import overview as O

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        return _json({"overview": O.get()})

    @expose("/api/overview", methods=("POST",))
    @has_access_api
    def save_overview(self) -> Response:
        from supagent.knowledge import overview as O

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        try:
            got = O.save(_body().get("structure"), g.user.username)
        except ValueError as ex:
            return _json({"error": str(ex)}, 400)
        return _json({"overview": got})

    @expose("/api/overview/draft", methods=("POST",))
    @has_access_api
    def draft_overview(self) -> Response:
        from supagent import tasks

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        tasks.dispatch_overview()
        return _json({"drafting": True})

    @expose("/api/triage/sort", methods=("POST",))
    @has_access_api
    def triage_sort(self) -> Response:
        """(0.12.0) Sort again: To review sorted against the saved overview, a run of its own in the background
        (never beside another run); it writes the triage rows only."""
        from supagent import tasks
        from supagent.knowledge.learner import running_run

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        from supagent.knowledge import overview

        if not overview.saved_hash():                   # nothing to sort against: no run
            return _json({"sorting": False, "skipped": "no overview saved"})
        busy = running_run()
        if busy is not None:
            what = "is stopping: try again in a moment" if busy.status == "stopping" else "is still running"
            name = RUN_NAMES.get(busy.kind, "learning run")
            return _json({"error": f"{name} {busy.id} {what}", "running": busy.id}, 409)
        tasks.dispatch_triage("manual")
        return _json({"sorting": True})

    @expose("/api/triage", methods=("GET",))
    @has_access_api
    def triage_piles(self) -> Response:
        """(0.12.0) To review sorted: the piles (fits, contradicts, can't tell) of groups, the most used first."""
        from supagent.knowledge import overview, triage

        from supagent.knowledge.learner import running_run

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        busy = running_run()                             # (0.12.0) a sort running: the page waits for its piles
        saved = overview.saved_hash() is not None        # (a classify run sorts at its end when one is saved)
        return _json({**triage.piles(), "has_overview": saved,
                      "sorting": busy is not None and (busy.kind == "triage" or (busy.kind == "classify" and saved))})

    @expose("/api/triage/decide", methods=("POST",))
    @has_access_api
    def triage_decide(self) -> Response:
        """(0.12.0) A whole group approved or rejected ({"group", "verdict", "approve", "preview"}): with preview,
        what it would change, counted, nothing changed."""
        from supagent.knowledge import triage

        if not _is_admin():
            return _json({"error": "admins only"}, 403)
        body = _body()
        key, verdict, approve = body.get("group"), body.get("verdict"), body.get("approve")
        preview = body.get("preview", False)
        if (not isinstance(key, str) or not key.strip() or verdict not in triage.VERDICTS
                or not isinstance(approve, bool) or not isinstance(preview, bool)):
            said = ", ".join(triage.VERDICTS)
            return _json({"error": f"group, verdict ({said}), approve and preview (true or false)"}, 400)
        if preview is True:
            return _json({"preview": True, **triage.preview(key, verdict, approve)})
        return _json({"preview": False, **triage.decide(key, verdict, approve, g.user.username)})

    # ---- the review (the Data dictionary's first tab): what waits for an admin, in one place. Every action on an
    # item takes it out: approved, corrected, rejected or removed.
    @expose("/api/review", methods=("GET",))
    @has_access_api
    def review(self) -> Response:
        from supagent import settings

        with settings.memo():                            # (0.10.9.1) the settings read once for the whole page
            return self._review()

    def _review(self) -> Response:
        from sqlalchemy import func, or_

        from superset import db

        from supagent.governed.gate import CONFIRMED
        from supagent.models import Facet, Link, Memory, Recipe, Route, Tag

        limit = min(max(_int(request.args.get("limit"), 50), 1), 500)
        # (0.10.1) a filter: a part, a repository, a document, a word: what the proposals name or where they were read
        q = " ".join(str(request.args.get("q") or "").split())[:200]
        like = f"%{q}%" if q else None
        hit_refs: list[str] = []
        if like:
            import sqlalchemy as _sa

            hit_refs = [f"facet:{i}" for (i,) in db.session.query(Facet.id).filter(
                or_(Facet.value.ilike(like), Facet.description.ilike(like),
                    _sa.cast(Facet.synonyms, _sa.String).ilike(like)))]
        mem_q = db.session.query(Memory).filter(Memory.scope.in_(("team", "group")), Memory.status == "proposed")
        if like:
            mem_q = mem_q.filter(Memory.text.ilike(like))
        memories = [{"id": m.id, "text": m.text, "kind": m.kind, "category": m.category, "source": m.source,
                     "created_at": m.created_at} for m in mem_q.order_by(Memory.id.desc()).limit(limit)]
        rec_q = db.session.query(Recipe).filter(Recipe.status == "helpful")
        if like:
            rec_q = rec_q.filter(or_(Recipe.question.ilike(like), Recipe.title.ilike(like)))
        from supagent.knowledge.paths import of_recipe, path_text

        recipes = [{"id": r.id, "question": r.question, "tool": r.tool, "target": r.target,
                    "query": (r.query or "")[:1500], "path": path_text(of_recipe(r)), "uses": r.uses,
                    "title": r.title, "description": r.description, "how": r.how or [], "tasks": r.tasks or [],
                    "summary_by": r.summary_by,
                    "created_at": r.created_at}
                   for r in rec_q.order_by(Recipe.id.desc()).limit(limit)]
        # (the AI-written descriptions of the data are not listed here: tens of thousands on a platform, nobody
        # approves them one by one; Data -> Browse shows them, to correct the ones that matter)
        val_q = db.session.query(Facet).filter(Facet.status == "proposed")
        if like:
            import sqlalchemy as _sa

            val_q = val_q.filter(or_(Facet.value.ilike(like), Facet.description.ilike(like), Facet.facet.ilike(like),
                                     _sa.cast(Facet.origins, _sa.String).ilike(like)))
        vals = val_q.order_by(Facet.facet, Facet.value).limit(limit).all()
        n_items = dict(db.session.query(Tag.facet_id, func.count(Tag.id)).filter(
            Tag.facet_id.in_([f.id for f in vals] or [-1])).group_by(Tag.facet_id).all())
        # what a proposed value is said to be part of (links proposed with it, approved with it), and the known
        # value the LLM thinks it names (a merge); the other proposed links are listed with the links below
        from supagent.knowledge.facets import part_of_map

        parts = part_of_map(("approved", "proposed"))
        rel_all: list[Any] = []
        named = {int(x) for f in vals
                 for x in list(parts.get(f.id, []))
                 + ([(f.suggested or {}).get("same_as")] if (f.suggested or {}).get("same_as") else [])
                 if str(x).isdigit()}
        others = {x.id: x for x in db.session.query(Facet).filter(Facet.id.in_(named or [-1]), Facet.status != "rejected")}

        def brief(ids: Any) -> list[dict]:
            return [{"id": others[i].id, "facet": others[i].facet, "value": others[i].value}
                    for i in (ids or []) if i in others]

        values = [{"id": f.id, "facet": f.facet, "value": f.value, "description": f.description,
                   "synonyms": list(f.synonyms or []), "items": n_items.get(f.id, 0), "parents": brief(parts.get(f.id)),
                   "source": f.source, "origins": list(f.origins or [])[:3],
                   "same_as": (brief([(f.suggested or {}).get("same_as")]) or [None])[0]} for f in vals]
        # the values the learning read in the data's category fields, per category: approved together in one click
        found = {c: int(n) for c, n in db.session.query(Facet.facet, func.count(Facet.id)).filter(
            Facet.status == "proposed", Facet.source == "data").group_by(Facet.facet)}
        same: dict[str, int] = {}                      # (0.10.9.2) other names of values people have, by category
        for c, sug in db.session.query(Facet.facet, Facet.suggested).filter(Facet.status == "proposed",
                                                                            Facet.suggested.isnot(None)):
            if isinstance(sug, dict) and sug.get("same_by") and str(sug.get("same_as") or "").isdigit():
                same[c] = same.get(c, 0) + 1
        relations: list[dict[str, Any]] = []          # (0.9.6: what a value is part of is a link, reviewed as one)
        tag_q = (db.session.query(Tag, Facet).join(Facet, Facet.id == Tag.facet_id)
                 .filter(Tag.status == "proposed", Facet.status == "approved"))
        if like:
            tag_q = tag_q.filter(or_(Facet.value.ilike(like), Tag.ref.ilike(like)))
        tag_rows = tag_q.order_by(Tag.confidence.desc(), Tag.id.desc()).limit(limit).all()
        link_q = db.session.query(Link).filter(Link.status == "proposed")
        if like:
            link_q = link_q.filter(or_(Link.evidence.ilike(like), Link.note.ilike(like), Link.detail.ilike(like),
                                       Link.kind.ilike(like), Link.a_ref.in_(hit_refs or ["-"]),
                                       Link.b_ref.in_(hit_refs or ["-"])))
        link_rows = link_q.order_by(Link.confidence.desc(), Link.id.desc()).limit(limit).all()
        route_q = db.session.query(Route).filter(Route.moa.isnot(None), Route.moa != "other",
                                                 Route.moa_followed.is_(True), Route.signal.in_(CONFIRMED),
                                                 or_(Route.moa_by.is_(None), Route.moa_by != "admin"))
        if like:
            route_q = route_q.filter(Route.question.ilike(like))
        route_rows = route_q.order_by(Route.id.desc()).limit(limit).all()
        titles = _ref_titles([t.ref for t, _f in tag_rows] + [x.a_ref for x in link_rows] + [x.b_ref for x in link_rows])
        tags = [{"id": t.id, "ref": t.ref, "title": titles.get(t.ref, t.ref), "facet": f.facet, "value": f.value,
                 "confidence": t.confidence} for t, f in tag_rows]
        from supagent.knowledge.sysmap import described

        links = [{"id": x.id, "a": x.a_ref, "a_title": titles.get(x.a_ref, x.a_ref), "b": x.b_ref,
                  "b_title": titles.get(x.b_ref, x.b_ref), "kind": x.kind, "confidence": x.confidence,
                  "label": described(x.note, x.kind), "both": bool(x.both_ways),
                  "note": x.note or "", "detail": x.detail or "", "evidence": x.evidence or "",
                  "parts": x.a_ref.startswith("facet:") and x.b_ref.startswith("facet:")}
                 for x in link_rows]
        routes = [{"id": r.id, "question": r.question, "route": r.moa, "by": r.moa_by, "signal": r.signal,
                   "at": r.signal_at} for r in route_rows]
        # links whose removal is proposed (by an editor, or by the learning: what they were read from is gone): in
        # use until someone who may remove links decides
        drop_q = db.session.query(Link).filter(Link.proposed_drop.isnot(None), Link.status == "approved")
        if like:
            drop_q = drop_q.filter(or_(Link.note.ilike(like), Link.proposed_drop.ilike(like),
                                       Link.a_ref.in_(hit_refs or ["-"]), Link.b_ref.in_(hit_refs or ["-"])))
        drop_rows = drop_q.order_by(Link.proposed_drop_at.desc(), Link.id.desc()).limit(limit).all()
        drop_titles = _ref_titles([x.a_ref for x in drop_rows] + [x.b_ref for x in drop_rows])
        from supagent.knowledge.sysmap import described

        removals = [{"id": x.id, "a_title": drop_titles.get(x.a_ref, x.a_ref), "b_title": drop_titles.get(x.b_ref, x.b_ref),
                     "kind": x.kind, "label": described(x.note, x.kind), "both": bool(x.both_ways), "note": x.note or "",
                     "why": x.proposed_drop, "at": x.proposed_drop_at, "source": x.source} for x in drop_rows]
        from supagent.knowledge.retire import waiting as retire_waiting

        retire, n_retire = retire_waiting(limit)         # parts that look retired: proposed, never done alone
        if q:
            retire = [x for x in retire if q.lower() in f"{x.get('value')} {x.get('facet')} {x.get('evidence')}".lower()]
            n_retire = len(retire)
        from supagent.knowledge.context import proposals as context_proposals

        pages = context_proposals()                      # Context pages changed, new or gone: a person validates
        if q:
            pages = [pg for pg in pages if q.lower() in str(pg.get("title") or "").lower()]
        try:                                             # (0.10.2) what would confuse the agent or the search
            from supagent.knowledge.lint import for_review as lint_warnings

            warns = lint_warnings()
        except Exception:  # pylint: disable=broad-except   (the review shows the rest)
            db.session.rollback()
            warns = []
        if q:
            warns = [w for w in warns if q.lower() in f"{w['subject']} {w['why']}".lower()]
        try:                                             # (0.10.2) where a category is in the data, from its values
            from supagent.knowledge.datafields import for_review as field_proposals

            fields = field_proposals()
        except Exception:  # pylint: disable=broad-except   (the review shows the rest)
            db.session.rollback()
            log.warning("supagent review: where the categories are in the data: not read", exc_info=True)
            fields = []
        if q:
            fields = [x for x in fields if q.lower() in f"{x['subject']} {x['why']}".lower()]
        counts = {"memory": mem_q.count(), "recipes": rec_q.count(),
                  "values": val_q.count(), "relations": len(rel_all), "tags": tag_q.count(), "links": link_q.count(),
                  "removals": drop_q.count(), "retire": n_retire, "routes": route_q.count(), "context": len(pages),
                  "warnings": len(warns), "fields": len(fields)}
        grafana: list = []                              # (0.10.10) alert rules drafted for Grafana, for an admin
        try:
            from supagent import grafana_rules

            grafana = grafana_rules.pending(limit) if _is_admin() else []
        except Exception:  # pylint: disable=broad-except   (no table yet: superset supagent init)
            db.session.rollback()
        counts["grafana"] = len(grafana)
        return _json({"memory": memories, "recipes": recipes, "values": values, "found": found, "same": same,
                      "retire": retire, "grafana": grafana,
                      "relations": relations, "tags": tags, "links": links, "removals": removals, "routes": routes,
                      "context": pages[:limit], "warnings": warns[:limit], "fields": fields[:limit], "counts": counts,
                      "can_delete": _can_delete(), "q": q,
                      "waiting": sum(counts[k] for k in ("memory", "recipes", "values", "relations", "tags", "links",
                                                         "removals", "retire", "context", "warnings", "fields",
                                                         "grafana"))})

    @expose("/api/review/refused", methods=("GET",))
    @has_access_api
    def review_refused(self) -> Response:
        """(0.11.4) What was refused before, kept out of the way (folded at the bottom of To review, read when
        opened, never counted as waiting): the values of the categories set aside (refused, removed, retired) and
        the links of the System map refused, the latest first; ?what=values|links (both: the first ones of each),
        ?q= words, ?offset=, ?limit=. Each says whether it can be added again (a value: no other in use with its
        name; a link: both its parts in use) and why not."""
        from sqlalchemy import or_

        from superset import db

        from supagent.knowledge.facets import editable
        from supagent.knowledge.sysmap import described
        from supagent.models import Facet, Link

        what = str(request.args.get("what") or "")
        limit = min(max(_int(request.args.get("limit"), 30), 1), 200)
        offset = max(_int(request.args.get("offset"), 0), 0)
        q = " ".join(str(request.args.get("q") or "").split())[:200]
        like = f"%{q}%" if q else None
        out: dict[str, Any] = {"q": q, "can_delete": _can_delete()}
        if what in ("", "values"):
            val_q = db.session.query(Facet).filter(Facet.status == "rejected", Facet.facet.in_(list(editable())))
            if like:
                val_q = val_q.filter(or_(Facet.value.ilike(like), Facet.description.ilike(like),
                                         Facet.facet.ilike(like)))
            rows = (val_q.order_by(Facet.reviewed_at.desc().nullslast(), Facet.id.desc())
                    .offset(offset).limit(limit).all())
            names = {(f.facet, f.value.lower()) for f in rows}
            in_use = {}
            if rows:
                for o in db.session.query(Facet).filter(Facet.status != "rejected",
                                                        Facet.facet.in_({c for c, _v in names})):
                    in_use.setdefault((o.facet, o.value.lower()), o)
            out["values"] = [{"id": f.id, "facet": f.facet, "value": f.value, "description": f.description or "",
                              "source": f.source, "by": f.reviewed_by or "", "at": f.reviewed_at,
                              "origins": list(f.origins or [])[:2],
                              "in_use": ({"id": in_use[(f.facet, f.value.lower())].id,
                                          "value": in_use[(f.facet, f.value.lower())].value}
                                         if (f.facet, f.value.lower()) in in_use else None)} for f in rows]
            out.setdefault("counts", {})["values"] = val_q.count()
        if what in ("", "links"):
            link_q = db.session.query(Link).filter(Link.status == "rejected", Link.a_ref.like("facet:%"),
                                                   Link.b_ref.like("facet:%"))
            if like:
                hits = [f"facet:{i}" for (i,) in db.session.query(Facet.id).filter(Facet.value.ilike(like))]
                link_q = link_q.filter(or_(Link.note.ilike(like), Link.detail.ilike(like), Link.evidence.ilike(like),
                                           Link.a_ref.in_(hits or ["-"]), Link.b_ref.in_(hits or ["-"])))
            rows = link_q.order_by(Link.id.desc()).offset(offset).limit(limit).all()
            ids = {int(r.split(":", 1)[1]) for x in rows for r in (x.a_ref, x.b_ref) if r.split(":", 1)[1].isdigit()}
            parts = {f.id: f for f in db.session.query(Facet).filter(Facet.id.in_(ids or [-1]))}

            def end(ref: str) -> dict[str, Any]:
                i = ref.split(":", 1)[1]
                f = parts.get(int(i)) if i.isdigit() else None
                return ({"id": f.id, "value": f.value, "facet": f.facet, "status": f.status} if f is not None
                        else {"id": None, "value": "(a value that no longer exists)", "facet": "", "status": "gone"})

            links = []
            for x in rows:
                a, b = end(x.a_ref), end(x.b_ref)
                why = next((f'"{e["value"]}" is not in use' + (" (refused)" if e["status"] == "rejected" else "")
                            for e in (a, b) if e["status"] != "approved"), "")
                links.append({"id": x.id, "a": a, "b": b, "kind": x.kind, "label": described(x.note, x.kind),
                              "note": x.note or "", "detail": x.detail or "", "evidence": (x.evidence or "")[:300],
                              "both": bool(x.both_ways), "source": x.source, "by": x.reviewed_by or "",
                              "at": x.created_at, "why_not": why})
            out["links"] = links
            out.setdefault("counts", {})["links"] = link_q.count()
        return _json(out)

    @expose("/api/grafana/<int:action_id>", methods=("POST",))
    @has_access_api
    def grafana_decide(self, action_id: int) -> Response:
        """(0.10.10) An admin's decision on an alert rule drafted for Grafana: {"decision": "approve"} creates it in
        Grafana (grafana.writes on) and reads it back; {"decision": "reject", "why": ...} keeps it rejected."""
        from supagent import grafana_rules

        from supagent import grafana as G

        if not _is_admin():
            return _json({"error": "only an admin decides on what is drafted for Grafana"}, 403)
        body = _body()
        try:
            if body.get("decision") == "approve":
                shown = str(body.get("spec_hash") or "")
                if not shown:
                    return _json({"error": "spec_hash: the draft's hash as To review showed it"}, 400)
                return _json(grafana_rules.approve(action_id, g.user.username, shown_hash=shown))
            if body.get("decision") == "reject":
                return _json(grafana_rules.reject(action_id, g.user.username, str(body.get("why") or "")))
        except grafana_rules.RuleError as ex:
            return _json({"error": str(ex)}, 400)
        except G.GrafanaError as ex:                     # Grafana or its MCP server did not answer: nothing written
            return _json({"error": f"Grafana: {ex}"}, 502)
        return _json({"error": "decision: approve or reject"}, 400)

    @expose("/api/fields/decide", methods=("POST",))
    @has_access_api
    def fields_decide(self) -> Response:
        """(0.10.2) A category read from a label or a field its values are in (categories.fields: an admin's), or the
        proposal set aside."""
        from superset import db

        from supagent.knowledge.datafields import decide

        body = _body()                                  # (0.11.0) a body that is no object: as an empty one
        read = bool(body.get("read"))
        if read and not _is_admin():
            return _json({"error": "your role may not change where a category is read from (Admin)"}, 403)
        try:
            return _json(decide(str(body.get("category") or ""), str(body.get("name") or ""), read, g.user.username))
        except (ValueError, KeyError) as ex:
            db.session.rollback()
            return _json({"error": str(ex)}, 400)

    @expose("/api/lint/dismiss", methods=("POST",))
    @has_access_api
    def lint_dismiss(self) -> Response:
        """(0.10.2) A warning of what would confuse the agent or the search, set aside by an approver."""
        from supagent.knowledge.lint import dismiss

        key = str(_body().get("key") or "").strip()
        if not key:
            return _json({"error": "no key"}, 400)
        dismiss(key)
        return _json({"ok": True})

    @expose("/api/facets", methods=("GET",))
    @has_access_api
    def facets(self) -> Response:
        """The categories (?facet=, ?status=, ?q=), each value with its number of items and a few of them."""
        from sqlalchemy import func

        from superset import db

        from supagent.models import Facet, Tag

        q = db.session.query(Facet).filter(Facet.status != "rejected")
        if request.args.get("facet"):
            q = q.filter(Facet.facet == request.args["facet"])
        if request.args.get("status"):
            q = q.filter(Facet.status == request.args["status"])
        if request.args.get("brief"):
            # the choices of what a value can be part of: the names only, every category, the wider ones first.
            # ?q= the words typed (in the name or in another name of the value: the names that start with them
            # first), ?limit= how many are listed (the page shows the first ones and says how many more)
            from supagent.knowledge.facets import editable

            place = {c: i for i, c in enumerate(editable())}
            text = " ".join(str(request.args.get("q") or "").lower().split())[:100]
            found = []
            for i, c, v, status, syn in q.with_entities(Facet.id, Facet.facet, Facet.value, Facet.status, Facet.synonyms):
                if c not in place:
                    continue
                if text and text not in v.lower() and not any(text in str(x).lower() for x in (syn or [])):
                    continue
                found.append((i, c, v, status))
            found.sort(key=lambda r: (bool(text) and not r[2].lower().startswith(text), place[r[1]], r[2].lower()))
            limit = min(max(_int(request.args.get("limit"), BRIEF_VALUES), 1), BRIEF_VALUES)
            return _json({"facets": [{"id": i, "facet": c, "value": v, "status": st} for i, c, v, st in found[:limit]],
                          "capped": len(found) > limit, "total": len(found)})
        if request.args.get("q"):
            q = q.filter(Facet.value.ilike(f"%{request.args['q'][:100]}%"))
        rows = q.order_by(Facet.facet, Facet.value).limit(1000).all()
        ids = [f.id for f in rows] or [-1]
        n_items = dict(db.session.query(Tag.facet_id, func.count(Tag.id)).filter(
            Tag.facet_id.in_(ids), Tag.status == "approved").group_by(Tag.facet_id).all())
        rn = func.row_number().over(partition_by=Tag.facet_id, order_by=Tag.id).label("rn")
        sub = (db.session.query(Tag.facet_id.label("fid"), Tag.ref.label("ref"), rn)
               .filter(Tag.facet_id.in_(ids), Tag.status == "approved").subquery())
        some: dict[int, list[str]] = {}
        for fid, ref in db.session.query(sub.c.fid, sub.c.ref).filter(sub.c.rn <= 5):
            some.setdefault(fid, []).append(ref)
        titles = _ref_titles([r for refs in some.values() for r in refs])
        from supagent.knowledge.facets import part_of_map

        parts = part_of_map(("approved",))
        wanted = {int(x) for f in rows for x in parts.get(f.id, [])}
        names = {x.id: x for x in db.session.query(Facet).filter(Facet.id.in_(wanted or [-1]),
                                                                 Facet.status != "rejected")}
        out = [{"id": f.id, "facet": f.facet, "value": f.value, "status": f.status, "source": f.source,
                "description": f.description, "synonyms": f.synonyms or [], "items": n_items.get(f.id, 0),
                "examples": [titles.get(r, r) for r in some.get(f.id, [])], "origins": f.origins or [],
                "parents": [{"id": names[i].id, "facet": names[i].facet, "value": names[i].value}
                            for i in parts.get(f.id, []) if i in names]} for f in rows]
        order = {"aspect": 0, "subject": 1, "application": 2, "component": 3}
        out.sort(key=lambda x: (order.get(x["facet"], 9), x["status"] != "proposed", -x["items"], x["value"].lower()))
        return _json({"facets": out})

    @expose("/api/facets", methods=("POST",))
    @has_access_api
    def add_facet(self) -> Response:
        """A value an admin adds by hand to a category (subject, application, component): used at once. One that
        exists already in that category is said so (a retired one is used again, with what was written)."""
        import datetime as dt

        from superset import db

        from supagent.knowledge.facets import editable
        from supagent.knowledge.freshness import touch
        from supagent.models import Facet

        body = _body()
        facet = str(body.get("facet") or "").strip()
        value = " ".join(str(body.get("value") or "").split())[:128]
        if facet not in editable():
            return _json({"error": "choose the category: " + ", ".join(editable())}, 400)
        if not value:
            return _json({"error": "write the value"}, 400)
        f = (db.session.query(Facet).filter(Facet.facet == facet, sa.func.lower(Facet.value) == sa.func.lower(value))
             .first())                                  # (0.11.0) the same name, not a pattern ("db_01" is no "db101")
        if f is not None and f.status != "rejected":
            return _json({"error": f'"{f.value}" is already a value of this category', "id": f.id}, 409)
        if f is None:
            f = Facet(facet=facet, value=value)
            db.session.add(f)
        f.value, f.status, f.source = value, "approved", "admin"
        db.session.flush()
        if "parents" in body:
            from supagent.knowledge.facets import set_parts

            set_parts(f.id, body.get("parents"), g.user.username)
        f.description = str(body.get("description") or "").strip() or None
        syn = body.get("synonyms")
        f.synonyms = [x.strip() for x in (syn if isinstance(syn, list) else str(syn or "").split(",")) if x.strip()]
        f.reviewed_by, f.reviewed_at = g.user.username, dt.datetime.utcnow()
        db.session.commit()
        touch()
        db.session.commit()
        return _json({"id": f.id, "facet": f.facet, "value": f.value, "status": f.status})

    @expose("/api/facets/merge-same", methods=("POST",))
    @has_access_api
    def merge_same(self) -> Response:
        """(0.10.9.2) To review's "Merge them": every waiting proposal the learning found to be another name of a
        value people have ({"facet"}: of one category), merged into it (its names kept as that value's other
        names, its items and links moved)."""
        if not _can_delete():
            return _json({"error": "your role may not merge values (Admin)"}, 403)
        from supagent.knowledge.consolidate import merge_suggested
        from supagent.knowledge.freshness import touch

        n = merge_suggested(g.user.username, str(_body().get("facet") or "") or None)
        touch()
        from superset import db

        db.session.commit()
        return _json({"merged": n})

    @expose("/api/facets/approve-found", methods=("POST",))
    @has_access_api
    def approve_found(self) -> Response:
        """{"facet": "server"}: every value of that category the learning read in the data and that waits is
        approved (one click for a category read from a field: its servers, its applications)."""
        import datetime as dt

        from superset import db

        from supagent.knowledge.facets import CONFIDENT, editable, review_all
        from supagent.knowledge.freshness import touch
        from supagent.models import Facet, Tag

        facet = str(_body().get("facet") or "").strip().lower()
        if facet not in editable():
            return _json({"error": "choose the category: " + ", ".join(editable())}, 400)
        rows = db.session.query(Facet).filter(Facet.facet == facet, Facet.status == "proposed",
                                              Facet.source == "data").all()
        now = dt.datetime.utcnow()
        for f in rows:
            f.status, f.reviewed_by, f.reviewed_at = "approved", g.user.username, now
        if rows and not review_all():                 # their confident tags are used at once
            ids = [f.id for f in rows]
            for i in range(0, len(ids), 500):
                db.session.query(Tag).filter(Tag.facet_id.in_(ids[i:i + 500]), Tag.status == "proposed",
                                             Tag.confidence >= CONFIDENT).update({Tag.status: "approved"},
                                                                                 synchronize_session=False)
        db.session.commit()
        if rows:
            touch()
            db.session.commit()
        return _json({"approved": len(rows), "facet": facet})

    @expose("/api/facets/categories", methods=("GET", "POST"))
    @has_access_api
    def facet_categories(self) -> Response:
        """The categories: subject, application, component and the deployment's own, each with the fields its
        values are read from (categories.fields) and what it holds (values, items, "part of", interactions).
        POST {"name": "server", "fields": "^(host|node|server)$"} adds or changes one (the settings
        categories.custom and categories.fields); with "rename": "host", one of the deployment's own takes another
        name (its values follow); with "remove": true it goes with its values and everything that names them (the
        page asks first)."""
        from supagent import settings
        from supagent.knowledge.facets import BUILTIN, NAME_OK, categories_info, remove_category, rename_category

        removed = None
        if request.method == "POST":
            if not _can_edit():
                return _json({"error": "your role may not change the categories"}, 403)
            body = _body()
            name = " ".join(str(body.get("name") or "").lower().split())
            if not NAME_OK.match(name) or name == "aspect":
                return _json({"error": "a name of 2 to 24 letters, digits, spaces or _ (not aspect)"}, 400)
            if body.get("remove") and not _can_delete():
                return _json({"error": "your role may not remove a category (AI Admin)"}, 403)
            if body.get("remove"):
                try:
                    removed = remove_category(name, g.user.username)
                except ValueError as ex:
                    return _json({"error": str(ex)}, 400)
                return _json({"removed": removed, "categories": categories_info()})
            rx = str(body.get("fields") or "").strip()
            if rx:
                try:
                    re.compile(rx)
                except re.error as ex:
                    return _json({"error": f"the field names pattern is not a regular expression: {ex}"}, 400)
            if str(body.get("rename") or "").strip():
                try:
                    name = rename_category(name, str(body["rename"]), g.user.username)
                except ValueError as ex:
                    return _json({"error": str(ex)}, 400)
            if "about" in body:                       # what the category is, in a sentence
                from supagent.knowledge.facets import editable, set_about

                if name in editable():
                    set_about(name, str(body.get("about") or ""), g.user.username)
            if name not in BUILTIN and name not in [str(x).lower() for x in settings.get("categories.custom") or []]:
                settings.set_value("categories.custom", list(settings.get("categories.custom") or []) + [name],
                                   by=g.user.username)
            fields = dict(settings.get("categories.fields") or {})
            if rx:
                fields[name] = rx
            elif "fields" in body:
                fields.pop(name, None)
            settings.set_value("categories.fields", fields, by=g.user.username)
            if "inside" in body:                      # the category it is drawn inside on the System map
                from supagent.knowledge.facets import set_inside

                try:
                    set_inside(name, str(body.get("inside") or ""), g.user.username)
                except ValueError as ex:
                    return _json({"error": str(ex), "categories": categories_info()}, 400)
        return _json({"categories": categories_info()})

    @expose("/api/facets/map", methods=("GET",))
    @has_access_api
    def facet_map(self) -> Response:
        """The system picture: the approved values, what each is part of, the items about each that exist now."""
        from supagent.knowledge.facets import system_map

        return _json({"values": system_map()})

    @expose("/api/facets/<int:fid>", methods=("POST",))
    @has_access_api
    def set_facet(self, fid: int) -> Response:
        """Approve, reject, rename, describe a value, move it to another category ({"facet": ...}: merged with
        the value of the same name there, if any), or merge it into another (its items move there)."""
        import datetime as dt

        from superset import db

        from supagent.knowledge.facets import approve_value, editable, merge_value, reject_value
        from supagent.knowledge.freshness import touch
        from supagent.models import Facet

        f = db.session.get(Facet, fid)
        if f is None:
            abort(404)
        body = _body()
        if (body.get("merge_into") or (body.get("status") == "rejected" and f.status == "approved")
                or (body.get("retire") is True)) and not _can_delete():
            return _json({"error": "your role may not remove an approved value (AI Admin)"}, 403)
        if "retire" in body:                           # the answer to a proposed retirement: retire it, or keep it
            from supagent.knowledge.retire import decide

            status = decide(f, bool(body.get("retire")), g.user.username)
            db.session.commit()
            touch()
            db.session.commit()
            return _json({"id": f.id, "status": status})
        if body.get("merge_into"):
            to = db.session.get(Facet, _int(body.get("merge_into"), 0))
            if to is None or to.facet != f.facet or to.id == f.id:
                return _json({"error": "merge into another value of the same category"}, 400)
            merge_value(f, to)
            db.session.commit()
            touch()
            db.session.commit()
            return _json({"merged_into": to.id})
        if f.status == "rejected" and body.get("status") in ("approved", "proposed"):   # (0.11.4) added again
            same = (db.session.query(Facet).filter(Facet.facet == f.facet, Facet.id != f.id, Facet.status != "rejected",
                                                   sa.func.lower(Facet.value) == sa.func.lower(f.value)).first())
            if same is not None:
                return _json({"error": f'"{same.value}" is a value of {f.facet} in use already', "id": same.id}, 409)
        new_facet = str(body.get("facet") or "").strip().lower() or f.facet
        if new_facet != f.facet and (f.facet not in editable() or new_facet not in editable()):
            return _json({"error": "the aspect (functional, technical) is fixed; a value moves between "
                                   + ", ".join(editable())}, 400)
        name = " ".join(str(body.get("value") or "").split())[:128] or f.value
        if new_facet != f.facet or name.lower() != f.value.lower():
            there = (db.session.query(Facet).filter(Facet.facet == new_facet,
                                                    sa.func.lower(Facet.value) == sa.func.lower(name),   # (0.11.0) not a
                                                    Facet.id != f.id).first())                  # pattern
            if there is not None and there.status != "rejected" and not _can_delete():
                return _json({"error": f'"{there.value}" exists already: merging into it takes a role that may '
                                       "delete"}, 403)          # (0.11.0) as merge_into
            if there is not None:                    # that value exists there already: one value, its items together
                if there.status == "rejected":
                    there.status = f.status
                if "parents" in body:                 # what the admin chose with the change: its parts go along
                    from supagent.knowledge.facets import set_parts

                    set_parts(f.id, [p for p in (body.get("parents") or []) if str(p) != str(there.id)],
                              g.user.username)
                merge_value(f, there)
                if body.get("status") == "approved" and there.status != "approved":
                    approve_value(there, g.user.username)   # "Save and approve" on a value that names an existing proposal
                if str(body.get("description") or "").strip() and not there.description:
                    there.description = str(body["description"]).strip()
                syn = body.get("synonyms")
                more = [x.strip() for x in (syn if isinstance(syn, list) else str(syn or "").split(",")) if x.strip()]
                if more:
                    there.synonyms = sorted(set(there.synonyms or []) | {x for x in more if x.lower() != there.value.lower()})
                there.reviewed_by, there.reviewed_at = g.user.username, dt.datetime.utcnow()
                db.session.commit()
                touch()
                db.session.commit()
                return _json({"merged_into": there.id, "facet": there.facet, "value": there.value,
                              "status": there.status})
        f.facet = new_facet
        if body.get("status") in ("approved", "proposed", "rejected"):
            if body["status"] == "approved":
                approve_value(f, g.user.username)
            elif body["status"] == "rejected":
                reject_value(f, g.user.username)      # (0.10.7) its links and items, waiting in To review too
            else:
                f.status = body["status"]
        if str(body.get("value") or "").strip():
            f.value = name
        if "description" in body:
            f.description = str(body.get("description") or "").strip() or None
        if "synonyms" in body:
            syn = body.get("synonyms")
            f.synonyms = [x.strip() for x in (syn if isinstance(syn, list) else str(syn or "").split(",")) if x.strip()]
        parts: list[int] = []
        if "parents" in body:                          # the values it is part of (a component of two applications):
            from supagent.knowledge.facets import set_parts   # links of kind part_of

            parts = set_parts(f.id, body.get("parents"), g.user.username)
        f.reviewed_by, f.reviewed_at = g.user.username, dt.datetime.utcnow()
        db.session.commit()
        touch()
        db.session.commit()
        if "parents" not in body:
            from supagent.knowledge.facets import part_of_map

            parts = part_of_map(("approved",)).get(f.id, [])
        return _json({"id": f.id, "status": f.status, "value": f.value, "facet": f.facet, "parents": parts})

    @expose("/api/tags/<int:tid>", methods=("POST",))
    @has_access_api
    def set_tag(self, tid: int) -> Response:
        from superset import db

        from supagent.knowledge.freshness import touch
        from supagent.models import Tag

        t = db.session.get(Tag, tid)
        if t is None:
            abort(404)
        if str(_body().get("facet_id") or "").isdigit():  # changed: another value (approved with it)
            from supagent.models import Facet

            to = db.session.get(Facet, int(_body()["facet_id"]))
            if to is None or to.status == "rejected":
                return _json({"error": "choose a value that is in use"}, 400)
            other = db.session.query(Tag).filter(Tag.ref == t.ref, Tag.facet_id == to.id, Tag.id != t.id).first()
            if other is not None:                      # the item has that one already: this one goes
                other.status, other.reviewed_by = "approved", g.user.username
                db.session.delete(t)
                db.session.commit()
                touch()
                db.session.commit()
                return _json({"id": other.id, "status": other.status, "facet_id": to.id})
            t.facet_id, t.source = to.id, "admin"
            t.status, t.reviewed_by = "approved", g.user.username
            db.session.commit()
            touch()
            db.session.commit()
            return _json({"id": t.id, "status": t.status, "facet_id": to.id})
        if _body().get("status") in ("approved", "rejected"):
            from supagent.knowledge.facets import after_decisions, decide_tag

            decide_tag(t, _body()["status"] == "approved", g.user.username)
            after_decisions()
        return _json({"id": t.id, "status": t.status})

    @expose("/api/links/<int:lid>", methods=("POST",))
    @has_access_api
    def set_link(self, lid: int) -> Response:
        from superset import db

        from supagent.knowledge.facets import after_decisions, decide_link
        from supagent.models import Link

        x = db.session.get(Link, lid)
        if x is None:
            abort(404)
        body = _body()
        if x.status == "approved" and body.get("status") == "rejected" and not _can_delete():
            return _json({"error": "your role may not remove an approved link"}, 403)   # (0.11.0) a removal
        if x.status == "rejected" and body.get("status") in ("approved", "proposed"):   # (0.11.4) added again, from
            from supagent.models import Facet                                            # what was refused before:
                                                                                         # both its parts in use
            for ref in (x.a_ref, x.b_ref):
                i = ref.split(":", 1)[1] if ref.startswith("facet:") else ""
                f = db.session.get(Facet, int(i)) if i.isdigit() else None
                if ref.startswith("facet:") and (f is None or f.status != "approved"):
                    return _json({"error": (f'"{f.value}" is not in use: add it again first' if f is not None
                                            else "one of its parts no longer exists")}, 409)
        edited = False
        if body.get("kind") or body.get("reverse"):    # (0.10.6) corrected in To review: its kind, its direction
            from supagent.knowledge.sysmap import INTERACTIONS

            kind = str(body.get("kind") or x.kind)
            if kind != x.kind and kind not in INTERACTIONS:
                return _json({"error": "kind: " + ", ".join(INTERACTIONS)}, 400)
            a_ref, b_ref = (x.b_ref, x.a_ref) if body.get("reverse") else (x.a_ref, x.b_ref)
            if db.session.query(Link.id).filter(Link.a_ref == a_ref, Link.b_ref == b_ref, Link.kind == kind,
                                                Link.id != x.id).first() is not None:
                return _json({"error": "this link is on the map already (or was rejected): reject this one"}, 409)
            x.kind, x.a_ref, x.b_ref = kind, a_ref, b_ref
            x.explained_by = g.user.username            # (0.11.0) a person's correction: the learning keeps it
            edited = True
        if "note" in body or "detail" in body:          # the explanations, corrected by the admin who approves
            for key, size in (("note", 500), ("detail", 2000)):
                if key in body:
                    setattr(x, key, str(body.get(key) or "").strip()[:size] or None)
            x.explained_by = g.user.username
        wanted = ("approved", "rejected", "proposed") if x.status == "rejected" else ("approved", "rejected")
        if body.get("status") in wanted or "note" in body or "detail" in body or edited:
            if body.get("status") in ("approved", "rejected"):
                decide_link(x, body["status"] == "approved", g.user.username)
            elif body.get("status") in wanted:        # (0.11.4) a refused one proposed again: back in To review
                x.status, x.reviewed_by = body["status"], g.user.username
            if x.a_ref.startswith("facet:"):           # an interaction of the System map: the map and the agent follow
                after_decisions()
            else:
                db.session.commit()
        return _json({"id": x.id, "status": x.status, "note": x.note or "", "detail": x.detail or "", "kind": x.kind,
                      "a": x.a_ref, "b": x.b_ref})

    @expose("/api/routes/<int:rid>", methods=("POST",))
    @has_access_api
    def set_route(self, rid: int) -> Response:
        """A learned route: an admin keeps or corrects it ({"route": ...}: then it decides alone for the same
        question) or removes it ({"remove": true}: it no longer teaches)."""
        import datetime as dt

        from superset import db

        from supagent.governed.gate import CONFIRMED
        from supagent.models import Route
        from supagent.router import ROUTES

        r = db.session.get(Route, rid)
        if r is None:
            abort(404)
        body = _body()
        if body.get("remove"):
            r.moa_followed = False
        elif body.get("route") in ROUTES:              # right as it is, or corrected: an admin's example now
            r.moa, r.moa_by, r.moa_followed = body["route"], "admin", True
            if r.signal not in CONFIRMED:                # the answer's own signal is kept (the route was judged)
                r.signal, r.signal_at = "confirmed", dt.datetime.utcnow()
        else:
            return _json({"error": "route or remove"}, 400)
        db.session.commit()
        return _json({"id": r.id, "route": r.moa, "followed": r.moa_followed, "signal": r.signal})

    @expose("/api/context/proposals", methods=("GET",))
    @has_access_api
    def context_proposals(self) -> Response:
        """The Context pages whose change (or removal) the agent proposes, and the new pages nobody reviewed yet."""
        from supagent.knowledge.context import proposals

        return _json({"pages": proposals(), "can_delete": _can_delete()})

    @expose("/api/context/<int:page_id>/diff", methods=("POST",))
    @has_access_api
    def context_diff(self, page_id: int) -> Response:
        """The page shown against a text ({"content": ...}: the proposal as being edited), line by line and word by
        word, for the side-by-side view of To review."""
        from superset import db

        from supagent.knowledge.context import diff_rows
        from supagent.models import ContextPage

        from supagent.knowledge.context import hidden_from_user

        p = db.session.get(ContextPage, page_id)
        if p is None or hidden_from_user(p):
            abort(404)
        new = _body().get("content")
        if not isinstance(new, str) or len(new) > 200_000:
            return _json({"error": "content: the text of the page (200,000 characters at most)"}, 400)
        return _json({"diff": diff_rows(p.content or "", new)})

    @expose("/api/context/<int:page_id>/review", methods=("POST",))
    @has_access_api
    def context_review(self, page_id: int) -> Response:
        """approve | reject the agent's proposal for a page (a removal approved: an admin's, as any deletion)."""
        from superset import db

        from supagent.knowledge.context import hidden_from_user, review
        from supagent.models import ContextPage

        action = str(_body().get("action") or "")
        p = db.session.get(ContextPage, page_id)
        if p is not None and hidden_from_user(p):
            abort(404)                                   # (0.10.10) a Grafana page, not for this user's roles
        if p is not None and p.proposed_drop and action == "approve" and not _can_delete():
            return _json({"error": "removing a page is an admin's (AI Admin)"}, 403)
        body = _body()
        try:
            out = review(page_id, action, g.user.username,
                         content=str(body["content"]) if isinstance(body.get("content"), str) else None)
        except ValueError as ex:
            return _json({"error": str(ex)}, 400)
        _sync_chunks("context:")
        return _json(out)

    @expose("/api/apply", methods=("GET",))
    @has_access_api
    def apply_status(self) -> Response:
        from supagent.knowledge.apply import status

        return _json(status())

    @expose("/api/status", methods=("GET",))
    @has_access_api
    def status(self) -> Response:
        from superset import db
        from superset.extensions import celery_app

        from supagent import __version__
        from supagent.models import Meta
        from supagent.tasks import BEAT_KEY, workers_alive

        try:
            import fastmcp  # noqa: F401
            import superset.mcp_service  # noqa: F401

            mcp = True
        except Exception:  # pylint: disable=broad-except
            mcp = False
        from supagent.models import Run

        row = db.session.get(Meta, "schema_version")
        last = (db.session.query(Run).filter(Run.reason == "schedule").order_by(Run.id.desc()).first())
        from supagent import settings
        from supagent.workers import live_workers

        return _json({"version": __version__, "schema_version": row.value if row else None,
                      "celery_workers": workers_alive(), "workers": len(live_workers(fresh=True)),
                      "executor": settings.get("agent.executor"), "superset_mcp": mcp,
                      "daily_tick_scheduled": BEAT_KEY in (celery_app.conf.beat_schedule or {}),
                      "last_scheduled_run": last.started_at if last else None,
                      "last_scheduled_status": last.status if last else None})
