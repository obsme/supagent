"""Production at a glance: what the chat shows before any question (0.14.0).

From the readings the page keeps ready (light.agent.prepare): nothing is read here, no LLM. The state in one line, the few things
that are unusual with their figures, what happened at the same time; each one a question ready to be asked."""

from __future__ import annotations

import re
from typing import Any

from supagent.light import say
from supagent.light.entities import Viewer, atlas, bare, production

SHOWN = 4


def glance(username: str) -> dict[str, Any]:
    viewer = Viewer(username)
    w, total, got = production(viewer)
    if not total:
        return {"level": "none", "title": "No production dashboard is chosen", "read": 0, "total": 0, "items": [], "period": ""}
    read = [r for r in got if r.state != "unknown"]
    odd, over = say.going_on(read)                           # (0.19.0) what goes on; what is back to usual is one line under it
    odd = say.worst_first(odd)
    out = {"read": len(got), "total": total, "period": w.label, "until": f"{w.end:%H:%M}", "items": [_item(viewer, r) for r in odd[:SHOWN]],
           "more": max(0, len(odd) - SHOWN), "better": [f"{r.title}{', ' + x.name if x.name and x.name != r.title else ''}" for r in read if r.state == "normal" for x in r.lines[:2] if x.verdict == "better"][:3],
           "over": [_short(r) for r in over[:SHOWN]] + ([f"{len(over) - SHOWN} more"] if len(over) > SHOWN else []), "boards": list(dict.fromkeys(r.board_title for r in got))[:6]}
    lost = say.not_read(got)
    out["lost"] = lost
    if len(got) < total:
        out |= {"level": "reading", "title": f"Reading the production dashboards: {len(got)} of {total} figures"}
    elif odd:
        level = "alert" if any(r.state == "alert" for r in odd) else "unusual"
        out |= {"level": level, "title": f"{len(odd)} of {len(read)} figures need{'s' if len(odd) == 1 else ''} attention" + (f" ({lost} not read)" if lost else "")}
    elif over and not lost:
        out |= {"level": "past", "title": f"Nothing unusual now; {len(over)} of {len(read)} figures {'were' if len(over) > 1 else 'was'}"}
    elif read and lost:                                      # calm is said of what was read only, in green when that is most of it
        out |= {"level": "normal" if lost < len(read) else "unusual",
                "title": f"{lost} production figure{'s' if lost > 1 else ''} could not be read; nothing unusual on the {len(read) if len(read) > 1 else 'one'} that could"}
    elif read:
        out |= {"level": "normal", "title": f"Nothing unusual on the {len(read)} production figures" if len(read) > 1 else "Nothing unusual on the production figure"}
    else:
        out |= {"level": "unusual" if lost else "none", "title": f"None of the production figures could be read ({lost})" if lost else "The production dashboards gave no value"}
    return out


def _short(r: Any) -> str:
    x = next(x for x in r.lines if say._odd(x))
    return r.title + (f" ({x.name})" if x.name and bare(x.name) not in bare(r.title) else "")


def ask_about(viewer: Viewer, r: Any, french: bool = False) -> str:
    """The question that looks into an unusual figure: on its thing when the map knows it, else on the panel."""
    x = next((x for x in r.lines if say._odd(x)), None)
    name = x.name if x is not None and x.name and bare(x.name) not in bare(r.title) else ""
    thing = next((p for p in re.split(r",\s*", name) if p and any(bare(p) in viewer.values(k) for k in atlas().kinds.values() if viewer.kind(k))), "")
    return (f"Qu'est-ce qui ne va pas sur {thing} ?" if french else f"What is wrong with {thing}?") if thing else f"Analyse {r.title}"


def _item(viewer: Viewer, r: Any) -> dict[str, Any]:
    x = next((x for x in r.lines if say._odd(x)), None)
    name = x.name if x is not None and x.name and bare(x.name) not in bare(r.title) else ""
    text = r.reason or "no recent data" if x is None else re.sub(r"^\*\*.*?\*\*:\s*", "", say.point(r, x, False))
    return {"title": r.title, "name": name, "text": text, "state": r.state, "board": r.board_title, "link": r.link or "",
            "ask": ask_about(viewer, r), "others": sum(1 for y in r.lines if say._odd(y)) - (x is not None)}
