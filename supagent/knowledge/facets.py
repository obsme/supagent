"""The categories of the knowledge (0.6). Every item the agent searches (catalog entries, team memories, documents,
Context pages, learned answers, indices and metric families) is classified by the LLM along a few facets whose
values are the deployment's own words, and the relations the texts state between items (a note about a table, a
report that depends on a job) are kept:

  aspect       functional (what the business means and counts) or technical (how the systems work): fixed
  subject      the business or technical subjects of the deployment
  application  the applications, systems and services
  component    the parts of them: jobs, servers, pricers, feeds...

Nothing is hard-coded about a domain: the values are seeded from what people wrote (catalog and document
categories), from the data (the values of fields named application, service, system, component) and proposed by
the LLM; a proposed value is used once an admin approves it (the Data dictionary's review). The LLM chooses among
the known values first. An item is classified again only when its text changes; the work runs with the daily
learning, within its LLM time.

The router (supagent.router) reads them as evidence; the store adds them to the words of each piece (a question
naming a subject finds its items) and they are shown in the Data dictionary.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import time
from collections import Counter
from typing import Any, Callable, Iterator

from superset import db

log = logging.getLogger(__name__)

FACETS = ("aspect", "subject", "application", "component")
# (0.10.10) what an AI's description may say a part is, to file it in the deployment's own category (never a team, a
# domain or an environment it is "for")
PART_KINDS = {"job", "store", "cache", "messaging", "broker", "object", "external", "dashboard", "alert", "dns",
              "certificate"}
BUILTIN = ("subject", "application", "component")
NAME_OK = re.compile(r"^[a-z][a-z0-9_ ]{1,23}$")


def editable() -> tuple[str, ...]:
    """The categories an admin adds values to and moves values between: subject, application, component and the
    deployment's own (categories.custom, and those categories.fields reads from the data)."""
    from supagent import settings

    extra: list[str] = []
    try:
        custom, fields = settings.get("categories.custom"), settings.get("categories.fields")
        extra += [str(x).strip().lower() for x in (custom if isinstance(custom, (list, tuple)) else [])]
        extra += [str(x).strip().lower() for x in (fields if isinstance(fields, dict) else {})]
    except Exception:  # pylint: disable=broad-except   (no settings table yet)
        pass
    return BUILTIN + tuple(dict.fromkeys(x for x in extra if NAME_OK.match(x) and x not in BUILTIN + ("aspect",)))


def field_rules() -> list[tuple[str, Any]]:
    """(category, compiled regex of field names) from categories.fields (bad patterns left out)."""
    from supagent import settings

    out = []
    fields = settings.get("categories.fields")
    for cat, rx in (fields if isinstance(fields, dict) else {}).items():
        cat = str(cat).strip().lower()
        if cat not in editable():
            continue
        try:
            out.append((cat, re.compile(str(rx), re.I)))
        except re.error:
            log.warning("supagent categories: bad field pattern for %s: %r", cat, rx)
    return out


K8S_APP_LABEL = re.compile(r"app[._]kubernetes[._]io[/._]name$", re.I)


def field_keys(name: str) -> tuple[str, ...]:
    """The names a field (or a metric label) is matched by in categories.fields: itself, and for the dotted fields of
    log and trace layouts (ECS, OpenTelemetry, Kubernetes, Jaeger) the part that says what it holds: its last segment
    (kubernetes.labels.app -> app; Kubernetes' app.kubernetes.io/name -> app), the object a ".name" field names (service.name, resource.service.name -> service;
    k8s.pod.name -> pod) and a camelCase segment in snake_case (process.serviceName -> service_name)."""
    name = name or ""
    out = [name]
    segs = [x for x in re.split(r"[.@/]", name) if x]
    if len(segs) >= 2:
        out.append(segs[-1])
        if segs[-1].lower() == "name":
            out.append(segs[-2])
    last = out[-1]
    snake = re.sub(r"(?<=[a-z0-9])([A-Z])", r"_\1", last).lower()
    if snake != last.lower():
        out.append(snake)
    if K8S_APP_LABEL.search(name):                         # app.kubernetes.io/name, as shippers spell it
        out.append("app")
    return tuple(dict.fromkeys(out))


def field_matches(rx: Any, name: str) -> bool:
    """A field or label name read by a category's pattern (field_keys)."""
    return any(rx.match(k) for k in field_keys(name))


ABOUT_CHARS = 300
ABOUT_BUILTIN = {"subject": "the business or technical subjects the knowledge is about",
                 "application": "the applications, systems and services",
                 "component": "the parts of the applications: jobs, pipelines, reports, modules"}


def about(all_of_them: bool = False) -> dict[str, str]:
    """What each category is, as an admin wrote it (categories.about); `all_of_them`: the built-in ones say what
    they are when nobody wrote it."""
    from supagent import settings

    try:
        raw = settings.get("categories.about")
    except Exception:  # pylint: disable=broad-except   (no settings table yet)
        raw = None
    cats = set(editable())
    out = {str(k).strip().lower(): " ".join(str(v).split())[:ABOUT_CHARS]
           for k, v in (raw if isinstance(raw, dict) else {}).items() if str(v or "").strip()}
    out = {k: v for k, v in out.items() if k in cats}
    if all_of_them:
        for k, v in ABOUT_BUILTIN.items():
            out.setdefault(k, v)
    return out


def set_about(category: str, text: str, by: str) -> str:
    """An admin writes (or clears) what a category is; the agent and the map follow at once."""
    from supagent import settings
    from supagent.knowledge.freshness import touch

    category = " ".join(str(category or "").lower().split())
    if category not in editable():
        raise ValueError(f"no category {category!r}")
    now = dict(about())
    text = " ".join(str(text or "").split())[:ABOUT_CHARS]
    if text:
        now[category] = text
    else:
        now.pop(category, None)
    settings.set_value("categories.about", now, by=by)
    touch()
    db.session.commit()
    return text


def review_all() -> bool:
    """categories.review_all: nothing the LLM finds is used before an admin approves it."""
    from supagent import settings

    try:
        return bool(settings.get("categories.review_all"))
    except Exception:  # pylint: disable=broad-except
        return False


def _inside_of(raw: Any, cats: Any) -> dict[str, str]:
    """{category: the category its values are inside} from categories.inside (`raw`) and categories.qualified, the
    known categories only, none inside itself (cycles kept: the callers check them)."""
    from supagent.knowledge.datalinks import qualified

    raw = {str(k).strip().lower(): " ".join(str(v or "").lower().split())
           for k, v in (raw if isinstance(raw, dict) else {}).items()}
    out = {c: p for c, p in qualified().items() if c not in raw}
    out.update({c: p for c, p in raw.items() if p})
    return {c: p for c, p in out.items() if c in cats and p in cats and c != p}


def _loops(m: dict[str, str], c: str) -> bool:
    seen, p = {c}, m.get(c)
    while p is not None:
        if p in seen:
            return True
        seen.add(p)
        p = m.get(p)
    return False


def inside() -> dict[str, str]:
    """The categories drawn inside another on the System map {category: the category its values are inside}
    (categories.inside, else the category a categories.qualified one is named after): display only. A category in a
    loop of them is left out (drawn as a column of its own)."""
    from supagent import settings

    try:
        raw = settings.get("categories.inside")
    except Exception:  # pylint: disable=broad-except   (no settings table yet)
        raw = None
    m = _inside_of(raw, set(editable()))
    for c in [c for c in m if _loops(m, c)]:
        m.pop(c, None)
    return m


def set_inside(category: str, parent: str, by: str) -> str:
    """A category drawn inside another on the System map ("": in a column of its own)."""
    from supagent import settings

    cats = editable()
    category = " ".join(str(category or "").lower().split())
    parent = " ".join(str(parent or "").lower().split())
    if category not in cats:
        raise ValueError("no such category: " + category)
    if parent and parent not in cats:
        raise ValueError("inside: one of " + ", ".join(c for c in cats if c != category))
    if parent == category:
        raise ValueError("a category is not inside itself (a value can be inside another of its category: link it "
                         "to the one it is part of)")
    raw = settings.get("categories.inside")
    raw = {str(k).strip().lower(): str(v or "").strip().lower() for k, v in (raw if isinstance(raw, dict) else {}).items()}
    raw[category] = parent
    if parent and _loops(_inside_of(raw, set(cats)), category):
        raise ValueError(f"{parent} is inside {category} already (directly or further down): not both ways")
    settings.set_value("categories.inside", raw, by=by)
    return parent


def _rename_inside(old: str, new: str | None, by: str) -> None:
    """categories.inside and categories.qualified after a category is renamed (`new`) or removed (None)."""
    from supagent import settings

    for key in ("categories.inside", "categories.qualified"):
        raw = settings.get(key)
        if not isinstance(raw, dict) or not raw:
            continue
        out = {}
        for k, v in raw.items():
            k, v = str(k).strip().lower(), str(v or "").strip().lower()
            if new is None and old in (k, v):
                continue
            out[new if k == old else k] = new if (v == old and new is not None) else v
        if out != {str(k).strip().lower(): str(v or "").strip().lower() for k, v in raw.items()}:
            settings.set_value(key, out, by=by)


def rank(category: str) -> int:
    """Wider first: subject, application, component, then the deployment's own in their order."""
    cats = list(editable())
    return cats.index(category) if category in cats else len(cats)


EDITABLE = BUILTIN       # the built-in ones; editable() adds the deployment's own
ASPECTS = ("functional", "technical")
LINK_KINDS = ("about", "depends_on", "part_of", "explains", "runs_on", "same_as")
BATCH = 8                   # items per LLM call
TEXT_CHARS = 1200
APP_FIELDS = re.compile(r"^(application|app|app_name|service|service_name|system|component|platform)$", re.I)
MAX_DATA_VALUES = 60        # a field with more values than this is not a list of applications
CONFIDENT = 0.7             # a tag or a link the LLM is this sure of (medium, high) is used at once: an admin reviews
#                             the new values, the low ones and the links that say two items are the same
REVIEWED_LINKS = ("same_as",)


def _hash(*parts: Any) -> str:
    return hashlib.sha256("\x1f".join(str(p or "") for p in parts).encode()).hexdigest()[:40]


def base_ref(ref: str) -> str:
    return (ref or "").split("#", 1)[0]


# --------------------------------------------------------------------------------------------- #
# the vocabulary
# --------------------------------------------------------------------------------------------- #
def same_name(column: Any, name: str) -> Any:
    """(0.11.0) A value's name matched as written, whatever its case: a "_" or a "%" in it is no pattern (ILIKE took
    "db_1" for "db01"); both sides lowered by the database (SQLite lowers no accented letter: "Équipe" is itself)."""
    from sqlalchemy import func

    return func.lower(column) == func.lower(str(name or ""))


def _ensure(facet: str, value: str, status: str, source: str, description: str | None = None,
            origin: str | None = None) -> Any:
    from supagent.models import Facet

    value = " ".join(str(value or "").split())[:128]
    if not value:
        return None
    f = (db.session.query(Facet).filter(Facet.facet == facet, same_name(Facet.value, value)).first())
    if f is None:
        f = Facet(facet=facet, value=value, status=status, source=source, description=description)
        db.session.add(f)
        db.session.flush()
    elif f.status == "proposed" and status == "approved":     # (never asked for when everything waits: seed())
        f.status, f.source = "approved", source
    if origin and origin not in (f.origins or []):
        f.origins = ((f.origins or []) + [origin])[-10:]          # where it comes from, the latest ten
    return f


