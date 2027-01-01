"""(0.19.1) A word that nothing here has: "are we using more passes than last week?", where the licences are measured.
The LLM reads the short list of what this platform measures and says which lines this word can mean, never a figure. One line: it is read so, and the answer says it.
Several: the person is asked, once, with a whole question for each. What the person chose is kept for everybody (light.known) and listed in Teach, where it is taken out.
None: as before. The LLM's own choice is never kept: only what a person said."""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable

from supagent.knowledge.words import norm
from supagent.light import asking, finder

log = logging.getLogger(__name__)
LINES, CHOICES, SECONDS = 70, 3, 12.0
# where a question says what it is about: "how many X", "more X", "the X", "on X"
_BEFORE = (r"(?:how many|how much|number of|count of|amount of|level of|more|fewer|less|most|least|many|any|no|the|a|an|our|their|my|your|its|his|her|of|on|for|in|by|per|with|to|each|all|average|mean|total|"
           r"maximum|highest|lowest|biggest|longest|open|new|failed|late|low on|out of|combien de|combien d|nombre de|nombre d|plus de|plus d|moins de|assez de|trop de|les|des|le|la|l|du|de|d|aux|au|un|une|ces|cette|ce|nos|notre|"
           r"leurs?|mes|mon|ma|par|sur|pour|sans|avec|chaque)")
_NO_THING = set("""date dates dated moment hour heure heures jour jours part parts share rest way ways time times lot lots kind kinds sort type types thing things something anything nothing everything someone anyone everyone nobody one ones two three four five six seven eight nine ten
    limit limits quota quotas capacity ceiling limite limites plafond capacite seuil threshold first second third last next same other others another people person problem problems trouble reason reasons cause causes moment beginning start end middle top bottom peak average difference increase decrease change
    changes evolution trend total sum count number amount level value values day days week weeks month months hour hours minute minutes year years night morning evening afternoon today yesterday tonight now question answer
    list detail details summary name names idea help hand case point fact past future whole half quarter all both each every more less most least few many much here there where when why how who what which that this
    these those then than but although though because while since until before after during between among about around over under above below through they them their theirs we us our ours you your yours it its he she him her
    should would could can will shall may might must does did done do has have had having been being was were is are am be get got getting take took taken taking make made making go going gone went come came coming give gave
    given run running ran use used using work working look looking see seen seem seems want wanted need needed left close near far worse worst better best bad good fine okay wrong right sure likely often always never
    ever still already yet again once twice usual usually normal normally mostly mainly quite rather very too also just only even maybe perhaps please thanks
    partie parties chose choses rien tout tous toute toutes fois quand comment pourquoi combien moment debut fin milieu reste sorte genre souci probleme problemes raison raisons cause causes hausse baisse evolution tendance
    difference ecart total somme nombre moyenne niveau valeur jour jours semaine semaines mois annee heure heures minute minutes nuit matin soir hier demain aujourd elle elles ils eux lui leur nous vous moi toi ceci cela ca
    celui celle ceux celles lequel laquelle lesquels lesquelles autre autres meme memes premier premiere dernier derniere pire mieux bien mal plus moins assez trop peu beaucoup encore deja toujours jamais souvent surtout
    etre avoir faire fait faites aller peut peux pris prise prises passe vieux vieille grand grande petit petite mise mis monde gens personne ensemble cours train point liste detail resume avis idee aide sienne siennes conversation discussion chat
    ce cet cette ces quel quelle quels quelles chaque aucun aucune notre votre nos vos leurs mon ton son mes tes ses""".split())
_VERBAL = re.compile(r"(?:ing|ed|er|est|ly|ez|ait|aient|ment|ee|ees)$")
_OF_A_THING = {"new", "open", "opened", "late", "old", "big", "small", "long", "short", "slow", "successful", "nouveaux", "nouvelles", "nouveau", "nouvelle", "gros", "grosse", "petits", "longs"}      # (a word more, and it is the thing)
_ON_ITS_OWN = re.compile(r"\s+(?:one|ones)\b")


