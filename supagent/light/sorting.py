"""What a name is: a server, an application, a component, a container... or nothing worth a place on the map (0.14.3).

The label or the field that holds a name does not say it: `instance` holds servers, and also the UUID of an exporter, the name of
an application, a container. No list of names and no company's rule is written here. Each name is judged on proofs that do not
depend on each other, and keeps its verdict with its reason:

* **git**: the servers the inventories declare, the services of the compose files and of Kubernetes, the roles;
* **the documents**: the word beside the name ("the server X", "X is an application"), the heading of its column in a table;
* **where it is seen**: the kind that the names of its labels and fields say, one voice for each source and name;
* **its form**: letters and figures ("ab3web002" is a9a9). The names proved by git, by the documents or by several sources say
  what the others written the same way are: six hundred servers are judged as one form;
* **its parts**: "srv-7_proxy_1" beside srv-7 is something on srv-7; "cutter (srv-7.example.com)" is srv-7;
* **what people corrected** (0.16.1): two names moved to the same kind, and none said otherwise, take the few others written like
  them along (likely, with the names and who said it); many, or those like a name that was added, are a question on the map.
  Never against git, a document or another person's word; a correction taken back teaches nothing any more.

Two proofs that agree: sure. One: likely. Proofs that disagree, or the name of the label alone against the form of all the
others: to confirm, never counted and never told as a fact. No LLM; done again when the names or the documents change."""

from __future__ import annotations

import logging
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from superset import db

from supagent.light.evidence import GENERIC, LIKELY, SURE, WEAK, Proof

log = logging.getLogger(__name__)

# the words of a text for a kind (English, French, German), singular; the kinds are those of entities.FAMILIES
WORDS = {
    "Servers": "server host hostname machine node vm serveur hôte hote noeud nœud rechner knoten",
    "Applications": "application app appli anwendung", "Services": "service microservice dienst",
    "Components": "component module subsystem composant brique komponente modul", "Jobs": "job batch traitement",
    "Queues": "queue file-d'attente warteschlange", "Topics": "topic", "Pools": "pool", "Clusters": "cluster grappe",
    "Databases": "database db schema base-de-données datenbank", "Containers": "container conteneur",
    "Pods": "pod", "Namespaces": "namespace", "Pipelines": "pipeline workflow dag", "Teams": "team squad équipe equipe",
    "Customers": "customer client tenant kunde"}
KIND_OF = {w.replace("-", " "): k for k, words in WORDS.items() for w in words.split()}
_W = "|".join(sorted((re.escape(w) for w in KIND_OF), key=len, reverse=True))
_N = r"[A-Za-z0-9][\w.-]{1,78}[A-Za-z0-9]"
Q = r"[\"'`*“”«»]{0,3}"
BEFORE = re.compile(rf"\b({_W})s?\s*(?:named|called|nommée?s?|appelée?s?|[:=])?\s+{Q}({_N}){Q}(?![\w-])", re.I)      # the server X, application: X
AFTER = re.compile(rf"(?<![\w.-]){Q}({_N}){Q}\s+({_W})\b(?!\s*[:=-])", re.I)                                       # the X application
IS_A = re.compile(rf"(?<![\w.-]){Q}({_N}){Q}\s*(?:is|was|est|ist|:|\(|,|—|–)\s*(?:an?|the|our|une?|l[ea]|notre|eine?|der|die|das)?\s*"
                  rf"(?:[\w-]+\s+){{0,3}}?({_W})\b", re.I)
SSH = re.compile(r"\b(?:ssh|scp|ping|telnet|sftp)\s+(?:-\w+\s+(?:\w+\s+)?)?(?:[\w.-]+@)?([A-Za-z][\w.-]*\d[\w.-]*)")
PRECISE = re.compile(r"\d|[a-z0-9][_./:-][a-z0-9]|^[A-Z][A-Z0-9_]{2,}$", re.I)


