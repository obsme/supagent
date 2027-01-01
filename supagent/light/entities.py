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
import functools
import logging
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from typing import Any, Iterable

import sqlalchemy as sa
from superset import db

from supagent.knowledge import roles
from supagent.knowledge.words import norm
from supagent.light import edits, evidence, setting, sorting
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
_SERVER_TAIL = re.compile(r"_(?:host|hostname|server|servername|machine)$")      # (0.21.0) EXEC_HOST, source_server: servers too, whatever is said before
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
    apart: bool = False      # (0.14.3) the names of another label's kind that are of this one (sorting): nothing is read by it
    called: Any = None       # (0.16.0) (the column, the kind) a person said it holds, whatever its name (edits)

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
    title: str = ""                                           # (0.16.0) as people call it here; `label` stays what the code knows
    hand: dict[str, bool] = field(default_factory=dict)       # (0.16.0) "hide", "pin": said by hand (edits)

    @property
    def named(self) -> str:
        return self.title or self.label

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
    says: tuple[str, str] | None = None                       # (0.16.0) what a does with b, and b with a, said by hand
    why: Any = None                                           # evidence.Proof: the reason a person gave to it


@dataclass
class Atlas:
    kinds: dict[str, Kind] = field(default_factory=dict)
    ties: dict[tuple[str, str], Tie] = field(default_factory=dict)
    shown: list[str] = field(default_factory=list)            # the kinds drawn, the first ones by score
    pages: dict[str, int] = field(default_factory=dict)       # a value: how many of the team's pages name it
    what: Any = None                                          # sorting.Sorted: what each name is, and why (0.14.3)
    signature: str = ""
    seconds: float = 0.0
    # (0.16.0) what people said, laid over the data (edits)
    hand: Any = None                                          # edits.Edits
    placed: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)      # (kind, name) -> what was said of its place
    origin: dict[tuple[str, str], str] = field(default_factory=dict)                 # (kind, name) -> where the data have it
    gone: dict[tuple[str, str], str] = field(default_factory=dict)                   # (kind, name) -> the kind it went to, "": hidden
    also: dict[str, str] = field(default_factory=dict)                               # another name of a thing -> its ref
    links: dict[str, list[tuple[dict[str, Any], str, bool]]] = field(default_factory=dict)      # ref -> [(link, the other end, it is said of this one)]
    cut: set[frozenset[str]] = field(default_factory=set)                            # the kinds between which no link is drawn
    titles: dict[tuple[str, str], str] = field(default_factory=dict)                 # (0.16.1) (kind, name) -> as people call it here

    @functools.cached_property
    def server_names(self) -> frozenset[str]:
        """(0.21.0) The labels and fields that hold servers here, in small letters: those that a person put there too, whatever their name."""
        return frozenset(h.name.lower() for k in self.kinds.values() if k.label.split(" (")[0] == "Servers" for h in k.holders if not h.role)
    typed: set[str] = field(default_factory=set)                                     # the names that no source shows: only written by hand
    data: str = ""                                                                   # what the tables were when it was made
    base: Any = None                                                                 # what was read in them: a change by hand reads nothing again

    def item(self, k: Kind, written: str, **more: Any) -> dict[str, Any]:
        """A name for the page and the LLM: as people call it, and beside it the one the data have when it is another."""
        v = bare(written)
        title = self.titles.get((k.key, v))
        return {"name": title or written, "ref": f"{k.key}/{written}", **({"in_data": written} if title and v not in self.typed else {}), **more}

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
_FULLS: dict[str, str] = {}                                   # (0.21.0) srv-1 -> srv-1.example.com, the same the other way
_TWINS: dict[str, set[str]] = {}                              # (0.21.0) app-1 -> {app-1.paris, app-1.london}: several machines with one name


def twins() -> dict[str, set[str]]:
    """The short names that several machines have, each with its domain."""
    return _TWINS


def fulls() -> dict[str, str]:
    """The servers' names alone -> the one name with a domain that each has here."""
    return _FULLS


def ready_atlas() -> Any:
    """The map when it is in memory; None: it is not made for this."""
    return _STATE["atlas"]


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


def twin_names(names: Iterable[str]) -> dict[str, set[str]]:
    """The short names that several machines have."""
    full: dict[str, set[str]] = defaultdict(set)
    for v in names:
        m = DOMAIN.match(v)
        if m and not m.group(1).isdigit():
            full[m.group(1)].add(v)
    return {short: some for short, some in full.items() if len(some) > 1}


def family_of(name: str) -> tuple[int, str] | None:
    """(its column, its kind) when the name of a label or a field is a known one, singular or plural."""
    p = plain_name(name)
    return FAMILY.get(p) or (FAMILY.get(p[:-1]) if p.endswith("s") else None) or (FAMILY["server"] if _SERVER_TAIL.search(p) else None)


def asked_for() -> set[str]:
    """The labels and fields an admin wants on the map."""
    return {plain_name(x) for x in setting("map.show", []) or []} | edits.current().asked()


def is_thing(name: str) -> bool:
    """A label or field whose every name is worth keeping: a known one, or one an admin asks for."""
    return family_of(name) is not None and plain_name(name) != "job" or plain_name(name) in asked_for()


def describes(name: str) -> bool:
    """A name that says something of a thing (its status, a date) and is no thing itself."""
    p = plain_name(name)
    return family_of(name) is None and (not p or p.startswith("_") or any(t in PROPERTY or t.startswith("critic") for t in p.split("_")) or str(name).startswith("__"))


# (0.14.3) an identifier a program made up: a UUID (an exporter's `instance`), a container's or a commit's hash
MADE_UP = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|(?=[a-f]*\d)(?=\d*[a-f])[0-9a-f]{12,64}", re.I)
IN_BRACKETS = re.compile(r"^.+?\s*\(([A-Za-z][\w-]*\d[\w-]*(?:\.[\w-]+)*)\)$")      # cutter-1 (srv-7.example.com): srv-7.example.com


def unwrapped(values: dict[str, str]) -> dict[str, str]:
    """An exporter's `instance` with its server in brackets is that server (0.14.3)."""
    out: dict[str, str] = {}
    for v, w in values.items():
        m = IN_BRACKETS.match(w)
        out.setdefault(_whole(m.group(1)) if m else v, m.group(1) if m else w)
    return out


