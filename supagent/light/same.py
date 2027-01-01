"""One thing under all its names (0.14.0): a server is `host = srv-3` in the logs, `instance = "srv-3:9100"` in one metric and
`node = SRV-3` in another. A question names it once; what is read is limited to it everywhere, or says that it is not.

What decides is the map's kinds (entities.py): the labels and fields that hold the same values. A name alone is used last, for
the names of one family (host, node, instance...), and a value nobody holds is never guessed."""

from __future__ import annotations

import re
from typing import Any, Iterable

from superset import db

_STR = r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
_BRACES = r'\{(?:[^{}"\']|' + _STR + r')*\}'
_PART = re.compile(rf'(?P<skip>{_STR}|\b(?:by|without|on|ignoring|group_left|group_right)\s*\([^)]*\)|\[[^\]]*\])|'
                   rf'(?P<name>[a-zA-Z_:][\w:]*)(?:\s*(?P<braces>{_BRACES}))?|(?P<alone>{_BRACES})')
_NAMED = re.compile(r'__name__\s*=\s*"([\w:]+)"')


def places(name: str, value: str) -> dict[tuple[str, str, str], str | None]:
    """{(label | field, its name, its index or ""): the value as written there} of what holds this thing (None: its list was
    cut, the value may be there)."""
    from supagent.light.entities import atlas, bare, family_of, plain_name

    v, family, plain = bare(value), family_of(name), plain_name(name)
    out: dict[tuple[str, str, str], str | None] = {}
    for k in atlas().kinds.values():
        near = any(plain_name(h.name) == plain for h in k.holders) or (family is not None and any(family_of(h.name) == family for h in k.holders))
        if not near or not (v in k.values or any(h.cut for h in k.holders)):
            continue
        for h in k.holders:
            if not h.role and (v in h.values or h.cut):              # (UPSTREAM_JOB = X: another job than X)
                out[(h.how, h.name, h.parent)] = h.values.get(v)
    return out


def _best(name: str, mine: Iterable[str], held: dict[str, str | None]) -> tuple[str, str | None] | None:
    """(the label or field of `mine` that holds the thing, the value as written there or None when that is not known)."""
    from supagent.light.entities import family_of
    from supagent.light.measures import HOSTS

    low = {str(x).lower(): str(x) for x in mine}
    exact = low.get(name.lower())
    if exact is not None and (exact in held or not held):
        return exact, held.get(exact)
    rank = {h: n for n, h in enumerate(HOSTS)}
    known = sorted((x for x in low.values() if x in held), key=lambda x: (held[x] is None, rank.get(x.lower(), 99), x))
    if known:
        return known[0], held[known[0]]
    if exact is not None:
        return exact, None
    family = family_of(name)
    kin = sorted((x for x in low.values() if family is not None and family_of(x) == family and x.lower() != "job"),
                 key=lambda x: (rank.get(x.lower(), 99), x))
    return (kin[0], None) if kin else None


def matcher(label: str, value: str, written: str | None) -> str:
    """The PromQL matcher of this thing: with its port when the label writes one, whichever exporter it is."""
    from supagent.light import hosts
    from supagent.light.entities import PORT

    if hosts.is_server(label):                                # (0.21.0) one label writes a server in several ways, one for each program: never the one form that was seen first
        return hosts.matcher(label, [value])
    if written and not PORT.search(written):
        return f'{label}="{_quoted(written)}"'
    base = re.escape(PORT.sub("", written or value))
    return f'{label}=~"{"" if written else "(?i)"}{_quoted(base)}(:[0-9]+)?"'


def _quoted(v: str) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


def labels_of(metrics: Iterable[str]) -> dict[str, set[str]]:
    """{metric: its labels}, as learned."""
    from supagent.models import KObject

    out: dict[str, set[str]] = {}
    names = sorted(set(metrics))
    for i in range(0, len(names), 500):
        for metric, label in db.session.query(KObject.parent, KObject.name).filter(
                KObject.kind == "label", KObject.gone_at.is_(None), KObject.parent.in_(names[i:i + 500])):
            out.setdefault(metric, set()).add(label)
    return out


def holding(metrics: Iterable[str], where: dict[str, str]) -> dict[str, set[int]]:
    """{metric: the sources} that have the things asked among its own labels' values, as learned (a label read in part: it may). Two Prometheus
    have the same names of metrics, and not the same servers."""
    from supagent.light.entities import _number, bare
    from supagent.models import KObject

    from supagent.light import finder

    ix = finder.index()
    keys = {k: {v.strip().lower(), bare(v), *ix.writings(v)} for k, v in where.items()}      # (0.21.0) (under any of its writings, and all those of "srv-*")
    held = {k: {n for (how, n, _p) in places(k, v) if how == "label"} | {p[2] for w in keys[k] for p in ix.values.get(w, ()) if p[0] == "label"} for k, v in where.items()}
    labels = sorted({n for some in held.values() for n in some})
    if not labels:
        return {}

    found: dict[tuple[str, int], set[str]] = {}
    names = sorted(set(metrics))
    for i in range(0, len(names), 500):
        for metric, source, label, stats in db.session.query(KObject.parent, KObject.source_id, KObject.name, KObject.stats).filter(
                KObject.kind == "label", KObject.gone_at.is_(None), KObject.name.in_(labels), KObject.parent.in_(names[i:i + 500])):
            stats = stats or {}
            values = stats.get("values") or []
            part = stats.get("partial") or _number(stats.get("cardinality")) > len(values)
            for k, v in where.items():
                sure = finder.index().held_by(source, label, keys[k])
                if sure is not None:                           # (0.20.1) the data were asked which metrics hold it: a list that is cut says nothing more
                    if metric in sure:
                        found.setdefault((metric, source), set()).add(k)
                elif label in held[k] and (part or any(bare(x) in keys[k] for x in values)):
                    found.setdefault((metric, source), set()).add(k)
    out: dict[str, set[int]] = {}
    for (metric, source), ks in found.items():
        if len(ks) == len(where):
            out.setdefault(metric, set()).add(source)
    return out


