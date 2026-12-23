"""What people say of the map, by hand (0.16.0): this name is a component and no server, these two go together and why, a kind or a
name the data do not show, the fields of a thing (its owner, its site), its other names, the metrics to look at when it is opened.

The map is still made from the data, each time; what is said by hand is laid over it and always wins. All of it is one entry of the
catalog ("map", YAML): every change is a version with its author, any version comes back, and it can be read or written as text.
Nothing here is given to the LLM as such: the map's own answers (a card, its text, the chat's links) say it, "said by hand".

    kinds:    {sites: {title: Sites, column: 0, added: true}, servers: {title: Machines, metrics: [{of: "metric:node_load1"}]}}
    names:    {servers/ab3web002: {kind: applications, why: ...}, servers/old-1: {hide: true}, sites/paris: {added: true, fields: {Owner: ...}}}
    like:     [{in: servers, like: "*_proxy_*", kind: containers}]                  # the names to come too
    holders:  {"label:instance": {kind: components}, "field:jobs/HOST": {hide: true}}
    links:    [{a: applications/ALPHA, b: servers/srv-1, says: reads from, why: ...}, {a: teams, b: pools, hide: true}]

A name's record keeps the place where the data have it (servers/ab3web002): the correction holds after each learning, and a name
that is gone from the data is no ghost on the map, but for those that were added by hand."""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from dataclasses import dataclass, field
from fnmatch import translate
from typing import Any, Iterable

import yaml
from superset import db

from supagent.knowledge.resolve import norm
from supagent.light.evidence import HAND, Proof

log = logging.getLogger(__name__)
CLASS, TITLE = "map", "The map: what people changed"
PARTS = {"kinds": dict, "names": dict, "like": list, "holders": dict, "links": list}
NAMES, FIELDS, METRICS, LONG = 20_000, 30, 8, 600
# what is said the other way round; for any other word: an arrow and the word itself
BACK = {"uses": "is used by", "runs on": "runs", "runs in": "holds", "depends on": "is needed by", "reads from": "is read by", "writes to": "is written by",
        "sends to": "receives from", "calls": "is called by", "is part of": "contains", "waits for": "is awaited by", "belongs to": "owns",
        "backs up": "is backed up by", "replaces": "is replaced by", "monitors": "is monitored by", "feeds": "is fed by", "goes with": "goes with"}
BACK.update({b: a for a, b in list(BACK.items())})


class Refused(ValueError):
    """A change that cannot be made, said to the person who asked for it."""


def back(says: str) -> str:
    return BACK.get(norm(says), f"\u2190 {says}")


# --------------------------------------------------------------------------------------------- #
# the entry
# --------------------------------------------------------------------------------------------- #
def check(data: Any) -> dict[str, Any]:
    """The entry's content, or ValueError with what is wrong (the catalog's page writes it as text)."""
    if data in (None, "", {}):
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"the map: a YAML mapping with {', '.join(PARTS)}")
    for part, value in data.items():
        if part == "said":
            continue
        if part not in PARTS:
            raise ValueError(f"the map: {part!r} is none of {', '.join(PARTS)}")
        if value is not None and not isinstance(value, PARTS[part]):
            raise ValueError(f"the map: {part} is a {'list' if PARTS[part] is list else 'mapping'}")
        for x in (value or {}).items() if PARTS[part] is dict else enumerate(value or []):
            if not isinstance(x[1], dict):
                raise ValueError(f"the map: {part}: {x[0]}: a mapping is expected")
            if not isinstance(x[1].get("fields") or {}, dict) or not all(isinstance(m, dict) and str(m.get("of") or "") for m in x[1].get("metrics") or []):
                raise ValueError(f"the map: {part}: {x[0]}: fields is a mapping, metrics a list of {{of: \"metric:name\"}}")
        if part == "links" and not all(x.get("a") and x.get("b") for x in value or []):
            raise ValueError("the map: links: each has a and b")
        if part == "like" and not all(x.get("in") and x.get("like") for x in value or []):
            raise ValueError("the map: like: each has in and like")
    return data


