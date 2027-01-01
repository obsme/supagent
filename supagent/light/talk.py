"""(0.16.1) The conversation: what a question leaves out is in the ones before it.

"cpu usage of srv-1", then "and memory?", "and srv-2?", "which one is higher?", "yesterday?": each is made whole by the code before
anything is looked for: the thing (a server), the subject (what is asked of it), the period, or the few things named so far when
they are compared. What only the words tell is left to the LLM, which is given the questions before."""

from __future__ import annotations

import re
from typing import Any, Iterable

from supagent.knowledge.words import norm, stem

THINGS = 6                 # the last things named in the chat, kept with the answer
TURNS = 3                  # exchanges the LLM is given
LEANS = re.compile(r"^\W*(?:and|et|also|aussi|then|what about|how about|same|qu'en est[- ]il|quid|idem|pareil|now|maintenant|ok)\b|"
                   r"\b(?:it|its|their|them|there|this one|that one|these|those|(?:the|this|that) (?:same )?(?:server|host|machine|node|application|app|one)|"
                   r"son|sa|ses|leurs?|(?:ce|cette|le meme|la meme) (?:serveur|machine|application)|celui[- ]ci|celle[- ]ci)\b")
COMPARE = re.compile(r"\b(?:which (?:one|of (?:them|the two|these|those))|both|(?:the|these|those) two|between them|compare(?:d|s)?|versus|vs|than|"
                     r"les?quels?|laquelle|lesquelles|(?:les|ces) deux|entre (?:eux|elles)|comparer?|comparez)\b")
_OF_COMPARING = {stem(w) for w in "higher lower bigger smaller larger highest lowest more less than both two one compare versus vs difference between them which higher worse better worst best "
                 "them they their same server servers also then".split()} | {stem(w) for w in "haut bas eleve elevee grand petit deux difference entre meme lequel laquelle serveur serveurs aussi alors pire meilleur".split()}
_ASKED = re.compile(r"\bwhat (?:did|have|had) i (?:just )?(?:ask|say|said)(?:ed)?\b|\bwhat (?:was|were) (?:my|the) (?:\w+ )?questions?\b|\bmy (?:first|last|previous) question\b|"
                    r"\b(?:qu'est[- ]ce que|que) (?:je t'ai|je vous ai|t'ai[- ]je|vous ai[- ]je) (?:\w+ )?demande\w*|\bma (?:premiere|derniere) question\b|\bquelles? (?:etait|etaient|sont) mes? questions?\b")
_SUM_UP = r"\b(?:summar\w+|recap\w*|sum(?: (?:it|this|that|all|everything))? up|resume[rz]?|synthese)\b"
_ALL_OF_IT = r"(?:\W*\b(?:it|this|that|these|all|everything|the|of|me|for|please|findings|results|answers|figures|tout|cela|ca|moi|stp|svp|les|des|du|resultats|reponses|chiffres)\b)*\W*"
_LINKED = re.compile(r"\b(on|of|with|for|about|to|sur|de|avec|pour) (?:it|this|that|them|lui|elle|\u00e7a|celui-ci|celle-ci)\b", re.I)
RECAP = re.compile(_SUM_UP + r".{0,40}\b(?P<chat>chat|conversation|discussion|we (?:have )?(?:said|found|saw|seen|looked)|this talk|echange|qu'on a)\b|"
                   + _SUM_UP + _ALL_OF_IT + r"(?P<far>so far|jusqu'ici|until now)?\W*$")        # (0.19.0) "a summary of the failed jobs so far today" is asked of the data


def of_chat(plain: str, begun: bool = True) -> bool:
    """The conversation itself is asked to be summed up. `begun`: False, nothing was asked before: "a summary" alone is then one of the production."""
    m = RECAP.search(plain)
    return m is not None and (begun or bool(m.group("chat") or m.group("far"))) and not re.search(r"\w", re.sub(r"\b(?:can|could|would|will|you|please|now|and|then|ok|give|make|write|me|a|an|short|quick|brief|the|peux|tu|pouvez|vous|fais|faites|donne|donnez|moi|un|une|le|petit|bref|s'il|te|plait|maintenant)\b", " ", plain[:m.start()]))


def subject(words: list[str]) -> list[str]:
    """The words of a new subject: neither those that compare nor those that only point at what was said."""
    return [w for w in words if w not in _OF_COMPARING]


_POLITE = (r"(?:(?:ok|okay|and|now|then|so|but|also|please|pls|can|could|would|will|you|i|i'd|we|want|need|like|to|do|give|show|get|make|run|check|me|us|it|et|mais|puis|alors|maintenant|aussi|svp|stp|peux|peut|pouvez|"
           r"pourrais|tu|vous|on|je|j'ai|veux|voudrais|besoin|de|d'|fais|faire|faites|donne[rz]?|montre[rz]?|affiche[rz]?|refais|refaire|moi|nous|exactly|exactement|just|juste)\b[\s,.:'-]*)*")
