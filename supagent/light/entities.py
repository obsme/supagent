"""The map (0.14.0): what is watched, how it is connected, one thing at a time.

A big system has thousands of servers and tens of thousands of pairs "this application was seen on that server". Drawn
or put in a review list, they say nothing. The map keeps two levels, both built by code, without the LLM:

* **the kinds** (applications, pools, servers, teams...): the names the dashboards split and filter by, or that several
  sources share. A kind is one box, whatever the number of its values. Two kinds are linked when a metric or an index
  holds both; the link says how many do. NODE, node, instance and SERVER are one kind when they hold the same values:
  neither the name alone nor a few common values are enough (`_kinds`).
* **one thing** (POOL_03, a server, a metric, an index, a dashboard): what it is connected to, read from the data at that
  moment, as the user who asks (one short query per kind, at the same time, under one time limit), its state, the panels
  that show it, the documents that name it. Pairs are never stored: nothing to review, nothing out of date.

`find`, `about`, `overview` and `between` give the page, the LLM and the MCP service the same answers; `text` is the
same thing in about 200 tokens."""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

import sqlalchemy as sa
from superset import db

from supagent.knowledge.resolve import norm
from supagent.light import evidence, setting
from supagent.light.indices import known as known_indices

log = logging.getLogger(__name__)

# column on the map (who, what, with what, where), the name of the kind, the names its labels and fields go by
FAMILIES: tuple[tuple[int, str, tuple[str, ...]], ...] = (
    (0, "Teams", ("team", "squad", "owner_team", "support_team", "team_name")),
    (0, "Customers", ("customer", "client", "tenant", "customer_name", "client_name", "tenant_name")),
    (1, "Applications", ("application", "app", "app_name", "application_name", "app_id", "application_id")),
    (1, "Services", ("service", "service_name", "microservice")),
    (2, "Jobs", ("job", "job_name", "batch", "batch_name")),
    (2, "Pipelines", ("pipeline", "pipeline_name", "dag", "dag_id", "workflow", "workflow_name")),
    (2, "Components", ("component", "component_name", "module", "subsystem")),
    (2, "Queues", ("queue", "queue_name")),
    (2, "Topics", ("topic", "topic_name")),
    (2, "Pools", ("pool", "pool_name")),
    (3, "Clusters", ("cluster", "cluster_name", "cluster_id")),
    (3, "Namespaces", ("namespace", "namespace_name")),
    (3, "Databases", ("database", "database_name", "db", "db_name", "datname")),
    (3, "Pods", ("pod", "pod_name")),
    (3, "Containers", ("container", "container_name")),
    (4, "Servers", ("server", "node", "host", "hostname", "instance", "nodename", "machine", "server_name", "host_name",
                    "node_name", "servername", "exported_instance")),
)
FAMILY = {n: (col, label) for col, label, names in FAMILIES for n in names}
# what describes a thing and is none: a status, a date, a code, a text, a place in the machine
PROPERTY = set("""status state severity level mode method code type kind env environment phase result outcome reason message msg
exception error category subcategory priority classification tier version unit currency direction flag lock le
quantile date time day month week year hour cob comment tag tags label id uuid key hash axis source alertname alertstate fstype area cpu
core mountpoint device interface region site country city zone channel format size position status_code path url uri description validation
step info le run""".split())
ROLES = {"upstream": "waits for", "previous": "comes after", "parent": "is part of", "predecessor": "comes after"}
PORT = re.compile(r"(?<=[A-Za-z0-9]):\d{2,5}$")            # srv-1:9100, as an exporter's `instance` is written
DOMAIN = re.compile(r"^([a-z0-9][a-z0-9_-]+)\.(?=[a-z0-9.-]*[a-z])[a-z0-9.-]+$")      # srv-1.example.com, never 10.0.0.1
SEEN = "goes with"          # (a report's TEAM beside its UPSTREAM_JOB: seen with the job, not its owner)
DATE = re.compile(r"^(?:\d{4}-?\d\d-?\d\d.*|\d\d[/.]\d\d[/.]\d{2,4}|[\d.,:+-]*)$")
KINDS_SHOWN = 10            # kinds on the map (map.kinds); the others are named under it
ITEMS = 8                   # values named in a neighbour's box
SHARED = 0.8                # linked to this share of a kind's values or more: "all of them"
KEEP_SECONDS = 600


@dataclass
class Holder:
    """A label of a source's metrics, or a field of an index, that holds the names of a kind."""

    how: str                 # label | field
    source: int              # supagent_source.id
    name: str
    parent: str              # a field's index ("": a label, of many metrics)
    values: dict[str, str] = field(default_factory=dict)      # normalized -> as written there
    total: int = 0
    role: str = ""           # UPSTREAM_JOB holds jobs, those a thing waits for
    proof: Any = None        # evidence.Proof: does it hold the things of its kind? (None: the kind's only one)

    @property
    def cut(self) -> bool:
        return self.total > len(self.values)


@dataclass
class Kind:
    key: str
    label: str
    column: int
    holders: list[Holder] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)
    metrics: int = 0
    indices: int = 0
    panels: set[int] = field(default_factory=set)             # supagent_board_card.id
    score: float = 0.0
    known: bool = False                                       # one of FAMILIES: what it does with the others can be said
    doubt: set[str] = field(default_factory=set)              # the values known only by the name of their field (evidence)

    @property
    def total(self) -> int:
        """How many there are, those to confirm left out."""
        return max([len(self.values) - len(self.doubt)] + [h.total for h in self.holders if not evidence.weak(h)])


@dataclass
class Via:
    """Where two kinds are read together: an index with both fields, a metric with both labels."""

    how: str
    source: int
    parent: str
    a: str
    b: str
    shown: int = 0
    role: str = ""


@dataclass
class Tie:
    a: str                   # Kind.key, the left one
    b: str
    places: int = 0          # metrics and indices that hold both
    via: list[Via] = field(default_factory=list)
    indices: set[str] = field(default_factory=set)            # the indices, the exporters where both are surely held
    families: set[str] = field(default_factory=set)
    proof: Any = None        # evidence.Proof


@dataclass
class Atlas:
    kinds: dict[str, Kind] = field(default_factory=dict)
    ties: dict[tuple[str, str], Tie] = field(default_factory=dict)
    shown: list[str] = field(default_factory=list)            # the kinds drawn, the first ones by score
    pages: dict[str, int] = field(default_factory=dict)       # a value: how many of the team's pages name it
    signature: str = ""
    seconds: float = 0.0

    def of(self, value: str) -> list[Kind]:
        v = bare(value)
        return [k for k in self.kinds.values() if v in k.values]


