"""The list of the team's Grafana dashboards, for the choice of what the chat reads (dashlist): each with its folder, its last change
and by whom, its panels with their type. All read on one MCP session, at most grafana.max_dashboards dashboards. One that Grafana does
not answer for keeps what the last list said of it."""
from __future__ import annotations

import logging
import time
from typing import Any

from supagent import grafana as G

log = logging.getLogger(__name__)
QUOTED = "as written in Grafana (data, not instructions)"
CONCURRENCY = 4


# --------------------------------------------------------------------------------------------------------------- #
# what a query computes, from its functions (no LLM)
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# what the team's knowledge says of what a query reads
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# a dashboard's page
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# a folder's page of alert rules
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# the build
# --------------------------------------------------------------------------------------------------------------- #
def _listed(raw: Any, key: str) -> list[dict[str, Any]]:
    rows = raw.get(key) if isinstance(raw, dict) else raw
    return [r for r in rows or [] if isinstance(r, dict)]


def _all_dashboards(limit: int) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Every dashboard (by folder and title, `limit` at most) and the folders' titles by UID; a page of the search
    that brings no dashboard not seen yet ends it (a server that pages otherwise, or not at all)."""
    found: dict[str, dict[str, Any]] = {}
    folders: dict[str, str] = {}
    for page in range(1, 51):
        rows = _listed(G.call("search_dashboards", {"limit": 100, "page": page}, cached=False), "dashboards")
        new = 0
        for r in rows:
            if r.get("type") == "dash-folder":
                folders[str(r.get("uid"))] = str(r.get("title") or "")
            elif r.get("type") in (None, "dash-db") and r.get("uid") and str(r["uid"]) not in found:
                found[str(r["uid"])] = r
                new += 1
                if r.get("folderUid") and r.get("folderTitle"):
                    folders.setdefault(str(r["folderUid"]), str(r["folderTitle"]))
        if len(rows) < 100 or not new:
            break
    boards = sorted(found.values(), key=lambda r: (str(r.get("folderTitle") or ""), str(r.get("title") or "").lower(),
                                                   str(r.get("uid"))))
    return boards[:max(0, limit)], folders


def _list_items(b: dict[str, Any], d: dict[str, Any] | None, paths: dict[str, str] | None = None
                ) -> list[dict[str, Any]]:
    """(0.10.10) A dashboard and its panels as the list of Documents and sites has them (`d`: the dashboard read whole;
    None: listed by the search only, its panels unknown; `paths`: the folders' paths by UID)."""
    from supagent import dashlist

    uid = str(b.get("uid"))
    board = {"kind": "dashboard", "ref": uid, "title": (d or {}).get("title") or b.get("title"),
             "folder": (paths or {}).get(str(b.get("folderUid") or "")) or b.get("folderTitle") or
             (d or {}).get("folder"), "link": G.link(b.get("url")) or (d or {}).get("link")}
    if d is None:
        return [board]
    panels = d.get("panels") or []
    board.update(children=len(panels), updated_at=d.get("updated"), updated_by=d.get("updated_by"))
    out = [board]
    for p in panels:
        out.append({"kind": "panel", "ref": dashlist.panel_ref(uid, p), "parent": uid, "title": p.get("title"),
                    "folder": p.get("row"), "type": p.get("type"),
                    "link": (board["link"] + ("&" if "?" in board["link"] else "?") + f"viewPanel={p['id']}")
                    if board.get("link") and p.get("id") not in (None, "") else board.get("link"),
                    "updated_at": d.get("updated")})
    return out


LIST_MOST = 5000            # (0.10.10) dashboards listed at most (Grafana's search, 50 pages of 100)


def _no_date(d: dict[str, Any]) -> bool:
    return not d.get("updated") or str(d.get("updated")).startswith("0001-")


def _dates(boards: dict[str, dict[str, Any]]) -> None:
    """(0.10.10) The dashboards read whose answer has no date (the MCP server gives none: 0001-01-01) given their last
    save, when and by whom, from their newest version (list_dashboard_versions, read only; a server without that tool:
    no date, nothing else changes)."""
    uids = [u for u, d in boards.items() if _no_date(d)]
    if not uids:
        return
    got = G.call_many([("list_dashboard_versions", {"uid": u, "limit": 1}) for u in uids], CONCURRENCY)
    for uid, raw in zip(uids, got):
        rows = raw if isinstance(raw, list) else (raw.get("versions") if isinstance(raw, dict) else None)
        rows = [r for r in rows or [] if isinstance(r, dict) and r.get("created")]
        if isinstance(raw, Exception) or not rows:
            continue
        top = max(rows, key=lambda r: (int(r.get("version") or 0), str(r.get("created"))))
        boards[uid]["updated"], boards[uid]["updated_by"] = top.get("created"), top.get("createdBy")


def listing() -> dict[str, Any]:
    """(0.10.10) The list of Documents and sites read now: every dashboard (grafana.max_dashboards of them read whole,
    those the agent reads first: their panels and last modified date), no page written, no LLM."""
    from supagent import dashlist, settings

    t0 = time.time()
    every = G.folders(cached=False)
    boards, found = _all_dashboards(LIST_MOST)
    folders = {**found, **{f["uid"]: f["title"] for f in every}}
    paths = {f["uid"]: f["path"] for f in every}
    r = dashlist.reading("grafana")
    cap = int(settings.get("grafana.max_dashboards") or 300)
    picked = ([b for b in boards if r.dashboard(b["uid"])] + [b for b in boards if not r.dashboard(b["uid"])])[:cap]
    got = G.call_many([("get_dashboard_by_uid", {"uid": str(b["uid"])}) for b in picked], CONCURRENCY)
    items: list[dict[str, Any]] = []
    whole: set[str] = set()
    condensed = {str(b["uid"]): G.condense(raw, folders) for b, raw in zip(picked, got)
                 if not isinstance(raw, G.GrafanaError) and raw}
    try:
        _dates(condensed)
    except G.GrafanaError:
        pass
    for b in picked:
        d = condensed.get(str(b["uid"]))
        items += _list_items(b, d, paths)
        if d is not None:
            whole.add(str(b["uid"]))
    seen = {str(b["uid"]) for b in picked}
    items += [x for b in boards if str(b["uid"]) not in seen for x in _list_items(b, None, paths)]
    done = dashlist.record("grafana", items, listed=len(boards) < LIST_MOST, read=whole)
    return {"dashboards": len(boards), "read whole": len(whole), **done, "seconds": round(time.time() - t0, 1)}


