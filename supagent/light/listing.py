"""(0.16.1) Every name of the map in one list, whatever its kind: those to confirm first asked for, where each was read and why it is
there, narrowed by a word, a kind or a label; what is shown, or all that matches, is then confirmed, moved or deleted at once."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterator

from supagent.light import edits, evidence
from supagent.light.entities import PORT, Atlas, Kind, Viewer, atlas, bare, states

SHOWN = 200
WHICH = ("confirm", "hand", "all")


def _place(h: Any) -> str:
    return "hand" if h.how == "hand" else f"label:{h.name}" if h.how == "label" else f"field:{h.parent}/{h.name}"


def _said(place: str) -> str:
    how, _s, name = place.partition(":")
    return "added by hand" if place == "hand" else f"label {name}" if how == "label" else f"field {name.rpartition('/')[2]} of {name.rpartition('/')[0]}"


def _matching(at: Atlas, viewer: Viewer, which: str, q: str, kind: str, place: str) -> Iterator[tuple[Kind, str, str, list[str]]]:
    """(its kind, the name compared, the name written, where it is read) of each name that these filters show."""
    words = bare(q.strip())
    for k in at.kinds.values():
        if (kind and k.key != kind) or not viewer.kind(k):
            continue
        mine = [h for h in k.holders if h.source in viewer.sources]
        for v, written in viewer.values(k).items():
            if (which == "confirm" and v not in k.doubt) or (which == "hand" and (k.key, v) not in at.placed):
                continue
            if words and words not in v and words not in bare(at.titles.get((k.key, v), "")):
                continue
            at_ = list(dict.fromkeys(_place(h) for h in mine if v in h.values))
            if place and place not in at_:
                continue
            yield k, v, written, at_


def refs(username: str, asked: dict[str, Any], most: int) -> list[str]:
    """The things that the filters of the page show, all its pages (for one change of them all)."""
    at, viewer = atlas(), Viewer(username)
    out = [f"{k.key}/{written}" for k, _v, written, _at in _matching(at, viewer, *_filters(asked))]
    if len(out) > most:
        raise edits.Refused(f"{len(out):,} names are too many at once ({most:,} at most): choose one of \u201cRead in\u201d, or on the page of the kind say it for the whole label or for a pattern (*_proxy_*).")
    return out


def _filters(asked: dict[str, Any]) -> tuple[str, str, str, str]:
    which = str(asked.get("which") or "confirm")
    return which if which in WHICH else "confirm", str(asked.get("q") or "")[:100], str(asked.get("kind") or "")[:80], str(asked.get("in") or "")[:300]


def names(username: str, asked: dict[str, Any], offset: int = 0) -> dict[str, Any]:
    """A page of the list, how many there are of each kind and in each label or field, and the questions of the learning."""
    at, viewer = atlas(), Viewer(username)
    which, q, kind, place = _filters(asked)
    rows, total, kinds, places = [], 0, Counter(), Counter()
    st = states(viewer)
    for k, v, written, held in _matching(at, viewer, which, q, "", ""):
        kinds[k.key] += 1                                      # (what the two filters offer: counted without them)
        if kind and k.key != kind:
            continue
        places.update(held)
        if place and place not in held:
            continue
        total += 1
        if offset < total <= offset + SHOWN:
            rows.append(at.item(k, PORT.sub("", written), kind=k.key, label=k.named, places=[_said(x) for x in held[:3]], more=max(0, len(held) - 3), why=_why(at, viewer, k, v),
                                doubt=v in k.doubt, state=st.of(v)))
    asks = edits.learned(at, viewer)["asks"]
    doubt = sum(1 for k in at.kinds.values() if viewer.kind(k) for v in viewer.values(k) if v in k.doubt)
    return {"names": rows, "total": total, "offset": offset, "to_confirm": doubt, "asks": asks,
            "kinds": [{"kind": key, "label": at.kinds[key].named, "n": n} for key, n in kinds.most_common()],
            "places": [{"in": key, "label": _said(key), "n": n} for key, n in places.most_common(60)]}


def _why(at: Atlas, viewer: Viewer, k: Kind, v: str) -> str:
    if (k.key, v) in at.placed:
        return edits.proof(at.placed[(k.key, v)]).why
    said = at.what.of(k.label, v) if at.what and all(h.source in viewer.sources for h in k.holders) else None
    known = said.proof if said is not None else evidence.of_value(k, v, viewer.sources, at.pages.get(v, 0))
    return known.why if known else ""