def _names(values: Iterable[Any]) -> dict[str, str]:
    """The values that are names: no number, no date, no sentence, no identifier made by a program."""
    out = {}
    for v in values:
        s = str(v).strip()
        if 1 < len(s) <= 80 and not DATE.match(s) and s.count(" ") < 5 and not MADE_UP.fullmatch(s):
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
    for h in out:
        if (family_of(h.name) or (0, ""))[1] == "Servers" and any("(" in w for w in h.values.values()):
            some = unwrapped(h.values)
            h.total, h.values = len(some) if not h.cut else max(len(some), h.total - len(h.values) + len(some)), some
    global _SHORT, _FULLS, _TWINS
    servers = {v for h in out if (family_of(h.name) or (0, ""))[1] == "Servers" for v in h.values}
    _SHORT, _TWINS = short_names(servers), twin_names(servers)
    _FULLS = {short: full for full, short in _SHORT.items()}
    if _SHORT:
        for h in out:
            whole_, h.values = not h.cut, {_SHORT.get(v, v): w for v, w in h.values.items()}
            h.total = len(h.values) if whole_ else h.total    # (0.21.0) one server written in four ways is one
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
        near[h.called[1] if h.called else family_of(p)[1] if family_of(p) else p].append(h)
    out: list[Kind] = []
    keys: set[str] = set()
    for word, some in sorted(near.items(), key=lambda x: (not any(h.called or family_of(h.name) for h in x[1]), x[0])):
        family = next((h.called or family_of(h.name) for h in some if h.called or family_of(h.name)), None)
        groups: list[Kind] = []
        for h in sorted(some, key=lambda h: (-len(h.values), h.how, h.name, h.parent)):
            home = next((k for k in groups if alike(h, k) or h.called), None) or \
                (next((k for k in groups if any(x.how == h.how for x in k.holders)), None) if family else None)
            if home is None:
                home = Kind(key="", label=family[1] if family else title_of(h.name), column=family[0] if family else 2, known=bool(family) and any(family[1] == x[1] for x in FAMILIES))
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


def _copies(holders: list[Holder]) -> list[Holder]:
    return [replace(h, values=dict(h.values), proof=None, role="") for h in holders]


def _read() -> dict[str, Any]:
    """What the build reads in the tables. Kept with the map: a change made by hand is on it at once (0.16.0)."""
    from supagent.models import BoardCard

    holders, held = _holders()
    spread = known_indices().spread                           # (a panel on logs-* shows the index logs-app-*)
    cards = [(cid, [str(u) for u in spread(uses)], labels_used(spec)) for cid, uses, spec in db.session.query(
        BoardCard.id, BoardCard.uses, BoardCard.spec).filter(BoardCard.panel != "")]
    return {"holders": holders, "held": held, "cards": cards, "asked": asked_for()}


def _called(h: Holder, hand: Any) -> tuple[int, str] | None:
    """What a person said this label or field holds: (its column, its kind)."""
    key = str(hand.holder(h.how, h.name, h.parent).get("kind") or "")
    if not key:
        return None
    family = next(((c, label) for c, label, _n in FAMILIES if plain_name(label) == key), None)
    e = hand.kinds.get(key) or {}
    return family or (int(e["column"]) if str(e.get("column", "")).isdigit() else 2, str(e.get("title") or key))


def build(signature: str = "", hand: Any = None, base: dict[str, Any] | None = None) -> Atlas:
    t0 = time.time()
    hand = hand if hand is not None else edits.current(True)
    base = base or _read()
    at = Atlas(signature=f"{signature}|{hand.version}", hand=hand, data=signature, base=base)
    holders, held = [h for h in _copies(base["holders"]) if not hand.holder(h.how, h.name, h.parent).get("hide")], base["held"]
    for h in holders:
        h.called = _called(h, hand)
    at.what = sorting.sort(holders, hand)
    kinds = _kinds([h for h in holders if h.values or h.total > 1])
    sorting.join(kinds, at.what)
    for k in kinds:
        evidence.of_holders(k, plain_name)
        sorting.settle(k, at.what)
        for h in k.holders:
            if h.called:
                h.proof = edits.proof(hand.holder(h.how, h.name, h.parent))
                k.doubt -= set(h.values)
    sorting.place(kinds, at.what)
    edits.on_kinds(hand, at, kinds)
    typed = {v for k in kinds for h in k.holders if h.how == "hand" for v in h.values}
    at.typed = {v for v in typed if not any(v in h.values for k in kinds for h in k.holders if h.how != "hand")}
    kind_of: dict[tuple[str, int, str, str], tuple[Kind, Holder]] = {}
    for k in kinds:
        for h in (h for h in k.holders if not h.apart):
            kind_of[(h.how, h.source, h.name, h.parent)] = (k, h)
    by_label = defaultdict(list)
    for (how, _s, name, _p), (k, _h) in kind_of.items():
        if how == "label" and k not in by_label[name]:
            by_label[name].append(k)
    by_field: dict[tuple[str, str], Kind] = {(p.lower(), n.lower()): k for (how, _s, n, p), (k, _h) in kind_of.items() if how == "field"}
    # ---- the panels that split or filter by it
    used: Counter[str] = Counter()
    for cid, uses, labels in base["cards"]:
        for u in uses:
            what, _s, name = u.partition(":")
            used[u] += 1
            if what == "field" and "/" in name:
                index, _s, f = name.rpartition("/")
                k = by_field.get((index.lower(), f.lower()))
                if k is not None:
                    k.panels.add(cid)
        for label in labels:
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
    for (key, v), to in ((x, plain_name(label)) for label, some in at.what.moved.items() for name, _w, h in some for x in [(plain_name((h.called or family_of(h.name) or (0, ""))[1]), name)]):
        at.gone.setdefault((key, v), to)                      # (sorted elsewhere by the proofs: a link to it finds it there)
    # ---- which are worth a box
    wanted, hidden = ({plain_name(x) for x in setting(key, []) or []} for key in ("map.show", "map.hide"))
    for k in kinds:
        names = {plain_name(h.name) for h in k.holders} | {plain_name(k.label)}
        known = k.known and {(h.how, h.name) for h in k.holders} != {("label", "job")}      # (alone, the scrape's job: no thing)
        sides = len({h.how for h in k.holders})
        k.score = 3 * math.log2(1 + len(k.panels)) + math.log2(1 + k.metrics + 3 * k.indices) + (3 if known else 0) + (2 if sides > 1 else 0)
        if names & hidden or (not names & wanted and not (known or k.panels or sides > 1 or k.indices > 2)):
            k.score = 0.0
        if names & wanted or k.hand.get("pin"):
            k.score += 100
        if k.hand.get("added"):                               # (0.16.1: a name put there by hand is never lost with its kind)
            k.score = max(k.score, 1.0)
        if k.hand.get("hide"):
            k.score = 0.0
    at.kinds = {k.key: k for k in sorted(kinds, key=lambda k: (-k.score, k.label)) if k.score > 0}
    at.ties = {key: t for key, t in at.ties.items() if t.a in at.kinds and t.b in at.kinds}
    edits.on_ties(hand, at)
    most = max(3, int(setting("map.kinds", KINDS_SHOWN) or KINDS_SHOWN))
    at.shown = list(dict.fromkeys([*list(at.kinds)[:most], *[k for k, x in at.kinds.items() if x.hand.get("added")][:6]]))
    db.session.commit()
    at.seconds = round(time.time() - t0, 2)
    log.info("supagent: the map: %d kinds, %d links between them, %.1f s", len(at.kinds), len(at.ties), at.seconds)
    return at


