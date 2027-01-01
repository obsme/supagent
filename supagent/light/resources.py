"""(0.16.1) The figures everybody asks of a server: CPU, memory, disk, network, load. One name of a metric does not answer them:
"memory usage" is what is available over what there is, a CPU's use is the time it was not idle. The formulas are those of the
public exporters (node, windows, telegraf, cAdvisor, the JVM); which one is asked is what the metrics learned say: the first way
whose metrics exist, with a label that holds the thing asked. No dashboard is read for them, and no LLM is called.

In a formula: {+...} is where the conditions go, $per the split, $each the split with the parts of one server (its disks)."""

from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from typing import Any, Iterable

from superset import db

from supagent.knowledge.words import STOP, norm, stem


@dataclass(frozen=True)
class Way:
    expr: str
    unit: str = "percentunit"
    each: str = ""                                            # the label of its parts: a server has several disks
    total: bool = False                                       # (0.19.0) a number of things that happened in the period, not a level
    any: bool = False                                         # one of its metrics is enough (each kind of database has its own)
    title: str = ""                                           # (0.21.0) what it is called when it is not quite the figure of the others: the load over one minute
    fr: str = ""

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
    needs: frozenset[str] = frozenset()                       # (0.19.0) one of these words too: "connections" alone may be of anything
    along: frozenset[str] = frozenset()                       # the words that go with it and change nothing
    over: tuple[str, ...] = ()                                # the figures it takes the place of: "heap memory" is not the server's
    limit: tuple[str, float, str] | None = None               # "which servers are down": only those, whatever the question says of a number
    lowest: bool = False                                      # the smallest is the one to look at (the days left of a certificate)
    whole: bool = False                                       # of a service that runs on many servers: one figure when nobody is named
    apart: bool = False                                       # its parts are what is asked ("tablespace usage"): each of them when nobody is named
    thing: str = ""                                           # what its `instance` is, when it is no server: the address that a probe checks
    wrong: tuple[str, str] = ("", "")                         # "what went wrong?" reads it: what is counted then, in English and in French


def _stems(text: str) -> frozenset[str]:
    return frozenset(stem(norm(w)) for w in text.split())


