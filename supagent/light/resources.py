"""(0.16.1) The figures everybody asks of a server: CPU, memory, disk, network, load. One name of a metric does not answer them:
"memory usage" is what is available over what there is, a CPU's use is the time it was not idle. The formulas are those of the
public exporters (node, windows, telegraf, cAdvisor, the JVM); which one is asked is what the metrics learned say: the first way
whose metrics exist, with a label that holds the thing asked. No dashboard is read for them, and no LLM is called.

In a formula: {+...} is where the conditions go, $per the split, $each the split with the parts of one server (its disks)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from superset import db

from supagent.knowledge.describe import stem
from supagent.knowledge.resolve import norm


@dataclass(frozen=True)
class Way:
    expr: str
    unit: str = "percentunit"
    each: str = ""                                            # the label of its parts: a server has several disks

    @property
    def metrics(self) -> list[str]:
        return list(dict.fromkeys(re.findall(r"([a-z]\w+)\{\+", self.expr)))


@dataclass(frozen=True)
class Resource:
    title: str
    fr: str
    words: frozenset[str]
    ways: tuple[Way, ...]
    free: tuple[str, str] = ("", "")                          # what is left of it, when that is asked
    parts: tuple[str, ...] = ()                               # asked as several figures (in, out)


def _stems(text: str) -> frozenset[str]:
    return frozenset(stem(norm(w)) for w in text.split())


_NO_DISK = 'fstype!~"tmpfs|devtmpfs|overlay|squashfs|ramfs|iso9660|nsfs|autofs"'
RESOURCES: dict[str, Resource] = {
    "cpu": Resource("CPU usage", "Utilisation du CPU", _stems("cpu cpus processor processors processeur processeurs"), (
        Way('1 - avg$per (rate(node_cpu_seconds_total{+mode="idle"}[__STEP__]))'),
        Way('1 - avg$per (rate(windows_cpu_time_total{+mode="idle"}[__STEP__]))'),
        Way('1 - avg$per (cpu_usage_idle{+cpu="cpu-total"}) / 100'),
        Way('sum$per (rate(container_cpu_usage_seconds_total{+container!=""}[__STEP__]))', "cores"),
        Way("avg$per (system_cpu_usage{+})"), Way("avg$per (process_cpu_usage{+})")), ("Idle CPU", "CPU libre")),
    "memory": Resource("Memory usage", "Utilisation de la mémoire", _stems("memory ram memoire mem"), (
        Way("1 - sum$per (node_memory_MemAvailable_bytes{+}) / sum$per (node_memory_MemTotal_bytes{+})"),
        Way("1 - sum$per (windows_memory_physical_free_bytes{+}) / sum$per (windows_memory_physical_total_bytes{+})"),
        Way("1 - sum$per (windows_os_physical_memory_free_bytes{+}) / sum$per (windows_cs_physical_memory_bytes{+})"),
        Way("avg$per (mem_used_percent{+}) / 100"),
        Way('sum$per (container_memory_working_set_bytes{+container!=""})', "bytes"),
        Way("sum$per (jvm_memory_used_bytes{+}) / sum$per (jvm_memory_max_bytes{+})")), ("Memory available", "Mémoire disponible")),
    "swap": Resource("Swap usage", "Utilisation du swap", _stems("swap"), (
        Way("1 - sum$per (node_memory_SwapFree_bytes{+}) / sum$per (node_memory_SwapTotal_bytes{+})"),
        Way("avg$per (swap_used_percent{+}) / 100")), ("Swap free", "Swap libre")),
    "disk": Resource("Disk usage", "Utilisation des disques", _stems("disk disks disque disques filesystem filesystems storage stockage space espace partition partitions"), (
        Way(f"max$per (1 - sum$each (node_filesystem_avail_bytes{{+{_NO_DISK}}}) / sum$each (node_filesystem_size_bytes{{+{_NO_DISK}}}))", each="mountpoint"),
        Way("max$per (1 - sum$each (windows_logical_disk_free_bytes{+}) / sum$each (windows_logical_disk_size_bytes{+}))", each="volume"),
        Way("max$per (disk_used_percent{+}) / 100", each="path")), ("Free disk space", "Espace disque libre")),
    "network in": Resource("Network received", "Réseau reçu", frozenset(), (
        Way('sum$per (rate(node_network_receive_bytes_total{+device!="lo"}[__STEP__]))', "binBps"),
        Way("sum$per (rate(windows_net_bytes_received_total{+}[__STEP__]))", "binBps"),
        Way("sum$per (rate(container_network_receive_bytes_total{+}[__STEP__]))", "binBps"))),
    "network out": Resource("Network sent", "Réseau envoyé", frozenset(), (
        Way('sum$per (rate(node_network_transmit_bytes_total{+device!="lo"}[__STEP__]))', "binBps"),
        Way("sum$per (rate(windows_net_bytes_sent_total{+}[__STEP__]))", "binBps"),
        Way("sum$per (rate(container_network_transmit_bytes_total{+}[__STEP__]))", "binBps"))),
    "network": Resource("Network", "Réseau", _stems("network reseau bandwidth traffic trafic"), (), parts=("network in", "network out")),
    "load": Resource("Load (5 minutes)", "Charge (5 minutes)", _stems("load charge"), (
        Way("avg$per (node_load5{+})", ""), Way("avg$per (system_load5{+})", ""), Way("avg$per (system_load_average_1m{+})", ""))),
}
WORDS = frozenset(w for r in RESOURCES.values() for w in r.words)
# they say how much or of what, and change nothing to the figure
_AROUND = _stems("usage used use using utilisation utilization utilise consumption consommation consomme consumed busy busyness percent percentage pourcentage taux rate occupation "
                 "occupied server servers serveur serveurs host hosts hote hotes machine machines node nodes vm system systeme physical physique level niveau peak pic high average "
                 "left remaining restant restante free available availability disponible libre libres avail idle full plein size")
_FREE = _stems("left remaining restant restante free available disponible libre libres avail idle")
_ALONE = frozenset({"load", "network"})                       # said of many things (the load of a grid): asked of a server only


def about(words: Iterable[str], thing: bool, rest: Iterable[str] = ()) -> tuple[list[str], bool] | None:
    """(the figures of a server that these words ask, "free" was asked) when they ask nothing else: "cpu usage", "free disk space".
    `thing`: a thing is named, or each server is asked. `rest`: what the question splits by, no word of what is asked."""
    mine = [w for w in words if w not in set(rest)]
    got = [k for k, r in RESOURCES.items() if r.words & set(mine)]
    if not got or any(w not in WORDS and w not in _AROUND for w in mine) or (not thing and set(got) <= _ALONE):
        return None
    return [p for k in got for p in RESOURCES[k].parts or (k,)][:3], bool(_FREE & set(mine))


def find(keys: Iterable[str], where: dict[str, str], sources: set[int], first: Iterable[int] = ()) -> list[tuple[int, str, int]]:
    """[(the supagent_object id of its main metric, the figure, its way)]: the first way of each whose metrics are learned in one source
    and whose labels can hold the things asked. `first`: the sources that hold the thing, before the others."""
    from supagent.light.same import Asked
    from supagent.models import KObject

    keys = [k for k in keys if k in RESOURCES]
    names = {m for k in keys for w in RESOURCES[k].ways for m in w.metrics}
    ids: dict[tuple[int, str], int] = {}
    for ident, source, name in db.session.query(KObject.id, KObject.source_id, KObject.name).filter(
            KObject.kind == "metric", KObject.gone_at.is_(None), KObject.name.in_(sorted(names)), KObject.source_id.in_(sorted(sources) or [0])).order_by(KObject.id):
        ids.setdefault((source, name), ident)
    asked = Asked(where) if where else None
    if asked is not None:
        asked.learn({n for _s, n in ids})
    turn = {s: n for n, s in enumerate(first)}
    mine = sorted({s for s, _n in ids}, key=lambda s: (turn.get(s, 99), s))
    out = []
    for k in keys:
        for n, way in enumerate(RESOURCES[k].ways):
            source = next((s for s in mine if all((s, m) in ids for m in way.metrics)), None)
            if source is None or (asked is not None and not all(asked.label(asked.labels.get(way.metrics[0]) or (), x)[0] for x in where)):
                continue
            out.append((ids[(source, way.metrics[0])], k, n))
            break
    return out


def measure(ident: int, key: str, way: int, by: list[str], free: bool, french: bool) -> tuple[int, list[str], dict[str, Any]]:
    """What measures.read_metric reads, kept with the answer: the next question asks it again for another server or another day."""
    r = RESOURCES[key]
    free = free and bool(r.free[0]) and r.ways[way].unit == "percentunit"
    return ident, by, {"agg": "resource", "resource": key, "way": way, "free": free, "only": [], "part": [], **({"lowest": True} if free else {}),
                       "title": (r.free if free else (r.title, r.fr))[int(french)]}


def written(how: dict[str, Any], conditions: list[str], split: list[str], alone: bool) -> tuple[str, str, list[str]]:
    """(the PromQL, its unit, what it is split by): for one server its disks one by one, for several the fullest one of each."""
    way = RESOURCES[how["resource"]].ways[int(how["way"])]
    split = list(split) or ([way.each] if way.each and alone else [])

    def by(some: list[str]) -> str:
        return f" by ({', '.join(some)})" if some else ""

    def braces(m: re.Match[str]) -> str:
        some = ", ".join([*conditions, *([m.group(1)] if m.group(1) else [])])
        return "{" + some + "}" if some else ""
    expr = re.sub(r"\{\+([^{}]*)\}", braces, way.expr)
    expr = expr.replace("$per", by(split)).replace("$each", by(list(dict.fromkeys([*split, way.each]))) if way.each else by(split))
    return (f"1 - ({expr})" if how.get("free") else expr), way.unit, split