_SAME_NOUN = r"(?:\s+(?:things?|questions?|requests?|quer(?:y|ies)|info(?:rmation)?s?|checks?|lists?|tables?|analysis|figures?|numbers?|details?|report|choses?|demandes?|requetes?|listes?|tableaux?|analyses?|chiffres?|verifications?))?"
_THE_SAME = re.compile(rf"^\W*{_POLITE}(?:(?:the\s+|la\s+|le\s+|les\s+)?(?:(?:very\s+)?same|memes?){_SAME_NOUN}|pareil(?:le(?:ment)?)?|idem|ditto|likewise|repeat(?:\s+(?:it|that|this))?|redo(?:\s+(?:it|that|this))?|refai(?:s|re|tes)(?:[- ](?:le|la|ca))?)"
                       r"(?=\W*$|\W+(?:but|mais|for|pour|with|avec|on|sur|of|du|des?|d'|by|par|in|dans|en|at|chez|only|just|seulement|instead|again|please|svp|stp|yesterday|today|last|this|since|hier|aujourd'hui|ce|cette|la semaine|le mois|depuis)\b|\W+[\w.:/-]*[\d_][\w.:/-]*)"
                       r"(?:\W+(?:but|mais|again|please|svp|stp)\b)*\s*[,:]?")
_THIS_ONE = re.compile(rf"^\W*{_POLITE}(?:for\s+|pour\s+|about\s+|on\s+|with\s+|avec\s+|sur\s+)?(?:this|that|ce(?:lui|lle))(?:\s+(?:one|server|host|machine|app(?:lication)?|job|serveur)|[- ](?:ci|la))\W+(?=[\w])")


_FOR_ALL = re.compile(r"^(?:for|pour|on|sur|of|de|with|avec)\s+(?:all|every|each|tous|toutes|chaque)\s+(?:of\s+)?(?:the\s+|our\s+|les\s+|nos\s+)?([a-z]+?)s?\W*$")


def the_same(q: str, french: bool, names: Any) -> str:
    """(0.20.1) "Do the same for SHOP", "can you give me the same thing for SHOP?", "fais pareil pour SHOP", "et celui-ci : srv-3 ?": the answer before, of this one. Seen: "same for SHOP" was
    understood and "do the same for SHOP" gave how SHOP goes. Written in the words that all the readings of a follow-up know. `names`: whether a text names a thing."""
    plain = norm(q)
    if len(plain) != len(q):
        return q
    if (m := _THE_SAME.match(plain)) is not None:
        rest = re.sub(r"\s+", " ", re.sub(r"[\s,]+\b(?:but|mais)\b", " ", f" {q[m.end():]}", flags=re.I)).strip()
        if (every := _FOR_ALL.match(norm(rest))) is not None:      # ("same for all the servers": one line for each)
            return f"{'et par' if french else 'and by'} {every.group(1)}"
        return f"{'pareil' if french else 'same'} {rest}".strip()
    if (m := _THIS_ONE.match(plain)) is not None and names(q[m.end():]):
        return f"{'et pour' if french else 'and for'} {q[m.end():].strip()}"
    return q


def asked_before(q: str, history: list[dict], french: bool) -> str | None:
    """"What did I ask you first?": from the chat itself. None: another question."""
    plain = norm(q)
    mine = [" ".join(str(m.get("content") or "").split())[:300] for m in history if m.get("role") == "user" and m.get("content")]
    summed = of_chat(plain, bool(mine))
    if not summed and not _ASKED.search(plain):
        return None
    if not mine:
        return "C'est votre première question dans cette conversation." if french else "This is your first question in this chat."
    if summed:
        return summary(history, french)
    first, last = re.search(r"\b(?:first|premiere?|debut)\b", plain), re.search(r"\b(?:last|previous|just|before|derniere?|precedente?|avant)\b", plain)
    if first or last or len(mine) == 1:
        said = mine[0] if first else mine[-1]
        return (f"Votre {'première' if first else 'dernière'} question : « {said} »" if french else f"Your {'first' if first else 'last'} question: \"{said}\"")
    return ("Vos questions dans cette conversation :" if french else "Your questions in this chat:") + "\n\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(mine[-15:], 1))


def _listed(block: str, most: int = 3) -> str:
    """The first lines of a list or of a table, in one: "Failed jobs STOCK: 810; average duration: 5.46 min"."""
    rows = [x.strip() for x in block.strip().split("\n")]
    if rows and all(x.startswith(("- ", "* ")) for x in rows):
        out = [x[2:].strip() for x in rows]
    elif len(rows) > 2 and all(x.startswith("|") for x in rows):
        out = [f"{cells[0]}: {', '.join(x for x in cells[1:] if x)}" for cells in ([c.strip() for c in x.strip("|").split("|")] for x in rows[2:])]
    else:
        return ""
    return "; ".join(out[:most]) + (" \u2026" if len(out) > most else "")