_NO_DISK = 'fstype!~"tmpfs|devtmpfs|overlay|squashfs|ramfs|iso9660|nsfs|autofs"'
# the servers that Prometheus reads: the addresses that a probe looks at are none of them, even when the probe itself is stopped
_TARGETS = '<<up{+instance!~".*://.*"} unless on (instance, job) last_over_time(probe_success[6h])>>'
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
        Way("avg$per (node_load5{+})", ""), Way("avg$per (system_load5{+})", ""), Way("avg$per (system_load_average_1m{+})", "", title="Load (1 minute)", fr="Charge (1 minute)"),
        Way("avg$per (node_load1{+})", "", title="Load (1 minute)", fr="Charge (1 minute)"), Way("avg$per (node_load15{+})", "", title="Load (15 minutes)", fr="Charge (15 minutes)"))),
    # (0.19.0) what the public exporters give and nobody drew: each one is there when its metrics are
    "cores": Resource("CPU cores", "C\u0153urs de processeur", _stems("core cores coeur coeurs"), (
        Way('count$per (node_cpu_seconds_total{+mode="idle"})', ""), Way('count$per (windows_cpu_time_total{+mode="idle"})', ""), Way("sum$per (machine_cpu_cores{+})", "")), over=("cpu",), along=_stems("number nombre")),
    "iowait": Resource("CPU waiting for the disks", "CPU en attente des disques", _stems("iowait"), (Way('avg$per (rate(node_cpu_seconds_total{+mode="iowait"}[__STEP__]))'),), over=("cpu",), along=_stems("wait")),
    "disk activity": Resource("Time the disks are busy", "Temps d\u2019activit\u00e9 des disques", _stems("io iops activity activite"), (
        Way("max$per (rate(node_disk_io_time_seconds_total{+}[__STEP__]))"), Way("1 - min$per (rate(windows_logical_disk_idle_seconds_total{+}[__STEP__]))")), over=("disk",), needs=_stems("disk disks disque disques")),
    "inodes": Resource("Inodes used", "Inodes utilis\u00e9s", _stems("inode inodes"), (
        Way(f"max$per (1 - sum$each (node_filesystem_files_free{{+{_NO_DISK}}}) / sum$each (node_filesystem_files{{+{_NO_DISK}}}))", each="mountpoint"),), over=("disk",)),
    "open files": Resource("Open files, of the maximum", "Fichiers ouverts, du maximum", _stems("descriptor descriptors descripteur descripteurs"), (
        Way("sum$per (node_filefd_allocated{+}) / sum$per (node_filefd_maximum{+})"), Way("max$per (process_open_fds{+} / process_max_fds{+})")), along=_stems("open file files fichier fichiers ouvert ouverts")),
    "memory kills": Resource("Processes killed for lack of memory", "Processus tu\u00e9s par manque de m\u00e9moire", _stems("oom kill kills killed killer"), (
        Way("sum$per (increase(node_vmstat_oom_kill{+}[__WINDOW__]))", "", total=True), Way("sum$per (increase(container_oom_events_total{+}[__WINDOW__]))", "", total=True)),
        over=("memory",), needs=_stems("oom memory memoire"), along=_stems("out process processes processus"),
        wrong=("processes killed for lack of memory", "processus tu\u00e9s par manque de m\u00e9moire")),
    # a server is down when none of its exporters answers: one of them that is stopped is another figure
    "down": Resource("Servers that answer", "Serveurs qui r\u00e9pondent", _stems("down unreachable offline dead panne pannes hs injoignable injoignables"), (Way(f"max$per ({_TARGETS})"),), limit=("<", 1.0, "@down"), lowest=True, along=_stems("instance instances answer answering responding repondent up"),
                     wrong=("servers that did not answer", "serveurs qui n\u2019ont pas r\u00e9pondu")),
    "exporters": Resource("Exporters that do not answer", "Exporters qui ne r\u00e9pondent pas", _stems("exporter exporters scrape scrapes target targets"), (Way("sum$per (1 - <<up{+}>>)", "", each="job"),), over=("down",), apart=True,
                          along=_stems("down unreachable offline injoignable injoignables answer answering responding repondent failed failing broken missing up"), limit=(">", 0.0, "@silent"),
                          wrong=("exporters that did not answer", "exporters qui n\u2019ont pas r\u00e9pondu")),
    "units": Resource("Failed services of the servers (systemd)", "Services en \u00e9chec sur les serveurs (systemd)", _stems("systemd unit units"), (Way('sum$per (node_systemd_unit_state{+state="failed"})', "", each="name"),),
                      along=_stems("failed fail failing down stopped service services echec"), limit=(">", 0.0, "@failing"), apart=True, needs=_stems("systemd failed fail failing down stopped service services echec"),
                      wrong=("systemd services in failure", "services systemd en \u00e9chec")),
    "reboots": Resource("Restarts of the servers", "Red\u00e9marrages des serveurs", _stems("reboot reboots rebooted restart restarts restarted redemarre redemarres redemarrage redemarrages redemarrer"), (
        Way("sum$per (changes(node_boot_time_seconds{+}[__WINDOW__]))", "", total=True), Way("sum$per (changes(windows_system_boot_time_timestamp_seconds{+}[__WINDOW__]))", "", total=True),
        Way("sum$per (resets(windows_system_system_up_time{+}[__WINDOW__]))", "", total=True)), limit=(">", 0.0, "@restarted")),
    "uptime": Resource("Time since the last start", "Temps depuis le dernier d\u00e9marrage", _stems("uptime"), (
        Way("max$per (time() - node_boot_time_seconds{+})", "s"), Way("max$per (time() - windows_system_boot_time_timestamp_seconds{+})", "s"), Way("max$per (process_uptime_seconds{+})", "s"),
        Way("max$per (time() - process_start_time_seconds{+})", "s")), lowest=True),
    "network errors": Resource("Network errors", "Erreurs r\u00e9seau", _stems("error errors erreur erreurs packet packets paquets"), (
        Way("sum$per (increase(node_network_receive_errs_total{+}[__WINDOW__])) + sum$per (increase(node_network_transmit_errs_total{+}[__WINDOW__]))", "", total=True),),
        over=("network",), needs=_stems("network reseau interface interfaces"), along=_stems("interface interfaces card carte")),
    "temperature": Resource("Temperature", "Temp\u00e9rature", _stems("temperature temperatures"), (Way("max$per (node_hwmon_temp_celsius{+})", "celsius"), Way("max$per (ipmi_temperature_celsius{+})", "celsius"))),
    "clock": Resource("Clock offset", "D\u00e9calage de l\u2019horloge", _stems("ntp clock horloge"), (Way("max$per (abs(node_timex_offset_seconds{+}))", "s"),), along=_stems("offset drift decalage")),
    "heap": Resource("JVM heap usage", "Utilisation du tas JVM", _stems("heap jvm"), (
        Way('sum$per (jvm_memory_used_bytes{+area="heap"}) / (sum$per (jvm_memory_max_bytes{+area="heap"}) > 0)'), Way('sum$per (jvm_memory_bytes_used{+area="heap"}) / (sum$per (jvm_memory_bytes_max{+area="heap"}) > 0)')),
        ("Heap available", "Tas disponible"), over=("memory",), along=_stems("java")),
    "gc": Resource("Time spent in garbage collection", "Temps pass\u00e9 en ramasse-miettes", _stems("gc garbage"), (
        Way("sum$per (rate(jvm_gc_pause_seconds_sum{+}[__STEP__]))"), Way("sum$per (rate(jvm_gc_collection_seconds_sum{+}[__STEP__]))")), over=("heap", "memory"), along=_stems("collection collections time pause pauses java jvm")),
    "throttling": Resource("CPU held back by its limit", "CPU frein\u00e9 par sa limite", _stems("throttling throttled throttle"), (
        Way("sum$per (rate(container_cpu_cfs_throttled_periods_total{+}[__STEP__])) / sum$per (rate(container_cpu_cfs_periods_total{+}[__STEP__]))"),), over=("cpu",), along=_stems("container containers pod pods")),
    "pod restarts": Resource("Restarts of the containers", "Red\u00e9marrages des conteneurs", _stems("pod pods container containers conteneur conteneurs crashloop"), (
        Way("sum$per (increase(kube_pod_container_status_restarts_total{+}[__WINDOW__]))", "", each="pod", total=True),), over=("reboots",), needs=_stems("restart restarts restarted restarting redemarre redemarrage redemarrent crashloop"),
        along=_stems("restarting redemarrent"), limit=(">", 0.0, "@restarted")),
    "replicas": Resource("Replicas missing", "R\u00e9plicas manquants", _stems("replica replicas"), (Way("sum$per (kube_deployment_status_replicas_unavailable{+})", "", each="deployment"),), along=_stems("missing unavailable manquant deployment deployments")),
    "deadlocks": Resource("Deadlocks", "Interblocages", _stems("deadlock deadlocks interblocage interblocages"), (
        Way("sum$per (increase(pg_stat_database_deadlocks{+}[__WINDOW__]))", "", total=True), Way("sum$per (increase(mysql_global_status_innodb_deadlocks{+}[__WINDOW__]))", "", total=True)),
        along=_stems("database databases db base bases postgres postgresql mysql")),
    "kafka lag": Resource("Messages the consumers have not read", "Messages non lus par les consommateurs", _stems("kafka"), (
        Way("sum$per (kafka_consumergroup_lag{+})", "", each="consumergroup"), Way("sum$per (kafka_consumer_fetch_manager_records_lag{+})", "")), needs=_stems("lag late retard consumer consumers consommateur"), along=_stems("topic topics group groups")),
    "rabbitmq": Resource("Messages waiting", "Messages en attente", _stems("rabbitmq rabbit"), (
        Way("sum$per (rabbitmq_queue_messages_ready{+})", "", each="queue"), Way("sum$per (rabbitmq_queue_messages{+})", "", each="queue")), along=_stems("queue queues message messages waiting pending file files attente")),
    "certificates": Resource("Time left of the certificates", "Temps restant des certificats", _stems("certificate certificates certificat certificats cert certs ssl tls"), (
        Way("min$per (probe_ssl_earliest_cert_expiry{+}) - time()", "s"), Way("min$per (x509_cert_not_after{+}) - time()", "s")), lowest=True, along=_stems("expire expires expiring expired expiry expiration soon valid validity days bientot"), thing="address"),
}
# the databases: the same questions for each of them, with the metrics of its exporter. (Its name alone: how it is.)
_DB = _stems("database databases db base bases bdd")
_OF_DB = _DB | _stems("instance instances cluster clusters")
UP = _stems("not pas down up unreachable offline available availability answer answering responding injoignable injoignables disponible disponibilite repond repondent")
_LINKS = _stems("connection connections connexion connexions session sessions")
_LAG = _stems("replication replica lag delay behind retard")
_TABLESPACE = ("max$per (oracledb_tablespace_bytes{+} / (oracledb_tablespace_max_bytes{+} > 0))",)      # (used_percent is of 1 for the temporary ones, of 100 for the others)
ENGINES: dict[str, tuple[str, str, str, tuple[str, ...], tuple[str, ...]]] = {      # its name, its words, "it answers", its connections of their maximum, its replication lag
    "postgresql": ("PostgreSQL", "postgres postgresql pg", "pg_up", ("sum$per (pg_stat_activity_count{+}) / max$per (pg_settings_max_connections{+})",),
                   ("max$per (pg_replication_lag_seconds{+})", "max$per (pg_replication_lag{+})")),
    "oracle": ("Oracle", "oracle", "oracledb_up", ('sum$per (oracledb_resource_current_utilization{+resource_name="sessions"}) / (sum$per (oracledb_resource_limit_value{+resource_name="sessions"}) > 0)',), ()),
    "mongodb": ("MongoDB", "mongodb mongo", "mongodb_up", (
        'sum$per (mongodb_ss_connections{+conn_type="current"}) / sum$per (mongodb_ss_connections{+conn_type=~"current|available"})', 'sum$per (mongodb_connections{+state="current"}) / sum$per (mongodb_connections{+state=~"current|available"})'),
        ("max$per (mongodb_mongod_replset_member_replication_lag{+})",)),
    "mysql": ("MySQL", "mysql mariadb", "mysql_up", ("sum$per (mysql_global_status_threads_connected{+}) / sum$per (mysql_global_variables_max_connections{+})",), ("max$per (mysql_slave_status_seconds_behind_master{+})",)),
    "redis": ("Redis", "redis", "redis_up", ("sum$per (redis_connected_clients{+}) / sum$per (redis_config_maxclients{+})", "sum$per (redis_connected_clients{+}) / sum$per (redis_max_clients{+})"), ()),
}
for _key, (_name, _words, _up, _links, _lags) in ENGINES.items():
    RESOURCES[f"{_key} up"] = Resource(f"{_name} databases that answer", f"Bases {_name} qui r\u00e9pondent", _stems(_words), (Way(f"max$per ({_up}{{+}})"),), needs=UP, along=_OF_DB, over=(_key, "down", "databases down"),
                                       limit=("<", 1.0, "@down"), lowest=True)
    RESOURCES[f"{_key} connections"] = Resource(f"{_name} connections, of the maximum", f"Connexions {_name}, du maximum", _stems(_words), tuple(Way(x) for x in _links), needs=_LINKS, along=_OF_DB | _stems("open active max"),
                                                over=(_key, "database connections"))
    if _lags:
        RESOURCES[f"{_key} lag"] = Resource(f"{_name} replication lag", f"Retard de r\u00e9plication {_name}", _stems(_words), tuple(Way(x, "s") for x in _lags), needs=_LAG, along=_OF_DB, over=(_key, "replication lag"))
