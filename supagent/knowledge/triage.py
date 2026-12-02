"""(0.12.0) To review sorted against the admin's saved overview: every waiting (proposed) link, value and tag is in a
group (the items one origin proposes: one pair of fields of one object of the data, one pair of categories and a kind
from the LLM, one category and source of values, one value of tags) and stands as fits, contradicts or unknown (can't
tell) with its reason, so the admin decides groups instead of cards.

The rules first, per item, from the saved overview (overview.project_of(): value ids, a value gone since is left
out): a link inside one project fits; a link between two projects the overview links (either way) fits; a link
between two projects kept apart contradicts; a waiting value the admin moved into a project's parts fits. Then the
LLM, once per group (the items of the group the rules left), bounded by triage.max_llm_calls; no LLM, its failure or
the bound reached leave them unknown with why. A group the LLM already answered against the same overview keeps its
answer (new items of it too) without asking again.

Sorting writes supagent_triage rows only: never a value, a link or a tag (nothing reaches the map without an admin's
click). A row whose item no longer waits (decided by a card, rejected with its value) is left out when the piles are
read (piles() writes nothing) and deleted by the next sort (and by the decision paths). Only the tags of approved
values are sorted (To review lists only those). An item left unknown without any judgement (no LLM, the bound reached,
the LLM failed) is by "none".

An admin decides a whole group of one pile at once (decide(), after preview() counted what it will change), by the
cards' own code path; approving links approves their waiting end values too, those values alone (nothing the preview
did not count). The groups the agent's answers relied on come first in their pile (_use: the map pieces of their
values given, the data of their object read).
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from collections import Counter
from typing import Any

from superset import db

log = logging.getLogger(__name__)

WAITING = "proposed"
VERDICTS = ("fits", "contradicts", "unknown")
LLM_EXAMPLES = 5                 # examples of a group given to the LLM
SHOWN_EXAMPLES = 3               # examples of a group in the piles
OVERVIEW_CHARS = 12000           # the overview's Markdown given to the LLM at most
IN_CHUNK = 500
KEY_CHARS = 255
LIMIT = "not looked at: the limit of this sort"
NO_LLM = "not looked at: no LLM is configured"
# a link read from the data before 0.12.0 (no pattern): "<object>: <A> <v> with <B> <v> in <n> documents|series"
EVIDENCE = re.compile(r"^(?P<obj>.+?): (?P<a>\S+) .*? with (?P<b>\S+) .*? in \d+ (?:documents|series)$", re.S)


# --------------------------------------------------------------------------------------------------------------- #
# groups
# --------------------------------------------------------------------------------------------------------------- #
def _fid(ref: str | None) -> int | None:
    kind, _, rest = str(ref or "").partition(":")
    return int(rest) if kind == "facet" and rest.isdigit() else None


def _category(ref: str, facets: dict[int, Any] | None) -> str:
    """What a link's end is: its value's category, else the kind of its ref (entry, doc, data...)."""
    i = _fid(ref)
    if i is None:
        return str(ref or "?").split(":", 1)[0] or "?"
    f = facets.get(i) if facets is not None else None
    if f is None and facets is None:
        from supagent.models import Facet

        f = db.session.get(Facet, i)
    return str(f.facet) if f is not None else "?"


def group_key(item: Any, facets: dict[int, Any] | None = None) -> str:
    """The group of a waiting item. A link read from the data: its pattern ("data|<object>|<A>|<B>|<kind>"), else
    the same read from its evidence (an older link), else "data|<object>|?|?|<kind>"; another link
    "<source>|<category a>|<category b>|<kind>"; a value "value|<category>|<source>"; a tag "tag|<value id>".
    `facets` ({id: Facet}): the values already read (else each is read)."""
    from supagent.models import Facet, Link, Tag

    if isinstance(item, Link):
        kind = str(item.kind or "?")
        if (item.source or "") == "data":
            if item.pattern:
                return str(item.pattern)[:KEY_CHARS]
            text = str(item.evidence or "").strip()
            m = EVIDENCE.match(text)
            if m:
                return f"data|{m['obj'].strip()}|{m['a']}|{m['b']}|{kind}"[:KEY_CHARS]
            obj = text.split(":", 1)[0].strip() if ":" in text else ""
            return f"data|{obj or '?'}|?|?|{kind}"[:KEY_CHARS]
        return (f"{item.source or '?'}|{_category(item.a_ref, facets)}|{_category(item.b_ref, facets)}|"
                f"{kind}")[:KEY_CHARS]
    if isinstance(item, Facet):
        return f"value|{item.facet}|{item.source or '?'}"[:KEY_CHARS]
    if isinstance(item, Tag):
        return f"tag|{item.facet_id}"
    raise TypeError(f"no group for {type(item).__name__}")


def _kind_words(kind: str) -> str:
    return str(kind or "").replace("_", " ")


def words(key: str, names: dict[int, str] | None = None) -> str:
    """A group in words: "NODE of jobs with APPLICATION: part of", "component → application: calls (llm)", "new
    component values (data)", "items under shop (application)"."""
    parts = str(key or "").split("|")
    if parts[0] == "data" and len(parts) >= 5:
        obj, a, b, kind = "|".join(parts[1:-3]), parts[-3], parts[-2], _kind_words(parts[-1])
        if a == "?" or b == "?":
            return f"read in {obj}: {kind}" if obj != "?" else f"read in the data: {kind}"
        return f"{a} of {obj} with {b}: {kind}"
    if parts[0] == "value" and len(parts) >= 3:
        return f"new {parts[1]} values ({'|'.join(parts[2:])})"
    if parts[0] == "tag" and len(parts) == 2:
        i = int(parts[1]) if parts[1].isdigit() else None
        return f"items under {(names or {}).get(i, f'value {parts[1]}') if i is not None else parts[1]}"
    if len(parts) >= 4:
        return f"{parts[-3]} → {parts[-2]}: {_kind_words(parts[-1])} ({'|'.join(parts[:-3])})"
    return str(key)


