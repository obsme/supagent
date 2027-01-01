"""(0.21.0) One server, however it is written: srv-3, SRV-3, srv-3.example.com, srv-3.example.com:9100. A company writes the same machine in several ways, often inside one label or
one index, and a person types the one they know. The one place that says how a server is looked for, for the metrics (PromQL), the indices (SQL), the charts and Kibana: before, one
written form was kept for each label, and a metric that writes the other one had "no data", or half of the records were counted without a word.

Two machines with one name (app-1.paris, app-1.london) stay two: the person is asked which one.

"srv-lon-*" is a name too: all the servers that are written so, with a star or as a regular expression (srv-lon-.*, srv-lon-\\d+). "The lon servers" is read as it (light.written)."""
from __future__ import annotations

import re
from typing import Any, Iterable

_REST = "([.][a-z0-9.-]+)?"                                    # a domain, that may be written


def is_server(name: str) -> bool:
    """A label or a field that holds the names of the servers: by its own name (host, instance, EXEC_HOST), or because the map says so."""
    from supagent.light import entities as E

    family = E.family_of(name)
    if family is not None:
        return family[1] == "Servers"
    low, at = str(name or "").lower(), E.ready_atlas()
    return at is not None and low in at.server_names


def among(names: Iterable[str]) -> list[str]:
    """(0.22.0) Those of these labels or fields that hold servers, the plain ones first: instance, then EXEC_HOST, then the host of one step of a job. One place says it: seen, a fixed list of names did
    not have EXEC_HOST, and "the cpu of srv-lon-*" was the one of every server."""
    from supagent.light.reading import HOSTS

    rank = {h: n for n, h in enumerate(HOSTS)}
    return sorted((x for x in names if is_server(x)), key=lambda x: (rank.get(x.lower(), len(rank)), x.count(".")))


def parts(value: Any) -> tuple[str, str]:
    """(its name, its domain or "") of a server, without its port. An address (10.0.0.1) is a name."""
    from supagent.light.entities import DOMAIN, PORT

    v = PORT.sub("", str(value or "").strip())
    if several(v):
        return v, ""
    m = DOMAIN.match(v.lower())
    return (v[:len(m.group(1))], v[len(m.group(1)) + 1:]) if m and not m.group(1).isdigit() else (v, "")


_ANY = re.compile(r"\.\*|\.\+|\\d[+*]?|\[0-9\][+*]?|\*+")


def several(value: Any) -> bool:
    """"srv-lon-*": every server that is written so."""
    return "*" in str(value)


def with_stars(text: str) -> str:
    """srv-lon-.*, srv-lon-\\d+ and ^srv-lon-.*$ as srv-lon-*: one way to write several servers."""
    return re.sub(r"\*+", "*", _ANY.sub("*", str(text).strip().strip("^$")))


def like(value: Any) -> re.Pattern[str]:
    """What a name with stars is, whole, without the port."""
    return re.compile(".*".join(re.escape(x) for x in with_stars(value).lower().split("*")) + r"(?:\..*)?")


_TIMES = r"(?:[*+]|\?(?=[\w\\.(\[-])|\{\d{1,3}(?:,\d{0,3})?\})"      # (a "?" at the end is the question's)
_ALT = r"(?:[\w-]|\\?\.(?![*+]))+"
PIECE = rf"(?:\\[dw]{_TIMES}?|\.(?:[*+]|\{{\d{{1,3}}(?:,\d{{0,3}})?\}})|\*|\[[\w-]{{2,40}}\]{_TIMES}?|\((?:\?:)?{_ALT}(?:\|{_ALT})+\)|\\[.-]|[\w.-])"
_PIECES = re.compile(PIECE)


def _letters(some: str) -> list[str]:
    """[1-3a] letter by letter; ["*"] for any digit or any letter."""
    out: list[str] = []
    for m in re.finditer(r"(\w)-(\w)|([\w-])", some):
        out += [chr(n) for n in range(ord(m[1]), min(ord(m[2]), ord(m[1]) + 40) + 1)] if m[1] else [m[3]]
    return ["*"] if len(set(out)) > 9 else list(dict.fromkeys(out))


def regex(text: str) -> tuple[re.Pattern[str], list[str]] | None:
    """(0.21.0) A server name written as a regular expression, srv-(lon|par)-0[1-3]: (what it matches: a whole name, with or without its domain; the same with stars only, one for each
    choice). None: it is a plain name, or has more open ends than a name needs."""
    rules, ways, marks, open_ends = [], [], False, 0
    for one in re.split(r"\|(?![^(]*\))", text):
        rule, out = "", [""]
        for m in _PIECES.finditer(one.strip("^$")):
            x = m.group(0)
            some = [x.removeprefix("\\")] if re.fullmatch(r"\\?[\w.-]", x) and x not in ("\\d", "\\w") else None
            if some is None:
                marks = True
                many = x[-1] in "*+?}"
                some = [w.replace("\\", "") for w in re.sub(r"^\((?:\?:)?|\)$", "", x).split("|")] if x[0] == "(" else ["*"] if many or x[0] != "[" else _letters(x[1:-1])
                open_ends += x[-1] in "*+}"
                rule += ".*" if x == "*" else f"(?:{'|'.join(re.escape(w.lower()) for w in some)})" if x[0] == "(" else x.lower()
            else:
                rule += re.escape(some[0].lower())
            out = [f"{a}{b}" for a in out for b in (some if len(out) * len(some) <= 60 else ["*"])]
        rules.append(rule)
        ways += out
        marks = marks or len(rules) > 1
    if not marks or open_ends > 4 or len(ways) > 200:
        return None
    return re.compile(rf"(?:{'|'.join(rules)})(?:\..*)?"), list(dict.fromkeys(re.sub(r"\*+", "*", w) for w in ways))


