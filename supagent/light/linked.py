"""Questions about links, in the chat (0.14.0): "what runs on srv-3?", "which applications use POOL_03?", "who owns PAYMENTS?",
"quels jobs attendent PNL_EOD?". Answered from the map (light.entities) in one or two seconds, without the LLM: the links are
read from the data at that moment, their shares and their source are said.

A question is one of them when it uses a word of links AND names a thing of the map, and asks no figure ("how many jobs
failed on srv-3?" is read on the dashboards, as before)."""

from __future__ import annotations

import re
from typing import Any

from supagent.knowledge.resolve import norm
from supagent.light import entities as E
from supagent.light.evidence import WEAK

LINKS = re.compile(
    r"\b(?:linked|connected|relate[ds]?|relationships?|relations?|links?|depends?|depending|dependenc(?:y|ies)|waits?|waiting for|awaits?|"
    r"(?:runs?|running|hosted|deployed) on|runs|owns?|owned|owner|belongs?|uses?|using|used by|impact(?:ed|s)?|affected|affects?|blast radius|"
    r"lies?|liee?s?|relie[es]*|liens?|depend(?:ent|ance|ances)?|attend(?:ent)?|tourne(?:nt)? (?:sur|dessus)|sur quel\w* [\w ]{2,30} tourne|tournent|heberge\w*|"
    r"appartien(?:t|nent)|proprietaire|utilis(?:e|ent)|utilisee?s? par|impacte\w*)\b")
FIGURES = re.compile(
    r"\b(?:how many|how much|how long|count|number of|fail\w*|errors?|cpu|memory|ram|disks?|queues?|latency|duration|slow\w*|average|mean|rate|peak|percent\w*|usage|"
    r"used|down|trend|compare\w*|highest|lowest|most|least|top|why|usual\w*|dashboards?|panels?|"
    r"combien|nombre|echecs?|echou\w*|erreurs?|memoire|disques?|files?|duree|lent\w*|moyenne|taux|pics?|plus|moins|pourquoi|tendance|tableaux?)\b|%")
FRENCH = {
    "runs on": "tourne sur", "runs in": "tourne dans", "runs": "fait tourner", "uses": "utilise", "used by": "utilisé par", "owns": "a en charge",
    "belongs to": "appartient à", "goes with": "vu avec", "waits for": "attend", "is awaited by": "est attendu par", "comes after": "vient après",
    "comes before": "vient avant", "is part of": "fait partie de", "holds": "contient",
    "Teams": "Équipes", "Customers": "Clients", "Jobs": "Jobs", "Servers": "Serveurs", "Queues": "Files", "Databases": "Bases de données",
    "Components": "Composants", "Containers": "Conteneurs"}
ASKED = {"Teams": ("team", "teams", "equipe", "equipes", "owner", "owns", "proprietaire", "appartient"), "Servers": ("server", "servers", "serveur", "serveurs", "machine", "machines", "host", "hosts"),
         "Customers": ("customer", "customers", "client", "clients")}
MOST = 12


def things_of(q: str, viewer: E.Viewer) -> list[str]:
    """The refs of the things the question names, in its order: a value of a kind, written whole."""
    at = E.atlas()
    out: list[tuple[int, str]] = []
    plain = norm(q)
    tokens = [(m.start(), m.group(0).rstrip(".:-/")) for m in re.finditer(r"[a-z0-9][\w.:/@-]*", plain)]
    said = {t for _p, t in tokens}
    for k in at.kinds.values():
        if not viewer.kind(k):
            continue
        values = viewer.values(k)
        for pos, t in tokens:
            w = values.get(E.bare(t))
            if w and (len(t) > 3 or re.search(r"\d|_", t) or w in q):
                out.append((pos, f"{k.key}/{w}"))
        for v, w in values.items() if len(values) <= 5000 else ():       # a name of several words
            if " " in v and v.split(" ")[0] in said and re.search(rf"(?<!\w){re.escape(v)}(?!\w)", plain):
                out.append((plain.index(v), f"{k.key}/{w}"))
    out.sort(key=lambda x: x[0])
    seen: set[str] = set()
    best = []
    for pos, ref in out:                                      # one kind for a name: the first of the map
        if str(pos) not in seen:
            seen.add(str(pos))
            best.append(ref)
    return list(dict.fromkeys(best))


def kinds_of(q: str) -> list[str]:
    """The kinds the question asks for ("which applications...", "quels serveurs...")."""
    said = set(re.findall(r"[a-z0-9_]+", norm(q)))
    out = []
    for k in E.atlas().kinds.values():
        names = {norm(k.label), norm(k.label).rstrip("s"), *ASKED.get(k.label, ())}
        if names & said or (" " in k.label and norm(k.label).rstrip("s") in norm(q)):
            out.append(k.key)
    return out


def _say(word: str, french: bool) -> str:
    return FRENCH.get(word, word) if french else word


def _share(x: float, french: bool) -> str:
    return f"{x:g}".replace(".", ",") + " %" if french else f"{x:g}%"


