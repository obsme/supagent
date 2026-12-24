"""Questions about links, in the chat (0.14.0): "what runs on srv-3?", "which applications use POOL_03?", "who owns PAYMENTS?",
"quels jobs attendent PNL_EOD?". Answered from the map (light.entities) in one or two seconds, without the LLM: the links are
read from the data at that moment, their shares and their source are said.

A question is one of them when it uses a word of links AND names a thing of the map, and asks no figure ("how many jobs
failed on srv-3?" is read on the dashboards, as before)."""

from __future__ import annotations

import re
from typing import Any

from supagent.knowledge.resolve import norm
from supagent.light import edits
from supagent.light import entities as E
from supagent.light.evidence import HAND, WEAK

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
            w = values.get(E.bare(t)) or (at.also[E.bare(t)].partition("/")[2] if at.also.get(E.bare(t), "").partition("/")[0] == k.key else None)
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
        names = {norm(k.label), norm(k.label).rstrip("s"), norm(k.named), norm(k.named).rstrip("s"), *ASKED.get(k.label, ())}
        if names & said or any(" " in x and norm(x).rstrip("s") in norm(q) for x in (k.label, k.named)):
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
        f" ({g['proof_fr'] if french else g['proof']['word'] + ': ' + g['proof']['why']})" if g["proof"]["level"] in (WEAK, HAND) else f" ({g['why_fr' if french else 'why']})" if g.get("why") else "")


def _spoken(verb: str) -> re.Pattern[str] | None:
    """A verb people wrote on the map, as a question says it: "reads from" is "what does srv-1 read from?" and "what is reading from it?"."""
    first, _s, rest = norm(verb).partition(" ")
    if len(verb) < 4 or not first.isascii():
        return None
    rest = rf"\s+{re.escape(rest)}" if rest else ""
    if first in ("is", "are"):                                # "is fed by"
        return re.compile(rest.replace(r"\s+", r"\b", 1) + r"\b") if rest else None
    base = first[:-3] + "y" if first.endswith("ies") else first[:-2] if re.search(r"(?:ss|sh|ch|x|z)es$", first) else first[:-1] if re.search(r"[^s]s$", first) else first
    stem = base[:-1] if base.endswith("e") else base
    moved = rf"\b(?:{re.escape(stem)}(?:ing|ed)|{re.escape(first)}){rest}\b"
    plain = rf"\b{re.escape(base)}{rest}\b"
    if not rest:                                              # one word may also be a thing or an order: "which host...", "check srv-1"
        kind = any(first in words or base in words for words in ASKED.values())
        plain = rf"\b(?:does|do|did)\b.*{plain}" + ("" if kind else rf"|\b(?:which|what|who)\s(?:\w+\s){{0,3}}?{re.escape(base)}\b")
        moved = rf"\b{re.escape(stem)}ed by\b" if kind else moved
    return re.compile(f"{moved}|{plain}")


def _told(plain: str) -> list[str]:
    """The verbs people wrote on the map that the question uses."""
    says = {str(x.get("says") or "") for x in E.atlas().hand.links if not x.get("hide")}
    return [v for v in sorted(says | {b for b in map(edits.back, says) if not b.startswith("\u2190")}) if (rx := _spoken(v)) is not None and rx.search(plain)]


def by_name(q: str, username: str) -> tuple[str, dict[str, str]]:
    """The question with the other names people gave (WEB-FRONT) written as the names the data know (srv-1), and which ones: every way
    to answer reads the same thing (0.16.0). Only those this user may see."""
    if not any(e.get("also") or e.get("title") for e in edits.current().names.values()):
        return q, {}
    at, viewer, done = E.atlas(), E.Viewer(username), {}
    for other, ref in sorted(at.also.items(), key=lambda x: -len(x[0])):
        key, _s, v = ref.partition("/")
        rx = re.compile(rf"(?<![\w.@/-]){re.escape(other)}(?![\w@/-]|\.\w)", re.I)
        if len(other) < 3 or key not in at.kinds or not rx.search(q) or not viewer.kind(at.kinds[key]):
            continue
        name = viewer.values(at.kinds[key]).get(E.bare(v))
        if name and E.bare(name) != other:
            done[rx.search(q).group(0)] = name
            q = rx.sub(lambda _m, name=name: name, q)
    return q, done


def answer(q: str, username: str, french: bool) -> tuple[str, str, str] | None:
    """(the answer, what was understood, the thing it is about), None: not a question about links."""
    plain = norm(q)
    by_link = LINKS.search(plain)
    if FIGURES.search(plain) or not (by_link or (told := _told(plain))):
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
    if not by_link and not any(g.get("by_hand") and (not wanted or g in asked) for g in groups):
        return None                                           # (their verb, for something else: the data are asked)
    if not wanted:                                            # their verb: what it links, and not the rest
        told = _told(plain) if by_link else told
        asked = [g for g in groups if g.get("by_hand") and g["verb"] in told]
    if wanted and not asked and groups:
        names = ", ".join(_say(E.atlas().kinds[k].named, french).lower() for k in wanted)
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
        sure = [g for g in asked if g["proof"]["level"] not in (WEAK, HAND)]
        if sure:                                              # (one to confirm says it on its own line)
            p = sure[0]
            out[-1] += ". " + (p["proof_fr"][:1].upper() + p["proof_fr"][1:] if french else f"{p['proof']['word'].capitalize()}: {p['proof']['why']}")
    out += ["", _links(refs[:1], french)]
    return "\n".join(out), d["title"] + (" → " + ", ".join(g["label"].lower() for g in asked) if asked else ""), d.get("in_data") or d["title"]      # (the next question is about it: by the name the data know)


def _asks_same(plain: str) -> bool:
    return bool(re.search(r"\b(?:waits?|awaits?|depends?|attend(?:ent)?|dependent)\b", plain))


def _links(refs: list[str], french: bool) -> str:
    from flask import url_for
    from urllib.parse import quote

    base = url_for("ChatView.map_page")
    return " · ".join(f"[{r.split('/', 1)[1]} {'sur la carte' if french else 'on the map'}]({base}#{quote(r, safe='/')})" for r in refs)