@dataclass(frozen=True)
class Verdict:
    kind: str                              # a kind of entities.FAMILIES
    proof: Proof
    on: str = ""                           # the server it is on, when its name says it
    sorts: frozenset[str] = frozenset()    # the sorts of proof that agree: git, text, place, form, name


@dataclass
class Told:
    """What git and the documents say of the names, read once for a state of the documents."""
    signature: str = ""
    git: dict[str, tuple[str, str]] = field(default_factory=dict)                     # name -> (kind, the file or the repository)
    texts: dict[str, Counter[str]] = field(default_factory=dict)                      # name -> {kind: documents that say it}


_STATE: dict[str, Told] = {}


def form(name: str) -> str:
    """ab3web002: a9a9; ab3web002.lan.example: a9a9 (its domain left out); PRICE_REQUEST: a_a."""
    from supagent.light.entities import DOMAIN

    m = DOMAIN.match(name)
    return re.sub(r"[0-9]+", "9", re.sub(r"[a-z]+", "a", (m.group(1) if m else name).lower()))


def shape(name: str) -> tuple[str, str, int]:
    """The form with what the names of one fleet share: their first two letters and their length, to the nearest three signs."""
    head = name.split(".")[0]
    return form(name), re.match(r"[a-z]{0,2}", head.lower()).group(0), len(head) // 3      # (n3 and n4: the same letters)


def alike(name: str, names: Any) -> list[str]:
    """The other names written the same way (0.16.0): offered to the person who says what this one is."""
    mine = shape(name)
    return [x for x in names if x != name and shape(x) == mine]


# --------------------------------------------------------------------------------------------- #
# what git and the documents say
# --------------------------------------------------------------------------------------------- #
def told() -> Told:
    from supagent.light import inventory, texts

    known, said = inventory.known(), texts.current()
    kept = _STATE.get("told")
    if kept is not None and kept.signature == known.signature:
        kept.texts = said.said                                # (read since: the repositories are not read again for it)
        return kept
    out = Told(known.signature, texts=said.said)
    for name, h in known.hosts.items():
        out.git[name] = ("Servers", f"{h.title}: {h.path}")
    try:
        _of_code(out)
    except Exception:  # pylint: disable=broad-except         (the names are judged on the other proofs)
        db.session.rollback()
        log.warning("supagent: the names were sorted without a part of the repositories", exc_info=True)
    _STATE["told"] = out
    return out


def _of_code(out: Told) -> None:
    """The services of the compose files and of Kubernetes, the roles of Ansible: components, never servers."""
    from supagent.knowledge.docs import reader_of
    from supagent.knowledge.understand import units_of
    from supagent.models import Doc

    for d in db.session.query(Doc).filter(Doc.enabled.is_(True), Doc.content.isnot(None)).order_by(Doc.id):
        if d.kind == "url" and reader_of(d) != "bitbucket":
            continue
        for u in units_of(d):
            path = str(u.get("path") or "")
            m = re.search(r"(?:^|/)roles/([\w.-]+)/(?:tasks|defaults|meta|templates)/", path)
            if m:
                out.git.setdefault(m.group(1).lower(), ("Components", f"{d.title}: roles/{m.group(1)}"))
            if re.search(r"(?:^|/)(?:docker-)?compose[\w.-]*\.ya?ml$", path, re.I):
                block = re.search(r"(?ms)^services:\s*\n(.*?)(?=^\S|\Z)", str(u.get("text") or ""))
                for name in re.findall(r"(?m)^(?:  |\t)([A-Za-z0-9][\w.-]+):\s*$", block.group(1)) if block else ():
                    out.git.setdefault(name.lower(), ("Services", f"{d.title}: {path}"))
            elif path.endswith((".yml", ".yaml")):
                for part in re.split(r"(?m)^---.*$", str(u.get("text") or "")):
                    kind = re.search(r"(?m)^kind:\s*[\"']?(Deployment|StatefulSet|DaemonSet|CronJob|Job|Service)\b", part)
                    head = re.search(r"(?m)^metadata:[ \t]*\n((?:[ \t]+.*\n?)+)", part) if kind else None
                    name = re.search(r"(?m)^(?:  |    |\t)name:\s*[\"']?([\w.-]+)", head.group(1)) if head else None
                    if name:
                        out.git.setdefault(name.group(1).lower(), ("Jobs" if "Job" in kind.group(1) else "Services", f"{d.title}: {path}"))


