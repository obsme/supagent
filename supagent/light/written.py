"""(0.19.1) The names of a question, as the data write them: "new york" is NEW_YORK, "north sea" NORTH_SEA, "srv west 9" srv-west-9, "France" and "les commandes allemandes" FR and DE.

People write a name as they say it, and only its exact form was known. Read here once, before anything else: the figures, the follow-ups and the LLM then have one form only.
Nothing is guessed: the name must be there, whole, among the values that were learned."""
from __future__ import annotations

import functools
import os
import re
from typing import Any, Iterable

from supagent.knowledge.words import STOP, norm, singular, stem
from supagent.light import finder, hosts

MOST = 4                                                     # words of one name
_COUNTRY = {"country", "pay", "pays", "nation", "nationality", "ctry", "territory", "land", "iso"}
_ALSO = {"GB": ("GB", "UK", "GBR"), "US": ("US", "USA")}
_SAID = {"usa": "US", "etats unis": "US", "uk": "GB", "britain": "GB", "great britain": "GB", "england": "GB", "angleterre": "GB", "grande bretagne": "GB", "holland": "NL", "hollande": "NL", "pays bas": "NL"}
_OF_IT = {"french": "FR", "german": "DE", "italian": "IT", "spanish": "ES", "belgian": "BE", "dutch": "NL", "swiss": "CH", "british": "GB", "american": "US", "portuguese": "PT", "austrian": "AT", "irish": "IE",
          "japanese": "JP", "chinese": "CN", "canadian": "CA", "francai": "FR", "francaise": "FR", "allemand": "DE", "allemande": "DE", "italien": "IT", "italienne": "IT", "espagnol": "ES", "espagnole": "ES",
          "belge": "BE", "neerlandai": "NL", "neerlandaise": "NL", "suisse": "CH", "britannique": "GB", "anglai": "GB", "anglaise": "GB", "americain": "US", "americaine": "US", "portugai": "PT", "portugaise": "PT"}
_REGIONS = {"europe": "emea", "asia": "apac", "asie": "apac", "america": "amer", "americas": "amer", "amerique": "amer", "ameriques": "amer"}
_THE_US = re.compile(r"\bthe (?:u\.s\.(?:a\.)?|us\b)(?!\w)", re.I)      # a word of every question ("show us"), except here
_IN_LANGUAGE = re.compile(r"\b(?:in|en|speak|parle\w*)\s+$", re.I)


# (0.21.0) how people type in a chat
_HELLO = re.compile(r"^\W*(?:(?:hello|hi|hey|hiya|coucou|salut|bonjour|bonsoir|yo|good (?:morning|afternoon|evening))\b(?:\s+(?:all|team|there|everyone|a tous|\u00e0 tous|tout le monde))?[\s,!.:;-]+)+(?=\w)", re.I)
_BYE = re.compile(r"(?:[\s,;:.!-]+(?:(?:et\s+)?[c\u00e7]a (?:donne|dit) quoi|c['\u2019]est combien|stp|svp|s['\u2019]il (?:te|vous) pla[i\u00ee]t|please|pls|plz|thanks|thank you|thx|merci(?: d['\u2019]avance| beaucoup)?|cheers))+(?=[?.!\s]*$)", re.I)
_RIGHT_NOW = re.compile(r"\b(?:l[a\u00e0]\W+)?(?:tout de suite|maintenant tout de suite)\b|\bl[a\u00e0] maintenant\b|\ben ce moment m[e\u00ea]me\b|(?<=[\s,])l[a\u00e0](?=\s*[?!.]*$)", re.I)
_SHORT = {"xfer": "transfer", "xfers": "transfers", "pct": "percentage", "nb": "nombre", "nbre": "nombre", "msg": "message", "msgs": "messages", "reqs": "requests", "svc": "service", "svcs": "services", "yday": "yesterday", "yest": "yesterday",
          "ajd": "aujourd'hui", "auj": "aujourd'hui", "aujd": "aujourd'hui", "pb": "probl\u00e8me", "pbs": "probl\u00e8mes", "conso": "utilisation", "serv": "serveur", "errs": "errors", "appli": "application", "applis": "applications", "dispo": "disponible"}
_A_SHORT = re.compile(rf"(?<![\w.:/=-])(?:{'|'.join(_SHORT)})(?![\w.:/=-])", re.I)