RESOURCES |= {
    "databases down": Resource("Databases that answer", "Bases de donn\u00e9es qui r\u00e9pondent", _DB, (Way("max$per (" + " or ".join(f"{e[2]}{{+}}" for e in ENGINES.values()) + ")", any=True),), needs=UP, over=("down",),
                               along=_stems("data donnees"), limit=("<", 1.0, "@down"), lowest=True, wrong=("databases that did not answer", "bases de donn\u00e9es qui n\u2019ont pas r\u00e9pondu")),
    "pool connections": Resource("Connections of the pools, of the maximum", "Connexions des pools, du maximum", _stems("hikari jdbc"), (Way("sum$per (hikaricp_connections_active{+}) / sum$per (hikaricp_connections_max{+})"),), over=("database connections",),
                                 needs=_LINKS, along=_stems("pool pools active")),
    "database connections": Resource("Database connections", "Connexions \u00e0 la base", _LINKS, (), needs=_DB, along=_stems("open pool active max data donnees"), parts=(*(f"{k} connections" for k in ENGINES), "pool connections")),
    "replication lag": Resource("Replication lag", "Retard de r\u00e9plication", _stems("replication"), (), along=_LAG | _OF_DB, parts=tuple(f"{k} lag" for k, e in ENGINES.items() if e[4])),
    "tablespaces": Resource("Tablespace usage", "Utilisation des tablespaces", _stems("tablespace tablespaces"), (Way(_TABLESPACE[0], each="tablespace"),), ("Free tablespace", "Tablespace libre"), over=("disk", "oracle"),
                            along=_OF_DB | _stems("oracle space espace storage stockage size taille"), apart=True),
    "asm": Resource("ASM disk groups usage", "Utilisation des groupes de disques ASM", _stems("asm diskgroup diskgroups"), (Way("max$per (1 - oracledb_asm_diskgroup_free{+} / (oracledb_asm_diskgroup_total{+} > 0))", each="name"),), over=("disk", "oracle"),
                    along=_OF_DB | _stems("oracle disk disks group groups disque disques groupe groupes space espace"), apart=True),
    "database size": Resource("Size of the databases", "Taille des bases", _stems("size sizes taille volume"), (Way("max$per (pg_database_size_bytes{+})", "bytes", each="datname"), Way("sum$per (oracledb_tablespace_bytes{+})", "bytes")),
                              needs=_DB | _stems("postgres postgresql oracle"), along=_OF_DB | _stems("postgres postgresql oracle big biggest large largest"), over=("postgresql", "oracle"), apart=True),
    "long transactions": Resource("Longest transaction open in the database", "Plus longue transaction ouverte dans la base", _stems("transaction transactions"), (Way("max$per (pg_stat_activity_max_tx_duration{+})", "s", each="datname"),),
                                  needs=_DB | _stems("postgres postgresql"), along=_OF_DB | _stems("postgres postgresql long longest open oldest running longue longues ouverte ouvertes"), over=("postgresql",)),
    "redis memory": Resource("Redis memory, of the maximum", "M\u00e9moire de Redis, du maximum", _stems("redis"), (Way("sum$per (redis_memory_used_bytes{+}) / (sum$per (redis_memory_max_bytes{+}) > 0)"), Way("sum$per (redis_memory_used_bytes{+})", "bytes")),
                             needs=_stems("memory memoire ram"), over=("memory", "redis")),
    "probes": Resource("Probes that succeed", "Sondes qui r\u00e9ussissent", _stems("url urls endpoint endpoints website websites site sites probe probes blackbox sonde sondes"), (Way("max$per (probe_success{+})"),),
                       along=UP | _stems("check checks failed failing fail succeed succeeded success health reussissent echec"), over=("down",), limit=("<", 1.0, "@down"), lowest=True, wrong=("probes that failed", "sondes en \u00e9chec"), thing="address"),
    "probe time": Resource("Response time of the probes", "Temps de r\u00e9ponse des sondes", _stems("url urls endpoint endpoints website websites site sites probe probes blackbox sonde sondes"), (Way("max$per (probe_duration_seconds{+})", "s"),),
                           needs=_stems("time slow slower slowest latency duration response temps lent lente lents latence duree reponse"), along=_stems("time response temps reponse check checks"), over=("probes",), thing="address"),
}
# Loki and Mimir (Cortex): the same three questions, asked of the service, not of each of its servers
for _key, (_name, _words, _p, _lost) in {"loki": ("Loki", "loki", "loki", "Log lines"), "mimir": ("Mimir", "mimir cortex", "cortex", "Samples")}.items():
    _all = f'rate({_p}_request_duration_seconds_count{{+route!~"ready|debug_pprof"}}[__STEP__])'
    _bad = f'rate({_p}_request_duration_seconds_count{{+route!~"ready|debug_pprof",status_code=~"5.."}}[__STEP__])'
    RESOURCES |= {
        f"{_key} errors": Resource(f"{_name} requests in error", f"Requ\u00eates {_name} en erreur", _stems(_words), (Way(f"(sum$per ({_bad}) or 0 * sum$per ({_all})) / sum$per ({_all})"),), over=(_key, "network errors"),
                                   needs=_stems("error errors erreur erreurs failed failures failure 5xx"), along=_stems("request requests requete requetes query queries"), whole=True),
        f"{_key} latency": Resource(f"{_name} response time (99th percentile)", f"Temps de r\u00e9ponse {_name} (99e centile)", _stems(_words), (
            Way(f'histogram_quantile(0.99, sum$le (rate({_p}_request_duration_seconds_bucket{{+route!~"(?i).*tail.*|.*Loop|.*Process|metrics|ready|debug_pprof"}}[__STEP__])))', "s"),), over=(_key,),
            needs=_stems("time slow latency duration response temps lent latence duree reponse"), along=_stems("time response temps reponse request requests query queries requete requetes 99th 99e percentile centile p99"), whole=True),
        f"{_key} refused": Resource(f"{_lost} that {_name} refused", f"Donn\u00e9es refus\u00e9es par {_name}", _stems(_words), (Way(f"sum$per (increase({_p}_discarded_samples_total{{+}}[__WINDOW__]))", "", each="reason", total=True),), over=(_key,),
                                    needs=_stems("refused rejected discarded dropped lost refuse refuses rejete rejetes perdu perdus"), along=_stems("sample samples line lines log logs ligne lignes donnees data"), whole=True),
        _key: Resource(_name, _name, _stems(_words), (), parts=(f"{_key} errors", f"{_key} latency", f"{_key} refused"), along=UP, over=("down",))}      # (0.19.1) "is mimir down?" is of the service: "none is down, the 200 servers answered" was another question's answer