def _result(answer: str) -> str:
    """What an answer says first, that is its result, and what it found unusual: neither its table, its titles nor its notes."""
    blocks = re.split(r"\n\s*\n", answer or "")
    parts = [" ".join(p.split()) for p in blocks]
    said = [p for p in parts if p and not re.match(r"[|#>`]|[-*] |\*[^*]|(?:\*\*)?(?:Not read|Non lu|Source)\b", p)]
    first = next((re.sub(r"\s*\*\*[^*]+\*\*\s*:$", "", p) for p in said if not p.endswith(":") or "**" in p), "") or next((_listed(b) for b in blocks if _listed(b)), "")
    odd = next((p for p in said if p != first and re.match(r"\*\*(?:Unusual|Inhabituel)", p)), "")
    out = " ".join(x if len(x) <= 300 else x[:300].rsplit(" ", 1)[0] + "\u2026" for x in (first, odd) if x)
    return out + "**" * (out.count("**") % 2)                 # (a bold name cut in two)


def summary(history: list[dict], french: bool, most: int = 12) -> str:
    """(0.19.0) The conversation in short: each question with the result it got, as they were written. The LLM took 28 seconds for it, and added conclusions of its own."""
    done, asked = [], ""
    for m in history:
        text = str(m.get("content") or "")
        if m.get("role") == "user":
            asked = " ".join(text.split())[:200]
        elif asked and not of_chat(norm(asked)) and not _ASKED.search(norm(asked)) and (got := _result(text)):
            done.append((asked, got))
            asked = ""
    if not done:
        return "Aucune r\u00e9ponse dans cette conversation pour l'instant." if french else "No question of this chat has an answer yet."
    head = "**Cette conversation, en bref**" if french else "**This conversation in short**"
    left = len(done) - most
    more = "" if left <= 0 else (f" (les {most} derni\u00e8res questions)" if french else f" (the last {most} questions)")
    return f"{head}{more}:\n\n" + "\n".join(f"- *{q}*: {got}" for q, got in done[-most:])


def alike(a: tuple[str, str], b: tuple[str, str]) -> bool:
    """Two (label or field, value) that name things of the same kind, under any of its names: a new server replaces the last one."""
    from supagent.light.entities import atlas, bare, family_of, plain_name

    if a[0].lower() == b[0].lower():
        return True
    if family_of(a[0]) is not None and family_of(a[0]) == family_of(b[0]):
        return True

    def kinds(x: tuple[str, str]) -> set[str]:
        v, own = bare(x[1]), plain_name(x[0])
        return {k.key for k in atlas().kinds.values() if v in k.values and any(plain_name(h.name) == own for h in k.holders)}
    return bool(kinds(a) & kinds(b))


def replaced(old: dict[str, str], new: dict[str, str]) -> dict[str, str]:
    """What the last answer was limited to, with the things now asked in the place of those of their kind."""
    return {**{k: v for k, v in old.items() if not any(alike((k, v), n) for n in new.items())}, **new}


_KINDS = r"(?:server|host|machine|node|application|app|pool|queue|database|db|instance|disk|one|serveur|hote|h\u00f4te|noeud|n\u0153ud|base|file|disque)"
_ITS = re.compile(r"\b(?:its|son|sa|ses)\s+(?=\w)", re.I)
_THEIR = re.compile(r"\b(?:their|leurs?)\s+(?=\w)", re.I)
_IT = re.compile(rf"\b(?P<at>on|of|with|for|about|to|in|sur|de|avec|pour|dans)\s+(?:it|him|lui|elle|celui[- ]ci|celle[- ]ci|(?:this|that|ce|cet|cette)\s+{_KINDS})\b(?!\s+\w+\s+(?:is|was)\b)"
                 rf"|\b(?P<is>is|was|how is|how was|est)\s+(?:it|he|(?:this|that|ce|cet|cette)\s+{_KINDS})\b(?=\s+(?:down|up|slow|slower|full|busy|blocked|alive|healthy|fine|reachable|back|still(?!\s+(?:increas|decreas|ris|grow|go|high|low|normal|unusual)\w*)|lente?|bloqu\w+|satur\w+)\b|\W*$)"
                 rf"|\b(?P<bare>)(?:this|that|cet?|cette)\s+(?P<kind>{_KINDS})\b", re.I)      # "who uses this pool"
_SO = re.compile(r"\s+(?:so|that|too|this|such|si|aussi|tellement|trop)\s+(?:long|high|low|slow|big|large|small|full|busy|bad|many|much|late|old|few|hot|"
                 r"longue?s?|haute?s?|bass?e?s?|lente?s?|[e\u00e9]lev[e\u00e9]e?s?|gros(?:se)?s?|pleine?s?|mauvaise?s?|nombreu(?:x|ses?))\b(?=\W*$)", re.I)