def drop_with_value(f: Any) -> dict[str, int]:
    """(0.10.7) A value set aside (rejected, retired, removed by an admin): what waits on it or rests on it goes with
    it: the links drawn with it, proposed or approved (To review listed the proposed ones still), the items given to it
    ("its items lose it"), the other values' "same as" that name it. What a person refused stays: a refused link or
    item is what keeps it from being proposed again. What went, counted."""
    from sqlalchemy import or_

    from supagent.models import Facet, Link, Tag, Triage

    ref = f"facet:{f.id}"
    links = db.session.query(Link).filter(or_(Link.a_ref == ref, Link.b_ref == ref), Link.status != "rejected")
    tags = db.session.query(Tag).filter(Tag.facet_id == f.id, Tag.status != "rejected")
    gone = [f"link:{i}" for (i,) in links.with_entities(Link.id)] + [f"tag:{i}" for (i,) in tags.with_entities(Tag.id)]
    for at in range(0, len(gone), 500):                # (0.12.0) the items going leave To review's sorted groups
        db.session.query(Triage).filter(Triage.item_ref.in_(gone[at:at + 500])).delete(synchronize_session=False)
    out = {"links": links.delete(synchronize_session=False), "tags": tags.delete(synchronize_session=False),
           "same_as": 0}
    for o in db.session.query(Facet).filter(Facet.suggested.isnot(None), Facet.id != f.id):
        sug = dict(o.suggested or {})
        if sug.get("same_as") == f.id:
            sug.pop("same_as")
            o.suggested = sug or None
            out["same_as"] += 1
    return out


def merge_value(f: Any, to: Any) -> None:
    """Value f joins value `to` (of the same category or another): its items move there (once each), its name
    becomes one of the other's names, f goes. Into an approved value, the items the LLM was sure of are used at
    once, as when a value is approved (they were waiting for f's approval; the unsure ones stay to review): the
    merged value's count follows at once."""
    from supagent.models import Tag

    for t in db.session.query(Tag).filter(Tag.facet_id == f.id):
        if db.session.query(Tag).filter(Tag.ref == t.ref, Tag.facet_id == to.id).first() is None:
            t.facet_id = to.id
        else:
            db.session.delete(t)
    db.session.flush()
    if to.status == "approved" and not review_all():
        for t in db.session.query(Tag).filter(Tag.facet_id == to.id, Tag.status == "proposed"):
            if (t.confidence or 0) >= CONFIDENT:
                t.status = "approved"
    names = set(to.synonyms or []) | set(f.synonyms or [])
    if f.value.lower() != to.value.lower():
        names.add(f.value)
    to.synonyms = sorted(names)
    if not to.description and f.description:
        to.description = f.description
    move_links(f.id, to.id)                           # its links (part of, depends on...) are the other's now
    db.session.delete(f)


def named(value: str) -> bool:
    """A value of the data good enough to name an application: two characters or more, a letter among them (a
    code like A, 1 or 42 names nothing a question could say)."""
    v = str(value or "").strip()
    return len(v) >= 2 and any(ch.isalpha() for ch in v)


def seed() -> dict[str, int]:
    """The values the learning adds by itself. Approved at once: the aspects, and the categories people wrote (on
    a catalog entry, on a document, in the catalog for a metric). Found by the learning (0.9): the values of the
    data's category fields (categories.fields) and the categories it gave to the data's objects (the LLM's
    descriptions, the names' rules) wait for an admin in To review like the LLM's other proposals; with
    categories.review_all off they are used at once, as before. A value that exists is not changed here, except
    for where it is found in the data today (its origins: which field of which indices, which label of which
    metrics)."""
    from supagent.models import Doc, Entry, Facet, KObject

    n: dict[str, int] = {"aspect": 0, "subject": 0, "application": 0, "proposed": 0}
    found = "proposed" if review_all() else "approved"
    known = {(f, v.lower()) for f, v in db.session.query(Facet.facet, Facet.value)}

    def add(facet: str, value: str, status: str, source: str, origin: str) -> None:
        new = (facet, " ".join(str(value).split())[:128].lower()) not in known
        if _ensure(facet, value, status, source, origin=origin) is None:
            return
        n[facet] = n.get(facet, 0) + 1
        if new:
            known.add((facet, " ".join(str(value).split())[:128].lower()))
            n["proposed"] += status == "proposed"

    for a in ASPECTS:
        n["aspect"] += _ensure("aspect", a, "approved", "seed") is not None
    cats = {c for (c,) in db.session.query(Entry.category).filter(Entry.deleted_at.is_(None), Entry.category.isnot(None))}
    cats |= {c for (c,) in db.session.query(Doc.category).filter(Doc.category.isnot(None))}
    try:                                              # the categories the catalog gives to metrics: people wrote them
        from supagent.knowledge.catalog import load_catalog

        cats |= {str(spec["category"]) for spec in ((load_catalog().get("metrics") or {}).get("tables") or {}).values()
                 if isinstance(spec, dict) and spec.get("category")}
    except Exception:  # pylint: disable=broad-except
        log.warning("supagent categories: the catalog's categories: not read", exc_info=True)
    skip = ("context", "lab")
    wrote = {c.strip().lower() for c in cats if c and c.strip()}
    for c in sorted(x for x in cats if x and x.strip() and x.lower() not in skip):
        add("subject", c, "approved", "seed", "a category of the catalog")
    learned = {c for (c,) in db.session.query(KObject.category).filter(KObject.category.isnot(None),
                                                                       KObject.gone_at.is_(None))}
    from supagent.knowledge.naming import checked

    for c in sorted(x for x in learned if x and x.strip() and x.strip().lower() not in wrote and x.lower() not in skip):
        if checked("subject", c)[0] != " ".join(c.split()):
            continue                                  # (0.10.6.2) a phrase or a name over the limit: no subject
        add("subject", c, found, "seed" if found == "approved" else "llm",
            "a category the learning gave to objects of the data (their descriptions, their names)")
    n["values_read"], n["fields_read"] = 0, 0
    found_values, read = data_values()
    n["fields_read"] = read
    from supagent.knowledge.datalinks import qualified

    named_after = qualified()                         # a disk alone names nothing: made with its server (datalinks)
    found_values = {k: v for k, v in found_values.items() if k[0] not in named_after}
    n["moved_endpoints"] = _move_endpoints()          # (0.11.8) "web01:9100" filed as a server before: a component
    found_values, endpoints = _split_endpoints(found_values)
    if found_values:
        cats = sorted({cat for cat, _low in found_values})
        have: dict[tuple[str, str], Any] = {}
        for f in db.session.query(Facet).filter(Facet.facet.in_(cats)):
            have[(f.facet, " ".join(f.value.lower().split()))] = f
            for syn in f.synonyms or []:              # a name merged into a value is that value (0.9.5): the next
                have.setdefault((f.facet, " ".join(str(syn).lower().split())), f)   # run must not bring it back
        # (0.10.9.1) a value a person put in a subcategory (a category drawn inside this one) is the one the data
        # names: found there, not proposed again in the category above it
        within = inside()

        def above(k: str) -> list[str]:
            out: list[str] = []
            k = within.get(k, "")
            while k and k not in out:
                out.append(k)
                k = within.get(k, "")
            return out

        lower = [k for k in within if set(above(k)) & set(cats)]
        for f in db.session.query(Facet).filter(Facet.facet.in_(lower or ["-"])):
            for a in above(f.facet):
                if a in cats:
                    for name in [f.value] + [str(x) for x in (f.synonyms or [])]:
                        have.setdefault((a, " ".join(name.lower().split())), f)
        seen: dict[int, tuple[Any, list[str]]] = {}
        for (cat, low), slot in found_values.items():
            n["values_read"] += 1
            n[cat] = n.get(cat, 0) + 1
            f = have.get((cat, low))
            if f is None:
                f = Facet(facet=cat, value=slot["value"], status=found, source="data", origins=slot["origins"])
                db.session.add(f)
                have[(cat, low)] = f
                n["proposed"] += found == "proposed"
                continue
            if f.status == "rejected":
                continue                              # retired by an admin: left as it is
            if f.status == "proposed" and found == "approved":
                f.status, f.source = "approved", "data"
            seen.setdefault(id(f), (f, []))[1].extend(slot["origins"])     # (its names' origins together)
        for f, origins in seen.values():
            other = [o for o in (f.origins or []) if not str(o).startswith(("field ", "label "))]
            now = (other + list(dict.fromkeys(origins)))[:ORIGINS]
            if now != list(f.origins or []):          # where it is in the data today
                f.origins = now
    n["endpoints"] = _place_endpoints(endpoints, found)
    n["relations"] = relations_from_data()
    db.session.commit()
    return n


def _split_endpoints(found: dict[tuple[str, str], dict[str, Any]]
                     ) -> tuple[dict[tuple[str, str], dict[str, Any]], list[dict[str, Any]]]:
    """(0.11.8) The values read in a server category's fields and labels, those written with their port set apart
    (a component each, _place_endpoints) and their hosts in their place: the server web01 for web01:9100.
    (0.11.8.1) A server value with its port a person keeps (made by hand, put back after the move: what
    _move_endpoints, run before, left) stays a server value read in the data: no component of its name."""
    from supagent.knowledge.catkind import serverish
    from supagent.models import Facet

    out: dict[tuple[str, str], dict[str, Any]] = {}
    endpoints: list[dict[str, Any]] = []
    kept = {" ".join(f.value.lower().split()) for f in db.session.query(Facet).filter(
        Facet.status != "rejected", Facet.facet != "component", Facet.value.like("%:%"))
        if serverish(f.facet) and endpoint(f.value)}

    def put(key: tuple[str, str], slot: dict[str, Any]) -> None:
        prev = out.get(key)
        out[key] = slot if prev is None else {**prev, "origins": list(dict.fromkeys(prev["origins"] + slot["origins"]))[:ORIGINS]}

    for (cat, low), slot in found.items():
        ep = endpoint(slot["value"]) if serverish(cat) and low not in kept else None
        if ep is None:
            put((cat, low), slot)
            continue
        host, port, url = ep
        endpoints.append({"category": cat, "value": slot["value"], "host": host, "port": port, "url": url,
                          "origins": slot["origins"], "metrics": slot.get("metrics") or []})
        if not url:                                   # (0.11.8.1) a URL's host is a site's name, no server it makes
            put((cat, host.lower()), {"value": host, "origins": [f"{o} (the host of {slot['value']})"
                                                                 for o in slot["origins"][:2]]})
    return out, endpoints


def _shipper_value(name: str, prefix: str, role: str, status: str) -> Any:
    """(0.11.8) The component an exporter is: the one of that name on the map (node-exporter, "node exporter",
    node_exporter), else made. (0.11.8.1) Or the service shipping its own metrics (loki, mimir); a component or an
    application of that name."""
    from supagent.models import Facet

    key = re.sub(r"[\s_.-]+", "", name.lower())
    for cat in ("component", "application"):
        for f in db.session.query(Facet).filter(Facet.facet == cat, Facet.status != "rejected"):
            if re.sub(r"[\s_.-]+", "", (f.value or "").lower()) == key:
                return f
    what = (f"The service shipping its own {prefix} metrics." if role == "own" else
            f"The exporter shipping the {prefix} metrics.")
    return _ensure("component", name, status, "data", description=what, origin=f"what ships the metrics {prefix}")