def _has(s: str) -> bool:
    """A name, a text or a value has this word (a stem), or one that means the same."""
    ix = finder.index()
    return any(x in ix.in_name or x in ix.in_text or x in ix.said_values or x in ix.own_words or x in ix.shown_words for x in {s} | finder.others(s) | set(finder.meaning(s)))


NOTHING = frozenset(finder.stem(w) for w in _NO_THING) - finder.STATE_WORDS


def unknown(q: str, places: Iterable[str] = (), sources: set[int] | None = None) -> str:
    """The thing this question is about, as it is written, when no name, no text, no value and no word of the team has it. "": every one is known, or it is no thing (a verb, a word of the calculation)."""
    from supagent.light import kpis, known, routing, say

    ix, plain = finder.index(), norm(q.replace("\u2019", "'"))
    held = {t for p in places for t in re.findall(r"[a-z0-9]+", norm(str(p)))}
    from supagent.light import resources
    from supagent.light.agent import TIME_WORD

    plain = TIME_WORD.sub(lambda m: " " * len(m.group(0)), plain)
    if "*" in plain:                                           # (0.21.0) srv-lon-*: names, no word
        plain = re.sub(r"\S*\*\S*", lambda m: "-" * len(m.group(0)), plain)
    subject = False                                            # what the question is about was said, and is known
    ours = resources.WORDS | resources._subjects()      # pylint: disable=protected-access   (databases, sessions, connections: figures that are known by themselves)
    for m in re.finditer(rf"\b{_BEFORE}\b(?=[\s']+[a-z])", plain):
        if m.group(0) == "a" and say.is_french(q):    # ("le job a fini": a verb)
            continue
        if re.search(r"\b(?:temps|duree|delai|time)(?: \w+)?\s+$", plain[:m.start()]):
            continue                                           # ("temps moyen de r\u00e9solution": a length of time, said by light.proof when nothing has it)
        rest = plain[m.end():]
        for _n in range(3):
            x = re.match(r"[\s']+([a-z][a-z-]*)(?![\w-])", rest)
            if x is None:
                break
            w, rest = x.group(1), rest[x.end():]
            if not q.isupper() and re.search(rf"(?<!\w){re.escape(w).upper()}(?!\w)", q):
                break                                          # (CARDPAY is a name, no word: the answer says that nothing has it)
            s = finder.stem(w)
            if re.match(r"\s+(?:times?|delays?|durations?)\b", rest):
                break                                          # ("average resolution time": the same)
            if kpis.went_wrong(w) or s in ix.said_values or w in _OF_A_THING:
                continue                                       # ("failed voyages": of the voyages)
            if len(w) < 3 or w in _NO_THING or s in _NO_THING or w in known.SMALL or s in kpis.OF_HOW | kpis.OF_ALL | kpis.VAGUE or w in held or _VERBAL.search(w) or s in finder.ASKING or s in ours:
                break
            after = re.match(r"\s+([a-z]{3,})\b", rest)
            if _ON_ITS_OWN.match(rest) or after is not None and after.group(1) not in known.SMALL and after.group(1) not in _NO_THING and _has(finder.stem(after.group(1))) or re.search(rf"\b{w[:-1]}\u00e9(?:s|es)?\b", q.lower()):
                break                                          # ("the regulatory reports": of the reports; "a fini", "bloqu\u00e9": no thing)
            if _has(s) or any(_has(finder.stem(y)) for y in finder.english(w)) or ix.places(w) or asking.definitions([s]) or routing.said_in(w, sources):
                subject = True
                break
            if subject or _subject_before(plain[:len(plain) - len(rest) - len(w)]) or re.search(r"\b(?:by|per|par|each|every|chaque)\W+$", plain[:len(plain) - len(rest) - len(w)]):
                return ""                                      # ("failed parcels with a broken label": the parcels are known, the rest is said by light.proof; "by belt": a split)
            return next((y for y in re.findall(r"[^\W\d_]+", q) if norm(y) == w), w)
    return ""