def spoken(text: str) -> set[tuple[str, str]]:
    """The (name, kind) pairs a text says, for the names that are precise (srv-3, PRICE_REQUEST): a word of the language is none."""
    out: set[tuple[str, str]] = set()

    def add(name: str, word: str) -> None:
        name = name.strip(".-_")
        if PRECISE.search(name) and (re.search(r"\d|[_.-]", name) or name.isupper()) and name.lower() not in KIND_OF and re.search(r"[A-Za-z]{2}", name):
            out.add((name.lower(), KIND_OF[word.lower()]))
    for m in BEFORE.finditer(text):
        add(m.group(2), m.group(1))
    for rx in (AFTER, IS_A):
        for m in rx.finditer(text):
            add(m.group(1), m.group(2))
    for m in SSH.finditer(text):
        add(m.group(1), "server")
    # a table: the kind its heading names, for the cells under it
    heads: dict[int, str] = {}
    for line in text.split("\n"):
        cells = [c.strip(" `*") for c in line.strip().strip("|").split("|")] if "|" in line else []
        if len(cells) < 2:
            heads = {}
        elif not heads and any(re.sub(r"s$", "", c.lower()) in KIND_OF for c in cells):
            heads = {i: re.sub(r"s$", "", c.lower()) for i, c in enumerate(cells) if re.sub(r"s$", "", c.lower()) in KIND_OF}
        else:
            for i, word in heads.items():
                for name in re.split(r"[,;\s]+", cells[i]) if i < len(cells) else ():
                    if re.fullmatch(_N, name):
                        add(name, word)
    return out


# --------------------------------------------------------------------------------------------- #
# the verdicts
# --------------------------------------------------------------------------------------------- #
INSIDE = re.compile(r"^([a-z][a-z0-9-]*\d[a-z0-9-]*)_[a-z][\w-]*$", re.I)              # srv-7_proxy_1: a container of srv-7
ENOUGH = 5                                 # proved servers whose forms say how a server is written here
Vote = tuple[str, float, str, str, str]    # (kind, weight, sort of proof, why, pourquoi)


def machine(kind: str) -> bool:
    """The one question with a single answer: a name is a machine's, or it is not. An application, its service and its database
    may have one name: they are never sorted against each other."""
    return kind.split(" (")[0] == "Servers"


def _said(kind: str, french: bool = False) -> str:
    from supagent.light.linked import FRENCH

    return (FRENCH.get(kind, kind) if french else kind).lower()


def _of_git(know: Told, name: str) -> tuple[str, str] | None:
    from supagent.light.entities import DOMAIN

    m = DOMAIN.match(name)
    return know.git.get(name) or (know.git.get(m.group(1)) if m else None)


def _votes(know: Told, v: str, places: set[tuple[str, int, str]]) -> list[Vote]:
    """What git, the documents and the labels say of a name."""
    out: list[Vote] = []
    git = _of_git(know, v)
    if git:
        out.append((git[0], 3.0, "git", f"declared in git ({git[1]})", f"déclaré dans git ({git[1]})"))
    for kind, n in (know.texts.get(v) or Counter()).most_common(2):
        out.append((kind, 2.0 if n == 1 else 2.5, "text", f"{n} document{'s name' if n > 1 else ' names'} it among the {_said(kind)}",
                    f"{n} document{'s le citent' if n > 1 else ' le cite'} parmi les {_said(kind, True)}"))
    by: dict[str, set[tuple[int, str]]] = defaultdict(set)
    for kind, source, name in places:
        by[kind].add((source, name))
    for kind, some in by.items():
        names = ", ".join(sorted({n for _s, n in some})[:3])
        out.append((kind, 1.0 if len(some) == 1 else 1.6, "place", f"held by {names}", f"tenu par {names}"))
    return out