def _endpoint_words(e: dict[str, Any], name: str | None, prefix: str | None, role: str | None) -> str:
    """(0.11.8.1) What an address the data reads is, said by the metrics it ships: an exporter of its host, a service
    shipping its own metrics, a target the blackbox exporter probes (its instance: the target, not the exporter)."""
    if e.get("url"):
        if role == "probe":
            return f"An address probed by the {name}: its {prefix} metrics."
        return "An address" + (f" of the {name}" if name else "") + (f": it ships the {prefix} metrics." if prefix
                                                                     else ".")
    at = f"{e['host']} (port {e['port']})"
    if role == "probe":
        return f"A component on {at}, probed by the {name}: its {prefix} metrics."
    if role == "own":
        return f"{name} on {at}: it ships its own {prefix} metrics."
    if name:
        return f"The {name} of {at}: it ships the {prefix} metrics."
    return f"A component on {at}" + (f": it ships the {prefix} metrics." if prefix else ".")


def _words_0118(e: dict[str, Any]) -> str | None:
    """(0.11.8.1) What 0.11.8 wrote of this address (its own words, to put right where no person reviewed them)."""
    if e.get("url"):
        return None
    name, prefix = _known_exporter(e["metrics"])
    return (f"The {name} of {e['host']} (port {e['port']}): it ships the {prefix} metrics." if name else
            f"A component on {e['host']} (port {e['port']})" + (f": it ships the {prefix} metrics." if prefix
                                                                else "."))


def _place_endpoints(endpoints: list[dict[str, Any]], status: str) -> int:
    """(0.11.8) Each value written with its port: a component (web01:9100), what it is said by its metrics (the
    node-exporter of web01 for node_*), running on its host (the server web01) and part of the exporter it is.
    Linked at once like the links a metric's labels show (categories.label_links), else proposed. (0.11.8.1) A
    service shipping its own metrics is part of that service (loki), a target the blackbox exporter probes of nothing;
    a URL is an address, on a server of its host's name only when the map has one. What 0.11.8 wrote of it otherwise
    (no person reviewed it) is put right: its words, a probed target's part_of the blackbox exporter."""
    from supagent import settings
    from supagent.models import Facet, Link

    auto = settings.get("categories.label_links")
    placed = 0
    for e in endpoints:
        name, prefix, role = what_ships(e["metrics"])
        what = _endpoint_words(e, name, prefix, role)
        comp = _ensure("component", e["value"], status, "data", description=what,
                       origin=(e["origins"] or [None])[0])
        if comp is None:
            continue
        if not comp.description or (comp.reviewed_by is None and comp.description == _words_0118(e)):
            comp.description = what
        placed += 1
        host = db.session.query(Facet).filter(Facet.facet == e["category"], same_name(Facet.value, e["host"])).first()
        on = "an address" if e.get("url") else "a server's name with its port"
        pairs = [(comp, host, "runs_on", f"{e['value']} ({on}): it runs on {e['host']}")]
        if role in ("exporter", "own"):
            pairs.append((comp, _shipper_value(name, prefix, role, status), PART_OF,
                          f"{e['value']} ships {'its own' if role == 'own' else 'the'} {prefix} metrics: the {name}"))
        elif role == "probe":                         # 0.11.8 made the target part of the blackbox exporter
            db.session.query(Link).filter(
                Link.a_ref == f"facet:{comp.id}", Link.kind == PART_OF, Link.source == "data",
                Link.reviewed_by.is_(None), Link.evidence == f"{e['value']} ships the {prefix} metrics: the {name}",
            ).delete(synchronize_session=False)
        for a, b, kind, why in pairs:
            _link_once(a, b, kind, why, auto)
    db.session.flush()
    return placed


def _link_once(a: Any, b: Any, kind: str, why: str, auto: Any) -> None:
    """(0.11.8) A link of an endpoint's (runs on its host, part of its exporter), once: made at once like the links
    a metric's labels show (categories.label_links), else proposed."""
    from supagent.models import Link

    if b is None or a.id == b.id or db.session.query(Link).filter(
            Link.a_ref == f"facet:{a.id}", Link.b_ref == f"facet:{b.id}", Link.kind == kind).first():
        return
    if auto:
        db.session.add(Link(a_ref=f"facet:{a.id}", b_ref=f"facet:{b.id}", kind=kind, status="approved",
                            source="data", confidence=1.0, evidence=why[:2000], seen_at=dt.datetime.utcnow()))
    else:
        suggest_link(a.id, b.id, kind, "data", why)


def _move_endpoints() -> int:
    """(0.11.8) The values the learning filed in a server category written with their port before 0.11.8
    ("web01:9100"): components now (the user's request; their links and items go with them, merged into a component
    of that name if there is one); a value a person made stays where it is. (0.11.8.1) Whatever the learning read
    them from (the data, the AI's classification, the documents: LEARNED); once each, a value a person put back in a
    server category stays there (its origins keep the move); a moved value runs on its host's server value. What the
    learning wrote of it as a server goes (no person reviewed it): the metrics it ships say what it is
    (_place_endpoints)."""
    from supagent import settings
    from supagent.knowledge.catkind import serverish
    from supagent.models import Facet

    auto = settings.get("categories.label_links")
    moved = 0
    for f in db.session.query(Facet).filter(Facet.source.in_(LEARNED), Facet.status != "rejected",
                                             Facet.facet != "component"):
        if not serverish(f.facet) or endpoint(f.value) is None or was_moved(f):
            continue
        was, (host, _port, url) = f.facet, endpoint(f.value)
        if f.reviewed_by is None:
            f.description = None
        twin = db.session.query(Facet).filter(Facet.facet == "component", same_name(Facet.value, f.value)).first()
        if twin is not None:
            merge_value(f, twin)
            f = twin
        else:
            f.facet = "component"
        if not was_moved(f):
            f.origins = ((f.origins or []) + [f"(0.11.8) moved from {was}: {MOVED_URL if url else MOVED}"])[-10:]
        server = db.session.query(Facet).filter(Facet.facet == was, Facet.status != "rejected",
                                                same_name(Facet.value, host)).first()
        on = "an address" if url else "a server's name with its port"
        _link_once(f, server, "runs_on", f"{f.value} ({on}): it runs on {host}", auto)
        moved += 1
    db.session.flush()
    return moved


def was_moved(f: Any) -> bool:
    """(0.11.8.1) Whether the learning moved this value out of a server category once (its origins say so)."""
    return any(MOVED in str(o) or MOVED_URL in str(o) for o in f.origins or [])


ORIGINS = 8                 # origins kept on a value
ORIGIN_NAMES = 3            # indices or metrics named in one of them
# (0.11.8) a value of a server category written with its port (Prometheus' instance "web01:9100") is no server (the
# user's request): its host is the server, the value a component on it, what it is said by the metrics it ships
ENDPOINT = re.compile(r"^(?P<host>[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?):(?P<port>\d{2,5})$")
SCRAPE_ONLY = re.compile(r"^(?:up|scrape_\w+|go_\w+|process_\w+|promhttp_\w+|python_\w+|net_conntrack_\w+|"
                         r"target_info|prometheus_target_\w+)$")   # what any scrape target has: says nothing of it
ENDPOINT_METRICS = 500      # metrics kept per value written with its port (to say what ships them)
MOVED = "a server's name with its port is a component on that server"   # (0.11.8) a moved value's origin says it
MOVED_URL = "an address (a URL) is a component, no server"               # (0.11.8.1) the same for a URL
LEARNED = ("data", "llm", "docs")   # (0.11.8.1) the learning's values: the data's, the AI's, the documents' reader's
# (0.11.8.1) an address written as a URL ("https://shop.example/health": a blackbox probe's target in Prometheus'
# instance) is no server either: an address the data reads, a component
URL_ENDPOINT = re.compile(r"^https?://(?P<host>[A-Za-z0-9](?:[\w.-]*[A-Za-z0-9])?)(?::(?P<port>\d{2,5}))?(?:[/?#]\S*)?$",
                          re.I)
# (0.11.8.1) what ships a family of metrics, beyond understand.EXPORTERS (the owner's: "not only web01:9100"): more
# exporters; the services shipping their own metrics, named as themselves (Loki's loki_*, Mimir's cortex_*); the
# probes, whose instance is the target probed, not the exporter (the blackbox exporter's probe_*)
MORE_EXPORTERS = {"oracledb_": "oracledb-exporter", "blackbox_": "blackbox-exporter", "mssql_": "mssql-exporter",
                  "memcached_": "memcached-exporter", "windows_": "windows-exporter", "snmp_": "snmp-exporter"}
OWN_METRICS = {"loki_": "loki", "promtail_": "promtail", "cortex_": "mimir", "mimir_": "mimir",
               "prometheus_": "prometheus", "alertmanager_": "alertmanager", "grafana_": "grafana", "tempo_": "tempo",
               "thanos_": "thanos", "otelcol_": "otel-collector", "etcd_": "etcd", "coredns_": "coredns",
               "traefik_": "traefik", "envoy_": "envoy", "consul_": "consul", "vault_": "vault", "minio_": "minio"}
PROBES = {"probe_": "blackbox-exporter"}
OWN_OVER = {"cortex_": ("loki_", "tempo_", "promtail_")}   # a family that says the service whatever the main one


def endpoint(value: Any) -> tuple[str, str | None, bool] | None:
    """(0.11.8.1) A value that is an address, no server's name: (its host, its port, whether a URL), as
    ("web01", "9100", False) for "web01:9100" and ("shop.example", None, True) for "https://shop.example/health";
    else None."""
    v = str(value or "")
    m = ENDPOINT.match(v)
    if m and 0 < int(m.group("port")) < 65536:
        return m.group("host"), m.group("port"), False
    m = URL_ENDPOINT.match(v)
    if m and (m.group("port") is None or 0 < int(m.group("port")) < 65536):
        return m.group("host"), m.group("port"), True
    return None


def host_of(value: Any) -> str | None:
    """(0.11.8) The host of a value written host:port ("web01" for "web01:9100"); (0.11.8.1) or a URL's
    ("shop.example" for "https://shop.example/health"); else None."""
    e = endpoint(value)
    return e[0] if e else None


def _main_prefix(metrics: Any) -> str | None:
    """The prefix most of these metrics have ("node_"), when one has half of them; the metrics every scrape target
    has (up, scrape_*, go_*, process_*) say nothing."""
    own = [str(m) for m in metrics or [] if not SCRAPE_ONLY.match(str(m))]
    heads = Counter(m.group(0).lower() for m in (re.match(r"[A-Za-z][A-Za-z0-9]*_", x) for x in own) if m)
    if not heads:
        return None
    prefix, n = heads.most_common(1)[0]
    return None if 2 * n < len(own) else prefix


def _known_exporter(metrics: Any) -> tuple[str | None, str | None]:
    """(0.11.8) The well-known exporter (understand.EXPORTERS) whose prefix most of these metrics have
    ("node-exporter" for node_*), with that prefix ("node_*"); (None, the prefix) or (None, None)."""
    from supagent.knowledge.understand import EXPORTERS

    prefix = _main_prefix(metrics)
    if prefix is None:
        return None, None
    names = sorted(k for k, ps in EXPORTERS.items() if prefix in ps)
    name = next((k for k in names if "exporter" in k), None) or (max(names, key=len) if names else None)
    if name and "exporter" not in name and name not in ("kube-state-metrics", "cadvisor", "kubelet"):
        name += "-exporter"                       # "mysqld" -> mysqld-exporter (the role and the job say "mysqld")
    return name, prefix + "*"