# --------------------------------------------------------------------------------------------------------------- #
# the rules
# --------------------------------------------------------------------------------------------------------------- #
def _context() -> dict[str, Any] | None:
    """What the rules read of the saved overview (None: nothing saved): {value id: project keys}, the projects'
    names, the pairs of projects it links (either way, with the link's own direction for the reason), the pairs
    kept apart."""
    from supagent.knowledge import overview

    row = overview._row()  # pylint: disable=protected-access
    if row is None or row.saved_at is None or not isinstance(row.structure, dict):
        return None
    s = row.structure
    names = {str(p.get("key")): str(p.get("name") or p.get("key")) for p in s.get("projects") or []
             if isinstance(p, dict)}
    linked: dict[frozenset, tuple[str, str]] = {}
    for x in s.get("links") or []:
        if isinstance(x, dict) and x.get("from") != x.get("to"):
            linked.setdefault(frozenset((str(x.get("from")), str(x.get("to")))), (str(x["from"]), str(x["to"])))
    apart: dict[frozenset, tuple[str, str]] = {}
    for x in s.get("apart") or []:
        if isinstance(x, list) and len(x) == 2 and x[0] != x[1]:
            apart.setdefault(frozenset((str(x[0]), str(x[1]))), (str(x[0]), str(x[1])))
    return {"project_of": overview.project_of(), "names": names, "linked": linked, "apart": apart}


def rule_verdict(item: Any, ctx: dict[str, Any] | None = None) -> tuple[str, str] | None:
    """(verdict, reason) the saved overview gives an item, or None (the rules cannot tell). In this order: a link
    both of whose ends are in one project fits; ends in two projects the overview links fits; ends in two projects
    kept apart contradicts; a waiting value the admin listed in a project's parts fits. `ctx`: _context(), read
    once for many items."""
    from supagent.models import Facet, Link

    ctx = ctx if ctx is not None else _context()
    if not ctx:
        return None
    po, names = ctx["project_of"], ctx["names"]

    def name(key: str) -> str:
        return names.get(key, key)

    if isinstance(item, Link):
        a, b = _fid(item.a_ref), _fid(item.b_ref)
        pa, pb = po.get(a, set()) if a is not None else set(), po.get(b, set()) if b is not None else set()
        if not pa or not pb:
            return None
        both = sorted(pa & pb)
        if both:
            return "fits", f"both in {name(both[0])}"
        pairs = [frozenset((x, y)) for x in sorted(pa) for y in sorted(pb)]
        for pair in pairs:
            if pair in ctx["linked"]:
                x, y = ctx["linked"][pair]
                return "fits", f"{name(x)} → {name(y)} in your overview"
        for pair in pairs:
            if pair in ctx["apart"]:
                x, y = ctx["apart"][pair]
                return "contradicts", f"you said {name(x)} and {name(y)} do not interact"
        return None
    if isinstance(item, Facet):
        keys = sorted(po.get(item.id) or ())
        if item.status == WAITING and keys:
            return "fits", f"you listed it under {', '.join(name(k) for k in keys)}"
    return None