def _group(g: dict[str, Any], french: bool, most: int) -> str:
    name = _say(g["label"], french).lower()
    head = f"{_say(g['verb'], french)}"
    head = head[:1].upper() + head[1:] + f" **{name}**{' ' if french else ''}: "
    if g["error"] and not g["items"]:
        return head + (f"non lu ({g['error']})" if french else f"not read ({g['error']})")
    odd = [i["name"] for i in g["items"] if i["state"]]
    mark = " (inhabituel)" if french else " (unusual)"
    if g["all"]:
        return head + (f"{g['total']} sur {g['of']}, partagé par tous" if french else f"{g['total']} of {g['of']}, shared by all") + (
            f"; {'inhabituels' if french else 'unusual'}{' ' if french else ''}: {', '.join(odd[:4])}" if odd else "")
    some = g["items"][:most]
    alone = len(g["items"]) == 1
    text = ", ".join(i["name"] + (f" {_share(i['share'], french)}" if g["unit"] and not alone and not g["even"] else "") + (mark if i["state"] else "") for i in some)
    rest = g["total"] - len(some)
    return head + text + (((f" et {rest} autres" if french else f" and {rest} more") + ((", à parts égales" if french else ", evenly") if g["even"] else "")) if rest > 0 else "") + (
        f" ({g['proof_fr'] if french else g['proof']['word'] + ': ' + g['proof']['why']})" if g["proof"]["level"] == WEAK else "")


def answer(q: str, username: str, french: bool) -> tuple[str, str, str] | None:
    """(the answer, what was understood, the thing it is about), None: not a question about links."""
    plain = norm(q)
    if not LINKS.search(plain) or FIGURES.search(plain):
        return None
    viewer = E.Viewer(username)
    refs = things_of(q, viewer)
    if not refs:
        return None
    titles = [r.split("/", 1)[1] for r in refs]
    wanted = [k for k in kinds_of(q) if k not in {r.split("/")[0] for r in refs[:1]} or len(refs) == 1 and _asks_same(plain)]
    if len(refs) == 2 and not french:
        got = E.between(refs[0], refs[1], username)
        return got["text"] + "\n\n" + _links(refs, french), " + ".join(titles), titles[0]
    d = E.about(refs[0], username)
    if d is None:
        return None
    groups = [g for g in d["groups"] if g["items"] or g["error"]]
    asked = [g for g in groups if g["kind"] in wanted]
    if wanted and not asked and groups:
        names = ", ".join(_say(E.atlas().kinds[k].label, french).lower() for k in wanted)
        lead = (f"Rien ne relie {d['title']} à : {names}. Ce qui est lu :" if french else f"Nothing read links {d['title']} to: {names}. What is read:")
    else:
        lead = f"**{d['title']}** ({_say(d['kind'], french).lower()})"
        if d["now"]:
            lead += (" · **inhabituel**, 24 dernières heures : " if french else f" · **unusual**, {d['period']}: ") + "; ".join(f"{x['title']}, {x['text_fr' if french else 'text']}" for x in d["now"][:2])
    out = [lead, ""] + [f"- {_group(g, french, MOST if asked else 6)}" for g in asked or groups]
    if not groups:
        out = [f"Aucun lien n'est lu dans les données pour **{d['title']}**." if french else f"No link is read in the data for **{d['title']}**."]
    if d["documents"] and not asked:
        x = d["documents"][0]
        out += ["", f"> {x['text']}", ">", f"> *{x['title']}*"]
    where = "; ".join(dict.fromkeys(g["where"] for g in asked or groups if g["where"]))
    shares = any(g["unit"] and not g["all"] and not g["even"] and len(g["items"]) > 1 for g in asked or groups)
    if where:
        if french:
            where = where.replace("last 24 hours", "24 dernières heures").replace("last 30 days", "30 derniers jours")
        out += ["", ("Source : " if french else "Source: ") + where + ((" (% des documents)" if french else " (% of the documents)") if shares else "")]
        sure = [g for g in asked if g["proof"]["level"] != WEAK]
        if sure:                                              # (one to confirm says it on its own line)
            p = sure[0]
            out[-1] += ". " + (p["proof_fr"][:1].upper() + p["proof_fr"][1:] if french else f"{p['proof']['word'].capitalize()}: {p['proof']['why']}")
    out += ["", _links(refs[:1], french)]
    return "\n".join(out), d["title"] + (" → " + ", ".join(g["label"].lower() for g in asked) if asked else ""), d["title"]


def _asks_same(plain: str) -> bool:
    return bool(re.search(r"\b(?:waits?|awaits?|depends?|attend(?:ent)?|dependent)\b", plain))


def _links(refs: list[str], french: bool) -> str:
    from flask import url_for
    from urllib.parse import quote

    base = url_for("ChatView.map_page")
    return " · ".join(f"[{r.split('/', 1)[1]} {'sur la carte' if french else 'on the map'}]({base}#{quote(r, safe='/')})" for r in refs)
