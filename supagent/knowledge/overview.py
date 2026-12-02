"""The overview (0.12.0): the system as its admin describes it, its projects (the approved values of category
application), their parts, the repositories and wiki spaces about them, how they are linked, which are kept apart, the
admin's rules and notes.

The AI drafts it from what supagent already learned (rules first: the approved values and links of the map, the parts
the understanding of the documents found owning each unit; the LLM, when configured and within
overview.max_llm_calls, says what a project without a description is). The admin corrects it and saves it: it is
theirs from then on, a newer draft waits beside it (never over it). Drafting or saving it never changes a value, a link
or a tag: the map moves only by an admin's click in To review. It is an admin's only: never a search piece nor a
Context page (its own table, supagent_overview), read by To review's sort against the saved one only.

The structure (JSON):
  {"projects": [{"key", "name", "what", "value_id", "parts": [value ids], "suggested": [value ids],
                 "repos": [document ids], "spaces": [wiki space keys]}],
   "links": [{"from": key, "to": key, "what", "both_ways"}], "apart": [[key, key]], "rules": [str], "notes": str}
Values are named by their ids: a value renamed since keeps its place; one rejected or deleted since is "no longer on the
map" (shown so, left out by project_of()).
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import logging
from typing import Any

from superset import db

log = logging.getLogger(__name__)

APPLICATION = "application"
AGENT = "agent"                 # the author of a draft never saved
WHAT_CHARS = 1000               # a project's "what" at most
SUMMARY_LINES = 8               # first lines of its units' summaries given to the LLM at most
LINK_EXAMPLES = 4               # the links between two projects named in their "what"
IN_CHUNK = 500                  # names per IN (...) of one query


# --------------------------------------------------------------------------------------------------------------- #
# reading the saved row
# --------------------------------------------------------------------------------------------------------------- #
def _row() -> Any:
    from supagent.models import Overview

    return db.session.query(Overview).order_by(Overview.id).first()


def _hash(structure: dict) -> str:
    return hashlib.sha256(json.dumps(structure, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _ids(project: dict, *fields: str) -> list[int]:
    out = []
    for f in fields:
        v = project.get(f)
        for i in (v if isinstance(v, list) else [v]):
            if isinstance(i, int) and not isinstance(i, bool):
                out.append(i)
    return out


def _values(ids: set[int]) -> dict[int, Any]:
    """{id: Facet} of these ids (the rejected ones too: they are shown as gone)."""
    from supagent.models import Facet

    out: dict[int, Any] = {}
    ids_l = sorted(ids)
    for at in range(0, len(ids_l), IN_CHUNK):
        for f in db.session.query(Facet).filter(Facet.id.in_(ids_l[at:at + IN_CHUNK])):
            out[f.id] = f
    return out


def _docs(ids: set[int]) -> dict[int, Any]:
    from supagent.models import Doc

    if not ids:
        return {}
    return {d.id: d for d in db.session.query(Doc.id, Doc.title, Doc.url).filter(Doc.id.in_(sorted(ids)))}


def _gone(f: Any) -> bool:
    return f is None or f.status == "rejected"


def saved_hash() -> str | None:
    """The hash of the saved overview's structure (None: nothing saved; a draft never saved is no overview)."""
    row = _row()
    return row.structure_hash if row is not None and row.saved_at is not None else None


def saved_content() -> str | None:
    """(0.12.0) The saved overview's Markdown as it was saved (None: nothing saved), what To review's sort gives the
    LLM."""
    row = _row()
    return row.content if row is not None and row.saved_at is not None else None


def project_of() -> dict[int, set[str]]:
    """{value id: the keys of the projects it is in (the project's own value and its parts)}, from the saved overview
    only; a value rejected or deleted since is left out. The suggested ones the admin did not move into the parts are
    not in it."""
    row = _row()
    if row is None or row.saved_at is None or not isinstance(row.structure, dict):
        return {}
    projects = [p for p in row.structure.get("projects") or [] if isinstance(p, dict)]
    found = _values({i for p in projects for i in _ids(p, "value_id", "parts")})
    out: dict[int, set[str]] = {}
    for p in projects:
        for i in _ids(p, "value_id", "parts"):
            if not _gone(found.get(i)):
                out.setdefault(i, set()).add(str(p.get("key")))
    return out