# --------------------------------------------------------------------------------------------- #
# names
# --------------------------------------------------------------------------------------------- #
def plain_name(name: str) -> str:
    """kubernetes.pod_name, podName, POD_NAME: pod_name."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(name or "")) if not str(name).isupper() else str(name)
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return re.sub(r"^(?:kubernetes|k8s|exported)_(?=.)", "", s)


_SHORT: dict[str, str] = {}                                   # srv-1.example.com -> srv-1 (short_names, at each build)


def bare(value: str) -> str:
    """A value to compare: lower case, a host without its port, nor its domain when no other server has its name."""
    v = _whole(value)
    return _SHORT.get(v, v)


def _whole(value: str) -> str:
    return PORT.sub("", norm(str(value)).strip())


def short_names(names: Iterable[str]) -> dict[str, str]:
    """The servers written with their domain -> their names alone, when one server only has it (srv-1.paris and srv-1.lyon keep
    their domains)."""
    full: dict[str, set[str]] = defaultdict(set)
    for v in names:
        m = DOMAIN.match(v)
        if m and not m.group(1).isdigit():
            full[m.group(1)].add(v)
    return {next(iter(some)): short for short, some in full.items() if len(some) == 1}


def family_of(name: str) -> tuple[int, str] | None:
    """(its column, its kind) when the name of a label or a field is a known one, singular or plural."""
    p = plain_name(name)
    return FAMILY.get(p) or (FAMILY.get(p[:-1]) if p.endswith("s") else None)


def asked_for() -> set[str]:
    """The labels and fields an admin wants on the map."""
    return {plain_name(x) for x in setting("map.show", []) or []}


def is_thing(name: str) -> bool:
    """A label or field whose every name is worth keeping: a known one, or one an admin asks for."""
    return family_of(name) is not None and plain_name(name) != "job" or plain_name(name) in asked_for()


def describes(name: str) -> bool:
    """A name that says something of a thing (its status, a date) and is no thing itself."""
    p = plain_name(name)
    return family_of(name) is None and (not p or p.startswith("_") or any(t in PROPERTY or t.startswith("critic") for t in p.split("_")) or str(name).startswith("__"))


def _names(values: Iterable[Any]) -> dict[str, str]:
    """The values that are names: no number, no date, no sentence."""
    out = {}
    for v in values:
        s = str(v).strip()
        if 1 < len(s) <= 80 and not DATE.match(s) and s.count(" ") < 5:
            out.setdefault(_whole(s), s)
    return out


def _number(x: Any) -> int:
    m = re.match(r"\s*(?:>=|~)?\s*(\d+)", str(x if x is not None else ""))      # ">=5000": at least
    return int(m.group(1)) if m else 0


def same(a: dict[str, str], b: dict[str, str]) -> bool:
    """The same things: two in common at least ("unknown", "default" say nothing), and four in five of the shorter list."""
    small, big = (a, b) if len(a) <= len(b) else (b, a)
    common = sum(1 for v in small if v in big and v not in evidence.GENERIC)
    return common >= 2 and common >= 0.8 * len(small)


def alike(h: Holder, k: Kind) -> bool:
    """The holder holds this kind's things. A list that was cut is judged on what is left of it: two names in common; with
    no name at all, on how many there are (the names of both are of one family already)."""
    if h.values and k.values:
        return same(h.values, k.values) or ((h.cut or any(x.cut for x in k.holders)) and sum(1 for v in h.values if v in k.values and v not in evidence.GENERIC) >= 2)
    return h.total <= 3 * k.total and k.total <= 3 * h.total


def title_of(name: str) -> str:
    t = plain_name(name).replace("_", " ")
    t = t[:1].upper() + t[1:]
    return t if t.endswith("s") else t[:-1] + "ies" if re.search(r"[^aeiou]y$", t) else t + "s"


# --------------------------------------------------------------------------------------------- #
# the kinds and their links: from the dictionary and the dashboards' cards
# --------------------------------------------------------------------------------------------- #
LABELS_IN = re.compile(r"\b(?:by|on)\s*\(([^)]*)\)")
MATCHERS = re.compile(r"([a-zA-Z_]\w*)\s*(?:=~|!~|!=|=)\s*\"")
LEGEND = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


def labels_used(spec: dict[str, Any] | None) -> set[str]:
    """The labels a panel's queries split or filter by."""
    out: set[str] = set()
    for q in (spec or {}).get("queries") or []:
        e = str(q.get("expr") or "")
        for part in LABELS_IN.findall(e):
            out |= {x.strip() for x in part.split(",") if x.strip()}
        out |= set(MATCHERS.findall(e)) | set(LEGEND.findall(str(q.get("legend") or "")))
    return out - {"le", "__name__"}


def _holders() -> tuple[list[Holder], dict[tuple[int, str], dict[str, list[str]]]]:
    """(the labels and fields that hold names, {(source, metric or index): {label or field: [...]}})."""
    from supagent.light import names as N
    from supagent.models import KObject

    whole, asked = N.kept(), asked_for()
    known: dict[str, bool] = {}

    def no_thing(name: str) -> bool:
        if name not in known:
            known[name] = describes(name) and plain_name(name) not in asked
        return known[name]

    base = db.session.query(KObject.source_id, KObject.name, KObject.parent, KObject.stats).filter(KObject.gone_at.is_(None))
    out: list[Holder] = []
    for source, name, parent, stats in base.filter(KObject.kind == "field").yield_per(2000):
        if no_thing(name):
            continue
        listed, total = whole.get(("field", source, name, parent or ""), ((stats or {}).get("values") or [], 0))
        got, total = _names(listed), max(total, _number((stats or {}).get("cardinality")))
        if len(got) > 1 or (total > len(listed) and total > 1 and is_thing(name)):      # (thousands of servers, their names not kept)
            out.append(Holder("field", source, name, parent or "", got, max(len(got), total)))
    # a label has much the same values in every metric: the first twenty metrics say them
    ranked = db.session.query(KObject.id, sa.func.row_number().over(
        partition_by=(KObject.source_id, KObject.name), order_by=KObject.id).label("rn")).filter(
        KObject.kind == "label", KObject.gone_at.is_(None)).subquery()
    labels: dict[tuple[int, str], Holder] = {}
    for source, name, _parent, stats in base.filter(KObject.id.in_(db.session.query(ranked.c.id).filter(ranked.c.rn <= 20))).yield_per(2000):
        stats = stats or {}
        if no_thing(name) or not (stats.get("values") or stats.get("sample")):
            continue
        h = labels.setdefault((source, name), Holder("label", source, name, ""))
        for k, v in _names(stats.get("values") or stats["sample"]).items():
            h.values.setdefault(k, v)
        h.total = max(h.total, len(h.values), _number(stats.get("cardinality")))
    for (source, name), h in labels.items():
        if ("label", source, name, "") in whole:
            listed, total = whole[("label", source, name, "")]
            h.values = {**h.values, **_names(listed)}
            h.total = max(len(h.values), total)
    out += [h for h in labels.values() if len(h.values) > 1]
    global _SHORT
    _SHORT = short_names({v for h in out if (family_of(h.name) or (0, ""))[1] == "Servers" for v in h.values})
    if _SHORT:
        for h in out:
            h.values = {_SHORT.get(v, v): w for v, w in h.values.items()}
    names = {h.name for h in out}
    held: dict[tuple[int, str], dict[str, list[str]]] = {}
    for how in ("field", "label"):
        q = db.session.query(KObject.source_id, KObject.parent, KObject.name).filter(KObject.kind == how, KObject.gone_at.is_(None))
        for source, parent, name in q.yield_per(5000):
            if name in names:
                held.setdefault((source, parent or ""), {}).setdefault(how, []).append(name)
    return out, held