# --------------------------------------------------------------------------------------------------------------- #
# the waiting items
# --------------------------------------------------------------------------------------------------------------- #
def _query(model: Any, *what: Any) -> Any:
    """The waiting items of one kind; a tag only under an approved value (To review lists only those)."""
    from supagent.models import Facet, Tag

    q = db.session.query(*what).filter(model.status == WAITING)
    if model is Tag:
        q = q.join(Facet, Facet.id == Tag.facet_id).filter(Facet.status == "approved")
    return q


def _waiting() -> list[tuple[str, Any]]:
    """(ref, item) of every waiting value, link and tag, in id order."""
    from supagent.models import Facet, Link, Tag

    out: list[tuple[str, Any]] = []
    for prefix, model in (("facet", Facet), ("link", Link), ("tag", Tag)):
        out += [(f"{prefix}:{x.id}", x) for x in _query(model, model).order_by(model.id)]
    return out


def _waiting_refs() -> set[str]:
    from supagent.models import Facet, Link, Tag

    out: set[str] = set()
    for prefix, model in (("facet", Facet), ("link", Link), ("tag", Tag)):
        out |= {f"{prefix}:{i}" for (i,) in _query(model, model.id)}
    return out


WRITE_CHUNK = 200                # rows written per transaction


def _write(rows: list[dict[str, Any]]) -> None:
    """The rows upserted by item_ref, in short transactions (query-level: an item decided and its row deleted
    meanwhile is not written back from a row read before; a row inserted meanwhile by another sort is updated)."""
    from sqlalchemy.exc import IntegrityError

    from supagent.models import Triage

    for at in range(0, len(rows), WRITE_CHUNK):
        for r in rows[at:at + WRITE_CHUNK]:
            values = {k: v for k, v in r.items() if k != "item_ref"}
            if not db.session.query(Triage).filter(Triage.item_ref == r["item_ref"]).update(
                    values, synchronize_session=False):
                try:
                    with db.session.begin_nested():
                        db.session.add(Triage(**r))
                except IntegrityError:            # inserted meanwhile: updated
                    db.session.query(Triage).filter(Triage.item_ref == r["item_ref"]).update(
                        values, synchronize_session=False)
        db.session.commit()


def _facets_of(items: list[tuple[str, Any]]) -> dict[int, Any]:
    """{id: Facet} of the waiting values, the links' ends and the tags' values."""
    from supagent.models import Facet, Link, Tag

    out = {x.id: x for _r, x in items if isinstance(x, Facet)}
    want = set()
    for _r, x in items:
        if isinstance(x, Link):
            want |= {i for i in (_fid(x.a_ref), _fid(x.b_ref)) if i is not None}
        elif isinstance(x, Tag):
            want.add(x.facet_id)
    want = sorted(want - set(out))
    for at in range(0, len(want), IN_CHUNK):
        out.update({f.id: f for f in db.session.query(Facet).filter(Facet.id.in_(want[at:at + IN_CHUNK]))})
    return out


def _titles(items: list[tuple[str, Any]], facets: dict[int, Any]) -> dict[str, str]:
    """The titles of To review's cards: a value "name (category)", a link "a → b (kind)", a tag "item → value"."""
    from supagent.models import Facet, Link, Tag
    from supagent.views import _ref_titles  # pylint: disable=import-outside-toplevel   (the cards' own titles)

    refs = []
    for _r, x in items:
        if isinstance(x, Link):
            refs += [x.a_ref, x.b_ref]
        elif isinstance(x, Tag):
            refs.append(x.ref)
    named = _ref_titles(refs)
    out = {}
    for ref, x in items:
        if isinstance(x, Facet):
            out[ref] = f"{x.value} ({x.facet})"
        elif isinstance(x, Link):
            out[ref] = f"{named.get(x.a_ref, x.a_ref)} → {named.get(x.b_ref, x.b_ref)} ({x.kind})"
        elif isinstance(x, Tag):
            f = facets.get(x.facet_id)
            out[ref] = f"{named.get(x.ref, x.ref)} → {f.value if f is not None else x.facet_id}"
    return out


