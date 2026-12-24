"""Which dashboard, panel, metric, field or value a question is about, found among 100,000 names in milliseconds.

The rule for an LLM and a big catalog: the catalog never goes in the prompt. It is searched by code and only the best
eight to twelve cards go, about 60 tokens each. Four steps:

1. an index in memory, one per process: word -> the names that have it (compact arrays, not objects). A question reads
   the lists of its own words, never the whole catalog.
2. the score: the exact name first; then each word of the question by how rare it is, in the name (3), as a synonym
   (2), at the start of a word (1.2), in the description or among the labels (1); what more words of the question match
   counts more; and what the team shows on its dashboards counts more (a dashboard is what people chose among the
   100,000 names).
3. one of each form: `disk_io_sda`, `disk_io_sdb`... and the parts of a histogram are one card ("and 14 like it").
4. one step along the relationships: the panels that show a metric, the metrics a panel reads, the field or the label
   that holds a value ("RISK" is an APPLICATION of the jobs index).

The index is built from the tables in a second or two, kept, and built again in the background when they change: a
question never waits for a rebuild. Search by meaning (light.meaning, an embedding model) adds what words miss."""

from __future__ import annotations

import heapq
import logging
import math
import re
import threading
import time
from array import array
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

import sqlalchemy as sa
from superset import db

from supagent.knowledge.describe import STOP, stem
from supagent.knowledge.resolve import SYNONYMS, norm
from supagent.light import setting

log = logging.getLogger(__name__)
KINDS = ("metric", "index", "field", "board", "panel")
CHECK_S = 30.0               # the tables are looked at for a change at most this often
COMMON = 20_000              # a word in more names than this never brings names by itself when a rarer word does
VALUES_MAX = 300_000         # values (applications, hosts...) kept in the index
VALUES_PER_FIELD = 200
TEXT_WORDS = 24              # words of a description indexed
W_NAME, W_SYN, W_PREFIX, W_TEXT = 3.0, 2.0, 1.2, 1.0
# words that ask, not words that name data (dropped only when others remain)
ASKING = {stem(w) for w in """only just seulement uniquement show give tell see check look want need please status state value values current currently now
today yesterday week month hour day minute last past next average avg mean total sum max min maximum minimum highest lowest
top most least much many number count trend compare compared usual normal high low any all every production prod
dashboard dashboards panel panels chart charts graph metric metrics field fields index indices grafana kibana superset
opensearch report daily right moment going doing thing data the me us our of ok okay fine good bad problem problems issue
issues wrong unusual anomaly anomalies happen happened happening occur occurred reason cause caused start started explain detail details more why know you your yours have has can could would like first second third number about over during since between around ago midnight weekend before after until what's hows how's
affiche affiches montre donne dis moi voir verifie verifier etat statut valeur valeurs actuel actuelle actuellement
maintenant aujourd hui hier semaine mois heure jour derniere dernier dernieres derniers moyenne moyen moyens total nombre combien
maximum minimum plus moins tendance compare habituel normal tableau tableaux bord graphique graphiques metrique metriques
champ champs rapport quotidien probleme problemes anomalie anomalies tout tous toutes toute va vont bien est ce que qu il y
as sont fait passe arrive arriver raison cause detail details explique expliquer pourquoi connais connaissez avez avoir premier premiere deuxieme troisieme notre nos votre comment quel quelle quels quelles sur pour dans avec par les des une aux depuis pendant vers autour avant apres entre minuit week-end weekend""".split()}
SYN_FR = {"serveur": ("server", "host", "node", "instance"), "utilisateur": ("user",), "commande": ("order",),
          "paiement": ("payment",), "base": ("database", "db"), "connexion": ("connection", "session"),
          "attente": ("wait", "pending", "queue"), "lent": ("slow", "duration", "latency"), "lenteur": ("latency", "duration"),
          "latence": ("latency", "duration"), "debit": ("throughput", "rate"), "reponse": ("response",),
          "disponibilite": ("availability", "up"), "sauvegarde": ("backup",), "traitement": ("batch", "job", "process"),
          "espace": ("space", "free", "avail"), "libre": ("free", "avail", "available"), "utilise": ("used", "usage"),
          "utilisation": ("usage", "used", "utilization"), "alerte": ("alert",), "journal": ("log",), "vente": ("sale",),
          "stock": ("stock", "inventory"), "prix": ("price", "pricing"), "risque": ("risk",), "retard": ("late", "delay", "lag"),
          "echec": ("fail", "failure", "error"), "succes": ("success", "ok"), "file": ("queue",), "tampon": ("buffer",),
          "retour": ("return",), "remboursement": ("refund",), "livraison": ("shipment", "delivery"), "colis": ("parcel", "shipment"), "facture": ("invoice",), "client": ("customer",),
          "requete": ("request", "query"), "erreur": ("error",), "disque": ("disk",), "memoire": ("memory",), "tache": ("task",), "ventes": ("sale", "order"), "chiffre": ("revenue",),
          "entrepot": ("warehouse",), "transporteur": ("carrier",), "produit": ("product",), "pays": ("country",),
          "duree": ("duration", "time"), "temps": ("time", "duration"), "ouvert": ("open", "opened"), "ferme": ("closed",), "equipe": ("team",), "envoi": ("shipment",), "panier": ("basket", "cart", "order"),
          "montant": ("amount",), "devise": ("currency",), "etat": ("status", "state"), "reussi": ("success",), "annule": ("cancelled",), "rembourse": ("refund",), "compte": ("account",),
          "noeud": ("node",), "grille": ("grid",), "lecture": ("read",), "ecriture": ("write",), "fichier": ("file",), "rejet": ("reject", "rejected"), "appel": ("call", "request"), "statut": ("status",)}
