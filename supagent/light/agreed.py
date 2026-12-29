"""(0.20.0) What a person says of their words in the conversation, used for the rest of it: "a bad job is a job FAILED or KILLED", "by long I mean more than
2 hours", "only PROD from now on".

It is read again from the messages of the conversation at each question: nothing is stored, and nobody else is given it (what the whole team means is
written in Teach). A meaning goes to the LLM with the definitions of the team, before them, when the question has its words. A condition for all that
follows is put at the end of each question, as if it had been typed there."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable

from supagent.knowledge.words import norm
from supagent.light import finder

MOST = 6                                                       # meanings kept of one conversation, the last ones
_FOR_US = r"(?:(?:for (?:us|me|our team|this team|the team)|in our (?:team|words|case)|note(?: that)?|remember(?: that)?|pour (?:nous|moi|l'equipe)|chez nous|sache que|retiens(?: que)?|a noter)\s*[,:]?\s+(?:that\s+|que\s+)?)"
_ART = r"(?:(?:an?|the|our|any|un|une|le|la|les|nos|des)\s+|l')?"
_TERM_ONE = r"[\w][\w'/-]*(?:\s+[\w][\w'/-]*)?"
_TERM = r"(?P<term>[\w][\w'/-]*(?:\s+[\w][\w'/-]*){0,3}?)"
_TOPIC = r"[\w][\w'/-]*(?:\s+[\w][\w'/-]*){0,2}?"
_OF = rf"(?:\s+(?:for|in|on|pour|dans|chez|sur)\s+{_ART}(?P<about>{_TOPIC}))?"      # (0.20.0) "long for a run means over 1 hour"
_SAYS = [re.compile(rf"^\W*{p}\W*$") for p in (
    rf"{_FOR_US}?(?:by|when (?:i|we) say|if (?:i|we) say)\s+[\"']?{_ART}{_TERM}[\"']?\s*,?\s*(?:i|we) (?:mean|understand)\s+(?P<text>.+)",
    rf"{_FOR_US}?(?:par|quand (?:je|on) dis|si (?:je|on) dis)\s+[\"']?{_ART}{_TERM}[\"']?\s*,?\s*(?:j'entends|(?:je|on) (?:veux|veut) dire|on entend|c'est)\s+(?P<text>.+)",
    rf"{_FOR_US}?(?:i|we)\s+(?:call|consider|count|treat)\s+(?P<text>.+?)\s+(?:as\s+)?(?:being\s+)?[\"']{_ART}{_TERM}[\"']",
    rf"{_FOR_US}?(?:on|nous)\s+(?:appelle|appelons|considere|considerons|compte|comptons)\s+[\"']?{_ART}{_TERM}[\"']?\s+(?:comme\s+)?(?P<text>.+)",
    rf"{_FOR_US}?[\"']?{_ART}{_TERM}[\"']?{_OF}\s+(?:means?|stands? for|refers? to|veut dire|veulent dire|signifie(?:nt)?|designe(?:nt)?)\s+(?P<text>.+)",
    rf"{_FOR_US}?[\"']?{_ART}{_TERM}[\"']?{_OF}\s*(?:=|:=)\s*(?P<text>.+)",
    rf"{_FOR_US}[\"']?{_ART}{_TERM}[\"']?\s*,?\s*(?:is|are|it's|c'est|ce sont|est|sont)\s+(?P<text>.+)",
    rf"[\"']?(?:a|an|our|un|une|nos)\s+{_TERM}[\"']?\s+(?:is|are|c'est|est|sont)\s+(?:when\s+|quand\s+|only\s+|seulement\s+)?(?P<text>(?:an?|the|any|one|those|un|une|le|la|les|ceux|celles)\s+.+)")]
_ALWAYS = re.compile(r"\b(?:from now on|from here on|for (?:all|everything|the rest|the next questions|this (?:chat|conversation|session)|all (?:my|the|of my) (?:next )?questions)|in (?:all )?(?:my|the) next questions|desormais|dorenavant|pour (?:la suite|toute la suite|tout|toutes mes questions|"
                     r"toute la conversation|cette conversation)|a partir de maintenant)\b")
_COND = re.compile(r"^\W*(?:please\s+|svp\s+)?(?:(?:only|just|keep|use|consider|show|take|look at|count|uniquement|seulement|juste|garde[rz]?|regarde[rz]?|prends|prenez|compte[rz]?|always|toujours)\s+)+(?:only\s+|seulement\s+|uniquement\s+|que\s+)?(?:the\s+|l[ea]s?\s+)?(?P<only>.+)$|"
                   r"^\W*(?:please\s+|svp\s+)?(?:always\s+|toujours\s+)?(?:ignore[rz]?|exclude|excluding|skip|without|leave out|never (?:count|show)|do not (?:count|show)|don't (?:count|show)|exclu[est]{1,2}|exclure|sans|ne (?:compte|montre)[rz]? (?:pas|jamais))\s+(?:the\s+|l[ea]s?\s+)?(?P<no>.+)$")
_ASKS = re.compile(r"\?\s*$|^\W*(?:how|what|which|who|when|where|why|is|are|do|does|did|can|could|show|give|list|compare|plot|draw|combien|quel(?:le)?s?|qui|quand|ou|pourquoi|est-ce|montre|donne|liste)\b")
_NOT_IN_TERM = re.compile(r"\b(?:where|with|and|or|when|if|in|of|by|ou|et|avec|si|quand|dans|par)\b")
_THEN = re.compile(r"(?<=[.;!\n])\s+|\s*[,;:]\s*(?=(?:so\s+|then\s+|now\s+|donc\s+|alors\s+)?(?:how|what|which|who|when|where|why|show|give|list|compare|plot|draw|chart|combien|quel(?:le)?s?|qui|quand|pourquoi|montre|donne|liste|compare)\b)", re.I)
_BUT = re.compile(r"^\W*(?:no|non|actually|in fact|en fait|ok|okay|well)\b[\s,.:]*", re.I)
_STOP = re.compile(r"^\W*(?:ok |please |now |maintenant )?(?:(?:forget|drop|cancel|clear|remove|stop|oublie[rz]?|annule[rz]?|enleve[rz]?|retire[rz]?|supprime[rz]?)\s+(?:about\s+)?(?:it|that|this|all(?: that)?|everything|ca|cela|tout(?: ca)?|(?:what|ce que)\s+.*|"
                   r"(?:the|this|that|these|my|all|le|la|les|ce|cette|ces|mes)\s+(?:\w+\s+)?(?:filter|condition|limit|rule|filtre|limite|regle)s?)|(?:no longer|not)\s+(?:only|just)\b.*|(?:plus|pas)\s+(?:seulement|uniquement|que)\b.*|"
                   r"(?:all|everything|everywhere|tout|tous|partout)\s+(?:again|(?:a|de) nouveau))(?:\s+(?:any ?more|now|from now on|please|maintenant|svp|again))*\W*$")
# (0.20.0) what the word is said about, before it: "for night runs, long means ...", "when we talk about tickets, urgent is ..."
_ABOUT = re.compile(rf"^\W*(?:for|in|on|with|about|concerning|when (?:we|i|you) (?:talk|speak) (?:of|about)|pour|dans|sur|concernant|quand (?:on|je|nous) parl\w+ de)\s+{_ART}(?P<about>{_TOPIC})"
                    rf"(?:\s*[,:]\s*|\s+(?=[\"'])|\s+(?={_ART}{_TERM_ONE}\s*(?:\bmeans?\b|=|\bveut dire\b|\bsignifie\b)))")
_IS_FOR_US = re.compile(rf"^\W*[\"']?{_ART}{_TERM}[\"']?\s+(?:for (?:us|me)|pour (?:nous|moi))\s*,?\s*(?:is|are|c'est|ce sont|est|sont)\s+(?P<text>.+?)\W*$")
_DEFINES = re.compile(r"\d|\b[A-Z][A-Z0-9_]+\b|\bor\b|\bou\b|=")      # ("the batch is late" says how it is, "long is over 2h" what it means)
_US = {"us", "me", "nous", "moi", "team", "our team", "this team", "equipe"}
_NOT_A_TOPIC = re.compile(r"\b(?:yesterday|today|tonight|now|hier|aujourd'hui|this|last|next|which|what|only|all|\d+)\b")
_QUOTES = re.compile(r"[\u00ab\u201c\u201e\u2018]\s*|\s*[\u00bb\u201d]")
_ENDS = re.compile(r"(?<=[.!?;])\s+")
_NO_WORD = re.compile(r"(?:ce (?:qui|que|qu)|what|which|qui|que)\b|.*\b(?:fields?|columns?|labels?|champs?|colonnes?)$")      # ("what counts is A and B", "the useful fields are A, B": which fields, no word that means something: light.stated)
_NO_TERM = {"it", "this", "that", "there", "here", "which", "what", "one", "ca", "cela", "ce", "il", "elle", "status", "state"}


@dataclass
class Meaning:
    """`term` is `text`, as they were written; `about`: of what it is said ("long", of the runs). "": of everything."""
    term: str
    text: str
    about: str = ""

    @property
    def words(self) -> set[str]:
        return {finder.stem(w) for w in re.findall(r"[a-z0-9]+", norm(self.term)) if len(w) > 1}

    def told(self) -> str:
        """The line the LLM reads, like a definition of the team."""
        return f"- said in this chat, it comes before the others: {self.term}{f' ({self.about})' if self.about else ''} = {self.text}"

    def limit(self, french: bool = False) -> str:
        """"More than 1 hour", of "over 1 hour" or "a run of more than 1 hour": its one limit, as it is put at the end of the question. "": none, or something else beside it."""
        from supagent.light import asking

        text = " ".join(norm(self.text).split())
        for rx, by in _AS_SAID:
            text = rx.sub(by, text)
        some = asking.limits_of(text)
        if len(some) != 1 or re.search(r"\b(?:or|ou|and|et|between|entre)\b", text):
            return ""
        a, b, amount = some[0]
        way = text[a:b][:len(text[a:b]) - len(amount)].strip()
        kind = next(k for k, rx in _WAYS if rx.match(way))
        return f"{kind[1 if french else 0]} {amount.strip()}"


_AS_SAID = ((re.compile(r"(\d[\d.,]*\s*(?:%|[a-z\u20ac$]+)?)\s+(?:or (?:more|longer|over|above)|and (?:more|over)|ou plus|et plus)\b"), r"at least \1"), (re.compile(r">=\s*|\u2265\s*"), "at least "), (re.compile(r"<=\s*|\u2264\s*"), "at most "),
            (re.compile(r">\s*|\b(?:over|above|beyond|au[- ]dela de|au[- ]dessus de)\s+(?=\d|an?\b|one\b|half\b|une?\b)"), "more than "), (re.compile(r"<\s*|\b(?:under|below|en[- ]dessous de|au[- ]dessous de)\s+(?=\d|an?\b|one\b|half\b|une?\b)"), "less than "))
_WAYS = ((("at least", "au moins"), re.compile(r"at least|au moins")), (("at most", "au plus"), re.compile(r"at most|au plus")),
         (("less than", "moins de"), re.compile(r"(?:less|fewer|lower|shorter|smaller|newer|younger) than|below|under|moins|inferieur|sous|en|au[- ]desso?us")), (("more than", "plus de"), re.compile(r"")))


def _as_written(q: str, plain: str, span: tuple[int, int]) -> str:
    """The piece of the question as it was typed (`plain` is without accents nor capitals, of the same length)."""
    return (q if len(q) == len(plain) else plain)[span[0]:span[1]].strip(" .;,\"'")


def meaning(message: str) -> Meaning | None:
    """What this message says that a word means; None: it is a question, or says nothing of the kind."""
    q = _BUT.sub("", " ".join(_QUOTES.sub('"', message or "").replace("\u2019", "'").split()))
    if len(norm(q)) == len(q) and (its := _ABOUT.match(norm(q))) is not None and its.group("about") not in _US and not _NOT_A_TOPIC.search(its.group("about")):
        rest = q[its.end():]                                   # ("for night runs, long means over 4 hours")
        if (got := meaning(rest)) is None and (got := meaning(f"for us {rest}")) is not None and not _DEFINES.search(got.text):
            got = None
        return None if got is None or got.about else replace(got, about=_as_written(q, norm(q), its.span("about")))
    plain = norm(q)
    if not plain or len(plain) > 300 or any(_ASKS.search(x) for x in _ENDS.split(plain)):      # (0.20.1) one sentence says it: seen, "..., how many failed? Show the category." was noted with it, and not answered
        return None
    for says in (*_SAYS, _IS_FOR_US):
        if (m := says.match(plain)) is not None:
            about = m.groupdict().get("about") or ""
            got = Meaning(_as_written(q, plain, m.span("term")), _as_written(q, plain, m.span("text")), _as_written(q, plain, m.span("about")) if about and about not in _US else "")
            if got.term.lower() not in _NO_TERM and not _NO_WORD.match(m.group("term")) and not _NOT_IN_TERM.search(m.group("term")) and got.words and len(got.text) > 1 and (says is not _IS_FOR_US or _DEFINES.search(got.text)):
                return got
    return None


def stops(message: str) -> bool:
    """"Forget that", "remove the filter", "not only PROD any more", "all again": nothing of what was said before holds (when something was)."""
    text = norm(" ".join((message or "").split()))
    return not text.endswith("?") and _STOP.match(text) is not None


def said(message: str) -> tuple[Meaning | None, str, str]:
    """(the meaning, the condition for all that follows, what is left to ask) of a message: "a bad job is FAILED or KILLED, how many yesterday?" says and asks."""
    text = (message or "").strip()
    if (got := meaning(text)) is not None or (cond := condition(text)):
        return got, "" if got is not None else cond, ""
    pieces = [p for p in _THEN.split(text, maxsplit=1) if p and p.strip()]
    if len(pieces) == 2 and ((got := meaning(pieces[0])) is not None or (cond := condition(pieces[0]))):
        return got, "" if got is not None else cond, pieces[1].strip()
    return None, "", text


def condition(message: str) -> str:
    """"for PROD", "without UAT": the condition that this message sets for all that follows; "": none."""
    q = " ".join((message or "").split())
    plain = norm(q)
    if not plain or len(plain) > 160 or (always := _ALWAYS.search(plain)) is None or plain.rstrip().endswith("?"):
        return ""
    if len(q) != len(plain):
        q = plain
    rest = " ".join(f"{q[:always.start()]} {q[always.end():]}".split()).strip(" ,.;:")
    m = _COND.match(norm(rest))
    if m is None:
        return ""
    return f"for {rest[m.start('only'):m.end('only')]}" if m.group("only") else f"without {rest[m.start('no'):m.end('no')]}"


@dataclass
class Agreed:
    meanings: list[Meaning]
    always: list[str]

    def of(self, q: str, subjects: Iterable[str] = ()) -> list[Meaning]:
        """The meanings whose words this question has, all of them. One that was said of the runs is not of the orders (`subjects`: the words for what the records are)."""
        asked = {finder.stem(w) for w in re.findall(r"[a-z0-9]+", norm(q))}
        its = asked & set(subjects)
        return [m for m in self.meanings if m.words and m.words <= asked and (not m.about or not its or its & {finder.stem(w) for w in re.findall(r"[a-z0-9]+", norm(m.about))})]


def of_chat(history: list[dict]) -> Agreed:
    """What was said in the messages before, the last word on each thing."""
    meanings: dict[frozenset, Meaning] = {}
    always: list[str] = []
    for m in history:
        if m.get("role") != "user":
            continue
        if stops(str(m.get("content") or "")):
            meanings, always = {}, []
            continue
        got, cond, _rest = said(str(m.get("content") or ""))
        if got is not None:
            meanings.pop(frozenset(got.words), None)
            meanings[frozenset(got.words)] = got
        elif cond:
            always = [x for x in always if x.split()[0] != cond.split()[0]] + [cond]
    return Agreed(list(meanings.values())[-MOST:], always)
