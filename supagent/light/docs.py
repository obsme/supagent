"""The documentation of the monitoring, written by code when it is opened (0.14.0).

The full agent writes its Context every night: 18 minutes on a small instance, LLM calls, pages to review, and a page
that is wrong until the next night. Everything it takes from the map and the dashboards' cards is written here in about a
second, from what is known at that moment and with the rights of who reads: nothing to build, to store, to review or to
keep up to date. Five parts: the system at a glance, the kinds of things, the dashboards panel by panel, the indices, the
metrics the dashboards show. Read on the Map page, or as Markdown, Word or PDF."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from superset import db

from supagent.light import NAMES
from supagent.light.evidence import RANK, weak
from supagent.light.entities import LABELS_IN, LEGEND, Viewer, atlas, verbs
from supagent.light.indices import known as known_indices

METRICS, BOARDS, VALUES = 400, 300, 12        # rows of a table, dashboards and examples written at most; the rest is counted


@dataclass
class Section:
    key: str
    title: str
    markdown: str
    parts: list[tuple[str, str]] = field(default_factory=list)       # (title, markdown): a kind, a dashboard


def _cell(x: Any) -> str:
    return re.sub(r"\s+", " ", str(x if x not in (None, "") else "")).replace("|", "\\|").strip()


def _table(head: list[str], rows: list[list[Any]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)] + ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows])


def _code(names: Any, most: int = 6) -> str:
    names = list(dict.fromkeys(str(n) for n in names))
    return ", ".join(f"`{n}`" for n in names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def panel(card: Any, times: set[str] = frozenset()) -> tuple[str, str, str]:
    """(what a panel shows, what it is split by, its alert levels) from its card."""
    spec = card.spec or {}
    split: list[str] = []
    said: list[str] = []
    for q in spec.get("queries") or []:                       # Grafana
        e = str(q.get("expr") or "")
        for part in LABELS_IN.findall(e):
            split += [x.strip() for x in part.split(",") if x.strip()]
        split += LEGEND.findall(str(q.get("legend") or ""))
    for part in [*(spec.get("parts") or []), *(p for d in spec.get("documents") or [] for p in d.get("parts") or [])]:      # Kibana, or Grafana's
        said += [str(m.get("name") or m.get("type") or "") for m in [*(part.get("metrics") or []), *(part.get("formulas") or [])] if not m.get("hidden")]
        split += [str(b.get("field")) for b in part.get("buckets") or [] if b.get("type") == "terms" and b.get("field")]
    uses = [str(u).partition(":") for u in card.uses or []]
    data = [n for k, _s, n in uses if k in ("metric", "index")]
    if card.system == "superset":
        split += [f for f in (n.rpartition("/")[2] for k, _s, n in uses if k == "field") if f not in times]
    shows = ", ".join(x for x in dict.fromkeys(said) if x)
    shows = (shows[:1].upper() + shows[1:] + (" in " if data else "") if shows else "") + _code(data, 4)
    unit = str(spec.get("unit") or "")
    if unit and unit not in ("short", "none"):
        shows += f" ({unit})"
    levels = [str(t) for t in spec.get("thresholds") or []]
    return shows or _cell(spec.get("why") or ""), _code([x for x in split if x not in ("le", "__name__")], 5), ", ".join(levels)


def book(username: str) -> tuple[list[Section], dict[str, Any]]:
    """(the five parts, figures of what they were written from) for what this user may see."""
    from supagent.models import BoardCard, KObject, Source

    t0 = time.time()
    viewer, at = Viewer(username), atlas()
    kinds = [k for k in at.kinds.values() if viewer.kind(k)]
    keys = {k.key for k in kinds}

    def once(some: list[Any]) -> list[Any]:                   # the same name in two databases (a replica, a gateway): one row
        return list({o.name: o for o in sorted(some, key=lambda o: (bool(o.description), o.source_id), reverse=False)}.values())
    cards = viewer.panels([i for (i,) in db.session.query(BoardCard.id).filter(BoardCard.panel != "")])
    boards: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for c in cards:
        boards[(c.system, c.board)].append(c)
    links = {(b.system, b.board): b.link for b in db.session.query(BoardCard.system, BoardCard.board, BoardCard.link).filter(BoardCard.panel == "")}
    by_id = {c.id: c for c in cards}
    sources = {s.id: s.database_name for s in db.session.query(Source).filter(Source.id.in_(viewer.sources or {-1}))}
    known = db.session.query(KObject).filter(KObject.gone_at.is_(None), KObject.source_id.in_(viewer.sources or {-1}))
    indices = known.filter(KObject.kind == "index").order_by(KObject.name).all()
    metrics_total = known.filter(KObject.kind == "metric").with_entities(KObject.name).distinct().count()
    shown = {str(u)[7:] for c in cards for u in c.uses or [] if str(u).startswith("metric:")}
    metrics: list[Any] = []
    names = sorted(shown)
    for i in range(0, len(names), 500):
        metrics += known.filter(KObject.kind == "metric", KObject.name.in_(names[i:i + 500])).all()
    metrics, indices = once(metrics), once(indices)
    holds: dict[tuple[int, str], list[str]] = defaultdict(list)
    held = db.session.query(KObject.source_id, KObject.parent, KObject.name, KObject.kind).filter(
        KObject.kind.in_(("label", "field")), KObject.gone_at.is_(None), KObject.source_id.in_(viewer.sources or {-1}))
    named = {(h.how, h.source, h.name, h.parent if h.how == "field" else ""): k for k in kinds for h in k.holders}
    parents = {m.name for m in metrics} | {i.name for i in indices}
    ordered = sorted(parents)
    for i in range(0, len(ordered), 500):
        for source, parent, name, how in held.filter(KObject.parent.in_(ordered[i:i + 500])):
            k = named.get((how, source, name, parent if how == "field" else ""))
            if k is not None and k.named not in holds[(source, parent)]:
                holds[(source, parent)].append(k.named)

    # ---- 1. at a glance
    ties = [t for (a, b), t in at.ties.items() if a in keys and b in keys and a != b and a in at.shown and b in at.shown]
    ties.sort(key=lambda t: (RANK[t.proof.level], -t.places))
    first = [k for k in kinds if k.key in at.shown]
    say = [f"**{len(kinds)} kinds of things** are watched on **{len(boards)} dashboards** ({len(cards)} panels), which read "
           f"{len(metrics)} metrics and {len({str(u) for c in cards for u in c.uses or [] if str(u).startswith('index:')})} indices"
           f" of {len(sources)} data sources: {', '.join(sorted(sources.values()))}.", "",
           _table(["Kind", "How many", "Examples", "Dashboards' panels"],
                  [[k.named, viewer.total(k), ", ".join(at.item(k, w)["name"] for w in list(viewer.values(k).values())[:3]), len(k.panels & set(by_id))] for k in first])]
    if ties:
        say += ["", "How they are linked:", ""]
        say += [f"- {at.kinds[t.a].named} **{verbs(at, t)[0]}** {at.kinds[t.b].named.lower()} ({t.proof.said()})" + (f": {t.why.why}" if t.why else "") for t in ties[:20]]
        say += ["", "*Sure*: several sources that do not depend on each other say it (indices, metrics, dashboards, pages). *Likely*: one does. *To confirm*: "
                    "a name only."]
    out = [Section("glance", "The system at a glance", "\n".join(say))]

    # ---- 2. the kinds
    some = Section("kinds", "What is watched", "Each kind is known by its values, whatever the name each source gives it.")
    for k in kinds:
        values = viewer.values(k)
        labels = sorted({h.name for h in k.holders if h.how == "label" and h.source in viewer.sources})
        fields: dict[str, list[str]] = defaultdict(list)
        for h in k.holders:
            if h.how == "field" and h.source in viewer.sources:
                fields[h.name].append(h.parent)
        first = [at.item(k, w)["name"] for w in [w for v, w in values.items() if v not in k.doubt][:VALUES] or list(values.values())[:VALUES]]
        lines = [f"**{viewer.total(k)}** in all: {', '.join(first)}{'…' if viewer.total(k) > VALUES else ''}" + (f" ({len(k.doubt)} more to confirm)" if k.doubt else ""), ""]
        if labels:
            lines.append(f"- In metrics: label{'s' if len(labels) > 1 else ''} {_code(labels)} ({k.metrics} metrics)")
        doubts = sorted({(f"label `{h.name}`" if h.how == "label" else f"field `{h.name}` of `{h.parent}`") + f": {h.proof.why}" for h in k.holders if weak(h) and h.source in viewer.sources})
        lines += [f"- In indices: field `{f}` of {_code(p)}" for f, p in sorted(fields.items())]
        lines += [f"- To confirm, {x}" for x in doubts[:5]]
        for (a, b), t in at.ties.items():
            if a == b == k.key:
                lines.append(f"- {verbs(at, t)[0].capitalize()} each other" + (f" (read in {_code([v.parent for v in t.via], 2)})" if t.via else f" ({t.proof.said()})"))
            elif k.key in (a, b) and a in keys and b in keys:
                o = at.kinds[b if a == k.key else a]
                fwd, back = verbs(at, t)
                lines.append(f"- {(fwd if a == k.key else back).capitalize()} **{o.named.lower()}** ({t.proof.said()}" + (f"; read in {_code([v.parent for v in t.via], 2)}" if t.via else "") + ")" + (
                    f": {t.why.why}" if t.why else ""))
        where = sorted({f"{by_id[i].board_title} ({NAMES.get(by_id[i].system, by_id[i].system)})" for i in k.panels if i in by_id})
        if where:
            lines.append(f"- Dashboards: {'; '.join(where[:8])}{f' and {len(where) - 8} more' if len(where) > 8 else ''}")
        some.parts.append((k.named, "\n".join(lines)))
    out.append(some)

    # ---- 3. the dashboards
    times = {str((i.stats or {}).get("time_field") or "") for i in indices} | {f"{(i.stats or {}).get('time_field')}_date" for i in indices}
    every = Section("dashboards", "Dashboards", f"{len(boards)} dashboards, panel by panel: what it shows, how it is split, from which level it alerts.")
    status = {(b.system, b.board) for b in viewer.agent._status_boards()}
    ordered_boards = sorted(boards.items(), key=lambda x: (x[0] not in status, x[1][0].board_title or ""))
    for ref, some_cards in ordered_boards[:BOARDS]:
        some_cards.sort(key=lambda c: (c.place or 0, c.id))
        rows = []
        for c in some_cards:
            shows, split, levels = panel(c, times)
            rows.append([f"[{c.title}]({c.link})" if c.link else c.title, shows, split, levels])
        wide = any(r[3] for r in rows)
        about = " · ".join(x for x in (NAMES.get(ref[0], ref[0]), "production dashboard" if ref in status else "",
                                       f"[open]({links[ref]})" if links.get(ref) else "") if x)
        every.parts.append((some_cards[0].board_title or ref[1], about + "\n\n" + _table(
            ["Panel", "Shows", "By"] + (["Alerts"] if wide else []), [r if wide else r[:3] for r in rows])))
    if len(boards) > BOARDS:
        every.markdown += f" The first {BOARDS} are written here."
    out.append(every)

    # ---- 4. the indices, 5. the metrics
    used: dict[str, int] = defaultdict(int)
    spread = known_indices(viewer.sources).spread            # (a panel on logs-* shows the index logs-app-*)
    for c in cards:
        for u in spread(c.uses):
            used[u] += 1
    if indices:
        rows = [[f"`{i.name}`", i.description or "", f"{(i.stats or {}).get('docs') or 0:,}" if isinstance((i.stats or {}).get("docs"), int) else "", (i.stats or {}).get("time_field") or "",
                 ", ".join(holds[(i.source_id, i.name)][:6]), used.get(f"index:{i.name}".lower(), 0) or ""] for i in
                sorted(indices, key=lambda i: (-used.get(f"index:{i.name}".lower(), 0), i.name))[:METRICS]]
        out.append(Section("indices", "Indices", _table(["Index", "What it holds", "Documents", "Time field", "Kinds", "Panels"], rows)))
    if metrics_total:
        rows = [[f"`{m.name}`", m.description or m.backend_help or "", m.unit or "", ", ".join(holds[(m.source_id, m.name)][:5]),
                 used.get(f"metric:{m.name}".lower(), 0)] for m in sorted(metrics, key=lambda m: (-used.get(f"metric:{m.name}".lower(), 0), m.name))[:METRICS]]
        rest = metrics_total - len(metrics)
        out.append(Section("metrics", "Metrics on the dashboards", _table(["Metric", "What it says", "Unit", "Kinds", "Panels"], rows) + (
            f"\n\n{rest:,} other metric{'s are' if rest > 1 else ' is'} known and shown on no dashboard: search a name on the map." if rest > 0 else "")))
    db.session.commit()
    return out, {"seconds": round(time.time() - t0, 2), "dashboards": len(boards), "panels": len(cards), "kinds": len(kinds), "metrics": len(metrics),
                 "indices": len(indices)}


_KEPT: dict[tuple, tuple[float, tuple[list[Section], dict[str, Any]]]] = {}


def kept(username: str) -> tuple[list[Section], dict[str, Any]]:
    """The book, written once for a person while nothing it is written from changed, five minutes at most (0.16.1)."""
    at = atlas()
    key = (username, id(at), at.signature)
    hit = _KEPT.get(key)
    if hit is None or time.time() - hit[0] > 300:
        for old in [k for k in _KEPT if k[1:] != key[1:]] if len(_KEPT) < 20 else list(_KEPT):
            _KEPT.pop(old, None)
        hit = _KEPT[key] = (time.time(), book(username))
    return hit[1]


def markdown(sections: list[Section], title: str) -> str:
    out = [f"# {title}", ""]
    for i, s in enumerate(sections, 1):
        out += [f"## {i}. {s.title}", "", s.markdown, ""]
        for t, text in s.parts:
            out += [f"### {t}", "", text, ""]
    return "\n".join(out)


def document(sections: list[Section], title: str, username: str, when: Any) -> Any:
    """For Word and PDF (supagent.export)."""
    from supagent import export as X

    return X.Document(title=title, subtitle="What is watched, where, and how it is linked", toc=True, meta=[f"Written {when:%d %b %Y %H:%M} for {username}"], sections=[
        X.Section(title=f"{i} {s.title}", pages=[X.Page(title=s.title, markdown=s.markdown)] + [X.Page(title=t, markdown=m) for t, m in s.parts])
        for i, s in enumerate(sections, 1)])


__all__ = ["Section", "book", "document", "kept", "markdown", "panel"]