_LOCK = threading.Lock()
_STATE: dict[str, Any] = {"atlas": None, "checked": 0.0, "thread": None, "failed": False, "pid": 0}
CHECK_S = 30


def _signature() -> str:
    from supagent.light import finder, inventory, texts

    return "|".join(str(x) for x in (finder._signature(), inventory.signature(), texts.stamp(), *(setting(k, "") for k in ("map.show", "map.hide", "map.kinds"))))


def atlas(fresh: bool = False) -> Atlas:
    """The map in memory. What a person changed is on it at once; when the dictionary, the dashboards or the documents changed (looked at
    every 30 seconds) it is made again in the background, and nobody waits for it (0.16.1). `fresh`: made now (the learning)."""
    at, hand = _STATE["atlas"], edits.current(fresh)
    if at is not None and not fresh and at.hand.version == hand.version:
        if time.time() - _STATE["checked"] >= CHECK_S:
            _STATE["checked"] = time.time()
            if at.data != _signature():
                _later()
        return at
    making = _STATE["thread"]
    if at is None and not fresh and making is not None and making is not threading.current_thread():
        making.join()                                         # (the first one is being made: not twice)
    with _LOCK:
        at = _STATE["atlas"]
        if fresh or at is None:
            at = build(_signature(), hand)
            _STATE["checked"] = time.time()
        elif at.hand.version != hand.version:
            at = build(at.data, hand, at.base if at.base["asked"] == asked_for() else None)      # (a field asked for by hand is read)
        _STATE["atlas"] = at
        return at


def _later(wait: float = 0.0) -> threading.Thread:
    """The map made in the background, one at a time for a process."""
    from flask import current_app

    app = current_app._get_current_object()

    def work() -> None:
        time.sleep(wait)
        try:
            with app.app_context():
                try:
                    at = build(_signature(), edits.current(True))
                    with _LOCK:
                        _STATE.update(atlas=at, checked=time.time())
                finally:
                    db.session.remove()
        except Exception:  # pylint: disable=broad-except   (the map in place goes on; without one, the page's own try says why)
            _STATE["failed"] = True
            log.warning("supagent: the map was not made again", exc_info=True)
        finally:
            _STATE["thread"] = None
    with _BUILDING:
        t = _STATE["thread"]
        if t is None:
            _STATE["failed"] = False
            t = _STATE["thread"] = threading.Thread(target=work, daemon=True, name="supagent-map")
            t.start()
    return t


_BUILDING = threading.Lock()


def ready(seconds: float = 3.0) -> bool:
    """The map is in memory, or is before `seconds`: the page says that it is being made rather than wait without a word (0.16.1)."""
    if _STATE["atlas"] is None and not _STATE["failed"]:
        _later().join(seconds)
    failed, _STATE["failed"] = _STATE["failed"], False
    return failed or _STATE["atlas"] is not None


def warm(app: Any) -> None:
    """The first request that a web process answers, whatever it asks for: the map and the names of the chat are made ready behind it, so
    that nobody finds them cold (0.16.1)."""

    def first() -> None:
        if _STATE["pid"] == os.getpid():
            return
        _STATE["pid"] = os.getpid()
        _later(1.0)
    app.before_request(first)


# --------------------------------------------------------------------------------------------- #
# words of a link
# --------------------------------------------------------------------------------------------- #
def words_of(a: Kind, b: Kind, role: str = "", one: bool = False) -> tuple[str, str]:
    """(what the left one does with the right one, the other way round); `one`: said of one thing, not of a kind. Only
    what is known of both is said; two others "go with" each other: they are seen together."""
    ca, cb = (next((c for c, label, _n in FAMILIES if label == k.label), k.column) for k in (a, b))      # (drawn elsewhere by hand: the same thing)
    if ca > cb and not role:
        return words_of(b, a, role, one)[::-1]
    if role and role != SEEN:
        back = {"waits for": "is awaited by", "comes after": "comes before"}.get(role, "holds")
        return (role, back) if one else ({"waits for": "wait for", "comes after": "come after", "is part of": "are part of"}.get(role, role), back)
    if role or not a.known or not b.known or ca == cb or (ca == 0 and cb > 2):
        return ("goes with", "goes with") if one else ("go with", "go with")
    if cb == 4:
        return ("runs on", "runs") if one else ("run on", "run")
    if cb == 3:
        return ("runs in", "runs") if one else ("run in", "run")
    if a.label == "Teams":
        return ("owns", "belongs to") if one else ("own", "belong to")
    return ("uses", "used by") if one else ("use", "are used by")


def _does(k: Kind, other: Kind) -> str:
    """What a thing of the first kind does with one of the other."""
    first = (k.column, k.label) <= (other.column, other.label)
    return words_of(*((k, other) if first else (other, k)), "", True)[0 if first else 1]


def verbs(at: Atlas, t: Tie, role: str | None = None, one: bool = False) -> tuple[str, str]:
    """The words of a link: those a person gave it, else what is known of its two kinds."""
    return t.says or words_of(at.kinds[t.a], at.kinds[t.b], (t.via[0].role if t.via else "") if role is None else role, one)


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
        self._part: dict[int, tuple[Kind, dict[str, str]]] = {}      # (0.16.1) what of a kind this person sees, made once: thousands of names are confirmed at once
        self.sources = set()
        for sid, did in db.session.query(Source.id, Source.database_id).all():
            d = db.session.get(Database, did) if did else None
            if d is not None and can_use_database(d):
                self.sources.add(sid)
        if self.sources:
            self.sources.add(0)                               # (0.16.0) what was added by hand: for all who read the data of the map

    def kind(self, k: Kind) -> bool:
        return any(h.source in self.sources for h in k.holders)

    def values(self, k: Kind) -> dict[str, str]:
        if all(h.source in self.sources for h in k.holders):
            return k.values
        if id(k) in self._part:
            return self._part[id(k)][1]
        out: dict[str, str] = {}
        for h in k.holders:
            if h.source in self.sources:
                for v, w in h.values.items():
                    out.setdefault(v, PORT.sub("", w))
        self._part[id(k)] = (k, out)
        return out

    def total(self, k: Kind) -> int:
        """How many there are, as far as this person may know."""
        if all(h.source in self.sources for h in k.holders):
            return k.total
        mine = self.values(k)
        return max([sum(1 for v in mine if v not in k.doubt)] + [h.total for h in k.holders if h.source in self.sources and not evidence.weak(h)])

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
    read: int = 0                                                            # production figures read, of how many
    total: int = 0
    lost: int = 0                                                            # of those, the ones that gave no answer
    period: str = "last 24 hours"

    @property
    def sure(self) -> bool:
        """Every production figure was read and answered: only then may "nothing unusual" be said."""
        return self.total > 0 and self.read == self.total and not self.lost

    def of(self, value: str) -> str:
        some = self.odd.get(value) or []
        return "alert" if any(x["state"] == "alert" for x in some) else "unusual" if some else ""