_SIGNS = ({">": "more than", ">=": "at least", "<": "less than", "<=": "at most"}, {">": "plus de", ">=": "au moins", "<": "moins de", "<=": "au plus"})
_SIGN = re.compile(r"([^\s<>=]+)\s*(>=|<=|>|<)\s*(?=\d)")      # "jobs > 10min", "cpu>80%": the name of a field before it is a condition as it is typed (light.stated)


_DASH = re.compile(r"(?<=\w)[\u2010-\u2013\u2212](?=\w)")
_LABEL_APART = re.compile(r"(?<![\w.:/@+-])([A-Za-z]) ?([+\u2010-\u2013\u2212-]) ?(\d{1,3})(?![\w:/%]|\.\d)")


def one_dash(q: str) -> str:
    """(0.22.1) D\u20131 and D\u22121, as a phone or a text processor writes them: D-1. "D - 1" too, when the data have this value."""
    ix = finder.index()

    def label(m: re.Match[str]) -> str:
        whole = f"{m.group(1)}{'+' if m.group(2) == '+' else '-'}{m.group(3)}"
        return whole if " " not in m.group(0) or whole.lower() in ix.values else m.group(0)
    return _DASH.sub("-", _LABEL_APART.sub(label, q))


def typed_in_a_chat(q: str) -> str:
    """(0.21.0) The question without "coucou" and "ca donne quoi", its short words in full ("xfers", "nb de runs", "pct"): nobody has to answer a greeting, and "not answered: coucou" was said. A short
    word that the data have (an index named xfers) stays as it is."""
    from supagent.light.say import is_french

    out = _HELLO.sub("", one_dash(q or ""), count=1)
    out = _BYE.sub("", out)
    out = _RIGHT_NOW.sub("maintenant", out)
    ix, french = finder.index(), is_french(q)
    out = _SIGN.sub(lambda m: m.group(0) if m.group(1).lower() in ix.by_name or re.search(r"[_@.]", m.group(1)) else f"{m.group(1)} {_SIGNS[int(french)][m.group(2)]} ", out)

    def whole(m: re.Match[str]) -> str:
        w = m.group(0)
        if w.isupper() or w.lower() in ix.values or stem(w.lower()) in ix.in_name:
            return w
        return "number" if _SHORT[w.lower()] == "nombre" and not french else _SHORT[w.lower()]
    out = _A_SHORT.sub(whole, out)
    return out if re.search(r"\w", out) else q


@functools.lru_cache(maxsize=1)
def _countries() -> dict[str, str]:
    """{"germany", "allemagne": DE}: the names of the countries in English and in French, from a library that Superset has."""
    from babel import Locale

    out = {re.sub(r"[^a-z]+", " ", norm(name)).strip(): code for lang in ("en", "fr") for code, name in Locale(lang).territories.items() if len(code) == 2 and code.isalpha()}
    return {**{k: v for k, v in out.items() if len(k) > 3}, **_SAID}


def _joined(ix: Any) -> dict[str, list[str]]:
    """{"newyork": the keys of its values}: the names of several words, without what is between them."""
    got = getattr(ix, "written_as", None)
    if got is None or got[0] != len(ix.values):
        some: dict[str, list[str]] = {}
        for k in ix.values:
            if len(k) <= 60 and (re.search(r"[^\W_][\W_]+[^\W_]", k) or re.search(r"[a-z]\d", k)):
                short = re.sub(r"[\W_]+", "", norm(k))
                some.setdefault(short, []).append(k)
        ix.written_as = got = (len(ix.values), some)
    return got[1]


def _value(ix: Any, key: str, sources: set[int] | None, country: bool = False) -> str:
    """This value as the data write it, in a source this person reads; "": none has it."""
    some = [p[4] for p in ix.values.get(key, ()) if (sources is None or p[1] in sources) and (not country or set(finder.name_tokens(p[2])) & _COUNTRY)]
    return max(sorted(set(some)), key=some.count) if some else ""


def _plain(ix: Any, w: str) -> bool:
    """A word of every question, or of what is measured ("daily sales", "payment failed"): it makes no name by itself."""
    s = stem(w)
    return w in STOP or len(w) < 2 or s in finder.ASKING or s in finder.EVERYDAY or s in finder.STATE_WORDS or s in ix.index_words or s in ix.subjects or w in ("daily", "weekly", "monthly", "night", "end", "start", "of")


