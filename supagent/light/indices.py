"""Which indices a panel reads: a visualization names a pattern ("logs-*", "orders-2026*,-orders-test"), the dictionary
knows indices and families ("logs-app-*" is every logs-app-2026.12.22). One place decides that they are the same, for the
chat, the map, the documentation and the learning."""

from __future__ import annotations

import fnmatch
from typing import Iterable

WIDE = 40          # a pattern over more indices than this ("*") says nothing of each of them


def fits(pattern: str, name: str) -> bool:
    """An index, or a family of indices, is read by a pattern (or the pattern is a part of the family)."""
    name, wanted = name.strip().lower(), False
    for part in str(pattern).lower().split(","):
        part = part.strip()
        if part.startswith("-"):
            if fnmatch.fnmatchcase(name, part[1:]):
                return False
        elif part and (part == name or fnmatch.fnmatchcase(name, part) or fnmatch.fnmatchcase(part, name)):
            wanted = True
    return wanted


class Known:
    """The indices of the dictionary, and what a panel's `uses` say of them."""

    def __init__(self, names: Iterable[str]) -> None:
        self.names = sorted({str(n).lower() for n in names})
        self.found: dict[str, list[str]] = {}

    def of(self, pattern: str) -> list[str]:
        """The known indices a pattern reads (none when it reads too many to say something of each)."""
        p = str(pattern).lower()
        if p not in self.found:
            got = [n for n in self.names if fits(p, n)] if "*" in p or "," in p or "?" in p else [
                n for n in self.names if n == p] or [n for n in self.names if "*" in n and fits(p, n)]
            self.found[p] = got if len(got) <= WIDE or p in got else []
            if len(got) > WIDE and p in got:
                self.found[p] = [p]
        return self.found[p]

    def spread(self, uses: Iterable[str] | None) -> list[str]:
        """The uses in lower case, a pattern's completed with the indices it reads: index:logs-* gives index:logs-app-* too."""
        out: dict[str, None] = {}
        for u in uses or []:
            u = str(u).lower()
            out[u] = None
            what, _s, name = u.partition(":")
            if what == "index":
                out.update((f"index:{n}", None) for n in self.of(name))
            elif what == "field" and "/" in name:
                index, _s, f = name.rpartition("/")
                out.update((f"field:{n}/{f}", None) for n in self.of(index))
        return list(out)


def known(sources: Iterable[int] | None = None) -> Known:
    from superset import db

    from supagent.models import KObject

    q = db.session.query(KObject.name).filter(KObject.kind == "index", KObject.gone_at.is_(None))
    if sources is not None:
        q = q.filter(KObject.source_id.in_(list(sources) or [-1]))
    return Known(n for (n,) in q)
