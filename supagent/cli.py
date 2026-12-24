"""`superset supagent ...`: installation, settings, learning, tests from the command line.

    superset supagent init                      tables, permissions, role "AI Agent"
    superset supagent settings                  show the settings (secrets: only whether set)
    superset supagent settings --set llm.auth=middleware --set llm.middleware.token_url=https://...
    superset supagent test-llm                  token (middleware), model, one short answer
    superset supagent learn [--database NAME]   learn now (what the daily run does)
    superset supagent import-catalog catalog.yaml
    superset supagent knowledge [--changes 7]   what is learned, per database
    superset supagent describe "failed jobs"    what the agent reads for these words
    superset supagent ask "question" --user alice
    superset supagent grant alice bob           give users the role "AI Agent"
    superset supagent mcp --port 5009           the tools as an MCP service for other agents
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import zipfile
from typing import Any

import click
from flask.cli import with_appcontext

ROLE = "AI Agent"                       # the role of earlier versions: kept as it is (chat and the dictionary read)
ADMIN_ROLE, EDITOR_ROLE, VIEWER_ROLE = "AI Admin", "AI Editor", "AI Viewer"
# a Superset permission that changes something (a Viewer has none of them; Gamma, which it is made from, may create
# charts and dashboards); favorites are a user's own
WRITE_LIKE = re.compile(r"write|add|edit|delete|post|put|save|copy|overwrite|import|upload|update|warm|grant|"
                        r"set_embedded|tag", re.I)
FAVORITE = re.compile(r"favorite", re.I)
DATA_ALL = ("all_datasource_access", "all_database_access")


class Commands(click.Group):
    """What supagent itself refuses (no store, no service user, a wrong catalog...) is one line, not a stack of code."""

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except Exception as ex:  # pylint: disable=broad-except
            if type(ex).__module__.split(".")[0] == "supagent":
                raise click.ClickException(str(ex) or type(ex).__name__) from ex
            raise


@click.group(cls=Commands, help="supagent: the AI agent inside Superset")
def supagent() -> None:
    pass


def _role_permissions() -> list[tuple[str, str]]:
    from supagent import MENU_ITEMS, SETTINGS_CATEGORY
    from supagent.views import ChatView, KnowledgeView

    return [("can_read", ChatView.class_permission_name), ("can_write", ChatView.class_permission_name),
            ("can_share", ChatView.class_permission_name),
            ("can_read", KnowledgeView.class_permission_name), ("menu_access", MENU_ITEMS["chat"]),
            ("menu_access", SETTINGS_CATEGORY), ("menu_access", MENU_ITEMS["dictionary"])]


def _agent_permissions(kind: str) -> list[tuple[str, str]]:
    """supagent's own permissions of a role: viewer (chat, the dictionary read), editor (+ the knowledge read and
    written), admin (+ deleted, and the settings)."""
    from supagent import MENU_ITEMS
    from supagent.views import ADMIN_VIEW

    from supagent.views import ChatView, KnowledgeView

    out = [p for p in _role_permissions() if not (kind == "viewer" and p == ("can_share", ChatView.class_permission_name))]
    if kind in ("editor", "admin"):                  # (the dictionary's own writes check edit and delete in code)
        out += [("can_read", ADMIN_VIEW), ("can_edit", ADMIN_VIEW), ("can_write", KnowledgeView.class_permission_name)]
    if kind == "admin":
        out += [("can_write", ADMIN_VIEW), ("can_delete", ADMIN_VIEW), ("menu_access", MENU_ITEMS["admin"])]
    return out


def _superset_permissions(kind: str, viewer_data: bool) -> list[Any]:
    """Superset's permissions of a role, taken from its own roles as they are now: admin = Admin; editor = Alpha and
    sql_lab without deleting (Superset's can_write on a chart or a dashboard also deletes the ones a user owns: that
    one stays); viewer = Gamma without any permission that changes something, and the data only with
    --viewer-data all."""
    from superset.extensions import security_manager as sm

    def of(name: str) -> list[Any]:
        role = sm.find_role(name)
        return list(role.permissions) if role is not None else []

    if kind == "admin":
        return of("Admin")
    if kind == "editor":
        return [p for p in of("Alpha") + of("sql_lab")
                if "delete" not in p.permission.name.lower()]
    out = [p for p in of("Gamma") if not WRITE_LIKE.search(p.permission.name) or FAVORITE.search(p.permission.name)]
    if viewer_data:
        out += [p for p in (sm.find_permission_view_menu(n, n) for n in DATA_ALL) if p is not None]
    return out


def ensure_roles(viewer_data: bool = False) -> dict[str, list[str]]:
    """The three roles (0.9.6), created or completed (never a permission taken away: an admin's additions stay), and
    the knowledge edited and deleted for any role that had supagent's settings. Returns what each role got."""
    from superset.extensions import db, security_manager as sm

    from supagent.views import ADMIN_VIEW

    added: dict[str, list[str]] = {}
    for name, kind in ((ADMIN_ROLE, "admin"), (EDITOR_ROLE, "editor"), (VIEWER_ROLE, "viewer")):
        role = sm.find_role(name) or sm.add_role(name)
        have = set(role.permissions)
        new = []
        for perm, view in _agent_permissions(kind):
            pvm = sm.find_permission_view_menu(perm, view) or sm.add_permission_view_menu(perm, view)
            if pvm not in have:
                new.append(pvm)
        new += [p for p in _superset_permissions(kind, viewer_data) if p not in have and p not in new]
        for pvm in new:
            sm.add_permission_role(role, pvm)
        added[name] = [f"{p.permission.name} on {p.view_menu.name}" for p in new]
    # a role that had supagent's settings (can write on AIAgentAdmin) keeps editing and deleting the knowledge
    writes = sm.find_permission_view_menu("can_write", ADMIN_VIEW)
    for role in db.session.query(sm.role_model).all():
        if role.name in (ADMIN_ROLE, EDITOR_ROLE, VIEWER_ROLE, "Admin") or writes is None or writes not in role.permissions:
            continue
        for perm in ("can_read", "can_edit", "can_delete"):
            pvm = sm.find_permission_view_menu(perm, ADMIN_VIEW) or sm.add_permission_view_menu(perm, ADMIN_VIEW)
            if pvm not in role.permissions:
                sm.add_permission_role(role, pvm)
                added.setdefault(role.name, []).append(f"{perm} on {ADMIN_VIEW}")
    db.session.commit()
    return added


@supagent.command(help="Create or upgrade the tables, the permissions and the roles AI Admin, AI Editor, AI Viewer")
@click.option("--viewer-data", type=click.Choice(["none", "all"]), default="none", show_default=True,
              help="all: the role AI Viewer reads every database and dataset (all_datasource_access); none: give its "
                   "users their databases' access as Superset does (a role or a group per team)")
@with_appcontext
def init(viewer_data: str = "none") -> None:
    from superset.extensions import appbuilder, db, security_manager

    from supagent.models import create_or_upgrade

    before, after = create_or_upgrade()
    click.echo(f"tables: schema version {before} -> {after}")
    from supagent.models import store_kinds

    try:
        renamed = store_kinds()
        if renamed:
            click.echo(f"knowledge store: {renamed} pieces of the catalog's notes are guides now")
    except Exception as ex:  # pylint: disable=broad-except   (the hourly sync and a rebuild fix the store too)
        click.echo(f"knowledge store: the guides' kind not changed ({type(ex).__name__}: {str(ex)[:200]}); "
                   "superset supagent store rebuild does it")
    from supagent.knowledge.memory import merge_duplicates

    merged = merge_duplicates()
    if merged:
        click.echo(f"memory: {merged} copies of the same memory removed (one of each kept)")
    from supagent.models import Recipe

    auto = db.session.query(Recipe).filter(Recipe.status == "auto").count()
    if auto:
        click.echo(f"learned answers: {auto} were saved automatically by an older version; they are no longer "
                   "listed nor used (learned answers now come from Helpful). To delete them: "
                   "superset supagent remove-auto-learned")
    from supagent.knowledge.catalog import migrate_document

    moved = migrate_document()
    if moved:
        click.echo(f"catalog: the single document split into entries ({moved}); the document is kept as a backup")
    from supagent import settings
    from supagent.roles import simple

    if viewer_data == "all":                             # kept for the role sync (roles.simple: Viewer)
        settings.set_value("roles.viewer_data", "all")
    appbuilder.add_permissions(update_perms=True)        # the views' permissions (FAB)
    security_manager.sync_role_definitions()             # Admin gets them; Gamma does not (admin-only)
    if simple():                                         # (0.9.6.6) Admin, Editor, Viewer only: made by the sync
        db.session.commit()
        click.echo("roles: Admin = everything; Editor = charts, dashboards, datasets explored, SQL Lab, the knowledge "
                   "written, no settings and no deletion; Viewer = read and chat, nothing changed; the data: "
                   + ("every database (roles.viewer_data all)" if settings.get("roles.viewer_data") == "all"
                      else "none given here (a role or a group per team)") + " (superset supagent roles --undo: back "
                   "to Alpha, Gamma and the AI roles)")
        _init_store()
        click.echo("Next: give users their role (superset supagent grant <user> --role viewer|editor|admin), set the "
                   "LLM, then superset supagent learn. At any time, superset supagent check says what works, what is "
                   "missing and what to do.")
        return
    role = security_manager.find_role(ROLE) or security_manager.add_role(ROLE)
    added = []
    for perm, view in _role_permissions():
        pvm = security_manager.find_permission_view_menu(perm, view)
        if pvm is None:
            pvm = security_manager.add_permission_view_menu(perm, view)
        if pvm not in role.permissions:
            security_manager.add_permission_role(role, pvm)
            added.append(f"{perm} on {view}")
    db.session.commit()
    click.echo(f"role {ROLE!r} (earlier versions; kept): " + (", ".join(added) if added else "up to date"))
    for name, got in ensure_roles(viewer_data == "all").items():
        click.echo(f"role {name!r}: " + (f"{len(got)} permissions added" if got else "up to date"))
    # what the role really has, not what was asked this time: a permission given by an earlier init is never taken away
    role = security_manager.find_role(VIEWER_ROLE)
    wide = sorted({p.permission.name for p in role.permissions if p.permission.name in DATA_ALL}) if role else []
    data = ("every database (--viewer-data all)" if viewer_data == "all" else
            f"EVERY DATABASE, given before and kept (to take it back: remove {' and '.join(wide)} from the role {VIEWER_ROLE} in "
            "Superset's list of roles, then superset supagent settings --unset roles.viewer_data)" if wide else
            "none given here (--viewer-data all, or a group per team)")
    click.echo(f"roles: {ADMIN_ROLE} = everything (Superset's Admin and supagent's settings); {EDITOR_ROLE} = charts, "
               f"dashboards, datasets explored, SQL Lab, the knowledge written, no settings and no deletion (Superset's "
               f"own write on a chart or a dashboard also deletes the ones the user owns); {VIEWER_ROLE} = read and "
               f"chat, nothing changed; the data: {data}")
    _init_store()
    click.echo("Next: give users the role (superset supagent grant <user>, or Superset's user list), set the LLM "
               "(Settings page or superset supagent settings --set ...), then superset supagent learn. At any time, "
               "superset supagent check says what works, what is missing and what to do.")


def _init_store() -> None:
    """The knowledge store built at the first init that finds its extensions (a rebuild later: store rebuild)."""
    from supagent import settings as S
    from supagent.knowledge import pgstore

    if (S.get("search.store") or "auto") == "off":
        return
    try:
        e = pgstore.engine()
        if e is None:
            click.echo("knowledge store: not used (Superset's database is not PostgreSQL; search.store_uri to use one)")
            return
        st = pgstore.status()
        if st.get("error"):
            click.echo(f"knowledge store: not built: {st['error'][:300]}")
            return
        caps = st.get("extensions") or {}
        if not (caps.get("vector") or caps.get("pg_textsearch") or caps.get("pg_trgm")):
            click.echo("knowledge store: not used (no pgvector, pg_textsearch or pg_trgm in that database)")
            return
        if (st.get("state") or {}).get("version"):
            click.echo(f"knowledge store: version {st['state']['version']} ({st.get('rows')})")
        else:
            out = pgstore.rebuild()
            if out.get("skipped"):
                click.echo(f"knowledge store: not built now ({out['skipped']})")
            else:
                click.echo(f"knowledge store: built ({out['docs']} pieces, {out['names']} names, {out['bm25']}, "
                           f"vectors {out['dims'] or 'none'}) in {out['seconds']} s")
        for w in pgstore.status().get("warnings") or []:
            click.echo(f"knowledge store: {w}")
    except Exception as ex:  # pylint: disable=broad-except   (the search of 0.5 still answers)
        click.echo(f"knowledge store: not built: {type(ex).__name__}: {str(ex)[:300]}")


def _print_settings() -> None:
    from supagent import settings

    width = max(len(s.key) for s in settings.SPECS)
    for row in settings.describe():
        value = ("(set)" if row["value"] else "(not set)") if row["secret"] else json.dumps(row["value"])
        click.echo(f"{row['key']:<{width}}  {value}")


@supagent.command("remove-auto-learned",
                  help="Delete the learned answers that versions 0.2.1 and before saved by themselves")
@with_appcontext
def remove_auto_learned() -> None:
    from superset.extensions import db

    from supagent.knowledge.index import sync
    from supagent.models import Recipe

    n = db.session.query(Recipe).filter(Recipe.status == "auto").delete(synchronize_session=False)
    db.session.commit()
    sync(("recipe:",))
    click.echo(f"{n} learned answers saved automatically deleted (the ones marked Helpful stay)")


@supagent.command("forget-learned",
                  help="Forget what the learning learned (dictionary, AI descriptions, measured relations, changes) "
                       "to learn it again from scratch; without --yes, only show what would go")
@click.option("--database", "databases", multiple=True, help="Only this database (name or id; repeat); default: all")
@click.option("--everything", is_flag=True, help="Also what people did in the Data dictionary page "
                                                  "(written or approved descriptions, synonyms, relations marked Wrong)")
@click.option("--yes", is_flag=True, help="Do it (otherwise only show what would be forgotten)")
@with_appcontext
def forget_learned(databases: tuple[str, ...], everything: bool, yes: bool) -> None:
    from supagent.knowledge.forget import forget

    rows = forget(list(databases) or None, everything=everything, apply=yes)
    if not rows:
        click.echo("nothing learned yet" + (f" for {', '.join(databases)}" if databases else ""))
        return
    for r in rows:
        plural = {"index": "indices", "family": "families"}
        objs = ", ".join(f"{n} {plural.get(k, k + 's')}" for k, n in sorted(r["objects"].items())) or "no object"
        click.echo(f"{r['database']}: {objs}, {r['relations']} relations, {r['changes']} changes"
                   + (f"; kept (people's work, learned facts cleared): {r['kept']} objects" if r["kept"] else ""))
    if yes:
        click.echo("Forgotten. The next run learns these databases again from scratch: superset supagent learn "
                   "(large databases: --minutes 240 once), or the daily run. The catalog entries, learned answers, "
                   "memory, documents and chats are kept.")
    else:
        click.echo("Nothing was changed. Add --yes to forget it (--everything: also people's work in the dictionary).")


@supagent.command("conversations",
                  help="(0.10.11.1) List the chats, the latest first (with the size of what their answers keep), or "
                       "delete some: --delete ID (repeat), or --user NAME --all; without --yes, only show what would go")
@click.option("--user", "username", default=None, help="Only this user's chats (Superset username)")
@click.option("--delete", "ids", multiple=True, type=int, help="Delete this chat (its id, as listed; repeat)")
@click.option("--all", "every", is_flag=True, help="With --user: delete all the chats of that user")
@click.option("--limit", default=30, show_default=True, type=int, help="Chats listed")
@click.option("--yes", is_flag=True, help="Do it (otherwise only show what would be deleted)")
@with_appcontext
def conversations_cmd(username: str | None, ids: tuple[int, ...], every: bool, limit: int, yes: bool) -> None:
    from superset import security_manager

    from supagent.chats import delete, listed

    user_id = None
    if username:
        user = security_manager.find_user(username=username)
        if user is None:
            raise click.ClickException(f"no Superset user {username!r}")
        user_id = user.id
    if every and user_id is None:
        raise click.ClickException("--all needs --user NAME")
    if every:
        rows = chosen = listed(user_id, 100000)
    elif ids:
        rows = chosen = listed(user_id, len(ids), ids=list(ids))     # by their ids, however old
        for i in sorted(set(ids) - {r["id"] for r in chosen}):
            click.echo(f"No chat {i}" + (f" of {username}" if username else "") + ".")
        if not chosen:
            click.echo("Nothing to delete.")
            return
    else:
        rows, chosen = listed(user_id, limit), []
    for r in rows:
        click.echo(f"{r['id']:>7}  {str(r['user'])[:16]:<16}  {str(r['updated_at'])[:16]:<16}  {r['messages']:>4} messages  "
                   f"{r['bytes'] / 1e6:8.2f} MB{'  (an answer running)' if r['running'] else ''}  {str(r['title'])[:60]}")
    if not (every or ids):
        click.echo("To delete: superset supagent conversations --delete ID [--delete ID ...] --yes "
                   "(or --user NAME --all --yes)")
        return
    if not yes:
        click.echo(f"Nothing was changed: {len(chosen)} chat(s) would be deleted. Add --yes to delete them.")
        return
    click.echo(f"Deleted {delete([r['id'] for r in chosen])} chat(s) with their messages, files and examples. A browser "
               "that had one of them open shows an empty chat at its next load.")


@supagent.command("settings", help="Show or change settings: --set key=value (repeat), --unset key")
@click.option("--set", "pairs", multiple=True, metavar="KEY=VALUE")
@click.option("--unset", "unset", multiple=True, metavar="KEY")
@with_appcontext
def settings_cmd(pairs: tuple[str, ...], unset: tuple[str, ...]) -> None:
    from supagent import settings

    for pair in pairs:
        if "=" not in pair:
            raise click.BadParameter(f"{pair!r}: KEY=VALUE")
        key, value = pair.split("=", 1)
        try:
            settings.set_value(key.strip(), value, by="cli")
        except (KeyError, ValueError) as ex:
            raise click.ClickException(str(ex)) from ex
    for key in unset:
        try:
            settings.set_value(key.strip(), None, by="cli")
        except KeyError as ex:
            raise click.ClickException(str(ex)) from ex
    _print_settings()


@supagent.command("check", help="Is it ready? Every source asked, one panel of each system computed, the LLM's answer, the "
                  "workers: what works, what is missing, what to do")
@click.option("--user", default=None, help="The user whose rights are used (default: the learning user, learn.user)")
@with_appcontext
def check_cmd(user: str | None) -> None:
    from supagent import settings
    from supagent.light import ready

    own = logging.getLogger("superset")
    level = own.level
    own.setLevel(logging.CRITICAL)                # a source that refuses is a line of the check, not Superset's stack of code
    try:
        lines = ready.check(user or settings.get("learn.user") or "admin", 40)
    finally:
        own.setLevel(level)
    click.echo(ready.text(lines))
    if any(x.state == ready.BAD for x in lines):
        raise SystemExit(1)


@supagent.command("test-llm", help="Get a token (middleware), find the model, ask for one word")
@click.option("--profile", is_flag=True, help="Also: thinking on and off, tool calls, prompt cache (a minute); what "
              "supagent found the server does (kept for every process) is printed in any case")
@with_appcontext
def test_llm(profile: bool) -> None:
    from supagent.llm import LLM

    from supagent.llm import llm_task

    try:
        llm = LLM()
        with llm_task("test"):
            out = llm.check()
            if profile:
                out["profile"] = llm.profile()
    except Exception as ex:  # pylint: disable=broad-except
        raise click.ClickException(f"{type(ex).__name__}: {ex}") from ex
    said = (out.pop("profile", None) or {}).get("said") or []
    for k, v in out.items():
        click.echo(f"{k}: {json.dumps(v) if isinstance(v, dict) else v}")
    if said:                                          # (0.10.7) the server's profile, as supagent adapts to it
        click.echo("adapted to the LLM:")
        for line in said:
            click.echo(f"  - {line}")
    if profile:                                       # (0.10.9.1) both context profiles' sizes (Settings: budget.*)
        from supagent.budget import table

        click.echo("what the agent gives the LLM:")
        for line in table():
            click.echo(f"  - {line}")


@supagent.command(help="Learn now: metrics (promagg) and indices (osagg), relations, catalog, LLM descriptions")
@click.option("--database", "databases", multiple=True, help="Database name or id (repeat); default: all")
@click.option("--no-llm", is_flag=True, help="No LLM descriptions this time")
@click.option("--minutes", type=int, default=None, help="Time limit (default: learn.max_minutes)")
@click.option("--plan", is_flag=True, help="Only estimate today's work (objects due, requests, minutes); learn nothing")
@click.option("--stop", is_flag=True, help="Stop the running learning run (it keeps what it learned)")
@click.option("--json", "as_json", is_flag=True, help="Everything the run recorded, as JSON")
@with_appcontext
def learn(databases: tuple[str, ...], no_llm: bool, minutes: int | None, plan: bool, stop: bool, as_json: bool = False) -> None:
    from supagent.knowledge.learner import learning_username, plan_learning, run_learning

    if stop:
        from supagent.knowledge.stopping import request_stop

        run_id = request_stop()
        click.echo(f"learning run {run_id} stopped: it keeps what it learned (its request in progress ends in "
                   "the background); a new run can start" if run_id else "no learning run is running")
        return
    if plan:
        from supagent.security import acting_as

        with acting_as(learning_username()):
            rows = plan_learning(list(databases) or None)
        for r in rows:
            if r.get("skipped"):
                click.echo(f"{r['database']}: not learned: {r['skipped']}")
                continue
            if r.get("error"):
                click.echo(f"{r['database']}: {r['error']}")
                continue
            what = "metrics" if r["backend"] == "promagg" else "indices / families"
            over = "  (more than the time limit: the next runs continue)" if r["minutes"] > r["limit_minutes"] else ""
            later = (f"; then the depth of the history, about {r['history_requests']} lookups with the time left"
                     if r.get("history_requests") else "")
            click.echo(f"{r['database']}: {r['objects']} {what}, {r['new']} new, {r['due']} to profile today, "
                       f"about {r['requests']} requests = {r['minutes']} min at the rate limit{over}{later}")
        return
    out = run_learning(reason="cli", databases=list(databases) or None, llm=not no_llm, max_minutes=minutes)
    if as_json:
        click.echo(json.dumps(out, indent=2, default=str))
    else:
        from supagent.knowledge.learner import run_in_words

        click.echo(run_in_words(out))
    if out.get("status") == "error":
        sys.exit(1)


@supagent.command("context", help="The Context (the system's functional and technical documentation): list its pages, "
                                   "or build it now")
@click.option("--build", is_flag=True, help="Build it now: the facts pages, and the summary pages whose sources changed")
@click.option("--no-llm", is_flag=True, help="Only the facts pages (no LLM call)")
@click.option("--force", is_flag=True, help="Write the summary pages again even when their sources did not change")
@click.option("--no-classify", is_flag=True, help="Not the classification after it (context.classify_after)")
@with_appcontext
def context(build: bool, no_llm: bool, force: bool, no_classify: bool) -> None:
    from superset.extensions import db

    from supagent.models import ContextPage

    if build:
        from supagent.knowledge.context import build_context, build_then_classify

        out = (build_context if no_classify else build_then_classify)(reason="cli", llm=not no_llm, force=force)
        click.echo(json.dumps(out, indent=2, default=str))
        if out.get("status") == "error":
            sys.exit(1)
        return
    pages = db.session.query(ContextPage).order_by(ContextPage.section, ContextPage.title).all()
    for p in pages:
        who = "rejected by " + (p.reviewed_by or "a person") + ", not shown" if p.kind == "rejected" else \
            "AI-written" if p.kind == "summary" and (p.author or "agent") == "agent" else \
            ("facts" if (p.author or "agent") == "agent" else f"edited by {p.author}")
        click.echo(f"{p.section:<10} {p.title} ({who}, version {p.version}, {p.updated_at:%Y-%m-%d %H:%M})")
    if not pages:
        click.echo("no Context page yet: superset supagent context --build (or wait for the nightly build)")


@supagent.command("prompt", help="What the agent gives the LLM for a question, without asking the LLM: the "
                                  "instructions and the team's rules, the memory, where the data is, the knowledge "
                                  "found (dictionary, catalog, documents, Context) and the learned answers")
@click.argument("question")
@click.option("--user", "username", required=True, help="As this Superset user (what they may see)")
@click.option("--full", is_flag=True, help="Also print the whole instructions (else their size and the team's rules)")
@with_appcontext
def prompt(question: str, username: str, full: bool) -> None:
    from supagent.agent import Agent
    from supagent.security import acting_as

    import types

    with acting_as(username):
        agent = Agent(username, rich_results=True, llm=types.SimpleNamespace())   # the LLM is not asked
        try:
            messages = agent.prompt(question)
        finally:
            agent.close()
    system, asked = messages[0]["content"], messages[-1]["content"]
    if full:
        click.echo("=== instructions\n" + system)
    else:
        rules = system[system.find("Rules of the team"):] if "Rules of the team" in system else "(no team rule)"
        click.echo(f"=== instructions: {len(system)} characters; the team's rules:\n{rules}")
    click.echo("\n=== with the question\n" + asked)


@supagent.command("import-catalog", help="Split a catalog (YAML) into entries in Superset's database, and apply it")
@click.argument("path", type=click.Path(exists=True, dir_okay=False))
@click.option("--replace", is_flag=True, help="Also delete the structured entries the file does not have")
@with_appcontext
def import_catalog_cmd(path: str, replace: bool) -> None:
    from supagent.knowledge.catalog import import_catalog, unknown_sections
    from supagent.knowledge.curated import after_change, catalog_texts

    before = catalog_texts()
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    counts, ignored = import_catalog(text, by="cli", mode="replace" if replace else "merge"), unknown_sections(text)
    click.echo(f"imported: {counts}; applied: {after_change(before)}")
    if ignored:
        click.echo(f"not read, no such section in a catalog: {', '.join(ignored)}", err=True)


@supagent.command("export-catalog", help="Print the catalog: every enabled entry merged into one YAML")
@with_appcontext
def export_catalog() -> None:
    from supagent.knowledge.catalog import conflicts, export_catalog as export

    click.echo(export())
    found = conflicts()
    for c in found["conflicts"]:
        click.echo(f"# conflict: {c['kind']} {c['name']} in {c['entries']}, kept {c['kept']}", err=True)
    for e in found["errors"]:
        click.echo(f"# skipped entry {e['entry']!r}: {e['error']}", err=True)


@supagent.command(help="What is learned, per database (and the changes of the last days)")
@click.option("--changes", "days", type=int, default=0, help="Also list the changes of the last N days")
@click.option("--user", default=None, help="As this user (default: the learning user)")
@with_appcontext
def knowledge(days: int, user: str | None) -> None:
    from sqlalchemy import func
    from superset import db

    from supagent.knowledge.describe import changes
    from supagent.knowledge.learner import learning_username
    from supagent.models import KObject, Relation, Run, Source
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        for src in db.session.query(Source).order_by(Source.id):
            counts = dict(db.session.query(KObject.kind, func.count(KObject.id))
                          .filter(KObject.source_id == src.id, KObject.gone_at.is_(None)).group_by(KObject.kind).all())
            llm = (db.session.query(func.count(KObject.id)).filter(
                KObject.source_id == src.id, KObject.description_source == "llm").scalar())
            click.echo(f"{src.database_name} ({src.backend}), learned {src.last_learned_at}: {counts}, "
                       f"AI-written descriptions {llm}")
        rels = dict(db.session.query(Relation.relation, func.count(Relation.id)).group_by(Relation.relation).all())
        click.echo(f"relations: {rels}")
        for r in db.session.query(Run).order_by(Run.id.desc()).limit(5):
            click.echo(f"run {r.id} {r.reason} {r.started_at:%Y-%m-%d %H:%M} {r.status} "
                       f"{(r.stats or {}).get('seconds', '')} s")
        if days:
            for c in changes(days, limit=500):
                click.echo(f"{c['at']} {c['change']:<11} {c['kind']:<6} {c['parent'] + '.' if c['parent'] else ''}"
                           f"{c['name']} {json.dumps(c['detail']) if c['detail'] else ''}")


@supagent.command(help="Print what describe_data gives the agent for these words")
@click.argument("topic", required=False)
@click.option("--name", default=None, help="One index or metric")
@click.option("--user", default=None, help="As this user (default: the learning user)")
@with_appcontext
def describe(topic: str | None, name: str | None, user: str | None) -> None:
    from supagent.knowledge.learner import learning_username
    from supagent.security import acting_as
    from supagent.tools import describe_data

    with acting_as(user or learning_username()):
        click.echo(describe_data(topic=topic, index=name))


@supagent.command(help="Ask the agent a question in this process, as a user (no chat page needed)")
@click.argument("question")
@click.option("--user", required=True, help="Superset user the agent acts as")
@click.option("--steps/--no-steps", default=True, help="Print the tool calls")
@click.option("--pipeline", type=click.Choice(["classic", "governed"]), default=None,
              help="This question with this pipeline (default: agent.pipeline)")
@with_appcontext
def ask(question: str, user: str, steps: bool, pipeline: str | None) -> None:
    from supagent.agent import Agent
    from supagent.governed.pipeline import GovernedAgent, make_agent
    from supagent.security import acting_as

    with acting_as(user):
        agent = {"classic": Agent, "governed": GovernedAgent}[pipeline](user) if pipeline else make_agent(user)
        try:
            if error := getattr(getattr(agent, "superset", None), "error", None):      # (0.14.3) the light agent has no Superset tools
                click.echo(f"(note: {error})", err=True)
            answer, trace = agent.ask(question)
        finally:
            agent.close()
    if steps:
        for t in trace:
            click.echo(f"  -> {t.get('called') or t['tool']} {json.dumps(t['args'], ensure_ascii=False)[:300]} "
                       f"[{t.get('status')}, {t.get('seconds')} s]", err=True)
    click.echo(answer)


@supagent.command(help="Read what the documents and the code state (the units whose text changed), and show it")
@click.option("--show", is_flag=True, help="Print the relations and the links to the data found, with their sources")
@click.option("--propose", "do_propose", is_flag=True, help="Propose them for the categories and the System map (To "
              "review), compared with what exists")
@with_appcontext
def understand(show: bool, do_propose: bool) -> None:
    from supagent.knowledge import understand as U

    click.echo(json.dumps(U.run(reason="cli"), default=str))
    if do_propose:
        from supagent.knowledge.proposals import propose

        click.echo("proposed: " + json.dumps(propose(), default=str))
    if show:
        g = U.export()
        for r in sorted(g["relations"], key=lambda x: (x["from"], x["kind"], x["to"])):
            click.echo(f"{r['from']} {r['kind']} {r['to']}  [{', '.join(r['sources'])}; {r['units']} unit(s)]  "
                       f"{r['quote'][:100]}")
        for r in sorted(g["data_links"], key=lambda x: (x["part"], x["kind"], x["object"])):
            click.echo(f"{r['part']} {r['kind']} {r['object_kind']} {r['object']}  [{', '.join(r['sources'])}]")


@supagent.command(help="(0.10.9.2) One value per thing: the learning's proposals that name the same thing as another "
                  "value (written differently) put together, or shown with --dry-run")
@click.option("--dry-run", is_flag=True, help="Show the groups found, change nothing")
@click.option("--llm-calls", type=int, default=None, help="LLM calls for the doubtful groups (default: "
              "learn.merge_llm_calls; 0: none)")
@click.option("--mode", type=click.Choice(["propose", "auto"]), default=None, help="propose: a person's value's "
              "proposals wait as the same as it; auto: a name written the same way merged at once")
@with_appcontext
def consolidate(dry_run: bool, llm_calls: int | None, mode: str | None) -> None:
    from supagent.knowledge.consolidate import run

    out = run(llm_calls=llm_calls, mode=mode, dry_run=dry_run)
    for ex in out.pop("examples", []):
        click.echo(" = ".join(ex))
    click.echo(json.dumps(out, default=str))


@supagent.command(help="What in the knowledge would confuse the agent or the search (one name for two things, a value "
                  "named by a common word, documents reading the same pages, a term defined twice), each with a "
                  "proposed fix (0.10.2)")
@click.option("--json", "as_json", is_flag=True)
@with_appcontext
def lint(as_json: bool) -> None:
    from supagent.knowledge.lint import warnings

    found = warnings()
    if as_json:
        click.echo(json.dumps(found, indent=2, default=str))
        return
    for w in found:
        click.echo(f"[{w['kind']}] {w['subject']}\n  why: {w['why']}\n  fix: {w['fix']}")
    click.echo(f"{len(found)} warning{'s' if len(found) != 1 else ''}")


@supagent.command(help="Update the searchable knowledge: pieces that changed, then their vectors")
@click.option("--refresh-docs", is_flag=True, help="Also fetch the sites that are due")
@click.option("--minutes", type=int, default=None, help="Read again until every piece has its vector or this many "
              "minutes have passed (a big backlog embedded at once); default: one reading of embed.max_minutes")
@with_appcontext
def index(refresh_docs: bool, minutes: int | None) -> None:
    import time

    from supagent.knowledge.docs import refresh_due
    from supagent.knowledge.index import index_knowledge

    if refresh_docs:
        for r in refresh_due():
            click.echo(f"document {r['id']}: {r['status']}, {r['pages']} page(s) {r.get('error') or ''}")
    said = [0.0]

    def progress(text: str) -> None:                  # (0.11.1.1) what the reading does, every 30 s at most
        if time.time() - said[0] >= 30:
            said[0] = time.time()
            click.echo(f"{time.strftime('%H:%M:%S')} reading: {text}", err=True)

    end = time.time() + 60.0 * minutes if minutes else None
    while True:                                       # (0.11.1.1) --minutes: readings until the vectors are done
        out = index_knowledge(seconds=end - time.time() if end else None, progress=progress)
        click.echo(json.dumps(out, indent=2, default=str))
        embed = out.get("embed") if isinstance(out.get("embed"), dict) else {}
        if end is None or time.time() >= end or out.get("queued") or not embed.get("embedded") or not embed.get("left"):
            break


@supagent.command(help="Classify the knowledge that changed (categories and relations, with the LLM), now")
@click.option("--minutes", default=15, show_default=True, type=int)
@click.option("--limit", default=400, show_default=True, type=int)
@with_appcontext
def classify(minutes: int, limit: int) -> None:
    from supagent.knowledge.facets import review_counts
    from supagent.knowledge.learner import run_classification

    out = run_classification(reason="cli", minutes=minutes, limit=limit)     # a run: listed in Settings with its steps
    out["waiting_for_review"] = review_counts()
    click.echo(json.dumps(out, indent=2, default=str))


@supagent.command(help="Read the documents, guides, Context pages and team notes for the interactions between "
                  "parts of the system they state, and propose them for the System map (To review), now")
@click.option("--minutes", default=15, show_default=True, type=int)
@click.option("--limit", default=200, show_default=True, type=int, help="Texts read at most")
@click.option("--again", is_flag=True, help="Read every text again (after many new category values); with --explain: "
              "write again the explanations the AI wrote alone (an admin's words stay), continuing where the last "
              "one stopped")
@click.option("--explain", "do_explain", is_flag=True, help="Instead: write the short and long explanations of the "
              "links that lack them, the approved ones first (--limit links at most), with the LLM (0.10.1)")
@click.option("--kinds", default="", help="With --explain --again: these kinds of link only, comma separated (e.g. "
              "runs_on,monitors: the ones an older prompt explained as flows)")
@with_appcontext
def interactions(minutes: int, limit: int, again: bool, do_explain: bool, kinds: str) -> None:
    from supagent.knowledge.facets import review_counts
    from supagent.knowledge.interactions import explain, run
    from supagent.llm import LLM, llm_task

    with llm_task("interactions"):
        if do_explain:
            out = explain(LLM(), seconds=minutes * 60.0, limit=limit, again=again,
                          kinds=tuple(k.strip() for k in kinds.split(",") if k.strip()) or None)
        else:
            out = run(LLM(), seconds=minutes * 60.0, limit=limit, again=again)
    out["waiting_for_review"] = review_counts()
    click.echo(json.dumps(out, indent=2, default=str))


@supagent.command(help="The team's Superset charts: look at their last full day against the 4 weeks before "
                  "(--scan), write what they show (--understand, LLM), then print what was found")
@click.option("--scan", "do_scan", is_flag=True, help="Look at the charts now (as the learning user)")
@click.option("--understand", "do_understand", is_flag=True, help="Write what the charts show (LLM; only changed ones)")
@click.option("--chart", "chart_ids", type=int, multiple=True, help="Only this chart (repeat)")
@click.option("--minutes", type=int, default=None, help="At most (default charts.minutes)")
@with_appcontext
def charts(do_scan: bool, do_understand: bool, chart_ids: tuple[int, ...], minutes: int | None) -> None:
    from superset.extensions import db

    from supagent.knowledge import charts as K
    from supagent.models import ChartScan

    if do_scan:
        click.echo(json.dumps(K.scan(seconds=minutes * 60 if minutes else None, chart_ids=list(chart_ids) or None),
                              default=str))
    if do_understand:
        from supagent.llm import LLM, background, llm_task

        with background(), llm_task("charts"):
            click.echo(json.dumps(K.understand(LLM(), force=bool(chart_ids)), default=str))
    q = db.session.query(ChartScan).order_by(ChartScan.chart_id)
    if chart_ids:
        q = q.filter(ChartScan.chart_id.in_(list(chart_ids)))
    for r in q:
        click.echo(f"chart {r.chart_id}: {r.status} {r.day or ''} {r.checked or 0} series"
                   + (f" ({r.reason})" if r.reason else ""))
        for f in r.findings or []:
            click.echo(f"    {K.describe_finding(f)}")
        if r.understanding:
            click.echo(f"    shows: {' '.join(r.understanding.split())[:300]}")


@supagent.group(help="The knowledge store in PostgreSQL (BM25, near spellings, vectors, chats)")
def store() -> None:
    pass


@store.command("status", help="Where it is, its extensions and versions, its size, the warnings to read")
@with_appcontext
def store_status() -> None:
    from supagent.knowledge import pgstore

    click.echo(json.dumps(pgstore.status(), indent=2, default=str))


@store.command("rebuild", help="Build it again from Superset's database (beside the one in use, then switched)")
@with_appcontext
def store_rebuild() -> None:
    from supagent.knowledge import pgstore

    click.echo(json.dumps(pgstore.rebuild(), indent=2, default=str))


@store.command("sync", help="Bring it in step now (it is, hourly and after each change)")
@with_appcontext
def store_sync() -> None:
    from supagent.knowledge import pgstore

    click.echo(json.dumps(pgstore.maintain(), indent=2, default=str))


@store.command("wipe", help="Drop it (the search of 0.5 answers until the next rebuild)")
@click.option("--yes", is_flag=True, help="Do not ask")
@with_appcontext
def store_wipe(yes: bool) -> None:
    from supagent.knowledge import pgstore

    if not yes and not click.confirm(f"Drop the schema {pgstore.schema()} and everything in it?"):
        return
    click.echo("dropped" if pgstore.wipe() else "no store")


@store.command("search", help="Search it as a user would (each piece with how it was found)")
@click.argument("query")
@click.option("--user", default=None, help="As this user (default: the learning user)")
@click.option("--limit", default=8, show_default=True, type=int)
@click.option("--chats", is_flag=True, help="The user's own chats instead")
@with_appcontext
def store_search(query: str, user: str | None, limit: int, chats: bool) -> None:
    from flask import g

    from supagent.knowledge import pgstore
    from supagent.knowledge.learner import learning_username
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        if chats:
            for c in pgstore.chats(query, g.user.id, k=limit):
                click.echo(f"{c['at']}  {c['question'][:120]}\n        tables {c['tables']}  {c['answer'][:160]!r}")
            return
        for f in pgstore.search(query, limit):
            click.echo(f"{f['score']:.4f}  [{f['kind']}] {f['title'][:100]}  via {f['via']} {f['ranks']}"
                       + (f"  spelled {[(x['word'], x['name']) for x in f['spelled'][:3]]}" if f["spelled"] else ""))


@supagent.command("check-knowledge", help="Is everything the team put in the knowledge given to the agent? "
                  "(searchable pieces in step, vectors, catalog errors and unknown names, rules, what waits "
                  "for an admin); exit code 1 when there is a problem")
@click.option("--json", "as_json", is_flag=True, help="The whole report as JSON")
@with_appcontext
def check_knowledge(as_json: bool) -> None:
    from supagent.knowledge.audit import audit

    out = audit()
    if as_json:
        click.echo(json.dumps(out, indent=2, default=str))
    else:
        p = out["pieces"]
        click.echo(f"searchable pieces: {p['total']} ({', '.join(f'{k} {v}' for k, v in sorted(p['by_kind'].items()))})"
                   f"; out of step: {p['out_of_step']}")
        if out["vectors"]["model"]:
            click.echo(f"without a vector of {out['vectors']['model']}: {out['vectors']['missing']}")
        d, r = out["dictionary"], out["rules"]
        click.echo(f"dictionary: {d['objects']} objects, {d['curated']} described by people, {d['to_verify']} AI "
                   f"descriptions to verify; rules: {r['enabled']} ({r['in_instructions']} in the instructions); "
                   f"Context pages: {out['context_pages']}")
        click.echo("problems:" if out["problems"] else "no problem: everything the team put in is given to the agent")
        for line in out["problems"]:
            click.echo(f"- {line}")
    if out["problems"]:
        raise SystemExit(1)


@supagent.command("check-system", help="What the agent knows of the system for an investigation (the parts, what "
                  "they are part of, their interactions, where they are in the data, the joins, the usual values, "
                  "the health checks, the validated paths) and what is missing; --question: what it is given for "
                  "that question. Nothing is called (no LLM), nothing is changed")
@click.option("--question", default=None, help="A question as a user would write it")
@click.option("--user", default=None, help="As this Superset user (the data they may read)")
@click.option("--json", "as_json", is_flag=True, help="The whole report as JSON")
@with_appcontext
def check_system(question: str | None, user: str | None, as_json: bool) -> None:
    from supagent.knowledge.learner import learning_username
    from supagent.knowledge.readiness import report, text
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        out = report(question)
    click.echo(json.dumps(out, indent=2, default=str) if as_json else text(out))


@supagent.command(help="Save the whole knowledge in one file now (the categories and the System map, the catalog, the "
                  "memory, the documents, the notes, the Context, the learned answers and paths, the descriptions "
                  "of the data, the settings; no secret), in backup.dir; the daily one is made by the workers' beat")
@click.option("--vectors/--no-vectors", default=None, help="With the vectors of the search pieces (default: backup.vectors)")
@with_appcontext
def backup(vectors: bool | None) -> None:
    from supagent.knowledge.backup import run_backup

    out = run_backup(reason="cli", vectors=vectors)
    click.echo(json.dumps(out, indent=2, default=str))
    if out.get("status") not in ("done",):
        raise SystemExit(1)


@supagent.command(help="The backups of the knowledge on this server, the latest first")
@with_appcontext
def backups() -> None:
    from supagent.knowledge.backup import directory, listing

    files = listing()
    click.echo(f"{len(files)} backup(s) in {directory()}")
    for f in files:
        parts = ", ".join(f"{p} {n}" for p, n in (f.get("parts") or {}).items())
        click.echo(f"{f['name']}  {f['bytes'] / 1e6:.1f} MB  {f.get('created_at') or ''}  {f.get('reason') or ''}"
                   + (f"  [{parts}]" if parts else "") + (f"  {f['error']}" if f.get("error") else ""))


@supagent.command(help="Put back the knowledge of a backup, whole or by part: the present rows of each part asked are "
                  "replaced by the backup's (the present state is saved first in a backup of its own)")
@click.argument("name")
@click.option("--parts", default="", help="Comma separated: categories, catalog, memory, documents, notes, context, "
              "learned, dictionary, settings, vectors (default: every part of the backup)")
@click.option("--yes", is_flag=True, help="Do it (without: what would be restored is listed)")
@with_appcontext
def restore(name: str, parts: str, yes: bool) -> None:
    from supagent.knowledge import backup as B

    name = os.path.basename(name)
    try:
        manifest = B.manifest_of(B.path_of(name))
    except (ValueError, OSError) as ex:
        raise click.ClickException(str(ex)) from ex
    except (KeyError, zipfile.BadZipFile) as ex:                      # not a zip, or one without its manifest
        raise click.ClickException(f"{name} is not a backup of the knowledge ({type(ex).__name__})") from ex
    wanted = [p.strip() for p in parts.split(",") if p.strip()]
    have = manifest.get("parts") or {}
    unknown = [p for p in wanted if p not in have]
    if unknown:
        raise click.ClickException(f"not in this backup: {', '.join(unknown)} (it has: {', '.join(have)})")
    click.echo(f"{name}: made {manifest.get('created_at')} by supagent {manifest.get('supagent')} ({manifest.get('reason')})")
    for p in (wanted or list(have)):
        click.echo(f"  {p}: " + ", ".join(f"{t} {n}" for t, n in have[p].items()))
    if not yes:
        click.echo("Nothing was changed: add --yes to put these back (the present state is saved first).")
        return
    out = B.run_restore(name, wanted or None, by="cli")
    click.echo(json.dumps(out, indent=2, default=str))
    if out.get("status") != "done":
        raise SystemExit(1)


@supagent.command("reset-knowledge", help="Wipe what the learning made, to make it again: the Context pages "
                  "(--context), the values of the categories with their descriptions (--categories), the links of the "
                  "System map with theirs (--links). What people made stays (--all: that too). A backup is made first. "
                  "Without --yes: what would go")
@click.option("--context", "do_context", is_flag=True)
@click.option("--categories", "do_categories", is_flag=True)
@click.option("--links", "do_links", is_flag=True)
@click.option("--all", "everything", is_flag=True, help="what people made too: every value, link and Context page, "
              "the categories' descriptions")
@click.option("--yes", is_flag=True, help="Do it (a backup first)")
@with_appcontext
def reset_knowledge(do_context: bool, do_categories: bool, do_links: bool, everything: bool, yes: bool) -> None:
    from supagent.knowledge import reset as R

    if not (do_context or do_categories or do_links):
        raise click.ClickException("say what to wipe: --context, --categories, --links (several at once)")
    p = R.plan(do_context, do_categories, do_links, everything)
    for k, v in p.items():
        if k != "kept":
            click.echo(f"  goes: {k}: {v}")
    for k, v in p["kept"].items():
        click.echo(f"  stays: {k}: {v}")
    if not yes:
        click.echo("Nothing was changed: add --yes to wipe these (a backup of the knowledge is made first).")
        return
    try:
        out = R.run(do_context, do_categories, do_links, everything, by="cli")
    except R.ResetError as ex:
        raise click.ClickException(str(ex)) from ex
    click.echo(json.dumps(out, indent=2, default=str))
    click.echo(R.NEXT.format(backup=out.get("backup")))


@supagent.command("agent-catalog", help="Let the agent write the catalog entries it is certain of now (formulas "
                  "of confirmed answers, approved team rules and facts, definitions quoted from documents)")
@click.option("--no-docs", is_flag=True, help="Not the documents (no LLM call)")
@with_appcontext
def agent_catalog(no_docs: bool) -> None:
    from supagent.knowledge.autocatalog import run

    click.echo(json.dumps(run(llm_docs=not no_docs), indent=2, default=str))


@supagent.command("names", help="How many names were learned: counts only, no name is shown (to size the search on your platform)")
@with_appcontext
def names_cmd() -> None:
    from supagent.light.finder import counted

    for what, n in counted().items():
        click.echo(f"{what:<58} {n:>12,}")


@supagent.command("tidy-learned", help="Rewrite the questions of the learned answers and the chat names that "
                  "are not generic yet (the LLM; the daily learning does it too), and merge the duplicates")
@click.option("--limit", default=200, show_default=True, type=int)
@with_appcontext
def tidy_learned_cmd(limit: int) -> None:
    from supagent.knowledge.generic import tidy_learned

    click.echo(json.dumps(tidy_learned(limit=limit), indent=2))


@supagent.command(help="Where the time of the answers goes: LLM and tools, prompt sizes, prompt cache, slowest")
@click.option("--days", default=7, show_default=True, type=int)
@with_appcontext
def stats(days: int) -> None:
    from supagent.knowledge.quality import usage_stats

    click.echo(json.dumps(usage_stats(days), indent=2, ensure_ascii=False))


@supagent.command(help="Does 'Where the data is' find the data of the Helpful answers? (hit@1, hit@3, MRR)")
@click.option("--limit", default=200, show_default=True, type=int)
@click.option("--user", default=None, help="As this user (default: the learning user)")
@with_appcontext
def evaluate(limit: int, user: str | None) -> None:
    from supagent.knowledge.learner import learning_username
    from supagent.knowledge.quality import evaluate_resolver
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        click.echo(json.dumps(evaluate_resolver(limit=limit, seconds=600), indent=2, ensure_ascii=False))


@supagent.command(help="Questions not answered well (Not helpful, failed, no data found for their words) and "
                       "learned answers about data that no longer exists: what to add to the dictionary")
@click.option("--days", default=30, show_default=True, type=int)
@click.option("--user", default=None, help="As this user (default: the learning user)")
@with_appcontext
def gaps(days: int, user: str | None) -> None:
    from supagent.knowledge.learner import learning_username
    from supagent.knowledge.quality import gaps as find_gaps
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        for part, lines in find_gaps(days).items():
            click.echo(f"{part.replace('_', ' ')} ({len(lines)}):")
            for line in lines:
                click.echo(f"  {line}")


@supagent.command(help="Search the knowledge as a user would (what the agent is given)")
@click.argument("query")
@click.option("--user", default=None, help="As this user (default: the learning user)")
@click.option("--limit", default=8, show_default=True, type=int)
@with_appcontext
def search(query: str, user: str | None, limit: int) -> None:
    from supagent.knowledge.learner import learning_username
    from supagent.knowledge.search import search as do_search
    from supagent.security import acting_as

    with acting_as(user or learning_username()):
        for f in do_search(query, k=limit):
            click.echo(f"{f['score']:.4f}  [{f['kind']}] {f['title']}")
            click.echo("        " + " ".join((f["text"] or "").split())[:200])


@supagent.command(help="Give users a role: viewer (read and chat), editor (charts, dashboards, the knowledge), admin "
                       "(everything), or agent (the role of earlier versions)")
@click.argument("usernames", nargs=-1, required=True)
@click.option("--role", "kind", type=click.Choice(["viewer", "editor", "admin", "agent"]), default="viewer",
              show_default=True)
@with_appcontext
def grant(usernames: tuple[str, ...], kind: str = "viewer") -> None:
    from superset.extensions import db, security_manager

    from supagent.roles import simple

    if simple():                                          # (0.9.6.6) Admin, Editor, Viewer
        name = {"viewer": "Viewer", "editor": "Editor", "admin": "Admin", "agent": "Viewer"}[kind]
    else:
        name = {"viewer": VIEWER_ROLE, "editor": EDITOR_ROLE, "admin": ADMIN_ROLE, "agent": ROLE}[kind]
    role = security_manager.find_role(name)
    if role is None:
        raise click.ClickException(f"no role {name!r}: run superset supagent init first")
    for name in usernames:
        user = security_manager.find_user(username=name)
        if user is None:
            click.echo(f"{name}: no such user")
            continue
        if role not in user.roles:
            user.roles.append(role)
        click.echo(f"{name}: {', '.join(r.name for r in user.roles)}")
    db.session.commit()


@supagent.command(help="Three roles only: Admin, Editor, Viewer (supagent's AI roles merged into Superset's Admin, "
                       "Alpha and Gamma, these two renamed). Without an option: what would change, nothing changed")
@click.option("--apply", "do_apply", is_flag=True, help="make it so (a copy of every user's roles is kept)")
@click.option("--undo", is_flag=True, help="back to Alpha, Gamma and the AI roles, the users' roles as they were")
@click.option("--force", is_flag=True, help="even when row level security filters or dashboards name a role that goes "
                                            "(they lose it); never when superset_config.py names one")
@with_appcontext
def roles(do_apply: bool, undo: bool, force: bool) -> None:
    from supagent import roles as R

    if do_apply and undo:
        raise click.ClickException("--apply or --undo, not both")
    try:
        if do_apply:
            R.apply("cli", force=force)
            click.echo("done: the roles are Admin, Editor and Viewer (superset init keeps them so; --undo: back)")
        elif undo:
            R.undo("cli")
            click.echo("done: Alpha, Gamma and the AI roles are back, every user's roles as they were")
    except R.RolesError as ex:
        raise click.ClickException(str(ex)) from ex
    click.echo(R.text(R.plan()))


@supagent.command("push-descriptions", help="Catalog descriptions -> descriptions of the dataset columns")
@click.option("--labels", is_flag=True, help="Also the verbose names (they relabel existing charts)")
@with_appcontext
def push_descriptions_cmd(labels: bool) -> None:
    from supagent.tools import push_descriptions

    push_descriptions(labels=labels)


@supagent.command("push-metrics", help="Catalog metrics -> Superset datasets with their saved metrics")
@with_appcontext
def push_metrics_cmd() -> None:
    from supagent.tools import push_metrics

    push_metrics()


@supagent.group("api", help="Who may call the tools over HTTP (/supagent/api/tools), for example an MCP server outside of Superset")
def api_group() -> None:
    pass


@api_group.command("add", help="A caller and its key, shown once; the same name again: a new key, the old one stops")
@click.argument("name")
@click.option("--user", required=True, help="The Superset user it reads as: give it only the databases and dashboards the caller may see")
@with_appcontext
def api_add(name: str, user: str) -> None:
    from supagent.light import api

    try:
        key = api.add_caller(name, user)
    except ValueError as ex:
        raise click.ClickException(str(ex)) from ex
    click.echo(f"{name} reads as the Superset user {user!r}. Its key, shown once:", err=True)
    click.echo(key)


@api_group.command("list", help="The callers and their Superset users")
@with_appcontext
def api_list() -> None:
    from supagent.light import api

    for name, c in sorted(api.callers().items()):
        click.echo(f"{name}: reads as {c['user']}, key made on {c.get('made', '?')}")
    if not api.callers():
        click.echo("No caller: the tools API is off (superset supagent api add <name> --user <user>)")


@api_group.command("remove", help="Its key stops now")
@click.argument("name")
@with_appcontext
def api_remove(name: str) -> None:
    from supagent.light import api

    if not api.remove_caller(name):
        raise click.ClickException(f"no caller is named {name}")
    click.echo(f"{name}: removed")


@supagent.command(help="Serve the tools over MCP (streamable HTTP) for other agents, as the service user")
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=5009, show_default=True, type=int)
@click.option("--tools", "which", type=click.Choice(["auto", "map", "all"]), default="auto", show_default=True,
              help="map: the six read-only tools of the monitoring map; all: the full agent's; auto: map in the light mode")