_MACHINES = r"(?:servers?|hosts?|machines?|nodes?|boxes|vms?|serveurs?|h[o\u00f4]tes?|noeuds?)"
_WHOLE = r"(?![\w*:/@-]|\.\w)"                                  # (0.21.0) "the server srv-lon-1" names one: its "srv" is no group
_A_GROUP = (re.compile(rf"(?<![\w.@/*:-])(?P<said>(?P<tok>[a-z][a-z0-9]{{1,14}})[- ](?P<what>{_MACHINES})){_WHOLE}", re.I),
            re.compile(rf"\b(?P<said>(?P<what>{_MACHINES})(?P<of> (?:of|in|at|from|on|de|du|des|d'|\u00e0|a|sur|chez))?(?: the| la| le)? (?P<tok>[a-z][a-z0-9]{{1,14}})){_WHOLE}", re.I))
_ALL_OF = re.compile(rf"\b(?:(?:all|every|each|tous|toutes|chaque)(?: (?:the|of|les|des))*(?: {_MACHINES})? |{_MACHINES} |(?=[\w-]+ {_MACHINES}{_WHOLE}))(?P<tok>[a-z][a-z0-9]*(?:[-_][a-z0-9]+)+)(?![\w.*:-])", re.I)
_REGEX = re.compile(rf"(?<![\w/\\])\^?{hosts.PIECE}+\$?(?:\|\^?{hosts.PIECE}+\$?)*(?![\w*])")
_IN_A_CONDITION = re.compile(r"(?:=~?|!~|~|\blike)\s*[\"'(^]*$", re.I)
_CLAIMED = re.compile(r"^\^?[A-Za-z]{2,}(?=.*[-_.])(?=.*(?:\\[dw]|\[(?!\d+[smhdwy]\])|\(.*\|))")      # letters, a separator, and a sign that only an expression has
_ON_A_FIELD = re.compile(r"(?P<field>[\w.@]+)\s*(?:=~?|!=|!~|~|\blike)\s*[\"'(^]*$", re.I)
_NESTED = re.compile(r"(?<![\w/\\])\^?[A-Za-z][\w.-]*[-_.]\((?=[^\s)]*(?:\\[dw]|[\[*(]))\S*")      # srv-(lon-.*|par-0[1-3]): a choice that holds other signs
FEW = 6                                                        # names that the LLM is shown
MOST_NAMES = 100                                               # names that one question can ask, one line for each


def _group(ix: Any, tok: str, sources: set[int] | None, sure: bool = True) -> str:
    """(0.21.0) "The lon servers", "the servers in London": *-lon-*, when some of the servers here have this piece in their name, and not all of them. "": it says nothing of a name."""
    from supagent.light import resources

    low = norm(tok)
    if low in STOP or stem(low) in finder.ASKING | finder.EVERYDAY or len(ix.servers) < 2 or low in resources.WORDS or stem(low) in resources.WORDS:
        return ""                                              # ("server load", where some are named load-1: what is measured)
    if not sure and (stem(low) in ix.in_name or stem(low) in ix.in_text):
        return ""                                              # ("server batch jobs", "the job server": what the data say; "web servers" and "the servers of web" are a group)
    known = (stem(low) in ix.in_name or stem(low) in ix.in_text) and low not in ix.values      # (the value of a field, SITE = LONDON, can be a town)
    names = {short: {x for x in re.split(r"[-_.]", " ".join(ways)) for x in x.split()} for short, ways in ix.servers.items()}
    piece, mine = low, {short for short, some in names.items() if low in some}
    if len(mine) < 2 and not known and len(near := {x for some in names.values() for x in some if 3 <= len(x) < len(low) and x.isalpha() and low.startswith(x)}) == 1:
        piece = next(iter(near))                               # (London: lon; never a word that the data have: "partner servers")
        mine |= {short for short, some in names.items() if piece in some}
    theirs = {p[1] for short in mine for w in ix.servers[short] for p in ix.values.get(w, ()) if p[0] == "label"}
    if len(mine) < 2 or len(mine) == len(names) or any(p[0] == "label" and p[1] in theirs for p in ix.values.get(low, ())):
        return ""                                              # (a region that the metrics of these servers know limits them by itself)
    alone = re.sub(r"[^-_.]*$", "", os.path.commonprefix(sorted(mine)))
    for stars in dict.fromkeys(x for x in (f"{alone}*" if piece in re.split(r"[-_.]", alone) else "", f"{piece}*", f"*-{piece}-*", f"*{piece}*") if x):
        rx = hosts.like(stars)
        got = {short for short, ways in ix.servers.items() if rx.fullmatch(short) or any(rx.fullmatch(w) for w in ways)}
        if mine <= got and all(any(re.sub(r"\d+$", "", x).endswith(piece) for x in names[short]) for short in got - mine):      # (orapar1 is in Paris too; partner-1 is not)
            return stars if ix.servers_like(stars, sources) else ""
    return ""