@dataclass
class Edits:
    version: str = ""                                          # "<entry>:<its version>", "": nothing was said by hand
    kinds: dict[str, dict[str, Any]] = field(default_factory=dict)
    names: dict[str, dict[str, Any]] = field(default_factory=dict)
    like: list[dict[str, Any]] = field(default_factory=list)
    holders: dict[str, dict[str, Any]] = field(default_factory=dict)
    links: list[dict[str, Any]] = field(default_factory=list)
    _rules: dict[str, list[tuple[re.Pattern[str], dict[str, Any]]]] = field(default_factory=dict)
    _by: dict[str, list[str]] = field(default_factory=dict)    # a name -> its records

    def __post_init__(self) -> None:
        for x in self.like:
            self._rules.setdefault(str(x["in"]), []).append((re.compile(translate(norm(str(x["like"])))), x))
        for key in self.names:
            self._by.setdefault(key.partition("/")[2], []).append(key)

    def data(self) -> dict[str, Any]:
        return {p: getattr(self, p) for p in PARTS if getattr(self, p)}

    def placed(self, kind: str, v: str) -> dict[str, Any] | None:
        """What was said of where this name of this kind belongs: {"kind": another one, or the same: confirmed} or {"hide": True}."""
        e = self.names.get(f"{kind}/{v}")
        if e is not None and (e.get("kind") or e.get("hide")):
            return e
        return next((x for rx, x in self._rules.get(kind, ()) if rx.match(v)), None)

    def record(self, at: Any, kind: str, v: str) -> tuple[str, dict[str, Any]]:
        """(its key, what was said of this thing) wherever the data have it."""
        for key in (f"{kind}/{v}", at.origin.get((kind, v), "")):
            if key in self.names:
                return key, self.names[key]
        lone = [k for k in self._by.get(v, ()) if (o := at.kinds.get(k.partition("/")[0])) is None or v not in o.values]
        if len(lone) == 1 and not self.names[lone[0]].get("hide") and (lone[0].partition("/")[0], v) not in at.gone:
            return lone[0], self.names[lone[0]]                # (the learning sorted it elsewhere since: its fields follow it)
        return at.origin.get((kind, v), f"{kind}/{v}"), {}

    def holder(self, how: str, name: str, parent: str) -> dict[str, Any]:
        return self.holders.get(f"{how}:{parent}/{name}" if how == "field" else f"{how}:{name}") or {}

    def asked(self) -> set[str]:
        """The labels and fields asked for as kinds."""
        from supagent.light.entities import plain_name

        return {plain_name(str(e["from"])) for e in self.kinds.values() if e.get("from")}

    def metrics(self, at: Any, kind: str, v: str) -> list[dict[str, Any]]:
        """What to look at when this thing is opened: its own, then its kind's; [] unless someone set them."""
        out, seen = [], set()
        for m in [*(self.record(at, kind, v)[1].get("metrics") or []), *((self.kinds.get(kind) or {}).get("metrics") or [])]:
            key = (m["of"], str(m.get("only") or ""), str(m.get("calculate") or ""))
            if key not in seen:
                seen.add(key)
                out.append(m)
        return out[:METRICS]


def who(e: dict[str, Any], french: bool = False) -> str:
    """alice, 23 Dec 2026"""
    try:
        d = dt.datetime.fromisoformat(str(e.get("at")))
        day = f"{d:%d/%m/%Y}" if french else f"{d.day} {d:%b %Y}"
    except ValueError:
        day = ""
    return ", ".join(x for x in (str(e.get("by") or ""), day) if x)


def proof(e: dict[str, Any], said: str = "", dit: str = "") -> Proof:
    """"said by hand: ALPHA reads from srv-1, alice, 23 Dec 2026: the nightly load"."""
    why = str(e.get("why") or "").strip()
    return Proof(HAND, ", ".join(x for x in (said, who(e)) if x) + (f": {why}" if why else ""), ", ".join(x for x in (dit or said, who(e, True)) if x) + (f" : {why}" if why else ""))


_KEPT: dict[str, Edits] = {}


def _row() -> tuple[int, int] | None:
    from supagent.models import Entry

    return db.session.query(Entry.id, Entry.version).filter(Entry.classification == CLASS, Entry.deleted_at.is_(None), Entry.enabled.is_(True)).order_by(Entry.id).first()


def version(fresh: bool = False) -> str:
    """What the map's entry is now, asked once for a page: a change is seen by the next one, whatever process answers it."""
    from flask import g, has_app_context

    if not has_app_context():
        return ""
    kept = getattr(g, "supagent_map", None)
    if kept is not None and not fresh and time.time() - kept[0] < 2:
        return kept[1]
    try:
        row = _row()
    except Exception:  # pylint: disable=broad-except   (tables not created yet)
        db.session.rollback()
        row = None
    g.supagent_map = (time.time(), f"{row[0]}:{row[1]}" if row else "")
    return g.supagent_map[1]


def current(fresh: bool = False) -> Edits:
    from supagent.models import Entry

    now = version(fresh)
    kept = _KEPT.get("edits")
    if kept is not None and kept.version == now:
        return kept
    out = Edits()
    if now:
        e = db.session.get(Entry, int(now.partition(":")[0]))
        try:
            data = check(yaml.safe_load(e.content or "") if e is not None else None)
            out = Edits(now, **{p: data.get(p) or PARTS[p]() for p in PARTS})
        except (ValueError, yaml.YAMLError):
            log.warning("supagent: what was said of the map by hand could not be read: the map is the data's alone", exc_info=True)
            out = Edits(now)
    _KEPT["edits"] = out
    return out