RESOURCES |= {k: Resource(e[0], e[0], _stems(e[1]), (), parts=(f"{k} up", *(["tablespaces"] if k == "oracle" else []), f"{k} connections", *([f"{k} lag"] if e[4] else []), *(["redis memory"] if k == "redis" else [])), along=_OF_DB) for k, e in ENGINES.items()}
WORDS = frozenset(w for r in RESOURCES.values() if not r.needs for w in r.words)      # ("size", "session": said of anything, they need the word of a database too)
# they say how much or of what, and change nothing to the figure
_AROUND = _stems("usage used use using utilisation utilization utilise consumption consommation consomme consumed busy busyness busier busiest loaded heaviest highest lowest percent percentage pourcentage taux rate occupation "
                 "occupied server servers serveur serveurs host hosts hote hotes machine machines node nodes vm system systeme physical physique level niveau peak pic high average "
                 "slow slower slowness performance performances health healthy fine ok okay state status etat lent lente lents lenteur sante "
                 "left remaining restant restante free available availability disponible libre libres avail idle full plein size all toutes tous now "
                 "overloaded overload surcharge surcharges surchargee charge charges chargee run running out low short soon almost nearly critical manque manquent manquer court bientot presque critique sature satures saturee saturees saturated")
_BUSY = _stems("busy busyness busier loaded overloaded overload surcharge surcharges surchargee charge charges chargee sature satures saturee saturees saturated")
_FULL = _stems("full plein pleine pleins pleines")
_FREE = _stems("left remaining restant restante free available disponible libre libres avail idle")