def _as_names(ix: Any, said: str, sources: set[int] | None, between: str) -> str:
    """(0.21.0) A regular expression as the servers it matches: with stars when they say the same, else name by name (of the sources that this person may query). Itself: no server is
    written so."""
    text = said.rstrip(".") if not said.endswith("\\.") else said
    read = hosts.regex(text)
    if read is None:
        return said
    rx, ways = read

    def those(rule: re.Pattern[str]) -> set[str]:
        return {short for short, its in ix.servers.items() if rule.fullmatch(short) or any(rule.fullmatch(w) for w in its)}

    if not (got := those(rx)):
        if not re.match(r"\^?[A-Za-z]", text) or not (_CLAIMED.match(text) or all(w.lower() in ix.values for w in ways)):
            return said
        its = {v: [p[4] for p in found if sources is None or p[1] in sources] for v, found in ix.values.items() if rx.fullmatch(v)}      # POOL_0[0-2], LOAD_(A|B): no server, other names of the data
        names = [w[0] for _v, w in sorted(its.items()) if w]
        return between.join(dict.fromkeys(names)) + said[len(text):] if 0 < len(names) <= MOST_NAMES else said
    kept = {w: its for w in ways if (its := those(hosts.like(w)))}
    if set().union(*kept.values()) != got or len(kept) > MOST_NAMES:
        open_ = [n for n in sorted(got) if any(hosts.is_server(p[2]) and (sources is None or p[1] in sources) for w in ix.servers[n] for p in ix.values.get(w, ()))]
        kept = {} if len(open_) > MOST_NAMES else dict.fromkeys(open_ or kept, got)
    return between.join(kept) + said[len(text):] if kept else said


def one_of_many(q: str, names: Iterable[str]) -> str:
    """(0.21.0) A long list of names as its first one, for the choice of the source and for the LLM: 14 servers weighed more than "failed runs", and the incidents were read. The code puts the
    others back (agent._each_named). A list of six is left as it is."""
    some = sorted({str(n) for n in names if str(n)}, key=len, reverse=True)
    if len(some) <= FEW:
        return q
    one = "(?:" + "|".join(re.escape(n) for n in some) + r")(?![\w-])"
    return re.sub(rf"(?<![\w-])({one})(?:(?:\s*,\s*(?:and\s+|et\s+)?|\s+(?:and|et)\s+|\s*\|\s*){one}){{{FEW},}}", lambda m: m.group(1), q, flags=re.I)


def one_by_one(q: str) -> str:
    """The question without its groups of servers (srv-lon-00*): what is left names one thing at a time."""
    return finder._STARS.sub(lambda m: " " if finder.index().servers_like(m.group(0)) else m.group(0), q) if "*" in q else q


def unread(q: str) -> tuple[str, int, str]:
    """(0.21.0) (an expression for names that `groups` left as it is, how many names it is of, the same with stars): 0, nothing is written so; more than MOST_NAMES, too many to ask by name;
    -1, a form that is not understood. ("", 0, ""): there is none, or it is a condition on another field, that the form checks."""
    ix = finder.index()

    def of_a_metric(text: str) -> bool:
        first = re.split(r"[\\\[(*.]", text.lstrip("^"))[0].lower()
        return any(n.startswith(first) for n in ix.by_name)

    for m in _NESTED.finditer(q):
        if not of_a_metric(m.group(0)):
            return m.group(0).rstrip("?.,;"), -1, ""
    for m in _REGEX.finditer(q):
        text = m.group(0).rstrip(".")
        on = _ON_A_FIELD.search(q[:m.start()])
        if not _CLAIMED.match(text) or on and not hosts.is_server(on["field"]) or (read := hosts.regex(text)) is None:
            continue
        rx, ways = read
        n = sum(1 for short, its in ix.servers.items() if rx.fullmatch(short) or any(rx.fullmatch(w) for w in its)) or sum(1 for v in ix.values if rx.fullmatch(v))
        if n or not of_a_metric(text):
            return text, n, ", ".join(ways) if len(ways) <= 12 and any("*" in w for w in ways) else re.split(r"[\\\[(*]", text.lstrip("^"))[0] + "*"
    return "", 0, ""