# --------------------------------------------------------------------------------------------- #
# laid over what the data say (called by entities.build)
# --------------------------------------------------------------------------------------------- #
def on_kinds(hand: Edits, at: Any, kinds: list[Any]) -> None:
    """The names to where they were said to be, the kinds and the names added, the titles. `at.origin`: (kind, name) -> its record's
    key; `at.gone`: (kind, name) -> the kind it went to ("": it is hidden)."""
    from supagent.light import entities as E

    by = {k.key: k for k in kinds}

    def home(key: str) -> Any:
        if key not in by:
            e, family = hand.kinds.get(key) or {}, next(((c, label) for c, label, _n in E.FAMILIES if E.plain_name(label) == key), None)
            if not e.get("added") and family is None:
                return None
            by[key] = E.Kind(key=key, label=family[1] if family else str(e.get("title") or key), column=family[0] if family else 2, known=family is not None)
            kinds.append(by[key])
        return by[key]
    for key, e in hand.kinds.items():
        if e.get("added"):
            home(key)
    todo = []
    for k in list(kinds):
        for v in list(k.values):
            e = hand.placed(k.key, v)
            if e is None:
                continue
            if e.get("hide"):
                todo.append((k, v, "", e))
            elif e["kind"] == k.key:
                k.doubt.discard(v)
                at.placed[(k.key, v)] = e
            elif home(str(e["kind"])) is not None:
                todo.append((k, v, str(e["kind"]), e))
    for k, v, to, e in todo:
        written, was = k.values.pop(v), []
        k.doubt.discard(v)
        for h in k.holders:
            if v in h.values:
                was.append((h, h.values.pop(v)))
                h.total = max(len(h.values), h.total - 1)
        at.gone[(k.key, v)] = to
        if not to:
            continue
        target = by[to]
        target.values.setdefault(v, written)
        target.doubt.discard(v)
        at.placed[(to, v)], at.origin[(to, v)] = e, f"{k.key}/{v}"
        for h, w in was:
            mine = next((x for x in target.holders if x.apart and (x.how, x.source, x.name, x.parent) == (h.how, h.source, h.name, h.parent)), None)
            if mine is None:
                mine = E.Holder(h.how, h.source, h.name, h.parent, {}, 0, h.role, proof({}, "sorted by hand", "triés à la main"), True)
                target.holders.append(mine)
            mine.values[v] = w
            mine.total = len(mine.values)
    for key, e in hand.names.items():                          # those the data do not show
        kind, _s, v = key.partition("/")
        k = home(kind) if e.get("added") else None
        if k is None or v in k.values or (kind, v) in at.gone:
            continue
        k.values[v] = str(e.get("as") or v)
        mine = next((x for x in k.holders if x.how == "hand"), None)
        if mine is None:
            mine = E.Holder("hand", 0, "by hand", "", {}, 0, "", proof({}, "added by hand", "ajoutés à la main"), True)
            k.holders.append(mine)
        mine.values[v] = k.values[v]
        mine.total = len(mine.values)
        at.placed[(kind, v)] = e
    for k in kinds:
        e = hand.kinds.get(k.key) or {}
        k.title = str(e.get("title") or "")
        k.column = int(e["column"]) if str(e.get("column", "")).isdigit() else k.column
        k.hand = {"hide": bool(e.get("hide")), "pin": bool(e.get("pin") or e.get("added") or e.get("from"))}
        for v in k.values:
            for other in hand.record(at, k.key, v)[1].get("also") or [] if v in hand._by or (k.key, v) in at.origin else ():
                at.also.setdefault(E.bare(other), f"{k.key}/{k.values[v]}")


def where(at: Any, ref: str) -> str:
    """A ref as it was written -> where it is on the map now, its name compared (servers/srv-1); "": it is not there."""
    from supagent.light.entities import bare

    if ref.startswith(("metric:", "index:", "board:")):
        return ref
    key, _s, value = ref.partition("/")
    if not value:
        return key if key in at.kinds else ""
    v = bare(value)
    for _turn in range(4):                                     # (sorted by the proofs, then by hand)
        if key in at.kinds and v in at.kinds[key].values:
            return f"{key}/{v}"
        if (key, v) not in at.gone:
            break
        key = at.gone[(key, v)]
        if not key:
            return ""
    some = at.of(value)
    return f"{some[0].key}/{v}" if len(some) == 1 else ""


def on_ties(hand: Edits, at: Any) -> None:
    """The links said by hand, those taken away, the words and the reason given to one that the data show."""
    from supagent.light import entities as E

    counted: dict[tuple[str, str], int] = {}
    for x in hand.links:
        a, b = where(at, str(x["a"])), where(at, str(x["b"]))
        if not a or not b:
            continue
        ka, kb = a.partition("/")[0], b.partition("/")[0]
        kinds = ka in at.kinds and kb in at.kinds
        key = ((ka, kb) if (at.kinds[ka].column, at.kinds[ka].label) <= (at.kinds[kb].column, at.kinds[kb].label) else (kb, ka)) if kinds else None
        if "/" in a or "/" in b or not kinds:
            at.links.setdefault(a, []).append((x, b, True))
            if b != a:
                at.links.setdefault(b, []).append((x, a, False))
            if key and not x.get("hide"):
                counted[key] = counted.get(key, 0) + 1
            continue
        old = next((k for k in (key, key[::-1]) if k in at.ties), None)
        if x.get("hide"):
            at.ties.pop(old, None)
            at.cut.add(frozenset((ka, kb)))
            continue
        tie = at.ties.get(old) if old else None
        if tie is None:
            tie = at.ties[key] = E.Tie(*key, proof=proof(x))
        else:
            tie.why = proof(x)
        says = str(x.get("says") or "")
        if says:
            tie.says = (says, back(says)) if tie.a == ka else (back(says), says)
    for key, n in counted.items():
        if key not in at.ties and key[::-1] not in at.ties and frozenset(key) not in at.cut:
            at.ties[key] = E.Tie(*key, proof=Proof(HAND, f"{n} link{'s' if n > 1 else ''} between their names", f"{n} lien{'s' if n > 1 else ''} entre leurs noms"))


