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
import functools
import logging
import math
import re
import threading
import time
from array import array
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

import sqlalchemy as sa
from superset import db

from supagent.common import let_go
from supagent.knowledge.words import STOP, SYNONYMS, norm, stem
from supagent.light import setting

log = logging.getLogger(__name__)
KINDS = ("metric", "index", "field", "board", "panel")
CHECK_S = 30.0               # the tables are looked at for a change at most this often
COMMON = 20_000              # a word in more names than this never brings names by itself when a rarer word does
VALUES_MAX = 300_000         # values (applications, hosts...) kept in the index
VALUES_PER_FIELD = 200
TEXT_WORDS = 24              # words of a description indexed
WRITTEN_WORDS = 300          # of one that a person wrote in the catalog
W_NAME, W_SYN, W_PREFIX, W_TEXT = 3.0, 2.0, 1.2, 1.0
# (0.19.0) what a word of the question is worth to a source: in its name, in the name of one of its fields or labels, one of its values ("failed"),
# in the titles of the panels that show it (the team's own words), in its description
S_NAME, S_FIELD, S_VALUE, S_SHOWN, S_TEXT = 3.0, 2.0, 1.8, 1.5, 1.0
S_OTHER, S_START = 0.75, 0.4                                 # found by a word that means the same, by the start of a word
S_MEANING = 0.3                                              # the nearest one by meaning, against 1.0 for all the words in the name
EMPTY = {"go", "went", "gone", "out", "than", "times", "well", "really", "still", "even", "again", "ever", "never", "yet", "ran", "did", "does", "too", "big", "bigger", "tell",
         "ont", "same", "idem", "pareil", "pareille", "meme", "memes", "far", "surtout", "notamment", "especially", "specifically", "particularly", "mainly", "precisement", "cette", "cet", "ces", "leur", "leurs", "nous", "vous", "ils", "elles", "etait", "etaient", "one", "ones", "celui", "celle", "celles", "ceux", "sera", "seront", "avait", "avaient", "encore", "jamais", "revient", "reviennent", "revenait", "revenaient", "arrive", "arrivent", "arrivait"}      # they name nothing, and "out" found the out-of-memory kills
_WHERE = re.compile(r"\b(?:in|for|of|on|from|at|only|en|pour|sur|dans|de|chez|seulement)\s+(?:the\s+|l[ea]s?\s+)?$", re.I)
EVERYDAY = {stem(w) for w in "new old open closed high low good bad yes no none other first last same true false nouveau ancien ouvert ferme haut bas bon mauvais oui non aucun autre meme vrai faux".split()}
STATE_WORDS = {stem(w) for w in "status state result outcome severity level etat statut resultat info code".split()}


def says_a_state(name: str) -> bool:
    """STATUS, RESULT_CODE: how a record is. (0.19.1) A region, a country, a currency say whose it is: "failed runs in emea" was the total of all of them, with no word of it."""
    return bool(set(name_tokens(name)) & STATE_WORDS)


# words that ask, not words that name data (dropped only when others remain)
ASKING = {stem(w) for w in """tu vous whose dont having ayant only just seulement uniquement show give tell see check look want need please status state value values current currently now
today yesterday week month hour day minute last past next average avg mean total sum max min maximum minimum highest lowest
top most least much many number count trend compare compared usual normal high low any all every production prod
dashboard dashboards panel panels chart charts graph metric metrics field fields index indices grafana kibana superset
opensearch report daily right moment going doing thing data the me us our of ok okay fine good bad problem problems issue
issues wrong unusual anomaly anomalies happen happened happening occur occurred reason cause caused start started explain detail details more why know you your yours have has can could would like first second third number about over during since between around ago midnight weekend before after until what's hows how's
talk talks talking speak speaks mention mentions parle parlent parler concerne concernent included including inclus incluse compris comprise
affiche affiches montre donne dis moi voir verifie verifier etat statut valeur valeurs actuel actuelle actuellement
maintenant aujourd hui hier semaine mois heure jour derniere dernier dernieres derniers moyenne moyen moyens total nombre combien
maximum minimum plus moins tendance compare habituel normal tableau tableaux bord graphique graphiques metrique metriques
champ champs rapport quotidien probleme problemes anomalie anomalies tout tous toutes toute va vont bien est ce que qu il y
as sont fait passe arrive arriver raison cause detail details explique expliquer pourquoi connais connaissez avez avoir premier premiere deuxieme troisieme notre nos votre comment quel quelle quels quelles sur pour dans avec par les des une aux depuis pendant vers autour avant apres entre minuit week-end weekend""".split()}
SYN_FR = {"serveur": ("server", "host", "node", "instance"), "utilisateur": ("user",), "commande": ("order",),
          "paiement": ("payment",), "base": ("database", "db"), "connexion": ("connection", "session"),
          "attente": ("wait", "pending", "queue"), "lent": ("slow", "duration", "latency"), "lenteur": ("latency", "duration"),
          "latence": ("latency", "duration"), "debit": ("throughput", "rate"), "reponse": ("response",),
          "disponibilite": ("availability", "up"), "sauvegarde": ("backup",), "traitement": ("batch", "job", "process"), "execution": ("run", "job"),
          "espace": ("space", "free", "avail"), "libre": ("free", "avail", "available"), "utilise": ("used", "usage"),
          "utilisation": ("usage", "used", "utilization"), "alerte": ("alert",), "journal": ("log",), "vente": ("sale",),
          "stock": ("stock", "inventory"), "bande": ("network", "bandwidth"), "passante": ("network", "bandwidth"), "chargement": ("load",), "coeur": ("cpu", "core"), "jeton": ("token",), "prix": ("price", "pricing"), "risque": ("risk",), "retard": ("late", "delay", "lag"),
          "echec": ("fail", "failure", "error"), "succes": ("success", "ok"), "file": ("queue",), "tampon": ("buffer",),
          "retour": ("return",), "remboursement": ("refund",), "livraison": ("shipment", "delivery"), "colis": ("parcel", "shipment"), "facture": ("invoice",), "client": ("customer",),
          "requete": ("request", "query"), "erreur": ("error",), "disque": ("disk",), "memoire": ("memory",), "tache": ("task",), "ventes": ("sale", "order"), "chiffre": ("revenue",),
          "entrepot": ("warehouse",), "transporteur": ("carrier",), "produit": ("product",), "pays": ("country",),
          "duree": ("duration", "time"), "temps": ("time", "duration"), "ouvert": ("open", "opened"), "ferme": ("closed",), "equipe": ("team",), "envoi": ("shipment",), "panier": ("basket", "cart", "order"),
          "montant": ("amount",), "devise": ("currency",), "etat": ("status", "state"), "reussi": ("success",), "reussie": ("success",), "annule": ("cancelled",), "rembourse": ("refund",), "compte": ("account",),
          "noeud": ("node",), "grille": ("grid",), "lecture": ("read",), "ecriture": ("write",), "fichier": ("file",), "rejet": ("reject", "rejected"), "appel": ("call", "request"), "statut": ("status",),
          "revenu": ("revenue", "order", "sale", "amount"), "recette": ("revenue", "sale", "amount"), "benefice": ("profit", "pnl"), "marge": ("margin",), "perte": ("loss", "pnl"), "gain": ("profit", "pnl"), "solde": ("balance",),
          "fournisseur": ("supplier", "provider", "vendor"), "virement": ("transfer",), "depassement": ("breach", "exceeded"), "ecart": ("gap", "difference"), "seuil": ("threshold", "limit"), "contrepartie": ("counterparty",),
          "portefeuille": ("portfolio", "book"), "ordre": ("order",), "valorisation": ("valuation", "pricing"), "rapport": ("report",), "panne": ("failure", "outage"), "demande": ("request",), "grappe": ("cluster",), "lot": ("batch",),
          "delai": ("delay", "deadline"), "agence": ("branch", "agency"), "ville": ("city",), "canal": ("channel",), "magasin": ("store", "shop"), "certificat": ("certificate", "cert"), "garantie": ("collateral",), "echeance": ("maturity", "due"),
          "reglement": ("settlement",), "abonnement": ("subscription",), "reseau": ("network",), "processeur": ("cpu", "processor"),
          # (0.19.1) what a field is called: "par motif", "par responsable" ("marche" is left out: "ca marche ?")
          "raison": ("reason",), "motif": ("reason",), "niveau": ("level",), "etape": ("step", "stage"), "responsable": ("owner",), "hote": ("host",), "plateforme": ("platform",), "environnement": ("environment", "env"),
          "groupe": ("group",), "domaine": ("domain",), "courtier": ("broker",), "langue": ("language",), "modele": ("model",), "origine": ("origin",), "moteur": ("engine",), "cible": ("target",), "banque": ("bank",),
          # (0.19.1) what is done to an order, a ticket, a job; the everyday words of a team
          "expedition": ("shipment",), "renvoye": ("return", "returned"), "retourne": ("return", "returned"), "resolu": ("resolved",), "livre": ("delivered",), "paye": ("paid",), "bloque": ("blocked",),
          "tourne": ("running",), "tournent": ("running",), "tue": ("killed",), "tuee": ("killed",), "termine": ("finished", "done"), "abandonne": ("abandoned", "cancelled"), "expire": ("expired",), "echoue": ("failed", "fail"), "refuse": ("rejected", "refused"), "suspendu": ("suspended",), "limite": ("limit",),
          "plafond": ("limit", "cap"), "incident": ("ticket", "incident"), "avis": ("notice",), "reclamation": ("complaint", "ticket"), "cout": ("cost",), "depense": ("cost", "spend"), "quantite": ("quantity", "qty"),
          "argent": ("pnl", "revenue", "amount"), "perdu": ("loss", "pnl"), "perd": ("loss", "pnl"), "gagne": ("profit", "pnl"), "repond": ("response",), "repondu": ("response",), "reponde": ("response",), "utilisateur": ("user",), "personne": ("user",),
          # (0.21.0) short words of a chat
          "transfert": ("transfer",), "partenaire": ("partner",), "taille": ("size",), "gravite": ("severity",), "appli": ("application", "app"), "bdd": ("database", "db"), "foire": ("failed", "fail"), "plante": ("failed", "fail", "crash"),
          "casse": ("failed", "broken"), "kille": ("killed",), "relance": ("retried", "retry"), "essai": ("attempt",), "tentative": ("attempt",), "ouverture": ("opening",), "session": ("session",)}