# "split it by channel", "break it down per team", "same but by robot", "how much is that per order?": "by channel", whatever the verb is
_SPLIT_IT = re.compile(r"^\W*(?:(?:and|now|then|ok|so|et|puis|alors|please|can you|could you|(?:peux|pouvez)[- ](?:tu|vous))\b[\s,]+)*(?:split|break|breakdown|group|divide|cut|slice|sort|detail|show|give|display|"
                       r"r[e\u00e9]parti\w*|ventile\w*|d[e\u00e9]coupe\w*|groupe\w*|d[e\u00e9]taille\w*|montre\w*|donne\w*|same|the same|pareil|la m[e\u00ea]me chose|how much|how many|combien)"
                       r"(?:[\s-]+(?:it|that|this|them|these|those|all|me|us|is|are|does|make|makes|the same|down|up|again|but|thing|le|la|les|\u00e7a|ca|cela|moi|fait|mais|the (?:answer|result|figure|number)s?))*\s+(?=(?:by|per|par)\s)", re.I)
_LINK_WORD = re.compile(r"^\W*(?:and|et|also|aussi|then|now|puis|alors|ok|so)\b[\s,]+", re.I)
_THEM = re.compile(rf"\b(?P<at>on|of|with|for|about|to|in|sur|de|avec|pour|dans)\s+(?:them|eux|elles|(?:these|those|ces)\s+{_KINDS}s)\b", re.I)


def _of_kind(word: str, key: str) -> bool:
    """"this machine" is a node, "this app" an application; "this pool" is no server."""
    from supagent.light.finder import english, others
    from supagent.light.linked import ASKED
    from supagent.light.reading import said_by

    kind, own = stem(norm(said_by(key))), stem(norm(word))
    said = {own, *(stem(x) for x in english(own))}
    return own == "one" or kind.startswith(own) or bool(said & {kind, *others(kind)}) or any({norm(word), norm(said_by(key))} <= set(names) for names in ASKED.values())


def _of_this_kind(word: str, first: list[str], last: dict[str, Any]) -> list[str]:
    """"Is that pool full?" after the pools of SHOP: the first pool of that answer, never SHOP. []: nothing of this kind was spoken of."""
    held = [(str(v), k) for t in [last.get("where") or {}, *reversed(remembered(last, {}))] for k, v in t.items()]
    key = next((k for v, k in held if v.lower() == first[0].lower()), "")
    by = next((str(m[1][0]) for m in last.get("measures") or [] if len(m) > 1 and m[1]), "") or str((last.get("plan") or {}).get("by") or "")
    if not key or _of_kind(word, key):
        return first
    if by and by[0] not in "@+" and _of_kind(word, by) and last.get("names"):
        return [str(last["names"][0])]
    return [v for v, k in held if _of_kind(word, k)][:1]


_RANKS = ("first|1st|premier|premiere|1er|1ere", "second|2nd|deuxieme|2e|2eme", "third|3rd|troisieme|3e|3eme", "fourth|4th|quatrieme|4e|4eme", "fifth|5th|cinquieme|5e|5eme")
_NTH = re.compile(rf"\b(?:the|le|la)\s+(?P<nth>{'|'.join(_RANKS)})(?:\s+(?:one|line|{_KINDS}))?(?=\s*(?:$|[?!.,]|(?:is|was|has|had|does|did|slow|down|full|doing|now|today|yesterday|est|a|hier|maintenant)\b))")


_FIRST_FEW = re.compile(r"\b(?:compare|of|for|between|entre|de|pour)\s+(?P<all>(?:the|les)\s+(?:(?:top|first|premiere?s?)\s+(?P<n>\w+)|(?P<n2>\w+)\s+(?:first|premiere?s?))(?:\s+ones)?)(?=\s*(?:$|[?!.,]))")


def of_the_list(q: str, names: list[str]) -> str:
    """"Show me the first one", "what runs on the second?" after a list: the name of this line. The LLM wrote it one time "the first application with problems", which is no name."""
    from supagent.light.several import top_of

    m = _NTH.search(norm(q)) if len(names) > 1 and len(norm(q)) == len(q) else None
    if len(names) > 1 and m is None and len(norm(q)) == len(q) and (few := _FIRST_FEW.search(norm(q))):      # ("the top 3" alone stays a shorter list of the same)
        many = top_of(f"top {few.group('n') or few.group('n2')}")
        return f"{q[:few.start('all')]}{' and '.join(names[:many])}{q[few.end('all'):]}" if 2 <= many <= len(names) else q
    n = next((i for i, some in enumerate(_RANKS) if m and m.group("nth") in some.split("|")), len(names))
    return f"{q[:m.start()]}{names[n]}{q[m.end():]}" if m and n < len(names) else q