# --------------------------------------------------------------------------------------------- #
# changes
# --------------------------------------------------------------------------------------------- #
def _line(x: Any, most: int = LONG) -> str:
    return " ".join(str(x if x is not None else "").split())[:most]


class Change:
    """One change asked on the page: what is written for it, and its sentence."""

    def __init__(self, hand: Edits, at: Any, viewer: Any, by: str) -> None:
        import copy

        self.hand, self.at, self.viewer = hand, at, viewer
        self.data: dict[str, Any] = {p: copy.deepcopy(getattr(hand, p)) for p in PARTS}
        self.sign = {"by": by, "at": f"{dt.datetime.utcnow():%Y-%m-%dT%H:%M:%S}"}
        self.said = ""

    # ---- what is named
    def kind(self, key: Any, new: bool = True) -> tuple[str, str]:
        """(the key, the title) of a kind of the map, of one that people know (Servers, Queues...), or of one added by hand."""
        from supagent.light import entities as E

        key = _line(key, 80)
        k = self.at.kinds.get(key)
        if k is not None and self.viewer.kind(k):
            return key, k.named
        plain = E.plain_name(key)
        family = next((label for _c, label, _n in E.FAMILIES if E.plain_name(label) == plain), None) if new else None
        if family:
            return plain, family
        if (self.hand.kinds.get(key) or {}).get("added") or (self.hand.kinds.get(key) or {}).get("hide"):
            return key, str(self.hand.kinds[key].get("title") or key)
        raise Refused(f"There is no kind \u201c{key}\u201d on the map.")

    def thing(self, ref: Any) -> tuple[str, str, str]:
        """(the kind, the name compared, the name written) of a thing on the map that this person may see."""
        from supagent.light.entities import bare

        ref = _line(ref, 300)
        key, _s, value = where(self.at, ref).partition("/")
        k = self.at.kinds.get(key)
        written = self.viewer.values(k).get(value) if k is not None and self.viewer.kind(k) else None
        if not value or written is None:
            raise Refused(f"The map has no \u201c{ref.partition('/')[2] or ref}\u201d that you may see: add it first.")
        return key, bare(value), written

    def end(self, ref: Any) -> tuple[str, str]:
        """(the ref, the name) of one end of a link: a thing, a kind, a metric, an index, a dashboard."""
        ref = _line(ref, 300)
        if ref.startswith(("metric:", "index:", "board:")):
            from supagent.light.entities import about

            d = about(ref, self.viewer.username)
            if d is None:
                raise Refused(f"There is no {ref.split(':')[0]} \u201c{ref.partition(':')[2]}\u201d that you may see.")
            return ref, d["title"]
        if "/" not in ref:
            return self.kind(ref, new=False)
        key, v, written = self.thing(ref)
        return self.at.origin.get((key, v), f"{key}/{v}"), written

    def _record(self, key: str, v: str) -> dict[str, Any]:
        """The record of a thing, to be changed."""
        name = self.hand.record(self.at, key, v)[0]
        return self.data["names"].setdefault(name, {})

    def _seen(self, e: dict[str, Any], what: str, seen: Any) -> None:
        """Someone else changed it since the page was opened: their work is not written over."""
        if e.get("at") and seen is not None and str(seen) != str(e["at"]):
            raise Refused(f"{what} changed meanwhile ({who(e)}): open it again to see it, then make your change.")

    # ---- what is asked
    def place(self, refs: Iterable[Any], kind: Any = "", why: Any = "", hide: bool = False, **_x: Any) -> None:
        """These names are of this kind (theirs: confirmed), or have no place on the map."""
        to, title = ("", "") if hide else self.kind(kind)
        some = [self.thing(r) for r in list(refs)[:2000]]
        if not some:
            raise Refused("Choose a name first.")
        for key, v, written in some:
            e = self._record(key, v)
            for x in ("kind", "hide", "why"):
                e.pop(x, None)
            if e.get("added") and hide:                        # it was only there by hand
                self.data["names"].pop(self.hand.record(self.at, key, v)[0])
                self.data["links"] = [x for x in self.data["links"] if f"{key}/{v}" not in (x["a"], x["b"])]
                continue
            e.update({"hide": True} if hide else {"kind": to}, **self.sign, **({"why": _line(why)} if _line(why) else {}), **({} if e.get("as") else {"as": written}))
        names = ", ".join(w for _k, _v, w in some[:3]) + (f" and {len(some) - 3} more" if len(some) > 3 else "")
        self.said = f"{names}: not on the map" if hide else f"{names}: {title.lower()}" + (" (confirmed)" if all(k == to for k, _v, _w in some) else "")

    def pattern(self, kind: Any, like: Any, to: Any = "", hide: bool = False, why: Any = "", **_x: Any) -> None:
        """Every name of a kind written like this one, those to come too."""
        key, title = self.kind(kind, new=False)
        like = norm(_line(like, 80))
        if len(re.sub(r"[*?\s]", "", like)) < 2:
            raise Refused("Write at least two letters of the names, with * for the rest: *_proxy_*")
        like = like if "*" in like else f"*{like}*"
        target, called = ("", "") if hide else self.kind(to)
        self.data["like"] = [x for x in self.data["like"] if (x["in"], norm(str(x["like"]))) != (key, like)]
        self.data["like"].append({"in": key, "like": like, **({"hide": True} if hide else {"kind": target}), **({"why": _line(why)} if _line(why) else {}), **self.sign})
        self.said = f"{title} named {like}: " + ("not on the map" if hide else called.lower())

    def describe(self, ref: Any, seen: Any = None, about: Any = None, fields: Any = None, also: Any = None, metrics: Any = None, **_x: Any) -> None:
        """The description, the fields, the other names, the metrics to check of a thing (or of a whole kind: its metrics, its description)."""
        ref = _line(ref, 300)
        if "/" in ref:
            key, v, title = self.thing(ref)
            e = self._record(key, v)
            e.setdefault("as", title)
        else:
            key, title = self.kind(ref)
            e = self.data["kinds"].setdefault(key, {})
        self._seen(e, title, seen)
        before = {x: e.get(x) for x in ("about", "fields", "also", "metrics")}
        if about is not None:
            e["about"] = _line(about)
        if fields is not None:
            pairs = [(_line(k, 60), _line(v)) for k, v in (fields.items() if isinstance(fields, dict) else fields)]
            e["fields"] = {k: v for k, v in pairs[:FIELDS] if k and v}
        if also is not None:
            e["also"] = list(dict.fromkeys(x for x in (_line(a, 80) for a in also) if x))[:10]
        if metrics is not None:
            e["metrics"] = [self.metric(m) for m in metrics[:METRICS]]
        for x in ("about", "fields", "also", "metrics"):
            if not e.get(x):
                e.pop(x, None)
        e.update(self.sign)
        done = [w for x, w in (("about", "description"), ("fields", "fields"), ("also", "other names"), ("metrics", "metrics to check")) if (e.get(x) or None) != (before[x] or None)]
        self.said = f"{title}: {', '.join(done)} changed" if done else f"{title}: as before"

    def metric(self, m: Any) -> dict[str, Any]:
        """A metric, or an index with its condition, to look at: checked now, so that opening the thing never fails for a wrong name."""
        m = m if isinstance(m, dict) else {"of": m}
        out = {k: _line(m.get(k), 200) for k in ("of", "calculate", "only") if _line(m.get(k), 200)}
        of = out.get("of", "")
        out["of"] = of if of.startswith(("metric:", "index:")) else f"metric:{of}"
        measure(out, self.viewer.sources)
        return out

    def add(self, kind: Any, names: Any, why: Any = "", **_x: Any) -> None:
        """Names the data do not show."""
        from supagent.light.entities import bare

        key, title = self.kind(kind)
        some = list(dict.fromkeys(x for x in (_line(n, 80) for n in (names if isinstance(names, list) else re.split(r"[\n,;]+", str(names or "")))) if x))[:500]
        if not some:
            raise Refused("Write the names to add, one on each line.")
        k = self.at.kinds.get(key)
        there = [n for n in some if k is not None and bare(n) in k.values]
        if len(there) == len(some):
            raise Refused(f"{', '.join(there[:3])}: already there.")
        for n in some:
            if n not in there:
                e = self.data["names"].setdefault(f"{key}/{bare(n)}", {})
                e.pop("hide", None)
                e.update({"added": True, "as": n, **self.sign, **({"why": _line(why)} if _line(why) else {})})
        if (self.data["kinds"].get(key) or {}).get("hide"):
            self.data["kinds"][key].pop("hide")
        self.said = f"{title}: {', '.join(n for n in some if n not in there)[:200]} added"

    def make(self, title: Any, column: Any = 2, source: Any = "", names: Any = "", **_x: Any) -> None:
        """A kind of things of its own: from a label or a field of the data, or by names written here."""
        from supagent.light import entities as E

        title = _line(title, 60)
        if len(title) < 2:
            raise Refused("Give the kind a name (Sites, Contracts\u2026).")
        source = _line(source, 120)
        if source:
            from supagent.models import KObject

            if not db.session.query(KObject.id).filter(KObject.kind.in_(("label", "field")), KObject.name == source, KObject.gone_at.is_(None), KObject.source_id.in_(self.viewer.sources or {-1})).first():
                raise Refused(f"No label and no field is named \u201c{source}\u201d.")
        key = E.plain_name(E.title_of(source) if source else title) or "kind"
        if any(norm(k.named) == norm(title) for k in self.at.kinds.values()) or key in self.at.kinds or any(E.plain_name(label) == key for _c, label, _n in E.FAMILIES):
            raise Refused(f"\u201c{title}\u201d is already a kind of the map: add its names to it.")
        self.data["kinds"][key] = {"title": title, "column": self.column(column), **({"from": source} if source else {"added": True}), **self.sign}
        if str(names or "").strip():
            self.hand.kinds.setdefault(key, self.data["kinds"][key])
            try:
                self.add(key, names)
            finally:
                self.hand.kinds.pop(key)
        self.said = f"{title}: a new kind" + (f", from {source}" if source else "")

    @staticmethod
    def column(x: Any) -> int:
        return min(4, max(0, int(x))) if str(x).isdigit() else 2

    def kind_as(self, ref: Any, seen: Any = None, title: Any = None, column: Any = None, pin: Any = None, hide: Any = None, **_x: Any) -> None:
        """The title of a kind, its column, on the first page or not, on the map or not."""
        key, was = self.kind(ref)
        e = self.data["kinds"].setdefault(key, {})
        self._seen(e, was, seen)
        done: list[str] = []
        if title is not None:
            e["title"] = _line(title, 60)
            done.append(f"called {e['title']}" if e["title"] else "called as before")
        if column is not None:
            e["column"] = self.column(column)
            done.append("its place")
        for x, value, on, off in (("pin", pin, "always drawn", "drawn when it matters"), ("hide", hide, "not on the map", "back on the map")):
            if value is not None and bool(value) != bool(e.get(x)):
                e[x] = bool(value)
                done.append(on if value else off)
        for x in ("title", "pin", "hide"):
            if not e.get(x):
                e.pop(x, None)
        e.update(self.sign)
        self.said = f"{was}: {', '.join(done) or 'as before'}"

    def holder(self, how: Any, name: Any, parent: Any = "", kind: Any = "", hide: bool = False, **_x: Any) -> None:
        """What a label or a field holds: "instance" is components here, or nothing for the map."""
        if str(how) not in ("label", "field") or not _line(name):
            raise Refused("A label or a field is expected.")
        key = f"field:{_line(parent, 200)}/{_line(name, 200)}" if how == "field" else f"label:{_line(name, 200)}"
        to, title = ("", "") if hide else self.kind(kind)
        self.data["holders"][key] = {**({"hide": True} if hide else {"kind": to}), **self.sign}
        self.said = f"{'The field' if how == 'field' else 'The label'} {_line(name)}: " + ("not on the map" if hide else title.lower())

    def link(self, a: Any, b: Any, says: Any = "", why: Any = "", hide: bool = False, **_x: Any) -> None:
        """Two things, or two kinds, and what one does with the other; or no link between them, whatever the data show."""
        (ra, na), (rb, nb) = self.end(a), self.end(b)
        if ra == rb and "/" in ra:
            raise Refused("A thing is not linked to itself.")
        same = [x for x in self.data["links"] if {where(self.at, str(x["a"])) or x["a"], where(self.at, str(x["b"])) or x["b"]} == {where(self.at, ra), where(self.at, rb)}]
        says = _line(says, 60) or "goes with"
        self.data["links"] = [x for x in self.data["links"] if x not in same]
        self.data["links"].append({"a": ra, "b": rb, **({"hide": True} if hide else {"says": says}), **({"why": _line(why)} if _line(why) else {}), **self.sign})
        self.said = f"{na} and {nb}: no link" if hide else f"{na} {says} {nb}"

    def forget(self, part: Any, key: Any, **_x: Any) -> None:
        """What was said is taken back: the data's own word again."""
        rows = {(r["part"], r["key"]): r for r in listed(self.hand, self.at)}
        row = rows.get((str(part), str(key)))
        if row is None:
            raise Refused("This was already taken back.")
        if PARTS[row["part"]] is dict:
            gone = self.data[row["part"]].pop(row["key"])
            if row["part"] == "kinds" and gone.get("added"):   # its names had no other place
                self.data["names"] = {k: e for k, e in self.data["names"].items() if not (k.startswith(f"{row['key']}/") and e.get("added")) and e.get("kind") != row["key"]}
        else:
            self.data[row["part"]] = [x for x in self.data[row["part"]] if _id(x) != row["key"]]
        self.said = f"Taken back: {row['text']}"