SYN_EN = {"xfer": ("transfer",), "msg": ("message",), "svc": ("service",), "req": ("request",), "err": ("error",), "pct": ("percent",), "txn": ("transaction", "trade"), "usage": ("used", "utilization", "busy"), "used": ("usage",), "slow": ("latency", "duration"),
          "latency": ("duration", "seconds"), "traffic": ("request", "bytes", "network"), "down": ("up",),
          "availability": ("up",), "space": ("avail", "free", "size"), "throughput": ("rate", "requests"),
          "successful": ("success",), "successfully": ("success",), "succeeded": ("success",), "succeed": ("success",),
          "crash": ("restart", "oom"), "restart": ("restarts",), "db": ("database",), "database": ("db",),
          "revenue": ("order", "sale", "amount"), "turnover": ("order", "sale", "amount"), "sell": ("order", "sale"), "selling": ("order", "sale"), "sold": ("order", "sale"), "seller": ("order", "sale"),
          "bandwidth": ("network", "receive", "transmit"), "parcel": ("shipment",), "deliver": ("shipment", "delivered"), "deadline": ("late", "delay"), "profit": ("pnl",), "loss": ("pnl",),
          "satisfaction": ("csat", "nps", "rating"), "unhappy": ("csat", "complaint"), "slowest": ("latency", "duration"), "longest": ("duration",), "reboot": ("boot", "uptime"), "rebooted": ("boot", "uptime"), "core": ("cpu",),
          "connection": ("conn", "session"), "message": ("msg",), "transaction": ("txn", "tx"), "response": ("resp",),
          "incident": ("ticket", "issue"), "complaint": ("ticket",), "issue": ("ticket", "incident"), "basket": ("order", "cart"), "cart": ("order", "basket"), "sale": ("order", "revenue"), "cap": ("limit",),
          "pile": ("queue", "pending"), "backlog": ("queue", "pending", "open"), "threshold": ("limit",), "box": ("server", "host"), "machine": ("server", "host", "node"), "waiting": ("queue", "pending"), "wait": ("queue", "pending"),
          "money": ("pnl", "revenue", "amount"), "lose": ("pnl", "loss"), "lost": ("pnl", "loss"), "losing": ("pnl", "loss"), "earn": ("pnl", "revenue"), "earned": ("pnl", "revenue"), "seat": ("license",), "reply": ("response",), "respond": ("response",)}
EXTRA: dict[str, set[str]] = defaultdict(set)
def _plurals(w: str) -> tuple[str, ...]:
    """(0.19.0) A French word and its plural: "tache" is found, "taches" had another stem and found nothing."""
    return (w, f"{w[:-2]}aux") if w.endswith("al") else (w,) if w.endswith(("s", "x")) else (w, f"{w}x") if w.endswith("eau") else (w, f"{w}s")


for _k, _v in SYN_EN.items():
    EXTRA[stem(_k)] |= {stem(x) for x in _v}
for _k, _v in list(SYN_FR.items()):
    for _w in _plurals(_k):
        SYN_FR.setdefault(_w, _v)
        EXTRA[stem(_w)] |= {stem(x) for x in _v}
FRENCH = {stem(_w) for _w in SYN_FR} - {"pay", "base", "stock", "file"}      # said by their English words: "factures" is an invoice, no FACTOR (these four are the start of English names too)
FORM = re.compile(r"\d+|\b[0-9a-f]{8,}\b")


_STARS = re.compile(r"(?<![\w*])[\w*][\w.*-]*\*[\w.*-]*(?!\w)|(?<![\w*])\w[\w.-]*\*(?!\w)")      # "srv-lon-*"
_PORT = re.compile(r":\d{2,5}$")


def name_tokens(name: str) -> list[str]:
    """The words of a name (split on _ : . / - and camelCase), as stems; numbers alone are left out."""
    parts = re.split(r"[^A-Za-z0-9À-ÿ]+", re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name or ""))
    return [stem(p) for p in (norm(p) for p in parts) if p and not p.isdigit()]