# --------------------------------------------------------------------------------------------------------------- #
# the LLM, once per group
# --------------------------------------------------------------------------------------------------------------- #
PROMPT = ("You help the admin of a software system review what was learned about it. The admin described the system "
          "in an overview. A group of items waits for review: links between parts, new values of a category, or "
          "items put under a value, all proposed the same way. Say whether the group fits the overview, contradicts "
          "it, or whether the overview cannot tell. Use only the overview and the examples; when the overview says "
          "nothing about them, answer unknown. Answer with JSON only: "
          "{\"verdict\": \"fits\" | \"contradicts\" | \"unknown\", \"reason\": \"one short sentence\"}.")


def _ask(llm: Any, run_id: int | None, content: str, key: str, count: int, examples: list[str]) -> tuple[str, str]:
    from supagent.llm import _json_at, llm_task

    said = ["The overview:", content[:OVERVIEW_CHARS] or "(empty)", "",
            f"The group: {words(key)} ({key}), {count} item(s). Examples:", *[f"- {e}" for e in examples]]
    with llm_task("triage", run_id=run_id):
        msg = llm.chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(said)}],
                       max_tokens=300)
    got = _json_at(str((msg or {}).get("content") or ""), 0)
    if not isinstance(got, dict) or str(got.get("verdict") or "").strip().lower() not in VERDICTS:
        raise ValueError("the LLM's answer could not be read")
    reason = str(got.get("reason") or "").strip()[:500]
    return str(got["verdict"]).strip().lower(), reason or "the LLM's reading of your overview"


def _llm(llm: Any | None) -> Any | None:
    if llm is not None:
        return llm
    try:
        from supagent.llm import LLM

        return LLM()
    except Exception:  # pylint: disable=broad-except   (LLMError: not configured; the rules alone then)
        return None