OPS = {"place": "place", "like": "pattern", "describe": "describe", "add": "add", "new_kind": "make", "kind": "kind_as", "holder": "holder", "link": "link", "forget": "forget"}


def _id(x: dict[str, Any]) -> str:
    return f"{x['a']} | {x['b']}" if "a" in x else f"{x['in']} | {x['like']}"


def change(body: dict[str, Any], username: str) -> dict[str, Any]:
    """Makes one change: {"op": one of OPS, ...}. Refused, with the reason, when it cannot be made."""
    from supagent.light import entities as E

    op = OPS.get(str(body.get("op") or ""))
    if op is None:
        raise Refused(f"op: one of {', '.join(OPS)}")
    for turn in (0, 1):                                        # someone saved at the same moment: once more, on theirs
        c = Change(current(True), E.atlas(), E.Viewer(username), username)
        try:
            getattr(c, op)(**{k: v for k, v in body.items() if k != "op"})
        except TypeError as ex:
            raise Refused(f"{body['op']}: something is missing ({str(ex).rpartition(':')[2].strip()})") from ex
        if len(c.data["names"]) > NAMES:
            raise Refused(f"More than {NAMES:,} names said one by one: use a pattern (*_proxy_*).")
        try:
            return save(c.data, c.said, username, c.hand.version)
        except Meanwhile:
            if turn:
                raise Refused("Someone else is changing the map: try again.") from None
    raise AssertionError                                       # pragma: no cover