def _shown(structure: Any) -> Any:
    """A copy of a structure for the page: each project with its values ("values": [{id, value, facet, status,
    gone}]), "gone" when its own value is, and its repositories ("docs": [{id, title, gone}]). The stored ids are kept
    as they are (saved again as they come back)."""
    if not isinstance(structure, dict):
        return structure
    out = copy.deepcopy(structure)
    projects = [p for p in out.get("projects") or [] if isinstance(p, dict)]
    found = _values({i for p in projects for i in _ids(p, "value_id", "parts", "suggested")})
    docs = _docs({i for p in projects for i in _ids(p, "repos")})
    for p in projects:
        seen = []
        for i in dict.fromkeys(_ids(p, "value_id", "parts", "suggested")):
            f = found.get(i)
            seen.append({"id": i, "value": f.value if f is not None else None,
                         "facet": f.facet if f is not None else None, "status": f.status if f is not None else None,
                         "gone": _gone(f)})
        p["values"] = seen
        p["gone"] = isinstance(p.get("value_id"), int) and _gone(found.get(p["value_id"]))
        p["docs"] = [{"id": i, "title": (docs[i].title or docs[i].url) if i in docs else None, "gone": i not in docs}
                     for i in _ids(p, "repos")]
    return out


def get() -> dict | None:
    """The overview (None: never drafted): its structure (saved, or the first draft when none is saved yet), its
    Markdown (drawn now: a value gone since shows so), who wrote it, the newer draft waiting beside it."""
    row = _row()
    if row is None:
        return None
    newer = (row.draft if row.draft is not None and row.draft_at is not None
             and (row.saved_at is None or row.draft_at > row.saved_at) else None)
    return {"structure": _shown(row.structure), "content": render(row.structure or {}), "author": row.author,
            "saved_at": row.saved_at, "saved_by": row.saved_by, "draft": _shown(newer),
            "draft_at": row.draft_at if newer is not None else None,
            "hash": row.structure_hash if row.saved_at is not None else None,     # a draft never saved: none
            # (0.12.0) the time of the last draft, whether it became the overview or waits beside it: the page
            # waits for a draft until it changes (draft_at is null while nothing is saved)
            "drafted_at": row.draft_at, "llm_calls": row.llm_calls}


# --------------------------------------------------------------------------------------------------------------- #
# the Markdown
# --------------------------------------------------------------------------------------------------------------- #
def render(structure: dict) -> str:
    """The structure in Markdown: one heading per project (what it is, its parts, the waiting ones, its repositories
    and spaces), then the links, the projects kept apart, the rules and the notes."""
    structure = structure if isinstance(structure, dict) else {}
    projects = [p for p in structure.get("projects") or [] if isinstance(p, dict)]
    found = _values({i for p in projects for i in _ids(p, "value_id", "parts", "suggested")})
    docs = _docs({i for p in projects for i in _ids(p, "repos")})
    names = {str(p.get("key")): str(p.get("name") or p.get("key")) for p in projects}

    def value(i: int) -> str:
        f = found.get(i)
        name = f.value if f is not None else f"value {i}"
        return f"{name} (no longer on the map)" if _gone(f) else name

    out: list[str] = []
    for p in projects:
        out.append(f"## {names[str(p.get('key'))]}")
        if isinstance(p.get("value_id"), int) and _gone(found.get(p["value_id"])):
            out.append("(its value is no longer on the map)")
        if str(p.get("what") or "").strip():
            out.append(str(p["what"]).strip())
        out.append("")
        for label, items in (("Parts", [value(i) for i in _ids(p, "parts")]),
                             ("Waiting parts", [value(i) for i in _ids(p, "suggested")]),
                             ("Repositories", [(docs[i].title or docs[i].url) if i in docs else f"document {i} (gone)"
                                               for i in _ids(p, "repos")]),
                             ("Wiki spaces", [str(s) for s in p.get("spaces") or []])):
            if items:
                out.append(f"- {label}: {', '.join(items)}")
        out.append("")
    links = [x for x in structure.get("links") or [] if isinstance(x, dict)]
    if links:
        out.append("## Links")
        for x in links:
            arrow = "↔" if x.get("both_ways") else "→"
            a, b = names.get(str(x.get("from")), str(x.get("from"))), names.get(str(x.get("to")), str(x.get("to")))
            what = f": {x['what']}" if str(x.get("what") or "").strip() else ""
            out.append(f"- {a} {arrow} {b}{what}")
        out.append("")
    apart = [x for x in structure.get("apart") or [] if isinstance(x, list) and len(x) == 2]
    if apart:
        out.append("## Kept apart")
        for a, b in apart:
            out.append(f"- {names.get(str(a), str(a))} and {names.get(str(b), str(b))} do not interact")
        out.append("")
    rules = [str(r).strip() for r in structure.get("rules") or [] if str(r).strip()]
    if rules:
        out.append("## Rules")
        out.extend(f"- {r}" for r in rules)
        out.append("")
    if str(structure.get("notes") or "").strip():
        out.extend(["## Notes", str(structure["notes"]).strip(), ""])
    return "\n".join(out).strip() + "\n" if out else ""