def production(viewer: Viewer) -> tuple[Any, int, list[Any]]:
    """(the period, how many production figures there are, the readings kept of them). Nothing is read here."""
    from supagent.common import now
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
    why: Any = None                                           # (0.16.0) the reason a person gave to the link


_NEAR: dict[tuple, tuple[float, list[Near]]] = {}
_PAIRS: dict[tuple, tuple[float, tuple]] = {}                 # (0.16.0) each reading: a change made by hand asks the sources for nothing


def _pair(username: str, via: Via, own: str, other: str, value: str, moment: dt.datetime, spans: tuple[int, ...] = (1, 30)) -> tuple[list[tuple[str, float]], bool, str, str]:
    key = (username, via.how, via.source, via.parent, own, other, value, moment, *(() if spans == (1, 30) else spans))
    hit = _PAIRS.get(key)
    if hit is None or time.time() - hit[0] >= KEEP_SECONDS:
        if len(_PAIRS) > 2000:
            _PAIRS.clear()
        hit = _PAIRS[key] = (time.time(), _read_pair(via, own, other, value, moment, *(() if spans == (1, 30) else (spans,))))
    return hit[1]


def _written(k: Kind, value: str, via: Via, own: str) -> str | None:
    """The value as this label or field writes it (None: it is known not to hold it)."""
    for h in k.holders:
        if (h.how, h.source, h.name) == (via.how, via.source, own) and (h.how == "label" or h.parent == via.parent):
            if h.apart and value not in h.values:
                continue
            return h.values.get(value) or (k.values.get(value) if h.cut or any(x.how == "hand" and value in x.values for x in k.holders) else None)
    return None


def _read_pair(via: Via, own: str, other: str, value: str, moment: dt.datetime, spans: tuple[int, ...] = (1, 30)) -> tuple[list[tuple[str, float]], bool, str, str]:
    from superset.models.core import Database

    from supagent.light import hosts
    from supagent.light.measures import _condition, _ident, _matcher
    from supagent.models import KObject, Source
    from supagent.security import can_use_database
    from supagent.sources import _promagg_connection, _run

    def once(rows: list[tuple[str, float]]) -> list[tuple[str, float]]:
        """(0.21.0) A server that is written in several ways is one neighbour."""
        if not hosts.is_server(other):
            return rows
        out: dict[str, tuple[str, float]] = {}
        for name, n in rows:
            out[bare(name)] = (out.get(bare(name), (name, 0.0))[0], out.get(bare(name), (name, 0.0))[1] + n)
        return sorted(out.values(), key=lambda x: (-x[1], x[0]))
    source = db.session.get(Source, via.source)
    database = db.session.get(Database, source.database_id) if source is not None else None
    if database is None or not can_use_database(database):
        raise PermissionError("you may not query its database")
    if via.how == "label":
        conn = _promagg_connection(database)
        db.session.commit()
        try:
            got = conn.client.query(f"count by ({other}) (last_over_time({via.parent}{{{_matcher(own, '=', [value])}}}[1h]))", conn.zone.utc_ms(moment))
            rows = [(s.labels.get(other) or "", float(s.points[-1][1])) for s in got if s.points and s.labels.get(other)]
        finally:
            conn.close()
        return once(sorted(rows, key=lambda x: (-x[1], x[0]))), False, "", f"metric {via.parent}"
    head = db.session.query(KObject.stats).filter_by(source_id=via.source, kind="index", name=via.parent).first()
    t = ((head[0] if head else None) or {}).get("time_field")
    for days in spans if t else (0,):
        cond = f"{_ident(t)} >= '{moment - dt.timedelta(days=days):%Y-%m-%d %H:%M:%S}' AND {_ident(t)} < '{moment:%Y-%m-%d %H:%M:%S}' AND " if days else ""
        _c, rows, more = _run(database, f"SELECT {_ident(other)}, COUNT(*) AS v FROM {_ident(via.parent)} WHERE {cond}{_condition(own, '=', [value])} "
                                        f"GROUP BY {_ident(other)} ORDER BY v DESC", 1000, extract=False)
        rows = [(str(a), float(b)) for a, b in rows if a not in (None, "")]
        if rows:
            break
    return once(rows), bool(more), "documents", f"index {via.parent}" + (f", last {'24 hours' if days == 1 else f'{days} days'}" if days else "")


def near(viewer: Viewer, k: Kind, value: str, seconds: float | None = None, asks: bool = True) -> list[Near] | None:
    """What this value is seen with, kind by kind, at the same time and under one time limit. `asks` False: the sources are asked for
    nothing, None when something is not in memory (0.16.1: the page draws the thing at once, and its neighbours when they come)."""
    from flask import current_app

    from supagent.common import now
    from supagent.light.reading import _short
    from supagent.security import acting_as

    at, moment = atlas(), now()
    slot = moment.replace(minute=moment.minute - moment.minute % 5, second=0, microsecond=0)
    key = (viewer.username, at.signature, k.key, value, slot)
    hit = _NEAR.get(key)
    if hit and time.time() - hit[0] < KEEP_SECONDS:
        return hit[1]
    todo: list[tuple[Near, list[tuple[Via, str, str, str]]]] = []
    apart = {(h.how, h.source, h.name, h.parent) for h in k.holders if h.apart and value in h.values}
    lent: set[str] = set()
    for (a, b), tie in at.ties.items():
        mine = k.key in (a, b)
        if a not in at.shown and b not in at.shown and not tie.says:
            continue
        # (0.16.0) a name sorted out of a label (a container among the servers): its links are read by that label all the same
        side = None if mine or a == b or not apart else next((x for x, own in ((a, lambda v: v.a), (b, lambda v: v.b)) if any(
            (v.how, v.source, own(v), v.parent if v.how == "field" else "") in apart for v in tie.via)), None)
        if not mine and side is None:
            continue
        me = k.key if mine else side
        other = at.kinds[b if a == me else a]
        if not viewer.kind(other) or (side and (other is k or other.key in lent)):
            continue
        for left in (False, True) if a == b else (a != me,):       # (a job: those it waits for, those that wait for it)
            ways = []
            for via in tie.via:
                own, its = (via.b, via.a) if left else (via.a, via.b)
                written = _written(k, value, via, own) if via.source in viewer.sources else None
                if written:
                    ways.append((via, own, its, written))
            if ways:
                if side:
                    lent.add(other.key)
                    fwd = back = _does(k, other)
                else:
                    fwd, back = verbs(at, tie, ways[0][0].role, True)
                todo.append((Near(other, back if left else fwd, left, proof=tie.proof, why=tie.why), ways[:2]))
    todo.sort(key=lambda x: (x[0].kind is not k, x[0].proof.level == evidence.WEAK, -x[0].kind.score))
    todo = todo[:7]
    if not asks and not all((hit := _PAIRS.get((viewer.username, via.how, via.source, via.parent, own, its, written, slot))) is not None and time.time() - hit[0] < KEEP_SECONDS
                            for _n, ways in todo for via, own, its, written in ways[:1]):
        return None
    app = current_app._get_current_object()
    db.session.commit()

    def work(n: Near, ways: list[tuple[Via, str, str, str]]) -> None:
        t0 = time.time()
        with app.app_context():
            try:
                with acting_as(viewer.username):
                    for via, own, its, written in ways:
                        try:
                            rows, more, unit, where = _pair(viewer.username, via, own, its, written, slot)
                        except Exception as ex:  # pylint: disable=broad-except   (the other place is tried)
                            db.session.rollback()
                            n.error = _short(ex)
                            continue
                        rows = [(name, c) for name, c in rows if not MADE_UP.fullmatch(name) and at.gone.get((n.kind.key, bare(name))) != ""]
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
    out = [Near(n.kind, n.verb, n.left, list(n.rows), n.more, n.unit, n.where, n.error, n.seconds, n.proof, n.why) for n, _w in todo]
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

    return [{"title": p.title, "link": p.link, "text": re.sub(r"[*`#]{1,3}(?=\S)|(?<=\S)[*`]{1,3}", "", p.text)} for p in pages.find(names, [])
            if not re.search(r"\bansible_\w+\s*=", p.text)][:2]     # (a list of hosts says nothing of one: its card names the inventory)