# (0.18.0) "P&L": two letters alone are no words; "running time" is a duration
_PHRASES = ((re.compile(r"\bp\s?(?:&|and|n)\s?l\b"), "pnl"), (re.compile(r"\b(?:run(?:ning)?|execution|elapsed|processing) times?\b|\btemps (?:d['’ ]?execution|de (?:traitement|calcul))\b"), "duration"),
            # (0.19.1) "did SHOP answer slower than STOCK?", "how long does it take to reply?", "SHOP repond lentement"
            (re.compile(r"\b(?:answer|repl|respond)(?:s|ed|ing|y|ies|ied|ying)? (?:(?:more|less|so|too|very) )?(?=(?:slow|fast|quick)\w*)|\btake(?:s|n)? (?:(?:on average|in average|usually) )?to (?:answer|reply|respond)\b|\btook (?:(?:on average|usually) )?to (?:answer|reply|respond)\b|"
                        r"\brepond(?:s|ent|ait|u)? (?=(?:plus |moins |trop |tres )?(?:lente|vite|rapide)\w*)|\b(?:met|mis|mettent) (?:du temps |longtemps )?a repondre\b"), "response time "))


def one_word(plain: str) -> str:
    """The things said in several words, as the one that data are named with."""
    for rx, w in _PHRASES:
        plain = rx.sub(w, plain)
    return plain


def text_tokens(text: str, most: int = 0) -> list[str]:
    out, most = [], most or TEXT_WORDS
    for w in re.findall(r"[a-z0-9]+", one_word(norm(text))):
        if len(w) > 1 and w not in STOP and not w.isdigit():
            out.append(stem(w))
            if len(out) >= most:
                break
    return out


def every_token(text: str) -> set[str]:
    """(0.20.0) The words of a text that a person wrote for the agent (a rule, the text of an index), all of them: a filter comes after the explanations as often as before."""
    return set(text_tokens(text, 5000))


# (0.19.0) the endings that change from French to English, the word being the same: priorite, categorie, critique, secteur, primaire
_ENDINGS = (("ites", "ity"), ("ite", "ity"), ("ories", "ory"), ("orie", "ory"), ("ique", "ic"), ("iques", "ic"), ("teur", "tor"), ("teurs", "tor"), ("aire", "ary"), ("aires", "ary"), ("ence", "ency"), ("ogie", "ogy"), ("ogies", "ogy"))


def cognates(w: str) -> tuple[str, ...]:
    """The English word that a French one is but for its ending; (): none."""
    return next(((w[:-len(a)] + b,) for a, b in sorted(_ENDINGS, key=lambda x: -len(x[0])) if len(w) > len(a) + 2 and w.endswith(a)), ())


def english(word: Any) -> tuple[str, ...]:
    """The English words of a French one, singular or plural: "serveurs", "pays"."""
    w = norm(str(word or ""))
    return SYN_FR.get(w) or SYN_FR.get(stem(w)) or SYN_FR.get(_masculine(stem(w))) or cognates(w)


def _masculine(w: str) -> str:
    """"annulee", "resolue": annule, resolu."""
    return w[:-1] if len(w) > 4 and w.endswith(("ee", "ue", "ie", "te")) and w not in SYN_FR else w


def others(w: str) -> set[str]:
    """The words that mean the same as this one (a stem): "echec" is fail, failure, error."""
    return (SYNONYMS.get(w) or set()) | (EXTRA.get(w) or set()) | (EXTRA.get(m) or set() if (m := _masculine(w)) != w and m in SYN_FR else set()) | {stem(x) for x in cognates(w)}


@functools.lru_cache(maxsize=8192)
def family(w: str) -> set[str]:
    """(0.19.1) The other stems of the same word: "trade" and the "trad" of trading, "ship" and "shipp", "deliver" and "delivery", "connect" and "connection". An ending is cut without
    knowing what was before it, so nothing in the index of the pricing said "price". To compare words (meaning), never
    to search: "trades" would find all that is of a trading region."""
    out = set()
    if len(w) >= 5 and w[-1] == "e" and w[-2] not in "aeiou":
        out.add(w[:-1])
    elif len(w) >= 4 and w[-1] not in "aeiouy":
        out.add(w + "e")
        if w[-1] == w[-2]:
            out.add(w[:-1])
        elif w[-1] in "bdglmnprt" and w[-2] in "aeiou" and w[-3] not in "aeiou":
            out.add(w + w[-1])
        if len(w) >= 6:
            out |= {w + "y", w + "ion"}
    if len(w) >= 7 and w[-1] == "y" and w[-2] not in "aeiou":
        out.add(w[:-1])
    if len(w) >= 8 and w.endswith("ion"):
        out.add(w[:-3])
    return out


@functools.lru_cache(maxsize=4096)
def meaning(w: str) -> frozenset[str]:
    """(0.19.0) A word (a stem) and every one that means the same, in both directions: "fail" and "echec"."""
    back = {x for some in (SYNONYMS, EXTRA) for x, same in some.items() if w in same or w in {stem(y) for y in same}}
    return frozenset({w, *(stem(x) for x in others(w)), *(stem(x) for x in back), *family(w)})


@functools.lru_cache(maxsize=4096)
def canonical(w: str) -> str:
    """(0.19.0) A word (a stem) as the one that says exactly the same in English: "echec" is fail. Never a near one: "revenue" finds the orders, it is not their
    number."""
    return next((stem(some[0]) for x, some in SYN_FR.items() if w in (x, stem(x)) or _masculine(w) == x), w)


# (0.19.0) what is asked to be done, at the head of a sentence: never a part of a name ("analyse the shop dashboard"). "Open tickets", "read latency"
# are names: such a word asks only before an article.
_KIND = r"(?:(?:please|pls|hello|hi|hey|bonjour|salut|svp|merci de|kindly|now|ok|and|et)\W+)*(?:(?:can|could|would|will) you\s+(?:please\s+)?|(?:i|we) (?:want|need|would like)(?: you)? to\s+|(?:let'?s|help me(?: to)?)\s+|" \
        r"(?:peux|pouvez|pourrais|pourriez)[- ](?:tu|vous)\s+(?:me\s+)?|(?:je|j')\s*(?:veux|voudrais|aimerais)\s+)?"
_DO = r"analy[sz]e[rz]?|summari[sz]e|describe|inspect|investigate|verify|explore|examine|assess|diagnose|troubleshoot|resume[rz]?|resumer|decri[st]|decrire|decrivez|inspecte[rz]?|examine[rz]?|regarde[rz]?|controle[rz]?|etudie[rz]?|diagnostique[rz]?"
_MAY = r"open|read|list|review|display|report|check|show|get|print|summary of|analysis of|analyse d[eu]|ouvr(?:e|ir|ez)|li[st]|lire|lisez|synthese d[eu]|resume d[eu]"
REQUEST = re.compile(rf"^\W*{_KIND}(?:(?:{_DO})\b|(?:{_MAY})\b(?=\s+(?:the|this|that|these|my|our|me|all|a|an|on|at|le|la|les|l'|ce|cette|mon|ma|mes|notre|nos|un|une)\b))", re.I)


def without_request(question: str) -> str:
    """The question without what it asks to do: "the shop dashboard". The whole when nothing else is said."""
    rest = REQUEST.sub("", question, count=1).strip()
    return rest if re.search(r"\w", rest) else question


