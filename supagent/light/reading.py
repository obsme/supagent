"""The values of the panels, the metrics and the fields a question is about, against their usual ones. No LLM.

Every read answers the same small thing, a Reading: its lines (a series each: its value over the period, what it usually
is, the difference, a verdict), its unit, the threshold it crossed, or why it has no value. So the chat, the report and
the page say Superset, Grafana and OpenSearch Dashboards in one way.

* The period is the question's (window.py). A source loaded late is read up to its last record and compared over the
  same hours of the weeks before: data that has not come yet is said, never read as "low".
* The usual is the median of the same window of the 4 weeks before (of the days before for a source that keeps less than
  3 weeks); high or low only past the spread of those periods (a median absolute deviation: tools._usual), and past the
  noise of a small count.
* Many panels are read at the same time (light.threads) under one time limit (light.read_seconds): first every panel's
  value, then their usual ones. What is not read by then is said. Everything runs as the user who asks."""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import logging
import math
import queue
import re
import statistics
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable, Iterable, Iterator

from superset import db

from supagent.common import let_go
from supagent.light import hosts, setting
from supagent.light.cards import RANGE, RANGE_S
from supagent.light.window import Window

log = logging.getLogger(__name__)
WEEKS = 4
LINES = 40                 # series of a panel kept (the biggest, and every unusual one)
ODD = ("high", "low", "new", "spike")
SPIKY, SPIKE = 1.5, 1.3    # a peak looked at: 1.5 times its average; unusual: 1.3 times the peaks of the weeks before
LESS = re.compile(r"\b(?:errors?|erreurs?|fail(?:s|ed|ures?|ing)?|echecs?|echou\w*|durations?|durees?|latenc\w+|response times?|temps de reponse|slow\w*|"
                  r"lente?s?|kill(?:s|ed)?|tues?|oom|out[- ]of[- ]memory|[45]xx|timeouts?|retr(?:y|ies)|restarts?|redemarrages?|queued?|queues?|files? d'attente|"
                  r"pending|en attente|waiting|backlog|lag|retards?|delays?|down|alerts?|incidents?|rejected|rejets?|dropped|lost|perdus?|throttl\w*|blocked|deadlocks?)\b")
MORE = re.compile(r"\b(?:free|available|availability|disponib\w*|libres?|success\w*|succes|reussi\w*|uptime|healthy)\b")
DONE = re.compile(r"\b(?:processed|consumed|completed|done|traite\w*|termine\w*|throughput|debit|without|sans|free)\b")      # "messages of the queue processed"
LEAST_LEFT = 0.03          # (0.19.0) a part near its end: under 3 points nobody acts on it
RARE = 3                   # so many failures of what never fails are news; one or two are not
SMALL = 0.10               # a difference under 10% of the usual is never called unusual
ROWS = 500                 # rows read per query
SERIES = 2000              # series of a Grafana panel compared with their usual (its biggest, and those past a threshold)
POINTS = 96                # points of a Grafana or Prometheus series over the period
BAD_COLORS = re.compile(r"red|crimson|#(?:f2495c|e02f44|c4162a|e24d42|d44a3a|bf1b00|ff0000)|rgba?\((?:245,54,54|255,0,0)\b", re.I)
WARN_COLORS = re.compile(r"orange|yellow|amber|#(?:ff9830|fade2a|eab839|ff780a|ef843c)|rgba?\(237,129,40\b", re.I)


@dataclass
class Line:
    name: str                          # the measure and its series: "failed jobs, RISK"
    value: float | None = None
    usual: float | None = None
    change: float | None = None        # % against the usual
    verdict: str = ""                  # high | low | new | spike | better | normal | "" (not compared); spike: its average is
    #                                    usual, its peak is not; better: unusual the good way (fewer errors, more room)
    last: float | None = None          # a level: its last value (value: its average over the period)
    peak: float | None = None
    peak_at: str = ""
    usual_peak: float | None = None    # the highest peak of the weeks before (read when the peak stands out)
    color: str = ""                    # bad | warn (the panel's own thresholds)
    step: str = ""                     # the threshold crossed: "red from 90"


NAMELESS = ("", "None", "null")         # what the records without a value of the split come back as


@dataclass
class Reading:
    system: str
    board: str
    board_title: str
    title: str
    link: str | None = None
    ident: int = 0                     # supagent_board_card.id (0: a metric or a field read by its name)
    status: str = "ok"                 # ok | empty | quiet | stale | skipped | error | late
    reason: str | None = None
    unit: str | None = None
    lines: list[Line] = field(default_factory=list)
    more: int = 0                      # series not kept
    cut: int = 0                       # of them, those not even compared (SERIES)
    lowest: bool = False               # a panel of the lowest ones (the 5 disks with the least room): the smallest first
    until: str = ""                    # its data ends then (before the end of the period)
    in_all: bool = False                                       # (0.22.0) nobody asked for its lines: their total is said too
    moved: str = ""                                            # (0.22.0) "from|to": the default period, moved back to the last records of this source
    level: bool = False                # value: an average of a level (a CPU), not a count of the period
    most: str = ""                     # (0.19.0) "max", "min": of a level, its highest or its lowest moment of the period ("above 90% yesterday"), not its average
    compared: bool = False
    against: str = ""                  # "days": its usual is the same hours of the days before (less than 3 weeks kept)
    query: str = ""
    over: bool = False                 # the period ended before now: its last value is not today's state
    own: str = ""                      # (0.14.3) no record in the period: read over the period the dashboard itself shows, this one
    days: str = ""                     # (0.15.0) its records have a date and no hour: read over these whole days
    open: bool = False                 # the period holds today, whose day is not over: not compared with whole days
    note: str = ""                     # what the reader of its values must know (a filter it cannot have)
    unheld: list[str] = field(default_factory=list)            # (0.19.0) the names of the question that it cannot be limited to
    dated: str = ""                    # (0.22.0) the date field that says when, when it is not the plain timestamp: created_on
    undated: bool = False              # (0.19.1) its records have no date (a list of applications): read as they are now, no usual
    in_names: list[str] = field(default_factory=list)          # (0.19.1) those it was limited to by the names of its servers
    servers: list[str] = field(default_factory=list)
    limits: list[list[Any]] | None = None                      # (0.21.0) the conditions that were applied to it: [name, "=", values]; None: not known (a panel)
    on_its: list[tuple[str, int, str]] = field(default_factory=list)      # (0.21.0) those it was limited to by the servers that the map gives them: (SHOP, 14, where this was read)
    seconds: float = 0.0
    partial: bool = False              # cut by the time limit (or a server too busy): shown, never kept for the next question
    every: dict[str, float] = field(default_factory=dict)      # (0.18.0) all the values read, by name: two figures are put side by side with them
    full: bool = True                  # (0.18.0) `every` holds all the names there are
    whole: Any = None                  # (0.18.0) dates without hours: the days it was read over, from midnight to midnight
    adds: bool = False                 # (0.18.0) a count or a sum: a name that is not there has 0 of it
    window: Any = None                 # (0.18.0) the period really read (whole days, up to the last record)
    at: str = ""                       # (0.18.0) the second date of a comparison: its name
    called: str = ""                   # (0.18.0) what the question calls this figure
    ended: str = ""                    # (0.19.0) its records had stopped before the period, on this day
    by: str = ""                       # (0.19.0) what names its lines, as a person says it: "pool"
    nameless: Line | None = None       # (0.19.0) its records that have no name (their field is empty): said under the table, never ranked among the names
    leaves: bool = False               # (0.19.0) of a status that a record keeps only for a while: never compared, and the answer says why
    zero: bool = False                 # (0.19.0) the source has records in the period, none of them is what is asked: 0, not "no data"
    blank: int = 0                     # (0.19.1) so many records are what is asked, and none has this value yet (the end of what still runs)
    near: tuple[str, float] | None = None      # (0.19.0) none is over the limit asked: (the field, its highest value)
    trend: dict[str, list[list[Any]]] = field(default_factory=dict)      # (0.19.0) a level of three names at most: its values over the period, [[2026-09-23T04:00, 41.2]]
    unsplit: bool = False              # (0.19.0) split by something it does not have: one figure, no line for each
    of: str = ""                       # (0.18.0) the thing it was read for, when its title does not say it (application = RISK): in the line of the sources

    @property
    def state(self) -> str:
        """alert (a threshold in red), unusual (high or low), stale, warning, normal, unknown (no value)."""
        if self.status == "stale":
            return "stale"
        if self.status not in ("ok", "quiet"):
            return "unknown"
        if any(x.color == "bad" for x in self.lines):
            return "alert"
        if any(x.verdict in ODD for x in self.lines):
            return "unusual"
        if any(x.color == "warn" for x in self.lines):
            return "warning"
        return "normal"


RANK = {"alert": 0, "unusual": 1, "stale": 2, "warning": 3, "unknown": 5, "normal": 4}


# --------------------------------------------------------------------------------------------- #
# numbers
# --------------------------------------------------------------------------------------------- #
def human(v: float | None, unit: str | None = None) -> str:
    """A number as a person reads it, with its unit (Grafana's names: percent, bytes, s, ms, reqps...; there, bps are
    bits and Bps bytes)."""
    if v is None:
        return "no value"
    if unit in SIZES:
        times, base, end = SIZES[str(unit)]
        v, i, names = v * times, 0, ("", "k", "M", "G", "T", "P") if base == 1000 else ("", "Ki", "Mi", "Gi", "Ti", "Pi")
        while abs(v) >= base and i < 5:
            v, i = v / base, i + 1
        return f"{_n(v)} {names[i]}{end}"
    u = str(unit or "").lower()
    if u in ("percentunit", "ratio"):
        return f"{_n(100 * v)}%"
    if u in ("percent", "%"):
        return f"{_n(v)}%"
    if u in SECONDS:
        return _duration(v * SECONDS[u])
    if u in ("reqps", "ops", "cps", "rps", "wps", "iops", "eps", "pps", "mps", "recps", "msgps", "/s"):
        return f"{_n(v)}/s"
    if u in ("cpm", "opm", "rpm", "wpm", "recpm", "msgpm"):
        return f"{_n(v)}/min"
    if u.startswith("bool") and v in (0, 1):
        return {"bool_on_off": ("off", "on"), "bool": ("false", "true")}.get(u, ("no", "yes"))[int(v)]
    if u.startswith(("datetime", "time:")) and abs(v) > 1e9:          # a moment (epoch ms), not a quantity
        return f"{dt.datetime.fromtimestamp(v / 1000 if abs(v) > 1e11 else v):%Y-%m-%d %H:%M}"
    if u.startswith(("suffix:", "prefix:")):
        word = str(unit).split(":", 1)[1]
        return f"{_n(v)}{'' if word[:1] in ' %' else ' '}{word}" if u[0] == "s" else f"{word}{_n(v)}"
    word = {"celsius": "°C", "fahrenheit": "°F", "kelvin": "K", "watt": "W", "kwatt": "kW", "volt": "V", "amp": "A", "hertz": "Hz",
            "rotrpm": "rpm", "currencyusd": "$", "currencyeur": "€", "currencygbp": "£", "humidity": "%H"}.get(u, str(unit))
    return _n(v) + ("" if u in PLAIN else f" {word}")