def groups(q: str, sources: set[int] | None = None) -> str:
    """(0.21.0) Several servers by a piece of their name: "lon servers all up?" is "servers srv-lon-* all up?", and a regular expression (srv-lon-.*) is written with stars."""
    ix = finder.index()
    q = _REGEX.sub(lambda m: _as_names(ix, m.group(0), sources, "|" if _IN_A_CONDITION.search(q[:m.start()]) else ", "), q)
    if "*" in q:
        return q
    for m in _ALL_OF.finditer(q):                              # "all srv-lon", "the srv-lon servers": the ones whose names begin so
        low = m.group("tok").lower()
        some = [short for short, ways in ix.servers.items() if short not in (low,) and any(w.startswith(low) and w[len(low):len(low) + 1] in "-_." for w in (short, *ways))]
        if len(some) > 1 and low not in ix.servers and low not in ix.values and ix.servers_like(f"{low}*", sources):
            return f"{q[:m.start('tok')]}{m.group('tok')}*{q[m.end('tok'):]}"
    for rx in _A_GROUP:
        for m in rx.finditer(q):
            if stars := _group(ix, m.group("tok"), sources, bool(m.groupdict().get("of")) if rx is _A_GROUP[1] else m.group("what").lower().endswith("s")):
                return f"{q[:m.start('said')]}{m.group('what')} {stars}{q[m.end('said'):]}"
    return q


_NO_FIRST = re.compile(r"^\W*(?P<no>non|no|nope|nan)\s+(?P<rest>(?P<w>[\w.:/-]+).*)$", re.I | re.S)
_AFTER_NO = frozenset("i je la le les l the on sur in en for pour hier yesterday last this cette ce ces today aujourd only seulement just plutot rather by par".split())


def no_first(q: str) -> str:
    """(0.21.0) "non la semaine derni\u00e8re", "no ORDERS.IN": a correction of the question before, typed without its comma. "no jobs today?" is a question."""
    m = _NO_FIRST.match(q)
    if m is None or norm(m.group("w")) not in _AFTER_NO and not finder.index().places(m.group("w")):
        return q
    return f"{m.group('no')}, {m.group('rest')}"


_GOES_ON = re.compile(r"^(?:rather\s+|plut[o\u00f4]t\s+)?(?:only|just|by|per|for|of|in|on|with(?:out)?|each|sort(?:ed)?|split|group(?:ed)?|show|seulement|uniquement|juste|par|pour|dans|sur|sans|avec|tri\w*|montre\w*)\b", re.I)


def goes_on(rest: str) -> bool:
    """(0.22.0) What follows "no, " changes the question before (only X, by host, for Y), and is no other question."""
    return _GOES_ON.match(rest.strip()) is not None and len(rest.split()) <= 6


def as_data(q: str, sources: set[int] | None = None) -> str:
    """The question with its names written as the data write them; the same one when none is there."""
    ix = finder.index()
    q = _THE_US.sub("the USA", q)
    q = groups(q, sources) if getattr(ix, "servers", None) else q
    if not ix.values:
        return q
    joined, words = _joined(ix), list(re.finditer(r"[^\W_]+", q))
    out, at, n = [], 0, 0
    while n < len(words):
        end, put = n, ""
        for m in range(min(MOST, len(words) - n), 0, -1):
            run = words[n:n + m]
            if any(q[a.end():b.start()] not in (" ", "-") for a, b in zip(run, run[1:])) or q[run[0].start() - 1:run[0].start()] in ("_", "=", ".", "/", "{") or q[run[-1].end():run[-1].end() + 1] in ("_", "=", "/", "{"):
                continue
            said, plain = q[run[0].start():run[-1].end()], [norm(x.group(0)) for x in run]
            put = _name(ix, joined, said, plain, sources) if m > 1 else ""
            put = put or _place(ix, q, words, n, m, plain, sources)
            if put:
                end = n + m
                break
        if put and put != said:
            start = words[n].start()
            before = q[at:start]
            if (short := re.search(r"\b([dl])['\u2019]$", before, re.I)):      # "d'allemagne": de DE
                before = before[:short.start()] + ("de " if short.group(1).lower() == "d" else "")
            out += [before, put]
            at = words[end - 1].end()
        n = max(end, n + 1)
    return "".join([*out, q[at:]]) if out else q