def free_words() -> frozenset[str]:
    return _FREE


_ALONE = frozenset({"load", "network"})                       # said of many things (the load of a grid): asked of a server only


_TITLE = re.compile(r"\s*\(.*?\)|,.*")                         # "Load (5 minutes)", "Open files, of the maximum"
_PRODUCTS = {e[0] for e in ENGINES.values()} | {"Loki", "Mimir"}
_AS = {"down": ("servers down", "serveurs injoignables"), "uptime": ("uptime", "uptime")}      # titles whose words are said of many things


@functools.lru_cache(maxsize=1)
def _titles() -> list[tuple[str, frozenset[str]]]:
    from supagent.light import finder

    return [(k, frozenset(finder.words_of(_TITLE.sub("", t)))) for k, r in RESOURCES.items() if k not in _AS for t in (r.title, r.fr)]


def said(key: str, french: bool) -> str:
    """This figure as a question says it: "CPU usage", "load"."""
    r = RESOURCES[key]
    name = _AS[key][int(french)] if key in _AS else _TITLE.sub("", r.fr if french else r.title)
    return name if name[1:2].isupper() or name.split()[0] in _PRODUCTS else name[:1].lower() + name[1:]


def about(words: Iterable[str], thing: bool, rest: Iterable[str] = ()) -> tuple[list[str], bool] | None:
    """(the figures of a server that these words ask, "free" was asked) when they ask nothing else: "cpu usage", "free disk space".
    `thing`: a thing is named, or each server is asked. `rest`: what the question splits by, no word of what is asked, unless it is the subject itself:
    "which databases are down", "which tablespaces are full"."""
    rest = set(rest)
    if rest and rest & _subjects() and (got := _asked({*words, *rest}, thing)) is not None:
        return got
    return _asked({w for w in words if w not in rest}, thing, bool((rest | set(words)) & _SERVERS))


@functools.lru_cache(maxsize=1)
def _subjects() -> frozenset[str]:
    return frozenset().union(*(r.words | r.needs for r in RESOURCES.values())) - _AROUND


def split_of(key: str, by: list[str]) -> list[str]:
    """What this figure is split by, of what the question says: "which databases" is what it is about, or what the figures it is one of are about, no label of it."""
    from supagent.light import finder

    own = frozenset().union(*(r.words | r.needs for k, r in RESOURCES.items() if k == key or key in r.parts)) - _AROUND
    return [b for b in by if finder.stem(b.lower()) not in own]


_SERVERS = _stems("server servers serveur serveurs host hosts hote hotes machine machines vm")


_ALIVE = _stems("up online alive reachable debout joignable joignables")


THE_SERVERS = _SERVERS
ANSWERS = _ALIVE | _SERVERS                                  # words that ask of a server only whether it answers


def of_a_server(words: Iterable[str]) -> bool:
    """"full", "too busy", and no figure is named: the disks and the CPU are meant of a server only."""
    mine = set(words)
    return bool(mine & (_FULL | _BUSY)) and not mine & _SERVERS and not any(r.words & mine for r in RESOURCES.values())


def _asked(mine: set[str], thing: bool, servers: bool = False) -> tuple[list[str], bool] | None:
    """`servers`: the question says "server", whatever it splits by (0.21.0: "are the servers of SHOP up?", "which server is the busiest?"; the busiest queue is another question)."""
    servers = servers or bool(mine & _SERVERS)
    thing = thing or bool(mine & _SERVERS)                      # ("the load of the servers")
    titled = [k for k, t in _titles() if t <= mine | _AROUND and t & mine - _AROUND and not mine - t - _AROUND]      # (0.19.0) the title of a figure, as an answer writes it
    if len(set(titled)) == 1 and len(mine - _AROUND) > 1:
        return list(RESOURCES[titled[0]].parts or titled[:1]), bool(_FREE & mine)
    got = [k for k, r in RESOURCES.items() if r.words & mine and (not r.needs or r.needs & mine)]
    got = [k for k in got if not any(k in RESOURCES[x].over for x in got)]
    if not got and servers and mine & _ALIVE and mine - _SERVERS <= _ALIVE | _AROUND:      # (0.19.1) "are all the servers up?": the same question as "is one down?"
        return ["down"], False
    if not got and thing and (mine & _BUSY or servers and stem("busiest") in mine) and mine <= _AROUND:      # (0.19.1) "is srv-b too busy?", "are the servers overloaded?": their CPU and their memory
        return ["cpu", "memory"], False
    if not got and thing and mine & _FULL and mine <= _AROUND:      # ("is srv-b full?": its disks and its memory)
        return ["disk", "memory"], False
    if got == ["disk"] and thing and mine & _BUSY and mine & _stems("space espace"):      # ("out of space or too busy?": a space is not busy)
        got = ["disk", "cpu"]
    fit = frozenset(_AROUND).union(*(RESOURCES[k].words | RESOURCES[k].needs | RESOURCES[k].along for k in got)) if got else _AROUND
    if not got or mine - fit or (not thing and set(got) <= _ALONE):
        return None
    return list(dict.fromkeys(p for k in got[:6] for p in RESOURCES[k].parts or (k,))), bool(_FREE & mine)