def twins(value: Any) -> list[str]:
    """The machines that a name without its domain can be, when there are several: app-1.london, app-1.paris. []: one only, or none is known."""
    from supagent.light import entities as E

    name, domain = parts(value)
    return [] if domain else sorted(E.twins().get(name.lower(), ()))


def _alone(name: str, domain: str = "") -> bool:
    """Whether this name without a domain is one machine: "srv-3", in a source that writes no domain, is srv-3.example.com then. With the `domain` that was typed: whether it is
    that one (srv-3.other.example is another machine, that nothing here writes)."""
    from supagent.light import entities as E

    low = name.lower()
    known = E.twins().get(low) or {full for full in (E.fulls().get(low),) if full}
    return len(known) < 2 and (not domain or not known or known == {f"{low}.{domain.lower()}"})


def same(a: Any, b: Any) -> bool:
    """Whether two writings are of one server."""
    (x, d), (y, e) = parts(a), parts(b)
    if several(x) != several(y):
        return like(x if several(x) else y).fullmatch((".".join(filter(None, (y, e) if several(x) else (x, d)))).lower()) is not None
    return x.lower() == y.lower() and (d.lower() == e.lower() or (not d or not e) and _alone(x, d or e))


def pattern(values: Iterable[Any]) -> str:
    """The regular expression (RE2) of these servers, for a label."""
    out = []
    for name, domain in map(parts, values):
        own = ".*".join(re.escape(x) for x in name.split("*"))
        full = "[.]" + re.escape(domain) if domain else ""
        out.append(f"{own}({full})?" if domain and _alone(name, domain) else own + full if domain else own if re.fullmatch(r"[\d.]+", name) else own + _REST)
    return f"(?i:{'|'.join(out)})(:[0-9]+)?"


def matcher(label: str, values: Iterable[Any], op: str = "=") -> str:
    """The PromQL condition on a label that holds servers."""
    return f'{label}{"=~" if op == "=" else "!~"}"{_quoted(pattern(values))}"'


def _quoted(v: str) -> str:
    return v.replace("\\", "\\\\").replace('"', '\\"')


def _like(ident: str, start: str, more: bool, ilike: bool = True) -> str:
    esc = re.search(r"[%_\\]", start) is not None
    text = (re.sub(r"([%_\\])", r"\\\1", start) if esc else start).replace("*", "%")
    text = (text if ilike else text.lower()).replace("'", "''") + ("%" if more else "")
    return (f"{ident} ILIKE '{text}'" if ilike else f"LOWER({ident}) LIKE '{text}'") + (" ESCAPE '\\'" if esc else "")


def condition(ident: str, values: Iterable[Any], op: str = "=", ilike: bool = True) -> str:
    """The SQL condition on a field that holds servers: what osagg asks as one exact name and the beginnings of a name, which costs no more than an equality. `ilike`: the database
    of a chart may not know it, and the small letters are compared."""
    some: list[tuple[str, bool]] = []
    for name, domain in map(parts, values):
        full = f"{name}.{domain}" if domain else name
        if name.endswith("*"):                                 # (whatever follows, a domain and a port too)
            some.append((name, False))
            continue
        some += [(full, False), (full + ":", True)]
        if domain and _alone(name, domain):
            some += [(name, False), (name + ":", True)]
        elif not domain and not re.fullmatch(r"[\d.]+", name):
            some.append((name + ".", True))
    said = "(" + " OR ".join(_like(ident, *x, ilike) for x in dict.fromkeys(some)) + ")"
    return said if op == "=" else f"NOT {said}"


def query(fields: list[str], value: Any) -> dict[str, Any]:
    """The same as a query of OpenSearch, for the panels of Kibana and of Grafana: the name whole, or before a domain or a port."""
    name, domain = parts(value)
    if several(name):
        return {"bool": {"minimum_should_match": 1, "should": [{"wildcard": {f: {"value": v, "case_insensitive": True}}} for v in ([name] if name.endswith("*") else [name, f"{name}:*", f"{name}.*"]) for f in fields]}}
    whole = [f"{name}.{domain}" if domain else name] + ([name] if domain and _alone(name, domain) else [])
    ends = [f"{w}:" for w in whole] + ([f"{name}."] if not domain and not re.fullmatch(r"[\d.]+", name) else [])
    return {"bool": {"minimum_should_match": 1, "should": [
        *({"multi_match": {"query": w, "type": "phrase", "lenient": True, "fields": fields}} for w in dict.fromkeys((str(value), *whole))),
        *({"term": {f: {"value": w, "case_insensitive": True}}} for w in whole for f in fields),
        *({"prefix": {f: {"value": e, "case_insensitive": True}}} for e in ends for f in fields)]}}


def written_in_ways(values: Iterable[Any]) -> bool:
    """Whether a list of names holds one server under two writings: they are added up when the figure is by server."""
    seen: dict[str, str] = {}
    for v in values:
        s = str(v)
        if seen.setdefault(key(s), s) != s:
            return True
    return False


def key(value: Any) -> str:
    """One word for one server, whatever its writing."""
    from supagent.light.entities import bare

    return bare(str(value))


def one_name(ident: str) -> str:
    """The SQL of a server's name without its domain and its port, in small letters: osagg groups by the field, and the writings of one server are added up."""
    return f"regexp_replace(LOWER({ident}), '^([a-z0-9_-]*[a-z][a-z0-9_-]*)[.:].*$', '\\1')"