# (0.19.0) "tickets opened yesterday", "orders placed today": the record came then, which is what its date says. No condition: a ticket opened yesterday may be
# closed today, and STATUS = OPEN counted a quarter of them. In French the same word says the state too ("tickets ouverts"): it is an event when a day is said.
_ARRIVED = re.compile(r"\s*\b(?:newly\s+|just\s+)?(?:opened|created|placed|raised|submitted|registered|logged|recorded|lodged|issued)\b", re.I)
_ARRIVE = re.compile(r"\s*\b(?:ouvert|cr[e\u00e9]{2}|pass[e\u00e9]|soumis|enregistr[e\u00e9]|[e\u00e9]mis|saisi|d[e\u00e9]pos[e\u00e9])(?:e?s?)\b", re.I)


_ONE_OF_TWO = re.compile(r"\b(?:and|or|et|ou)\s+@|@\s+(?:and|or|et|ou)\s+(?!(?:when|how|who|why|what|which|where|quand|comment|qui|pourquoi|the|le|la|les|by|par)\b)\w+(?:ed|e|es|s)\b", re.I)      # (0.22.0) "opened or closed": without the first one, "claims or closed" was asked
_DATED = {"date", "time", "at", "on", "ts", "timestamp", "day", "heure", "jour"}      # OPENED_DATE says when it came: the same thing


def arrived(question: str, dated: bool) -> str:
    """The question without the word that only says that the records came. It stays when the data hold it: a status CREATED, a field OPENED_BY (not OPENED_DATE). `dated`: a day
    or a period is said."""
    ix = index()

    def held(word: str) -> bool:
        w = norm(word)
        return w in ix.values or any(w in (said := re.split(r"[^a-z0-9]+", n.lower())) and not _DATED & set(said) for n in ix.names if w in n.lower())

    for rx in (_ARRIVED, *([_ARRIVE] if dated else [])):
        if (m := rx.search(question)) and not re.search(r"(?:[=:]|\b(?:bien|mal|comment|s.est|c.est|se sont))\s*$", question[:m.start()], re.I) and not _ONE_OF_TWO.search(question[:m.start()] + " @" + question[m.end():]) and not held(m.group(0).split()[-1]):
            rest = " ".join((question[:m.start()] + " " + question[m.end():]).split())
            question = rest if words_of(rest) else question
    return question


def words_of(question: str, names: Iterable[str] = ()) -> list[str]:
    """The words of a question that can name data, as stems; those that only ask are dropped when others remain. `names`: the words of the names of the
    indices: "reports" asks nothing there, it is what is asked about (0.19.0)."""
    every = [stem(w) for w in re.findall(r"[a-z0-9]+", one_word(without_request(norm(question)))) if len(w) > 1 and w not in STOP and w not in EMPTY and not w.isdigit()]
    every = list(dict.fromkeys(every))
    own = [w for w in every if w not in ASKING or w in RECORDS and w in names]
    return (own or every)[:16]


# words of every day that also name records
RECORDS = {stem(w) for w in "report reports alert alerts incident incidents issue issues ticket tickets event events rapport rapports alerte alertes".split()}


@functools.lru_cache(maxsize=4096)
def _a_kind(w: str) -> bool:
    from supagent.light.entities import family_of

    return any(family_of(x) is not None for one in (w, *english(w)) for x in (one, one[:-1] if one.endswith("s") else one))


def _beside_a_name(q: str, start: int, end: int) -> bool:
    """"the server srv-3", "the SHOP application": the word at this place says what the name beside it is."""
    near = [*re.findall(r"([\w][\w.:@/-]*)\W{1,3}$", q[:start]), *re.findall(r"^\W{1,3}([\w][\w.:@/-]*)", q[end:])]
    return any(re.search(r"\w[_.:@-]\w|\d", x) or len(x) > 1 and x.isupper() and not q.isupper() for x in near)


def names_a_kind(w: str) -> bool:
    """(0.20.1) "server", "serveurs", "application", "job": the kind of the thing that is named beside it, never a value by itself, whatever label has a value of this name."""
    return _a_kind(norm(w))


def subject_words() -> set[str]:
    """The words of the names of the indices, and the French ones of the records they hold: "les rapports", of an index of reports."""
    names = index().index_words
    return set(names) | {w for w in RECORDS if others(w) & set(names)}


def histogram(name: str) -> str:
    """The name that the parts of a histogram share."""
    return re.sub(r"_(?:bucket|sum|count)$", "", name)