def of_named(words: Iterable[str], where: dict[str, str]) -> tuple[list[str], bool]:
    """(0.19.0) The figures that these words may ask of the thing that is named, when they say no kind of thing: "connections of srv-b" are those of the
    database that it runs, "is https://shop.example down" is its probe. `find` keeps the ones whose metrics hold this name."""
    mine, address = set(words) - _AROUND, _an_address(where)
    if not mine:
        return [], False
    return [k for k, r in RESOURCES.items() if r.ways and mine <= r.words | r.needs | r.along and (mine & (r.words | r.needs) or r.thing and address)], bool(_FREE & set(words))


def _an_address(where: dict[str, str]) -> bool:
    return any("://" in v for v in where.values())


def find(keys: Iterable[str], where: dict[str, str], sources: set[int], first: Iterable[int] = (), held: bool = False) -> list[tuple[int, str, int]]:
    """[(the supagent_object id of its main metric, the figure, its way)]: the first way of each whose metrics are learned in one source
    and whose labels can hold the things asked. `first`: the sources that hold the thing, before the others. `held`: only those that do have it."""
    from supagent.light.same import Asked, holding
    from supagent.models import KObject

    keys = [k for k in keys if k in RESOURCES and (not _an_address(where) or RESOURCES[k].thing)]      # (an address is no server: its probe says how it is)
    names = {m for k in keys for w in RESOURCES[k].ways for m in w.metrics}
    ids: dict[tuple[int, str], int] = {}
    for ident, source, name in db.session.query(KObject.id, KObject.source_id, KObject.name).filter(
            KObject.kind == "metric", KObject.gone_at.is_(None), KObject.name.in_(sorted(names)), KObject.source_id.in_(sorted(sources) or [0])).order_by(KObject.id):
        ids.setdefault((source, name), ident)
    asked = Asked(where) if where else None
    if asked is not None:
        asked.learn({n for _s, n in ids})
    from supagent.light import finder

    turn, have = set(first), holding(names, where) if where else {}
    turn |= {p[1] for v in where.values() for w in finder.index().writings(v) for p in finder.index().values.get(w, ()) if p[0] == "label"}      # (0.21.0) known to have it, before one that may (its list was cut)
    mine = sorted({s for s, _n in ids}, key=lambda s: (s not in turn, s))      # (0.21.0) (of two databases that hold it, always the same one)
    out, theirs = [], []
    for k in keys:
        fit = []                                               # (does this source have this server, the source, the way, its main metric)
        for n, way in enumerate(RESOURCES[k].ways):
            for source in mine:
                if not (any if way.any else all)((source, m) in ids for m in way.metrics) or way.title and any(not w.title and all((source, m) in ids for m in w.metrics) for w in RESOURCES[k].ways):
                    continue                                   # (the load over one minute, where the one over five is not measured)
                main = next(m for m in way.metrics if (source, m) in ids)
                has = asked.labels.get(main) if asked is not None else None      # (none learned yet: they are read when it is asked)
                if not has or all(asked.label(has, x)[0] for x in where):
                    fit.append((any(source in have.get(m, ()) for m in way.metrics), source, n, main))
        best = next((x for x in fit if x[0] and x[1] in turn), None) or next((x for x in fit if x[0]), None) or (None if held or not fit else next((x for x in fit if x[1] in turn), fit[0]))      # (a Windows server is not in the metrics of the Linux ones, nor in the first Prometheus)
        if best is not None:
            ident = ids[(best[1], best[3])]
            out.append((ident, k, best[2]))
            theirs += [ident] if best[0] else []
    if theirs and any({k for _i, k, _n in out} <= set(r.parts) for r in RESOURCES.values() if not r.ways):      # "connections of srv-b": of the database that it runs, no "no data" for the others
        out = [x for x in out if x[0] in theirs]
    return out


DOWNS = ("down", "databases down", "probes", *(f"{k} up" for k in ENGINES))
_OF_MOST = ("disk", "inodes", "tablespaces", "asm", "open files", "pool connections", "redis memory", *(f"{k} connections" for k in ENGINES))      # (a part of what there is at most)
HEALTH = ("down", "probes", *(f"{k} up" for k in ENGINES), "units", "cpu", "memory", "disk", "tablespaces", *(f"{k} connections" for k in ENGINES), "pool connections",
          *(f"{k} lag" for k, e in ENGINES.items() if e[4]), "redis memory", "probe time", "certificates")


def health(where: dict[str, str], sources: set[int], but: Iterable[str] = (), french: bool = False) -> list[tuple[int, list[str], dict[str, Any]]]:
    """(0.19.0) "How is srv-1?": the ready figures whose metrics hold this name, whatever the dashboards show. Whether it answers comes first.
    `but`: the metrics that the panels read already."""
    but = set(but)
    some = [(i, k, n) for i, k, n in find(HEALTH, where, sources, held=True) if k in DOWNS or not but & set(RESOURCES[k].ways[n].metrics)]
    out = [measure(i, k, n, [], False, french) for i, k, n in some]
    for _i, _by, how in out:
        how["health"] = True
    return out


def crossed(key: str, last: float | None) -> tuple[str, str]:
    """("bad" | "warn" | "", why): what everybody would look at, with no history needed: it does not answer, it is nearly full, it expires soon."""
    if last is None:
        return "", ""
    if key in DOWNS:
        return ("bad", DOWN) if last < 1 else ("", "")
    if key == "units":
        return ("warn", "a service in failure") if last > 0 else ("", "")
    if key in _OF_MOST and last >= 0.9:
        return ("bad" if last >= 0.97 else "warn"), "above 90% of its maximum"
    if key == "certificates" and last < 14 * 86400:
        return ("bad" if last < 3 * 86400 else "warn"), "less than 14 days left"
    return "", ""


DOWN = "down now"