def _kinds(holders: list[Holder]) -> list[Kind]:
    """The holders of the same things together. The name brings them near, the values decide:
    * names of one family (NODE, node, instance, SERVER) or the same name: one kind when they hold the same values;
      also, for a family's names on the same side (fields, or labels), when the lists differ: each index has its own
      applications. A label and a field that share no value (the scrape's `job`, a batch's JOB) stay apart.
    * UPSTREAM_JOB holds jobs: a role of the kind, not another kind.
    * two names that share values but nothing in their names (ASSET_CLASS, BUSINESS_LINE) stay two kinds."""
    near: dict[str, list[Holder]] = defaultdict(list)
    for h in holders:
        p = plain_name(h.name)
        near[family_of(p)[1] if family_of(p) else p].append(h)
    out: list[Kind] = []
    keys: set[str] = set()
    for word, some in sorted(near.items(), key=lambda x: (not any(family_of(h.name) for h in x[1]), x[0])):
        family = next((family_of(h.name) for h in some if family_of(h.name)), None)
        groups: list[Kind] = []
        for h in sorted(some, key=lambda h: (-len(h.values), h.how, h.name, h.parent)):
            home = next((k for k in groups if alike(h, k)), None) or \
                (next((k for k in groups if any(x.how == h.how for x in k.holders)), None) if family else None)
            if home is None:
                home = Kind(key="", label=family[1] if family else title_of(h.name), column=family[0] if family else 2, known=bool(family))
                groups.append(home)
            home.holders.append(h)
            for v, w in h.values.items():
                home.values.setdefault(v, PORT.sub("", w))
        for i, k in enumerate(groups):
            k.key = plain_name(k.label)
            while k.key in keys:
                k.key = re.sub(r"_\d+$", "", k.key) + f"_{1 + sum(1 for x in keys if re.sub(r'_[0-9]+$', '', x) == re.sub(r'_[0-9]+$', '', k.key))}"
            keys.add(k.key)
            if i:
                k.label += f" ({k.holders[0].name})"
        out += groups
    for k in list(out):                                       # a role: its name ends with the other's
        p = plain_name(k.holders[0].name)
        head = p.split("_")[0]
        if head in ROLES and "_" in p:
            tail = p.split("_", 1)[1]
            home = next((x for x in out if x is not k and any(plain_name(h.name) == tail or
                         (family_of(tail) or (0, None))[1] == x.label for h in x.holders) and same(k.values, x.values)), None)
            if home is not None:
                for h in k.holders:
                    h.role = ROLES[head]
                home.holders += k.holders
                out.remove(k)
    return out


def build(signature: str = "") -> Atlas:
    from supagent.models import BoardCard

    t0 = time.time()
    at = Atlas(signature=signature)
    holders, held = _holders()
    kinds = _kinds(holders)
    for k in kinds:
        evidence.of_holders(k, plain_name)
    kind_of: dict[tuple[str, int, str, str], tuple[Kind, Holder]] = {}
    for k in kinds:
        for h in k.holders:
            kind_of[(h.how, h.source, h.name, h.parent)] = (k, h)
    by_label = defaultdict(list)
    for (how, _s, name, _p), (k, _h) in kind_of.items():
        if how == "label" and k not in by_label[name]:
            by_label[name].append(k)
    by_field: dict[tuple[str, str], Kind] = {(p.lower(), n.lower()): k for (how, _s, n, p), (k, _h) in kind_of.items() if how == "field"}
    # ---- the panels that split or filter by it
    used: Counter[str] = Counter()
    spread = known_indices().spread                           # (a panel on logs-* shows the index logs-app-*)
    for cid, uses, spec in db.session.query(BoardCard.id, BoardCard.uses, BoardCard.spec).filter(BoardCard.panel != ""):
        for u in spread(uses):
            what, _s, name = u.partition(":")
            used[u] += 1
            if what == "field" and "/" in name:
                index, _s, f = name.rpartition("/")
                k = by_field.get((index.lower(), f.lower()))
                if k is not None:
                    k.panels.add(cid)
        for label in labels_used(spec):
            for k in by_label.get(label, ()):
                k.panels.add(cid)
    # ---- what holds two of them
    for (source, parent), names in held.items():
        here: dict[str, tuple[Kind, Holder, str]] = {}
        for how, some in names.items():
            for name in some:
                got = kind_of.get((how, source, name, parent if how == "field" else ""))
                if got is None:
                    continue
                k, h = got
                if h.role:
                    here[k.key + "+" + h.role] = (k, h, how)
                    continue
                old = here.get(k.key)
                if old is None or (":" in next(iter(old[1].values.values()), "")):      # `node` rather than `instance` with its port
                    here[k.key] = (k, h, how)
        for k in {id(k): k for k, _h, _x in here.values()}.values():
            if parent and any(how == "field" for x, _h, how in here.values() if x is k):
                k.indices += 1
            else:
                k.metrics += 1
        items = list(here.values())
        shown = used.get(f"index:{parent}".lower(), 0) + used.get(f"metric:{parent}".lower(), 0)
        for i, (ka, ha, how) in enumerate(items):
            for kb, hb, _h in items[i + 1:]:
                if ha.role and hb.role or ((ha.role or hb.role) and ka is not kb and (ka if ha.role else kb).key in here):
                    continue                                  # (UPSTREAM_JOB beside JOB says something of the job, not of its team)
                a, b = ((ka, ha), (kb, hb))
                if ka is kb:                                  # JOB beside UPSTREAM_JOB: the first waits for the second
                    a, b = (a, b) if hb.role else (b, a)
                elif (a[0].column, a[0].label) > (b[0].column, b[0].label):
                    a, b = b, a
                tie = at.ties.setdefault((a[0].key, b[0].key), Tie(a[0].key, b[0].key))
                tie.places += 1
                doubt = evidence.weak(ha) or evidence.weak(hb)
                if not doubt and how == "field":
                    tie.indices.add(evidence.index_family(parent))
                elif not doubt:
                    tie.families.add(evidence.metric_family(parent))
                if doubt and (tie.indices or tie.families):
                    continue                                  # (read where both are surely what they are called)
                if len(tie.via) < 60 or shown or how == "field":      # (a label pair of 50,000 metrics: a few are enough)
                    tie.via.append(Via(how, source, parent, a[1].name, b[1].name, shown, (a[1].role or b[1].role) if ka is kb else SEEN if ha.role or hb.role or doubt else ""))
    at.pages, together = evidence.mentions(kinds, bare)
    by_key = {k.key: k for k in kinds}
    for tie in at.ties.values():                              # an index first (it counts what happened), then what is shown
        tie.proof = evidence.of_tie(tie, 0 if tie.a == tie.b else len(by_key[tie.a].panels & by_key[tie.b].panels), together.get((tie.a, tie.b), 0))
        tie.via.sort(key=lambda v: (bool(v.role), v.how != "field", -v.shown, v.parent))
        tie.via = tie.via[:3]
    # ---- which are worth a box
    wanted, hidden = ({plain_name(x) for x in setting(key, []) or []} for key in ("map.show", "map.hide"))
    for k in kinds:
        names = {plain_name(h.name) for h in k.holders} | {plain_name(k.label)}
        known = k.known and {(h.how, h.name) for h in k.holders} != {("label", "job")}      # (alone, the scrape's job: no thing)
        sides = len({h.how for h in k.holders})
        k.score = 3 * math.log2(1 + len(k.panels)) + math.log2(1 + k.metrics + 3 * k.indices) + (3 if known else 0) + (2 if sides > 1 else 0)
        if names & hidden or (not names & wanted and not (known or k.panels or sides > 1 or k.indices > 2)):
            k.score = 0.0
        if names & wanted:
            k.score += 100
    at.kinds = {k.key: k for k in sorted(kinds, key=lambda k: (-k.score, k.label)) if k.score > 0}
    at.ties = {key: t for key, t in at.ties.items() if t.a in at.kinds and t.b in at.kinds}
    at.shown = list(at.kinds)[:max(3, int(setting("map.kinds", KINDS_SHOWN) or KINDS_SHOWN))]
    db.session.commit()
    at.seconds = round(time.time() - t0, 2)
    log.info("supagent: the map: %d kinds, %d links between them, %.1f s", len(at.kinds), len(at.ties), at.seconds)
    return at