# --------------------------------------------------------------------------------------------------------------- #
# the draft
# --------------------------------------------------------------------------------------------------------------- #
def _rules() -> tuple[dict, dict[str, list[str]]]:
    """The draft from the map and the understanding, without the LLM; with, per project key, the first lines of the
    summaries of the units its parts own (for the LLM)."""
    from sqlalchemy import func

    from supagent.knowledge.facets import PART_OF, _fid, part_of_map
    from supagent.models import Doc, Facet, KUnit, Link

    apps = (db.session.query(Facet).filter(Facet.facet == APPLICATION, Facet.status == "approved")
            .order_by(Facet.value, Facet.id).all())
    values = {f.id: f for f in db.session.query(Facet).filter(Facet.status.in_(("approved", "proposed")))}
    approved = part_of_map(("approved",))
    any_link = part_of_map(("approved", "proposed"))
    projects: list[dict] = []
    keys: set[str] = set()
    for app in apps:
        key = app.value.strip().lower()[:128] or str(app.id)
        if key in keys:                              # cut after the suffix: two long names stay two keys
            key = f"{app.value.strip().lower()[:128 - len(str(app.id)) - 1]}-{app.id}"
        keys.add(key)
        parts = sorted(c for c, ps in approved.items()
                       if app.id in ps and c != app.id and c in values and values[c].status == "approved")
        suggested = sorted(c for c, ps in any_link.items() if app.id in ps and c != app.id and c in values
                           and c not in parts)
        projects.append({"key": key, "name": app.value, "what": "", "value_id": app.id, "parts": parts,
                         "suggested": suggested, "repos": [], "spaces": []})
    # the units their project or its parts own: repositories (bitbucket) and the spaces of their wiki pages
    owners: dict[str, set[str]] = {}
    for p in projects:
        for i in [p["value_id"], *p["parts"]]:
            f = values.get(i)
            if f is None:
                continue
            for name in [f.value, *(f.synonyms if isinstance(f.synonyms, list) else [])]:
                if str(name).strip():
                    owners.setdefault(str(name).strip().lower(), set()).add(p["key"])
    by_key = {p["key"]: p for p in projects}
    lines: dict[str, list[str]] = {}
    names = sorted(owners)
    units = []
    for at in range(0, len(names), IN_CHUNK):
        units += (db.session.query(KUnit.doc_id, KUnit.ukey, KUnit.url, KUnit.owner, KUnit.summary)
                  .filter(func.lower(KUnit.owner).in_(names[at:at + IN_CHUNK])).order_by(KUnit.id).all())
    doc_ids = sorted({u.doc_id for u in units if u.doc_id})
    docs = {}
    for at in range(0, len(doc_ids), IN_CHUNK):
        docs.update({d.id: d for d in db.session.query(Doc.id, Doc.reader, Doc.pages)
                     .filter(Doc.id.in_(doc_ids[at:at + IN_CHUNK]))})
    page_space: dict[int, dict[str, str]] = {}
    for u in units:
        d = docs.get(u.doc_id)
        if d is None:
            continue
        for key in sorted(owners.get(str(u.owner).strip().lower()) or ()):
            p = by_key[key]
            if (d.reader or "") == "bitbucket":
                if d.id not in p["repos"]:
                    p["repos"].append(d.id)
            else:
                if d.id not in page_space:           # each page by its id and its address: its space
                    page_space[d.id] = {}
                    for pg in d.pages or []:
                        if isinstance(pg, dict) and pg.get("space"):
                            for k in (pg.get("id"), pg.get("url")):
                                if k:
                                    page_space[d.id][str(k)] = str(pg["space"])
                space = page_space[d.id].get(str(u.ukey)) or page_space[d.id].get(str(u.url or ""))
                if space and space not in p["spaces"]:
                    p["spaces"].append(space)
            first = str(u.summary or "").strip().split("\n", 1)[0].strip()
            if first and len(lines.setdefault(key, [])) < SUMMARY_LINES and first not in lines[key]:
                lines[key].append(first[:300])
    for p in projects:
        p["repos"].sort()
        p["spaces"].sort()
        f = values.get(p["value_id"])
        p["what"] = str(f.description or "").strip()[:WHAT_CHARS] if f is not None else ""
        if not p["what"]:                            # its parts' descriptions
            said = [f"{values[i].value}: {str(values[i].description).strip()}" for i in p["parts"]
                    if str(values[i].description or "").strip()]
            p["what"] = "; ".join(said)[:WHAT_CHARS]
    # the links between the parts of two projects (approved ones, part_of left out: they make the projects)
    member: dict[int, set[str]] = {}
    for p in projects:
        for i in [p["value_id"], *p["parts"]]:
            member.setdefault(i, set()).add(p["key"])
    between: dict[tuple[str, str], dict[str, Any]] = {}
    rows = (db.session.query(Link.a_ref, Link.b_ref, Link.kind, Link.both_ways)
            .filter(Link.status == "approved", Link.kind != PART_OF, Link.a_ref.like("facet:%"),
                    Link.b_ref.like("facet:%")).order_by(Link.id))
    for a_ref, b_ref, kind, both in rows:
        a, b = _fid(a_ref), _fid(b_ref)
        for pa in sorted(member.get(a or -1) or ()):
            for pb in sorted(member.get(b or -1) or ()):
                if pa == pb or pa in member.get(b or -1, set()) or pb in member.get(a or -1, set()):
                    continue                          # inside one project
                g = between.setdefault((pa, pb), {"said": [], "n": 0, "both": False})
                g["n"] += 1
                g["both"] = g["both"] or bool(both)
                if len(g["said"]) < LINK_EXAMPLES:
                    g["said"].append(f"{values[a].value if a in values else a} {kind} "
                                     f"{values[b].value if b in values else b}")
    links = []
    for (pa, pb), g in between.items():
        more = f" (and {g['n'] - len(g['said'])} more)" if g["n"] > len(g["said"]) else ""
        links.append({"from": pa, "to": pb, "what": "; ".join(g["said"]) + more, "both_ways": g["both"]})
    return {"projects": projects, "links": links, "apart": [], "rules": [], "notes": ""}, lines