def _sizes() -> dict[str, tuple[int, int, str]]:
    """Grafana's units of data: unit -> (what one is, 1000 or 1024, the end written). Their case matters: bps are bits."""
    out = {"bytes": (1, 1024, "B"), "decbytes": (1, 1000, "B"), "bits": (1, 1024, "b"), "decbits": (1, 1000, "b"),
           "byte": (1, 1024, "B"), "bps": (1, 1000, "b/s"), "Bps": (1, 1000, "B/s"), "binbps": (1, 1024, "b/s"), "binBps": (1, 1024, "B/s")}
    for i, x in enumerate("KMGTP", 1):
        out |= {f"{x.lower()}bytes": (1024 ** i, 1024, "B"), f"dec{x.lower()}bytes": (1000 ** i, 1000, "B"), f"{x}iBs": (1024 ** i, 1024, "B/s"),
                f"{x}Bs": (1000 ** i, 1000, "B/s"), f"{x}ibits": (1024 ** i, 1024, "b/s"), f"{x}bits": (1000 ** i, 1000, "b/s")}
    return out


SIZES = _sizes()
SECONDS = {"s": 1, "seconds": 1, "second": 1, "dtdurations": 1, "dthms": 1, "clocks": 1, "ms": 1e-3, "milliseconds": 1e-3, "dtdurationms": 1e-3,
           "dthmsms": 1e-3, "clockms": 1e-3, "µs": 1e-6, "us": 1e-6, "ns": 1e-9, "m": 60, "h": 3600, "d": 86400, "timeticks": 0.01}
PLAIN = ("", "short", "none", "locale", "count", "string", "sishort", "sci", "hex", "hex0x", "bool", "bool_yes_no", "bool_on_off")


def _n(v: float) -> str:
    if v != v or math.isinf(v):
        return str(v)
    if abs(v) >= 1e15 or (v and abs(v) < 1e-4):
        return f"{v:.2e}"
    if float(v).is_integer():
        return f"{int(v):,}"
    a = abs(v)
    if a >= 0.995 and abs(v - round(v)) < 0.005:
        return f"{round(v):,}"
    return f"{v:,.0f}" if a >= 1000 else f"{v:.1f}" if a >= 10 else f"{v:.2f}" if a >= 1 else f"{v:.3g}"


def _duration(s: float) -> str:
    a = abs(s)
    if 0 < a < 1e-3:
        return f"{_n(s * 1e6)} µs" if a >= 1e-6 else f"{_n(s * 1e9)} ns"
    if a < 1:
        return f"{_n(round(s * 1000, 3))} ms"
    if a < 120:
        return f"{_n(s)} s"
    if a < 7200:
        return f"{_n(s / 60)} min"
    return f"{_n(s / 3600)} h" if a < 172800 else f"{_n(s / 86400)} days"


HOSTS = ("node", "instance", "host", "hostname", "server", "nodename")       # the labels and fields that name a server


_CALLED = {"address": ("address", "adresse"), "datname": ("database", "base"), "tablespace": ("tablespace", "tablespace"), "mountpoint": ("disk", "disque")}


_TYPED = re.compile(r"(?<=[A-Z0-9])_(?:[a-z]|dt|ss|is|ls|fs|ds|bs|kw|txt)$")      # DURATION_d, NAME_s: the type of the field, no word of it


_IN_UNIT = re.compile(r"(?<=[A-Za-z]{3})_(?:ms|s|sec|secs)$", re.I)      # (0.19.1) LATENCY_MS, DURATION_S: the unit is beside the number, no word of the name


def said_by(name: str, french: bool = False) -> str:
    """What names the lines, as a person says it. ERROR_CATEGORY: "error category"; node, instance: "server"."""
    if ", " in name:
        return (" et " if french else " and ").join(said_by(x, french) for x in name.split(", "))
    if name.lower() in HOSTS:
        return "serveur" if french else "server"
    if name in _CALLED:
        return _CALLED[name][int(french)]
    if name.count(".") and not name.startswith("@"):           # (0.22.0) ORCHID_STEPS_o.load_o.duration_d: "orchid steps load duration"
        name = re.sub(r"_(?:[a-z]|dt)(?=\.|$)", "", name).replace(".", "_")
    name = _IN_UNIT.sub("", _TYPED.sub("", name))
    return " ".join(name.replace("_", " ").split()).lower() if name.isupper() or "_" in name else name


def first_of(names: list[str], most: int, french: bool, sep: str = ", ", of: int | None = None) -> str:
    """(0.19.0) "A, B, C and 5 more": the first names, and how many are left (`of`: how many there are in all, when they are not all given)."""
    left = (len(names) if of is None else of) - most
    return sep.join(names[:most]) + ((f" et {left} autre{'s' if left > 1 else ''}" if french else f" and {left} more") if left > 0 else "")


FULL = {"percent": 100.0, "%": 100.0, "percentunit": 1.0, "ratio": 1.0}       # what a part can be at most


def how_far(now: float | None, then: float | None, unit: str | None) -> str:
    """"+36%"; for a figure that is a part already, in points: "+7.8 pts". "": the same, or it cannot be said."""
    if now is None or then is None:
        return ""
    if full := FULL.get(str(unit or "").lower()):
        d = (now - then) * 100 / full
        return "" if abs(d) < 0.005 else (f"{d:+.{2 if abs(d) < 1 else 1}f}".rstrip("0").rstrip(".") if abs(d) < 10 else f"{d:+.0f}") + " pts"
    d = 100 * (now - then) / abs(then) if then else 0.0
    return "" if abs(d) < 0.05 else (f"{d:+.1f}" if abs(d) < 10 else f"{d:+.0f}") + "%"


def judge(line: Line, before: list[float], count: bool, unit: str | None = None) -> None:
    """The line's verdict from the same window of the weeks before. (0.19.0) A part of 100 near its end is judged by what is left: a disk at 75%
    instead of 68% has lost a quarter of its room, whether its panel shows the used or the free one."""
    from supagent.sources import _usual

    v = _usual(line.value, before)
    full = FULL.get(str(unit or "").lower()) if not count else None
    left = full is not None and line.value is not None and v.get("median", 0) > full / 2 and all(0 <= x <= full for x in (line.value, *before))
    if left:
        v["verdict"] = {"high": "low", "low": "high"}.get(str(seen := _usual(full - line.value, [full - x for x in before]).get("verdict")), seen)
    line.usual = v.get("median")
    line.change = v.get("change_pct")
    verdict = v.get("verdict")
    if verdict in ("high", "low") and line.value is not None:
        usual = line.usual or 0.0
        gap = abs(line.value - usual)
        if left:
            verdict = verdict if gap >= LEAST_LEFT * full and gap >= SMALL * (full - usual) else "normal"
        elif count and gap < max(5.0, 3.0 * math.sqrt(max(abs(usual), 1.0))):
            verdict = "normal"                             # a few events more or less
        elif usual and gap < SMALL * abs(usual):
            verdict = "normal"                             # regular to the point that 3% is "unusual": nobody acts on it
        elif count and not any(before):
            verdict = "new"
    line.verdict = "" if verdict in (None, "unknown") else str(verdict)


def back(r: Reading, x: Line) -> bool | None:
    """(0.19.0) An unusual level: is it back to its usual now? None: it cannot be said (a count of the period, a period that is over)."""
    if not r.level or r.over or x.last is None or x.usual is None or x.verdict not in ODD:
        return None
    from supagent.sources import USUAL_MIN_CHANGE

    full = FULL.get(str(r.unit or "").lower())
    near = USUAL_MIN_CHANGE * (min(abs(x.usual), abs(full - x.usual)) if full else abs(x.usual))
    return x.last >= x.usual - near if x.verdict == "low" else x.last <= max(x.usual + near, x.usual_peak or 0.0)


def better(what: str, verdict: str) -> bool:
    """Fewer errors, a shorter duration, more free space than usual: worth a word, never "needs attention". Only when the
    title or the series says what is good; else (jobs, requests, CPU) both ways are unusual."""
    from supagent.knowledge.words import norm

    said = norm(what)
    if verdict == "low":
        return LESS.search(said) is not None and MORE.search(said) is None and DONE.search(said) is None
    return MORE.search(said) is not None and LESS.search(said) is None