class Asked:
    """The things a question names ({host: srv-3}), and how each metric, index or dataset writes them. Made once per question."""

    def __init__(self, where: dict[str, str]) -> None:
        self.where = dict(where)
        self.held = {k: places(k, v) for k, v in self.where.items()}
        self.labels: dict[str, set[str]] = {}

    def learn(self, metrics: Iterable[str]) -> None:
        """The labels of these metrics, read in one request."""
        todo = [m for m in metrics if m not in self.labels]
        got = labels_of(todo) if todo and self.where else {}
        self.labels.update({m: got.get(m, set()) for m in todo})

    def label(self, mine: Iterable[str], name: str) -> tuple[str | None, str | None]:
        """(the label of `mine` that holds the thing asked as `name`, the value as written there when it is known)."""
        held = {n: w for (how, n, _p), w in self.held[name].items() if how == "label"}
        return _best(name, mine, held) or (None, None)

    def field(self, mine: Iterable[str], name: str, *parents: str) -> tuple[str | None, str | None]:
        """The same for the fields of an index, or the columns of a dataset (no parent: whatever index they are of)."""
        here, held = {p.lower() for p in parents}, {}
        for (_how, n, p), w in self.held[name].items():
            if not here or p.lower() in here:
                held[n] = held.get(n) or w
        return _best(name, mine, held) or (None, None)

    def of_metric(self, metric: str, name: str) -> str | None:
        label, written = self.label(self.labels.get(metric) or (), name)
        return matcher(label, self.where[name], written) if label else None

    def expr(self, expr: str) -> tuple[str, dict[str, str]]:
        """(the PromQL limited to what was asked, what it could not be limited to). Each metric of it that has the label gets
        it: a panel that adds up every server then gives this server's part."""
        from supagent.light.cards import metric_names

        names = metric_names(expr)
        self.learn(names)
        written = {n for n in re.findall(r"([a-zA-Z_]\w*)\s*(?:=~|!~|!=|=)\s*[\"']", expr) if n != "__name__"}
        self.labels.update({m: written for m in names if not self.labels.get(m)})      # (not learned: the labels the query itself writes)
        found: dict[str, list[str]] = {}
        rest = dict(self.where)
        for k in self.where:
            for m in names:
                got = self.of_metric(m, k)
                if got:
                    found.setdefault(m, []).append(got)
                    rest.pop(k, None)
        if not found:
            return expr, rest

        def put(m: re.Match) -> str:
            braces, name = m.group("braces") or m.group("alone") or "{}", m.group("name") or ""
            if m.group("skip") or (not name and not m.group("alone")):
                return m.group(0)
            own = _NAMED.search(braces) if not name else None
            some = found.get(name or (own.group(1) if own else ""))
            if not some:
                return m.group(0)
            inner = braces[1:-1].strip().rstrip(",")
            return f"{name}{{{', '.join(([inner] if inner else []) + some)}}}"

        return _PART.sub(put, expr), rest

    def fields(self, names: Iterable[str], parents: Iterable[str] = ()) -> tuple[dict[str, str], list[str]]:
        """({field or column of `names`: the value as written there}, what it has no name for). `parents`: the indices."""
        names, out, missing = list(names), {}, []
        for k, v in self.where.items():
            real, written = self.field(names, k, *parents)
            if real:
                out[real] = written or v
            else:
                missing.append(k)
        return out, missing


def left(labels: dict[str, str], where: dict[str, str]) -> bool | None:
    """Whether a series is of the things asked, by its own labels; None: none of its labels can say it."""
    from supagent.light import hosts
    from supagent.light.entities import bare, family_of, plain_name

    said = None
    for k, v in where.items():
        mine = [y for x, y in labels.items() if plain_name(x) == plain_name(k)] or [
            y for x, y in labels.items() if family_of(k) is not None and family_of(x) == family_of(k)]
        if mine:
            if not any(bare(y) == bare(v) or hosts.is_server(k) and hosts.same(y, v) for y in mine):
                return False
            said = True
    return said


def index_fields(pattern: str) -> tuple[list[str], list[str]]:
    """(the known indices a pattern reads, their fields)."""
    from supagent.light.indices import known
    from supagent.models import KObject

    low = set(known().of(pattern))
    if not low:
        return [], []
    parents = [n for (n,) in db.session.query(KObject.name).filter(KObject.kind == "index", KObject.gone_at.is_(None)) if n.lower() in low]
    rows: list[Any] = db.session.query(KObject.name).filter(KObject.kind == "field", KObject.gone_at.is_(None), KObject.parent.in_(parents)).distinct().all()
    return parents, [n for (n,) in rows]