def strangers(q: str, places: Iterable[str] = ()) -> list[str]:
    """(0.22.0) The names that the question gives and that nothing here has: "failed jobs of zephyr". The LLM left them out without a word, and the figure was the one of every application."""
    from supagent.light import kpis, known, resources
    from supagent.light.agent import TIME_WORD

    held = {t for p in places for t in re.findall(r"[a-z0-9]+", norm(str(p)))}
    plain = TIME_WORD.sub(lambda m: " " * len(m.group(0)), norm(q.replace("\u2019", "'")))
    out = []
    for m in re.finditer(r"\b(?:of|for|on|from|pour|de|du|sur|chez)\s+(?:(?:the\s+)?(?:app|application|team|desk|appli|equipe)\s+)?([a-z][a-z-]{3,})(?![\w-])(?=\s*(?:$|[?.,!;]|\b(?:and|or|et|ou|by|per|par|in|on|at|dans|since|depuis|this|last|cette|ce|la|today|yesterday|tonight|now|hier|aujourd|maintenant|between|entre|is|are|was|were|have|had|has)\b))", plain):
        w = m.group(1)
        s = finder.stem(w)
        if w in held or w in _NO_THING or s in NOTHING or w in known.SMALL or w in _OF_A_THING or _VERBAL.search(w) or s in finder.ASKING | finder.EVERYDAY | resources.WORDS or s in kpis.OF_HOW | kpis.OF_ALL | kpis.VAGUE or kpis.went_wrong(w):
            continue
        if not _has(s) and not any(_has(finder.stem(y)) for y in finder.english(w)) and not finder.index().places(w) and not asking.definitions([s]):
            out.append(next((y for y in re.findall(r"[^\W\d_][\w-]*", q) if norm(y) == w), w))
    return out


def _subject_before(plain: str) -> bool:
    """What the question is about was said before, and it is known here."""
    ix = finder.index()
    return any((s := finder.stem(w)) in ix.index_words and s not in finder.ASKING and w not in _NO_THING for w in re.findall(r"[a-z]{3,}", plain))


def lines(sources: set[int]) -> list[str]:
    """What is measured here, in plain words: the figures of the servers, the names the team taught, the kinds of things, the indices, then the metrics that the team looks at. At most LINES."""
    from superset import db

    from supagent.light import kpis, resources, routing
    from supagent.light.entities import atlas
    from supagent.models import KObject

    ix = finder.index()
    out = [f"{x} (servers)" if not re.search(r"server|oracle|postgres", x, re.I) else x for x in resources.readable(sources)[:18]]
    out += [r.words[0] for r in routing.current()[1] if not r.off][:12]
    out += [k.named.lower() for k in atlas().kinds.values() if len(k.values) > 1][:14]
    names = kpis.index_names(sources)
    rows = db.session.query(KObject).filter(KObject.source_id.in_(sorted(sources) or [0]), KObject.kind == "index", KObject.gone_at.is_(None)).all()
    rows.sort(key=lambda o: -float((o.stats or {}).get("docs") or 0))
    for o in rows[:25]:
        text = re.sub(r"^(?:Probably|Sans doute)[ ,:]+", "", " ".join(str(o.description or "").split()))
        out.append(" ".join(re.split(r"[-_.]+", names.get(o.name, o.name))).lower() + (f": {text[:50].rsplit(' ', 1)[0]}" if len(text) > 8 else ""))
    seen: set[str] = set()
    best = sorted((at for at, (source, kind, _n) in enumerate(ix.places_of) if kind == "metric" and source in sources), key=lambda at: (-ix.place_boost.get(at, 1.0), at not in ix.daily, len(ix.places_of[at][2])))
    for at in best:
        name = re.sub(r"_(?:total|bucket|sum|count|created|seconds|bytes)\b", "", ix.places_of[at][2])
        plain = " ".join(name.split("_")).lower()
        if plain not in seen and len(out) < LINES:
            seen.add(plain)
            out.append(plain)
    return list(dict.fromkeys(out))[:LINES]


TOOL = [{"type": "function", "function": {"name": "can_mean", "description": "The lines of the list that this word can mean in this question.", "parameters": {"type": "object", "properties": {
    "lines": {"type": "array", "maxItems": CHOICES, "items": {"type": "integer"}, "description": "their numbers, the most likely first; empty when none is about it"}}, "required": ["lines"]}}}]