ALIKE = 5                                                    # metrics that differ by their first word only, from this number: one is offered, and the answer says it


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
    # (0.19.0) the sources: an index with its fields, a metric (a histogram is one: its _bucket, _sum and _count)
    places_of: list[tuple[int, str, str]] = field(default_factory=list)      # (database, "index" | "metric", name)
    place_at: dict[tuple[int, str, str], int] = field(default_factory=dict)
    rare: dict[tuple[int, str, str], float] = field(default_factory=dict)      # (0.22.0) (database, index, field) -> the percent of the records that have it, for the fields that most have not
    place: array = field(default_factory=lambda: array("i"))                 # doc -> its source, -1: a dashboard
    own_words: dict[str, set[int]] = field(default_factory=dict)             # a word -> the sources with it as one of their values
    shown_words: dict[str, set[int]] = field(default_factory=dict)           # -> the sources whose panels have it in their title
    place_boost: dict[int, float] = field(default_factory=dict)
    daily: set[int] = field(default_factory=set)              # the metrics of the figures everybody asks: as good as shown on a panel
    ends: Any = None                                         # Counter: the names of metrics without their first word (alike)
    servers: dict[str, tuple[str, ...]] = field(default_factory=dict)      # (0.21.0) srv-3 -> its writings, (srv-3, srv-3.example.com), in small letters and without the ports
    twins: dict[str, list[str]] = field(default_factory=dict)      # (0.21.0) app-1 -> [app-1.london, app-1.paris]: several machines with one name
    index_words: set[str] = field(default_factory=set)       # the words of the names of the indices
    late_names: set[str] = field(default_factory=set)        # (0.20.1) the names that light.lookup found, and that were not learned before
    asked: dict[tuple[int, str, str], tuple[float, frozenset[str]]] = field(default_factory=dict)      # (0.20.1) (source, label, name) -> the metrics that hold it, asked of the data themselves
    phrases: dict[str, str] = field(default_factory=dict)    # (0.22.0) "night batch" -> the value as it is known here (night batch, NIGHT_BATCH): a name of several words
    things: dict[int, set[str]] = field(default_factory=dict)      # (0.22.0) length -> the names of things in one word (applications, teams, desks): what a misspelt name can be
    late: dict[str, array] = field(default_factory=dict)     # (0.20.0) the words after the first TEXT_WORDS of a text that a person wrote -> docs; until the end of the building

    # ---- building
    def source(self, source: int, kind: str, name: str) -> int:
        key = (source, kind, histogram(name) if kind == "metric" else name)
        at = self.place_at.get(key)
        if at is None:
            at = self.place_at[key] = len(self.places_of)
            self.places_of.append((source, kind, name))
        elif kind == "metric" and name.endswith("_bucket"):    # (the part that gives the average, the median, the p95 and the number)
            self.places_of[at] = (source, kind, name)
        return at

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
        at = -1 if kind not in ("metric", "index", "field") else self.source(source, "metric" if kind == "metric" else "index", parent if kind == "field" else name)
        self.place.append(at)
        if at >= 0 and boost != 1.0 and boost > self.place_boost.get(at, 0.0):
            self.place_boost[at] = boost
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
            if kind == "index":
                self.index_words |= own
        return doc

    def done(self) -> None:
        self.vocab = sorted(self.in_name)
        self.said_values -= self.subjects
        for t, post in self.late.items():                      # (0.20.0) "heavy", at the end of a long description: found when nothing else says it; the other words rank as before
            if t not in self.in_name and t not in self.in_text and t not in self.own_words and t not in self.values:
                self.in_text[t] = post
        self.late = {}

    # ---- asking
    def _idf(self, n: int) -> float:
        return math.log(1.0 + len(self.idents) / max(1, n))

    def _expansions(self, w: str) -> list[tuple[str, float]]:
        out = [(w, W_NAME)]
        syn = others(w)
        out += [(s, W_SYN) for s in syn if s != w]
        if len(w) >= 3 and w not in FRENCH:                   # the start of a word: mem -> memory, conn -> connection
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

    def rank(self, words: Iterable[str], things: Iterable[str] = (), sources: set[int] | None = None, near: Iterable[int] = (), limit: int = 8) -> list[tuple[int, str, str, float]]:
        """(0.19.0) The sources a question is about, the best first: [(database, "index" | "metric", name, score)]; 1.0: all its words are in the
        name. `things`: the values it names (srv-7, RISK); `near`: supagent_object ids, the nearest by meaning first.
        Among 100,000 metrics of exporters the rare words decide, and what the team's dashboards show comes before what nobody looks at."""
        some: list[tuple[float, dict[int, float]]] = []
        place, kinds = self.place, self.kinds
        name_kinds = (KINDS.index("metric"), KINDS.index("index"))
        for w in dict.fromkeys(words):
            worth: dict[int, float] = {}

            def give(at: int, v: float) -> None:
                if at >= 0 and v > worth.get(at, 0.0):
                    worth[at] = v
            for t, how in self._expansions(w):
                part = 1.0 if t == w else S_OTHER if how == W_SYN else S_START
                for doc in self.in_name.get(t, ()):
                    give(place[doc], part * (S_NAME if kinds[doc] in name_kinds else S_FIELD))
                for at in self.own_words.get(t, ()):
                    give(at, part * S_VALUE)
                if how == W_PREFIX:
                    continue
                for at in self.shown_words.get(t, ()):
                    give(at, part * S_SHOWN)
                for doc in self.in_text.get(t, ()):
                    give(place[doc], part * S_TEXT)
            if worth:
                some.append((math.log(1.0 + len(self.places_of) / len(worth)), worth))
        for v in things:
            its = things[v] if isinstance(things, dict) else self.values.get(str(v).lower(), ())      # (0.22.0) (`places`: under every writing of a server, srv-3 and SRV-3.EXAMPLE.COM)
            held = {at for how, source, _n, parent, _v in its if (at := self.place_at.get((source, "index" if how == "field" else "metric",
                                                                                                          parent if how == "field" else histogram(parent)))) is not None}
            if held:
                some.append((math.log(1.0 + len(self.places_of) / len(held)) / 2, dict.fromkeys(held, S_FIELD)))
        total = sum(idf for idf, _w in some) or 1.0
        score: dict[int, float] = defaultdict(float)
        for idf, worth in some:
            for at, v in worth.items():
                score[at] += idf * v / S_NAME / total
        by_ident: dict[int, int] = {}
        for n, ident in enumerate(near):
            by_ident.setdefault(int(ident), n)
        if by_ident:
            order: dict[int, int] = {}
            for doc, ident in enumerate(self.idents):
                if ident in by_ident and place[doc] >= 0:
                    order[place[doc]] = min(order.get(place[doc], 99), by_ident[ident])
            for n, at in enumerate(sorted(order, key=lambda a: order[a])):
                score[at] += S_MEANING * max(0.0, 1.0 - n / 8)

        def final(at: int) -> tuple:
            source, kind, name = self.places_of[at]
            return score[at] * (0.75 + 0.25 * self.place_boost.get(at, DAILY if at in self.daily else 1.0)), kind == "index", name, -source      # (0.21.0) of two databases with the same metric, always the same one: the first that was added
        best = heapq.nlargest(limit * 40, (at for at in score if sources is None or self.places_of[at][0] in sources), key=final)
        out, seen, asked = [], set(), {*words, *(t for v in things for t in name_tokens(str(v)))}
        for at in best:
            source, kind, name = self.places_of[at]
            same = {(kind, form_of(name))} | ({("alike", t)} if kind == "metric" and (t := self.alike(name)) and not set(name_tokens(name.partition("_")[0])) & asked else set())
            if not same & seen:                                # the same metric in two databases, disk_io_sda and disk_io_sdb, pay_errors_total and shop_errors_total: once
                out.append((source, kind, name, round(final(at)[0], 4)))
            seen |= same
        return out[:limit]

    def alike(self, name: str) -> str:
        """(0.19.0) "_errors_total" when many applications have this metric, each with its own first word; "": this name is one of its kind."""
        if self.ends is None:
            self.ends = Counter(n.partition("_")[2] for _s, k, n in self.places_of if k == "metric")
        end = name.partition("_")[2]
        return f"_{end}" if end and self.ends[end] >= ALIKE else ""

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
                    out.append(self.hit(doc, 100.0 * max(1.0, self.boosts[doc]), 1.0, exact=True))
        out.sort(key=lambda h: -h.score)
        return out

    def naming(self, noun: str) -> set[int]:
        """(0.19.0) The sources with a field that names these things: JOB, JOB_NAME for "job" (a stem)."""
        field_ = KINDS.index("field")
        return {self.place[d] for d in self.in_name.get(noun, ()) if self.kinds[d] == field_ and [t for t in name_tokens(self.names[d]) if t not in ("name", "id", "label", "nom")] == [noun]}

    def called(self, noun: str, sources: set[int]) -> list[str]:
        """(0.22.0) The indices whose name says this noun (a stem): osagg-deals for "deal"."""
        index_ = KINDS.index("index")
        return list(dict.fromkeys(self.names[d] for d in self.in_name.get(noun, ()) if self.kinds[d] == index_ and self.sources[d] in sources))

    def learn(self, name: str, places: Iterable[tuple[str, int, str, str, str]], metrics: dict[tuple[int, str], set[str]] | None = None) -> None:
        """(0.20.1) A name that the data were just asked for (light.lookup): known from now on, like those that were learned. The lists that are learned are cut, and most of the
        servers of a large company are not in them. `metrics`: {(source, label): the metrics that hold it}, which says where its CPU is read."""
        if len(self.asked) > 5000:                             # (many people, many names: as much as this, then again from the beginning)
            for x in self.late_names:
                self.values.pop(x, None)
            self.asked.clear()
            self.late_names.clear()
        key = name.strip().lower()
        if key not in self.values:
            self.late_names.add(key)
        have = self.values.setdefault(key, [])
        have += [p for p in places if p not in have]
        for (source, label), some in (metrics or {}).items():
            self.asked[(source, label.lower(), key)] = (time.monotonic(), frozenset(some))

    def servers_like(self, stars: str, sources: set[int] | None = None) -> list[tuple[str, int, str, str, str]]:
        """(0.21.0) Where the servers of "srv-lon-*" are written, as `places` says it for one of them; []: there is none."""
        from supagent.light import hosts

        rx, out = hosts.like(stars), {}
        for short, ways in self.servers.items():
            for w in ways if rx.fullmatch(short) or any(rx.fullmatch(x) for x in ways) else ():
                for p in self.values.get(w, ()):
                    if hosts.is_server(p[2]) and (sources is None or p[1] in sources):
                        out.setdefault(p[:4], (*p[:4], stars))
        return self.strongest(list(out.values()))

    def held_by(self, source: int, label: str, names: Iterable[str]) -> frozenset[str] | None:
        """The metrics of this source that hold one of these names in this label, asked of the data less than an hour ago; None: they were not asked."""
        known = [some for name in names for at, some in [self.asked.get((source, label.lower(), name)) or (0.0, None)] if some is not None and time.monotonic() - at < 3600]
        return frozenset().union(*known) if known else None

    def writings(self, value: str) -> tuple[str, ...]:
        """(0.21.0) Every way this server is written here, in small letters: srv-3, srv-3.example.com; of all of them for "srv-*". Another name: itself."""
        from supagent.light import hosts

        low = str(value).strip().lower()
        if "*" in low:
            rx = hosts.like(low)
            return tuple(dict.fromkeys(w for short, ways in self.servers.items() if rx.fullmatch(short) or any(rx.fullmatch(x) for x in ways) for w in (short, *ways)))
        return tuple(dict.fromkeys((low, *(self.servers.get(hosts.key(low)) or ()))))

    def filled(self, p: tuple[str, int, str, str, str]) -> float:
        """(0.22.0) The percent of the records of its index that have this field; 100: nearly all of them, or a label of a metric."""
        return self.rare.get((p[1], p[3], p[2]), 100.0) if p[0] == "field" else 100.0

    def strongest(self, found: list[tuple[str, int, str, str, str]]) -> list[tuple[str, int, str, str, str]]:
        """(0.22.0) A value that several fields of one index hold is of the field that its records have: seen, an application that was looked for in the category of one step of one job, which
        one record in a hundred has, beside APPLICATION. The fields that are as good stay (a transfer FROM and TO a region)."""
        if len(found) < 2 or not self.rare:
            return found
        full = self.filled
        top: dict[tuple[str, int, str], float] = {}
        for p in found:
            top[(p[0], p[1], p[3])] = max(top.get((p[0], p[1], p[3]), 0.0), full(p))
        return [p for p in found if full(p) * RARER >= top[(p[0], p[1], p[3])]]

    def fields_of(self, source: int, index: str) -> list[str]:
        """The names of the fields of an index."""
        at, kind = self.place_at.get((source, "index", index), -1), KINDS.index("field")
        return [n for n, k, p in zip(self.names, self.kinds, self.place) if p == at and k == kind] if at >= 0 else []

    def indices(self, words: Iterable[str], sources: set[int], named_by: str = "", among: str = "") -> list[str]:
        """(0.19.0) The indices with one of these words in their name (shop-orders for "order"), or with a field that names these things. `among`: this
        word brings the ones that also have it first."""
        kind = KINDS.index("index")
        at = {self.place[d] for w in words for d in self.in_name.get(w, ()) if self.kinds[d] == kind} | (self.naming(named_by) if named_by else set())
        found = [self.places_of[a] for a in at if a >= 0 and self.places_of[a][0] in sources]
        return [name for _s, _k, name in sorted(found, key=lambda x: (among not in name_tokens(x[2]), len(x[2]), x[2]))]

    def panels_of(self, what: str, limit: int = 6) -> list[Hit]:
        """The panels that read "metric:x", "index:y" or "field:y/f": one step along the relationships."""
        return [self.hit(d) for d in self.used.get(what.lower(), [])[:limit]]

    def _of_several_words(self, question: str) -> list[tuple[int, int, str]]:
        """(0.22.0) [(from, to, the value)]: "night batch", "back office" typed as two words. Only one word was ever looked up: the queue was lost, and "batch" was read as something else. Not when
        a dashboard, an index or a metric has all these words in its name: "the market data feed" is that one."""
        said, out, i = [(m.start(), m.end(), norm(m.group(0))) for m in re.finditer(r"[^\W_]+", question)], [], 0
        while i < len(said) - 1:
            for n in (4, 3, 2):
                some = said[i:i + n]
                if len(some) == n and (key := self.phrases.get(" ".join(x[2] for x in some))) and not any(question[a[1]:b[0]].strip() for a, b in zip(some, some[1:])) and not self._is_a_name([x[2] for x in some]):
                    out.append((some[0][0], some[-1][1], key))
                    i += n - 1
                    break
            i += 1
        return out

    def _is_a_name(self, words: list[str]) -> bool:
        held = [set(self.in_name.get(stem(w), ())) for w in words]
        return any(KINDS[self.kinds[d]] in ("board", "panel", "index", "metric") for d in set.intersection(*held))

    def has_field(self, words: Iterable[str], noun: str) -> bool:
        """(0.22.0) An index of these things (the jobs) has a field whose name says all these words: MEMORY_USED_BYTES."""
        held = [set(self.in_name.get(w, ())) for w in words]
        its, field_ = {self.place[d] for d in self.in_name.get(noun, ()) if KINDS[self.kinds[d]] == "index"}, KINDS.index("field")
        return bool(held and its) and any(self.kinds[d] == field_ and self.place[d] in its for d in set.intersection(*held))

    def _of_the_series(self, label: str) -> list[tuple[str, int, str, str, str]]:
        """(0.22.1) D-3, where D-1 and D-2 were learned: the same field holds it. A few values only are learned, and a label that was not one of them was left out without a word."""
        near = [k for k in (f"{label[0].lower()}{sign}{n}" for sign in "-+" for n in range(1, 10)) if k in self.values]
        return list(dict.fromkeys((*p[:4], label.upper()) for k in near for p in self.values[k])) if len(near) >= 2 else []

    def misspelt(self, word: str) -> str | None:
        """(0.22.0) The one thing known here that is a slip of the fingers away: "orchd" for the application orchid. None: there is none, or there are several.
        The words of a language are not all known here: most of those that look like a name end in another way ("prise", "pris" and PRISK), so the first and the last letter must be right."""
        from supagent.light.spelled import slips

        n, near = len(word), []
        for size in range(max(4, n - 2), n + 3) if n >= 4 else ():
            for w in self.things.get(size, ()):
                if (w[0] == word[0] or w[:2] == word[1::-1]) and ((far := slips(word, w)) == 1 and (sorted(w) == sorted(word) or n >= 5 and w[-1] == word[-1]) or far == 2 and min(n, size) >= 8 and w[-1] == word[-1]):
                    near.append((far, w))
        near.sort()
        return near[0][1] if near and (len(near) == 1 or near[1][0] > near[0][0]) else None

    def places(self, question: str, sources: set[int] | None = None) -> dict[str, list[tuple[str, int, str, str, str]]]:
        """The values of the data the question names: {"risk": [("field", source, "APPLICATION", "batch-jobs", "RISK")]}."""
        from supagent.light import stated
        from supagent.light.entities import family_of, is_thing
        from supagent.light.resources import WORDS as RESOURCE_WORDS

        out: dict[str, list[tuple[str, int, str, str, str]]] = stated.places(question or "", self, sources)      # (0.20.1) "POSITION_LABEL = D": as it is typed
        typed = {w.lower() for w in out}
        said = re.findall(r"[a-z0-9]+", norm(question or ""))
        for m in reversed(list(_STARS.finditer(question or "")) if "*" in (question or "") else []):      # (0.21.0) "srv-lon-*": all the servers that are written so
            if found := self.servers_like(m.group(0), sources):
                out[m.group(0)] = found
                question = f"{question[:m.start()]} {question[m.end():]}"
        question = re.sub(r"(?i)\b((?:long|longest|longer|short|shortest|slow|slowest))[- ]running\b", r"\1", question or "")      # (0.19.0) the longest running jobs: no status = RUNNING
        for a, b, key in self._of_several_words(question):
            if (w := question[a:b]).lower() not in typed and (found := [p for p in self.values.get(key, ()) if sources is None or p[1] in sources]):
                out[w] = self.strongest(found)
                question = f"{question[:a]}{' ' * (b - a)}{question[b:]}"
        for m in re.finditer(r"[\w](?:[\w.:@/-]|\+(?=\d))*[\w]", question or ""):      # (0.22.1) D+1, as D-1
            w = m.group(0)
            if w.lower() in typed or w in out or len(w) < 2:
                continue
            found = [p for p in self.values.get(w.lower()) or self.values.get(_PORT.sub("", w.lower()), ()) if sources is None or p[1] in sources]      # (0.21.0) (srv-3:9100: the server srv-3)
            if not found and "+" not in question[max(0, m.start() - 1):m.start()] and re.fullmatch(r"[A-Za-z][+-]\d{1,3}", w):
                found = [p for p in self._of_the_series(w) if sources is None or p[1] in sources]
            if found and w.isalpha() and w.islower() and names_a_kind(w):      # (0.20.1) "the cpu of the server srv-3": what srv-3 is, no application = server; "on the app or on the web": a channel
                found = [] if _beside_a_name(question, m.start(), m.end()) else [p for p in found if family_of(p[2]) is None]
            named = w.isupper() and not question.isupper() and any(p[4] == w for p in found)      # (0.19.0) written as the data write it: WEB, a channel, whatever title has "web"
            if not named and not re.search(r"[\d_]", w) and stem(norm(w)) in self.titles:
                continue                                       # "Shop jobs": the word of a title, not a value to keep
            if w.isalpha() and not w.isupper() and stem(norm(w)) in RESOURCE_WORDS and not any(set(name_tokens(p[2])) & {stem(x) for x in said} for p in found):
                continue                                       # (0.16.1) "and memory?": the server's, not the error category MEMORY
            if len(said) >= 5 and w.islower() and w.isalpha():      # (0.14.3) "somebody new here": no status = NEW; "status new" is one
                before, after = question[:m.start()], re.match(r"\W*(\w+)?", question[m.end():]).group(1)
                where = w not in STOP and _WHERE.search(before) is not None and (after is None or norm(after) in STOP or stem(norm(after)) in ASKING)      # "cpu by server in emea": where, also when a dashboard's text says emea
                beside = w not in STOP and stem(norm(w)) not in EVERYDAY | ASKING and after is not None and stem(norm(after)) in self.index_words and stem(norm(w)) not in self.index_words      # (0.19.1) "did the apac jobs finish last night?": just before what is counted
                own = stem(norm(w))                            # (0.19.0) "all amer servers": a word that no name and no text has is no word of the language
                found = [p for p in found if is_thing(p[2]) or where and own not in EVERYDAY and not set(name_tokens(p[2])) & STATE_WORDS or set(name_tokens(p[2])) & set(said) or beside and not set(name_tokens(p[2])) & STATE_WORDS or (own not in self.in_name and own not in self.in_text and own not in STOP and own not in EVERYDAY and
                                                                                                                         not set(name_tokens(p[2])) & STATE_WORDS)]      # ("failed runs and their duration": of the first one only, the form says it)
            elif found and len(said) > 1 and w.islower() and stem(norm(w)) in EVERYDAY:      # (0.19.1) "what is new?", "new orders": no status NEW of the trades; "new trades" is one
                about = {stem(x) for x in said}
                found = [p for p in found if is_thing(p[2]) or about & {stem(x) for x in name_tokens(p[2]) + name_tokens(p[3])}]
            sure = w.isupper() or bool(re.search(r"[\d_.:-]", w)) or stem(norm(w)) not in ASKING
            if found and sure and (norm(w) not in STOP or w.isupper() and not question.isupper()):      # (0.19.0) "FR and DE": Germany, no French "de"; IT, BE, ON too
                out[w] = self.strongest(found)
        return out