SYN_EN = {"usage": ("used", "utilization", "busy"), "used": ("usage",), "slow": ("latency", "duration"),
          "latency": ("duration", "seconds"), "traffic": ("request", "bytes", "network"), "down": ("up",),
          "availability": ("up",), "space": ("avail", "free", "size"), "throughput": ("rate", "requests"),
          "crash": ("restart", "oom"), "restart": ("restarts",), "db": ("database",), "database": ("db",),
          "connection": ("conn", "session"), "message": ("msg",), "transaction": ("txn", "tx"), "response": ("resp",)}
EXTRA: dict[str, set[str]] = defaultdict(set)
for _table in (SYN_FR, SYN_EN):
    for _k, _v in _table.items():
        EXTRA[stem(_k)] |= {stem(x) for x in _v}
FORM = re.compile(r"\d+|\b[0-9a-f]{8,}\b")


def name_tokens(name: str) -> list[str]:
    """The words of a name (split on _ : . / - and camelCase), as stems; numbers alone are left out."""
    parts = re.split(r"[^A-Za-z0-9À-ÿ]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name or ""))
    return [stem(p) for p in (norm(p) for p in parts) if p and not p.isdigit()]


# (0.18.0) "P&L": two letters alone are no words; "running time" is a duration
_PHRASES = ((re.compile(r"\bp\s?(?:&|and|n)\s?l\b"), "pnl"), (re.compile(r"\b(?:run(?:ning)?|execution|elapsed|processing) times?\b|\btemps (?:d['’ ]?execution|de (?:traitement|calcul))\b"), "duration"))


def one_word(plain: str) -> str:
    """The things said in several words, as the one that data are named with."""
    for rx, w in _PHRASES:
        plain = rx.sub(w, plain)
    return plain


def text_tokens(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", one_word(norm(text))):
        if len(w) > 1 and w not in STOP and not w.isdigit():
            out.append(stem(w))
            if len(out) >= TEXT_WORDS:
                break
    return out


def others(w: str) -> set[str]:
    """The words that mean the same as this one (a stem): "echec" is fail, failure, error."""
    return (SYNONYMS.get(w) or set()) | (EXTRA.get(w) or set())


def words_of(question: str) -> list[str]:
    """The words of a question that can name data, as stems; those that only ask are dropped when others remain."""
    every = [stem(w) for w in re.findall(r"[a-z0-9]+", one_word(norm(question))) if len(w) > 1 and w not in STOP and not w.isdigit()]
    every = list(dict.fromkeys(every))
    own = [w for w in every if w not in ASKING]
    return (own or every)[:16]


def form_of(name: str) -> str:
    """The name without its numbers and its histogram part: the names of one form are one card."""
    base = re.sub(r"_(bucket|sum|count|created)$", "", name)
    return FORM.sub("#", base.lower())


@dataclass
class Hit:
    kind: str
    ident: int               # supagent_object.id or supagent_board_card.id
    name: str                # the metric, the field, the panel's title
    parent: str              # a field's index, a panel's dashboard
    source: int              # supagent_source.id (0: a dashboard)
    score: float
    share: float             # of the question's words, how much it matches (0 to 1)
    exact: bool = False
    alike: int = 0           # more names of the same form
    system: str = ""         # a dashboard's or a panel's
    board: str = ""


@dataclass
class Index:
    kinds: bytearray = field(default_factory=bytearray)
    idents: array = field(default_factory=lambda: array("I"))
    sources: array = field(default_factory=lambda: array("I"))
    lengths: bytearray = field(default_factory=bytearray)
    boosts: array = field(default_factory=lambda: array("f"))
    names: list[str] = field(default_factory=list)
    parents: list[str] = field(default_factory=list)
    boards: dict[int, tuple[str, str]] = field(default_factory=dict)          # doc -> (system, board id)
    in_name: dict[str, array] = field(default_factory=dict)
    in_text: dict[str, array] = field(default_factory=dict)
    by_name: dict[str, list[int]] = field(default_factory=dict)              # lower-case name -> docs
    used: dict[str, list[int]] = field(default_factory=dict)                 # "metric:x" -> the panels' docs
    values: dict[str, list[tuple[str, int, str, str, str]]] = field(default_factory=dict)   # value -> (kind, source, name,
    #                                                                                          parent, as written)
    vocab: list[str] = field(default_factory=list)
    count: dict[str, int] = field(default_factory=dict)
    values_cut: bool = False
    titles: set[str] = field(default_factory=set)            # the words of the dashboards' titles
    subjects: set[str] = field(default_factory=set)          # (0.18.0) the words of the names of metrics and indices
    said_values: set[str] = field(default_factory=set)       # (0.18.0) the words that are a value (failed, paid) and no such name
    signature: str = ""
    seconds: float = 0.0

    # ---- building
    def add(self, kind: str, ident: int, source: int, name: str, parent: str, title_words: list[str],
            text_words: Iterable[str], boost: float = 1.0) -> int:
        doc = len(self.idents)
        self.kinds.append(KINDS.index(kind))
        self.idents.append(ident)
        self.sources.append(source)
        self.lengths.append(min(255, len(title_words)))
        self.boosts.append(boost)
        self.names.append(name)
        self.parents.append(parent)
        own = set(title_words)
        for t in own:
            post = self.in_name.get(t)
            if post is None:
                post = self.in_name[t] = array("I")
            post.append(doc)
        for t in set(text_words) - own:
            post = self.in_text.get(t)
            if post is None:
                post = self.in_text[t] = array("I")
            post.append(doc)
        self.by_name.setdefault(name.lower(), []).append(doc)
        self.count[kind] = self.count.get(kind, 0) + 1
        if kind == "board":
            self.titles |= own
        elif kind in ("metric", "index"):
            self.subjects |= own
        return doc

    def done(self) -> None:
        self.vocab = sorted(self.in_name)
        self.said_values -= self.subjects

    # ---- asking
    def _idf(self, n: int) -> float:
        return math.log(1.0 + len(self.idents) / max(1, n))

    def _expansions(self, w: str) -> list[tuple[str, float]]:
        out = [(w, W_NAME)]
        syn = others(w)
        out += [(s, W_SYN) for s in syn if s != w]
        if len(w) >= 3:                                       # the start of a word: mem -> memory, conn -> connection
            i = bisect_left(self.vocab, w)
            n = 0
            while i < len(self.vocab) and self.vocab[i].startswith(w) and n < 12:
                if self.vocab[i] != w and self.vocab[i] not in syn:
                    out.append((self.vocab[i], W_PREFIX))
                    n += 1
                i += 1
        if len(out) == 1 and w not in self.in_name and w not in self.in_text and len(w) >= 5:
            out += [(v, W_PREFIX) for v in self._close(w)]     # no name has it: a letter away
        return out

    def _close(self, w: str) -> list[str]:
        import difflib

        near = [v for v in self.vocab if v[0] == w[0] and abs(len(v) - len(w)) <= 2]
        return difflib.get_close_matches(w, near, n=3, cutoff=0.82)

    def holds(self, word: str, docs: Iterable[int]) -> bool:
        """(0.17.0) True when one of these names is found by this word (a stem): what search() counts in its share."""
        lists = [p for t, _w in self._expansions(word) if (p := self.in_name.get(t)) is not None] + ([p] if (p := self.in_text.get(word)) is not None else [])
        return any((i := bisect_left(p, d)) < len(p) and p[i] == d for p in lists for d in docs)

    def search(self, words: list[str], kinds: Iterable[str], sources: set[int] | None = None, limit: int = 12,
               allowed: Any = None) -> list[Hit]:
        """The best names for these words (stems), one of each form. `sources`: the databases the user may query
        (metrics, indices and fields); `allowed(doc)`: a last check, of the dashboards."""
        want = {KINDS.index(k) for k in kinds}
        scores: dict[int, float] = {}
        matched: dict[int, float] = {}
        total = 0.0
        per_word = []
        for w in dict.fromkeys(words):
            lists: list[tuple[array, float]] = []
            size = 0
            for t, weight in self._expansions(w):
                post = self.in_name.get(t)
                if post is not None:
                    lists.append((post, weight))
                    size += len(post)
            post = self.in_text.get(w)
            if post is not None:
                lists.append((post, W_TEXT))
                size += len(post)
            exact = self.in_name.get(w)
            idf = self._idf(len(exact) if exact is not None else max(1, size))
            total += idf
            per_word.append((size, idf, lists))
        for size, idf, lists in sorted(per_word, key=lambda x: x[0]):      # the rare words first
            best: dict[int, float] = {}
            if size > COMMON and scores:                       # a word of thousands of names: it only ranks the others
                for post, weight in lists:
                    for doc in list(scores):
                        i = bisect_left(post, doc)
                        if i < len(post) and post[i] == doc and best.get(doc, 0.0) < weight:
                            best[doc] = weight
            else:
                for post, weight in lists:
                    for doc in post:
                        if best.get(doc, 0.0) < weight:
                            best[doc] = weight
            for doc, weight in best.items():
                scores[doc] = scores.get(doc, 0.0) + weight * idf
                matched[doc] = matched.get(doc, 0.0) + idf
        if not scores:
            return []
        total = total or 1.0
        kinds_, sources_, lengths, boosts = self.kinds, self.sources, self.lengths, self.boosts

        def final(doc: int) -> float:
            share = matched[doc] / total
            return scores[doc] * (0.35 + 0.65 * share) * boosts[doc] / (1.0 + 0.04 * max(0, lengths[doc] - 2))

        ranked = heapq.nlargest(limit * 25 + 50, (d for d in scores if kinds_[d] in want and (
            sources_[d] == 0 or sources is None or sources_[d] in sources)), key=final)
        out: list[Hit] = []
        forms: dict[tuple, Hit] = {}
        for doc in ranked:
            name, kind = self.names[doc], KINDS[kinds_[doc]]
            key = (kind, sources_[doc], self.parents[doc] if kind == "panel" else "", form_of(name))
            if key in forms:                                   # disk_io_sdb after disk_io_sda
                forms[key].alike += 1
                continue
            if len(out) >= limit:
                continue
            if allowed is not None and not allowed(doc):
                continue
            hit = self.hit(doc, final(doc), matched[doc] / total)
            forms[key] = hit
            out.append(hit)
        return out

    def hit(self, doc: int, score: float = 0.0, share: float = 1.0, exact: bool = False) -> Hit:
        system, board = self.boards.get(doc, ("", ""))
        return Hit(KINDS[self.kinds[doc]], self.idents[doc], self.names[doc], self.parents[doc], self.sources[doc],
                   round(score, 3), round(share, 3), exact, 0, system, board)

    def named(self, question: str, sources: set[int] | None = None) -> list[Hit]:
        """The metrics, indices and fields the question writes in full (cpu_usage_total, batch-jobs, app.status)."""
        out, seen = [], set()
        for w in re.findall(r"[A-Za-z_][\w:.*/-]*[\w*]", question or ""):
            low = w.lower().rstrip(".")
            if len(low) < 3 or not (re.search(r"[_:./-]", low) or w.isupper()):
                continue
            for doc in self.by_name.get(low, ())[:40]:
                if self.sources[doc] and (sources is None or self.sources[doc] in sources) and doc not in seen:
                    seen.add(doc)
                    out.append(self.hit(doc, 100.0 * self.boosts[doc], 1.0, exact=True))
        out.sort(key=lambda h: -h.score)
        return out

    def panels_of(self, what: str, limit: int = 6) -> list[Hit]:
        """The panels that read "metric:x", "index:y" or "field:y/f": one step along the relationships."""
        return [self.hit(d) for d in self.used.get(what.lower(), [])[:limit]]

    def places(self, question: str, sources: set[int] | None = None) -> dict[str, list[tuple[str, int, str, str, str]]]:
        """The values of the data the question names: {"risk": [("field", source, "APPLICATION", "batch-jobs", "RISK")]}."""
        from supagent.light.entities import is_thing
        from supagent.light.resources import WORDS as RESOURCE_WORDS

        out: dict[str, list[tuple[str, int, str, str, str]]] = {}
        said = re.findall(r"[a-z0-9]+", norm(question or ""))
        for m in re.finditer(r"[\w][\w.:@/-]*[\w]", question or ""):
            w = m.group(0)
            if w.lower() in out or len(w) < 2:
                continue
            found = [p for p in self.values.get(w.lower(), ()) if sources is None or p[1] in sources]
            if not re.search(r"[\d_]", w) and stem(norm(w)) in self.titles:
                continue                                       # "Shop jobs": the word of a title, not a value to keep
            if w.isalpha() and not w.isupper() and stem(norm(w)) in RESOURCE_WORDS and not any(set(name_tokens(p[2])) & {stem(x) for x in said} for p in found):
                continue                                       # (0.16.1) "and memory?": the server's, not the error category MEMORY
            if len(said) >= 5 and w.islower() and w.isalpha():      # (0.14.3) "somebody new here": no status = NEW; "status new" is one
                found = [p for p in found if is_thing(p[2]) or set(name_tokens(p[2])) & set(said)]
            sure = w.isupper() or bool(re.search(r"[\d_.:-]", w)) or stem(norm(w)) not in ASKING
            if found and sure and norm(w) not in STOP:
                out[w] = found
        return out


# --------------------------------------------------------------------------------------------- #
# building it from the tables
# --------------------------------------------------------------------------------------------- #
def _signature() -> str:
    from supagent.models import BoardCard, KObject

    a = db.session.query(sa.func.count(KObject.id), sa.func.max(KObject.id), sa.func.max(KObject.updated_at)).filter(
        KObject.kind.in_(("metric", "index", "field")), KObject.gone_at.is_(None)).one()
    b = db.session.query(sa.func.count(BoardCard.id), sa.func.max(BoardCard.id), sa.func.max(BoardCard.seen_at)).one()
    db.session.commit()                                       # no connection of Superset's pool is held
    from supagent.light import names

    return "|".join(str(x) for x in (*a, *b, names.signature()))


def build(signature: str = "") -> Index:
    """The index of what the tables hold now (columns read, never objects: 100,000 names in about a second)."""
    from supagent.models import BoardCard, KObject

    t0 = time.time()
    ix = Index(signature=signature or _signature())
    cards = db.session.query(BoardCard.id, BoardCard.system, BoardCard.board, BoardCard.panel, BoardCard.board_title,
                             BoardCard.folder, BoardCard.title, BoardCard.about, BoardCard.uses).order_by(
        BoardCard.system, BoardCard.board, BoardCard.place, BoardCard.id).all()
    from supagent.light import indices

    spread = indices.known().spread                           # (a panel on logs-* shows the index logs-app-*)
    shown: dict[str, int] = defaultdict(int)
    for *_x, uses in cards:
        for u in spread(uses):
            shown[u] += 1
    at_panel: dict[int, int] = {}
    for cid, system, board, panel, board_title, folder, title, about, uses in cards:
        names = [str(u).split(":", 1)[-1] for u in uses or []]
        text = text_tokens(about or "") + [t for n in names[:12] for t in name_tokens(n)]
        if panel:
            doc = ix.add("panel", cid, 0, title or "", board_title or "", name_tokens(title or ""),
                         name_tokens(board_title or "") + text)
            for u in spread(uses):
                ix.used.setdefault(u, []).append(doc)
            at_panel[cid] = doc
        else:
            doc = ix.add("board", cid, 0, title or "", folder or "", name_tokens(title or ""),
                         name_tokens(folder or "") + text)
        ix.boards[doc] = (system, board)
    from supagent.light.entities import labels_used

    for cid, spec in db.session.query(BoardCard.id, BoardCard.spec).filter(
            BoardCard.system == "grafana", BoardCard.panel != "").order_by(BoardCard.id).yield_per(2000):
        for label in labels_used(spec) if cid in at_panel else ():
            ix.used.setdefault(f"label:{label.lower()}", []).append(at_panel[cid])
    # then the panels that can be limited to one value though they do not show it: a metric of theirs has the label
    from supagent.light.same import labels_of

    of_metric = labels_of(k.split(":", 1)[1] for k in {str(u) for *_x, uses in cards for u in uses or []} if k.startswith("metric:"))
    for cid, *_x, uses in cards:
        for label in {x.lower() for u in uses or [] if str(u).startswith("metric:") for x in of_metric.get(str(u)[7:], ())} if cid in at_panel else ():
            some = ix.used.setdefault(f"label:{label}", [])
            if not some or some[-1] != at_panel[cid]:
                some.append(at_panel[cid])
    q = (db.session.query(KObject.id, KObject.source_id, KObject.kind, KObject.parent, KObject.name,
                          KObject.description, KObject.backend_help, KObject.synonyms, KObject.verified)
         .filter(KObject.kind.in_(("metric", "index", "field")), KObject.gone_at.is_(None))
         .order_by(KObject.id).yield_per(5000))
    for oid, source, kind, parent, name, description, help_, synonyms, verified in q:
        key = f"field:{parent}/{name}" if kind == "field" else f"{kind}:{name}"
        boost = (1.0 + min(0.6, 0.25 * math.log2(1 + shown[key.lower()])) if key.lower() in shown else 1.0) * \
            (1.1 if verified else 1.0)
        text = " ".join(str(x) for x in (description, help_, " ".join(map(str, synonyms or []))) if x)
        words = text_tokens(text) if text else []
        if kind == "field":
            words = words + name_tokens(parent or "")
        ix.add(kind, oid, source or 0, name, parent or "", name_tokens(name), words, boost)
    _values(ix, shown)
    ix.done()
    db.session.commit()
    ix.seconds = round(time.time() - t0, 2)
    log.info("supagent: the finder's index: %s, %d values, %.1f s", ix.count, len(ix.values), ix.seconds)
    return ix


def _values(ix: Index, shown: dict[str, int]) -> None:
    """The values the fields and the labels hold (applications, hosts, statuses): value -> where. The fields of the
    indices on the dashboards first; a label of the same name has much the same values in every metric: the label of a
    few metrics is read. VALUES_MAX in all."""
    from supagent.models import KObject

    from supagent.light.entities import DOMAIN, PORT, family_of, is_thing

    n = 0
    seen: set[tuple[str, int, str, str]] = set()
    ported: list[tuple[str, tuple[str, int, str, str, str]]] = []
    domains: dict[str, dict[str, list[tuple[str, int, str, str, str]]]] = {}      # srv-1 -> {srv-1.example.com: its places}
    whole: dict[str, bool] = {}                               # the names of things are all kept, the others' first ones
    servers = family_of("server")

    def keep(kind: str, source: int, name: str, parent: str, stats: Any) -> None:
        nonlocal n
        held = (stats or {}).get("values") or []
        if name not in whole:
            whole[name] = is_thing(name)
        for v in held if whole[name] else held[:VALUES_PER_FIELD]:
            s = str(v).strip().lower()
            if not 1 < len(s) <= 80 or re.fullmatch(r"[\d.,:+-]+", s):
                continue
            key = (s, source, kind, name)
            if key in seen:
                continue
            if n >= VALUES_MAX:
                ix.values_cut = True
                return
            seen.add(key)
            if kind == "label" and PORT.search(s):
                ported.append((PORT.sub("", s), (kind, source, name, parent, str(v).strip())))
            m = DOMAIN.match(PORT.sub("", s)) if "." in s and family_of(name) == servers else None
            if m:
                domains.setdefault(m.group(1), {}).setdefault(PORT.sub("", s), []).append((kind, source, name, parent, str(v).strip()))
            ix.values.setdefault(s, []).append((kind, source, name, parent, str(v).strip()))
            if not whole[name] and s.isalpha() and len(s) <= 20:
                ix.said_values.add(stem(norm(s)))
            n += 1

    base = db.session.query(KObject.source_id, KObject.name, KObject.parent, KObject.stats).filter(KObject.gone_at.is_(None))
    used = sorted({k.split(":", 1)[1] for k in shown if k.startswith("index:")})
    if used:
        for i in range(0, len(used), 200):
            for source, name, parent, stats in base.filter(
                    KObject.kind == "field", sa.func.lower(KObject.parent).in_(used[i:i + 200])).yield_per(2000):
                keep("field", source, name, parent or "", stats)
    for source, name, parent, stats in base.filter(KObject.kind == "field").order_by(KObject.id).yield_per(2000):
        keep("field", source, name, parent or "", stats)
        if n >= VALUES_MAX:
            break
    ranked = db.session.query(KObject.id, sa.func.row_number().over(
        partition_by=(KObject.source_id, KObject.name), order_by=KObject.id).label("rn")).filter(
        KObject.kind == "label", KObject.gone_at.is_(None)).subquery()
    for source, name, parent, stats in base.filter(KObject.id.in_(
            db.session.query(ranked.c.id).filter(ranked.c.rn <= 20))).yield_per(2000):
        keep("label", source, name, parent or "", stats)
    from supagent.light import names                          # (0.14.0) thousands of servers: all their names

    for (how, source, name, parent), (held, _total) in names.kept().items():
        keep(how, source, name, parent, {"values": held})
    ported += [(short, place) for short, full in domains.items() if len(full) == 1 for some in full.values() for place in some]
    alone = {s for s, _place in ported if s not in ix.values}     # srv-1:9100 and no other label or field with srv-1: asked as srv-1
    for s, place in ported:
        if s in alone:
            ix.values.setdefault(s, []).append(place)


_LOCK = threading.Lock()
_BUILDING = threading.Event()
_STATE: dict[str, Any] = {"index": None, "checked": 0.0}


def _rebuild(app: Any, signature: str) -> None:
    try:
        with app.app_context():
            try:
                _STATE["index"] = build(signature)
            finally:
                db.session.remove()
    except Exception:  # pylint: disable=broad-except   (the index in place goes on)
        log.warning("supagent: the finder's index was not built again", exc_info=True)
    finally:
        _BUILDING.clear()


def index(fresh: bool = False) -> Index:
    """The index in memory: built at the first question of a process, then again in the background when the tables
    changed (the questions meanwhile use the one in place). `fresh`: built now (a learning, a test)."""
    from flask import current_app

    ix = _STATE["index"]
    if ix is None or fresh:
        with _LOCK:
            if _STATE["index"] is None or fresh:
                _STATE.update(index=build(), checked=time.time())
            return _STATE["index"]
    if time.time() - _STATE["checked"] > CHECK_S and not _BUILDING.is_set():
        _STATE["checked"] = time.time()
        sig = _signature()
        if sig != ix.signature:
            _BUILDING.set()
            threading.Thread(target=_rebuild, args=(current_app._get_current_object(), sig), daemon=True,
                             name="supagent-finder").start()
    return ix


# --------------------------------------------------------------------------------------------- #
# by meaning
# --------------------------------------------------------------------------------------------- #
def by_meaning(question: str, limit: int = 12, seconds: float = 3.0) -> list[int]:
    """The dictionary's metrics, indices and fields nearest to the question by meaning (their supagent_object ids),
    best first: [] without an embedding model, on any error, or past `seconds` (the words' search answered already)."""
    from flask import current_app, g

    from supagent.knowledge import embeddings as E

    if not setting("light.meaning", True) or not E.enabled():
        return []
    app = current_app._get_current_object()
    user, box = getattr(g, "user", None), {}

    def work() -> None:
        with app.app_context():
            try:
                g.user, g.supagent_acting = user, True
                from supagent.knowledge.search import _search

                box["found"] = [f["ref"] for f in _search(question, limit, ("metric", "field", "index"), None, ())]
            except Exception:  # pylint: disable=broad-except
                log.debug("supagent: the search by meaning failed", exc_info=True)
            finally:
                db.session.remove()

    t = threading.Thread(target=work, daemon=True, name="supagent-meaning")
    t.start()
    t.join(seconds)
    refs = [str(r).split("#")[0] for r in box.get("found") or []]
    return [int(r[7:]) for r in refs if r.startswith("object:") and r[7:].isdigit()]


def counted() -> dict[str, int]:
    """(0.18.0) How many names there are, and how many would be left if the same metric of several applications was one entry (payments_http_errors_total,
    orders_http_errors_total): counts only, to size the search on a platform whose names nobody else may see."""
    from supagent.models import BoardCard, KObject

    of = db.session.query(sa.func.count(KObject.id)).filter(KObject.gone_at.is_(None))
    out: dict[str, int] = {}
    names: set[str] = set()
    for kind, many in (("metric", "metrics"), ("index", "indices"), ("field", "fields")):
        mine = of.filter(KObject.kind == kind)
        out[many] = int(mine.scalar() or 0)
        out[f"{many}, different names"] = int(db.session.query(sa.func.count(sa.distinct(KObject.name))).filter(KObject.gone_at.is_(None), KObject.kind == kind).scalar() or 0)
        out[f"{many} with a description"] = int(mine.filter(KObject.description.isnot(None), KObject.description != "").scalar() or 0)
        if kind == "metric":
            names = {n for (n,) in db.session.query(sa.distinct(KObject.name)).filter(KObject.gone_at.is_(None), KObject.kind == kind)}
    tails: dict[str, set[str]] = {}
    for n in names:
        head, _s, tail = n.partition("_")
        if tail:
            tails.setdefault(tail, set()).add(head)
    shared = {t: heads for t, heads in tails.items() if len(heads) >= FAMILY[1]}
    held: dict[str, int] = {}
    for heads in shared.values():
        for h in heads:
            held[h] = held.get(h, 0) + 1
    apps = {h for h, n in held.items() if n >= FAMILY[0]}
    alike = sum(len(heads & apps) for heads in shared.values())
    out["first words of metrics that look like an application"] = len(apps)
    out["metrics that differ by this first word only"] = alike
    out["metrics, once those are put together"] = len(names) - alike + sum(1 for heads in shared.values() if heads & apps)
    out["different words in the names of metrics"] = len({w for n in names for w in name_tokens(n)})
    out["dashboards"] = int(db.session.query(sa.func.count(BoardCard.id)).filter(BoardCard.panel == "").scalar() or 0)
    out["panels"] = int(db.session.query(sa.func.count(BoardCard.id)).filter(BoardCard.panel != "").scalar() or 0)
    return out


FAMILY = (10, 20)                                             # an application: ten ends of names at least that twenty others have too