_IN_SHORT = re.compile(r"(?<![\w./{=-])[A-Za-z][A-Za-z0-9]*(?:[_-][A-Za-z0-9]+)+(?![\w./}=-])")


def in_short(q: str, sources: set[int] | None = None) -> list[tuple[str, list[str]]]:
    """[(DAILY_PNL, [DAILY_PNL_OFFICIAL])]: the names of the question that are only a part of a name of the data, with those that have it, the shortest first. Whole parts only."""
    from superset import db

    from supagent.light import hosts
    from supagent.models import KObject

    ix, out = finder.index(), []
    for name in dict.fromkeys(m.group(0) for m in _IN_SHORT.finditer(q)):
        key = name.lower()
        if not (name.isupper() or "_" in name or re.search(r"\d", name)) or key in ix.values or key in ix.by_name:
            continue
        part = re.compile(rf"(?:^|[\W_]){re.escape(key)}(?:[\W_]|$)")
        some = {v for k in ix.values if len(k) > len(key) and key in k and not k.startswith(key + ".") and part.search(k) and (v := _value(ix, k, sources))}      # (a server without its domain is known)
        if some and not db.session.query(KObject.id).filter(db.func.lower(KObject.name) == key, KObject.gone_at.is_(None)).first():      # (a field, a label or a metric has this name)
            one: list[str] = []                                # (0.21.0) srv-3, SRV-3.example.com and srv-3:9100 are one name
            for v in sorted(some, key=lambda v: (len(v), v)):
                if not (any(hosts.is_server(p[2]) for p in ix.values.get(v.lower(), ())) and any(hosts.same(v, x) for x in one)):
                    one.append(v)
            out.append((name, one))
    return out


_SIGNED = re.compile(r"[A-Za-z][+-]\d{1,3}")                    # D-1, T+2: the sign says which day


def _form(name: str) -> str:
    return re.sub(r"[\s_-]+", "-", norm(name))


def _one_of(some: list[str], said: str) -> str:
    """(0.22.1) The name that is meant, of those with the same letters and digits. Only what is between the words may differ: a space, a dash, an underscore. Seen: D-1 was read as D+1, the first
    of the two that had been learned. Another sign, or two names that are as near: none."""
    some = [k for k in some if "+" not in k] if "-" in said else some
    some = [k for k in some if _form(k) == _form(said)] or some
    some = [k for k in some if " " not in k]                   # (one that is a single word is found wherever it is written)
    return some[0] if len({_form(k) for k in some}) == 1 else ""


def _name(ix: Any, joined: dict[str, list[str]], said: str, plain: list[str], sources: set[int] | None) -> str:
    if (some := joined.get("".join(plain))) is None or _SIGNED.fullmatch(said) or " " not in said and said.lower() in ix.values:      # (typed as the data write it)
        return ""
    if not (key := _one_of(some, said)):
        return ""
    if not any(re.search(r"\d", w) for w in plain) and any(_plain(ix, w) for w in plain) and all(_plain(ix, w) or w in ix.values for w in plain):
        return ""                                              # ("the SHOP reports": the reports of SHOP, not what is called SHOP_REPORT)
    return _value(ix, key, sources)


def _place(ix: Any, q: str, words: list[re.Match[str]], n: int, m: int, plain: list[str], sources: set[int] | None) -> str:
    """The code of a country, when a field of countries holds it; the region a continent is called by."""
    name = " ".join(plain)
    if name in ix.values and _value(ix, name, sources):
        return ""                                              # (the data have the name itself)
    code = _countries().get(name, "")
    if not code and m == 1 and (of := _OF_IT.get(singular(plain[0]) if plain[0] not in _OF_IT else plain[0])) and _IN_LANGUAGE.search(q[:words[n].start()]) is None:
        beside = [norm(w.group(0)) for w in words[max(0, n - 1):n] + words[n + 1:n + 2]]
        code = of if any(stem(w) in ix.index_words | ix.subjects or finder.others(stem(w)) & ix.index_words for w in beside) else ""      # ("german orders")
    if code:
        return next((v for x in _ALSO.get(code, (code,)) if (v := _value(ix, x.lower(), sources, True))), "")
    return _value(ix, _REGIONS[name], sources) if name in _REGIONS else ""