def elsewhere(key: str, ident: int, sources: set[int]) -> list[list[int]]:
    """[[the main metric of this figure, its way]] in the other sources that have other servers: two Prometheus, or two tenants of Mimir. A source that has the
    same servers (one sends its metrics to the other) is not read twice."""
    from supagent.light.entities import bare
    from supagent.light.reading import HOSTS
    from supagent.models import KObject

    r = RESOURCES[key]
    if r.whole or len(sources) < 2:
        return []
    ids = {(s, n): i for i, s, n in db.session.query(KObject.id, KObject.source_id, KObject.name).filter(
        KObject.kind == "metric", KObject.gone_at.is_(None), KObject.name.in_(sorted({m for w in r.ways for m in w.metrics})), KObject.source_id.in_(sorted(sources)))}
    if len({s for s, _n in ids}) < 2:
        return []
    own = {n for _s, n in ids}
    names: dict[int, set[str]] = {}
    part, wide = set(), {}                                     # (a metric of many series is read in part: the servers of the other ready figures then)
    for source, parent, stats in db.session.query(KObject.source_id, KObject.parent, KObject.stats).filter(
            KObject.kind == "label", KObject.gone_at.is_(None), KObject.name.in_(HOSTS), KObject.parent.in_(sorted(all_metrics())), KObject.source_id.in_(sorted({s for s, _n in ids}))):
        stats = stats or {}
        some = {bare(v) for v in stats.get("values") or []}
        wide.setdefault(source, set()).update(some)
        if parent in own:
            names.setdefault(source, set()).update(some)
            if stats.get("partial") or int(stats.get("cardinality") or 0) > len(some):
                part.add(source)
    if part:
        names = wide
    mine = next((s for (s, _n), i in ids.items() if i == ident), None)
    taken, out = set(names.get(mine) or ()), []
    for s in sorted({s for s, _n in ids} - {mine}):
        way = next((n for n, w in enumerate(r.ways) if (any if w.any else all)((s, m) in ids for m in w.metrics)), None)
        theirs = names.get(s) or set()
        if way is not None and theirs and 2 * len(theirs - taken) >= len(theirs):
            out.append([ids[(s, next(m for m in r.ways[way].metrics if (s, m) in ids))], way])
            taken |= theirs
    return out[:4]


def readable(sources: set[int]) -> list[str]:
    """The figures that can be read here, as a question says them: "CPU usage", "Oracle connections"."""
    have = {k for _i, k, _w in find(RESOURCES, {}, sources)}
    return list(dict.fromkeys(said(k, False) for k in RESOURCES if k in have))


_WHOSE = re.compile(r"\b([a-z][a-z0-9]+) (?:servers?|hosts?|machines?|nodes?|vms?)\b|\b(?:serveurs?|hotes?|machines?|noeuds?) (?:d[e'] ?)?([a-z][a-z0-9]+)\b")


def whose(plain: str, words: Iterable[str], thing: bool) -> str:
    """The technology that only says which servers are meant: "oracle" in "disk space of the oracle servers", when their disks are asked. "": none does ("are the oracle servers up?")."""
    words = set(words)
    for m in _WHOSE.finditer(plain):
        w = next(iter(_stems(m.group(1) or m.group(2))), "")
        if w in words and any(w in _stems(e[1]) for e in ENGINES.values()) and (rest := _asked(words - {w}, thing)) is not None and not set(rest[0]) & set(DOWNS):
            return w
    return ""


def dropped(asked_: Iterable[str], read: Iterable[str], words: Iterable[str]) -> list[str]:
    """The figures that some words asked and nothing here measures, the others being read: "cpu and gpu usage", without a metric of the GPU."""
    read = set(read)
    kept = frozenset(_AROUND).union(*(RESOURCES[k].words | RESOURCES[k].needs | RESOURCES[k].along for k in read if k in RESOURCES))
    return [k for k in asked_ if k in RESOURCES and k not in read and (RESOURCES[k].words & set(words)) - kept]


def missing(keys: Iterable[str], sources: set[int]) -> list[str]:
    """The metrics that would say these figures, when no source has them; empty: at least one of the figures can be read."""
    keys = [k for k in keys if k in RESOURCES]
    return [] if find(keys, {}, sources) else list(dict.fromkeys(m for k in keys for w in RESOURCES[k].ways for m in w.metrics[:1]))[:3]


def part_of(how: dict[str, Any], labels: Iterable[str], split: list[str]) -> list[str]:
    """The label of its parts, when they are what is asked and nobody is named: each tablespace of each database."""
    r = RESOURCES[how["resource"]]
    each = r.ways[int(how["way"])].each
    return [each] if r.apart and each and each in labels and each not in split else []


def all_metrics() -> frozenset[str]:
    """The metrics that these figures read."""
    return frozenset(m for r in RESOURCES.values() for w in r.ways for m in w.metrics)


def without_titles(q: str) -> str:
    """The question without the names of the figures here that have a "by" or a "par" of their own: it splits nothing."""
    for r in RESOURCES.values():
        for title in (r.title, r.fr):
            if re.search(r"\b(?:by|per|par)\b", title, re.I) and title.lower() in q.lower():
                q = re.sub(re.escape(title), " ", q, flags=re.I)
    return q


def of_metric(name: str) -> Resource | None:
    """The figure that everybody reads from this metric: "Disk usage" for node_filesystem_avail_bytes."""
    return next((r for r in RESOURCES.values() for w in r.ways[:3] if name in w.metrics), None)


def formula_of(name: str) -> tuple[str, int] | None:
    """(0.19.0) (the figure, its way) that must be read in place of this metric, which says nothing by itself: `up` is 1 or 0, node_cpu_seconds_total
    counts the seconds of every mode, the idle one too."""
    return next(((k, n) for k, r in RESOURCES.items() for n, w in enumerate(r.ways) if (k == "cpu" or r.limit and str(r.limit[2])[:1] == "@") and w.metrics and name == w.metrics[0]), None)