def _settle(r: Reading, table: dict[Any, Line], befores: list[dict[Any, float]], count: Callable[[Any], bool],
            whole: list[bool] | None = None, all_now: bool = True) -> None:
    """The reading's lines from its values and those of the usual windows ({key: number} each, only the windows with
    data). A count absent from a window with data counts 0 there, unless that window has more names than were read
    (`whole`: False); `all_now`: the same for the period asked."""
    whole = whole if whole is not None else [True] * len(befores)
    if befores:
        r.compared = True
        for key in {k for b in befores for k in b} - set(table):
            if count(key) and all_now:                  # it had events each week, none now
                usual = statistics.median([b.get(key, 0.0) for b in befores])
                if usual >= 3:
                    table[key] = Line(name=_series_name(key), value=0.0)
        compared_with = sum(whole[:len(befores)])
        for key, line in table.items():
            c = count(key)
            judge(line, [b.get(key, 0.0) for b, w in zip(befores, whole) if key in b or (c and w)], c, r.unit)
            if c and line.verdict == "normal" and (line.value or 0) >= RARE and compared_with >= 2 and not any(b.get(key) for b in befores) and better(f"{r.title} {line.name}", "low"):
                line.verdict = "new"                           # (0.19.0) three failures of a job that had none in the weeks before: never "all normal"
            if line.verdict in ("high", "low") and better(f"{r.title} {line.name}", line.verdict):
                line.verdict = "better"
        new = [x for x in table.values() if x.verdict == "new"]
        if len(new) > max(3, len(table) // 3):             # names that change every day (a run, a request): no news
            for x in new:
                x.verdict, x.usual = "", None
    _sort(r, list(table.values()))


def _sort(r: Reading, every: list[Line]) -> None:
    """What needs a look first, then the biggest (the smallest for a panel that shows the lowest ones); as much as each other: by name, the same order each time."""
    up = 1 if r.lowest else -1
    lines = sorted(every, key=lambda x: (x.color != "bad", x.verdict not in ODD, x.color != "warn", up * abs(x.value or 0.0), x.name))
    r.lines, r.more = lines[:LINES], r.cut + max(0, len(lines) - LINES)


def _series_name(key: Any) -> str:
    if isinstance(key, tuple):
        return ", ".join(str(k) for k in key if str(k) not in ("", "None"))
    return str(key)


def _short_names(title: str, table: dict[Any, Line]) -> None:
    """A panel of one measure that its title says already: "TYPE_A", not "p95 SHOP_DURATION_d, TYPE_A"."""
    keys = [k for k in table if isinstance(k, tuple) and len(k) > 1]
    if not keys or len(keys) < len(table) or len({k[0] for k in keys}) > 1:
        return
    said, measure = ({w for w in re.findall(r"[a-z]{3,}|p\d+", str(x).lower())} for x in (title, keys[0][0]))
    if measure & (said | {"count", "records"}):
        for k in keys:
            table[k].name = _series_name(k[1:]) or table[k].name


# --------------------------------------------------------------------------------------------- #
# what one question shares between its panels
# --------------------------------------------------------------------------------------------- #
@dataclass
class Shared:
    window: Window
    now: dt.datetime
    deadline: float | None = None                             # time.time() past which no usual period is started
    where: dict[str, str] = field(default_factory=dict)       # {"application": "RISK"}: values the question names (the
    #                                                           field's name in lower case, matched to each source's)
    back: bool = False                                        # a dashboard asked by its name: without a record in the period, what it shows
    exact: bool = False                                       # (0.18.0) the second date of a comparison: read as it is said, never moved to where the data end
    within: float = 600.0                                     # a reading this many seconds old at most is used again
    extents: dict[Any, tuple[Any, Any]] = field(default_factory=dict)
    locks: dict[Any, threading.Lock] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def once(self, key: Any, make: Callable[[], Any]) -> Any:
        """One computation per key for all the threads (the extent of a dataset shared by ten charts)."""
        with self.lock:
            own = self.locks.setdefault(key, threading.Lock())
        if not own.acquire(blocking=False):                   # another thread computes it
            let_go()
            own.acquire()
        try:
            if key not in self.extents:
                self.extents[key] = make()
            return self.extents[key]
        finally:
            own.release()

    def asked(self) -> Any:
        """The things the question names, under their names in each source."""
        from supagent.light.same import Asked

        return self.once("asked", lambda: Asked(self.where))


def _of(card: Any) -> Reading:
    return Reading(system=card.system, board=card.board, board_title=card.board_title or "", title=card.title or "",
                   link=card.link, ident=card.id)


# --------------------------------------------------------------------------------------------- #
# Superset
# --------------------------------------------------------------------------------------------- #
def _moment(v: Any) -> dt.datetime | None:
    """A date however the database writes it: Superset's epoch milliseconds, seconds or microseconds, 20260924, ISO in any form
    (Python 3.10 reads few of them). One that was not understood made a whole dashboard "no data" (0.14.3)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, dt.datetime):
        v = v.to_pydatetime(warn=False) if hasattr(v, "to_pydatetime") else v      # (0.18.0) pandas' own dates have no astimezone()
        return v.replace(tzinfo=None) if v == v else None      # (NaT is a datetime too, and equal to nothing)
    text = str(v).strip()
    if re.fullmatch(r"(?:19|20)\d\d[01]\d[0-3]\d(?:\.0)?", text):
        try:
            return dt.datetime.strptime(text[:8], "%Y%m%d")
        except ValueError:
            return None
    if isinstance(v, (int, float)) or re.fullmatch(r"\d{10,19}(?:\.\d+)?", text):
        n = float(v)
        scale = next((s for most, s in ((1e11, 1), (1e14, 1e3), (1e17, 1e6)) if abs(n) < most), 1e9)
        try:
            return dt.datetime.fromtimestamp(n / scale, dt.timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    if not re.search(r"\d{4}", text):
        return None
    try:
        from dateutil.parser import parse

        return parse(text).replace(tzinfo=None)
    except (ValueError, OverflowError):
        return None


def _extent(ds: Any, tc: str, start: dt.datetime, end: dt.datetime) -> tuple[Any, Any]:
    from supagent.knowledge import charts as K

    rows = K.run_query(K.extent_body(ds, tc, start, end))
    return (_moment(rows[0].get("first")), _moment(rows[0].get("last"))) if rows else (None, None)


def _of_metrics(ds: Any) -> bool:
    return ds.database.backend == "promagg"


@contextmanager
def _sampled(ds: Any, tc: str) -> Iterator[Callable[[dt.datetime, dt.datetime], bool]]:
    """Whether a metric has a sample between two moments, asked of Prometheus itself (milliseconds; SQL reads every sample of every
    series there). By SQL when the dataset is a query, or has row-level rules for this user, or Prometheus does not answer."""
    from superset import security_manager

    from supagent.sources import _promagg_connection

    def by_sql(a: dt.datetime, b: dt.datetime) -> bool:
        return _extent(ds, tc, a, b)[0] is not None

    conn = None
    try:
        if not (getattr(ds, "sql", None) or security_manager.get_rls_filters(ds)):
            conn = _promagg_connection(ds.database)
    except Exception as ex:  # pylint: disable=broad-except   (asked by SQL)
        log.info("supagent: %s is asked by SQL when it has samples: %s", ds.table_name, _short(ex))

    away: list[str] = []                                   # it did not answer once: not waited for again

    def direct(a: dt.datetime, b: dt.datetime) -> bool:
        if away:
            return by_sql(a, b)
        try:
            name = str(ds.table_name).replace("\\", "\\\\").replace('"', '\\"')
            got = conn.client.query(f'count(last_over_time({{__name__="{name}"}}[{max(60, int((b - a).total_seconds()))}s]))', conn.zone.utc_ms(b))
        except Exception as ex:  # pylint: disable=broad-except   (asked by SQL)
            away.append(_short(ex))
            log.info("supagent: %s is asked by SQL when it has samples: %s", ds.table_name, away[0])
            return by_sql(a, b)
        return any(x.points and float(x.points[-1][1]) > 0 for x in got)

    try:
        db.session.commit()                                # no connection of Superset's pool held during the questions
        yield direct if conn is not None else by_sql
    finally:
        if conn is not None:
            conn.close()


def _edges(ds: Any, tc: str, w: Window, now: dt.datetime) -> tuple[Any, Any]:
    """(0.14.3) The same for a Prometheus metric, from a few short moments: the end of the period, then the start of each usual one.
    The first and last sample of five weeks take a minute there (every sample of every series is read), and every panel waited
    for it. The first one is known to the usual period that has it. A metric that no usual period holds began in this one: it is
    compared with nothing (its empty past would make every count of today "new, usually 0")."""
    end, slack = min(w.end, now), dt.timedelta(seconds=max(300, w.seconds / 100))
    with _sampled(ds, tc) as has:
        last = end if has(end - slack, end) else _extent(ds, tc, w.start, end)[1]
        if last is None:
            return None, None
        weeks, days = [on_the_hour(w.before(k), w) for k in range(WEEKS, 0, -1)], sorted((on_the_hour(b, w) for b in w.days_before()), key=lambda b: b.start)
        for b in weeks + days:
            if has(b.start, b.start + slack):
                return b.start, last
        for b in weeks:                                    # not at their start: a metric of some hours of the day, or a young one
            if has(b.start, b.end):
                return b.end, last
    return w.start, last


class _Counted:
    """A chart that lists records, read as the number of records it lists."""

    def __init__(self, slc: Any) -> None:
        from supagent.knowledge import charts as K

        p = {k: v for k, v in K._params(slc).items() if k not in ("query_mode", "metric", "groupby", "x_axis")}
        self.params = json.dumps({**p, "metrics": [RECORDS]})


RECORDS = {"expressionType": "SQL", "sqlExpression": "COUNT(*)", "label": "records listed"}


def _times(params: dict[str, Any], ds: Any) -> list[str]:
    """The time columns a chart may be read by: the records' own time first, then those it filters and draws by itself."""
    from supagent.knowledge import charts as K

    cols = K._columns(ds)
    own = [K.time_column(params, ds), params.get("granularity_sqla")] + [
        f.get("subject") for f in params.get("adhoc_filters") or [] if isinstance(f, dict) and f.get("operator") == "TEMPORAL_RANGE"] + [params.get("x_axis")]
    return [c for c in dict.fromkeys(c for c in own if isinstance(c, str)) if c in cols and (cols[c].is_dttm or c == own[0])]


def _chart_body(slc: Any, ds: Any, w: Window, where: dict[str, str], tc: str | None = None) -> tuple[dict[str, Any], str, list[str], list[str]]:
    """The chart's measures over the whole window, per its dimensions, with its conditions."""
    from supagent.knowledge import charts as K

    if K._params(slc).get("query_mode") == "raw":          # a table of records: how many it lists
        slc = _Counted(slc)
    body, tc, dims, metrics = K.query_body(slc, ds, w.start, w.end, tc)
    q = body["queries"][0]
    q["columns"] = q["columns"][1:]                        # not per day: the window is one value (an average of averages
    q["row_limit"], q["series_columns"] = ROWS, []         # or a sum of distinct counts would be wrong)
    q["orderby"] = [[q["metrics"][0], False]]
    if not q["columns"]:
        q.pop("series_columns")
    cols = {c.column_name.lower(): c.column_name for c in ds.columns or []}
    own = {c.column_name for c in ds.columns or [] if not getattr(c, "expression", None)}
    for f, v in where.items():
        if f in cols and cols[f] in own and hosts.is_server(f):      # (0.21.0) srv-3 is srv-3.example.com:9100 in this table
            said = hosts.condition(_as_column(ds, cols[f]), [v], ilike=_has_ilike(ds))
            extras = q["extras"] = dict(q.get("extras") or {})
            extras["where"] = f"({extras['where']}) AND {said}" if extras.get("where") else said
        elif f in cols:
            q["filters"].append({"col": cols[f], "op": "==", "val": v})
    return body, tc, dims, metrics


def _has_ilike(ds: Any) -> bool:
    return str(getattr(getattr(ds, "database", None), "backend", "") or "") in ("osagg", "promagg", "postgresql", "clickhouse", "clickhousedb", "duckdb", "snowflake", "trino")


def _as_column(ds: Any, name: str) -> str:
    try:
        return str(ds.database.get_dialect().identifier_preparer.quote_identifier(name))
    except Exception:  # pylint: disable=broad-except   (a source without a dialect: the standard quotes)
        return '"' + name.replace('"', '""') + '"'


def _rows_and_sql(body: dict[str, Any]) -> tuple[list[dict[str, Any]], str]:
    """A chart query's rows, as the current user (their access is checked, row-level security applied), and its SQL."""
    from superset.charts.schemas import ChartDataQueryContextSchema
    from superset.commands.chart.data.get_data_command import ChartDataCommand

    command = ChartDataCommand(ChartDataQueryContextSchema().load(body))
    command.validate()
    q = (command.run().get("queries") or [{}])[0]
    if q.get("error"):
        raise RuntimeError(str(q["error"])[:800])
    return list(q.get("data") or []), str(q.get("query") or "")


def moved(sql: str, w: Window, to: Window) -> str | None:
    """The SQL Superset wrote for one period, for another: only its two dates change. None when they are not found once
    each (a time column kept as a number, a date also in the chart's own conditions)."""
    a, b = f"{w.start:%Y-%m-%d %H:%M:%S}", f"{w.end:%Y-%m-%d %H:%M:%S}"
    if a == b or sql.count(a) != 1 or sql.count(b) != 1:
        return None
    return sql.replace(a, "\0a").replace(b, "\0b").replace("\0a", f"{to.start:%Y-%m-%d %H:%M:%S}").replace(
        "\0b", f"{to.end:%Y-%m-%d %H:%M:%S}")


def _periods(slc: Any, ds: Any, wins: list[Window], where: dict[str, str], deadline: float | None = None,
             tc: str | None = None) -> tuple[list[dict[tuple, float]], bool]:
    """The chart's values in each period: ([{(measure, series...): value}], all its series are there). The first one is
    read by Superset; the others run its own SQL with their dates on one connection (Superset spends more on a query
    than the database does). Past the deadline: the periods read so far."""
    from supagent.knowledge import charts as K

    body, _tc, dims, metrics = _chart_body(slc, ds, wins[0], where, tc)
    rows, sql = _rows_and_sql(body)
    out = [_chart_table(rows, dims, metrics)]
    if len(rows) >= ROWS or len(wins) == 1:                # more names than read: a name missing before says nothing
        return out, len(rows) < ROWS
    others = [moved(sql, wins[0], w) for w in wins[1:]]
    if None in others:
        for w in wins[1:]:
            if deadline is not None and time.time() > deadline:
                break
            out.append(_chart_table(K.run_query(_chart_body(slc, ds, w, where, tc)[0]), dims, metrics))
        return out, True
    database = ds.database
    keys = [("sql", database.id, ds.catalog, ds.schema, _who(database), dims, metrics, text) for text in others]
    kept = [past(k) for k in keys]
    if None not in kept:
        return out + kept, True
    with database.get_raw_connection(catalog=ds.catalog, schema=ds.schema) as conn:
        cursor = conn.cursor()
        for text, key, table in zip(others, keys, kept):
            if table is None:
                if deadline is not None and time.time() > deadline:
                    break
                database.db_engine_spec.execute(cursor, str(text).rstrip().rstrip(";"), database)
                names = [str(d[0]) for d in cursor.description or []]
                table = _chart_table([dict(zip(names, _plain(r))) for r in cursor.fetchall()], dims, metrics)
                keep_past(key, table)
            out.append(table)
    return out, True


def _plain(row: Any) -> list[Any]:
    from decimal import Decimal

    return [float(v) if isinstance(v, Decimal) else v for v in row]


def _chart_table(rows: list[dict[str, Any]], dims: list[str], metrics: list[str]) -> dict[tuple, float]:
    out: dict[tuple, float] = {}
    for row in rows:
        key = tuple(str(row.get(d)) for d in dims)
        for m in metrics:
            v = row.get(m)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                out[(m, *key)] = float(v)
    return out


def _is_count(metric: Any, ds: Any = None) -> bool:
    """A number of events (nothing found is 0, and a few more or less are noise), not a level, a mean or a ratio."""
    text = metric if isinstance(metric, str) else ""
    if text and ds is not None:
        saved = next((m for m in ds.metrics or [] if m.metric_name == text), None)
        text = str(saved.expression) if saved is not None and saved.expression else text
    if isinstance(metric, dict):
        text = str(metric.get("aggregate") or "") + " " + str(metric.get("sqlExpression") or "") + " " + \
            str(metric.get("label") or "")
    return bool(re.search(r"\bcount\b|\bnumber\b|\bnombre\b|^\s*sum\b(?!.*/)", text, re.I)) and "/" not in text


def read_chart(card: Any, shared: Shared, usual: bool = True) -> Reading:
    """One Superset chart over the window, as the current user (dataset access and row-level security apply)."""
    from superset.connectors.sqla.models import SqlaTable
    from superset.models.slice import Slice

    from supagent.knowledge import charts as K

    r = _of(card)
    slc = db.session.get(Slice, int(card.panel))
    if slc is None:
        r.status, r.reason = "skipped", "the chart is gone"
        return r
    if not K.may_see(slc)[0]:
        r.status, r.reason = "skipped", "you may not see this chart"
        return r
    ds = db.session.get(SqlaTable, slc.datasource_id) if slc.datasource_type == "table" else None
    if ds is None:
        r.status, r.reason = "skipped", "its dataset is gone"
        return r
    w = shared.window
    named, missing = shared.asked().fields([c.column_name for c in ds.columns or []])
    where = {f.lower(): v for f, v in named.items()}
    r.note = _unfiltered(missing)
    try:
        body, main, dims, metrics = _chart_body(slc, ds, w, where)
        tc = main
        db.session.commit()                                # no connection of Superset's pool held during a query

        metric = _of_metrics(ds)

        def extent(col: str) -> tuple[Any, Any]:
            return shared.once((ds.id, col), lambda: _edges(ds, col, w, shared.now) if metric else _extent(ds, col, w.before(WEEKS + 1).start, min(w.end, shared.now)))

        def had(k: int) -> bool:                           # (once for the dataset: nine charts asked it nine times)
            return shared.once((ds.id, tc, k), lambda: _extent(ds, tc, w.before(k).start, w.before(k).end)[1] is not None)

        first, last = extent(main)
        for col in _times(K._params(slc), ds) if last is None else ():      # (0.14.3) no record is dated by the dataset's main
            if col != main and extent(col)[1] is not None:                    # column: by the one the chart itself uses
                tc, (first, last) = col, extent(col)
                break
        daily = None if metric else whole_days(r, w, first, last, shared.now, lambda a, b: _extent(ds, tc, a, b)[1] is not None,
                                               lambda b: _extent(ds, tc, w.before(WEEKS + 1).start, b - dt.timedelta(seconds=1))[1])
        w = daily or w
        if last is None and any(_chart_table(K.run_query(body), dims, metrics).values()):
            last = w.end                                   # its first and last record cannot be read: the chart itself has values
        if last is None or last < w.start:
            if last is not None:
                _no_data(r, last, had)
            elif metric:                                   # (its older samples were not looked for: only what was read is said)
                stopped = had(1) or had(2)
                r.status, r.reason = ("stale", "no data in this period, and there was some in the same period of the weeks before") if stopped else (
                    "empty", "no data in this period, nor in the same period of the two weeks before")
            else:
                r.status, r.reason = "empty", f"no record in the last {WEEKS + 1} weeks, by its time column {tc}"
            if shared.back and not w.named and r.status in ("quiet", "empty"):
                _as_shown(r, slc, ds, where, tc, last, shared)
            return r
        w = daily or _fit(r, w, last)
        usual = usual and not r.open
        measures = [RECORDS] if K._params(slc).get("query_mode") == "raw" else K.metrics_of(K._params(slc))
        counts = {K.label_of(m): _is_count(m, ds) for m in measures}
        wins = [w] + (usual_windows(r, w, first) if usual else [])
        got, whole = _periods(slc, ds, wins, where, shared.deadline, tc)
        table = {k: Line(name=_series_name(k), value=v) for k, v in got[0].items()
                 if v or not counts.get(k[0]) or len(k) == 1}
        events = all(counts.values())
        if not table and events and shared.where == {}:    # its source has data, none of it matches: 0, not "no data"
            table = {(n,): Line(name=n, value=0.0) for n in counts}
            got = got[:1] + [{(n,): sum(v for k, v in b.items() if k[0] == n) for n in counts} for b in got[1:]]
        befores = [b for b in got[1:] if b or events]
        _settle(r, table, befores, lambda key_: counts.get(key_[0], False))
        _short_names(r.title, table)
        r.unit = _chart_unit(K._params(slc))
        if not r.lines:
            r.status, r.reason = "empty", "nothing matches its conditions in this period"
        elif not whole:
            r.reason = f"more than {ROWS} names: the biggest are shown, not compared with their usual"
    except K.ChartSkip as ex:
        r.status, r.reason = "skipped", str(ex)
    return r


def _as_shown(r: Reading, slc: Any, ds: Any, where: dict[str, str], tc: str, last: dt.datetime | None, shared: Shared) -> None:
    """(0.14.3) A chart without a record in the period, on a dashboard asked by its name: what it shows when it is opened, over its
    last records or over its own period, said so and never judged. "No data" alone was the answer for every chart of a dashboard
    whose data come once a week."""
    from supagent.knowledge import charts as K

    w, params = shared.window, K._params(slc)
    if shared.deadline is not None and time.time() > shared.deadline - 3:
        return                                             # (no time left: the reason said before stays)
    if last is not None:
        win, label = w.ending(last + dt.timedelta(seconds=1)), f"its last records, up to {last:%Y-%m-%d %H:%M}"
    else:
        said = [f.get("comparator") for f in params.get("adhoc_filters") or [] if isinstance(f, dict) and f.get("operator") == "TEMPORAL_RANGE"] + [params.get("time_range")]
        text = next((x for x in said if isinstance(x, str) and x and x != "No filter"), "")
        if not text and _of_metrics(ds):
            return                                         # (every sample a metric ever had: never asked)
        start, end, label = dt.datetime(1990, 1, 1), shared.now + dt.timedelta(days=366), "all its records"
        if text:
            from superset.utils.date_parser import get_since_until

            since, until = get_since_until(text)
            shift = shared.now - dt.datetime.now() if " : " not in text else dt.timedelta(0)      # (a fixed "now")
            start, end, label = (since + shift if since else start), (until + shift if until else end), f"the dashboard's own period, {text}"
        win = Window(start, end, label, True)
    try:
        body, _tc, dims, metrics = _chart_body(slc, ds, win, where, tc)
        table = _chart_table(_rows_and_sql(body)[0], dims, metrics)
    except Exception as ex:  # pylint: disable=broad-except   (the reason said before stays)
        db.session.rollback()
        log.info("supagent: a chart was not read over its own period: %s", _short(ex))
        return
    lines = {k: Line(name=_series_name(k), value=v) for k, v in table.items() if v}
    if not lines:
        r.reason = f"{r.reason}, nor over {label}"
        return
    r.status, r.reason, r.own, r.unit = "ok", None, label, _chart_unit(params)
    _sort(r, list(lines.values()))
    _short_names(r.title, lines)


def _unfiltered(names: list[str]) -> str:
    return f"for every {', '.join(names)}: this panel cannot be filtered by it" if names else ""


def _chart_unit(params: dict[str, Any]) -> str | None:
    f = str(params.get("y_axis_format") or params.get("number_format") or "")
    return "percentunit" if f.endswith("%") else {"DURATION": "ms", "DURATION_SUB": "ms", "DURATION_COL": "ms"}.get(f)


ENOUGH = 3                 # usual periods with data below which nothing is said to be unusual (tools.USUAL_MIN_WEEKS)


def on_the_hour(past: Window, w: Window) -> Window:
    """A usual period of a long window, moved back to end on the hour: the same one for every question of that hour, so it is
    read once (half an hour of a day changes nothing in what is usual)."""
    if w.seconds < 43200:
        return past
    late = dt.timedelta(minutes=past.end.minute, seconds=past.end.second)
    return replace(past, start=past.start - late, end=past.end - late)


def usual_windows(r: Reading, w: Window, first: dt.datetime | None) -> list[Window]:
    """The usual periods the source still has whole: one it only half keeps (its first record is in the middle) would make
    every count of today look high. Fewer than three weeks: the same hours of the days before. `first`: its first record
    since one week before them all, or None (not known)."""
    slack = dt.timedelta(seconds=max(300, w.seconds / 100))

    def whole(some: list[Window]) -> list[Window]:
        return [b for b in some if first is None or first <= b.start + slack]

    weeks = whole([on_the_hour(w.before(k), w) for k in range(1, WEEKS + 1)])
    days = whole([on_the_hour(x, w) for x in w.days_before()]) if len(weeks) < ENOUGH else []
    if len(days) >= ENOUGH:
        r.against = "days"
        return days
    return weeks


def whole_days(r: Reading, w: Window, first: dt.datetime | None, last: dt.datetime | None, now: dt.datetime,
               any_in: Callable[[dt.datetime, dt.datetime], bool], newest: Callable[[dt.datetime], dt.datetime | None]) -> Window | None:
    """(0.15.0) A source whose records have a date and no hour (a business date, a daily load) is read by whole days: at 14:00 its "last
    24 hours" held the half day of today alone, compared with whole days: everything looked 50 % too low. None: its records have hours.
    `any_in`: a record strictly between two moments? `newest`: the last one before a moment."""
    from supagent.light.window import dated

    if first is None or last is None or first.time() != last.time() or first.date() == last.date():
        return None
    day, minute = dt.timedelta(days=1), dt.timedelta(minutes=1)
    if any_in(last - day + minute, last - minute):
        return None
    shift = dt.timedelta(hours=last.hour, minutes=last.minute, seconds=last.second)      # (a date kept in UTC: 01:00 here)
    shift -= day if shift > day / 2 else dt.timedelta(0)
    here = last.astimezone().utcoffset() or dt.timedelta(0)
    if abs(shift) > dt.timedelta(hours=3) and shift != here:      # (0.18.0) every day at 18:00 is an hour (the parcels leave), no date without one
        return None
    today, midnight = dt.datetime.combine(now.date(), dt.time()) + shift, dt.time()
    if w.end >= now - 10 * minute and w.start.time() != midnight:      # "last 24 hours", "last 7 days": as many whole days
        end = today
        if not w.named:                                    # (nothing on Sunday: the last day that has some)
            got = last if last < today else newest(today)
            if got is None:
                return None
            end = got + day
        win = replace(w, start=end - max(1, round(w.seconds / 86400)) * day, end=end)
    elif w.start.time() == midnight and (w.end.time() == midnight or w.end >= now - 10 * minute):
        win = replace(w, start=w.start + shift, end=w.end + shift if w.end.time() == midnight else max(w.end, today + minute))
    else:                                                  # "yesterday evening": that day
        start = dt.datetime.combine(w.start.date(), midnight) + shift
        win = replace(w, start=start, end=start + day)
    r.open = win.start <= today < win.end
    a, b = win.start - shift, win.end - shift
    r.whole = replace(w, start=a, end=b)
    r.days = f"{a:%d/%m}" if b - a <= day else dated(a, dt.datetime.combine((b - minute).date(), midnight) + day, False)
    return win


def _fit(r: Reading, w: Window, last: dt.datetime) -> Window:
    """The window up to the source's last record: the default one moves back whole, a period the question names keeps
    its start. Under five minutes or a hundredth of the window: as it is."""
    late = (w.end - last).total_seconds()
    if late <= max(300, w.seconds / 100):
        return w
    r.until = f"{last:%Y-%m-%d %H:%M}"
    end = last + dt.timedelta(seconds=1)
    if not w.named:
        r.moved = f"{w.ending(end).start:%d/%m %H:%M}|{end:%d/%m %H:%M}"      # (0.22.0) (always said: 57 minutes are one record more or less than in the period that is written)
        return w.ending(end)
    return Window(w.start, end, w.label, w.named)


def _no_data(r: Reading, last: dt.datetime | None, had: Callable[[int], bool]) -> Reading:
    """No record in the window: a source that stopped (it had some at the same time of the weeks before), or its usual
    silence (a batch that does not run on Sundays)."""
    before = 0
    for k in (1, 2):
        try:
            before += bool(had(k))
        except Exception:  # pylint: disable=broad-except   (not known: said as stopped)
            before += 1
    r.ended = f"{last:%d/%m/%Y}" + (f" {last:%H:%M}" if last.time() != dt.time() else "") if last else ""
    if before:
        r.status = "stale"
        r.reason = f"no data in this period (last record: {last:%Y-%m-%d %H:%M})" if last else \
            "no data in this period, nor in the weeks before it"
        if last is None:
            r.status = "empty"
    else:
        r.status = "quiet"
        r.reason = "no data in this period, as in the same period of the weeks before" + (f" (last record: {last:%Y-%m-%d %H:%M})" if last else "")
    return r


# --------------------------------------------------------------------------------------------- #
# Prometheus series (Grafana's panels, metrics by name)
# --------------------------------------------------------------------------------------------- #
def _iso(d: dt.datetime) -> str:
    return d.astimezone().isoformat(timespec="seconds")


def _step(w: Window) -> int:
    return max(30, int(math.ceil(w.seconds / POINTS / 15.0) * 15))


def first_point(w: Window, step: int) -> dt.datetime:
    """(0.19.0) Where the points of a period begin, so that the last one is its end: counted from the start, "now" was up to one step old (40 minutes over a week)."""
    return w.end - dt.timedelta(seconds=w.seconds // step * step)


def _series_of(raw: Any) -> list[tuple[dict[str, str], list[tuple[float, float]]]]:
    """The series of a query's answer, instant or range: [(labels, [(epoch seconds, value)])]."""
    rows = raw.get("data") if isinstance(raw, dict) else raw
    if isinstance(rows, dict):
        rows = rows.get("result")
    out = []
    for s in rows if isinstance(rows, list) else []:
        if not isinstance(s, dict):
            continue
        labels = s.get("metric") if isinstance(s.get("metric"), dict) else {}
        pts = []
        for p in s.get("values") or ([s["value"]] if s.get("value") is not None else []):
            try:
                t, v = (float(p[0]), float(p[1])) if isinstance(p, (list, tuple)) else (0.0, float(p))
            except (TypeError, ValueError, IndexError):
                continue
            if v == v and not math.isinf(v):
                pts.append((t, v))
        if pts:
            out.append(({str(k): str(v) for k, v in labels.items() if k != "__name__"}, pts))
    return out


def _legend(labels: dict[str, str], legend: str | None, alone: bool) -> str:
    if legend and legend != "__auto":
        text = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: labels.get(m.group(1), ""), legend).strip()
        if text:
            return text
    if alone and not labels:
        return ""
    short = {k: v for k, v in labels.items() if k not in ("job", "cluster", "endpoint", "prometheus")} or labels
    if len(short) == 1:
        return next(iter(short.values()))
    return ", ".join(f"{k}={v}" for k, v in sorted(short.items())[:4])


def _ident(n: int, labels: dict[str, str]) -> tuple:
    """A series of a panel: its query and its labels (several series may have the same legend)."""
    return (n, tuple(sorted(labels.items())))


def _apart(table: dict[tuple, Line]) -> None:
    """Series with the same legend get what tells them apart: "cpu (instance=srv-1)"."""
    same: dict[str, list[tuple]] = {}
    for key, line in table.items():
        same.setdefault(line.name, []).append(key)
    for name, keys in same.items():
        if len(keys) < 2:
            continue
        sets = [dict(k[1]) for k in keys]
        differ = [x for x in sorted({x for s in sets for x in s}) if len({s.get(x) for s in sets}) > 1]
        for k, s in zip(keys, sets):
            more = ", ".join(f"{x}={s[x]}" for x in differ if x in s)[:120] or (f"query {k[0] + 1}" if len({x[0] for x in keys}) > 1 else "")
            table[k].name = f"{name} ({more})" if name and more else more or name


def _same(table: dict[tuple, str], got: dict[tuple, tuple[str, float]]) -> dict[tuple, float]:
    """The values of another week under the series of this one: the same labels, else (a pod replaced since) the same
    legend when it is one series' alone, then and now."""
    out = {k: got[k][1] for k in table if k in got}
    if len(out) < len(table):
        then: dict[tuple, list[float]] = {}
        for k, (name, v) in got.items():
            then.setdefault((k[0], name), []).append(v)
        now: dict[tuple, int] = {}
        for k, name in table.items():
            now[(k[0], name)] = now.get((k[0], name), 0) + 1
        for k, name in table.items():
            if k not in out and now[(k[0], name)] == 1 and len(then.get((k[0], name)) or ()) == 1:
                out[k] = then[(k[0], name)][0]
    return out


def _level_line(name: str, pts: list[tuple[float, float]]) -> Line:
    top = max(pts, key=lambda p: p[1])
    avg = sum(v for _t, v in pts) / len(pts)
    at = f"{dt.datetime.fromtimestamp(top[0]):%a %H:%M}" if top[0] > 1e8 else ""
    return Line(name=name, value=avg, last=pts[-1][1], peak=top[1], peak_at=at)


def _colored(line: Line, thresholds: list[str], base: str | None) -> None:
    """The color the panel gives the last value (and the peak: a threshold crossed in the period is said)."""
    from supagent.grafana import _color

    if not thresholds:
        return
    for v, which in ((line.last if line.last is not None else line.value, ""), (line.peak, " (its peak)")):
        if v is None:
            continue
        color, reached = _color(v, thresholds)
        color = base if reached is None and base else color
        kind = "bad" if BAD_COLORS.search(color or "") else "warn" if WARN_COLORS.search(color or "") else ""
        if kind and (not line.color or (kind == "bad" and line.color == "warn" and not which)):
            line.color = kind if not which else "warn"         # over now: red; only at its peak: a warning
            line.step = (reached or f"{color} below its first threshold") + which
            if not which:
                break


def stands_out(line: Line) -> bool:
    """Its peak deserves to be compared with the usual peaks: a threshold crossed then, or far over its average."""
    if line.peak is None or line.verdict in ("high", "new") or line.color == "bad":
        return False
    return bool(line.color) or (line.value is not None and line.peak > SPIKY * max(line.value, 0.0) and line.peak > 0)


def judge_peak(line: Line, peaks: list[float]) -> None:
    """A spike the average hides (a licence pool full for ten minutes) is unusual; a threshold crossed every week the
    same is not."""
    if len(peaks) < 2 or line.peak is None:
        return
    line.usual_peak = max(peaks)
    if line.peak > SPIKE * line.usual_peak or (line.color and line.peak > (1 + SMALL) * line.usual_peak):
        line.verdict = "spike"
    elif line.color == "warn":
        line.color = line.step = ""


def read_grafana(cards: list[Any], shared: Shared, deadline: float, usual: bool = True,
                 done: Callable[[Reading], None] | None = None,
                 early: Callable[[Reading], None] | None = None, wide: int = 6) -> list[Reading]:
    """Grafana panels over the window, through its MCP server in as few sessions as possible: every panel's values
    first (told to `early`: what is shown when the time is over), then the usual ones while there is time."""
    from supagent import grafana as G

    w, step = shared.window, _step(shared.window)
    default_ds = str(setting("grafana.datasource", "") or "")
    asked = shared.asked()
    if asked.where:
        asked.learn(str(u).split(":", 1)[1] for c in cards for u in c.uses or [] if str(u).startswith("metric:"))
    rest: dict[tuple[int, int], dict[str, str]] = {}       # what a query could not be limited to
    out = {c.id: _of(c) for c in cards}
    jobs = []                                              # (card, n-th query, expr, legend, datasource)
    for c in cards:
        spec, r = c.spec or {}, out[c.id]
        r.unit, r.level = spec.get("unit"), RANGE not in str(spec.get("queries"))    # $__range: a total, no level
        for n, q in enumerate(spec.get("queries") or []):
            ds = str(q.get("datasource") or default_ds)
            if not ds or ds.startswith("$") or ds.startswith("-- "):
                ds = default_ds
            if not ds:
                r.status, r.reason = "skipped", "its datasource is not known (setting grafana.datasource)"
                continue
            expr = q["expr"].replace(RANGE_S, str(w.seconds)).replace(RANGE, f"{w.seconds}s")
            if asked.where:                                 # the thing the question names, under its name in each metric
                expr, rest[(c.id, n)] = asked.expr(expr)
            jobs.append((c, n, expr, q.get("legend"), ds))
            r.query = r.query or expr
        if not spec.get("queries"):
            r.status, r.reason = "skipped", spec.get("why") or "it has no query"

    def ask(todo: list[tuple], wins: list[Window], mean: str = "") -> list[Any]:
        """The answers of these queries over each window, a window after the other, in as few sessions as possible; what is
        past (`mean`) is read once an hour, whoever asks."""
        items: list[Any] = []
        for win, (_c, _n, expr, _l, ds) in ((x, j) for x in wins for j in todo):
            whole = RANGE in str((_c.spec or {}).get("queries"))
            if mean and not whole and (_c.id, _n) not in plain:      # one number per series instead of a hundred points
                expr, whole = f"{mean}_over_time(({expr})[{win.seconds}s:{step}s])", True
            items.append(("query_prometheus", {"datasourceUid": ds, "expr": expr, "endTime": _iso(win.end), **(
                {"queryType": "instant"} if whole else
                {"queryType": "range", "startTime": _iso(first_point(win, step)), "stepSeconds": step})}))
        if not mean:
            return send(items)
        out_ = [past(("grafana", x)) for x in items]
        new = [i for i, x in enumerate(out_) if x is None]
        for i, x in zip(new, send([items[i] for i in new])):
            out_[i] = x
            if not isinstance(x, Exception):
                keep_past(("grafana", items[i]), x)
        return out_

    def send(items: list[Any]) -> list[Any]:
        got: list[Any] = []
        size = max(1, wide) * 6
        for i in range(0, len(items), size):
            if time.time() > deadline:
                got += [TimeoutError()] * (len(items) - len(got))
                break
            got += [TimeoutError() if isinstance(x, Exception) and time.time() > deadline else x
                    for x in G.call_many(items[i:i + size], concurrency=max(1, wide), until=deadline)]
        for turn, pause in enumerate((0.6, 1.5, 3.0, 6.0), 1):       # the metrics store refuses some when too many come at once
            busy = [i for i, x in enumerate(got) if isinstance(x, Exception) and BUSY.search(str(x))]
            if not busy or time.time() + pause > deadline:
                break
            time.sleep(pause)
            for i, x in zip(busy, G.call_many([items[i] for i in busy], concurrency=max(1, wide >> turn), until=deadline)):
                got[i] = x
        return got

    plain: set[tuple[int, int]] = set()                    # queries whose server has no subquery: their points are read
    values: dict[int, dict[tuple, Line]] = {c.id: {} for c in cards}
    legends: dict[int, dict[tuple, str]] = {c.id: {} for c in cards}       # the series' names, before they are told apart

    def named(c: Any, n: int, labels: dict[str, str], legend: str | None, alone: bool) -> str:
        many = len((c.spec or {}).get("queries") or []) > 1
        return _legend(labels, legend, alone) or (f"query {n + 1}" if many else c.title or "")

    for (c, n, _expr, legend, _ds), raw in zip(jobs, ask(jobs, [w])):
        r = out[c.id]
        if isinstance(raw, TimeoutError):
            r.status, r.reason = "late", "not read in the time given"
            continue
        if isinstance(raw, Exception):
            if not values[c.id]:
                r.status, r.reason = "error", _short(raw)
            continue
        found, r.note = _only(_series_of(raw), rest.get((c.id, n)) or {})
        each_line = []
        for labels, pts in found:
            name = named(c, n, labels, legend, len(found) == 1)
            line = _level_line(name, pts) if r.level else Line(name=name, value=pts[-1][1])
            _colored(line, (c.spec or {}).get("thresholds") or [], (c.spec or {}).get("base"))
            each_line.append((_ident(n, labels), line))
        if len(each_line) > SERIES:                        # all were read: what is past a threshold and the biggest are kept
            each_line.sort(key=lambda x: (x[1].color != "bad", not x[1].color, -abs(x[1].value or 0.0)))
            r.cut += len(each_line) - SERIES
        for key, line in each_line[:SERIES]:
            values[c.id][key], legends[c.id][key] = line, line.name
        if found and r.status == "error":
            r.status, r.reason = "ok", None
    for table in values.values():
        _apart(table)
    if early is not None:
        for c in cards:
            if values[c.id]:
                r = copy.copy(out[c.id])
                _sort(r, [copy.copy(x) for x in values[c.id].values()])
                r.reason, r.partial = "its history was not read in time", True
                _unsure(r)
                early(r)
    befores: dict[int, list[dict[tuple, float]]] = {c.id: [] for c in cards}
    cut: set[int] = set()                                  # panels with a week not read
    live = [j for j in jobs if values[j[0].id]]

    def gather(todo: list[tuple], wins: list[Window], answers: list[Any]) -> dict[int, list[dict[tuple, float]]]:
        """{panel: its series' values in each window that has some}, under the series of this period."""
        got: dict[int, list[dict[tuple, float]]] = {}
        for i in range(len(wins)):
            each: dict[int, dict[tuple, tuple[str, float]]] = {}
            for (c, n, _e, legend, _d), raw in zip(todo, answers[i * len(todo):(i + 1) * len(todo)]):
                if isinstance(raw, Exception):
                    cut.add(c.id)
                    continue
                found = _only(_series_of(raw), rest.get((c.id, n)) or {})[0]
                for labels, pts in found:
                    each.setdefault(c.id, {})[_ident(n, labels)] = (named(c, n, labels, legend, len(found) == 1),
                                                                   sum(v for _t, v in pts) / len(pts))
            for cid, series in each.items():
                got.setdefault(cid, []).append(_same(legends[cid], series))
        return got

    if usual:
        for weeks in ([1], list(range(2, WEEKS + 1))):     # the first alone: what its server cannot do is asked another way
            if time.time() > deadline or not live:
                break
            wins = [on_the_hour(w.before(k), w) for k in weeks]
            answers = ask(live, wins, "avg")
            failed = [i for i, x in enumerate(answers) if isinstance(x, Exception) and not isinstance(x, TimeoutError)]
            if failed and weeks == [1]:
                plain |= {(live[i][0].id, live[i][1]) for i in failed}
                for i, x in zip(failed, ask([live[i] for i in failed], wins)):
                    answers[i] = x
            for cid, got in gather(live, wins, answers).items():
                befores[cid] += got
        short = [j for j in live if len(befores[j[0].id]) < ENOUGH and j[0].id not in cut]
        days = [on_the_hour(x, w) for x in w.days_before()]
        if short and days and time.time() < deadline:      # its server keeps less than three weeks
            for cid, got in gather(short, days, ask(short, days, "avg")).items():
                if len(got) >= ENOUGH:
                    befores[cid], out[cid].against = got, "days"
    for c in cards:
        if values[c.id]:
            _settle(out[c.id], values[c.id], befores[c.id], lambda _k: False)
    spiky = {c.id for c in cards if len(befores[c.id]) >= ENOUGH and any(stands_out(x) for x in values[c.id].values())}
    again = [j for j in jobs if j[0].id in spiky and (j[0].id, j[1]) not in plain]
    peaks: dict[tuple, list[float]] = {}
    for by_days in (False, True):
        some = [j for j in again if (out[j[0].id].against == "days") is by_days]
        wins = [on_the_hour(x, w) for x in (w.days_before()[:3] if by_days else [w.before(k) for k in range(1, 4)])]
        if not some or time.time() > deadline:
            continue
        for (c, n, _e, legend, _d), raw in zip(some * len(wins), ask(some, wins, "max")):
            if isinstance(raw, Exception):
                cut.add(c.id)
                continue
            found = _only(_series_of(raw), rest.get((c.id, n)) or {})[0]
            week = {_ident(n, labels): (named(c, n, labels, legend, len(found) == 1), pts[-1][1]) for labels, pts in found}
            for key, top in _same({k: x for k, x in legends[c.id].items() if k[0] == n}, week).items():
                peaks.setdefault((c.id, key), []).append(top)
    over = usual and time.time() > deadline
    for c in cards:
        r = out[c.id]
        if values[c.id]:
            for key, line in values[c.id].items():
                if stands_out(line):
                    judge_peak(line, peaks.get((c.id, key)) or [])
            _sort(r, list(values[c.id].values()))
            if all(COUNTED.search(j[2]) and "/" not in j[2] for j in jobs if j[0].id == c.id):
                for line in r.lines:
                    _counted(line)
        elif r.status == "ok":
            r.status, r.reason = "empty", "no data in this period" + _for(asked.where)
        r.partial = bool(values[c.id]) and usual and (over or c.id in cut)
        if r.partial:
            _unsure(r)
        if done is not None:
            done(r)
    return list(out.values())


COUNTED = re.compile(r"\bincrease\s*\(")


def _counted(line: Line) -> None:
    """Prometheus stretches an increase to the ends of its period: 2.03 out-of-memory kills are 2."""
    for f in ("value", "usual", "last", "peak", "usual_peak"):
        v = getattr(line, f)
        if v is not None and abs(v) >= 1 and abs(v - round(v)) <= 0.03 * min(abs(v), 10):
            setattr(line, f, float(round(v)))


def _unsure(r: Reading) -> None:
    """A reading cut short: an orange threshold is no news before the weeks before are known (it may cross it every week)."""
    for x in r.lines:
        if x.color == "warn" and x.verdict not in ODD:
            x.color = x.step = ""


def _for(where: dict[str, str]) -> str:
    return f" for {', '.join(where.values())}" if where else ""


def _only(series: list[tuple[dict[str, str], Any]], where: dict[str, str]) -> tuple[list, str]:
    """The series of the things the question names, when the query itself could not be limited to them: by their labels; a
    note when they have none that says it."""
    from supagent.light.same import left

    missing = []
    for k, v in where.items():
        said = [left(labels, {k: v}) for labels, _p in series]
        if any(x is not None for x in said):
            series = [x for x, ok in zip(series, said) if ok]
        else:
            missing.append(k)
    return series, _unfiltered(missing)


def _quoted(v: Any) -> str:
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


# --------------------------------------------------------------------------------------------- #
# OpenSearch Dashboards
# --------------------------------------------------------------------------------------------- #
def _index_database(pattern: str) -> Any:
    """The OpenSearch database of Superset, among those the user may query, that has the indices of a pattern."""
    from superset.models.core import Database

    from supagent.light.indices import fits
    from supagent.security import can_use_database
    from supagent.sources import _connection, agent_databases

    rows = [d for d in agent_databases(db.session.query(Database).order_by(Database.id).all())
            if d.backend == "osagg" and can_use_database(d)]
    errors = []
    for d in rows:
        try:
            conn = _connection(d, extract=False)
            try:
                names = [str(n) for n in conn.list_tables()]
            finally:
                conn.close()
        except Exception as ex:  # pylint: disable=broad-except   (the next one)
            errors.append(f"{d.database_name}: {str(ex)[:120]}")
            continue
        if any(fits(pattern, n) for n in names):
            return d
    if errors and len(errors) == len(rows):
        raise RuntimeError("the OpenSearch database does not answer: " + errors[0])
    return None


def read_osd(card: Any, shared: Shared, usual: bool = True) -> Reading:
    """One visualization of OpenSearch Dashboards over the window: one request for the period and the usual ones."""
    from superset.models.core import Database

    from supagent.light import osdquery as Q
    from supagent.light.same import index_fields
    from supagent.sources import _connection, refuse_ruled

    r, spec, w = _of(card), card.spec or {}, shared.window
    r.unit = spec.get("unit")
    if spec.get("why") or not spec.get("index"):
        r.status, r.reason = "skipped", spec.get("why") or "nothing to compute"
        return r

    def where_is() -> int | None:
        d = _index_database(spec["index"])
        if d is not None:
            refuse_ruled(d, [("", spec["index"])])
        return d.id if d is not None else None

    did = shared.once(("osd", spec["index"]), where_is)
    if did is None:
        r.status, r.reason = "skipped", f"no OpenSearch database of Superset you may use has the indices {spec['index']}"
        return r
    if shared.where:
        parents, fields = shared.once(("osd-fields", spec["index"]), lambda: index_fields(spec["index"]))
        if fields:
            named, missing = shared.asked().fields(fields, parents)
            r.note = _unfiltered(missing)
            tries = [([f], v) for f, v in named.items()]
        else:                                              # an index not learned: the names a field may have
            tries = [([f, f.upper(), f.capitalize()], v) for f, v in shared.where.items()]
        spec = {**spec, "filter": list(spec.get("filter") or []) + [
            hosts.query(at, v) if hosts.is_server(some[0]) else {"multi_match": {"query": v, "type": "phrase", "lenient": True, "fields": at}}
            for some, v in tries for at in [[x + end for x in some for end in ("", ".keyword")]]]}
    database = db.session.get(Database, did)
    conn = _connection(database, extract=False)
    db.session.commit()
    try:
        def stamp(d: dt.datetime) -> str:
            return d.replace(tzinfo=conn.tz).isoformat()

        def last_record() -> Any:
            res = conn.transport.search(spec["index"], {"size": 0, "track_total_hits": False, "query": {"range": {
                spec["time"]: {"gte": stamp(w.before(WEEKS + 1).start), "lt": stamp(w.end)}}},
                "aggs": {"a": {"min": {"field": spec["time"]}}, "b": {"max": {"field": spec["time"]}}}})
            a = res.get("aggregations") or {}
            out = []
            for k in ("a", "b"):
                v = (a.get(k) or {}).get("value")
                out.append(dt.datetime.fromtimestamp(v / 1000, conn.tz).replace(tzinfo=None) if v else None)
            return tuple(out)

        first, last = shared.once(("osd-extent", did, spec["index"], spec["time"]), last_record)

        def some(a: dt.datetime, b: dt.datetime) -> bool:
            return conn.transport.count(spec["index"], {"range": {spec["time"]: {"gt": stamp(a), "lt": stamp(b)}}}) > 0

        def newest(b: dt.datetime) -> Any:
            res = conn.transport.search(spec["index"], {"size": 0, "track_total_hits": False, "query": {"range": {spec["time"]: {
                "gte": stamp(w.before(WEEKS + 1).start), "lt": stamp(b)}}}, "aggs": {"b": {"max": {"field": spec["time"]}}}})
            v = ((res.get("aggregations") or {}).get("b") or {}).get("value")
            return dt.datetime.fromtimestamp(v / 1000, conn.tz).replace(tzinfo=None) if v else None
        daily = whole_days(r, w, first, last, shared.now, some, newest)
        w = daily or w
        if last is None or last < w.start:
            def had(k: int) -> bool:
                b = w.before(k)
                return conn.transport.count(spec["index"], {"range": {spec["time"]: {
                    "gte": stamp(b.start), "lt": stamp(b.end)}}}) > 0
            return _no_data(r, last, had)
        w = daily or _fit(r, w, last)
        usual = usual and not r.open
        wins = [("now", w)] + ([(f"w{k}", x) for k, x in enumerate(usual_windows(r, w, first), 1)] if usual else [])
        # the period and its usual ones in one request; the usual ones alone are kept for the hour
        key = ("osd", did, _who(database), json.dumps(spec, sort_keys=True, default=str), [(stamp(x.start), stamp(x.end)) for _k, x in wins[1:]])
        before = past(key) if len(wins) > 1 else None
        res = conn.transport.search(spec["index"], Q.body(spec, [(k, stamp(x.start), stamp(x.end)) for k, x in (wins if before is None else wins[:1])]))
        got = Q.rows(spec, res, w.seconds)
        whole = [not Q.cut(res, k0) for k0, _w in wins[1:]] if before is None else before[1]
        if before is None and len(wins) > 1:
            keep_past(key, ({k0: dict(got.get(k0) or {}) for k0, _w in wins[1:]}, whole))
        elif before is not None:
            got = {**got, **before[0]}
    finally:
        conn.close()
    counts = {m.get("name") for p in spec.get("parts") or [] for m in p["metrics"] if m["type"] in ("count", "value_count") and not m.get("per")}
    table = {k: Line(name=_series_name(k), value=v) for k, (_n0, v) in (got.get("now") or {}).items()}
    r.lowest = Q.lowest(spec)
    if r.lowest:                                           # the 5 with the least: not the other names read with them
        shown = Q.shown_first(spec)
        table = dict(sorted(table.items(), key=lambda kv: kv[1].value or 0.0)[:shown])
    for line in table.values():
        for lo, hi in spec.get("levels") or []:
            if hi is None and line.value is not None and line.value >= float(lo):
                line.color, line.step = "bad", f"its threshold line, {_n(float(lo))}"
    for key, line in table.items():                        # (0.14.2) a Grafana panel's thresholds, where they are said of its measure
        if key[0] in (spec.get("steps") or []):
            _colored(line, spec.get("thresholds") or [], spec.get("base"))
            if line.color == "bad" and key[0] in (spec.get("tops") or []):
                line.color, line.step = "warn", line.step + " (its peak)"
    _settle(r, table, [{k: v for k, (_n1, v) in (got.get(k0) or {}).items()} for k0, _w in wins[1:]],
            lambda key: key[0] in counts, whole, not r.lowest and not Q.cut(res, "now"))
    for key, line in table.items():                        # an extreme that crosses it every week is no news
        if line.color == "warn" and key[0] in (spec.get("tops") or []) and line.verdict == "normal":
            line.color = line.step = ""
    _short_names(r.title, table)
    if not any(x.value for x in r.lines) and not any(x.verdict for x in r.lines):
        r.status, r.reason = "empty", "nothing matches its conditions in this period"
    return r


def read_documents(card: Any, shared: Shared, usual: bool = True) -> Reading:
    """(0.14.2) A Grafana panel on OpenSearch or Elasticsearch: its queries on each index, read as a Kibana panel's are (Superset's
    own database, the rights of the person who asks), in one reading."""
    spec, got = card.spec or {}, None
    for part in spec.get("documents") or []:
        one = copy.copy(card)
        one.spec = {**part, **{k: spec[k] for k in ("unit", "thresholds", "base") if spec.get(k)}}
        r = read_osd(one, shared, usual)
        got = r if got is None else together(got, r)
    return got if got is not None else _of(card)


def together(a: Reading, b: Reading) -> Reading:
    """One panel read in two parts: the lines of both; what one of them could not give is said when the other gave nothing."""
    if not b.lines or not a.lines:
        best, rest = (a, b) if a.lines or not b.lines else (b, a)
        best.partial = best.partial or rest.status in ("error", "late")
        return best
    a.cut += b.cut + a.more - a.cut + b.more - b.cut
    a.compared, a.partial, a.note = a.compared and b.compared, a.partial or b.partial, a.note or b.note
    _sort(a, a.lines + b.lines)
    return a


# --------------------------------------------------------------------------------------------- #
# many panels at the same time
# --------------------------------------------------------------------------------------------- #
PATIENCE = 10.0            # seconds always given to every panel; past it, a few slow ones no longer hold the answer


def read_cards(username: str, cards: Iterable[Any], shared: Shared, seconds: float | None = None, usual: bool = True,
               done: Callable[[Reading], None] | None = None, hurry: bool = False) -> list[Reading]:
    """These panels, in the order given; `done` is told each one as soon as it is read (from this thread). `hurry`: a person
    waits; when three quarters are read, the others have two times and a half as long as those took, then they are read behind.
    A panel known to be slow (within the hour) is left to that second reading at once: it would hold a thread and load its source."""
    from flask import current_app

    from supagent.security import acting_as

    cards = list(cards)
    seconds = float(seconds or setting("light.read_seconds", 30) or 30)
    deadline = shared.deadline = time.time() + seconds
    app = current_app._get_current_object()
    db.session.commit()
    ids = {c.id: _Plain(c) for c in cards}
    todo: "queue.Queue[Any]" = queue.Queue()
    results: "queue.Queue[Reading]" = queue.Queue()
    grafana = [c for c in ids.values() if _through_grafana(c)]
    rest = [c for c in ids.values() if not _through_grafana(c)]
    aside: dict[int, float] = {}
    if hurry and len(ids) > 2:                         # (asked alone, it is read with all the time there is)
        aside = {c.id: took for c in rest if (took := slowness(c.id)) and _kept(_key(username, c, shared, usual), shared.within) is None}
    for c in rest:
        if c.id not in aside:
            todo.put(c)

    def one(card: Any) -> Reading:
        t0 = time.time()
        key = _key(username, card, shared, usual)
        kept = _kept(key, shared.within)
        if shared.back and card.system == "superset" and kept is not None and kept.status in ("quiet", "empty"):
            key = (*key, "back")                               # nothing in the period: what it shows is another reading
            kept = _kept(key, shared.within)
        if kept is not None:
            return kept
        try:
            r = (read_chart if card.system == "superset" else read_osd if card.system == "osd" else read_documents)(card, shared, usual)
        except Exception as ex:  # pylint: disable=broad-except   (one panel's error never stops the others)
            db.session.rollback()
            r = _of(card)
            r.status, r.reason = "error", _short(ex)
        r.seconds, r.partial = round(time.time() - t0, 2), usual and time.time() > deadline
        _took(card.id, r.seconds)
        _keep((*key, "back") if r.own and key[-1] != "back" else key, r)
        return r

    def work() -> None:
        try:
            with acting_as(username):
                while time.time() < deadline:
                    try:
                        card = todo.get_nowait()
                    except queue.Empty:
                        return
                    results.put(one(card))
        except Exception as ex:  # pylint: disable=broad-except
            log.warning("supagent: a reading thread ended: %s", _short(ex))
        finally:
            pass

    halfway: dict[int, Reading] = {}

    def work_grafana(grafana: list[Any]) -> None:
        with app.app_context():
            try:
                with acting_as(username):
                    keys = {c.id: _key(username, c, shared, usual) for c in grafana}
                    again = [k for k in (_kept(keys[c.id], shared.within) for c in grafana) if k is not None]
                    for r in again:
                        results.put(r)
                    todo_ = [c for c in grafana if c.id not in {r.ident for r in again}]
                    mixed = {c.id: c for c in todo_ if (c.spec or {}).get("documents")}

                    def read(r: Reading) -> None:
                        if (c := mixed.get(r.ident)) is not None:       # it has queries on documents too
                            try:
                                r = together(r, read_documents(c, shared, usual))
                            except Exception as ex:  # pylint: disable=broad-except   (the others are shown)
                                db.session.rollback()
                                r.partial = True
                                log.info("supagent: the documents of panel %s were not read: %s", r.title, _short(ex))
                        _keep(keys[r.ident], r)
                        results.put(r)

                    if todo_:
                        read_grafana(todo_, shared, deadline, usual, read, lambda r: halfway.__setitem__(r.ident, r), wide)
            except Exception as ex:  # pylint: disable=broad-except   (Grafana does not answer: each panel says so)
                for c in grafana:
                    r = _of(c)
                    r.status, r.reason = "error", _short(ex)
                    results.put(r)
            finally:
                db.session.remove()

    def in_app() -> None:
        with app.app_context():
            try:
                work()
            finally:
                db.session.remove()

    n = min(len(rest), max(1, int(setting("light.threads", 6) or 6)))
    threads = [threading.Thread(target=in_app, daemon=True, name=f"supagent-read-{i}") for i in range(n)]
    by_board: dict[str, list[Any]] = {}
    for c in grafana:
        by_board.setdefault(c.board, []).append(c)
    wide = max(2, int(setting("light.threads", 6) or 6) // max(1, len(by_board)))
    threads += [threading.Thread(target=work_grafana, args=(some,), daemon=True, name=f"supagent-read-grafana-{i}")
                for i, some in enumerate(by_board.values())]       # a slow dashboard keeps its own time
    for t in threads:
        t.start()
    got: dict[int, Reading] = {}
    begun, most, slow = time.time(), 0.0, False
    let_go()
    while len(got) < len(ids) - len(aside):
        left = deadline + 1.0 - time.time()
        if hurry and not most and len(got) >= max(3, 0.75 * (len(ids) - len(aside))):
            most = time.time() - begun
        if most and time.time() - begun > max(PATIENCE, 2.5 * most):
            slow = True
            break
        if left <= 0 or (results.empty() and not any(t.is_alive() for t in threads)):
            break
        try:
            r = results.get(timeout=min(left, 0.25))
        except queue.Empty:
            continue
        if r.ident not in got:
            got[r.ident] = r
            if done is not None:
                done(r)
    out = []
    for cid, c in ids.items():
        r = got.get(cid) or halfway.get(cid)
        if r is None:
            r = _of(c)
            r.status, r.reason = "late", "slower than the others: it is still being read" if slow else f"not read within {int(seconds)} seconds"
            if cid in aside:
                r.reason = f"it takes more than {int(aside[cid])} seconds, " + ("ask for it alone or open it" if aside[cid] >= HOPELESS else "it is read apart")
            elif not _through_grafana(c) and time.time() - begun >= SLOW:   # (left before its time: its own end says how long it
                _took(cid, time.time() - begun, at_least=True)            # took; 0.14.1: a short limit made every panel a slow one)
        out.append(r)
    return out


SLOW, HOPELESS = 28.0, 85.0             # seconds: a panel that would take all the time of an answer; one not read behind either
_SLOW: dict[int, tuple[float, float]] = {}                          # card -> when, how long it took at least


def _through_grafana(card: Any) -> bool:
    """Read through Grafana's MCP server; its panels on documents only are read in Superset's own database (0.14.2)."""
    return card.system == "grafana" and (bool((card.spec or {}).get("queries")) or not (card.spec or {}).get("documents"))


def _took(card_id: int, seconds: float, at_least: bool = False) -> None:
    if seconds >= SLOW:
        _SLOW[card_id] = (time.time(), max(seconds, slowness(card_id)) if at_least else seconds)
    elif not at_least:
        _SLOW.pop(card_id, None)


def slowness(card_id: int) -> float:
    """The seconds a panel took when it was read in the last hour, when it is a slow one (0: it is not)."""
    when, took = _SLOW.get(card_id, (0.0, 0.0))
    return took if time.time() - when < 3600 else 0.0


KEEP_SECONDS, KEEP_MAX = 600, 2000
READER = 11                # changed with what a reading holds or how it is judged: an older one is not used
_READ: dict[tuple, tuple[float, Reading]] = {}
_READ_LOCK = threading.Lock()


def _key(username: str, card: Any, shared: Shared, usual: bool) -> tuple:
    """What a reading depends on: who asks (their access and row-level security; Grafana is read with one account for all: the
    same for everyone who may open it), the panel as it is, the period."""
    w = shared.window
    return (READER, "" if card.system == "grafana" and not (card.spec or {}).get("documents") else username, card.id, json.dumps(card.spec or {}, sort_keys=True, default=str), w.start, w.end, w.named, usual,
            json.dumps(shared.where, sort_keys=True))


def ready_window(username: str, ids: list[int], w: Window) -> Window:
    """The period of five minutes before when these panels were read for it and not yet for this one: answered at once
    with figures at most ten minutes old, their period said as it is."""
    from supagent.models import BoardCard

    first = db.session.get(BoardCard, ids[0])
    if first is None:
        return w
    step = dt.timedelta(minutes=5)
    before = Window(w.start - step, w.end - step, w.label, w.named)
    here, there = (_kept(_key(username, first, Shared(x, w.end, where={}), True)) for x in (w, before))
    return before if here is None and there is not None else w


def _shared_cache() -> Any:
    """Superset's own data cache (every web and worker process reads it), None when it keeps nothing."""
    try:
        from superset.extensions import cache_manager

        cache = cache_manager.data_cache
        return None if type(getattr(cache, "cache", None)).__name__ == "NullCache" else cache
    except Exception:  # pylint: disable=broad-except
        return None


PAST_SECONDS, PAST_BYTES = 3900, 48_000_000
_PAST: dict[str, tuple[float, int, Any]] = {}


def past(key: Any) -> Any:
    """What was read of a past period in the last hour (by this process or another one), None when it was not."""
    name = "supagent-past-" + hashlib.sha256(repr((READER, key)).encode()).hexdigest()
    with _READ_LOCK:
        hit = _PAST.get(name)
    if hit is not None and time.time() - hit[0] < PAST_SECONDS:
        return hit[2]
    cache = _shared_cache()
    try:
        return cache.get(name) if cache is not None else None
    except Exception as ex:  # pylint: disable=broad-except   (the cache is down: read again)
        log.info("supagent: a past period was not found in the cache: %s", _short(ex))
        return None


def keep_past(key: Any, value: Any) -> None:
    """Plain values only (they go to Superset's data cache); the oldest leave first when they are too many here."""
    name, size = "supagent-past-" + hashlib.sha256(repr((READER, key)).encode()).hexdigest(), len(repr(value))
    with _READ_LOCK:
        _PAST[name] = (time.time(), size, value)
        room = PAST_BYTES - sum(n for _t, n, _v in _PAST.values())
        for k in sorted(_PAST, key=lambda k: _PAST[k][0]) if room < 0 else ():
            room += _PAST.pop(k)[1]
            if room > PAST_BYTES // 4:
                break
    cache = _shared_cache()
    if cache is not None:
        try:
            cache.set(name, value, timeout=PAST_SECONDS)
        except Exception as ex:  # pylint: disable=broad-except
            log.info("supagent: a past period was not put in the cache: %s", _short(ex))


def _who(database: Any) -> str:
    """Whose answer it is: the user's when the database is asked in their name, else everyone's (what they may read is in the SQL)."""
    from flask import g

    return str(getattr(getattr(g, "user", None), "username", "")) if getattr(database, "impersonate_user", False) else ""


def _name(key: tuple) -> str:
    return "supagent-reading-" + hashlib.sha256(repr(key).encode()).hexdigest()


def _kept(key: tuple, within: float = KEEP_SECONDS) -> Reading | None:
    """A reading of the last ten minutes (or `within` seconds): a follow-up on the same dashboard answers at once."""
    with _READ_LOCK:
        hit = _READ.get(key)
    if hit is not None and time.time() - hit[0] < min(within, KEEP_SECONDS):
        return copy.deepcopy(hit[1])
    cache = _shared_cache()
    if cache is None:
        return None
    try:
        got = cache.get(_name(key))
        at, kept = json.loads(got) if got else (0, None)
        return from_dict(kept) if kept and time.time() - at < within else None
    except Exception as ex:  # pylint: disable=broad-except   (the cache is down: read again)
        log.info("supagent: a reading was not found in the cache: %s", _short(ex))
        return None


def _keep(key: tuple, r: Reading) -> None:
    if r.partial or r.status in ("error", "late", "skipped"):
        return
    with _READ_LOCK:
        if len(_READ) >= KEEP_MAX:
            for k in sorted(_READ, key=lambda k: _READ[k][0])[:KEEP_MAX // 4]:
                del _READ[k]
        _READ[key] = (time.time(), copy.deepcopy(r))
    cache = _shared_cache()
    if cache is not None:
        try:
            cache.set(_name(key), json.dumps([time.time(), asdict(r)], default=dt.datetime.isoformat), timeout=KEEP_SECONDS)
        except Exception as ex:  # pylint: disable=broad-except
            log.info("supagent: a reading was not put in the cache: %s", _short(ex))


def from_dict(d: dict[str, Any]) -> Reading:
    """What was kept as JSON. (0.22.0) The period of a panel whose data have a day and no hour holds dates: such a reading was never kept for the other processes."""
    def period(x: Any) -> Any:
        return Window(**{**x, **{k: dt.datetime.fromisoformat(x[k]) for k in ("start", "end")}}) if isinstance(x, dict) else x
    return Reading(**{**d, "lines": [Line(**x) for x in d.get("lines") or []], "whole": period(d.get("whole")), "window": period(d.get("window"))})


class _Plain:
    """A card's values without its session (threads read them)."""

    def __init__(self, c: Any) -> None:
        for k in ("id", "system", "board", "panel", "board_title", "folder", "title", "type", "about", "uses", "spec", "link",
                  "place"):
            setattr(self, k, getattr(c, k))


BUSY = re.compile(r"\b(?:429|503)\b|too.?many.?(?:outstanding.?)?requests", re.I)


def _short(ex: BaseException) -> str:
    """An error as a person reads it: the usual ones in plain words, the others cut."""
    text = " ".join(str(ex).split())
    for rx, said in ((BUSY, "its server is too busy (too many requests)"),
                     (re.compile(r"timed? ?out|deadline exceeded", re.I), "its server did not answer in time"),
                     (re.compile(r"connection refused|connection attempts failed|cannot connect|unreachable|name or service|failed to establish", re.I),
                      "its server cannot be reached"),
                     (re.compile(r"\b401\b|\b403\b|unauthori[sz]ed|forbidden", re.I), "its server refuses the access")):
        if rx.search(text):
            return said
    m = re.search(r"Table with name \"?([\w.:-]+)\"? does not exist|no such (?:table|index)[: \[]*([\w.*:-]+)|relation \"([\w.]+)\" does not exist|index_not_found\w*[^\[]*\[([^\]]+)\]", text, re.I)
    if m:
        return f"its data {next(x for x in m.groups() if x).removeprefix('default.')} is not in the database (any more)"
    if m := re.search(r"column \"?([\w.:-]+)\"? does not exist in (?:metric|index|table)", text, re.I):      # (0.15.0) a metric keeps the labels of its series: none now, no label
        return f"its data have no {m.group(1)} now"
    m = re.search(r"(?:message|reason)['\"]?\s*[:=]\s*['\"]([^'\"]{10,200})", text)
    return (m.group(1) if m else text)[:240] or type(ex).__name__