_WHO_HAS_MOST = re.compile(r"^\W*(?:(?:and|et)\s+)?(?:which|what|quel(?:le)?s?)\s+(?P<by>[\w.]+)\s+(?:has|have|had|is|are|was|a|ont|est|sont)\s+(?:the\s+|le\s+|la\s+|les\s+)?"
                           r"(?:most|highest|biggest|largest|top|first|plus(?:\s+(?:haute?|elevee?|\u00e9lev\u00e9e?|grande?))?|(?P<low>least|lowest|smallest|fewest|moins))\W*$", re.I)
_WHICH_ONE = re.compile(r"\b(?:which ones?|lequel|laquelle|lesquels|lesquelles)\b(?=\s+(?!of\b|d['e]|parmi\b)\w)", re.I)
_WHICH_FR = {"lequel": "quel", "laquelle": "quelle", "lesquels": "quels", "lesquelles": "quelles"}


def _each(last: dict[str, Any]) -> str:
    """What each line of the last answer was: "application". "": it gave one figure, or one per day."""
    from supagent.light.reading import said_by

    by = next((str(m[1][0]) for m in last.get("measures") or [] if len(m) > 1 and m[1]), "") or str((last.get("plan") or {}).get("by") or "")
    return "" if not by or by[0] in "@+" else said_by(by, bool(last.get("french")))


_TOPS = re.compile(r"highest|worst|most|biggest|largest|longest|slowest|top|first|pire|mauvaise?|haute?|elevee?|grande?|longue?|lente?|premiere?")
_TIMED = re.compile(r"slowest|longest|longue?|lente?")
_IS_TIME = re.compile(r"\b(?:\w*duration\w*|\w*time\w*|\w*latency\w*|delays?|durees?|temps|delais?|\w*seconds\w*)\b")


def _rank_again(rest: str, last: dict[str, Any]) -> bool:
    """"Which one is the slowest?" after a ranking of durations: its first line is the answer, no other figure is looked for."""
    said = [w for w in re.findall(r"[a-z]+", norm(rest)) if w not in ("is", "are", "was", "were", "the", "est", "sont", "etait", "la", "le", "les", "plus", "one")]
    named = " ".join([str(last.get("question") or ""), *((last.get("plan") or {}).get("names") or []), *(str(m[2].get("called") or m[2].get("field") or "") for m in last.get("measures") or [] if isinstance(m[2], dict))])
    return bool(said) and all(_TOPS.fullmatch(w) for w in said) and (not any(_TIMED.fullmatch(w) for w in said) or _IS_TIME.search(norm(named)) is not None)


# "who receives it?", "was it late yesterday?": the thing. "Is it normal?", "when did it start?", "since when is it so high?": what was read of it
_IT_ALONE = re.compile(r"(?<!sum )(?<!make )(?<!got )(?<!how is )\b(?:it|(?<=est-)(?:il|elle))\b(?!\s+(?:\w+\s+)?(?:normal|usual|unusual|abnormal|strange|expected|high|low|bad|worse|better|more|less|possible|true|enough|because|"
                       r"start\w*|beg[aiu]n\w*|happen\w*|occur\w*|mean\w*|increas\w*|decreas\w*|r[io]se\w*|drop\w*|chang\w*|go\w*|come|seem\w*|look\w*|matter\w*|inhabituel\w*|habituel\w*|anormal\w*|bizarre|grave)\b)", re.I)


_PRODUCTION = re.compile(r"\b(?:production|prod|everything|all|platform|plateforme|tout|systems?|systemes?)\b")
_AND_THIS = re.compile(r"^\W*(?:and|et|what about|how about|and what about|et pour)\s+(?:the |le |la |l'|les )?([\w.:/-]+(?: [\w.:/-]+)?)\W*$", re.I)


_IS_IT_WELL = re.compile(r"^\W*(?:(?:and|so|et|ok)\W+)*(?:(?:is|are) (?:it|he|she|they) (?:all )?(?:ok|okay|fine|good|well|right|alright|normal|healthy|stable|working)|(?:est[- ]ce )?qu'?(?:il|elle) va bien|(?:il|elle) va bien|(?:comment )?ca va|c'est ok|tout va bien)\W*$")


_OPENS = re.compile(r"^\W*(?:and|et|what about|how about|qu'en est[- ]il|quid|now|maintenant)\b", re.I)
_A_DAY_LABEL = re.compile(r"[djt](?:[-+]\d{1,3})?", re.I)
_OF_A_DAY = frozenset("label day business working position date cob etiquette jour ouvre ouvrable open calendar".split())


def says_its_field(q: str, words: Iterable[str], where: dict[str, str]) -> bool:
    """(0.22.0) "What about the business-day label D-1?" names the value D-1 and what it is, no new subject: of the answer before. Seen: every record of D-1, of all the applications, after the errors of one."""
    from supagent.light import finder

    if not where or not _OPENS.match(q):
        return False
    of = {t for k in where for t in finder.name_tokens(k)}
    of |= {finder.stem(w) for w in _OF_A_DAY} if any(_A_DAY_LABEL.fullmatch(str(v)) for v in where.values()) else set()
    return all(finder.meaning(w) & of or w in of for w in words)