@dataclass(frozen=True)
class Word:
    """What a person said of a name: its kind ("": not on the map), where it was, who said it."""
    kind: str
    own: str
    by: str
    added: bool = False


def words(hand: Any, holders: list[Any]) -> dict[str, Word]:
    """name -> what people said it is, whatever place the data have it in now; a name said to be two things teaches nothing."""
    from supagent.light.entities import FAMILIES, plain_name, title_of

    if not hand or not hand.names:
        return {}
    called = {plain_name(title_of(h.name)): title_of(h.name) for h in holders}
    called.update({k: str(e.get("title") or k) for k, e in hand.kinds.items() if e.get("added")})
    called.update({plain_name(label): label for _c, label, _n in FAMILIES})
    out: dict[str, Word] = {}
    two: set[str] = set()
    for key, e in hand.names.items():
        own, _s, v = key.partition("/")
        to = "" if e.get("hide") else str(e.get("kind") or (own if e.get("added") else "-"))
        if to == "-" or (to and to not in called):
            continue
        w = Word(called[to] if to else "", own, str(e.get("by") or ""), bool(e.get("added")))
        if v in out and out[v].kind != w.kind:
            two.add(v)
        out[v] = w
    return {v: w for v, w in out.items() if v not in two}


def _by(names: list[str], hand: dict[str, Word]) -> str:
    """, said by alice"""
    who = sorted({hand[n].by for n in names if hand[n].by})
    return f", said by {', '.join(who[:3])}" if who else ", said by hand"


def _list(names: list[str]) -> str:
    return ", ".join(names[:2]) + (f" and {len(names) - 2} more" if len(names) > 2 else "")