PROMPT = ("You describe one project of a software system for its admin, in one or two plain sentences: what it is "
          "for. Use only what is given (its parts, its repositories, what its files and pages are for); say nothing "
          "you cannot see there. Answer with JSON only: {\"what\": \"...\"}.")


def _ask_what(llm: Any, project: dict, values: dict[int, Any], lines: list[str], doc_titles: dict[int, str]) -> str:
    from supagent.llm import _json_at, llm_task

    parts = [values[i].value for i in project["parts"] if i in values]
    said = [f"Project: {project['name']}",
            f"Parts: {', '.join(parts) or '(none listed)'}",
            f"Repositories: {', '.join(doc_titles.get(i, str(i)) for i in project['repos']) or '(none)'}",
            "What its files and pages are for:", *[f"- {x}" for x in lines]]
    with llm_task("overview"):
        msg = llm.chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(said)}],
                       max_tokens=400)
    text = str((msg or {}).get("content") or "")
    got = _json_at(text, 0)
    what = got.get("what") if isinstance(got, dict) else None
    return what.strip()[:WHAT_CHARS] if isinstance(what, str) else ""


def draft(llm: Any | None = None) -> dict:
    """The AI's draft of the overview: written as the overview when none is saved yet, else beside the saved one (its
    draft, the saved structure as it was). Changes nothing on the map. Counted."""
    import requests

    from supagent import settings
    from supagent.llm import EmptyAnswer, LLMError
    from supagent.models import Doc, Facet, Overview

    structure, lines = _rules()
    if llm is None:
        try:
            from supagent.llm import LLM

            llm = LLM()
        except Exception:  # pylint: disable=broad-except   (LLMError: not configured; without it the rules' draft)
            llm = None
        # (0.12.1) one probe before the first question, for the LLM built here only: down, none asked
        if llm is not None and getattr(llm, "base", None):
            from supagent.llm import reachable

            up, why = reachable(llm.base)
            if not up:
                log.warning("supagent: the overview's draft: the LLM is not reachable (probe): %s", why)
                llm = None
    bound = max(0, int(settings.get("overview.max_llm_calls") or 0))
    calls = 0
    if llm is not None:
        values = {f.id: f for f in db.session.query(Facet).filter(Facet.status == "approved")}
        doc_titles = {d.id: d.title or d.url or str(d.id) for d in db.session.query(Doc.id, Doc.title, Doc.url)}
        for p in structure["projects"]:
            own = values.get(p["value_id"])
            if own is not None and str(own.description or "").strip():
                continue                              # described: its description says what it is
            if calls >= bound:
                break
            calls += 1
            try:
                what = _ask_what(llm, p, values, lines.get(p["key"]) or [], doc_titles)
            except Exception as ex:  # pylint: disable=broad-except   (the rules' "what" stays)
                log.warning("supagent: the overview's draft of %s: %s", p["key"], ex)
                if (isinstance(ex, (LLMError, OSError, requests.RequestException))
                        and not isinstance(ex, EmptyAnswer)):
                    break                             # the LLM is unreachable: the others keep the rules' text too
                continue
            if what:
                p["what"] = what
    now = dt.datetime.utcnow()
    row = _row()
    if row is None:
        row = Overview()
        db.session.add(row)
    if row.saved_at is None:                          # nothing saved: the draft is the overview (still the agent's)
        row.structure, row.content, row.author = structure, render(structure), AGENT
        row.structure_hash, row.draft = _hash(structure), None
    else:                                             # the admin's stays: the draft waits beside it
        row.draft = structure
    row.draft_at, row.llm_calls = now, calls
    db.session.commit()
    ps = structure["projects"]
    return {"projects": len(ps), "parts": sum(len(p["parts"]) for p in ps),
            "suggested": sum(len(p["suggested"]) for p in ps), "repos": sum(len(p["repos"]) for p in ps),
            "spaces": sum(len(p["spaces"]) for p in ps), "links": len(structure["links"]), "llm_calls": calls,
            "beside_saved": row.saved_at is not None}