def same_link(q: str, last: dict[str, Any], known: Any) -> str:
    """(0.19.1) "What is SHOP?", "what runs on srv-3?", then "and STOCK?", "and srv-4?": the same question of the other one, and not how it goes."""
    m, before = _AND_THIS.match(q) if last.get("linked") else None, str(last.get("question") or "").split("; ")[-1]
    if m is None or not known(m.group(1)) or not (at := re.search(rf"(?<!\w){re.escape(str(last['linked']))}(?!\w)", before, re.I)):
        return q
    return before[:at.start()] + m.group(1).strip() + before[at.end():]


def meant(q: str, last: dict[str, Any], status: bool, words_of: Any) -> str:
    """(0.19.0) The question whole: a pronoun is the name it stands for, before anything is looked for. "Which application failed most?", then "show me its errors": the first of
    that answer's ranking; "and their memory?": the few that it showed. After an answer about one thing, "any problem on it?" (`status`) is asked of this thing: a figure ("and its
    memory?") finds it by itself. A word of data before the pronoun is what it stands for ("the failed jobs and their duration")."""
    from supagent.light.linked import LINKS

    if last.get("linked") and _LINKED.search(q):               # (else "how is it?" is of the thing the map was asked about, below)
        return _LINKED.sub(lambda m: f"{m.group(1)} {last['linked']}", q)
    if last.get("linked") and (status or _IS_IT_WELL.search(norm(q))) and not words_of(q) and not _PRODUCTION.search(norm(q)) and str(last["linked"]).lower() not in q.lower():      # (0.19.1) "what is SHOP?", then "is it ok?", "any problem?": of it
        return f"comment va {last['linked']} ?" if last.get("french") else f"how is {last['linked']}?"
    q = of_the_list(q, [str(x) for x in last.get("names") or []])
    q = _SPLIT_IT.sub("", q) if last.get("measures") else q
    q = _SO.sub("", q) if last else q                          # ("since when is it so long?": of what was just read, no new subject)
    m = _WHICH_ONE.search(q) if len(last.get("things") or []) < 2 and (by := _each(last)) else None
    if m and not _rank_again(q[m.end():], last):
        from supagent.light.several import top_of

        few = [str(x) for x in last.get("names") or []][:top_of(str(last.get("question") or ""))]
        of = f" {'de' if last.get('french') else 'of'} {', '.join(few[:-1])} {'et' if last.get('french') else 'and'} {few[-1]}" if len(few) > 1 and not LINKS.search(norm(q)) else ""      # ("top 5 servers by memory", "which one has the most failed jobs?": of the five)
        end = re.search(r"[\s?!.]*$", q).start()
        q, m = f"{q[:m.start()]}{_WHICH_FR.get(m.group(0).lower(), 'which')} {by}{q[m.end():end]}{of}{q[end:]}", None
    if m and _rank_again(q[m.end():], last):
        return "pareil" if last.get("french") else "same"
    if last.get("measures") and (m := _WHO_HAS_MOST.match(q)) and (split := m.group("by")) and not re.match(r"ones?$", split, re.I):      # ("which country has the most?" after the revenue: of it)
        low = " (lowest)" if m.group("low") else ""
        return f"et par {split}{low} ?" if last.get("french") or m.group(0).lower().lstrip().startswith("quel") else f"and by {split}{low}?"
    first = [str(x) for x in last.get("first") or []]
    if not first and (things := remembered(last, {})) and (status or last.get("linked") and _IT_ALONE.search(q) and LINKS.search(norm(q)) or (m := _IT.search(q)) and (_of_kind(m.group("kind"), next(iter(things[-1]))) if m.group("kind") else LINKS.search(norm(q)) or words_of(q))):
        first = [str(next(iter(things[-1].values())))]
    this = re.search(rf"\b(?:this|that|ce|cet|cette)\s+(?P<kind>{_KINDS})\b(?!\s+[\w.:-]*[\d_])", q, re.I)
    if not first and this and norm(this.group("kind")) != "one":      # (0.20.1) "and for this server yesterday?": all the servers were read, though one was spoken of
        first = [str(v) for t in reversed(remembered(last, {})) for k, v in t.items() if _of_kind(this.group("kind"), k)][:1]
    if first and (kind := re.search(rf"\b(?:this|that|these|those|ce|cet|cette|ces)\s+({_KINDS})s?\b", q, re.I)):
        first = _of_this_kind(kind.group(1), first, last)
    if not first:
        return q
    many = f"{', '.join(first[:-1])} and {first[-1]}" if len(first) > 1 else first[0]
    french = bool(re.search(r"\b(?:son|sa|ses|leurs?|lui|eux|elles?|ce|cet|cette|ces)\b", q, re.I))
    for rx, who in ((_ITS, first[0]), (_THEIR, many)):
        if (m := rx.search(q)) and not words_of(q[:m.start()]):
            rest = f"{q[:m.start()]}{q[m.end():]}".rstrip()
            end = re.search(r"[\s?!.]*$", rest)
            return _LINK_WORD.sub("", f"{rest[:end.start()]} {'de' if french else 'of'} {who}{rest[end.start():]}")      # (whole now: no more the follow-up of anything)
    for rx, who in ((_IT, first[0]), (_THEM, many), (_IT_ALONE, first[0])):
        if m := rx.search(q):
            if rx is _IT_ALONE:
                return f"{q[:m.start()]}{who}{q[m.end():]}"
            at = m.group("at") or m.groupdict().get("is") or ""
            return f"{q[:m.start()]}{at}{' ' if at else ''}{who}{q[m.end():]}"
    return q