_LOCK = threading.Lock()
_STATE: dict[str, Any] = {"atlas": None, "checked": 0.0}


def _signature() -> str:
    from supagent.light import finder

    from supagent.models import Doc

    pages = db.session.query(sa.func.count(Doc.id), sa.func.max(Doc.id)).one()
    return "|".join(str(x) for x in (finder._signature(), *pages, *(setting(k, "") for k in ("map.show", "map.hide", "map.kinds"))))


def atlas(fresh: bool = False) -> Atlas:
    """The map in memory, built again when the dictionary or the dashboards changed (looked at every 30 seconds)."""
    at = _STATE["atlas"]
    if at is not None and not fresh and time.time() - _STATE["checked"] < 30:
        return at
    with _LOCK:
        at = _STATE["atlas"]
        sig = _signature()
        if fresh or at is None or at.signature != sig:
            at = _STATE["atlas"] = build(sig)
        _STATE["checked"] = time.time()
        return at


# --------------------------------------------------------------------------------------------- #
# words of a link
# --------------------------------------------------------------------------------------------- #
def words_of(a: Kind, b: Kind, role: str = "", one: bool = False) -> tuple[str, str]:
    """(what the left one does with the right one, the other way round); `one`: said of one thing, not of a kind. Only
    what is known of both is said; two others "go with" each other: they are seen together."""
    if role and role != SEEN:
        back = {"waits for": "is awaited by", "comes after": "comes before"}.get(role, "holds")
        return (role, back) if one else ({"waits for": "wait for", "comes after": "come after", "is part of": "are part of"}.get(role, role), back)
    if role or not a.known or not b.known or a.column == b.column or (a.column == 0 and b.column > 2):
        return ("goes with", "goes with") if one else ("go with", "go with")
    if b.column == 4:
        return ("runs on", "runs") if one else ("run on", "run")
    if b.column == 3:
        return ("runs in", "runs") if one else ("run in", "run")
    if a.label == "Teams":
        return ("owns", "belongs to") if one else ("own", "belong to")
    return ("uses", "used by") if one else ("use", "are used by")


# --------------------------------------------------------------------------------------------- #
# who may see what
# --------------------------------------------------------------------------------------------- #
class Viewer:
    """What the user who asks may see: the databases they may query, the dashboards they may open."""

    def __init__(self, username: str) -> None:
        from superset.models.core import Database

        from supagent.light.agent import LightAgent
        from supagent.models import Source
        from supagent.security import can_use_database

        self.username, self.agent = username, LightAgent(username)
        self.sources = set()
        for sid, did in db.session.query(Source.id, Source.database_id).all():
            d = db.session.get(Database, did) if did else None
            if d is not None and can_use_database(d):
                self.sources.add(sid)

    def kind(self, k: Kind) -> bool:
        return any(h.source in self.sources for h in k.holders)

    def values(self, k: Kind) -> dict[str, str]:
        if all(h.source in self.sources for h in k.holders):
            return k.values
        out: dict[str, str] = {}
        for h in k.holders:
            if h.source in self.sources:
                for v, w in h.values.items():
                    out.setdefault(v, PORT.sub("", w))
        return out

    def panels(self, ids: Iterable[int]) -> list[Any]:
        from supagent.models import BoardCard

        ids = list(ids)
        rows = []
        for i in range(0, len(ids), 500):
            rows += db.session.query(BoardCard).filter(BoardCard.id.in_(ids[i:i + 500])).all()
        return [c for c in rows if self.agent.may_open(c.system, c.board)]


# --------------------------------------------------------------------------------------------- #
# the state, from the readings the chat and the page keep ready
# --------------------------------------------------------------------------------------------- #
@dataclass
class States:
    odd: dict[str, list[dict[str, Any]]] = field(default_factory=dict)      # value -> what is unusual about it
    read: int = 0                                                            # production panels read, of how many
    total: int = 0
    lost: int = 0                                                            # of those, the ones that gave no answer
    period: str = "last 24 hours"

    @property
    def sure(self) -> bool:
        """Every production panel was read and answered: only then may "nothing unusual" be said."""
        return self.total > 0 and self.read == self.total and not self.lost

    def of(self, value: str) -> str:
        some = self.odd.get(value) or []
        return "alert" if any(x["state"] == "alert" for x in some) else "unusual" if some else ""


def production(viewer: Viewer) -> tuple[Any, int, list[Any]]:
    """(the period, how many production panels there are, the readings kept of them). Nothing is read here."""
    from supagent.agent import now
    from supagent.light import window as W
    from supagent.light.reading import Shared, _kept, _key, ready_window

    boards = [(b.system, b.board) for b in viewer.agent._status_boards()]
    ids = [p.id for p in viewer.agent._panels(boards)] if boards else []
    moment = now()
    if not ids:
        return W.default(moment), 0, []
    w = ready_window(viewer.username, ids, W.default(moment))
    cards = viewer.panels(ids)
    got = [_kept(_key(viewer.username, c, Shared(w, moment, where={}), True)) for c in cards]
    return w, len(cards), [r for r in got if r is not None]


def states(viewer: Viewer) -> States:
    """What is unusual, thing by thing, from the last readings of the production dashboards."""
    from supagent.light import say

    w, total, readings = production(viewer)
    st = States(read=len(readings), total=total, lost=say.not_read(readings), period=w.label)
    out = st.odd
    for r in readings:
        for x in r.lines:
            if not say._odd(x) or not x.name:
                continue
            said, dit = (re.sub(r"^\*\*.*?\*\*\s?:\s*", "", say.point(r, x, fr)) for fr in (False, True))
            for part in x.name.split(","):
                out.setdefault(bare(part), []).append({"title": r.title, "text": said, "text_fr": dit, "state": "alert" if x.color == "bad" else "unusual",
                                                       "board": r.board_title, "link": r.link or ""})
    return st