# --------------------------------------------------------------------------------------------------------------- #
# the sort
# --------------------------------------------------------------------------------------------------------------- #
def sort(run_id: int | None = None, steps: Any = None, llm: Any | None = None) -> dict:
    """Every waiting link, value and tag gets its row against the saved overview (written again when there is one),
    the rows of items no longer waiting are deleted; the rules first, then the LLM once per group for the items the
    rules left (at most triage.max_llm_calls; the largest groups first). Nothing saved: nothing done. Changes no
    value, link or tag."""
    import requests

    from supagent import settings
    from supagent.knowledge import overview
    from supagent.knowledge.stopping import check
    from supagent.llm import EmptyAnswer, LLMError
    from supagent.models import Triage

    out: dict[str, Any] = {"items": 0, "groups": 0, "fits": 0, "contradicts": 0, "unknown": 0, "llm_calls": 0}
    h = overview.saved_hash()
    ctx = _context() if h else None
    if not h or ctx is None:
        out["skipped"] = "no overview saved"
        return out
    items = _waiting()
    facets = _facets_of(items)
    rows = {r.item_ref: r for r in db.session.query(Triage)}
    gone = sorted(set(rows) - {ref for ref, _x in items})
    # a group the LLM answered against this overview keeps its answer (its new items too): not asked again
    answered = {r.group_key: (r.verdict, r.reason) for ref, r in rows.items()
                if r.by == "llm" and r.overview_hash == h and ref not in gone}
    for at in range(0, len(gone), IN_CHUNK):
        db.session.query(Triage).filter(Triage.item_ref.in_(gone[at:at + IN_CHUNK])).delete(synchronize_session=False)
    key_of: dict[str, str] = {}
    verdict: dict[str, tuple[str, str, str]] = {}            # ref: (verdict, reason, by)
    left: dict[str, list[tuple[str, Any]]] = {}               # group: its items the rules left
    for ref, x in items:
        key_of[ref] = group_key(x, facets)
        got = rule_verdict(x, ctx)
        if got is not None:
            verdict[ref] = (got[0], got[1], "rules")
        else:
            left.setdefault(key_of[ref], []).append((ref, x))
    order = sorted(left, key=lambda k: (-len(left[k]), k))
    ask = [k for k in order if k not in answered]
    model = _llm(llm) if ask else None
    down: str | None = None
    # (0.12.1) one probe before the first question, for the LLM built here only (a given one is the caller's)
    if model is not None and llm is None and getattr(model, "base", None):
        from supagent.llm import reachable

        up, why = reachable(model.base)
        if not up:
            down = f"the LLM is not reachable (probe): {why}"
            out["llm_error"] = down
            log.warning("supagent triage: %s", down)
    bound = max(0, int(settings.get("triage.max_llm_calls") or 0))
    titles = _titles([it for k in ask for it in left[k][:LLM_EXAMPLES]], facets) if model is not None else {}
    for k in ask if model is not None else ():              # a link with where it was read
        for ref, x in left[k][:LLM_EXAMPLES]:
            said = " ".join(str(getattr(x, "evidence", None) or "").split())[:300]
            if said:
                titles[ref] = f"{titles.get(ref, ref)}: {said}"
    content = (overview.saved_content() or "") if model is not None else ""
    db.session.commit()                                   # the deletes: nothing held while the LLM answers
    for n, key in enumerate(order):
        group = left[key]
        if key in answered:
            v, why = answered[key]
            for ref, _x in group:
                verdict[ref] = (v, why, "llm")
            continue
        if model is None:
            why = NO_LLM
        elif down is not None:
            why = f"not looked at: {down}" if down.startswith("the LLM is not reachable (probe)") else \
                f"not looked at: the LLM could not be reached ({down})"
        elif out["llm_calls"] >= bound:
            why = LIMIT
        else:
            check()                                           # Stop: between two questions
            if steps is not None:
                steps.progress(f"the LLM: group {n + 1} of {len(order)}")
            out["llm_calls"] += 1
            try:
                v, why = _ask(model, run_id, content, key, len(group),
                              [titles.get(ref, ref) for ref, _x in group[:LLM_EXAMPLES]])
                for ref, _x in group:
                    verdict[ref] = (v, why, "llm")
                continue
            except Exception as ex:  # pylint: disable=broad-except   (the group stays unknown)
                log.warning("supagent triage: the group %s: %s", key, str(ex)[:300])
                if (isinstance(ex, (LLMError, OSError, requests.RequestException))
                        and not isinstance(ex, EmptyAnswer)):
                    down = str(ex)[:200] or type(ex).__name__  # unreachable: the other groups are not asked
                    out["llm_error"] = down
                    why = f"not looked at: the LLM could not be reached ({down})"
                else:
                    why = "the LLM's answer could not be read"
        for ref, _x in group:
            verdict[ref] = ("unknown", why, "none")       # no judgement: not looked at, or the LLM failed
    now = dt.datetime.utcnow()
    still = _waiting_refs()                               # decided while the LLM answered: no row
    write = []
    for ref in key_of:
        if ref not in still:
            continue
        v, why, by = verdict[ref]
        write.append({"item_ref": ref, "verdict": v, "group_key": key_of[ref], "reason": why, "overview_hash": h,
                      "by": by, "at": now})
        out[v] += 1
    _write(write)
    out["items"], out["groups"] = len(write), len({key_of[r["item_ref"]] for r in write})
    return out


def run_sort(reason: str = "manual") -> dict:
    """The sort as a run of its own (kind "triage", listed with the others, its step and counts, Stop works): never
    beside another run; nothing to do (no overview saved) is no run."""
    from supagent.llm import background

    with background():
        return _run_sort(reason)