def remembered(last: dict[str, Any], where: dict[str, str]) -> list[dict[str, str]]:
    """The things named in the chat, the newest last."""
    from supagent.light.entities import is_thing

    out = [dict(t) for t in last.get("things") or [] if isinstance(t, dict)]
    for k, v in where.items():
        if is_thing(k):
            out = [t for t in out if v.lower() not in {str(x).lower() for x in t.values()}] + [{k: v}]
    return out[-THINGS:]


def compared(plain: str, last: dict[str, Any], where: dict[str, str]) -> dict[str, list[str]] | None:
    """{label: [the things to compare]}: the ones the question names with the last one, or the last two of one kind."""
    if not COMPARE.search(plain):
        return None
    things = [next(iter(t.items())) for t in remembered(last, where) if t]
    if not things:
        return None
    key, v = things[-1]
    same = [(k, x) for k, x in things if alike((k, x), (key, v))]
    most = 2 if re.search(r"\b(?:two|deux|both)\b", plain) or where else len(same)
    names = [x for _k, x in same[-most:]]
    return {key: names} if len(names) > 1 else None


def for_llm(history: list[dict], chars: int = 420) -> str:
    """The last exchanges in short: what the question may refer to. Of the answers the last one only: the figures of an older one were given again as those of now."""
    some = [m for m in history if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip()][-2 * TURNS:]
    some = [m for m in some if m["role"] == "user" or m is some[-1]]
    return "\n".join(f"{'user' if m['role'] == 'user' else 'you'}: {' '.join(m['content'].split())[:chars]}" for m in some)


def for_form(history: list[dict], last: dict[str, Any], source: str) -> str:
    """For the form of a question to the data: the questions before, and what the last answer read. No figure: nothing to copy."""
    mine = [" ".join(str(m.get("content") or "").split())[:160] for m in history if m.get("role") == "user" and m.get("content")][-TURNS:]
    if not mine:
        return ""
    out = ["the user asked: " + " | ".join(mine)]
    if source:
        how = next((m[2] for m in last.get("measures") or [] if len(m) > 2 and isinstance(m[2], dict)), {})
        cond = [f"{k}{op}{'|'.join(v)}" for k, op, v in [*(how.get("only") or []), *(how.get("part") or [])]] + [f"{k}={v}" for k, v in (last.get("where") or {}).items()]
        period = (last.get("period") or ["", "", ""])[2]
        out.append(f"the last answer read: {source}" + (f", {how['agg']}" if how.get("agg") else "") + (f", only {', '.join(cond)}" if cond else "") + (f", {period}" if period else ""))
    return "\n".join(out)


_FIRST = {"first": 1, "1st": 1, "premier": 1, "premiere": 1, "second": 2, "2nd": 2, "deuxieme": 2, "seconde": 2, "third": 3, "3rd": 3, "troisieme": 3, "fourth": 4, "quatrieme": 4}
_AROUND = frozenset("the a an one ones le la les l un une celui celle ceux celles de du des of in on at for please svp ok yes oui no non i we mean want it is that this number numero option choice choix je veux dire "
                    "i'd like and et or ou just only seulement".split())


_I_MEAN = re.compile(r"^\W*(?:(?:no|non|nope|sorry|pardon|oops|d[e\u00e9]sol[e\u00e9]e?|well|ah|oh|euh)\b\W+)*(?:(?:i|we)\s+(?:mean|meant|was (?:talking|asking|thinking) (?:about|of)|am (?:talking|asking) about|wanted to say)|"
                     r"(?:je|on)\s+(?:veux|voulais|voulait|veut)\s+dire|je\s+(?:parle|parlais)\s+(?:de|du|des|d['\u2019])|je\s+pensais\s+(?:a|\u00e0|aux?)|c['\u2019]est[- ][a\u00e0][- ]dire)(?!\w)[\s,:]*", re.I)