def unlisted(viewer: Viewer, key: str = "") -> str:
    """The kinds whose names are not all known, in words ("": all are)."""
    some = [f"{k.named.lower()} {len(viewer.values(k)):,} of {viewer.total(k):,}" for k in atlas().kinds.values()
            if viewer.kind(k) and (not key or k.key == key) and viewer.total(k) > 1.05 * max(1, len(viewer.values(k)))]
    return f"Not every name is listed ({', '.join(some)}): the learning reads them." if some else ""


def servers_of(value: str, username: str, moment: dt.datetime, most: int = 200) -> tuple[list[str], str]:
    """(0.21.0) (the servers that this application, this job, this pool ran on in the 30 days before `moment`, where that was read), by the links of the map: how "the cpu of SHOP" is read of
    metrics that know servers only. Every source of the link is read, up to four: one alone may know a part of them. ([], ""): it is a server, no link is sure enough, or the list is not whole."""
    viewer, at = Viewer(username), atlas()
    moment = moment.replace(minute=moment.minute - moment.minute % 5, second=0, microsecond=0)
    for k in at.of(value):
        if k.label.split(" (")[0] == "Servers":
            return [], ""
        if not viewer.kind(k):
            continue
        no = {other for x, other, _f in (at.links.get(f"{k.key}/{bare(value)}") or []) + (at.links.get(k.key) or []) if x.get("hide")}
        found: dict[str, str] = {}
        read: list[str] = []
        for (a, b), tie in at.ties.items():
            other = at.kinds.get(b if a == k.key else a) if k.key in (a, b) and a != b else None
            if other is None or other.label.split(" (")[0] != "Servers" or other.key in no or not viewer.kind(other) or tie.proof is None or tie.proof.level == evidence.WEAK:
                continue
            for via in [v for v in tie.via if v.source in viewer.sources][:4]:
                own, its = (via.a, via.b) if a == k.key else (via.b, via.a)
                if not (written := _written(k, bare(value), via, own)):
                    continue
                rows, more, _unit, where = _pair(username, via, own, its, written, moment, (30,))
                if more:
                    return [], ""
                some = {bare(name): name for name, _c in rows if at.gone.get((other.key, bare(name))) is None and f"{other.key}/{bare(name)}" not in no}
                read += [where.split(",")[0].split(" ", 1)[-1]] if some else []
                found = {**some, **found}
        if found:
            return (sorted(found.values()), ", ".join(dict.fromkeys(read))) if len(found) <= most else ([], "")
    return [], ""


def _by_kind(viewer: Viewer, at: Atlas, n: Near) -> list[tuple[Kind, list[tuple[str, float]]]]:
    """What was read under one label, kind by kind: the containers that a server's label holds are no servers."""
    out: dict[str, tuple[Kind, list[tuple[str, float]]]] = {n.kind.key: (n.kind, [])}
    for name, c in n.rows:
        o = at.kinds.get(at.gone.get((n.kind.key, bare(name))) or "")
        o = o if o is not None and viewer.kind(o) else n.kind
        out.setdefault(o.key, (o, []))[1].append((name, c))
    return [x for x in out.values() if x[1]] or [(n.kind, [])]


def _seen_with(viewer: Viewer, st: States, kind: Kind, verb: str, rows: list[tuple[str, float]], n: Near) -> dict[str, Any]:
    total = max(viewer.total(kind), len(rows))
    every = len(rows) >= 8 and len(rows) >= SHARED * total
    whole = sum(c for _x, c in n.rows) or 1.0
    even = len(rows) >= 6 and max(c for _x, c in rows) <= 1.5 * sum(c for _x, c in rows) / len(rows)      # as much with each: no share to tell
    items = [atlas().item(kind, name, count=int(c), share=round(100 * c / whole, 1), state=st.of(bare(name))) for name, c in rows]
    flagged = [x for x in items[ITEMS:] if x["state"]][:3]      # one in trouble is named though it is not of the first
    return {"kind": kind.key, "label": kind.named, "verb": verb, "left": n.left, "total": len(rows), "of": total, "all": every, "even": even, "more": n.more,
            "items": items[:ITEMS] + flagged, "unit": n.unit, "where": n.where, "error": n.error, "proof": n.proof.to_json(), "proof_fr": n.proof.said(True),
            **({"why": n.why.why, "why_fr": n.why.fr} if n.why else {})}