SYSTEM = ("A person asks about a platform, with a word that this platform does not have. You get the list of what it measures. Say which lines this word means in this question: another name people give to "
          "the same thing. The most likely first, and a second or a third one only when the word can really mean it too. No line about the same thing: an empty list. Never the nearest one by default: "
          "the weather is no line about servers.")


def can_mean(llm: Any, q: str, word: str, some: list[str], told: Any = lambda usage: None) -> list[str]:
    """The lines (in plain words, without their description) that this word can mean, at most CHOICES; []: none, or no answer in time."""
    from supagent.llm import bounded

    here = "\n".join(f"{n}. {x}" for n, x in enumerate(some, 1))      # (first, and always the same: a local LLM server reads it once)
    try:
        with bounded(llm, SECONDS):
            msg = llm.form([{"role": "system", "content": f"{SYSTEM}\nLINES\n{here}"}, {"role": "user", "content": f"QUESTION: {q[:300]}\nWORD: {word}"}], TOOL, 80, '{"lines":[3]}')
        told(getattr(llm, "last_usage", None))
    except Exception as ex:  # pylint: disable=broad-except   (the question goes on without it)
        from supagent.runner import Cancelled

        if isinstance(ex, Cancelled):
            raise
        log.info("supagent: the word %r was not looked for: %s", word, str(ex)[:200])
        return []
    got = re.findall(r"\d+", " ".join(str((c.get("function") or {}).get("arguments")) for c in msg.get("tool_calls") or []) or str(msg.get("content") or ""))
    return list(dict.fromkeys(re.sub(r"\s*(?::.*|\(servers\))$", "", some[int(n) - 1]) for n in got[:CHOICES] if 0 < int(n) <= len(some)))


def put(q: str, word: str, means: str) -> str:
    """The question with these words in place of that one."""
    return re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", lambda _m: means, q, count=1)


_NUMBER = {"first": 1, "1st": 1, "premier": 1, "premiere": 1, "second": 2, "2nd": 2, "deuxieme": 2, "seconde": 2, "third": 3, "3rd": 3, "troisieme": 3}
_LEAD = re.compile(r"^(?:(?:no|yes|well|non|oui|ok|sorry|pardon)\b[ ,]*)?(?:(?:i|we) (?:mean|meant|want)|it is|it's|they are|these are|that is|that's|je (?:veux dire|parle)|ce sont|c'est|il s'agit)?\s*(?:about|de|des|du|the|les?|la|our|nos)?\s+", re.I)
_ASKS = re.compile(r"\b(?:how|what|which|who|why|when|where|is|are|was|were|did|does|do|show|give|compare|combien|quel\w*|pourquoi|quand|comment|est-ce|qui)\b")


def reply(q: str, asked: dict[str, Any], dated: bool = False) -> str:
    """What the person says that the word means: the option chosen (its question, its number, its name), or a few words of their own. "": it is another question."""
    plain, options = norm(q).strip(" ?.!\"'"), [str(x) for x in asked.get("options") or []]
    for x in options:
        if plain in (norm(x).strip(), norm(put(str(asked.get("question") or ""), str(asked.get("word") or ""), x)).strip(" ?.!\"'")):
            return x
    m = re.fullmatch(r"(?:the |le |la |number |numero |no |n° ?|option )?(\w+)(?: one)?", plain)
    n = (int(m.group(1)) if m.group(1).isdigit() else _NUMBER.get(m.group(1), 0)) if m is not None else 0
    if 1 <= n <= len(options):
        return options[n - 1]
    said = _LEAD.sub("", f"{' '.join(q.split())}", count=1).strip(" ?.!\"'\u201c\u201d") if _LEAD.match(q) else q.strip(" ?.!\"'\u201c\u201d")
    if dated or q.rstrip().endswith("?") or _ASKS.search(norm(said)) or not 1 <= len(said.split()) <= 6 or m is not None and m.group(1).isdigit():
        return ""
    return said if any(_has(finder.stem(norm(w))) for w in re.findall(r"[^\W\d_]{3,}", said)) else ""
