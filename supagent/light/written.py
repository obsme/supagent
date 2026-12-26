"""(0.19.1) The names of a question, as the data write them: "new york" is NEW_YORK, "north sea" NORTH_SEA, "srv west 9" srv-west-9, "France" and "les commandes allemandes" FR and DE.

People write a name as they say it, and only its exact form was known. Read here once, before anything else: the figures, the follow-ups and the LLM then have one form only.
Nothing is guessed: the name must be there, whole, among the values that were learned."""
from __future__ import annotations

import functools
import re
from typing import Any

from supagent.knowledge.words import STOP, norm, singular, stem
from supagent.light import finder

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


@functools.lru_cache(maxsize=1)
def _countries() -> dict[str, str]:
    """{"germany", "allemagne": DE}: the names of the countries in English and in French, from a library that Superset has."""
    from babel import Locale

    out = {re.sub(r"[^a-z]+", " ", norm(name)).strip(): code for lang in ("en", "fr") for code, name in Locale(lang).territories.items() if len(code) == 2 and code.isalpha()}
    return {**{k: v for k, v in out.items() if len(k) > 3}, **_SAID}


def _joined(ix: Any) -> dict[str, str]:
    """{"newyork": the key of its values}: the names of several words, without what is between them."""
    got = getattr(ix, "written_as", None)
    if got is None or got[0] != len(ix.values):
        some: dict[str, str] = {}
        for k in ix.values:
            if len(k) <= 60 and (re.search(r"[^\W_][\W_]+[^\W_]", k) or re.search(r"[a-z]\d", k)):
                short = re.sub(r"[\W_]+", "", norm(k))
                if short not in some or " " in some[short]:    # (one that is a single word is found wherever it is written)
                    some[short] = k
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


def as_data(q: str, sources: set[int] | None = None) -> str:
    """The question with its names written as the data write them; the same one when none is there."""
    ix = finder.index()
    q = _THE_US.sub("the USA", q)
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

    from supagent.models import KObject

    ix, out = finder.index(), []
    for name in dict.fromkeys(m.group(0) for m in _IN_SHORT.finditer(q)):
        key = name.lower()
        if not (name.isupper() or "_" in name or re.search(r"\d", name)) or key in ix.values or key in ix.by_name:
            continue
        part = re.compile(rf"(?:^|[\W_]){re.escape(key)}(?:[\W_]|$)")
        some = {v for k in ix.values if len(k) > len(key) and key in k and not k.startswith(key + ".") and part.search(k) and (v := _value(ix, k, sources))}      # (a server without its domain is known)
        if some and not db.session.query(KObject.id).filter(db.func.lower(KObject.name) == key, KObject.gone_at.is_(None)).first():      # (a field, a label or a metric has this name)
            out.append((name, sorted(some, key=lambda v: (len(v), v))))
    return out


def _name(ix: Any, joined: dict[str, str], said: str, plain: list[str], sources: set[int] | None) -> str:
    key = joined.get("".join(plain))
    if key is None or key == said.lower() or " " in key:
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