@click.option("--behind-gateway", is_flag=True, help="Listen beyond this machine without mcp.token: your gateway checks the callers")
@with_appcontext
def mcp(host: str, port: int, which: str, behind_gateway: bool) -> None:
    from flask import current_app

    from supagent import security, tools, tools_superset  # noqa: F401
    from supagent.security import service_username

    try:
        from fastmcp import FastMCP
    except ImportError as ex:
        raise click.ClickException("fastmcp is not installed (pip install fastmcp)") from ex
    security._APP = current_app._get_current_object()
    name = service_username(security._APP)
    if not name:
        raise click.ClickException("set mcp.user (superset supagent settings --set mcp.user=<user>)")
    from supagent import light, settings

    token = str(settings.get("mcp.token") or "")
    if not token and not behind_gateway and host not in ("127.0.0.1", "localhost", "::1"):
        raise click.ClickException("set mcp.token first (superset supagent settings --set mcp.token=<token>): without it anyone who "
                                   "reaches this address reads the monitoring; or --behind-gateway when a gateway checks the callers")
    more: dict[str, Any] = {}
    if token:
        from starlette.middleware import Middleware

        from supagent.light.mcp import NeedsToken

        more["middleware"] = [Middleware(NeedsToken, token=token)]
    if which == "map" or (which == "auto" and light.enabled()):
        from supagent.light import mcp as own

        click.echo(f"The monitoring map on http://{host}:{port}/mcp as Superset user {name!r}, read only: {', '.join(f.__name__ for f in own.TOOLS)}")
        own.serve(security._APP).run(transport="http", host=host, port=port, stateless_http=True, show_banner=False, **more)
        return
    server: Any = FastMCP("supagent tools")
    for tool in tools.mcp.tools.values():
        server.tool(tool.fn, name=tool.name, description=tool.description)
    click.echo(f"MCP tools on http://{host}:{port}/mcp as Superset user {name!r}: {', '.join(tools.mcp.tools)}")
    server.run(transport="http", host=host, port=port, **more)