def _by_hand(viewer: Viewer, at: Atlas, st: States, some: list[tuple[dict[str, Any], str, bool]], me: str) -> list[dict[str, Any]]:
    """The links people wrote for a thing, as those read from the data: one box for a kind and a verb, with their reason (0.16.0)."""
    from supagent.models import BoardCard, KObject

    out: dict[tuple[str, str], dict[str, Any]] = {}
    for x, other, mine in some:
        if x.get("hide"):
            continue
        says = str(x.get("says") or "goes with")
        key, _s, v = other.partition("/")
        k = at.kinds.get(key)
        if other.startswith("board:"):
            system, _s, board = other[6:].partition(":")
            name = (db.session.query(BoardCard.board_title).filter_by(system=system, board=board).order_by(BoardCard.panel).limit(1).scalar() or "") if viewer.agent.may_open(system, board) else ""
            label, ref = "Dashboards", other
        elif other.startswith(("metric:", "index:")):
            what, _s, name = other.partition(":")
            if not db.session.query(KObject.id).filter(KObject.kind == what, KObject.name == name, KObject.gone_at.is_(None), KObject.source_id.in_(viewer.sources or {-1})).first():
                continue
            label, ref = {"metric": "Metrics", "index": "Indices"}[what], other
        elif k is None or not viewer.kind(k):
            continue
        else:
            name = viewer.values(k).get(v, "") if v else k.named
            label, ref = k.named, f"{key}/{name}" if v else key
        if not name:
            continue
        item = at.item(k, name) if v and k is not None else {"name": name, "ref": ref}
        name = item["name"]
        verb = says if mine else edits.back(says)
        proof = edits.proof(x, f"{me} {says} {name}" if mine else f"{name} {says} {me}")
        g = out.setdefault((label, verb), {"kind": key if k is not None else "", "label": label, "verb": verb, "left": not mine, "total": 0, "of": 0, "all": False, "even": True, "more": False, "items": [],
                                           "unit": "", "where": "", "error": "", "proof": proof.to_json(), "proof_fr": proof.said(True), "by_hand": True})
        g["items"].append({**item, "count": 1, "share": 100.0, "state": st.of(v) if v else ""})
        g["total"] = g["of"] = len(g["items"])
        if 1 < len(g["items"]) <= 4:                           # (their reasons, while they can be read)
            g["proof"]["why"] += f"; {proof.why}"
            g["proof_fr"] += f" ; {proof.fr}"
        elif len(g["items"]) == 5:
            g["proof"]["why"] += "; and others"
            g["proof_fr"] += " ; et d'autres"
    return list(out.values())


def _fields(viewer: Viewer, at: Atlas, e: dict[str, Any]) -> list[dict[str, str]]:
    """The fields people wrote; one whose value is a thing of the map leads to it."""
    out = []
    for name, value in (e.get("fields") or {}).items():
        hit = next((k for k in at.of(str(value)) if viewer.kind(k) and bare(str(value)) in viewer.values(k)), None)
        out.append({"name": str(name), "value": str(value), "ref": f"{hit.key}/{hit.values[bare(str(value))]}" if hit is not None else "", "link": str(value) if re.match(r"https?://\S+$", str(value)) else ""})
    return out


def about(ref: str, username: str, asks: bool = True) -> dict[str, Any] | None:
    """One thing: "pools/POOL_03" (a kind and a value), "pools" (a kind), "metric:up", "index:jobs", "board:grafana:prod". `asks` False:
    what is in memory, at once, with "pending" when the sources must still be asked for its neighbours (0.16.1)."""
    viewer, at = Viewer(username), atlas()
    if ref.startswith(("metric:", "index:")):
        return _data(viewer, at, *ref.split(":", 1))
    if ref.startswith("board:"):
        return _board(viewer, at, ref[6:])
    key, _s, value = ref.partition("/")
    if value and (key not in at.kinds or bare(value) not in at.kinds[key].values):      # (0.16.0) sorted elsewhere since, or another of its names
        found = edits.where(at, ref) or at.also.get(bare(value), "")
        key, value = (found.partition("/")[0], found.partition("/")[2]) if "/" in found else (key, value)
    k = at.kinds.get(key)
    if k is None or not viewer.kind(k):
        return None
    st = states(viewer)
    if not value:
        return _kind(viewer, at, k, st)
    v, values = bare(value), viewer.values(k)
    written = values.get(v)
    if written is None:
        return None
    title = at.titles.get((k.key, v)) or written
    mine_ = at.links.get(f"{k.key}/{v}") or []
    no = {other for x, other, _f in mine_ if x.get("hide")} | {other for x, other, _f in at.links.get(k.key) or [] if x.get("hide")}      # (a thing, or a whole kind)
    groups = []
    seen = near(viewer, k, v, asks=asks)
    for n in seen or ():
        if not n.rows and not n.error:
            continue
        for kind, rows in _by_kind(viewer, at, n):
            if kind.key in no:
                continue
            rows = [(name, c) for name, c in rows if f"{kind.key}/{bare(name)}" not in no]
            if rows or n.error:
                groups.append(_seen_with(viewer, st, kind, n.verb if kind is n.kind else _does(k, kind), rows, n))
    groups += _by_hand(viewer, at, st, mine_, title)
    groups.sort(key=lambda g: (not g["left"], not g["items"], g["proof"]["level"] == evidence.WEAK, g["all"]))
    shown, count = _panel_rows(viewer, k.panels)
    mine = st.odd.get(v) or []
    record = at.hand.record(at, k.key, v)[1]
    only = v in at.typed                                      # (0.16.1: no source shows it: "nothing unusual" would be made up)
    out = {"ref": f"{k.key}/{written}", "type": "value", "title": title, "kind": k.named, "kind_ref": k.key, "groups": groups,
           **({"in_data": written} if title != written and not only else {}), **({"pending": True} if seen is None else {}),
           "about": str(record.get("about") or ""), "fields": _fields(viewer, at, record), "also": list(record.get("also") or []), "checks": len(edits.told_to(at.hand.metrics(at, k.key, v), viewer.sources)),
           "hand": {"metrics": record.get("metrics") or [], "seen": record.get("at") or "", "added": bool(record.get("added"))},
           "now": mine[:4], "state": st.of(v) or ("normal" if st.sure and not only else ""), "period": st.period, **({"unseen": True} if only else {}),
           "panels": shown, "panels_total": count, "documents": _documents(list(dict.fromkeys([written, title]))) if seen is not None else [],
           "held": _held(viewer, k, v),
           # (0.16.0) offered to who says what this one is: those written the same way, as sure or as doubtful as it is, that nobody spoke of
           "alike": [f"{k.key}/{values[x]}" for x in sorted(sorting.alike(v, [x for x in values if (x in k.doubt) is (v in k.doubt) and (k.key, x) not in at.placed]))[:500]]}
    known = evidence.of_value(k, v, viewer.sources, at.pages.get(v, 0))
    said = at.what.of(k.label, v) if at.what and all(h.source in viewer.sources for h in k.holders) else None
    known = edits.proof(at.placed[(k.key, v)]) if (k.key, v) in at.placed else said.proof if said is not None else known
    out["proof"] = known.to_json() if known else None
    if said is not None and said.on and "servers" not in no:  # srv-7_proxy_1: its name says its server
        home = next((o for o in at.of(said.on) if o.label.split(" (")[0] == "Servers"), None)
        if home is not None:
            groups.insert(0, {"kind": home.key, "label": home.named, "verb": "runs on", "left": False, "total": 1, "of": viewer.total(home), "all": False, "even": True, "more": False,
                              "items": [at.item(home, home.values[bare(said.on)], count=1, share=100.0, state=st.of(bare(said.on)))], "unit": "", "where": "its name", "error": "",
                              "proof": said.proof.to_json(), "proof_fr": said.proof.said(True)})
    from supagent.light import inventory

    host = inventory.known().find(written) if k.label.split(" (")[0] == "Servers" else None
    if host is not None:
        out["inventory"] = {"groups": host.groups[:20], "title": host.title, "path": host.path, "link": host.link}
    out["text"] = text(out)
    return out