# --------------------------------------------------------------------------------------------- #
# building it from the tables
# --------------------------------------------------------------------------------------------- #
SAME_FIELD = 12                                                # (0.22.0) indices of one database that have a field with this name and this value: so many are known, those of the dashboards first. It was one:
#                                                                "the runs of srv-3" went to another index that has EXEC_HOST too, the only one that was known to hold srv-3


def _place(p: tuple[str, int, str, str, str]) -> tuple:
    return p[:4] if p[0] == "field" else p[:3]                 # (thousands of metrics have the label `instance`: once is enough)


def _signature() -> str:
    from supagent.models import BoardCard, KObject

    a = db.session.query(sa.func.count(KObject.id), sa.func.max(KObject.id), sa.func.max(KObject.updated_at)).filter(
        KObject.kind.in_(("metric", "index", "field")), KObject.gone_at.is_(None)).one()
    b = db.session.query(sa.func.count(BoardCard.id), sa.func.max(BoardCard.id), sa.func.max(BoardCard.seen_at)).one()
    db.session.commit()                                       # no connection of Superset's pool is held
    from supagent.light import names

    return "|".join(str(x) for x in (*a, *b, names.signature()))


# what an exporter or a program says of itself: thousands of series that nobody asks for, unless a panel shows one or its name is written
ITSELF = re.compile(r"(?:go|promhttp|scrape|python_gc|python_info|net_conntrack|nodejs|process)_|.*_(?:exporter|collector|scrape|scrapes|build_info)(?:_|$)")
DAILY = 1.25


