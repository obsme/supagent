"""The light mode (0.13.0): the chat checks metrics and analyses dashboards, and nothing else.

The full agent lets the LLM plan and call tools until it is done: right for an investigation, slow for "how is
production this morning?" (a median of 72 seconds, minutes when the checks send an answer back). Here the code does
the work and the LLM only explains it:

    question -> find (finder: an index in memory, milliseconds for 100,000 metrics and fields)
             -> read (reading: the panels' values and their usual ones, in parallel, under a time limit)
             -> say  (agent: ONE LLM call with 2,000 to 3,000 tokens of data, a second one when it asks for more)

* cards     the dashboards and panels of Superset, Grafana and OpenSearch Dashboards (Kibana), kept in a table with
            what each panel reads: the relationships between a metric and the dashboards that show it
* finder    which dashboard, panel, metric, field or value a question is about
* window    the period a question names, and the usual periods it is compared with
* reading   the values of a panel, a metric or a field over that period, against the usual ones
* osdquery  an OpenSearch Dashboards visualization as an OpenSearch query
* agent     the chat's agent (same interface as supagent.agent.Agent: runner.run_answer does not know the difference)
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


def enabled() -> bool:
    return bool(setting("light.enabled", True))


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
    """The systems the light mode reads: switched on, with an address, open to this user (grafana.roles, osd.roles)."""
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