_NOT_THAT = re.compile(r"[\s,;(]+(?:(?:and|et|but|mais)\s+)?(?:not|pas|rather than|instead of|plut[o\u00f4]t que|non pas|au lieu d[eu])\s.*$", re.I)
_THIS_NOT_THAT = re.compile(r"^\W*(?:the|those|les?|la|ceux|celles)\s[^,;?]{2,60}[,;]\s*(?:not|pas)\s+(?:the|those|les?|la|l['\u2019]|ceux|celles)\b", re.I)
_SORRY = re.compile(r"^\W*(?:(?:no|non|nope|sorry|pardon|oops|my bad|excuse[- ]?(?:me|moi|z-moi)|d[e\u00e9]sol[e\u00e9]e?)\b\W+)+(?=[^,;?]{2,60}[,;]\s*(?:and |et )?(?:not|pas)\s)", re.I)      # "sorry, the transfers, not the runs"
_LEADS = re.compile(r"^(?:the|a|an|those|these|les?|la|l['\u2019]|des|du|de la|ceux|celles)\s*(?<![a-z])(?=\w)|^(?:the|an?|those|these|les?|la|des|du|de la|ceux|celles)\s+", re.I)
_A_QUESTION = re.compile(r"^(?:how|what|which|who|when|where|why|is|are|do|does|did|show|give|list|combien|quel\w*|qui|quand|pourquoi|comment|montre\w*|donne\w*)\b", re.I)


def meaning(q: str) -> str:
    """(0.21.0) "I mean the grid tasks, not the job runs": what is meant, "the grid tasks". "": the person corrects nothing."""
    if (m := _I_MEAN.match(q or "")) is not None:
        said = q[m.end():]
    elif (m := _SORRY.match(q or "")) is not None:
        said = q[m.end():]
    elif _THIS_NOT_THAT.match(q or ""):
        said = q
    else:
        return ""
    cut = _NOT_THAT.search(said)
    said = said[:cut.start()] if cut is not None and cut.start() > 1 else said
    return said.strip(" \t\n.!,;:")


def corrected(q: str, before: str, french: bool, only_names: Any) -> str:
    """(0.21.0) The question before, as the person says now that it was meant: "tasks on srv-3?", then "I mean the grid tasks, not the job runs", is "grid tasks on srv-3?". What it is not is no
    part of what is asked. `only_names(text)`: it holds a name or a date and nothing else, that an ordinary follow-up says too. "": no correction."""
    said = meaning(q)
    if not said:
        return ""
    if _A_QUESTION.match(said) or not before or only_names(said):
        return said
    before = before.split("; ")[-1]
    bare = _LEADS.sub("", said.rstrip(" ?"), count=1)
    if len(bare.split()) > 9 or re.search(r"\b(?:it|its|them|their|ones?|that|which|who|qui|que|ceux|celles)\b", bare, re.I):
        return ""
    mine = {stem(norm(w)) for w in re.findall(r"[^\W\d_]{3,}", bare)}
    at = [m for m in re.finditer(r"[^\s,;?!()]+", before) if stem(norm(m.group(0))) in mine]
    if at and len(at) < len(mine):                            # ("tasks": "compute grid tasks", in its place)
        while len(at) > 1 and before[at[0].end():at[-1].start()].split() != [m.group(0) for m in at[1:-1]]:
            at.pop()
        return f"{before[:at[0].start()]}{bare}{before[at[-1].end():]}"
    if at:
        return before
    end = re.search(r"[\s?!.]*$", before).start()
    return f"{before[:end]} {'dans' if french else 'in'} {said.rstrip(' ?')}{before[end:]}"


def picked(q: str, offered: list[str]) -> str:
    """(0.21.0) The question among those that were offered that this reply chooses: its number, its place, the question itself, or words that one of them only has ("the paris one", "messages").
    "": it chooses none."""
    q = meaning(q) or q                                        # ("I mean the transfers, not the queue")
    plain = " ".join(re.findall(r"[a-z0-9](?:[a-z0-9._:-]*[a-z0-9])?", norm(q)))
    whole = [" ".join(re.findall(r"[a-z0-9](?:[a-z0-9._:-]*[a-z0-9])?", norm(x))) for x in offered]
    if plain in whole:
        return offered[whole.index(plain)]
    words = [w for w in plain.split() if w not in _AROUND]
    if not words or len(words) > 4 or "?" in q.strip()[:-1]:
        return ""
    if len(words) == 1:
        n = int(words[0]) if words[0].isdigit() else len(offered) if words[0] in ("last", "dernier", "derniere") else _FIRST.get(words[0], 0)
        if n or words[0].isdigit():
            return offered[n - 1] if 0 < n <= len(offered) else ""
    own = [{t for w in x.split() for t in [w, *re.split(r"[^a-z0-9]+", w)] if t} for x in whole]
    common = set.intersection(*own) if own else set()
    hits = [i for i, has in enumerate(own) if all(w in has for w in words) and any(w not in common for w in words)]
    return offered[hits[0]] if len(hits) == 1 else ""