def _run_sort(reason: str) -> dict:
    import time
    import traceback

    from supagent.knowledge import learner, overview
    from supagent.knowledge.stopping import LearningStopped, watching
    from supagent.models import Run

    if not overview.saved_hash():
        return {"run": None, "status": "skipped", "reason": "no overview saved"}
    busy = learner.running_run()
    run_id = learner._start_run(reason, kind="triage") if busy is None else None  # pylint: disable=protected-access
    if run_id is None:
        busy = busy or learner.running_run()
        return {"run": busy.id if busy else None, "status": "skipped",
                "reason": f"run {busy.id} is still {busy.status}" if busy else "another run started at the same time"}
    stats: dict[str, Any] = {}
    status, error = "done", None
    t0 = time.time()
    steps = learner.Steps(run_id, stats)
    try:
        with watching(run_id):
            steps.begin("sort against the overview")
            stats["triage"] = sort(run_id, steps)
            steps.end(**step_counts(stats["triage"]))
            if stats["triage"].get("llm_error"):
                status = "partial"
    except LearningStopped:
        db.session.rollback()
        status, error = "stopped", "stopped by an admin"
        steps.interrupted("stopped by an admin")
    except Exception as ex:  # pylint: disable=broad-except
        db.session.rollback()
        log.exception("supagent triage: run %s failed", run_id)
        status, error = "error", "".join(traceback.format_exception_only(type(ex), ex))[-2000:]
        steps.interrupted(error)
    stats["seconds"] = round(time.time() - t0, 1)
    use = learner.llm_use(run_id)
    if use:
        stats["llm_use"] = use
    run = db.session.get(Run, run_id)
    run.status, run.error, run.stats, run.finished_at = status, error, stats, dt.datetime.utcnow()
    db.session.commit()
    return {"run": run_id, "status": status, "error": error, **stats}


def step_counts(res: dict) -> dict:
    """What the step "sort against the overview" shows of a sort."""
    keys = ("items", "groups", "fits", "contradicts", "unknown", "llm_calls", "llm_error", "skipped")
    return {k: res[k] for k in keys if k in res}


