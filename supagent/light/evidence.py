"""How sure the map is of what it says, and why (0.14.0).

Two things can be wrong on a map made by code: that a label or a field holds the same things as another one (`host` of the web
logs: the servers, or the visitors' computers?), and that two kinds go together. Neither is asked of an LLM, and no pair of
values is stored for somebody to review. Each is judged on proofs that do not depend on each other: the names in common, the
documents and the series that hold both, the panels that use both, the pages that name both. Two sorts of proof are worth more
than a hundred metrics of one exporter. The answer is a word and its reason, the same one on the map, in the chat, in the
documentation and for other programs: "sure" (several sorts of proof agree), "likely" (one does), "to confirm" (a name only)."""

from __future__ import annotations

import logging
import re
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from superset import db

log = logging.getLogger(__name__)
SURE, LIKELY, WEAK, HAND = "sure", "likely", "weak", "hand"          # (0.16.0) hand: a person said it (edits.py)
RANK = {HAND: 0, SURE: 0, LIKELY: 1, WEAK: 2}
WORDS = {HAND: ("said by hand", "dit à la main"), SURE: ("sure", "sûr"), LIKELY: ("likely", "probable"), WEAK: ("to confirm", "à confirmer")}
# values that say nothing: two lists that share them share no thing
GENERIC = frozenset("""unknown none null nil n/a na nan undefined default other others all any total test true false yes no empty misc
localhost missing - -- ? * unset not_set notset inconnu autre autres aucun""".split())
DATED = re.compile(r"(?:[-_.](?:\d[\d.\-_]*|\*))+$|\*$")          # logs-shop-2026.09.24, logs-shop-*: one index
PRECISE = re.compile(r"\d|[a-z0-9][_./:-][a-z0-9]", re.I)          # srv-3, POOL_7: a name; "payments" is a word of any text
TOKEN = re.compile(r"[A-Za-z0-9][\w.:/@-]*[A-Za-z0-9]")
ORDER = {n: i for i, n in enumerate(("server", "node", "instance", "host", "hostname", "application", "app", "service", "job", "job_name"))}
PAGES_MOST, PAGES_SECONDS = 20_000, 4.0


@dataclass(frozen=True)
class Proof:
    level: str
    why: str                 # in English
    fr: str                  # in French

    def said(self, french: bool = False) -> str:
        """"sure: seen together in 2 indices and on 4 panels"."""
        return f"{WORDS[self.level][int(french)]}{' ' if french else ''}: {self.fr if french else self.why}"

    def to_json(self) -> dict[str, str]:
        return {"level": self.level, "word": WORDS[self.level][0], "why": self.why}


def _several(n: int, one: str, more: str) -> str:
    return f"{n:,} {more if n > 1 else one}"


def _and(parts: list[str], french: bool = False) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + (" et " if french else " and ") + parts[-1] if parts else ""


# --------------------------------------------------------------------------------------------- #
# a label or a field: does it hold the things of its kind?
# --------------------------------------------------------------------------------------------- #
def of_holders(k: Any, plain: Any) -> None:
    """Each holder of a kind judged against the others by the names they share. A kind with one holder claims nothing. The names
    held only by a label or a field that is here for its name alone are kept apart (`doubt`): shown, never counted with the others."""
    if len(k.holders) < 2:
        return
    names: Counter[str] = Counter(v for h in k.holders for v in h.values if v not in GENERIC)
    called = Counter(plain(h.name) for h in k.holders)
    shared: dict[int, tuple[int, int]] = {}
    for i, h in enumerate(k.holders):
        mine = [v for v in h.values if v not in GENERIC]
        own = set(mine)
        shared[i] = (sum(1 for v in mine if names[v] > 1), min(len(mine), sum(1 for v, n in names.items() if n > (1 if v in own else 0))))
    cut = [h.cut for h in k.holders]
    joined = {i for i, (common, of) in shared.items() if common >= 2 and (common >= 0.3 * of or cut[i] or any(cut[:i] + cut[i + 1:]))}
    # no two share their names: the name most of them go by is the kind's, then the one that says it best (server before host)
    known = Counter(plain(h.name) for h in k.holders if h.values)
    main = "" if joined else min(called, key=lambda n: (-known[n], ORDER.get(n, 99), n))
    for i, h in enumerate(k.holders):
        common, of = shared[i]
        if i in joined:
            h.proof = Proof(SURE if common >= 3 and common >= 0.8 * of else LIKELY, f"{common:,} of {of:,} names in common with the other sources",
                            f"{common:,} noms sur {of:,} en commun avec les autres sources")
        elif plain(h.name) == main or called[plain(h.name)] > 1:
            h.proof = Proof(LIKELY, "the only source of these names", "la seule source de ces noms") if called[plain(h.name)] == 1 else \
                Proof(LIKELY, "the same name as elsewhere, with values of its own", "le même nom qu'ailleurs, avec ses propres valeurs")
        elif not of:
            h.proof = Proof(WEAK, "put here by its name, its values are not known yet", "mis ici par son nom, ses valeurs ne sont pas encore connues")
        else:
            h.proof = Proof(WEAK, "put here by its name, no value in common was read", "mis ici par son nom, aucune valeur commune n'a été lue")
    alone = {v for h in k.holders if weak(h) for v in h.values}
    k.doubt = alone - {v for h in k.holders if not weak(h) for v in h.values} if alone else set()