def build(signature: str = "") -> Index:
    """The index of what the tables hold now (columns read, never objects: 100,000 names in about a second)."""
    from supagent.models import BoardCard, KObject

    t0 = time.time()
    ix = Index(signature=signature or _signature())
    cards = db.session.query(BoardCard.id, BoardCard.system, BoardCard.board, BoardCard.panel, BoardCard.board_title,
                             BoardCard.folder, BoardCard.title, BoardCard.about, BoardCard.uses).order_by(
        BoardCard.system, BoardCard.board, BoardCard.place, BoardCard.id).all()
    from supagent.light import indices, resources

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
    everybody = resources.all_metrics()
    q = (db.session.query(KObject.id, KObject.source_id, KObject.kind, KObject.parent, KObject.name,
                          KObject.description, KObject.backend_help, KObject.synonyms, KObject.verified, KObject.description_source)
         .filter(KObject.kind.in_(("metric", "index", "field")), KObject.gone_at.is_(None))
         .order_by(KObject.id).yield_per(5000))
    for oid, source, kind, parent, name, description, help_, synonyms, verified, by_whom in q:
        key = f"field:{parent}/{name}" if kind == "field" else f"{kind}:{name}"
        boost = (1.0 + min(0.6, 0.25 * math.log2(1 + shown[key.lower()])) if key.lower() in shown else 1.0) * \
            (1.1 if verified else 1.0)
        if kind == "metric" and boost == 1.0 and name not in everybody and ITSELF.match(name):
            boost = 0.5
        text = " ".join(str(x) for x in (description, help_, " ".join(map(str, synonyms or []))) if x)
        words = text_tokens(text) if text else []
        by_people = text if by_whom == "curated" else " ".join(map(str, synonyms or []))
        after = set(text_tokens(by_people, WRITTEN_WORDS)) - set(words) if by_people else ()
        if kind == "field":
            words = words + name_tokens(parent or "")
        doc = ix.add(kind, oid, source or 0, name, parent or "", name_tokens(name), words, boost)
        for t in after:
            ix.late.setdefault(t, array("I")).append(doc)
        if kind == "metric" and name in everybody:
            ix.daily.add(ix.place[doc])
    known = {(kind, name.lower()): [] for _s, kind, name in ix.places_of}
    for at, (_s, kind, name) in enumerate(ix.places_of):
        known[(kind, name.lower())].append(at)
        if name.endswith("_bucket"):
            for part in ("_sum", "_count"):
                known.setdefault((kind, name.lower()[:-7] + part), []).append(at)
    for _cid, _system, _board, panel, board_title, _folder, title, _about, uses in cards:
        for u in spread(uses) if panel else ():
            what, _s, name = str(u).partition(":")
            for at in known.get(("index", name.partition("/")[0]) if what == "field" else (what, name), ()):
                for t in name_tokens(title or ""):
                    ix.shown_words.setdefault(t, set()).add(at)
    _values(ix, shown)
    ix.done()
    db.session.commit()
    ix.seconds = round(time.time() - t0, 2)
    log.info("supagent: the finder's index: %s, %d values, %.1f s", ix.count, len(ix.values), ix.seconds)
    return ix