class Meanwhile(Exception):
    """Another change was saved between the reading and the writing."""


def save(data: dict[str, Any], said: str, by: str, version_read: str) -> dict[str, Any]:
    from supagent.knowledge.catalog import CatalogError, _dump, save_entry
    from supagent.models import Entry

    ident, _s, number = version_read.partition(":")
    if version(True) != version_read:
        raise Meanwhile
    content = _dump({"said": said, **{p: data[p] for p in PARTS if data.get(p)}})
    if ident:                                                  # (held until it is saved: two people at the same second)
        db.session.query(Entry.id).filter(Entry.id == int(ident)).with_for_update().first()
    try:
        e = save_entry({"title": TITLE, "classification": CLASS, "category": "Map", "fmt": "yaml", "content": content}, by, int(ident) if ident else None, int(number) if number else None)
    except CatalogError as ex:
        db.session.rollback()
        if "meanwhile" in str(ex) or "already named" in str(ex):
            raise Meanwhile from ex
        raise Refused(str(ex)) from ex
    version(True)
    log.info("supagent: the map, by hand: %s: %s (version %s)", by, said, e.version)
    return {"said": said, "version": e.version}


def restore(number: int, by: str, live: int = 0) -> dict[str, Any]:
    """The map's changes as they were at one of their versions; 0: before any. `live`: the version the person was looking at; what
    somebody else saved since is not taken back with it."""
    from supagent.models import Entry, EntryVersion

    row = _row()
    if row is None:
        raise Refused("Nothing was changed by hand.")
    if live and live != row[1]:
        raise Refused("Somebody changed the map meanwhile. Open \u201cChanged by hand\u2026\u201d: your change can be taken back there, alone.")
    v = db.session.query(EntryVersion).filter_by(entry_id=row[0], version=number).first() if number else None
    if number and v is None:
        raise Refused(f"There is no version {number}.")
    data = check(yaml.safe_load(v.content or "")) if v is not None else {}
    said = f"Back to version {number}" + (f" ({_line(data.get('said'), 120)})" if data.get("said") else "") if number else "Everything said by hand taken back"
    return save({p: data.get(p) or PARTS[p]() for p in PARTS}, said, by, f"{row[0]}:{db.session.query(Entry.version).filter(Entry.id == row[0]).scalar()}")