# --------------------------------------------------------------------------------------------- #
# one thing's neighbours, read now
# --------------------------------------------------------------------------------------------- #
@dataclass
class Near:
    kind: Kind
    verb: str
    left: bool                                                # drawn on the left of the thing
    rows: list[tuple[str, float]] = field(default_factory=list)
    more: bool = False
    unit: str = ""
    where: str = ""
    error: str = ""
    seconds: float = 0.0
    proof: Any = None


_NEAR: dict[tuple, tuple[float, list[Near]]] = {}


def _written(k: Kind, value: str, via: Via, own: str) -> str | None:
    """The value as this label or field writes it (None: it is known not to hold it)."""
    for h in k.holders:
        if (h.how, h.source, h.name) == (via.how, via.source, own) and (h.how == "label" or h.parent == via.parent):
            return h.values.get(value) or (k.values.get(value) if h.cut else None)
    return None


def _read_pair(via: Via, own: str, other: str, value: str, moment: dt.datetime) -> tuple[list[tuple[str, float]], bool, str, str]:
    from superset.models.core import Database

    from supagent.light.measures import _ident, _text
    from supagent.models import KObject, Source
    from supagent.security import can_use_database
    from supagent.tools import _promagg_connection, _run

    source = db.session.get(Source, via.source)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        raise PermissionError("you may not query its database")
    if via.how == "label":
        conn = _promagg_connection(database)
        db.session.commit()
        try:
            v = value.replace("\\", "\\\\").replace('"', '\\"')
            got = conn.client.query(f'count by ({other}) (last_over_time({via.parent}{{{own}="{v}"}}[1h]))', conn.zone.utc_ms(moment))
            rows = [(s.labels.get(other) or "", float(s.points[-1][1])) for s in got if s.points and s.labels.get(other)]
        finally:
            conn.close()
        return sorted(rows, key=lambda x: (-x[1], x[0])), False, "", f"metric {via.parent}"
    head = db.session.query(KObject.stats).filter_by(source_id=via.source, kind="index", name=via.parent).first()
    t = ((head[0] if head else None) or {}).get("time_field")
    for days in (1, 30) if t else (0,):
        cond = f"{_ident(t)} >= '{moment - dt.timedelta(days=days):%Y-%m-%d %H:%M:%S}' AND {_ident(t)} < '{moment:%Y-%m-%d %H:%M:%S}' AND " if days else ""
        _c, rows, more = _run(database, f"SELECT {_ident(other)}, COUNT(*) AS v FROM {_ident(via.parent)} WHERE {cond}{_ident(own)} = "
                                        f"{_text(value)} GROUP BY {_ident(other)} ORDER BY v DESC", 1000, extract=False)
        rows = [(str(a), float(b)) for a, b in rows if a not in (None, "")]
        if rows:
            break
    return rows, bool(more), "documents", f"index {via.parent}" + (f", last {'24 hours' if days == 1 else f'{days} days'}" if days else "")


def near(viewer: Viewer, k: Kind, value: str, seconds: float | None = None) -> list[Near]:
    """What this value is seen with, kind by kind, at the same time and under one time limit."""
    from flask import current_app

    from supagent.agent import now
    from supagent.light.reading import _short
    from supagent.security import acting_as

    at, moment = atlas(), now()
    slot = moment.replace(minute=moment.minute - moment.minute % 5, second=0, microsecond=0)
    key = (viewer.username, at.signature, k.key, value, slot)
    hit = _NEAR.get(key)
    if hit and time.time() - hit[0] < KEEP_SECONDS:
        return hit[1]
    todo: list[tuple[Near, list[tuple[Via, str, str, str]]]] = []
    for (a, b), tie in at.ties.items():
        if k.key not in (a, b) or (a not in at.shown and b not in at.shown):
            continue
        other = at.kinds[b if a == k.key else a]
        if not viewer.kind(other):
            continue
        for left in (False, True) if a == b else (a != k.key,):       # (a job: those it waits for, those that wait for it)
            ways = []
            for via in tie.via:
                own, its = (via.b, via.a) if left else (via.a, via.b)
                written = _written(k, value, via, own) if via.source in viewer.sources else None
                if written:
                    ways.append((via, own, its, written))
            if ways:
                fwd, back = words_of(at.kinds[a], at.kinds[b], ways[0][0].role, True)
                todo.append((Near(other, back if left else fwd, left, proof=tie.proof), ways[:2]))
    todo.sort(key=lambda x: (x[0].kind is not k, x[0].proof.level == evidence.WEAK, -x[0].kind.score))
    todo = todo[:7]
    app = current_app._get_current_object()
    db.session.commit()

    def work(n: Near, ways: list[tuple[Via, str, str, str]]) -> None:
        t0 = time.time()
        with app.app_context():
            try:
                with acting_as(viewer.username):
                    for via, own, its, written in ways:
                        try:
                            rows, more, unit, where = _read_pair(via, own, its, written, slot)
                        except Exception as ex:  # pylint: disable=broad-except   (the other place is tried)
                            db.session.rollback()
                            n.error = _short(ex)
                            continue
                        n.rows, n.more, n.unit, n.where, n.error = rows, more, unit, where, ""
                        if rows:
                            break
            finally:
                n.seconds = round(time.time() - t0, 2)
                db.session.remove()

    threads = [threading.Thread(target=work, args=x, daemon=True, name=f"supagent-map-{i}") for i, x in enumerate(todo)]
    for th in threads:
        th.start()
    limit = time.time() + float(seconds or setting("map.seconds", 8) or 8)
    late = False
    for th, (n, _w) in zip(threads, todo):
        th.join(max(0.0, limit - time.time()))
        if th.is_alive():
            late, n.error = True, "not read in time"
    out = [Near(n.kind, n.verb, n.left, list(n.rows), n.more, n.unit, n.where, n.error, n.seconds, n.proof) for n, _w in todo]
    if not late and not any(n.error for n in out):
        if len(_NEAR) > 500:
            _NEAR.clear()
        _NEAR[key] = (time.time(), out)
    return out


# --------------------------------------------------------------------------------------------- #
# answers: for the page, the LLM, the MCP service
# --------------------------------------------------------------------------------------------- #
def _panel_rows(viewer: Viewer, ids: Iterable[int], value: str = "", most: int = 6) -> tuple[list[dict[str, Any]], int]:
    cards = viewer.panels(ids)
    status = {(b.system, b.board) for b in viewer.agent._status_boards()}
    cards.sort(key=lambda c: ((c.system, c.board) not in status, {"grafana": 0, "osd": 1}.get(c.system, 2), c.board_title or "", c.place or 0))
    names = {"grafana": "Grafana", "osd": "Kibana", "superset": "Superset"}
    seen: set[str] = set()
    out = []
    for c in cards:
        if norm(c.title or "") in seen:
            continue
        seen.add(norm(c.title or ""))
        out.append({"title": c.title or "", "board": c.board_title or "", "system": names.get(c.system, c.system), "link": c.link or ""})
    return out[:most], len(out)


