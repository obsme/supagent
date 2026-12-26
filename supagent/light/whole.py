"""(0.19.0) A follow-up written whole. "The top 3", "at what time?", "which one will be full first?" leave out what was said before, in more ways than rules can list. The LLM
fills in what is missing, once, in two seconds; the program checks it, and the question is then answered as if it had been asked like that. The answer shows how it was read.

What follows an answer exactly never comes here (light.agent._written_whole): another date, another name, "by region", "why?", a pronoun whose name is known (light.talk.meant)."""
from __future__ import annotations

import json
import re
from typing import Any

from supagent.knowledge.words import norm
from supagent.light import finder

SECONDS, TOKENS = 25.0, 90
SYSTEM = """The last message of a conversation about monitoring data is short: it leaves out what was said before. Write it as one complete question.
Keep every word of the message that says what is asked, in its language. Take from the conversation only what it leaves out: the figure, the name, "by ...", the period.
NAMES is the list that the last answer gave, in its order: "the first", "it", "that pool", "the worst one" is the first name of it; "the top 3" its first three.
"The limit", "the total", "the average time" with nothing after it is the one of what was just asked: say of what.
A new date, a new name or a new "by" replaces the old one. A message that is complete by itself, or that changes the subject, is given back unchanged.
Never add a name or a number that is not there. Never answer."""
TOOL = [{"type": "function", "function": {"name": "whole_question", "description": "The last message as one complete question.", "parameters": {
    "type": "object", "properties": {"question": {"type": "string", "maxLength": 200}}, "required": ["question"], "additionalProperties": False}}}]
EXAMPLE = '{"question":"cpu of srv-7 yesterday"}'
# (question, names, period, last message, written whole)
SHOTS = (
    ("failed jobs by server yesterday", "srv-7, srv-2, srv-9", "yesterday", "the first two", "failed jobs of srv-7 and srv-2 yesterday"),
    ("cpu by server in europe", "srv-7, srv-2, srv-9", "", "the top 3", "the top 3 servers by cpu in europe"),
    ("cpu by server in europe", "srv-7, srv-2, srv-9", "", "what runs on the worst one?", "what runs on srv-7?"),
    ("did the invoices job finish?", "", "last night", "at what time?", "at what time did the invoices job finish last night?"),
    ("is kafka ok?", "", "", "how many messages wait?", "how many kafka messages wait?"),
    ("how many connections are open on db-4?", "db-4", "", "what is the maximum?", "what is the maximum of connections on db-4?"),
    ("how many parcels are lost today?", "", "today", "and damaged?", "how many parcels are damaged today?"),
    ("combien de retours cette semaine ?", "", "cette semaine", "par rapport \u00e0 la semaine derni\u00e8re ?", "combien de retours cette semaine par rapport \u00e0 la semaine derni\u00e8re ?"),
    ("late reports; by team", "SALES, STOCK", "yesterday", "the biggest one", "which team has the most late reports yesterday?"),
    ("orders by country today", "FR, DE, ES", "today", "without FR", "orders by country today without FR"),
    ("memory of srv-7", "srv-7", "", "how many tickets are open?", "how many tickets are open?"),
)
_NAME = re.compile(r"[\w.:/-]*(?:\d|[A-Z_]{2,})[\w.:/-]*")


def _names(text: str) -> set[str]:
    return {norm(n.strip(".:/-")) for n in _NAME.findall(text)}


def _turn(before: str, q: str, names: str, period: str, last: str) -> str:
    return (f"BEFORE: {before}\n" if before else "") + f"QUESTION: {q}" + (f"\nNAMES: {names}" if names else "") + (f"\nPERIOD: {period}" if period else "") + f"\nLAST MESSAGE: {last}"


def names_of(last: dict[str, Any]) -> list[str]:
    """The names the last answer was about: its lines, else the ones it was limited to."""
    return [str(x) for x in last.get("names") or last.get("first") or (last.get("where") or {}).values()][:6]


def messages(q: str, last: dict[str, Any]) -> list[dict[str, str]]:
    out = [{"role": "system", "content": SYSTEM}]
    for asked, names, period, short, whole in SHOTS:
        out += [{"role": "user", "content": _turn("", asked, names, period, short)}, {"role": "assistant", "content": json.dumps({"question": whole}, ensure_ascii=False, separators=(",", ":"))}]
    period = last.get("period") or []
    label = str(period[2]) if len(period) > 3 and period[3] else ""
    return [*out, {"role": "user", "content": _turn(str(last.get("before") or ""), str(last.get("question") or ""), ", ".join(names_of(last)), label, q)}]


def lost(new: str, known: list[str]) -> list[str]:
    """The words of the message that the whole question no longer has."""
    held = {finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(new))}
    return [w for w in known if w not in held and not finder.others(w) & held]


_ONE = re.compile(r"\b(?:it|its|this one|that one|the (?:first|worst|top|biggest|slowest) one|celui[- ]ci|celle[- ]ci|celui[- ]la|celle[- ]la)\b")


def first_meant(new: str, q: str, last: dict[str, Any]) -> str:
    """"It", after a list, is its first name: an LLM took the third one."""
    names = names_of(last)
    if len(names) < 2 or not _ONE.search(norm(q)) or names[0].lower() in new.lower() or any(n.lower() in q.lower() for n in names):
        return new
    some = [n for n in names[1:] if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", new, re.I)]
    return re.sub(rf"(?<![\w-]){re.escape(some[0])}(?![\w-])", names[0].replace("\\", r"\\"), new, flags=re.I) if len(some) == 1 else new


def sound(new: str, q: str, last: dict[str, Any], known: list[str]) -> bool:
    """Nothing is added that nobody said, nothing that was asked is lost. `known`: the words of q that say what is asked."""
    said = " ".join([q, str(last.get("question") or ""), str(last.get("before") or ""), *names_of(last), *(str(x) for x in (last.get("period") or [])[2:3]),
                          json.dumps(last.get("where") or {}, ensure_ascii=False)])
    if not new or len(new) > 220 or "\n" in new or len(new.split()) > len(q.split()) + 30:
        return False
    if _names(new) - {w.strip(".:/-") for w in re.findall(r"[\w.:/-]+", norm(said))} or _names(q) - {w.strip(".:/-") for w in re.findall(r"[\w.:/-]+", norm(new))}:
        return False
    return not lost(new, known)


def write(llm: Any, q: str, last: dict[str, Any], known: list[str], seconds: float = SECONDS) -> str:
    """The question whole; "" when it is already so, when the LLM does not say, or says what cannot be. A word that it lost is asked for once."""
    from supagent.llm import bounded

    told, new = messages(q, last), ""
    for turn in range(2):
        with bounded(llm, seconds):
            new = first_meant(_question(llm.form(told, TOOL, TOKENS, EXAMPLE)), q, last)
        left = lost(new, known) if new else []
        if not left or turn:
            break
        told = [*told, {"role": "assistant", "content": json.dumps({"question": new}, ensure_ascii=False)}, {"role": "user", "content": f"It must keep: {', '.join(left)}. LAST MESSAGE: {q}"}]
    return new if norm(new).strip(" ?!.") != norm(q).strip(" ?!.") and sound(new, q, last, known) else ""


def _question(msg: dict[str, Any]) -> str:
    calls = msg.get("tool_calls") or []
    text = str((calls[0].get("function") or {}).get("arguments") if calls else msg.get("content") or "")
    try:
        return " ".join(str(json.loads(text[text.index("{"):text.rindex("}") + 1])["question"]).split())
    except (ValueError, KeyError, TypeError):
        return ""