def weak(h: Any) -> bool:
    return h.proof is not None and h.proof.level == WEAK


# --------------------------------------------------------------------------------------------- #
# two kinds: do they go together?
# --------------------------------------------------------------------------------------------- #
def index_family(name: str) -> str:
    return DATED.sub("", name) or name


def metric_family(name: str) -> str:
    return re.split(r"[_:.]", name, maxsplit=1)[0].lower()


def of_tie(tie: Any, panels: int, pages: int) -> Proof:
    """`tie.indices`, `tie.families`: where both are held, by holders that are not here by their name only."""
    indices, families = len(tie.indices), len(tie.families)
    if not indices and not families:
        return Proof(WEAK, "only where one of the two is known by its name alone", "seulement là où l'un des deux n'est connu que par son nom")
    parts = [(indices, "in", "index", "indices", "dans", "index", "index"), (families, "in the metrics of", "exporter", "exporters", "dans les métriques de", "exporteur", "exporteurs"),
             (panels, "on", "panel", "panels", "sur", "panneau", "panneaux"), (pages, "in", "page", "pages", "dans", "page", "pages")]
    sorts = sum(1 for p in parts if p[0])
    level = SURE if sorts > 1 or indices > 2 or families > 2 else LIKELY
    said = [f"{on} {_several(n, one, more)}" for n, on, one, more, *_f in parts if n]
    fr = [f"{on} {_several(n, one, more)}" for n, _a, _b, _c, on, one, more in parts if n]
    return Proof(level, "seen together " + _and(said), "vus ensemble " + _and(fr, True))


# --------------------------------------------------------------------------------------------- #
# the pages of the team: which things they name, which ones together
# --------------------------------------------------------------------------------------------- #
def mentions(kinds: Iterable[Any], bare: Any) -> tuple[dict[str, int], dict[tuple[str, str], int]]:
    """({a value: the pages that name it}, {(kind, kind): the pages with a passage that names one of each}). Only precise
    names are looked for (srv-3, POOL_7): a word like "payments" is in every text."""
    from supagent.light.pages import KINDS
    from supagent.models import Chunk

    of: dict[str, list[str]] = defaultdict(list)
    for k in kinds:
        for v, written in k.values.items():
            if len(v) > 2 and v not in GENERIC and " " not in v and (PRECISE.search(v) or (written.isupper() and len(v) > 3)):
                of[v].append(k.key)
    if not of:
        return {}, {}
    values: dict[str, set[str]] = defaultdict(set)
    pairs: dict[tuple[str, str], set[str]] = defaultdict(set)
    end = time.time() + PAGES_SECONDS
    try:
        for ref, text in db.session.query(Chunk.ref, Chunk.text).filter(Chunk.kind.in_(KINDS), Chunk.scope == "team").order_by(
                Chunk.id.desc()).limit(PAGES_MOST).yield_per(500):
            if time.time() > end:
                log.info("supagent: the map: not every page was looked at in %d s", PAGES_SECONDS)
                break
            page, here = str(ref).split("#")[0], set()
            for t in set(TOKEN.findall(text or "")):
                v = bare(t)
                keys = of.get(v)
                if keys and (PRECISE.search(v) or t.isupper()):
                    values[v].add(page)
                    here.update(keys)
            for a in here:
                for b in here:
                    if a != b:
                        pairs[(a, b)].add(page)
    except Exception:  # pylint: disable=broad-except   (the map is drawn without the pages)
        db.session.rollback()
        log.info("supagent: the pages were not looked at for the map", exc_info=True)
    return {v: len(p) for v, p in values.items()}, {ab: len(p) for ab, p in pairs.items()}


# --------------------------------------------------------------------------------------------- #
# one thing
# --------------------------------------------------------------------------------------------- #
def of_value(k: Any, value: str, sources: set[int], pages: int) -> Proof | None:
    """Where one thing is known from, for who may read these sources."""
    held = [h for h in k.holders if h.source in sources and value in h.values]
    good = [h for h in held if not weak(h)]
    labels, indices = {h.name for h in good if h.how == "label"}, {index_family(h.parent) for h in good if h.how == "field"}
    if not held:
        return None
    if not good:
        return Proof(WEAK, f"known by the name of its {'label' if held[0].how == 'label' else 'field'} only, {held[0].name}",
                     f"connu seulement par le nom de son {'label' if held[0].how == 'label' else 'champ'}, {held[0].name}")
    said = ([f"in the metrics (label {', '.join(sorted(labels)[:3])})"] if labels else []) + ([f"in {_several(len(indices), 'index', 'indices')}"] if indices else []) + (
        [f"in {_several(pages, 'page', 'pages')}"] if pages else [])
    fr = ([f"dans les métriques (label {', '.join(sorted(labels)[:3])})"] if labels else []) + ([f"dans {_several(len(indices), 'index', 'index')}"] if indices else []) + (
        [f"dans {_several(pages, 'page', 'pages')}"] if pages else [])
    return Proof(SURE if len(said) > 1 or len(indices) > 1 else LIKELY, "known " + _and(said), "connu " + _and(fr, True))