def _documents(names: list[str]) -> list[dict[str, str]]:
    from supagent.light import pages

    return [{"title": p.title, "link": p.link, "text": re.sub(r"[*`#]{1,3}(?=\S)|(?<=\S)[*`]{1,3}", "", p.text)} for p in pages.find(names, [])[:2]]


def unlisted(viewer: Viewer, key: str = "") -> str:
    """The kinds whose names are not all known, in words ("": all are)."""
    some = [f"{k.label.lower()} {len(viewer.values(k)):,} of {k.total:,}" for k in atlas().kinds.values()
            if viewer.kind(k) and (not key or k.key == key) and k.total > 1.05 * max(1, len(viewer.values(k)))]
    return f"Not every name is listed ({', '.join(some)}): the learning reads them." if some else ""


def about(ref: str, username: str) -> dict[str, Any] | None:
    """One thing: "pools/POOL_03" (a kind and a value), "pools" (a kind), "metric:up", "index:jobs", "board:grafana:prod"."""
    viewer, at = Viewer(username), atlas()
    if ref.startswith(("metric:", "index:")):
        return _data(viewer, at, *ref.split(":", 1))
    if ref.startswith("board:"):
        return _board(viewer, at, ref[6:])
    key, _s, value = ref.partition("/")
    k = at.kinds.get(key)
    if k is None or not viewer.kind(k):
        return None
    st = states(viewer)
    if not value:
        return _kind(viewer, at, k, st)
    v = bare(value)
    written = viewer.values(k).get(v)
    if written is None:
        return None
    groups = []
    for n in near(viewer, k, v):
        if not n.rows and not n.error:
            continue
        total = max(n.kind.total, len(n.rows))
        every = len(n.rows) >= 8 and len(n.rows) >= SHARED * total
        whole = sum(c for _x, c in n.rows) or 1.0
        even = len(n.rows) >= 6 and max(c for _x, c in n.rows) <= 1.5 * whole / len(n.rows)      # as much with each: no share to tell
        items = [{"name": name, "ref": f"{n.kind.key}/{name}", "count": int(c), "share": round(100 * c / whole, 1),
                  "state": st.of(bare(name))} for name, c in n.rows]
        flagged = [x for x in items[ITEMS:] if x["state"]][:3]      # one in trouble is named though it is not of the first
        groups.append({"kind": n.kind.key, "label": n.kind.label, "verb": n.verb, "left": n.left, "total": len(n.rows), "of": total,
                       "all": every, "even": even, "more": n.more, "items": items[:ITEMS] + flagged, "unit": n.unit, "where": n.where, "error": n.error, "proof": n.proof.to_json(), "proof_fr": n.proof.said(True)})
    groups.sort(key=lambda g: (not g["left"], not g["items"], g["proof"]["level"] == evidence.WEAK, g["all"]))
    shown, count = _panel_rows(viewer, k.panels)
    mine = st.odd.get(v) or []
    out = {"ref": f"{k.key}/{written}", "type": "value", "title": written, "kind": k.label, "kind_ref": k.key, "groups": groups,
           "now": mine[:4], "state": st.of(v) or ("normal" if st.sure else ""), "period": st.period,
           "panels": shown, "panels_total": count, "documents": _documents([written]),
           "held": _held(viewer, k, v)}
    known = evidence.of_value(k, v, viewer.sources, at.pages.get(v, 0))
    out["proof"] = known.to_json() if known else None
    out["text"] = text(out)
    return out


def _held(viewer: Viewer, k: Kind, value: str = "") -> list[str]:
    """The labels and fields that hold it, in words."""
    out = []
    for h in k.holders:
        if h.source in viewer.sources and (not value or value in h.values or h.cut):
            out.append((f"label {h.name}" if h.how == "label" else f"field {h.name} of {h.parent}") + (" (to confirm)" if evidence.weak(h) else ""))
    return sorted(dict.fromkeys(out), key=lambda x: x.endswith("(to confirm)"))[:6]


def _kind(viewer: Viewer, at: Atlas, k: Kind, st: States) -> dict[str, Any]:
    values = viewer.values(k)
    items = [{"name": values[v], "ref": f"{k.key}/{values[v]}", "state": st.of(v), **({"doubt": True} if v in k.doubt else {})}
             for v in sorted(values, key=lambda v: (v not in st.odd, v in k.doubt, v))]
    doubt = sum(1 for v in values if v in k.doubt)
    links = []
    for (a, b), t in at.ties.items():
        if a == b == k.key:
            links.append({"kind": k.key, "label": k.label, "total": k.total, "verb": "wait for", "places": t.places, "proof": t.proof.to_json()})
        elif k.key in (a, b):
            o = at.kinds[b if a == k.key else a]
            if viewer.kind(o):
                fwd, back = words_of(at.kinds[a], at.kinds[b], t.via[0].role if t.via else "")
                links.append({"kind": o.key, "label": o.label, "total": o.total, "verb": back if a != k.key else fwd, "places": t.places, "proof": t.proof.to_json()})
    shown, count = _panel_rows(viewer, k.panels)
    out = {"ref": k.key, "type": "kind", "title": k.label, "kind": "", "total": max(len(values) - doubt, k.total), "doubt": doubt, "listed": len(values), "items": items[:200],
           "links": sorted(links, key=lambda x: (evidence.RANK[x["proof"]["level"]], -x["places"]))[:8], "panels": shown, "panels_total": count, "held": _held(viewer, k),
           "metrics": k.metrics, "indices": k.indices, "documents": [], "now": [], "state": ""}
    out["text"] = text(out)
    return out


def _data(viewer: Viewer, at: Atlas, what: str, name: str) -> dict[str, Any] | None:
    """A metric or an index: what it is, the kinds it holds, the panels that show it."""
    from supagent.light import finder
    from supagent.models import KObject

    o = db.session.query(KObject).filter(KObject.kind == what, KObject.name == name, KObject.gone_at.is_(None),
                                         KObject.source_id.in_(viewer.sources or {-1})).order_by(KObject.id).first()
    if o is None:
        return None
    kinds = []
    held: set[str] = set()
    if what == "metric":
        from supagent.light.measures import labels_now

        held = {n for (n,) in db.session.query(KObject.name).filter(KObject.kind == "label", KObject.source_id == o.source_id, KObject.parent == name)}
        held = held or set(labels_now(o))                 # (no dashboard shows it: only its name was learned)
    for k in at.kinds.values():
        got = [h for h in k.holders if h.source == o.source_id and (h.how == "field" and h.parent == name if what == "index" else h.how == "label" and h.name in held)]
        if got:
            kinds.append({"kind": k.key, "label": k.label, "total": k.total, "by": got[0].name})
    ix = finder.index()
    ids = [ix.idents[d] for d in ix.used.get(f"{what}:{name}".lower(), [])]
    shown, count = _panel_rows(viewer, ids)
    out = {"ref": f"{what}:{name}", "type": what, "title": name, "kind": what.capitalize(), "about": o.description or o.backend_help or "",
           "unit": o.unit or "", "kinds": kinds, "near": [] if shown else _near(viewer, what, name), "panels": shown, "panels_total": count, "documents": _documents([name]), "now": [], "state": ""}
    out["text"] = text(out)
    return out