def what_ships(metrics: Any) -> tuple[str | None, str | None, str | None]:
    """(0.11.8.1) What ships these metrics, by the family most of them belong to: (its name, the prefix as
    "node_*", its role): "exporter" (node-exporter for node_*, oracledb-exporter, mongodb-exporter...), "own" (a
    service shipping its own metrics: loki for loki_*, mimir for cortex_*), "probe" (the blackbox exporter's probe_*:
    the value is the target it probes); (None, the prefix, None) for a family not known; (None, None, None)."""
    prefix = _main_prefix(metrics)
    if prefix is None:
        return None, None, None
    if prefix in OWN_OVER:                        # Loki and Tempo ship cortex_* too (their libraries): Mimir no loki_*
        prefix = next((p for p in OWN_OVER[prefix] if any(str(m).lower().startswith(p) for m in metrics)), prefix)
    if prefix in PROBES:
        return PROBES[prefix], prefix + "*", "probe"
    if prefix in OWN_METRICS:
        return OWN_METRICS[prefix], prefix + "*", "own"
    if prefix in MORE_EXPORTERS:
        return MORE_EXPORTERS[prefix], prefix + "*", "exporter"
    name, shown = _known_exporter(metrics)
    return name, shown, "exporter" if name else None


def shipped_by(metrics: Any) -> tuple[str | None, str | None]:
    """(0.11.8) What ships these metrics: (its name, their main prefix as "node_*"), as what_ships says."""
    name, prefix, _role = what_ships(metrics)
    return name, prefix


def data_values() -> tuple[dict[tuple[str, str], dict[str, Any]], int]:
    """The values the data has for each category read from fields (categories.fields), each once whatever the
    number of indices and metrics that carry the field or the label, with where it comes from:
    ({(category, value in lower case): {"value", "origins": [...]}}, fields and labels read).

    A label is kept once per metric by the learning (thousands of metrics have the label "host"): reading its
    values there again for every metric, with a query per value, took most of an hour on a platform; here every
    value is counted in memory and the categories are read and written once."""
    from supagent import settings
    from supagent.models import KObject, Source

    rules = field_rules()
    if not rules:
        return {}, 0
    cap = int(settings.get("categories.max_values") or 1000)
    kinds = ("field", "label")
    wanted: dict[str, list[str]] = {}
    for (name,) in db.session.query(KObject.name).filter(KObject.kind.in_(kinds), KObject.gone_at.is_(None)).distinct():
        cats = [cat for cat, rx in rules if field_matches(rx, name or "")]
        if cats:
            wanted[name] = cats
    if not wanted:
        return {}, 0
    names = dict(db.session.query(Source.id, Source.database_name))
    places: dict[tuple[str, str], dict[tuple[str, int, str], list[Any]]] = {}
    spelled: dict[tuple[str, str], str] = {}
    shipped: dict[tuple[str, str], set[str]] = {}         # (0.11.8) the metrics of a value written host:port
    from supagent.knowledge.catkind import serverish

    servers = {cat for cats in wanted.values() for cat in cats if serverish(cat)}
    read = 0
    rows = db.session.query(KObject.kind, KObject.name, KObject.parent, KObject.source_id, KObject.stats).filter(
        KObject.kind.in_(kinds), KObject.gone_at.is_(None), KObject.name.in_(list(wanted)))
    for kind, name, parent, source_id, stats in rows.yield_per(500):
        values = (stats or {}).get("values") or []
        if not values or (stats or {}).get("partial"):
            continue
        read += 1
        for cat in wanted[name]:
            if len(values) > (MAX_DATA_VALUES if cat == "application" else cap):
                continue
            for v in values:
                v = " ".join(str(v).split())[:128]
                if not named(v):
                    continue
                key = (cat, v.lower())
                spelled.setdefault(key, v)
                slot = places.setdefault(key, {}).setdefault((kind, source_id, name), [0, []])
                slot[0] += 1
                if len(slot[1]) < ORIGIN_NAMES:
                    slot[1].append(parent or "")
                if kind == "label" and cat in servers and parent and host_of(v):
                    got = shipped.setdefault(key, set())
                    if len(got) < ENDPOINT_METRICS:
                        got.add(parent)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, by_place in places.items():
        lines = []
        for (kind, source_id, name), (count, some) in sorted(by_place.items(), key=lambda x: (x[0][0] != "field", x[0][2], x[0][1])):
            what = "indices" if kind == "field" else "metrics"
            of = some[0] if count == 1 else f"{count:,} {what} such as {', '.join(sorted(some))}"
            if kind == "label" and count == 1:
                of = f"metric {of}"
            lines.append(f"{kind} {name} of {of}" + (f" ({names[source_id]})" if source_id in names else ""))
        out[key] = {"value": spelled[key], "origins": lines[:ORIGINS]}
        if key in shipped:
            out[key]["metrics"] = sorted(shipped[key])
    return out, read


def relations_from_data() -> int:
    """Two category fields of one index, two category labels of one metric's series (0.9.6): the values seen
    together are linked (datalinks.py: a metric's linked at once, an index's proposed to an admin in To review).
    Counted: the links made or proposed."""
    from supagent.knowledge.datalinks import apply

    got = apply()
    return got["proposed"] + got["linked"]


def vocabulary(with_proposed: bool = True) -> dict[str, list[dict[str, Any]]]:
    from supagent.models import Facet

    q = db.session.query(Facet).filter(Facet.status.in_(("approved", "proposed") if with_proposed else ("approved",)))
    out: dict[str, list[dict[str, Any]]] = {f: [] for f in ("aspect",) + editable()}
    for f in q.order_by(Facet.facet, Facet.value):
        out.setdefault(f.facet, []).append({"id": f.id, "value": f.value, "status": f.status,
                                            "description": f.description or "", "source": f.source})
    return out


# --------------------------------------------------------------------------------------------- #
# the items
# --------------------------------------------------------------------------------------------- #
def items() -> Iterator[dict[str, Any]]:
    """Every item to classify: its ref, kind, title and text (what the LLM reads)."""
    from supagent.knowledge.experience import USED
    from supagent.models import ContextPage, Doc, Entry, KObject, Memory, Note, Recipe

    for e in db.session.query(Entry).filter(Entry.deleted_at.is_(None), Entry.enabled.is_(True)):
        yield {"ref": f"entry:{e.id}", "kind": e.classification, "title": e.title, "text": e.content or ""}
    for m in db.session.query(Memory).filter(Memory.status == "active", Memory.scope == "team"):
        yield {"ref": f"memory:{m.id}", "kind": "memory", "title": (m.text or "")[:80], "text": m.text or ""}
    for d in db.session.query(Doc).filter(Doc.enabled.is_(True), Doc.content.isnot(None)):
        yield {"ref": f"doc:{d.id}", "kind": "document", "title": d.title or d.url or "", "text": d.content or ""}
    for n in db.session.query(Note).filter(Note.scope == "team"):          # a personal note stays its author's
        yield {"ref": f"note:{n.id}", "kind": "team note", "title": n.title or "", "text": n.text or ""}
    for p in db.session.query(ContextPage).filter(ContextPage.kind.is_distinct_from("rejected"),
                                                       ContextPage.slug.notin_(_llm_slugs()),
                                                       ContextPage.slug.notlike("grafana-%"),
                                                       ContextPage.slug.notlike("osd-%")):   # (0.10.10) texts
        #                                                 written in Grafana: no category's evidence
        yield {"ref": f"context:{p.id}", "kind": f"context ({p.section})", "title": p.title, "text": p.content or ""}
    for r in db.session.query(Recipe).filter(Recipe.status.in_(USED)):
        yield {"ref": f"recipe:{r.id}", "kind": "learned answer", "title": (r.question or "")[:120],
               "text": f"{r.question}\n{(r.query or '')[:600]}"}
    # the columns read only: a platform has tens of thousands of metrics, each with its statistics
    tops = db.session.query(KObject.id, KObject.kind, KObject.name, KObject.source_id, KObject.description,
                            KObject.backend_help).filter(KObject.kind.in_(("index", "metric")),
                                                         KObject.gone_at.is_(None)).all()
    kids: dict[tuple[int, str], list[str]] = {}
    for o in db.session.query(KObject.source_id, KObject.parent, KObject.name).filter(
            KObject.kind == "field", KObject.gone_at.is_(None)):
        kids.setdefault((o[0], o[1]), []).append(o[2])
    families: dict[str, list[Any]] = {}
    for o in tops:
        if o.kind == "index":
            fields = ", ".join(sorted(kids.get((o.source_id, o.name), []))[:40])
            yield {"ref": f"object:{o.id}", "kind": "index", "title": o.name,
                   "text": f"{o.description or ''}\nfields: {fields}"}
        else:
            families.setdefault(family_of(o.source_id, o.name), []).append(o)
    for fam, members in families.items():         # metrics: one item per family, never one per metric
        lines = [f"{m.name}: {(m.description or m.backend_help or '')[:120]}" for m in
                 sorted(members, key=lambda m: m.name)[:12]]
        yield {"ref": fam, "kind": "metric family", "title": fam.split(":", 2)[2] + "_*",
               "text": f"{len(members)} metrics, e.g.\n" + "\n".join(lines)}


def family_of(source_id: int, metric: str) -> str:
    return f"family:{source_id}:{(metric or '').split('_', 1)[0].lower()}"


def pending(limit: int = 10_000) -> list[dict[str, Any]]:
    """The items never classified, or whose text changed since."""
    from supagent.models import Classified

    done = dict(db.session.query(Classified.ref, Classified.content_hash))
    out = []
    for it in items():
        h = _hash(it["title"], it["text"][:TEXT_CHARS])
        if done.get(it["ref"]) != h:
            it["hash"] = h
            out.append(it)
            if len(out) >= limit:
                break
    return out


# --------------------------------------------------------------------------------------------- #
# classifying with the LLM
# --------------------------------------------------------------------------------------------- #
CLASSIFY_TOOL = {"type": "function", "function": {
    "name": "classify_items",
    "description": "The categories of each item, and the relations its text states.",
    "parameters": {"type": "object", "properties": {
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "ref": {"type": "string"},
            "aspect": {"type": "string", "enum": ["functional", "technical", "both"]},
            "subjects": {"type": "array", "items": {"type": "string"}},
            "applications": {"type": "array", "items": {"type": "string"}},
            "components": {"type": "array", "items": {"type": "string"}},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
            "links": {"type": "array", "items": {"type": "object", "properties": {
                "to": {"type": "string", "description": "the ref of another item of the list, or a table name"},
                "kind": {"type": "string", "enum": list(LINK_KINDS)}}, "required": ["to", "kind"]}}},
            "required": ["ref", "aspect"]}},
        "new_values": {"type": "array", "items": {"type": "object", "properties": {
            "facet": {"type": "string", "enum": ["subject", "application", "component"]},
            "value": {"type": "string"}, "description": {"type": "string"},
            "part_of": {"type": "array", "items": {"type": "string"},
                        "description": "known values this new one is part of (the applications a component belongs to, "
                                       "the subject of an application); several when it is shared"},
            "same_as": {"type": "string", "description": "a known value naming the same thing, if any"}},
            "required": ["facet", "value"]}},
        "known_value_parents": {"type": "array", "description": "what the texts say about known values: one is part of "
                                "others (a component of two applications)", "items": {"type": "object", "properties": {
                                    "value": {"type": "string"}, "part_of": {"type": "array", "items": {"type": "string"}}},
                                    "required": ["value", "part_of"]}}},
        "required": ["items"]}}}