RARER = 5                                                      # a field that five times fewer records have is not the one that is meant
_ADDRESS = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}(?::\d{2,5})?")      # (0.21.0) a server that has no other name


def _values(ix: Index, shown: dict[str, int]) -> None:
    """The values the fields and the labels hold (applications, hosts, statuses): value -> where. The fields of the
    indices on the dashboards first; a label of the same name has much the same values in every metric: the label of a
    few metrics is read. VALUES_MAX in all."""
    from supagent.models import KObject

    from supagent.light import hosts
    from supagent.light.entities import PORT, is_thing

    n = 0
    seen: dict[tuple[str, int, str, str], int] = {}
    at_: set[tuple[str, int, str, str, str]] = set()
    ported: list[tuple[str, tuple[str, int, str, str, str]]] = []
    machines: dict[str, dict[str, list[tuple[str, int, str, str, str]]]] = {}      # (0.21.0) srv-1 -> {srv-1: its places, srv-1.example.com: its places}, without the ports
    whole: dict[str, bool] = {}                               # the names of things are all kept, the others' first ones
    server: dict[str, bool] = {}

    def keep(kind: str, source: int, name: str, parent: str, stats: Any) -> None:
        nonlocal n
        held = (stats or {}).get("values") or []
        if kind == "field" and held and isinstance(full := (stats or {}).get("filled_pct"), (int, float)) and full < 100.0 / RARER:
            ix.rare[(source, parent, name)] = float(full)
        if name not in whole:
            whole[name] = is_thing(name)
        for v in held if whole[name] else held[:VALUES_PER_FIELD]:
            s = str(v).strip().lower()
            if not 1 < len(s) <= 80 or re.fullmatch(r"[\d.,:+-]+", s) and not (_ADDRESS.fullmatch(s) and hosts.is_server(name)):
                continue
            key = (s, source, kind, name)
            times = seen.get(key, 0)
            if times and (kind != "field" or times >= SAME_FIELD or n >= VALUES_MAX // 2 or (*key, parent) in at_):      # (0.22.0) (the servers of the runs and those of the loads, both in EXEC_HOST)
                continue
            if n >= VALUES_MAX:
                ix.values_cut = True
                return
            seen[key] = times + 1
            if kind == "field":
                at_.add((*key, parent))
            if name not in server:
                server[name] = hosts.is_server(name)
            if server[name]:
                machines.setdefault(hosts.parts(s)[0], {}).setdefault(PORT.sub("", s), []).append((kind, source, name, parent, str(v).strip()))
            elif kind == "label" and PORT.search(s):
                ported.append((PORT.sub("", s), (kind, source, name, parent, str(v).strip())))
            ix.values.setdefault(s, []).append((kind, source, name, parent, str(v).strip()))
            if whole[name] and s.isalpha() and 4 <= len(s) <= 24:
                ix.things.setdefault(len(s), set()).add(s)
            elif not server[name] and len(s) <= 40 and not s.isalnum() and re.fullmatch(r"[^\W\d_]{2,}(?:[ _-]+[^\W_]+){1,3}", s):
                ix.phrases.setdefault(" ".join(re.findall(r"[a-z0-9]+", norm(s))), s)
            if not whole[name] and s.isalpha() and len(s) <= 20:
                ix.said_values.add(stem(norm(s)))
                at = ix.place_at.get((source, "index" if kind == "field" else "metric", parent if kind == "field" else histogram(parent)))
                if at is not None:
                    ix.own_words.setdefault(stem(norm(s)), set()).add(at)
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
    ix.servers = {short: tuple(ways) for short, ways in machines.items()}
    for short, ways in machines.items():                      # (0.21.0) asked by any of its writings, a server is found wherever it is written in another one
        full = [w for w in ways if w != short]
        if len(full) > 1:                                     # (several machines with one name: each has its own places, and the short name says none of them)
            ix.twins[short] = sorted(full)
        for some in [[w] for w in full] if len(full) > 1 else [[short, *full]]:
            mine = list({_place(p): p for w in some for p in reversed(ways.get(w, []))}.values())[::-1]
            for w in some if mine else ():
                have = ix.values.setdefault(w, [])
                have += [p for p in mine if _place(p) not in {_place(h) for h in have}]
    alone = {s for s, _place in ported if s not in ix.values}     # srv-1:9100 and no other label or field with srv-1: asked as srv-1
    for s, place in ported:
        if s in alone:
            ix.values.setdefault(s, []).append(place)


_LOCK = threading.Lock()
_BUILDING = threading.Event()
_STATE: dict[str, Any] = {"index": None, "checked": 0.0}


def _rebuild(app: Any, signature: str, before: Index) -> None:
    """`before`: the index that was old when this was asked for, never the one in place when the thread gets its turn (a test's of another database, seen twice)."""
    try:
        with app.app_context():
            try:
                new = build(signature)
                with _LOCK:
                    if _STATE["index"] is before:              # (0.19.0) a learning built a newer one meanwhile: it stays
                        _STATE["index"] = new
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
            threading.Thread(target=_rebuild, args=(current_app._get_current_object(), sig, ix), daemon=True,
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
                from supagent.knowledge.search import search

                box["found"] = [f["ref"] for f in search(question, limit, ("metric", "field", "index"))]
            except Exception:  # pylint: disable=broad-except
                log.debug("supagent: the search by meaning failed", exc_info=True)
            finally:
                db.session.remove()

    t = threading.Thread(target=work, daemon=True, name="supagent-meaning")
    t.start()
    let_go()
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
