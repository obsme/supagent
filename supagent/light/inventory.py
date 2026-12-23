"""The servers and the groups the team's repositories declare (0.14.3): the Ansible inventories among the documents read from a git
repository, as Ansible reads them (knowledge.projects). They say what no metric says: that a name is a server, which groups it
is in, in which file. No LLM; read again only when a document changed."""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from superset import db

log = logging.getLogger(__name__)
EVERY = {"all", "ungrouped"}
CHECK_S = 30.0


@dataclass
class Host:
    name: str                                         # as the inventory writes it
    groups: list[str] = field(default_factory=list)   # its own ones first, then those that hold them
    path: str = ""                                    # the file that names it
    title: str = ""                                   # the repository
    link: str = ""


@dataclass
class Known:
    hosts: dict[str, Host] = field(default_factory=dict)          # srv-1 (without its domain when it is the only one) -> it
    groups: dict[str, list[str]] = field(default_factory=dict)    # group -> its hosts' keys
    signature: str = ""

    def find(self, name: str) -> Host | None:
        from supagent.light.entities import DOMAIN, PORT

        low = PORT.sub("", str(name).strip().lower())
        m = DOMAIN.match(low)
        return self.hosts.get(low) or (self.hosts.get(m.group(1)) if m else None)


_STATE: dict[str, Any] = {}
_LOCK = threading.Lock()


def signature() -> str:
    """What the documents are now: another one, or another text of one, and what was learned from them is read again."""
    from supagent.models import Doc

    return "|".join(f"{i}:{h}" for i, h in db.session.query(Doc.id, Doc.content_hash).filter(Doc.enabled.is_(True), Doc.content.isnot(None)).order_by(Doc.id))


def known() -> Known:
    """The inventories as they are now; empty when there is none, or when they cannot be read (said in the log)."""
    with _LOCK:
        kept = _STATE.get("known")
        if kept is not None and time.time() - _STATE.get("checked", 0.0) < CHECK_S:
            return kept
        try:
            sign = signature()
            if kept is None or kept.signature != sign:
                kept = _build(sign)
        except Exception:  # pylint: disable=broad-except   (the chat and the map go on without it)
            db.session.rollback()
            log.warning("supagent: the inventories of the repositories were not read", exc_info=True)
            kept = kept or Known()
        _STATE.update(known=kept, checked=time.time())
        return kept


def _build(sign: str) -> Known:
    from supagent.knowledge.docs import reader_of
    from supagent.knowledge.projects import inventories
    from supagent.knowledge.understand import units_of
    from supagent.light.entities import DOMAIN
    from supagent.models import Doc

    out, every = Known(signature=sign), []
    for d in db.session.query(Doc).filter(Doc.enabled.is_(True), Doc.kind == "url", Doc.content.isnot(None)).order_by(Doc.id):
        if reader_of(d) != "bitbucket":
            continue
        units = {u["path"]: u for u in units_of(d) if u.get("path")}
        for path, inv in sorted(inventories(list(units.values())).items()):
            every.append((d.title or "", path, str(units[path].get("url") or ""), inv))
    names = {h.lower() for *_x, inv in every for h in inv.all_hosts() if "{" not in h}
    short = Counter(m.group(1) for h in names if (m := DOMAIN.match(h)))
    for title, path, link, inv in every:
        for h in inv.all_hosts():
            low = h.lower()
            if low not in names:                                  # ({{ a variable }}: no name)
                continue
            m = DOMAIN.match(low)
            key = m.group(1) if m and short[m.group(1)] == 1 else low
            host = out.hosts.setdefault(key, Host(h, [], path, title, link))
            todo = [g for g, v in inv.groups.items() if h in v["hosts"]]
            while todo:
                g = todo.pop(0)
                if g in EVERY or g in host.groups:
                    continue
                host.groups.append(g)
                out.groups.setdefault(g, [])
                if key not in out.groups[g]:
                    out.groups[g].append(key)
                todo += inv.parents(g)
    return out