def measure(ident: int, key: str, way: int, by: list[str], free: bool, french: bool) -> tuple[int, list[str], dict[str, Any]]:
    """What measures.read_metric reads, kept with the answer: the next question asks it again for another server or another day."""
    r = RESOURCES[key]
    free = free and bool(r.free[0]) and r.ways[way].unit == "percentunit"
    return ident, by, {"agg": "resource", "resource": key, "way": way, "free": free, "only": [], "part": [], **({"lowest": True} if free or r.lowest else {}), **({"limit": list(r.limit)} if r.limit else {}),
                       **({"whole": True} if r.whole else {}), "title": (r.free if free else (r.ways[way].title or r.title, r.ways[way].fr or r.fr))[int(french)]}


_PATH = re.compile(r"(?<![\w.:/<~-])(/[\w.-]+(?:/[\w.-]+)*)/?(?=$|[\s,;?!)])")
_ROOT = re.compile(r"\b(?:disks?|disques?|filesystems?|fs|partitions?|mount(?:point)?s?|volumes?|space|espace|root|racine)\s+(/)(?=$|\s*[?!,;)]|\s+(?:on|of|for|in|at|sur|de|du|pour|usage)\b)|^\W*(?:and|et|now|then|puis)\s+(?:(?:on|for|sur|pour)\s+)?(/)(?=$|\s|[?!])", re.I)
_DRIVE = re.compile(r"(?<![\w/])([A-Za-z]:)(?=$|[\s,;?!)\\])")


def path_said(q: str, key: str, way: int) -> list[Any] | None:
    """(0.21.0) The condition of a disk that is named, "/data", "/" or "D:", on the label that has the disks of this figure."""
    label = RESOURCES[key].ways[way].each
    m = (_PATH.search(q) or _ROOT.search(q)) if label in ("mountpoint", "path") else _DRIVE.search(q) if label == "volume" else None
    return [label, "=", [m.group(m.lastindex).upper() if label == "volume" else m.group(m.lastindex)]] if m is not None else None


_ONLY_A_DISK = re.compile(r"^\W*(?:(?:and|et|now|then|puis|also|aussi|what about|how about|on|for|of|sur|pour|de|du|the|le|la)\s+)*@(?:\s+(?:on|of|for|sur|de|pour)\s+(?:(?:the|le)\s+)?(?:(?:server|host|serveur|machine)\s+)?[\w.:*-]+)?"
                          r"(?:\s+(?:now|right now|today|yesterday|last (?:night|week|month|hour)|this (?:week|month|morning)|maintenant|aujourd.hui|hier|cette semaine|la semaine derni.re))?\s*[?!.]*$", re.I)


def and_its_disk(q: str, last: dict[str, Any]) -> str:
    """"And /data?" after the CPU of srv-3: the disk /data of srv-3, "and disk /data?". "": the figure before is of disks already, or the question has a subject of its own
    ("failed requests on /api/orders?")."""
    before = [m[2] for m in last.get("measures") or [] if isinstance(m[2], dict) and m[2].get("resource")]
    m = _PATH.search(q) or _DRIVE.search(q)
    if not before or m is None or not _ONLY_A_DISK.match(f"{q[:m.start(1)]}@{q[m.end(1):]}") or any(RESOURCES[h["resource"]].ways[int(h["way"])].each in ("mountpoint", "volume") for h in before):
        return ""
    return f"{q[:m.start(1)]}disk {q[m.start(1):]}"


def on_the_disk(q: str, how: dict[str, Any]) -> dict[str, Any]:
    """This figure of a server, of the disk that the question names: "disk / on srv-3", then "and /data?", which takes its place."""
    if not isinstance(how, dict) or not how.get("resource") or (path := path_said(q, how["resource"], int(how["way"]))) is None:
        return how
    return {**how, "only": [*(c for c in how.get("only") or [] if c[0] != path[0]), path]}


def written(how: dict[str, Any], conditions: list[str], split: list[str], alone: bool) -> tuple[str, str, list[str]]:
    """(the PromQL, its unit, what it is split by): for one server its disks one by one, for several the fullest one of each."""
    r = RESOURCES[how["resource"]]
    way = r.ways[int(how["way"])]
    split = list(split) or ([way.each] if way.each and alone else [])
    expr = _filled(way, conditions, split)
    if (other := _windows(r, way)) is not None:
        expr = f"({expr}) or ({_filled(other, conditions, [other.each if x == way.each else x for x in split])})"
    return (f"1 - ({expr})" if how.get("free") else expr), way.unit, split


def _windows(r: Resource, way: Way) -> Way | None:
    """The same figure of the Windows servers, when their exporter is there beside the Linux one: "CPU usage by server" is of all the servers."""
    from supagent.light import finder

    if not way.metrics or not way.metrics[0].startswith("node_"):
        return None
    other = next((w for w in r.ways if w.metrics and w.metrics[0].startswith("windows_") and w.unit == way.unit and w.total == way.total), None)
    return other if other is not None and all(m in finder.index().by_name for m in other.metrics) else None


def _filled(way: Way, conditions: list[str], split: list[str]) -> str:
    def by(some: list[str]) -> str:
        return f" by ({', '.join(some)})" if some else ""

    def braces(m: re.Match[str]) -> str:
        some = ", ".join([*conditions, *([m.group(1)] if m.group(1) else [])])
        return "{" + some + "}" if some else ""
    expr = re.sub(r"\{\+([^{}]*)\}", braces, way.expr)
    # <<...>>: of all the exporters of a server at once: srv-1:9100 and srv-1:9161 are one server
    expr = re.sub("<<(.*?)>>", r'label_replace(\1, "instance", "$1", "instance", "(.+):[0-9]{2,5}")' if "instance" in split else r"\1", expr)
    return expr.replace("$per", by(split)).replace("$le", by([*split, "le"])).replace("$each", by(list(dict.fromkeys([*split, way.each]))) if way.each else by(split))