def versions(most: int = 40) -> list[dict[str, Any]]:
    """The last changes, the newest first: what, who, when."""
    from supagent.models import EntryVersion

    row = _row()
    out = []
    for v in db.session.query(EntryVersion).filter_by(entry_id=row[0]).order_by(EntryVersion.version.desc()).limit(most) if row else ():
        m = re.match(r"said:\s*(.*(?:\n {2,}.*)*)", v.content or "")
        try:
            said = yaml.safe_load(m.group(0))["said"] if m else ""
        except (yaml.YAMLError, KeyError, TypeError):
            said = ""
        out.append({"version": v.version, "said": said or "Changed as text", "by": v.changed_by or "", "at": f"{v.changed_at:%Y-%m-%d %H:%M}" if v.changed_at else ""})
    return out


def listed(hand: Edits, at: Any) -> list[dict[str, Any]]:
    """Everything said by hand, in sentences, the last first; `lost`: the data have no such thing any more."""
    from supagent.light import entities as E

    def kind(key: str) -> str:
        k = at.kinds.get(key)
        return (k.named if k is not None else str((hand.kinds.get(key) or {}).get("title") or next((label for _c, label, _n in E.FAMILIES if E.plain_name(label) == key), key))).lower()

    def name(ref: str) -> str:
        e = hand.names.get(ref) or {}
        now = where(at, ref)
        k = at.kinds.get(now.partition("/")[0])
        return str(e.get("as") or (k.values.get(now.partition("/")[2]) if k is not None and "/" in now else "") or (kind(ref).capitalize() if "/" not in ref and ":" not in ref else re.split(r"[/:]", ref, maxsplit=1)[-1]))
    out = []

    def row(part: str, key: str, e: dict[str, Any], text: str, ref: str = "", lost: bool = False) -> None:
        out.append({"part": part, "key": key, "text": text, "why": str(e.get("why") or ""), "by": str(e.get("by") or ""), "at": str(e.get("at") or "").replace("T", " ")[:16], "ref": ref, "lost": lost})
    for key, e in hand.names.items():
        own, now = key.partition("/")[0], where(at, key)
        said = ["not on the map"] if e.get("hide") else [f"added to {kind(own)}"] if e.get("added") else [f"{kind(e['kind'])}" + (", confirmed" if e["kind"] == own else f", not {kind(own)}")] if e.get("kind") else []
        said += [f"{x} {len(e[p])}" for p, x in (("fields", "fields:"), ("metrics", "metrics to check:")) if e.get(p)] + ([f"also called {', '.join(e['also'])}"] if e.get("also") else []) + (["described"] if e.get("about") else [])
        row("names", key, e, f"{name(key)}: {', '.join(said) or 'as the data say'}", _shown(at, now), not now and not (e.get("hide") and tuple(key.split("/", 1)) in at.gone))
    for key, e in hand.kinds.items():
        said = [x for x in ("a kind of its own" if e.get("added") else f"from {e['from']}" if e.get("from") else "", "not on the map" if e.get("hide") else "", "always drawn" if e.get("pin") else "",
                            f"called {e['title']}" if e.get("title") and not e.get("added") else "", f"metrics to check: {len(e['metrics'])}" if e.get("metrics") else "", "described" if e.get("about") else "") if x]
        row("kinds", key, e, f"{kind(key).capitalize()}: {', '.join(said) or 'its place'}", key if key in at.kinds else "", key not in at.kinds and not e.get("hide"))
    for key, e in hand.holders.items():
        row("holders", key, e, f"The {key.replace(':', ' ', 1)}: {'not on the map' if e.get('hide') else 'holds ' + kind(str(e.get('kind')))}")
    for e in hand.like:
        row("like", _id(e), e, f"{kind(str(e['in'])).capitalize()} named {e['like']}: {'not on the map' if e.get('hide') else kind(str(e.get('kind')))}")
    for e in hand.links:
        ends = where(at, str(e["a"])), where(at, str(e["b"]))
        row("links", _id(e), e, f"{name(str(e['a']))} and {name(str(e['b']))}: no link" if e.get("hide") else f"{name(str(e['a']))} {e.get('says') or 'goes with'} {name(str(e['b']))}", _shown(at, ends[0]), not all(ends))
    out.sort(key=lambda r: r["at"], reverse=True)
    return out