# --------------------------------------------------------------------------------------------------------------- #
# the piles
# --------------------------------------------------------------------------------------------------------------- #
def piles(limit_groups: int = 200) -> dict:
    """The sorted items of To review: per verdict, its groups (key, words, count, the most common reason, 3 examples,
    use), the most used first (_use), then the largest, at most limit_groups per pile. The rows of items no longer
    waiting (decided since) are left out; nothing is written (a read). Stale: rows sorted against another overview
    than the saved one ("Sort again"). Unsorted: the waiting items with no row (proposed after the last sort)."""
    from supagent.knowledge import overview
    from supagent.models import Facet, Link, Tag, Triage

    h = overview.saved_hash()
    rows = db.session.query(Triage).order_by(Triage.id).all()
    waiting = _waiting_refs()
    rows = [r for r in rows if r.item_ref in waiting]
    unsorted = len(waiting - {r.item_ref for r in rows})    # (0.12.0) proposed since the last sort: in no pile
    stale = any(r.overview_hash != h for r in rows)
    by_group: dict[tuple[str, str], list[Any]] = {}
    for r in rows:
        by_group.setdefault((r.verdict if r.verdict in VERDICTS else "unknown", str(r.group_key or "")), []).append(r)

    def num(ref: str) -> int:
        tail = ref.split(":", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    use = _use(by_group)
    shown: dict[str, list[tuple[str, list[Any]]]] = {v: [] for v in VERDICTS}
    for (v, key), rs in sorted(by_group.items(), key=lambda kv: (-use[kv[0]], -len(kv[1]), kv[0][1])):
        if len(shown[v]) < limit_groups:               # (0.12.0) used first, then the largest
            shown[v].append((key, rs))
    # the examples: the first items of each shown group, by id (one query per kind)
    first = {(v, key): sorted((r.item_ref for r in rs), key=lambda ref: (ref.split(":", 1)[0], num(ref)))[:SHOWN_EXAMPLES]
             for v in VERDICTS for key, rs in shown[v]}
    want: dict[str, list[int]] = {}
    for refs in first.values():
        for ref in refs:
            want.setdefault(ref.split(":", 1)[0], []).append(num(ref))
    items: list[tuple[str, Any]] = []
    for prefix, model in (("facet", Facet), ("link", Link), ("tag", Tag)):
        ids = sorted(set(want.get(prefix) or []))
        for at in range(0, len(ids), IN_CHUNK):
            items += [(f"{prefix}:{x.id}", x) for x in db.session.query(model).filter(model.id.in_(ids[at:at + IN_CHUNK]))]
    tag_values = {int(k.split("|")[1]) for v in VERDICTS for k, _rs in shown[v]
                  if k.startswith("tag|") and k.split("|")[1].isdigit()}
    facets = _facets_of(items)
    missing = sorted(tag_values - set(facets))
    if missing:
        facets.update({f.id: f for f in db.session.query(Facet).filter(Facet.id.in_(missing))})
    titles = _titles(items, facets)
    names = {i: f"{f.value} ({f.facet})" for i, f in facets.items()}
    out = {v: [{"key": key, "words": words(key, names), "count": len(rs),
                "reason": Counter(str(r.reason or "") for r in rs).most_common(1)[0][0],
                "examples": [titles.get(ref, ref) for ref in first[(v, key)]], "use": use[(v, key)]}
               for key, rs in shown[v]] for v in VERDICTS}
    return {"overview_hash": h, "stale": stale, "unsorted": unsorted, "piles": out}


def _ids(refs: Any, prefix: str) -> list[int]:
    return sorted({int(r.split(":", 1)[1]) for r in refs
                   if r.startswith(prefix + ":") and r.split(":", 1)[1].isdigit()})


def _use(by_group: dict[tuple[str, str], list[Any]]) -> dict[tuple[str, str], int]:
    """(0.12.0) How much the agent's answers relied on a group: the answers given the map pieces (map:<id>) of its
    approved values (a link's ends, a tag's value; a waiting value has no piece yet), plus, for a group read from the
    data, the answers whose queries read its object (data:<database id>:<object>)."""
    from supagent.knowledge.ranking import MAP_GIVEN, usefulness
    from supagent.models import Facet, KObject, Link, Source

    ends: dict[int, tuple[str, str]] = {}
    link_ids = _ids((r.item_ref for rs in by_group.values() for r in rs), "link")
    for at in range(0, len(link_ids), IN_CHUNK):
        ends.update({i: (a, b) for i, a, b in db.session.query(Link.id, Link.a_ref, Link.b_ref)
                     .filter(Link.id.in_(link_ids[at:at + IN_CHUNK]))})
    values: dict[tuple[str, str], set[int]] = {}
    objects: dict[tuple[str, str], str] = {}
    for g, rs in by_group.items():
        key = g[1]
        mine: set[int] = set()
        for i in _ids((r.item_ref for r in rs), "link"):
            mine |= {f for f in (_fid(ref) for ref in ends.get(i, ())) if f is not None}
        parts = key.split("|")
        if parts[0] == "tag" and len(parts) == 2 and parts[1].isdigit():
            mine.add(int(parts[1]))
        if parts[0] == "data" and len(parts) >= 5 and "|".join(parts[1:-3]) not in ("", "?"):
            objects[g] = "|".join(parts[1:-3])
        values[g] = mine
    every = sorted(set().union(*values.values())) if values else []
    approved: set[int] = set()
    for at in range(0, len(every), IN_CHUNK):
        approved |= {i for (i,) in db.session.query(Facet.id).filter(Facet.id.in_(every[at:at + IN_CHUNK]),
                                                                     Facet.status == "approved")}
    names = sorted(set(objects.values()))
    dbs: dict[str, set[int]] = {}
    for at in range(0, len(names), IN_CHUNK):
        for name, dbid in (db.session.query(KObject.name, Source.database_id)
                           .join(Source, Source.id == KObject.source_id)
                           .filter(KObject.name.in_(names[at:at + IN_CHUNK])).distinct()):
            dbs.setdefault(name, set()).add(dbid)
    data_refs = {g: {f"data:{d}:{obj}"[:128] for d in dbs.get(obj, ())} for g, obj in objects.items()}
    refs = sorted({f"{MAP_GIVEN}{i}" for i in approved} | set().union(set(), *data_refs.values()))
    u: dict[str, dict[str, Any]] = {}
    for at in range(0, len(refs), IN_CHUNK):
        u.update(usefulness(refs[at:at + IN_CHUNK]))
    return {g: sum((u.get(f"{MAP_GIVEN}{i}") or {}).get("given", 0) for i in values[g] if i in approved)
            + sum((u.get(ref) or {}).get("used", 0) for ref in data_refs.get(g, ())) for g in by_group}


# --------------------------------------------------------------------------------------------------------------- #
# the group decisions
# --------------------------------------------------------------------------------------------------------------- #
def _plan(group_key: str, verdict: str, approve: bool) -> dict[str, list[Any]]:
    """What deciding a group does (its key and pile): its items still waiting whose rows are of that pile, and, to
    approve links, their end values still waiting (each once; a link's end is in use with it)."""
    from supagent.models import Facet, Link, Tag, Triage

    want = verdict if verdict in VERDICTS else "unknown"
    rows = [ref for ref, v in db.session.query(Triage.item_ref, Triage.verdict).filter(
        Triage.group_key == str(group_key or "")) if (v if v in VERDICTS else "unknown") == want]
    refs = set(rows) & _waiting_refs()                    # never an item decided before

    def read(model: Any, prefix: str) -> list[Any]:
        ids = _ids(refs, prefix)
        out = []
        for at in range(0, len(ids), IN_CHUNK):
            out += (db.session.query(model).filter(model.id.in_(ids[at:at + IN_CHUNK]), model.status == WAITING)
                    .order_by(model.id).all())
        return out

    plan = {"links": read(Link, "link"), "values": read(Facet, "facet"), "tags": read(Tag, "tag")}
    if approve and plan["links"]:
        have = {f.id for f in plan["values"]}
        end_ids = sorted({i for x in plan["links"] for i in (_fid(x.a_ref), _fid(x.b_ref))
                          if i is not None and i not in have})
        for at in range(0, len(end_ids), IN_CHUNK):
            plan["values"] += (db.session.query(Facet).filter(Facet.id.in_(end_ids[at:at + IN_CHUNK]),
                                                               Facet.status == WAITING).order_by(Facet.id).all())
    return plan


def _removed_with(plan: dict[str, list[Any]]) -> dict[str, int]:
    """(0.12.0) What rejecting the plan's values removes with them (facets.drop_with_value): their links and tags not
    rejected, approved ones included, each once; the plan's own links are rejected before (decide) and stay."""
    from sqlalchemy import or_

    from supagent.models import Link, Tag

    ids = sorted({f.id for f in plan["values"]})
    own = {x.id for x in plan["links"]}
    links: set[int] = set()
    tags: set[int] = set()
    for at in range(0, len(ids), IN_CHUNK):
        chunk = ids[at:at + IN_CHUNK]
        refs = [f"facet:{i}" for i in chunk]
        links |= {i for (i,) in db.session.query(Link.id).filter(or_(Link.a_ref.in_(refs), Link.b_ref.in_(refs)),
                                                                  Link.status != "rejected")}
        tags |= {i for (i,) in db.session.query(Tag.id).filter(Tag.facet_id.in_(chunk), Tag.status != "rejected")}
    return {"links_removed": len(links - own), "tags_removed": len(tags)}


def preview(group_key: str, verdict: str, approve: bool) -> dict:
    """What decide() would change, counted, changing nothing (the confirmation says it); to reject, also what goes
    with its values (links_removed, tags_removed)."""
    plan = _plan(group_key, verdict, approve)
    return {**{k: len(v) for k, v in plan.items()}, **({} if approve else _removed_with(plan))}


def decide(group_key: str, verdict: str, approve: bool, by: str) -> dict:
    """An admin's decision on a whole group (its key and pile), by the cards' own code path (facets): approve, its
    links (with their waiting end values), values and tags approved; reject, its links rejected (their ends stay
    waiting), values rejected (their links and items with them), tags rejected. Only its items still waiting;
    their triage rows go. Counted as preview() counts (with, to reject, what went with its values)."""
    from supagent.knowledge import facets as F

    plan = _plan(group_key, verdict, approve)
    removed = {} if approve else _removed_with(plan)      # counted before anything changes, as preview() counts
    if approve:
        for f in plan["values"]:                          # the ends first: the links join values in use; the
            if f.status == WAITING:                       # value alone (its other parts and tags: their own groups)
                F.approve_value(f, by, cascade=False)
    for x in plan["links"]:                               # (one approve_parts approved already: the same again)
        F.decide_link(x, approve, by)
    if not approve:
        for f in plan["values"]:
            F.reject_value(f, by)
    for t in plan["tags"]:
        if t.status == WAITING:
            F.decide_tag(t, approve, by)
    F.after_decisions()
    return {**{k: len(v) for k, v in plan.items()}, **removed}