def _near(viewer: Viewer, what: str, name: str) -> list[dict[str, str]]:
    """Those of the same family that a dashboard shows (node_load15: node_load1): where to look instead."""
    from supagent.light import finder
    from supagent.models import KObject

    ix = finder.index()
    parts = re.split(r"[_.:-]+", name.lower())
    best: dict[str, tuple[int, str]] = {}
    for used, docs in ix.used.items():
        kind, _s, other = used.partition(":")
        if kind != what or not docs or other == name.lower():
            continue
        theirs = re.split(r"[_.:-]+", other)
        same = next((i for i, (a, b) in enumerate(zip(parts, theirs)) if a != b and re.sub(r"\d+$", "", a) != re.sub(r"\d+$", "", b)), min(len(parts), len(theirs)))
        if same >= 2:
            best[other] = (same, other)
    first = [other for _n, other in sorted(best.values(), key=lambda x: (-x[0], len(x[1]), x[1]))[:12]]
    written = {n.lower(): n for (n,) in db.session.query(KObject.name).filter(KObject.kind == what, sa.func.lower(KObject.name).in_(first), KObject.source_id.in_(viewer.sources or {-1}))}
    out: list[dict[str, str]] = []
    for other in [x for x in first if x in written]:
        rows, _count = _panel_rows(viewer, [ix.idents[d] for d in ix.used[f"{what}:{other}"]])
        if rows:
            out.append({"ref": f"{what}:{written[other]}", "name": written[other], "panel": rows[0]["title"]})
        if len(out) == 3:
            break
    return out


def _board(viewer: Viewer, at: Atlas, ref: str) -> dict[str, Any] | None:
    from supagent.models import BoardCard

    system, _s, board = ref.partition(":")
    if not viewer.agent.may_open(system, board):
        return None
    rows = db.session.query(BoardCard).filter_by(system=system, board=board).order_by(BoardCard.place, BoardCard.id).all()
    panels = [c for c in rows if c.panel]
    if not rows:
        return None
    ids = {c.id for c in panels}
    kinds = [{"kind": k.key, "label": k.label, "total": k.total, "by": f"{len(k.panels & ids)} panels"} for k in at.kinds.values()
             if k.panels & ids and viewer.kind(k)]
    data = Counter(str(u) for c in panels for u in c.uses or [] if str(u).startswith(("metric:", "index:")))
    out = {"ref": f"board:{ref}", "type": "board", "title": rows[0].board_title or board, "kind": "Dashboard", "kinds": kinds,
           "link": rows[0].link or "", "data": [{"ref": u, "name": u.split(":", 1)[1], "panels": n} for u, n in data.most_common(10)],
           "panels": [{"title": c.title or "", "board": "", "system": "", "link": c.link or ""} for c in panels[:12]],
           "panels_total": len(panels), "documents": [], "now": [], "state": ""}
    out["text"] = text(out)
    return out


def overview(username: str) -> dict[str, Any]:
    """The kinds, how they are connected, what is unusual now: one screen for any size of system."""
    viewer, at = Viewer(username), atlas()
    st = states(viewer)
    odd = st.odd
    seen = [at.kinds[x] for x in at.shown if viewer.kind(at.kinds[x])]
    keys = {k.key for k in seen}
    kinds, unusual = [], []
    for k in seen:
        values = viewer.values(k)
        mine = [v for v in odd if v in values]
        doubt = sum(1 for v in values if v in k.doubt)
        kinds.append({"kind": k.key, "label": k.label, "column": k.column, "total": max(len(values) - doubt, k.total), "doubt": doubt, "unusual": len(mine),
                      "alert": any(x["state"] == "alert" for v in mine for x in odd[v]), "panels": len(k.panels),
                      "examples": [values[v] for v in list(values)[:3 + doubt] if v not in k.doubt][:3]})
        unusual += [{"name": values[v], "ref": f"{k.key}/{values[v]}", "kind": k.label, **max(odd[v], key=lambda x: x["state"] == "alert")} for v in mine]
    ties = sorted((t for (a, b), t in at.ties.items() if a in keys and b in keys and a != b), key=lambda t: (t.proof.level == evidence.WEAK, -t.places))
    # every kind keeps its strongest link, then the strongest ones: never a web
    kept, linked = [], set()
    for t in ties:
        if t.a not in linked or t.b not in linked:
            kept.append(t)
            linked |= {t.a, t.b}
    for t in ties:
        if t not in kept and t.proof.level != evidence.WEAK and len(kept) < round(1.3 * len(seen)):
            kept.append(t)
    links = [{"a": t.a, "b": t.b, "verb": words_of(at.kinds[t.a], at.kinds[t.b], t.via[0].role if t.via else "")[0], "places": t.places, "proof": t.proof.to_json()} for t in kept]
    unusual.sort(key=lambda x: (x["state"] != "alert", x["name"]))
    others = [{"kind": k.key, "label": k.label, "total": k.total} for k in at.kinds.values() if k.key not in keys and viewer.kind(k)]
    out = {"kinds": kinds, "links": links, "unusual": unusual[:12], "others": others[:40], "read": st.read, "panels": st.total, "lost": st.lost,
           "period": st.period, "seconds": at.seconds}
    out["text"] = _overview_text(out)
    return out


def find(q: str, username: str, limit: int = 12, only: str = "") -> list[dict[str, Any]]:
    """What a few letters may name: values, kinds, dashboards, metrics, indices; the closest first. `only`: one kind's values."""
    from supagent.light import finder

    q = bare(q)
    if len(q) < 2:
        return []
    viewer, at = Viewer(username), atlas()
    out: list[tuple[float, dict[str, Any]]] = []
    words = [w for w in re.split(r"[^a-z0-9]+", q) if w]
    for k in at.kinds.values():
        if not viewer.kind(k) or (only and k.key != only):
            continue
        lab = norm(k.label)
        if not only and lab.startswith(q) or q.startswith(lab.rstrip("s")):
            out.append((9.0, {"ref": k.key, "name": k.label, "kind": f"{k.total} in all"}))
        n = 0
        values = viewer.values(k)
        if q in values:
            out.append((10.0 + min(0.9, k.score / 50), {"ref": f"{k.key}/{values[q]}", "name": values[q], "kind": k.label}))
        for v, w in values.items():
            s = 0.0 if v == q else 8.0 if v.startswith(q) else 6.0 if q in v else 5.0 if len(words) > 1 and all(x in v for x in words) else 0.0
            if s:
                out.append((s + min(0.9, k.score / 50) - min(0.5, len(v) / 200), {"ref": f"{k.key}/{w}", "name": w, "kind": k.label}))
                n += 1
                if n >= 400:
                    break
    ix = finder.index()
    asked = finder.words_of(q) if not only else []
    if asked:
        for h in ix.search(asked, ["board", "metric", "index"], viewer.sources, 8,
                           lambda d: viewer.agent.may_open(*ix.boards[d]) if d in ix.boards else True):
            ref = f"board:{h.system}:{h.board}" if h.kind == "board" else f"{h.kind}:{h.name}"
            out.append(((7.5 if h.exact else 5.5) * max(0.3, h.share), {
                "ref": ref, "name": h.name, "kind": {"board": "Dashboard", "metric": "Metric", "index": "Index"}[h.kind]}))
    out.sort(key=lambda x: -x[0])
    seen: set[str] = set()
    best = []
    for _s, r in out:
        if r["ref"] not in seen:
            seen.add(r["ref"])
            best.append(r)
        if len(best) >= limit:
            break
    return best