CLASSIFY_SYSTEM = ("You classify pieces of knowledge of a company's data platform (catalog entries, notes, documents, "
                   "memories, learned answers, tables, metric families) so that questions reach the right ones. For "
                   "each item: aspect (functional: what the business means and counts; technical: how the systems "
                   "work; both), up to 3 subjects, the applications and the components it is about, and the "
                   "relations its text states to other items or tables (about, depends_on, part_of, explains, "
                   "runs_on). A component is a part of the systems (a service, a job or batch, a report, a "
                   "pipeline, a group of servers), never the name of a table, index, metric or field: those are "
                   "relations (about). An application is a business application or service of the team; a "
                   "monitoring tool (Prometheus, Grafana, an exporter), an infrastructure service (a DNS, a "
                   "directory, a proxy or a load balancer, a message broker, a CI server) or a database server is a "
                   "component; a library or a framework the code is built with (log4j, Spring, Jackson, lodash) is "
                   "no value at all. A value's name is the thing's name as the texts write it: one to three words, "
                   "30 characters at most, never a sentence, a description or a list. Use the known values below, "
                   "written exactly; when none fits, add a new value "
                   "in new_values with a short description (a general subject, never a single record), the known "
                   "values it is part of (a component of one application or several, an application of a subject) "
                   "and, when it names the same thing as a known value, that value (same_as). When a text says a "
                   "known value is part of other known values, give it in known_value_parents. Only what the text "
                   "says. Call classify_items once.")


def llm_categories() -> tuple[str, ...]:
    """The categories the LLM gives to items and proposes values for: the built-in ones and the deployment's own
    that are filled by hand. One of the deployment's own that is read from the data's fields (categories.fields:
    servers, hosts, environments...) takes its values from the data, where each is read once with the index and
    the field, or the metric and the label, it comes from: hundreds of names are neither a list for the LLM to
    choose in at every call, nor one for it to add to."""
    read = {c for c, _rx in field_rules()}
    return tuple(c for c in editable() if c in BUILTIN or c not in read)


def classify_tool() -> dict[str, Any]:
    """The tool with the deployment's own categories that are filled by hand (llm_categories) as well."""
    import copy

    tool = copy.deepcopy(CLASSIFY_TOOL)
    props = tool["function"]["parameters"]["properties"]
    cats = list(llm_categories())
    props["new_values"]["items"]["properties"]["facet"]["enum"] = cats
    own = [c for c in cats if c not in BUILTIN]
    if own:
        props["items"]["items"]["properties"]["others"] = {
            "type": "array", "description": "values of the other categories: " + ", ".join(own),
            "items": {"type": "object", "properties": {"category": {"type": "string", "enum": own},
                                                       "value": {"type": "string"}}, "required": ["category", "value"]}}
    return tool


def classify_messages(batch: list[dict[str, Any]], vocab: dict[str, list[dict[str, Any]]],
                      tables: list[str]) -> list[dict[str, str]]:
    lines = ["Known values:"]
    for facet in llm_categories():
        vals = [v["value"] for v in vocab.get(facet, [])][:120]
        lines.append(f"- {facet}: " + (", ".join(vals) if vals else "(none yet)"))
    if tables:
        lines.append("Tables: " + ", ".join(tables[:80]))
    lines.append("\nItems:")
    for it in batch:
        text = " ".join((it["text"] or "").split())[:TEXT_CHARS]
        lines.append(f"[{it['ref']}] {it['kind']}: {it['title']}\n{text}")
    return [{"role": "system", "content": CLASSIFY_SYSTEM}, {"role": "user", "content": "\n".join(lines)}]


def _args(msg: dict[str, Any]) -> dict[str, Any]:
    args: Any = None
    for tc in msg.get("tool_calls") or []:
        if (tc.get("function") or {}).get("name") == "classify_items":
            args = (tc.get("function") or {}).get("arguments")
    if args is None:
        m = re.search(r"\{.*\}", re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S), re.S)
        args = m.group(0) if m else "{}"
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            return {}
    return args if isinstance(args, dict) else {}


def _table_refs() -> dict[str, str]:
    """table name (lower case) -> data:<database>:<name>, for the links the LLM names."""
    from supagent.models import KObject, Source

    src_db = dict(db.session.query(Source.id, Source.database_id))
    out = {}
    for sid, name in db.session.query(KObject.source_id, KObject.name).filter(
            KObject.kind.in_(("index", "metric")), KObject.gone_at.is_(None)):
        if src_db.get(sid):
            out.setdefault(name.lower(), f"data:{src_db[sid]}:{name}")
    return out


INSIDE_CUES = re.compile(r"\b(?:part of|parts of|belongs? to|member of|members of|one of|in the|inside|within|under|"
                         r"contains?|includes?|holds?|consists? of|made of|groups?|clusters?|pools?|among)\b", re.I)


def said_inside(child: str, parent: str, batch: list[dict[str, Any]]) -> str | None:
    """(0.10.6) The sentence of the classified texts that names both values and says one holds the other ("part
    of", "one of", "in the", "contains"...), or None: the LLM's "part of" is proposed only with such a sentence (on
    a lab map it said 33 parts "belong to" a web application that no text put them in)."""
    from supagent.knowledge.sysmap import name_forms

    def finds(name: str, text: str) -> bool:
        return any(re.search(r"(?<![\w-])" + re.escape(f) + r"(?![\w-])", text) for f in name_forms(name) if len(f) >= 2)

    for it in batch:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", it.get("text") or ""):
            low = sentence.lower()
            if len(low) < 400 and finds(child, low) and finds(parent, low) and INSIDE_CUES.search(low):
                return " ".join(sentence.split())[:300]
    return None


def apply(args: dict[str, Any], batch: list[dict[str, Any]], table_refs: dict[str, str]) -> dict[str, int]:
    """The LLM's answer written: new values proposed, tags and links (confident ones used at once)."""
    from supagent.knowledge.naming import checked, filed
    from supagent.models import Classified, Facet, Link, Tag

    n = {"tags": 0, "proposed": 0, "links": 0}
    strict = review_all()
    llm_cats = set(llm_categories())               # a category read from the data's fields: its values come from there

    def data_name(facet: str, value: str) -> str | None:     # a "component" that is a table's name: a link
        return table_refs.get(value.strip().lower()) if facet == "component" else None

    def known(name: Any, not_id: int | None = None) -> Any:
        """A known value (any editable category, not retired) by its name or one of its other names."""
        name = " ".join(str(name or "").split())
        if not name:
            return None
        rows = db.session.query(Facet).filter(Facet.facet.in_(list(editable())), Facet.status != "rejected")
        hit = rows.filter(same_name(Facet.value, name)).order_by(Facet.status).first()
        if hit is None:
            low = name.lower()
            hit = next((x for x in rows if any(str(s).lower() == low for s in (x.synonyms or []))), None)
        return None if hit is None or hit.id == not_id else hit

    alike_index: dict[str, list[Any]] = {}

    def alike(facet: str, value: str) -> Any:
        """(0.10.9.2) A known value of this category (an application's or a component's: of either) written the
        same way (case, separators, camelCase, a plural, a short form written out: consolidate.keys): that one, no
        new proposal (a rejected one: rejected)."""
        from supagent.knowledge.consolidate import _family, keys as name_keys

        if not alike_index:
            alike_index[""] = []
            for x in db.session.query(Facet).filter(Facet.facet.in_(list(editable()))):
                for nm in [x.value] + [str(s) for s in (x.synonyms or [])]:
                    alike_index.setdefault(f"{_family(x.facet)}|{name_keys(nm, x.facet)['written']}", []).append(x)
        hits = alike_index.get(f"{_family(facet)}|{name_keys(value, facet)['written']}") or []
        return min(hits, key=lambda x: ({"approved": 0, "proposed": 1}.get(x.status, 2), x.id)) if hits else None

    def elsewhere(facet: str, value: str) -> Any:
        """The approved value of another category that has this name: the same part of the system, which the team
        filed elsewhere (a "component" X when X is a service of theirs): the item is about that one. (0.10.6) A
        subject of the same name as an approved part is that part too (proposed as a subject it split what is
        known of it, and To review warned of it); and a value waiting in To review under another category (one
        name, one value: a name was proposed as an application and as a component by two batches of one run). A
        subject is no server's twin (a topic "backup" and the servers "backup")."""
        if facet == "aspect":
            return None
        hit = known(value)
        if hit is None or hit.facet in (facet, "subject") or hit.status not in ("approved", "proposed"):
            return None
        from supagent.knowledge.catkind import serverish

        return None if facet == "subject" and serverish(hit.facet) else hit

    cats = list(editable())
    cat_about = about()

    def place(facet: str, value: str, description: str | None = None) -> tuple[str | None, str, list[str]]:
        """(0.10.6.2) A new value the AI names: its category (a monitoring tool, an infrastructure service or a
        database server no application, a library no value: naming.filed), its name (no phrase, no name over the
        limit: naming.checked) and other names; (None, why, []) when it is not proposed."""
        to, _kind = filed(facet, value, description, cats)
        if to is None:
            n["not proposed"] = n.get("not proposed", 0) + 1
            return None, "a library", []
        from supagent.knowledge.catkind import serverish

        if serverish(to) and host_of(value):              # (0.11.8) "web01:9100": a component on web01, no server
            to = "component"
        from supagent.knowledge.placing import PHRASE_OF, best_category, choose, phrases

        own_cats = [c for c in cats if c not in ("subject", "aspect", "application", "component")]
        if facet == "subject":                            # (0.10.10) "cron jobs", "vips": a kind of part the
            low = " ".join(str(value).lower().split())    # deployment has a category for is that category, no topic
            kind = PHRASE_OF.get(low) or PHRASE_OF.get(re.sub(r"(?:es|s)$", "", low))
            if kind and best_category(kind, own_cats, cat_about):
                n["not proposed"] = n.get("not proposed", 0) + 1
                return None, "a kind of part with its category", []
        elif to in ("application", "component"):          # (0.10.10) the deployment's own category for what the AI
            said = Counter({c: k for c, k in phrases(description or "").items() if c in PART_KINDS})   # says it is
            to = choose(to, None, value, said, own_cats, cat_about) or to   # (a kind of part: never a team's...)
        name, others, why = checked(to, value)
        if name is None:
            n["not proposed"] = n.get("not proposed", 0) + 1
            return None, why, []
        return to, name, others

    for nv in args.get("new_values") or []:
        if data_name(str(nv.get("facet") or ""), str(nv.get("value") or "")):
            continue
        if nv.get("facet") in llm_cats and str(nv.get("value") or "").strip():
            desc = str(nv.get("description") or "")[:500] or None
            f = db.session.query(Facet).filter(Facet.facet == nv["facet"], same_name(
                Facet.value, " ".join(str(nv["value"]).split()))).first() or alike(nv["facet"], str(nv["value"]))
            if f is None:
                if elsewhere(nv["facet"], nv["value"]):
                    continue                          # known under another category: nothing new to propose
                to, name, others = place(nv["facet"], str(nv["value"]), desc)
                if to is None:
                    continue
                if (to, name.lower()) != (nv["facet"], " ".join(str(nv["value"]).split()).lower()) and (
                        db.session.query(Facet.id).filter(Facet.facet == to, same_name(Facet.value, name)).first()
                        is not None or elsewhere(to, name)):
                    continue                          # (0.10.6.2) known where it belongs: nothing new to propose
                f = _ensure(to, name, "proposed", "llm", desc)
                if f is not None and others and f.status == "proposed":
                    f.synonyms = sorted(set(f.synonyms or []) | set(others))
            if f is not None and f.status == "proposed":
                n["proposed"] += 1
                if not f.origins:
                    f.origins = ["proposed by the LLM from the texts it read"]
                for p in (known(x, f.id) for x in (nv.get("part_of") or [])[:6]):
                    said = said_inside(f.value, p.value, batch) if p is not None else None
                    if said:                          # shown with the value in the review, approved with it
                        suggest_link(f.id, p.id, PART_OF, "llm", f"\"{said}\" (the LLM, from the texts it read)")
                same = known(nv.get("same_as"), f.id) if nv.get("same_as") else None
                if same is not None and same.facet == f.facet:
                    f.suggested = {**(f.suggested or {}), "same_as": same.id}     # one click: merge
    for kv in args.get("known_value_parents") or []:  # known values said part of others: an admin decides
        f = known(kv.get("value"))
        if f is None:
            continue
        for p in (known(x, f.id) for x in (kv.get("part_of") or [])[:6]):
            said = said_inside(f.value, p.value, batch) if p is not None else None
            if said and suggest_link(f.id, p.id, PART_OF, "llm", f"\"{said}\" (the LLM, from the texts it read)") \
                    and f.status != "proposed":
                n["relations"] = n.get("relations", 0) + 1
    by_ref = {it["ref"]: it for it in batch}
    for row in args.get("items") or []:
        ref = str(row.get("ref") or "").strip("[] ")
        if ref not in by_ref:
            continue
        conf = {"high": 0.9, "medium": 0.7, "low": 0.4}.get(str(row.get("confidence") or "medium"), 0.7)
        wanted: list[tuple[str, str]] = []
        aspect = row.get("aspect")
        for a in (ASPECTS if aspect == "both" else [aspect]):
            if a in ASPECTS:
                wanted.append(("aspect", a))
        links = list((row.get("links") or [])[:8])
        for facet, key in (("subject", "subjects"), ("application", "applications"), ("component", "components")):
            for v in (row.get(key) or [])[:4]:
                if not str(v).strip():
                    continue
                if data_name(facet, str(v)):
                    links.append({"to": str(v), "kind": "about"})
                else:
                    wanted.append((facet, str(v)))
        own = llm_cats - set(BUILTIN)
        for o in (row.get("others") or [])[:6]:            # the deployment's own categories filled by hand (team...)
            if isinstance(o, dict) and o.get("category") in own and str(o.get("value") or "").strip():
                wanted.append((o["category"], str(o["value"])))
        for facet, value in wanted:
            f = (db.session.query(Facet).filter(Facet.facet == facet, same_name(Facet.value, value.strip())).first()
                 or alike(facet, value) or elsewhere(facet, value))
            if f is None:                             # (0.10.6.2) a new one: where it belongs, as a name
                to, name, others = place(facet, value)
                if to is None:
                    continue
                f = ((db.session.query(Facet).filter(Facet.facet == to, same_name(Facet.value, name)).first()
                      if (to, name) != (facet, value.strip()) else None)
                     or elsewhere(to, name) or _ensure(to, name, "proposed", "llm"))
                if f is not None and others and f.status == "proposed":
                    f.synonyms = sorted(set(f.synonyms or []) | set(others))
            if f is None or f.status == "rejected":
                continue
            t = db.session.query(Tag).filter(Tag.ref == ref, Tag.facet_id == f.id).first()
            if t is None:
                db.session.add(Tag(ref=ref, facet_id=f.id, confidence=conf, source="llm",
                                   status="approved" if f.status == "approved" and conf >= CONFIDENT and not strict
                                   else "proposed"))
                n["tags"] += 1
            elif t.source == "llm" and t.status != "rejected":
                t.confidence = conf
        for link in links:
            to = str(link.get("to") or "").strip("[] ")
            kind = link.get("kind")
            b = to if (to in by_ref or re.match(r"^(entry|memory|doc|context|recipe|object|family):", to)) else \
                table_refs.get(to.lower())
            if not b or b == ref or kind not in LINK_KINDS:
                continue
            if db.session.query(Link).filter(Link.a_ref == ref, Link.b_ref == b, Link.kind == kind).first() is None:
                db.session.add(Link(a_ref=ref, b_ref=b, kind=kind, confidence=conf, source="llm",
                                    status="approved" if conf >= CONFIDENT and kind not in REVIEWED_LINKS and not strict
                                    else "proposed"))
                n["links"] += 1
    for it in batch:                              # classified: not again until its text changes
        c = db.session.get(Classified, it["ref"]) or Classified(ref=it["ref"])
        c.content_hash, c.classified_at = it["hash"], dt.datetime.utcnow()
        db.session.merge(c)
    db.session.commit()
    return n


