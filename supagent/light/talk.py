"""(0.16.1) The conversation: what a question leaves out is in the ones before it.

"cpu usage of srv-1", then "and memory?", "and srv-2?", "which one is higher?", "yesterday?": each is made whole by the code before
anything is looked for: the thing (a server), the subject (what is asked of it), the period, or the few things named so far when
they are compared. What only the words tell is left to the LLM, which is given the questions before."""

from __future__ import annotations

import re
from typing import Any

from supagent.knowledge.describe import stem
from supagent.knowledge.resolve import norm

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
RECAP = re.compile(r"\b(?:summar\w+|recap\w*|sum up|resume[rz]?|synthese)\b.{0,40}\b(?:chat|conversation|discussion|we (?:said|found|saw|looked)|so far|this talk|echange|jusqu'ici|qu'on a)\b")


def subject(words: list[str]) -> list[str]:
    """The words of a new subject: neither those that compare nor those that only point at what was said."""
    return [w for w in words if w not in _OF_COMPARING]


def asked_before(q: str, history: list[dict], french: bool) -> str | None:
    """"What did I ask you first?": from the chat itself. None: another question."""
    plain = norm(q)
    if not _ASKED.search(plain):
        return None
    mine = [" ".join(str(m.get("content") or "").split())[:300] for m in history if m.get("role") == "user" and m.get("content")]
    if not mine:
        return "C'est votre première question dans cette conversation." if french else "This is your first question in this chat."
    first, last = re.search(r"\b(?:first|premiere?|debut)\b", plain), re.search(r"\b(?:last|previous|just|before|derniere?|precedente?|avant)\b", plain)
    if first or last or len(mine) == 1:
        said = mine[0] if first else mine[-1]
        return (f"Votre {'première' if first else 'dernière'} question : « {said} »" if french else f"Your {'first' if first else 'last'} question: \"{said}\"")
    return ("Vos questions dans cette conversation :" if french else "Your questions in this chat:") + "\n\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(mine[-15:], 1))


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


def for_llm(history: list[dict], chars: int = 420, whole: bool = False) -> str:
    """The last exchanges in short: what the question may refer to. Of the answers the last one only (`whole`: all): the figures of an
    older one were given again as those of now."""
    some = [m for m in history if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and m["content"].strip()][-(12 if whole else 2 * TURNS):]
    some = [m for m in some if whole or m["role"] == "user" or m is some[-1]]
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
