"""The chat's agent: it reads metrics, indices and dashboards, and says what they show.

The code does the work and the LLM only chooses and explains: a question costs one or two calls to it, not a plan and a dozen tools
(a median of 72 seconds before 0.13.0, minutes when a check sent an answer back).

    question -> find (finder: an index in memory, milliseconds for 100,000 metrics and fields)
             -> choose (asking: the LLM fills in a form: the source, the calculation, the conditions; known questions skip it)
             -> read (measures, ops: the program writes the query; reading: the panels of a dashboard, in parallel, under a time limit)
             -> say  (say: the figures with what is usual; the LLM adds a sentence when there is something to explain)

* cards     the dashboards and panels of Superset, Grafana and OpenSearch Dashboards (Kibana), kept in a table with
            what each panel reads: the relationships between a metric and the dashboards that show it
* finder    which dashboard, panel, metric, field or value a question is about
* window    the period a question names, and the usual periods it is compared with
* reading   the values of a panel, a metric or a field over that period, against the usual ones
* kpis      the figures a team wrote, computed by the program
* entities  the map: the things the data names, and what links them
* api, mcp  the same tools for other programs
* reports   the daily report

Everything runs as the user who asks: what Superset does not let them read is not found, not read, not said."""

from __future__ import annotations

import atexit
import logging
import threading
import time
from typing import Any

log = logging.getLogger(__name__)
SYSTEMS = ("superset", "grafana", "osd")
NAMES = {"superset": "Superset", "grafana": "Grafana", "osd": "Kibana"}


def setting(key: str, default: Any = None) -> Any:
    from supagent import settings

    try:
        value = settings.get(key)
    except Exception:  # pylint: disable=broad-except   (no application, no table yet)
        return default
    return default if value is None else value


def switched_on(system: str) -> bool:
    """The Settings page's switch of a system."""
    return bool(setting({"osd": "light.kibana"}.get(system, f"light.{system}"), True))


def configured(system: str) -> bool:
    """Whether the system has an address (Superset always has)."""
    if system == "superset":
        return True
    try:
        if system == "grafana":
            from supagent import grafana

            return grafana.configured()
        from supagent import osd

        return osd.configured()
    except Exception:  # pylint: disable=broad-except
        return False


def systems(user: Any = None) -> list[str]:
    """The systems that are read: switched on, with an address, open to this user (grafana.roles, osd.roles)."""
    out = []
    for s in SYSTEMS:
        if not switched_on(s) or not configured(s):
            continue
        if user is not None and s != "superset":
            from supagent import grafana, osd

            if not (grafana if s == "grafana" else osd).allowed(user):
                continue
        out.append(s)
    return out


@atexit.register
def _settle(seconds: float = 3.0) -> None:
    """The process ends: its short background reads finish first (a daemon thread that writes its log while Python shuts
    down aborts the process); one that hangs is left after `seconds`."""
    until = time.time() + seconds
    for t in threading.enumerate():
        if t.name.startswith("supagent-") and t is not threading.current_thread():
            t.join(max(0.0, until - time.time()))