def verdicts(held: dict[str, set[tuple[str, int, str]]], hand: dict[str, Word] | None = None) -> dict[str, Verdict]:
    """`held`: name -> {(the kind its label or field is called by, the source, the label or the field)}. `hand`: the names a person
    said to be of a kind. They count against what the form of the others says, never for it: names follow a correction in `taught`
    alone, a few at a time or asked (0.16.1)."""
    hand = {v: w for v, w in (hand or {}).items() if w.kind}
    against: dict[tuple[str, str, int], Counter[bool]] = defaultdict(Counter)      # a form -> how many people said servers, or not
    for v, w in hand.items():
        against[shape(v)][machine(w.kind)] += 1
    know = told()
    votes = {v: _votes(know, v, places) for v, places in held.items()}
    # the forms, said by the names that are proved without them
    forms: dict[tuple[str, str, int], Counter[bool]] = defaultdict(Counter)
    servers: Counter[str] = Counter()
    proved: dict[str, bool] = {}
    for v, mine in votes.items():
        sides = {machine(k) for k, _w, sort, *_x in mine if sort in ("git", "text")} or {machine(k) for k, w, *_x in mine if w >= 1.6}
        if v not in hand and len(sides) == 1:
            proved[v] = next(iter(sides))
    for v in (v for v, (kind, _w) in know.git.items() if v not in votes and machine(kind)):      # the servers of git that no source shows
        proved[v] = True
    for v, side in proved.items():
        forms[shape(v)][side] += 1
        if side:
            servers[form(v)] += 1
    for v, w in hand.items():                                           # (a server's name said by hand: one way more to write them)
        servers[form(v)] += machine(w.kind)
    many = sum(servers.values())
    heads = {v.split(".")[0] for v, side in proved.items() if side} | {v.split(".")[0] for v, w in hand.items() if machine(w.kind)} | {v.split(".")[0] for v, places in held.items() if any(machine(k) for k, *_x in places)}
    out: dict[str, Verdict] = {}
    for v, mine in votes.items():
        if v in hand:                                                   # (where it goes is written by edits.on_kinds)
            continue
        sorts = {x[2] for x in mine}
        called = {k for k, _w, sort, *_x in mine if sort == "place"}
        m = INSIDE.match(v)
        if m and m.group(1) in heads and any(machine(k) for k in called) and not sorts & {"git", "text"}:
            out[v] = Verdict("Containers", Proof(LIKELY, f"its name says it is on {m.group(1)}", f"son nom dit qu'il est sur {m.group(1)}"), m.group(1), frozenset({"name"}))
            continue
        alike = forms.get(shape(v)) or Counter()
        for side, n in alike.most_common(1) if alike[True] or any(machine(k) for k in called) else ():
            others = n - (proved.get(v) is side)
            if others >= 2 and n >= 0.8 * (sum(alike.values()) + against[shape(v)][not side]) and (side or not called or not all(machine(k) for k in called) or n >= ENOUGH):
                kind = "Servers" if side else next((k for k in sorted(called) if not machine(k)), "Components")
                mine.append((kind, 1.5, "form", f"written like {others:,} known {_said(kind) if side else 'names that are no servers'}",
                             f"écrit comme {others:,} {_said(kind, True) if side else 'noms qui ne sont pas des serveurs'} connus"))
        weight = {side: sum(w for k, w, *_x in mine if machine(k) is side) for side in (True, False)}
        odd = many >= ENOUGH and servers[form(v)] < 0.05 * many and weight[True] and not any(machine(k) and sort != "place" for k, _w, sort, *_x in mine)
        if odd:                                                         # a server's label, and a name written like none of them
            weight[True] -= 0.6
        best = weight[True] >= weight[False]
        good, bad = [x for x in mine if machine(x[0]) is best], [x for x in mine if machine(x[0]) is not best]
        if not good:                                                    # (only its label says it is a server, against the form of all the others)
            good, bad, best = bad, [], not best
        kind = next((x[0] for x in good if x[2] == "place"), next((x[0] for x in good if x[2] in ("git", "text")), good[-1][0]))
        why, fr, sorts = "; ".join(x[3] for x in good), " ; ".join(x[4] for x in good), {x[2] for x in good}
        if bad and weight[best] < 1.5 * max(weight[not best], 0.01):
            proof = Proof(WEAK, f"{why}, but {bad[0][3]}", f"{fr}, mais {bad[0][4]}")
        elif odd and best:
            proof = Proof(WEAK, f"{why} only, and not written like the {many:,} known servers", f"{fr} seulement, et pas écrit comme les {many:,} serveurs connus")
        else:
            proof = Proof(SURE if len(sorts) > 1 else LIKELY, why, fr)
        out[v] = Verdict(kind, proof, "", frozenset(sorts))
    return out