def _shown(at: Any, now: str) -> str:
    """servers/srv-1 -> servers/SRV-1, as the page's address writes it."""
    key, _s, v = now.partition("/")
    return f"{key}/{at.kinds[key].values[v]}" if v and key in at.kinds else now


# --------------------------------------------------------------------------------------------- #
# the metrics to check
# --------------------------------------------------------------------------------------------- #
def measure(m: dict[str, Any], sources: set[int]) -> tuple[int, list[str], Any]:
    """{"of": "index:jobs", "only": "STATUS=FAILED"} -> what measures.read_named reads; Refused when the data have no such thing."""
    from supagent.light import asking, finder
    from supagent.models import KObject

    what, _s, name = m["of"].partition(":")
    o = db.session.query(KObject).filter(KObject.kind == what, KObject.name == name, KObject.gone_at.is_(None), KObject.source_id.in_(sources or {-1})).order_by(KObject.id).first()
    if o is None:
        raise Refused(f"There is no {what} \u201c{name}\u201d in the databases you may read.")
    only = [x.strip() for x in re.split(r"\s*(?:,|;|\band\b)\s*", str(m.get("only") or "")) if x.strip()]
    if not only and not m.get("calculate"):
        return o.id, [], None
    try:
        cards = asking.cards("", [], sources, lambda d: True, first=[finder.Hit(what, o.id, o.name, "", o.source_id, 1.0, 1.0)])
        form = {"source": cards[0].key, "calculate": m.get("calculate") or ("count" if what == "index" else "average"), "only": only}
        got = asking.checked(form, cards[:1])
    except (asking.Wrong, IndexError) as ex:
        raise Refused(f"{name}: {ex}") from ex
    return tuple(got["measure"])                               # type: ignore[return-value]


def told_to(metrics: list[dict[str, Any]], sources: set[int]) -> list[dict[str, Any]]:
    """Those set by hand that this person may know of: one that only databases closed to them hold is not named."""
    from supagent.models import KObject

    out = []
    for m in metrics:
        what, _s, name = m["of"].partition(":")
        held = {s for (s,) in db.session.query(KObject.source_id).filter(KObject.kind == what, KObject.name == name, KObject.gone_at.is_(None))}
        if not held or held & sources:
            out.append(m)
    return out


def asked_with(values: Iterable[str], viewer: Any) -> list[tuple[int, list[str], Any]]:
    """The metrics set for the things a question is about ("any problem on srv-1?"): read with its panels."""
    from supagent.light import entities as E

    at, hand = E.atlas(), current()
    if not any(e.get("metrics") for e in [*hand.kinds.values(), *hand.names.values()]):
        return []
    out: list[tuple[int, list[str], Any]] = []
    for value in values:
        for k in at.of(value):
            for m in hand.metrics(at, k.key, E.bare(value)) if viewer.kind(k) else ():
                try:
                    one = measure(m, viewer.sources)
                except Refused as ex:                          # (gone since it was set: its card says so)
                    log.info("supagent: a metric set on the map was not read: %s", ex)
                    continue
                if one not in out:
                    out.append(one)
    return out[:METRICS]


def checks(ref: str, username: str, seconds: float | None = None) -> list[dict[str, Any]]:
    """The metrics set for a thing, read now for it alone, each against its usual; [] when none is set."""
    from supagent.agent import now
    from supagent.light import entities as E
    from supagent.light import say, setting
    from supagent.light import window as W
    from supagent.light.measures import read_named
    from supagent.light.reading import Shared

    at, viewer, hand = E.atlas(), E.Viewer(username), current()
    key, _s, v = where(at, ref).partition("/")
    k = at.kinds.get(key)
    written = viewer.values(k).get(v) if v and k is not None and viewer.kind(k) else None
    if written is None:
        return []
    out, todo = [], []
    for m in told_to(hand.metrics(at, key, v), viewer.sources):
        one = {"title": m["of"].partition(":")[2] + (f" ({m['only']})" if m.get("only") else ""), "ref": m["of"], "text": "", "state": ""}
        out.append(one)
        try:
            todo.append((one, measure(m, viewer.sources)))
        except Refused as ex:
            one["text"] = f"not read: {ex}"
    names = [h.name for h in k.holders if v in h.values and h.how != "hand"] or [h.name for h in k.holders if h.how != "hand"] or [key.rstrip("s")]
    w = W.default(now())
    got = read_named(username, [x for _o, x in todo], Shared(w, now(), where={names[0].lower(): written}), float(seconds or setting("map.seconds", 8) or 8)) if todo else []
    for (one, _x), r in zip(todo, got):
        one.update(say.checked(r, w))
    return out