# --------------------------------------------------------------------------------------------------------------- #
# the admin's save
# --------------------------------------------------------------------------------------------------------------- #
def _int_list(value: Any, what: str) -> list[int]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{what}: a list of ids")
    out = []
    for v in value:
        if isinstance(v, bool) or not (isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit())):
            raise ValueError(f"{what}: {v!r} is no id")
        if int(v) not in out:
            out.append(int(v))
    return out


def _str_list(value: Any, what: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ValueError(f"{what}: a list of texts")
    return list(dict.fromkeys(str(v).strip() for v in value if str(v or "").strip()))


def clean(structure: Any) -> dict:
    """The structure as it is stored (what the page adds to it left out); ValueError when it does not hold."""
    if not isinstance(structure, dict) or not isinstance(structure.get("projects", []), list):
        raise ValueError("the overview: an object with a list of projects")
    projects, keys = [], set()
    for p in structure.get("projects") or []:
        if not isinstance(p, dict):
            raise ValueError("a project: an object")
        key = str(p.get("key") or "").strip()[:128]
        if not key:
            raise ValueError("a project without its key")
        if key in keys:
            raise ValueError(f"two projects of key {key}")
        keys.add(key)
        vid = p.get("value_id")
        parts = _int_list(p.get("parts"), f"{key}: parts")
        waiting = [i for i in _int_list(p.get("suggested"), f"{key}: suggested") if i not in parts]
        if vid is not None and (isinstance(vid, bool) or not isinstance(vid, int)):
            raise ValueError(f"{key}: value_id is an id or null")
        projects.append({"key": key, "name": str(p.get("name") or key).strip()[:255],
                         "what": str(p.get("what") or "").strip()[:4 * WHAT_CHARS], "value_id": vid,
                         "parts": parts,      # a value in its parts no longer waits
                         "suggested": waiting,
                         "repos": _int_list(p.get("repos"), f"{key}: repos"),
                         "spaces": _str_list(p.get("spaces"), f"{key}: spaces")})
    links = []
    for x in structure.get("links") or []:
        if not isinstance(x, dict) or str(x.get("from") or "") not in keys or str(x.get("to") or "") not in keys:
            raise ValueError("a link: from and to are keys of the projects")
        if x["from"] == x["to"]:
            raise ValueError("a link: between two projects")
        links.append({"from": str(x["from"]), "to": str(x["to"]), "what": str(x.get("what") or "").strip()[:2000],
                      "both_ways": bool(x.get("both_ways"))})
    apart = []
    for x in structure.get("apart") or []:
        if not isinstance(x, list) or len(x) != 2 or any(str(k) not in keys for k in x) or x[0] == x[1]:
            raise ValueError("kept apart: pairs of two keys of the projects")
        apart.append([str(x[0]), str(x[1])])
    return {"projects": projects, "links": links, "apart": apart,
            "rules": [r[:2000] for r in _str_list(structure.get("rules"), "rules")],
            "notes": str(structure.get("notes") or "").strip()[:20000]}


def save(structure: dict, by: str) -> dict:
    """The overview as the admin `by` corrected it: theirs from now on (a newer draft of the AI waits beside it).
    Changes nothing on the map."""
    from supagent.models import Overview

    s = clean(structure)
    row = _row()
    if row is None:
        row = Overview()
        db.session.add(row)
    row.structure, row.content, row.author, row.structure_hash = s, render(s), by, _hash(s)
    row.saved_at, row.saved_by = dt.datetime.utcnow(), by
    db.session.commit()
    return get() or {}