@dataclass
class Sorted:
    verdicts: dict[str, Verdict] = field(default_factory=dict)
    moved: dict[str, list[tuple[str, str, Any]]] = field(default_factory=dict)      # kind -> [(name, as written, the holder it was in)]
    doubt: set[str] = field(default_factory=set)
    seconds: float = 0.0
    follow: list[dict[str, Any]] = field(default_factory=list)      # (0.16.1) what people's corrections moved: {"from", "to", "label", "names", "why"}
    asks: list[dict[str, Any]] = field(default_factory=list)        # what they would move, asked: the same with "mark" and "said"

    def of(self, label: str, name: str) -> Verdict | None:
        """The verdict to show for a name of this kind: only what says more than "its label holds it"."""
        v = self.verdicts.get(name)
        more = {"git", "text", "name", "taught"} | ({"form"} if machine(label) else set())
        return v if v is not None and machine(v.kind) is machine(label) and (v.sorts & more or v.proof.level == WEAK) else None

    def counts(self) -> dict[str, Any]:
        """For the learning's page: how many names of each level, what was moved, and a few examples."""
        by = Counter(v.proof.level for v in self.verdicts.values())
        out: dict[str, Any] = {"names": len(self.verdicts), "sure": by[SURE], "likely": by[LIKELY], "to_confirm": by[WEAK],
                               "servers": sum(1 for v in self.verdicts.values() if machine(v.kind) and v.proof.level != WEAK)}
        taught_ = {n for x in self.follow for n in x["names"]}
        out.update({f"not_servers_{_said(k)}": n for k, x in self.moved.items() if not machine(k) and (n := sum(1 for name, _w, _h in x if name not in taught_))})
        if self.follow:                                                 # (0.16.1) said on the learning's page: what it made of the corrections
            out["learned_from_your_corrections"] = "; ".join(f"{len(x['names'])} more {_said(x['label'])}, {x['why']}" for x in self.follow[:5])[:600]
        if self.asks:
            out["questions_on_the_map"] = len(self.asks)
        if some := [f"{name}: {_said(v.kind)}, {v.proof.why}" for name, v in self.verdicts.items() if v.proof.level == WEAK][:3]:
            out["to_confirm_examples"] = "; ".join(some)[:400]
        return out


def sort(holders: list[Any], hand: Any = None) -> Sorted:
    """Takes from each label and field the names that are not of its kind; the verdict of each name is kept with its reason.
    `hand`: what people said of the names (edits.Edits); no proof moves those."""
    from supagent.light.entities import family_of, plain_name

    t0, out = time.time(), Sorted()
    held: dict[str, set[tuple[str, int, str]]] = defaultdict(set)
    kinds: dict[int, str] = {}
    said = words(hand, holders)
    here: dict[str, set[str]] = defaultdict(set)                        # a name people spoke of -> the kinds that hold it now
    for h in holders if hand else ():
        for v in hand._by:
            if v in h.values:
                here[v].add(own_of(h))
    fixed: set[str] = set()                                             # no proof moves what a person placed
    for i, h in enumerate(holders):
        family = h.called or family_of(h.name)
        if family is not None:
            kinds[i] = family[1]
            key = plain_name(family[1])
            ruled = hand is not None and key in hand._rules
            for v in h.values:
                e = hand.placed(key, v, here.get(v, ())) if ruled or v in here else None
                if e is not None:
                    fixed.add(v)
                    if e.get("hide"):
                        continue
                    if v not in said:                                   # (by a pattern: no one spoke of this one)
                        continue
                if v not in GENERIC:
                    held[v].add((family[1], h.source, h.name))
    if not any(machine(k) for k in kinds.values()):
        taught(holders, said, fixed, hand, out)
        return out
    out.verdicts = verdicts(held, said)
    for i, kind in kinds.items():
        h = holders[i]
        if h.called:                                                    # (a person said what it holds)
            continue
        gone = [v for v in h.values if (x := out.verdicts.get(v)) is not None and v not in fixed and x.proof.level != WEAK and machine(x.kind) is not machine(kind)]
        for v in gone:
            out.moved.setdefault(out.verdicts[v].kind, []).append((v, h.values.pop(v), h))
        h.total = max(len(h.values), h.total - len(gone))
    taught(holders, said, fixed, hand, out)
    out.doubt = {v for v, x in out.verdicts.items() if x.proof.level == WEAK}
    out.seconds = round(time.time() - t0, 2)
    log.info("supagent: the names of the map: %s, %.1f s", out.counts(), out.seconds)
    return out


def own_of(h: Any) -> str:
    """The key of the kind that a label or a field makes, before anything is sorted."""
    from supagent.light.entities import family_of, plain_name, title_of

    family = h.called or family_of(h.name)
    return plain_name(family[1] if family else title_of(h.name))


# --------------------------------------------------------------------------------------------- #
# what a correction teaches (0.16.1)
# --------------------------------------------------------------------------------------------- #
FOLLOW = {"form": 3, "first": 5, "last": 5}   # names moved for each example at most: past it, it is asked
ASKS, FEW = 30, 10                         # questions kept; names that one example alone may ask for, and that follow without a question, however many were moved at once