def settle() -> dict[str, int]:
    """What waits for an admin, by the rules above (for what an older rule left waiting): the proposed
    "components" that are tables' names are taken back, a proposed value that has the name of an approved value
    of another category says so (to merge in one click); with categories.review_all off, the confident tags of
    approved values and the confident links are used."""
    from supagent.models import Facet, Link, Tag

    out = {"tags": 0, "links": 0, "values": 0}
    # (a value in use is never retired, merged or changed here: what looks wrong with one is proposed to an admin,
    # knowledge.retire; only the learning's own proposals nobody approved are taken back)
    from supagent.knowledge.naming import tidy

    out.update({k: v for k, v in tidy().items() if v})   # (0.10.6.2) no phrase, no library, no tool as application
    names = _table_refs()
    for f in db.session.query(Facet).filter(Facet.facet == "component", Facet.status == "proposed",
                                             Facet.source == "llm"):
        if f.value.strip().lower() in names:
            db.session.query(Tag).filter(Tag.facet_id == f.id).delete(synchronize_session=False)
            db.session.delete(f)
            out["values"] += 1
    # a value proposed under one category whose name is an approved value of another (not a subject: a topic may
    # share its name with a part): probably the same part, filed there
    approved_names: dict[str, Any] = {}
    cats = [c for c in editable() if c != "subject"]
    for a in db.session.query(Facet).filter(Facet.status == "approved", Facet.facet.in_(cats)):
        for name in [a.value] + [str(x) for x in (a.synonyms or [])]:
            approved_names.setdefault(" ".join(name.lower().split()), a)
    for f in db.session.query(Facet).filter(Facet.status == "proposed", Facet.source == "llm", Facet.facet.in_(cats)).all():
        to = approved_names.get(" ".join((f.value or "").lower().split()))
        sug = dict(f.suggested or {})
        if to is not None and to.facet != f.facet and sug.get("same_as") != to.id:
            sug["same_as"] = to.id                    # said in To review: one click merges it, an admin decides
            f.suggested = sug
            out["values"] += 1
    if review_all():                                  # nothing used before an admin approves it
        db.session.commit()
        return out
    approved = [f.id for f in db.session.query(Facet.id).filter(Facet.status == "approved")]
    out["tags"] = (db.session.query(Tag).filter(Tag.status == "proposed", Tag.source == "llm",
                                               Tag.confidence >= CONFIDENT, Tag.facet_id.in_(approved or [-1]))
                   .update({Tag.status: "approved"}, synchronize_session=False))
    # (an interaction between two parts of the system, proposed from a text, always waits for an admin: it would
    # be drawn on the System map and followed by the investigations)
    out["links"] = (db.session.query(Link).filter(Link.status == "proposed", Link.source == "llm",
                                                 Link.confidence >= CONFIDENT, Link.kind.notin_(REVIEWED_LINKS),
                                                 ~(Link.a_ref.like("facet:%") & Link.b_ref.like("facet:%")))
                    .update({Link.status: "approved"}, synchronize_session=False))
    db.session.commit()
    if any(out.values()):
        _CACHE.update(at=0.0)
    return out


class _Quiet:
    """The steps of a classification nobody records (a test, a caller without a run)."""

    def begin(self, name: str, database: str | None = None) -> None:
        pass

    def update(self, **counts: Any) -> None:
        pass

    def end(self, **counts: Any) -> None:
        pass


def classify(llm: Any, seconds: float = 900.0, limit: int = 400, steps: Any = None) -> dict[str, Any]:
    """The values of the data read, what waits settled, then the items that changed classified by the LLM, BATCH
    at a time, until `seconds` or `limit`; the next run continues. `steps` (the run's, knowledge.learner.Steps)
    gets each part with its time and its counts: the settings page shows them."""
    from supagent.knowledge.stopping import check

    steps = steps or _Quiet()
    t0 = time.time()
    out: dict[str, Any] = {"items": 0, "tags": 0, "proposed": 0, "links": 0, "calls": 0}
    steps.begin("categories: the values read in the data's fields")
    out["seeded"] = seed()
    steps.end(**{k: v for k, v in out["seeded"].items() if k not in ("aspect",)})
    steps.begin("categories: what waits, by the rules")
    out["settled"] = settle()
    steps.end(**out["settled"])
    steps.begin("categories: the knowledge items that changed")
    todo = pending(limit)
    steps.end(to_classify=len(todo))
    if not todo:
        return out
    steps.begin("categories: given to the items by the LLM")
    table_refs = _table_refs()
    tables = sorted({r.split(":", 2)[2] for r in table_refs.values()})
    vocab = vocabulary()                              # read again only when a call added values
    tool = classify_tool()
    try:
        for i in range(0, len(todo), BATCH):
            if time.time() - t0 > seconds:
                out["left"] = len(todo) - i
                break
            check()
            batch = todo[i:i + BATCH]
            try:
                msg = llm.chat(classify_messages(batch, vocab, tables), tools=[tool], max_tokens=2500)
            except Exception as ex:  # pylint: disable=broad-except
                log.warning("supagent facets: classification failed: %s", str(ex)[:300])
                out["error"] = str(ex)[:300]
                break
            out["calls"] += 1
            n = apply(_args(msg), batch, table_refs)
            out["items"] += len(batch)
            for k, v in n.items():
                out[k] = out.get(k, 0) + v
            if n.get("proposed"):
                vocab = vocabulary()
            steps.update(calls=out["calls"], items=out["items"], tags=out["tags"], proposed=out["proposed"],
                         links=out["links"])
    finally:
        steps.end(**{k: out[k] for k in ("calls", "items", "tags", "proposed", "links", "left", "error") if out.get(k)})
    if out["tags"] or out["links"]:
        from supagent.knowledge.freshness import touch

        touch()
        db.session.commit()
    return out


# --------------------------------------------------------------------------------------------- #
# the links between values (0.9.6: "part of" is one of them)
# --------------------------------------------------------------------------------------------- #
PART_OF = "part_of"
FACET_REF = re.compile(r"^facet:(\d+)$")


def _fid(ref: str | None) -> int | None:
    m = FACET_REF.match(ref or "")
    return int(m.group(1)) if m else None


def part_of_map(statuses: tuple[str, ...] = ("approved",)) -> dict[int, list[int]]:
    """{value id: [the values it is part of]}: the links of kind part_of between two values (a component of two
    applications: two links), in the order they were made."""
    from supagent.models import Link

    out: dict[int, list[int]] = {}
    rows = (db.session.query(Link.a_ref, Link.b_ref).filter(Link.kind == PART_OF, Link.status.in_(list(statuses)),
                                                            Link.a_ref.like("facet:%"), Link.b_ref.like("facet:%"))
            .order_by(Link.id))
    for a_ref, b_ref in rows:
        a, b = _fid(a_ref), _fid(b_ref)
        if a and b and a != b and b not in out.get(a, []):
            out.setdefault(a, []).append(b)
    return out