def between(a: str, b: str, username: str) -> dict[str, Any]:
    """How two things are linked: seen together, or through one kind both are seen with."""
    one, two = about(a, username), about(b, username)
    if not one or not two or one["type"] != "value" or two["type"] != "value":
        return {"found": False, "text": "One of the two is not a value the map knows."}
    for g in one["groups"]:
        if g["kind"] == two["kind_ref"]:
            rows = next((n.rows for n in near(Viewer(username), atlas().kinds[one["kind_ref"]], bare(one["title"])) if n.kind.key == g["kind"]), [])
            hit = next((c for x, c in rows if bare(x) == bare(two["title"])), None)
            if hit is not None:
                return {"found": True, "direct": True, "text": f"{one['title']} and {two['title']} are seen together: {int(hit):,} "
                                                               f"{g['unit'] or 'series'} ({g['where']}). {g['proof']['word'].capitalize()}: {g['proof']['why']}."}
    ours = {}
    for me, x in ((0, one), (1, two)):
        for g in x["groups"]:
            for i in g["items"]:
                ours.setdefault((g["label"], i["name"]), set()).add(me)
    both = [k for k, v in ours.items() if len(v) == 2]
    if both:
        by = defaultdict(list)
        for label, name in both:
            by[label].append(name)
        return {"found": True, "direct": False, "text": f"{one['title']} and {two['title']} are not seen together in one source; both go with " +
                "; ".join(f"{label.lower()} {', '.join(n[:5])}" for label, n in list(by.items())[:3]) + "."}
    return {"found": False, "text": f"Nothing read links {one['title']} and {two['title']}."}


# --------------------------------------------------------------------------------------------- #
# in words: what the LLM and other programs are given
# --------------------------------------------------------------------------------------------- #
def _sure(x: dict[str, Any]) -> str:
    """How sure a link is, after it: the reason only when it is to confirm."""
    p = x.get("proof")
    return "" if not p else f" [{p['word']}: {p['why']}]" if p["level"] == evidence.WEAK else f" [{p['word']}]"


def text(d: dict[str, Any], most: int = 5) -> str:
    """A thing in about 200 tokens: figures and names of the data, nothing to interpret."""
    out = [f"{d['title']}" + (f" ({d['kind']})" if d.get("kind") else f": {d.get('total', 0)} in all") +
           (f": {d['about']}" if d.get("about") else "") + (f" [{d['unit']}]" if d.get("unit") else "")]
    if d.get("proof"):
        out.append(f"{d['proof']['word'].capitalize()}: {d['proof']['why']}")
    if d.get("now"):
        out.append(f"UNUSUAL ({d['period']}): " + "; ".join(f"{x['title']}: {x['text']}" for x in d["now"][:3]))
    elif d.get("state") == "normal":
        out.append(f"Nothing unusual on the production dashboards ({d['period']}).")
    for g in d.get("groups") or []:
        if g["error"] and not g["items"]:
            out.append(f"{g['label']}: not read ({g['error']})")
        elif not g["items"]:
            continue
        elif g["all"]:
            bad = [i["name"] for i in g["items"] if i["state"]]
            out.append(f"{g['verb'].capitalize()} {g['label'].lower()}: {g['total']} of {g['of']}, shared by all" +
                       (f"; unusual: {', '.join(bad[:4])}" if bad else "") + f" ({g['where']}){_sure(g)}")
        else:
            out.append(f"{g['verb'].capitalize()} {g['label'].lower()}: " + ", ".join(
                i["name"] + (f" {i['share']:g}%" if g["unit"] and not g["even"] else "") + (" (unusual)" if i["state"] else "") for i in g["items"][:most]) +
                (f" and {g['total'] - most} more{', evenly' if g['even'] else ''}" if g["total"] > most else "") + f" ({g['where']}){_sure(g)}")
    if d.get("links"):
        out.append("Linked kinds: " + "; ".join(f"{x['verb']} {x['label'].lower()} ({x['total']}){_sure(x)}" for x in d["links"][:6]))
    if d.get("items") and d["type"] == "kind":
        first = [i for i in d["items"] if not i.get("doubt")][:12] or d["items"][:12]
        out.append("Values: " + ", ".join(i["name"] + (" (unusual)" if i["state"] else "") for i in first) +
                   (f" and {d['total'] - 12} more" if d["total"] > 12 else "") + (f"; {d['doubt']} more to confirm" if d.get("doubt") else ""))
    if d.get("kinds"):
        out.append("Holds: " + ", ".join(f"{x['label'].lower()} ({x['by']})" for x in d["kinds"][:8]))
    if d.get("data"):
        out.append("Reads: " + ", ".join(x["name"] for x in d["data"][:8]))
    if d.get("panels"):
        out.append("Shown on: " + "; ".join(p["title"] + (f" ({p['board']}, {p['system']})" if p["board"] else "") for p in d["panels"][:4]) +
                   (f" and {d['panels_total'] - 4} more" if d["panels_total"] > 4 else ""))
    elif d.get("near"):
        out.append("On no dashboard; of the same family: " + ", ".join(f"{x['name']} ({x['panel']})" for x in d["near"]))
    if d.get("held"):
        out.append("Held by: " + ", ".join(d["held"][:4]))
    for p in d.get("documents") or []:
        out.append(f"Page \"{p['title']}\": {p['text'][:240]}")
    return "\n".join(out)


def _overview_text(d: dict[str, Any]) -> str:
    names = {k["kind"]: k["label"] for k in d["kinds"]}
    out = ["KINDS: " + ", ".join(f"{k['label']} ({k['total']}" + (f", {k['unusual']} unusual" if k["unusual"] else "") + (f", {k['doubt']} more to confirm" if k["doubt"] else "") + ")" for k in d["kinds"])]
    if d["links"]:
        out.append("LINKS: " + "; ".join(f"{names[x['a']]} {x['verb']} {names[x['b']].lower()}" + (_sure(x) if x["proof"]["level"] != evidence.SURE else "") for x in d["links"]))
    if d["unusual"]:
        out.append(f"UNUSUAL ({d['period']}): " + "; ".join(f"{x['name']}: {x['title']}, {x['text']}" for x in d["unusual"][:6]))
    if d["panels"] and d["read"] < d["panels"]:
        out.append(f"(The state is not complete: {d['read']} of {d['panels']} production panels read in the last ten minutes.)")
    elif d.get("lost"):
        out.append(f"(The state is not complete: {d['lost']} of {d['panels']} production panels could not be read.)")
    return "\n".join(out)