def marks(name: str) -> list[tuple[str, str]]:
    """What a name shares with those of its sort, the most precise first: its form with its first letters when it has figures
    (ab3web002), its first word (svc_billing), its last one (node_exporter). One word without a figure says nothing of another."""
    out: list[tuple[str, str]] = []
    form_, head, size = shape(name)
    if "9" in form_:
        out.append(("form", f"{form_} {head} {size}"))
    parts = [p for p in re.split(r"[_.:/-]+", re.sub(r"[0-9]+", "9", name.lower())) if p.strip("9")]
    if len(parts) > 1:
        out += [(how, p) for how, p in (("last", parts[-1]), ("first", parts[0])) if len(p) > 2]
    return out


def _mark(m: tuple[str, str]) -> str:
    return {"form": "written the same way", "first": f"whose first word is \u201c{m[1]}\u201d", "last": f"whose last word is \u201c{m[1]}\u201d"}[m[0]]


def taught(holders: list[Any], said: dict[str, Word], fixed: set[str], hand: Any, out: Sorted) -> None:
    """The names that go with those people corrected: two or more examples that agree, none against, and they follow; else a question.
    Servers are judged with all the proofs (verdicts); here every kind, the ones made by hand too."""
    from supagent.light.entities import plain_name

    if not said:
        return
    by: dict[tuple[str, tuple[str, str]], dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))      # (from, a mark) -> {the kind said: the names}
    for v, w in sorted(said.items()):
        for m in marks(v):
            by[("*" if w.added else w.own, m)][w.kind].append(v)      # ("*": added by hand; the data may have its like in any other kind)
    rules = {}
    for (own, m), kinds in by.items():
        if len(kinds) == 1:                                             # (they do not all say the same: it is no rule)
            (label, names), = kinds.items()
            if not label or plain_name(label) != own:
                rules[(own, m)] = (label, names)
    if not rules:
        return
    know = told()
    no = {k: set(e.get("no") or []) for k, e in hand.kinds.items() if e.get("no")}
    found: dict[tuple[str, tuple[str, tuple[str, str]]], list[tuple[str, str, Any]]] = defaultdict(list)      # (where they are, the rule) -> the names
    wide: dict[tuple[str, tuple[str, tuple[str, str]]], set[str]] = defaultdict(set)      # the same -> every name that bears the mark
    for h in holders:
        own = own_of(h)
        if h.called or not any(k in (own, "*") for k, _m in rules):
            continue
        for v, written in h.values.items():
            if v in said or v in fixed or v in GENERIC:
                continue
            hits = [(k, m) for m in marks(v) for k in (own, "*") if (k, m) in rules and plain_name(rules[(k, m)][0] or "-") != own]
            for hit in hits:
                wide[(own, hit)].add(v)
            if not hits:
                continue
            hit = hits[0]
            label = rules[hit][0]
            proofs = {k for k, _w, sort_, *_x in _votes(know, v, set()) if sort_ in ("git", "text")}
            if proofs and label not in proofs:                          # git or a document says something else
                continue
            found[(own, hit)].append((v, written, h))
    done: set[tuple[str, tuple[str, ...]]] = set()
    for (own, hit), some in sorted(found.items(), key=lambda x: (-len(rules[x[0][1]][1]), list(FOLLOW).index(x[0][1][1][0]), x[0])):
        m = hit[1]
        label, names = rules[hit]
        if (own, tuple(names)) in done:                                # (the same examples said more precisely: "srv" is the first word of every server)
            continue
        done.add((own, tuple(names)))
        follow = list(dict.fromkeys(v for v, _w, _h in some))
        why = f"written like {_list(names)}{_by(names, said)}"
        if label and hit[0] != "*" and len(names) > 1 and len(wide[(own, hit)]) <= min(FEW, FOLLOW[m[0]] * len(names)):
            proof = Proof(LIKELY, f"{why} to be {_said(label)}", f"écrit comme {_list(names)}, dit à la main : {_said(label, True)}")
            for v, written, h in some:
                if h.values.pop(v, None) is not None:
                    h.total = max(len(h.values), h.total - 1)
                    out.moved.setdefault(label, []).append((v, written, h))
                out.verdicts[v] = Verdict(label, proof, "", frozenset({"taught"}))
            out.follow.append({"from": own, "to": plain_name(label), "label": label, "names": follow, "why": why})
        elif (len(names) > 1 or (m[0] != "form" and len(follow) <= FEW)) and len(out.asks) < ASKS and "|".join(m) not in no.get(own, ()):      # (one name of a form: its own page offers the others)
            few = ", ".join(w for _v, w, _h in some[:3]) + ("\u2026" if len(follow) > 3 else "")
            out.asks.append({"from": own, "of": len(names), "to": plain_name(label) if label else "", "label": label, "names": follow[:2000], "mark": "|".join(m), "why": why,
                             "said": f"{len(follow)} other{'s' if len(follow) > 1 else ''} {_mark(m)} ({few}): " + (f"{_said(label)} too" if label else "not on the map either")})


