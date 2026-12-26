"""(0.19.0) The small picture of an answer, when it is read more quickly than the table: a figure over time is a line, a ranking has a bar in each row.
The code chooses it from what was read, never the LLM: no picture is better than a wrong one. The page draws it (charts.js); the table stays, under it."""
from __future__ import annotations

import re
from typing import Any

SERIES, POINTS, LEAST, SHORT = 4, 160, 3, 5                    # lines in one picture, moments of one line, the fewest names worth bars, the fewest moments worth a line


def scaled(values: list[float | None], unit: str | None) -> tuple[list[float | None], str]:
    """The values in the unit a person reads them in ("4.2 GB", "3.1 min"), the same one for the whole picture, and its name."""
    from supagent.light.reading import SECONDS, SIZES, human

    most = max((abs(v) for v in values if v is not None), default=0.0)
    u, by, name = str(unit or "").lower(), 1.0, ""
    if unit in SIZES:
        times, base, end = SIZES[str(unit)]
        i, v = 0, most * times
        while v >= base and i < 5:
            v, i = v / base, i + 1
        by, name = times / base ** i, f"{('', 'k', 'M', 'G', 'T', 'P')[i] if base == 1000 else ('', 'Ki', 'Mi', 'Gi', 'Ti', 'Pi')[i]}{end}"
    elif u in ("percentunit", "ratio"):
        by, name = 100.0, "%"
    elif u in SECONDS:
        s = most * SECONDS[u]
        per, name = next(((n, x) for n, x in ((86400, "days"), (3600, "h"), (60, "min"), (1, "s")) if s >= 2 * n), (1e-3, "ms")) if s >= 1 else (1e-3, "ms")
        by = SECONDS[u] / per
    else:
        name = re.sub(r"^[\d.,\s]+", "", human(1.0, unit)) if not u.startswith(("bool", "datetime", "time:")) else ""
    return [None if v is None else float(f"{v * by:.6g}") for v in values], name


def line(title: str, series: list[tuple[str, list[tuple[str, float | None]]]], unit: str | None, instead: bool = True) -> dict[str, Any] | None:
    """`series`: [(its name, [(the moment, 2026-09-23T04:00, the value)])]. `instead`: it says what the table says; the page puts the table in the details."""
    series = [(n, pts[:: max(1, -(-len(pts) // POINTS))]) for n, pts in series if sum(v is not None for _t, v in pts) >= SHORT]
    if not series or len(series) > SERIES:
        return None
    values, name = scaled([v for _n, pts in series for _t, v in pts], unit)
    if len({v for v in values if v is not None}) < 2:          # (always the same: a sentence says it)
        return None
    at, what = iter(values), title + (f" ({name})" if name else "")
    if len(series) == 1:
        return {"kind": "line", "instead": instead, "columns": ["time", what], "rows": [[t, next(at)] for t, _v in series[0][1]]}
    return {"kind": "line", "instead": instead, "columns": ["time", "", what], "rows": [[t, n, next(at)] for n, pts in series for t, _v in pts]}


def each(lines: list[dict[str, Any] | None]) -> dict[str, Any] | None:
    """Figures that have not the same scale: a small picture of each, one under the other, over the same hours."""
    some = [x for x in lines if x]
    return {"kind": "lines", "instead": len(some) == len(lines), "lines": some} if 1 < len(some) <= 3 else None


def bars(values: list[float | None]) -> dict[str, Any] | None:
    """A part of the longest bar for each row of the table, in its order; None: nothing to compare, or a value below zero."""
    known = [v for v in values if v is not None]
    if len(known) < LEAST or min(known) < 0 or max(known) <= 0:
        return None
    return {"kind": "bars", "parts": [round(v / max(known), 3) if v is not None else 0 for v in values]}


def of_readings(readings: list[Any], shown: list[Any], limited: bool = False) -> dict[str, Any] | None:
    """One figure asked of the data. `shown`: the rows of its table."""
    known = [r for r in readings if r.state != "unknown"]
    if len(known) != 1 or not known[0].lines:
        return None
    r = known[0]
    if r.trend and len(r.lines) <= len(r.trend) and not limited:
        return line(r.called or r.title, [(n, [(t, v) for t, v in pts]) for n, pts in r.trend.items()], r.unit, False)
    return bars([x.value for x in shown])