def suggest_link(a: int, b: int, kind: str, source: str, evidence: str | None = None,
                 confidence: float | None = None, note: str | None = None) -> bool:
    """A link between two values proposed (to approve in To review): False when one of any status exists already
    (approved, proposed, or rejected: a link an admin refused is not proposed again). `note`: what the link is, in
    words, for a link of its own words (sysmap.worded)."""
    from supagent.models import Link

    if a == b:
        return False
    if db.session.query(Link.id).filter(Link.a_ref == f"facet:{a}", Link.b_ref == f"facet:{b}",
                                        Link.kind == kind).first() is not None:
        return False
    db.session.add(Link(a_ref=f"facet:{a}", b_ref=f"facet:{b}", kind=kind, status="proposed", source=source,
                        confidence=confidence, evidence=(evidence or "")[:2000] or None, note=note or None))
    db.session.flush()
    return True


def move_links(old: int, new: int) -> int:
    """The links of value `old` given to value `new` (a merge): each once, none from a value to itself. Counted."""
    from sqlalchemy import or_

    from supagent.models import Link

    n = 0
    rows = db.session.query(Link).filter(or_(Link.a_ref == f"facet:{old}", Link.b_ref == f"facet:{old}")).all()
    for x in rows:
        a = f"facet:{new}" if x.a_ref == f"facet:{old}" else x.a_ref
        b = f"facet:{new}" if x.b_ref == f"facet:{old}" else x.b_ref
        twin = db.session.query(Link).filter(Link.a_ref == a, Link.b_ref == b, Link.kind == x.kind,
                                             Link.id != x.id).first()
        if a == b or twin is not None:
            if twin is not None and x.status == "approved" and twin.status != "approved":
                twin.status, twin.note, twin.detail = "approved", twin.note or x.note, twin.detail or x.detail
            db.session.delete(x)
        else:
            x.a_ref, x.b_ref = a, b
            n += 1
    db.session.flush()
    return n


def set_parts(fid: int, wanted: Any, by: str) -> list[int]:
    """The values `fid` is part of, as a person chose them (ids): an approved part_of link to each (one proposed
    is approved), the other approved ones of `fid` removed. The ids kept."""
    from supagent.models import Link

    ids = clean_parents(fid, wanted)
    have = {x.b_ref: x for x in db.session.query(Link).filter(Link.a_ref == f"facet:{fid}", Link.kind == PART_OF)}
    for i in ids:
        x = have.get(f"facet:{i}")
        if x is None:
            x = Link(a_ref=f"facet:{fid}", b_ref=f"facet:{i}", kind=PART_OF, source="admin")
            db.session.add(x)
        x.status, x.reviewed_by, x.confidence = "approved", by, 1.0
    for ref, x in have.items():
        if _fid(ref) not in ids and x.status == "approved":
            db.session.delete(x)
    db.session.flush()
    return ids


def approve_parts(fid: int, by: str) -> int:
    """A proposed value approved: what it was proposed to be part of (to values in use) comes with it."""
    from supagent.models import Facet, Link

    n = 0
    for x in db.session.query(Link).filter(Link.a_ref == f"facet:{fid}", Link.kind == PART_OF,
                                           Link.status == "proposed"):
        other = db.session.get(Facet, _fid(x.b_ref) or -1)
        if other is not None and other.status == "approved":
            x.status, x.reviewed_by = "approved", by
            n += 1
    return n


# (0.12.0) One code path for deciding a value, a link and a tag: the endpoints and the group decisions of To review
# call these. They check no rights (the caller does) and commit nothing (`after_decisions` does).
def _decided(ref: str) -> None:
    """(0.12.0) A decided item leaves To review's sorted groups at once: its triage row goes (no commit)."""
    from supagent.models import Triage

    db.session.query(Triage).filter(Triage.item_ref == ref).delete(synchronize_session=False)


def approve_value(f: Any, by: str, cascade: bool = True) -> None:
    """A value approved: what it was proposed to be part of comes with it, and (when `categories.review_all` is off)
    its confident proposed tags are used at once. (0.12.0) cascade=False: the value alone (a group decision of To
    review changes only what its preview counted; those parts and tags wait in their own groups)."""
    from supagent.models import Tag

    f.status = "approved"
    if cascade:
        approve_parts(f.id, by)
    if cascade and not review_all():
        for t in db.session.query(Tag).filter(Tag.facet_id == f.id, Tag.status == "proposed"):
            if (t.confidence or 0) >= CONFIDENT:
                t.status = "approved"
    f.reviewed_by, f.reviewed_at = by, dt.datetime.utcnow()
    _decided(f"facet:{f.id}")


def reject_value(f: Any, by: str) -> None:
    """A value rejected: its links and items go with it (those waiting in To review too)."""
    if f.status != "rejected":
        drop_with_value(f)                            # (0.10.7)
    f.status = "rejected"
    f.reviewed_by, f.reviewed_at = by, dt.datetime.utcnow()
    _decided(f"facet:{f.id}")


def decide_link(x: Any, approve: bool, by: str) -> None:
    x.status, x.reviewed_by = ("approved" if approve else "rejected"), by
    _decided(f"link:{x.id}")


def decide_tag(t: Any, approve: bool, by: str) -> None:
    t.status, t.reviewed_by = ("approved" if approve else "rejected"), by
    _decided(f"tag:{t.id}")


def after_decisions() -> None:
    """The decisions are made: save them, and tell the map and the agent."""
    from supagent.knowledge.freshness import touch

    db.session.commit()
    touch()
    db.session.commit()


# --------------------------------------------------------------------------------------------- #
# reading them
# --------------------------------------------------------------------------------------------- #
_CACHE: dict[str, Any] = {"at": 0.0, "stamp": None, "tags": {}}


def lineage(fid: int, values: dict[int, Any], parents: dict[int, list[int]] | None = None,
            depth: int = 4) -> list[int]:
    """The value and every approved value it is part of (its part_of links, theirs... `depth` levels up), each
    once, cycles ignored."""
    parents = part_of_map() if parents is None else parents
    out: list[int] = []
    level = [fid]
    for _ in range(depth + 1):
        nxt: list[int] = []
        for i in level:
            v = values.get(i)
            if v is None or i in out:
                continue
            out.append(i)
            nxt += parents.get(i, [])
        if not nxt:
            break
        level = nxt
    return out


def _approved() -> dict[str, list[str]]:
    """ref -> ["facet: value", ...] of the approved tags (cached, reloaded when the knowledge changes); an item
    tagged with a value is also about each value that one is part of (a component of two applications: both)."""
    from supagent.knowledge.freshness import stamp
    from supagent.models import Facet, Tag

    s = stamp()
    if _CACHE["stamp"] == s and time.time() - _CACHE["at"] < 300:
        return _CACHE["tags"]
    out: dict[str, list[str]] = {}
    try:
        values = {f.id: f for f in db.session.query(Facet).filter(Facet.status == "approved")}
        parents = part_of_map()
        rows = db.session.query(Tag.ref, Tag.facet_id).filter(Tag.status == "approved")
        for ref, fid in rows:
            for i in lineage(fid, values, parents):
                out.setdefault(ref, []).append(f"{values[i].facet}: {values[i].value}")
    except Exception:  # pylint: disable=broad-except   (tables not created yet)
        db.session.rollback()
    _CACHE.update(at=time.time(), stamp=s, tags=out)
    return out


def _chunks(ids: list[int], size: int = 500) -> Iterator[list[int]]:
    for i in range(0, len(ids), size):
        yield ids[i:i + size]


def categories_info() -> list[dict[str, Any]]:
    """The categories (subject, application, component, then the deployment's own) with what each holds: its
    values in use or proposed, the items they are given to, the "part of" that name them, the interactions drawn
    with them. What removing one takes is said from these."""
    from sqlalchemy import func

    from supagent import settings
    from supagent.models import Facet, Link, Tag

    fields = settings.get("categories.fields")
    fields = {str(k).strip().lower(): str(v) for k, v in (fields if isinstance(fields, dict) else {}).items()}
    said, within = about(), inside()
    info = {c: {"name": c, "builtin": c in BUILTIN, "fields": fields.get(c) or "", "about": said.get(c, ""),
                "inside": within.get(c, ""), "values": 0, "tags": 0, "parts": 0, "interactions": 0} for c in editable()}
    cat_of: dict[int, str] = {}
    rows = db.session.query(Facet.id, Facet.facet, Facet.status).filter(Facet.facet.in_(list(info))).all()
    for fid, cat, status in rows:
        cat_of[fid] = cat
        if status != "rejected":
            info[cat]["values"] += 1
    for cat, n in db.session.query(Facet.facet, func.count(Tag.id)).join(Tag, Tag.facet_id == Facet.id).filter(
            Facet.facet.in_(list(info))).group_by(Facet.facet):
        info[cat]["tags"] = int(n)
    for a, b, kind, status in db.session.query(Link.a_ref, Link.b_ref, Link.kind, Link.status).filter(
            Link.a_ref.like("facet:%"), Link.b_ref.like("facet:%")):
        if kind == PART_OF and status != "approved":
            continue                                   # a proposed "part of" waits in To review: not one yet
        cats = {cat_of.get(_fid(r) or -1) for r in (a, b)}
        for cat in cats - {None}:
            info[cat]["parts" if kind == PART_OF else "interactions"] += 1
    return list(info.values())


def _own(name: str) -> str:
    """The name of a category of the deployment's own, as it is kept (an error: built in, unknown)."""
    name = " ".join(str(name or "").lower().split())
    if name in BUILTIN or name == "aspect":
        raise ValueError(f"{name} is built in: it is not renamed nor removed (its field names can change)")
    if name not in editable():
        raise ValueError(f"no category {name!r}")
    return name


def _set_categories(change: Callable[[list[str], dict[str, str]], None], by: str) -> None:
    from supagent import settings

    custom = [str(x).strip().lower() for x in (settings.get("categories.custom") or [])]
    fields = settings.get("categories.fields")
    fields = {str(k).strip().lower(): str(v) for k, v in (fields if isinstance(fields, dict) else {}).items()}
    change(custom, fields)
    settings.set_value("categories.custom", list(dict.fromkeys(custom)), by=by)
    settings.set_value("categories.fields", fields, by=by)


def rename_category(old: str, new: str, by: str) -> str:
    """A category of the deployment's own under another name: its values follow, with everything given to them
    (their ids do not change), the field names it reads, its fold on the map."""
    from supagent.knowledge import sysmap
    from supagent.knowledge.freshness import touch
    from supagent.models import Facet

    old = _own(old)
    new = " ".join(str(new or "").lower().split())
    if not NAME_OK.match(new) or new == "aspect":
        raise ValueError("a name of 2 to 24 letters, digits, spaces or _ (not aspect)")
    if new == old:
        return old
    if new in editable() or db.session.query(Facet.id).filter(Facet.facet == new).first() is not None:
        raise ValueError(f"the category {new!r} exists already: move the values there (Edit), then remove this one")
    db.session.query(Facet).filter(Facet.facet == old).update({"facet": new}, synchronize_session=False)

    def change(custom: list[str], fields: dict[str, str]) -> None:
        if old in custom:
            custom[custom.index(old)] = new
        else:
            custom.append(new)
        if old in fields:
            fields[new] = fields.pop(old)

    said = dict(about())                              # what it is: under its new name (read before the name goes)
    _set_categories(change, by)
    _rename_inside(old, new, by)                      # the categories drawn inside it, the one it is inside
    if old in said:
        from supagent import settings

        said[new] = said.pop(old)
        settings.set_value("categories.about", said, by=by)
    lay = sysmap.layout()
    named = False
    for key in ("folded", "columns"):                 # its fold, where it was moved
        if old in (lay.get(key) or {}):
            lay[key][new] = lay[key].pop(old)
            named = True
    for g in lay.get("groups") or []:                 # the group it is in
        if old in (g.get("categories") or []):
            g["categories"] = [new if c == old else c for c in g["categories"]]
            named = True
    if named:
        sysmap.save_layout(lay, by)
    touch()
    db.session.commit()
    return new