def _known(what: Sorted, v: str) -> bool:
    x = what.verdicts.get(v)
    return x is not None and machine(x.kind) and x.proof.level != WEAK and bool(x.sorts & {"git", "text", "form"})


def join(kinds: list[Any], what: Sorted) -> None:
    """The servers of the metrics and those of the logs may share no name (two platforms): one kind all the same when most
    names of both are known servers."""
    some = [k for k in kinds if machine(k.label) and k.values and sum(1 for v in k.values if _known(what, v)) >= max(2, 0.6 * len(k.values))]
    for k in some[1:]:
        some[0].holders += k.holders
        for v, w in k.values.items():
            some[0].values.setdefault(v, w)
        kinds.remove(k)


def settle(k: Any, what: Sorted) -> None:
    """A field here for its name alone (evidence) whose names are known servers by git, the documents or their form is confirmed;
    a name against which a proof speaks is to confirm, whatever its label."""
    from supagent.light.evidence import weak

    if not machine(k.label):
        return

    for h in k.holders:
        if h.values and weak(h):
            n = sum(1 for v in h.values if _known(what, v))
            if n >= 2 and n >= 0.6 * len(h.values):
                h.proof = Proof(LIKELY, f"{n:,} of its {len(h.values):,} names are known servers (git, the documents, or the way they are written)",
                                f"{n:,} de ses {len(h.values):,} noms sont des serveurs connus (git, les documents, ou leur écriture)")
    good = {v for h in k.holders if not weak(h) for v in h.values}
    k.doubt = {v for v in k.doubt if v not in good and not _known(what, v)} | {v for v in k.values if v in what.doubt}


def place(kinds: list[Any], what: Sorted) -> None:
    """What was taken from a label goes to the kind it is of (made when there is none yet)."""
    from supagent.light import entities as E

    for label, some in what.moved.items():
        home = next((k for k in kinds if k.label == label), None)
        if home is None:
            column = next((c for c, name, _x in E.FAMILIES if name == label), 2)
            home = E.Kind(key=E.plain_name(label), label=label, column=column, known=any(name == label for _c, name, _x in E.FAMILIES))
            if any(k.key == home.key for k in kinds):
                continue
            kinds.append(home)
        by: dict[int, Any] = {}
        for v, written, h in some:
            home.values.setdefault(v, written)
            mine = by.get(id(h))
            if mine is None:
                mine = by[id(h)] = E.Holder(h.how, h.source, h.name, h.parent, {}, 0, "", Proof(LIKELY, "sorted by what is known of each name", "triés selon ce que l'on sait de chaque nom"), True)
                home.holders.append(mine)
            mine.values[v] = written
            mine.total = len(mine.values)