def _held(viewer: Viewer, k: Kind, value: str = "") -> list[str]:
    """The labels and fields that hold it, in words."""
    out = []
    for h in k.holders:
        if h.how == "hand":
            if not value or value in h.values:
                out.append("names added by hand")
        elif h.source in viewer.sources and (not value or value in h.values or h.cut):
            out.append((f"label {h.name}" if h.how == "label" else f"field {h.name} of {h.parent}") + (" (to confirm)" if evidence.weak(h) else ""))
    return sorted(dict.fromkeys(out), key=lambda x: x.endswith("(to confirm)"))[:6]


def _kind(viewer: Viewer, at: Atlas, k: Kind, st: States) -> dict[str, Any]:
    values = viewer.values(k)
    items = [at.item(k, values[v], state=st.of(v), **({"doubt": True} if v in k.doubt else {})) for v in sorted(values, key=lambda v: (v not in st.odd, (k.key, v) not in at.placed and (k.key, v) not in at.titles, v in k.doubt, v))]
    doubt = sum(1 for v in values if v in k.doubt)
    links = []
    for (a, b), t in at.ties.items():
        if a == b == k.key:
            links.append({"kind": k.key, "label": k.named, "total": viewer.total(k), "verb": t.says[0] if t.says else "wait for", "places": t.places, "proof": t.proof.to_json(), "why": t.why.why if t.why else ""})
        elif k.key in (a, b):
            o = at.kinds[b if a == k.key else a]
            if viewer.kind(o):
                fwd, back = verbs(at, t)
                links.append({"kind": o.key, "label": o.named, "total": viewer.total(o), "verb": back if a != k.key else fwd, "places": t.places, "proof": t.proof.to_json(), "why": t.why.why if t.why else ""})
    shown, count = _panel_rows(viewer, k.panels)
    said = at.hand.kinds.get(k.key) or {}
    holders = {(h.how, h.name, h.parent): h for h in k.holders if h.how != "hand" and not h.apart and h.source in viewer.sources}
    out = {"ref": k.key, "type": "kind", "title": k.named, "kind": "", "column": k.column, "about": str(said.get("about") or ""),
           "hand": {"metrics": said.get("metrics") or [], "seen": said.get("at") or "", "pin": bool(said.get("pin")), "added": bool(said.get("added")), "title": k.title},
           "holders": [{"how": h.how, "name": h.name, "parent": h.parent, "names": len(h.values), "said": h.called is not None, "examples": list(h.values.values())[:3]} for h in list(holders.values())[:40]],
           "total": max(len(values) - doubt, viewer.total(k)), "doubt": doubt, "listed": len(values), "items": items[:200],
           "to_confirm": [i for i in items if i.get("doubt")][:200],     # (last in the list: past its end when the kind is large)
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
            kinds.append({"kind": k.key, "label": k.named, "total": viewer.total(k), "by": got[0].name})
    ix = finder.index()
    ids = [ix.idents[d] for d in ix.used.get(f"{what}:{name}".lower(), [])]
    shown, count = _panel_rows(viewer, ids)
    out = {"ref": f"{what}:{name}", "type": what, "title": name, "kind": what.capitalize(), "about": o.description or o.backend_help or "",
           "unit": o.unit or "", "kinds": kinds, "groups": _by_hand(viewer, at, States(), at.links.get(f"{what}:{name}") or [], name), "near": [] if shown else _near(viewer, what, name), "panels": shown, "panels_total": count, "documents": _documents([name]), "now": [], "state": ""}
    if what == "index":                                        # (0.22.0) what each field is, from its type and its values: a program that asks knows which one to name
        some, more = roles.fields_of(o)
        out.update(holds=[{"name": n, "value": said} for n, said in some], holds_more=more, dated=_dated(o))
    out["text"] = text(out)
    return out


def _dated(o: Any) -> str:
    """How many records this index has, and by which of its dates they are read."""
    st = o.stats or {}
    why = {"catalog": "said in the catalog", "dataset": "the time column of its dataset"}.get(str(st.get("time_field_from") or ""), str(st.get("time_field_from") or ""))
    return ". ".join(x for x in (f"{st['docs']:,} records" if isinstance(st.get("docs"), int) else "",
                                 f"Dated by {st['time_field']}" + (f" ({why})" if why else "") if st.get("time_field") else "No time field") if x) + "."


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
    kinds = [{"kind": k.key, "label": k.named, "total": viewer.total(k), "by": f"{len(k.panels & ids)} panels"} for k in at.kinds.values()
             if k.panels & ids and viewer.kind(k)]
    data = Counter(str(u) for c in panels for u in c.uses or [] if str(u).startswith(("metric:", "index:")))
    out = {"ref": f"board:{ref}", "type": "board", "title": rows[0].board_title or board, "kind": "Dashboard", "kinds": kinds,
           "groups": _by_hand(viewer, at, States(), at.links.get(f"board:{ref}") or [], rows[0].board_title or board),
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
        kinds.append({"kind": k.key, "label": k.named, "column": k.column, "total": max(len(values) - doubt, viewer.total(k)), "doubt": doubt, "unusual": len(mine),
                      "alert": any(x["state"] == "alert" for v in mine for x in odd[v]), "panels": len(k.panels),
                      "examples": [at.item(k, values[v])["name"] for v in dict.fromkeys([*[v for v in at.hand._by if v in values and (k.key, v) in at.placed][:3], *list(values)[:3 + doubt]]) if v not in k.doubt][:3]})
        unusual += [{**at.item(k, values[v]), "kind": k.named, **max(odd[v], key=lambda x: x["state"] == "alert")} for v in mine]
    ties = sorted((t for (a, b), t in at.ties.items() if a in keys and b in keys and a != b), key=lambda t: (t.proof.level == evidence.WEAK, -t.places))
    # every kind keeps its strongest link, then the strongest ones: never a web
    kept = [t for t in ties if t.says or t.proof.level == evidence.HAND]      # (0.16.0) what a person wrote is always drawn
    linked = {x for t in kept for x in (t.a, t.b)}
    for t in ties:
        if t in kept:
            continue
        if t.a not in linked or t.b not in linked:
            kept.append(t)
            linked |= {t.a, t.b}
    for t in ties:
        if t not in kept and t.proof.level != evidence.WEAK and len(kept) < round(1.3 * len(seen)):
            kept.append(t)
    links = [{"a": t.a, "b": t.b, "verb": verbs(at, t)[0], "places": t.places, "proof": t.proof.to_json(), "why": t.why.why if t.why else ""} for t in kept]
    unusual.sort(key=lambda x: (x["state"] != "alert", x["name"]))
    others = [{"kind": k.key, "label": k.named, "total": viewer.total(k)} for k in at.kinds.values() if k.key not in keys and viewer.kind(k)]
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
        if not only and any(lab.startswith(q) or q.startswith(lab.rstrip("s")) for lab in {norm(k.label), norm(k.named)}):
            out.append((9.0, {"ref": k.key, "name": k.named, "kind": f"{viewer.total(k)} in all"}))
        n = 0
        values = viewer.values(k)
        if q in values:
            out.append((10.0 + min(0.9, k.score / 50), _hit(at, k, values[q])))
        for v, w in values.items():
            s = 0.0 if v == q else 8.0 if v.startswith(q) else 6.0 if q in v else 5.0 if len(words) > 1 and all(x in v for x in words) else 0.0
            if s:
                out.append((s + min(0.9, k.score / 50) - min(0.5, len(v) / 200), _hit(at, k, w)))
                n += 1
                if n >= 400:
                    break
    out += _found_by_hand(viewer, at, q, only)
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


def _hit(at: Atlas, k: Kind, written: str, why: str = "") -> dict[str, Any]:
    x = at.item(k, written)
    return {**x, "kind": ", ".join(y for y in (k.named, why, f"{x['in_data']} in the data" if "in_data" in x else "") if y)}


def _found_by_hand(viewer: Viewer, at: Atlas, q: str, only: str) -> list[tuple[float, dict[str, Any]]]:
    """The other names of the things, and what is written in their fields (0.16.0): "WEB-FRONT", "Paris"."""
    out: list[tuple[float, dict[str, Any]]] = []

    def add(score: float, ref: str, why: str) -> None:
        key, _s, v = edits.where(at, ref).partition("/")
        k = at.kinds.get(key)
        name = viewer.values(k).get(v) if v and k is not None and viewer.kind(k) and only in ("", key) else None
        if name:
            out.append((score, _hit(at, k, name, why)))
    called = {bare(t) for t in at.titles.values()}
    for other, ref in at.also.items():
        if q in other:
            add(9.5 if q == other else 7.8, ref, "" if other in called else f"also called {other}")
    if len(q) > 2:
        for ref, e in at.hand.names.items():
            hit = next((f"{n}: {x}" for n, x in (e.get("fields") or {}).items() if q in norm(str(x))), None)
            if hit and len(out) < 50:
                add(7.0, ref, hit[:60])
    return out


def between(a: str, b: str, username: str) -> dict[str, Any]:
    """How two things are linked: seen together, or through one kind both are seen with."""
    one, two = about(a, username), about(b, username)
    if not one or not two or one["type"] != "value" or two["type"] != "value":
        return {"found": False, "text": "One of the two is not a value the map knows."}
    for g in one["groups"]:                                   # (0.16.0) what a person wrote says more than any count
        if g.get("by_hand") and any(i["ref"] == two["ref"] for i in g["items"]):
            return {"found": True, "direct": True, "text": f"{one['title']} {g['verb']} {two['title']}. {g['proof']['word'].capitalize()}: {g['proof']['why']}."}
    for g in one["groups"]:
        if g["kind"] == two["kind_ref"]:
            rows = next((n.rows for n in near(Viewer(username), atlas().kinds[one["kind_ref"]], bare(one.get("in_data") or one["title"])) if n.kind.key == g["kind"]), [])
            hit = next((c for x, c in rows if bare(x) == bare(two.get("in_data") or two["title"])), None)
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
    said = f"; {x['why']}" if x.get("why") else ""             # (the reason a person gave)
    return (f" [{p['word']}: {p['why']}{said}]" if p["level"] in (evidence.WEAK, evidence.HAND) else f" [{p['word']}{said}]") if p else ""


def _called_(i: dict[str, Any]) -> str:
    return f"{i['name']} ({i['in_data']} in the data)" if i.get("in_data") else str(i["name"])


def text(d: dict[str, Any], most: int = 5) -> str:
    """A thing in about 200 tokens: figures and names of the data, nothing to interpret."""
    out = [f"{d['title']}" + (f" ({d['kind']})" if d.get("kind") else f": {d.get('total', 0)} in all") +
           (f": {d['about']}" if d.get("about") else "") + (f" [{d['unit']}]" if d.get("unit") else "")]
    if d.get("in_data"):
        out.append(f"Its name in the data, for every query: {d['in_data']}")
    if d.get("proof"):
        out.append(f"{d['proof']['word'].capitalize()}: {d['proof']['why']}")
    if d.get("also"):
        out.append(f"Also called: {', '.join(d['also'])}")
    if d.get("fields"):
        out.append("; ".join(f"{x['name']}: {x['value']}" for x in d["fields"][:12]))
    if d.get("inventory"):
        i = d["inventory"]
        out.append(f"In the inventory {i['title']}: {i['path']}" + (f", groups {', '.join(i['groups'][:8])}" if i["groups"] else ""))
    if d.get("now"):
        out.append(f"UNUSUAL ({d['period']}): " + "; ".join(f"{x['title']}: {x['text']}" for x in d["now"][:3]))
    elif d.get("unseen"):
        out.append("Written by hand: no source shows it, nothing is measured for it.")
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
                       (f"; unusual: {', '.join(bad[:4])}" if bad else "") + (f" ({g['where']})" if g["where"] else "") + _sure(g))
        else:
            out.append(f"{g['verb'].capitalize()} {g['label'].lower()}: " + ", ".join(
                _called_(i) + (f" {i['share']:g}%" if g["unit"] and not g["even"] else "") + (" (unusual)" if i["state"] else "") for i in g["items"][:most]) +
                (f" and {g['total'] - most} more{', evenly' if g['even'] else ''}" if g["total"] > most else "") + (f" ({g['where']})" if g["where"] else "") + _sure(g))
    if d.get("links"):
        out.append("Linked kinds: " + "; ".join(f"{x['verb']} {x['label'].lower()} ({x['total']}){_sure(x)}" for x in d["links"][:6]))
    if d.get("items") and d["type"] == "kind":
        first = [i for i in d["items"] if not i.get("doubt")][:12] or d["items"][:12]
        out.append("Values: " + ", ".join(_called_(i) + (" (unusual)" if i["state"] else "") for i in first) +
                   (f" and {d['total'] - 12} more" if d["total"] > 12 else "") + (f"; {d['doubt']} more to confirm" if d.get("doubt") else ""))
    if d.get("dated"):
        out.append(d["dated"])
    if d.get("holds"):
        out.append("Fields: " + "; ".join(f"{x['name']} = {x['value']}" for x in d["holds"]) + (f"; and {d['holds_more']} others" if d.get("holds_more") else ""))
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
        out.append(f"(The state is not complete: {d['read']} of {d['panels']} production figures read in the last ten minutes.)")
    elif d.get("lost"):
        out.append(f"(The state is not complete: {d['lost']} of {d['panels']} production figures could not be read.)")
    return "\n".join(out)