def remove_category(name: str, by: str) -> dict[str, int]:
    """A category of the deployment's own goes with everything that names it: its values (the retired ones too),
    the items they were given to, the "part of" that name them (other values' and the LLM's suggestions), the
    interactions drawn with them, their places on the map; then its name and its field names in the settings.
    The built-in ones (subject, application, component) stay. What went, counted."""
    from sqlalchemy import or_

    from supagent.knowledge import sysmap
    from supagent.knowledge.freshness import touch
    from supagent.models import Facet, Link, Tag

    name = _own(name)
    ids = [i for (i,) in db.session.query(Facet.id).filter(Facet.facet == name)]
    gone = set(ids)
    out = {"values": len(ids), "tags": 0, "parts": 0, "interactions": 0}
    if ids:
        for part in _chunks(ids):
            out["tags"] += db.session.query(Tag).filter(Tag.facet_id.in_(part)).delete(synchronize_session=False)
            refs = [f"facet:{i}" for i in part]
            touching = or_(Link.a_ref.in_(refs), Link.b_ref.in_(refs))
            out["parts"] += db.session.query(Link).filter(Link.kind == PART_OF, Link.status == "approved",
                                                          touching).count()
            out["interactions"] += db.session.query(Link).filter(Link.kind != PART_OF, touching).count()
            db.session.query(Link).filter(touching).delete(synchronize_session=False)   # proposed parts too
        for f in db.session.query(Facet).filter(Facet.suggested.isnot(None)):
            sug = dict(f.suggested or {})
            if sug.get("same_as") in gone:
                sug.pop("same_as")
                f.suggested = sug or None
        db.session.flush()
        for part in _chunks(ids):
            db.session.query(Facet).filter(Facet.id.in_(part)).delete(synchronize_session=False)

    def change(custom: list[str], fields: dict[str, str]) -> None:
        while name in custom:
            custom.remove(name)
        fields.pop(name, None)

    said = dict(about())
    _set_categories(change, by)
    _rename_inside(name, None, by)
    if name in said:
        from supagent import settings

        said.pop(name)
        settings.set_value("categories.about", said, by=by)
    lay = sysmap.layout()
    places = {k: v for k, v in (lay.get("positions") or {}).items() if not (str(k).isdigit() and int(k) in gone)}
    hidden = [i for i in lay.get("hidden") or [] if i not in gone]
    folded = {k: v for k, v in (lay.get("folded") or {}).items() if k != name}
    columns = {k: v for k, v in (lay.get("columns") or {}).items() if k != name}
    groups = [{"name": g.get("name"), "categories": [c for c in g.get("categories") or [] if c != name]}
              for g in lay.get("groups") or []]
    kept = {"positions": places, "hidden": hidden, "folded": folded, "columns": columns, "groups": groups}
    if lay and any(kept[k] != (lay.get(k) or type(kept[k])()) for k in kept):
        sysmap.save_layout(kept, by)
    touch()
    db.session.commit()
    return out


def clean_parents(fid: int | None, wanted: Any) -> list[int]:
    """The parents asked for a value (ids or "1,2"), kept when they are other values of the editable categories
    that are not retired; the order kept, each once."""
    from supagent.models import Facet

    raw = wanted if isinstance(wanted, list) else str(wanted or "").split(",")
    ids = list(dict.fromkeys(int(x) for x in raw if str(x).strip().isdigit() and int(x) != fid))
    if not ids:
        return []
    ok = {f.id for f in db.session.query(Facet).filter(Facet.id.in_(ids), Facet.facet.in_(list(editable())),
                                                       Facet.status != "rejected")}
    return [i for i in ids if i in ok]


def facets_of(refs: list[str]) -> dict[str, list[str]]:
    """The approved categories of these refs (a metric's are its family's)."""
    tags = _approved()
    out: dict[str, list[str]] = {}
    fam: dict[int, str] = {}
    objs = [int(r.split(":")[1]) for r in refs if re.match(r"^object:\d+$", base_ref(r))]
    if objs:
        from supagent.models import KObject

        for o in db.session.query(KObject).filter(KObject.id.in_(objs), KObject.kind == "metric"):
            fam[o.id] = family_of(o.source_id, o.name)
    for r in refs:
        b = base_ref(r)
        got = list(tags.get(b, []))
        m = re.match(r"^object:(\d+)$", b)
        if m and int(m.group(1)) in fam:
            got += tags.get(fam[int(m.group(1))], [])
        if got:
            out[r] = sorted(set(got))
    return out


REF_KINDS = {"entry": "catalog entries", "memory": "team memories", "doc": "documents", "note": "notes",
             "context": "Context pages", "recipe": "learned answers", "family": "metric families"}
# 0.9.6.4: what exists now (the items that have pieces in the search, the metric families of the metrics not gone),
# kept this long by each process: the map is read every few seconds while it is open, and these grow with the
# documents (a repository's code: hundreds of thousands of pieces) and the metrics
LIVE_S = 30.0
_LIVE: dict[str, Any] = {"bases": (0.0, None), "families": (0.0, None)}


def forget_live() -> None:
    """What exists now read again at the next map (the indexing changed the pieces or the metrics)."""
    _LIVE.update(bases=(0.0, None), families=(0.0, None))


def _live_bases() -> set[str]:
    """The items that have pieces in the search now, by their base ref (doc:4 for doc:4#2, entry:3): the database
    gives one row per item, not one per piece."""
    at, got = _LIVE["bases"]
    if got is not None and time.time() - at < LIVE_S:
        return got
    from sqlalchemy import func

    from supagent.models import Chunk

    dialect = db.engine.dialect.name
    if dialect == "postgresql":
        base = func.split_part(Chunk.ref, "#", 1)
    elif dialect in ("mysql", "mariadb"):
        base = func.substring_index(Chunk.ref, "#", 1)
    elif dialect == "sqlite":
        base = func.substr(Chunk.ref, 1, func.instr(Chunk.ref + "#", "#") - 1)
    else:
        base = None
    q = db.session.query(base if base is not None else Chunk.ref).filter(Chunk.ref.notlike("object:%"),
                                                                       Chunk.ref.notlike("superset:%"))
    got = {str(r).split("#", 1)[0] for (r,) in (q.distinct() if base is not None else q) if r}
    _LIVE["bases"] = (time.time(), got)
    return got


def _live_families() -> set[str]:
    """The metric families of the metrics not gone (family:<source>:<prefix>)."""
    at, got = _LIVE["families"]
    if got is not None and time.time() - at < LIVE_S:
        return got
    from supagent.models import KObject

    got = {family_of(source_id, name) for source_id, name in db.session.query(KObject.source_id, KObject.name).filter(
        KObject.kind == "metric", KObject.gone_at.is_(None))}
    _LIVE["families"] = (time.time(), got)
    return got


def system_map() -> list[dict[str, Any]]:
    """The system picture from the categories: every approved value, what it is part of (several: a jvm of two
    applications and four components), and the items about it that exist now, by kind (a metric removed, a note
    deleted: no longer counted; a value with none says so). The page draws it as a tree from the values that are
    part of nothing."""
    from supagent.models import Facet, KObject, Tag

    values = {f.id: f for f in db.session.query(Facet).filter(Facet.status == "approved", Facet.facet.in_(list(editable())))}
    if not values:
        return []
    parents = part_of_map()
    refs: dict[int, set[str]] = {}
    for ref, fid in db.session.query(Tag.ref, Tag.facet_id).filter(Tag.status == "approved",
                                                                   Tag.facet_id.in_(list(values))):
        refs.setdefault(fid, set()).add(base_ref(ref))
    every = {r for rs in refs.values() for r in rs}
    obj_ids = [int(r.split(":")[1]) for r in every if re.match(r"^object:\d+$", r)]
    # the columns only: a platform has tens of thousands of metrics, each with its statistics (the page waited on them)
    objs = {o.id: o for o in db.session.query(KObject.id, KObject.kind, KObject.gone_at).filter(
        KObject.id.in_(obj_ids or [-1]))}
    live_families = _live_families() if any(r.startswith("family:") for r in every) else set()
    pieces = _live_bases()

    def kind_if_live(r: str) -> str | None:
        k, _, rest = r.partition(":")
        if k == "object":
            o = objs.get(int(rest)) if rest.isdigit() else None
            return None if o is None or o.gone_at is not None else {"metric": "metrics", "index": "indices"}.get(o.kind, o.kind + "s")
        if k == "family":
            return REF_KINDS[k] if r in live_families else None
        return REF_KINDS.get(k) if r in pieces else None

    out = []
    for f in sorted(values.values(), key=lambda x: (FACETS.index(x.facet) if x.facet in FACETS else 9, x.value.lower())):
        kinds: dict[str, int] = {}
        for r in refs.get(f.id, ()):
            k = kind_if_live(r)
            if k:
                kinds[k] = kinds.get(k, 0) + 1
        out.append({"id": f.id, "facet": f.facet, "value": f.value, "description": f.description,
                    "parents": [i for i in parents.get(f.id, []) if i in values and i != f.id],
                    "items": sum(kinds.values()), "kinds": kinds, "tagged": len(refs.get(f.id, ()))})
    return out


def links_of(refs: list[str]) -> list[dict[str, Any]]:
    """The approved relations of these items (both ways)."""
    from sqlalchemy import or_

    from supagent.models import Link

    bases = sorted({base_ref(r) for r in refs})
    if not bases:
        return []
    rows = (db.session.query(Link).filter(Link.status == "approved",
                                          or_(Link.a_ref.in_(bases), Link.b_ref.in_(bases))).limit(200))
    return [{"a": x.a_ref, "b": x.b_ref, "kind": x.kind} for x in rows]


def review_counts() -> dict[str, int]:
    """What waits for an admin: proposed values, tags and links."""
    from supagent.models import Facet, Link, Tag

    try:
        from supagent.knowledge.retire import waiting

        return {"values": db.session.query(Facet).filter(Facet.status == "proposed").count(),
                "tags": db.session.query(Tag).filter(Tag.status == "proposed").count(),
                "links": db.session.query(Link).filter(Link.status == "proposed").count(),
                "retire": waiting(1)[1]}
    except Exception:  # pylint: disable=broad-except
        db.session.rollback()
        return {"values": 0, "tags": 0, "links": 0, "retire": 0}


def _llm_slugs() -> tuple[str, ...]:
    """(0.10.9.1) The LLM context's two pages: written from the rest of the knowledge, never read as a source of it."""
    from supagent.knowledge.context import LLM_CONTEXT_SLUGS

    return LLM_CONTEXT_SLUGS
