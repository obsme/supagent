"""What a repository states across its files (0.10, the user's message of 7 October 2026: "most of repo is ansible
repo where inventory is there and configurations, and playbooks for deployments... everything can be connected"):
the facts no single file states alone, kept with the file and the line that state them.

Ansible (a repository with an inventory, playbooks or roles):
  - an inventory (INI or YAML): every host in its groups, a group's children's hosts too         host in_group group
  - a play: the roles it applies to the hosts of its pattern. A role that runs a service or deploys an application is
    a part, named by the role (its namespace removed: geerlingguy.apache is apache); a role that configures the system
    (common, firewall, ntp, users...) or installs a language is not. A role of the repository is judged by its tasks
    (a service started, an application copied), another by its name                          part runs_on group | host
  - an application a play's tasks deploy (git: repo=<url>): named by its repository                  app runs_on ...
  - a script's ad-hoc commands (ansible <pattern> -m service -a "name=X state=started")          X runs_on pattern
  - a part's templates, tasks and variables naming another group (groups['dbservers'], groups.webservers,
    hostvars[groups['x'][0]]): the part reaches the part that runs on that group (chosen by the port or the
    variable's name when several do); how, by the lines: an upstream, a backend, a proxy calls; a database, a cache,
    a coordination store is used; a monitoring object monitors. A firewall's rule, a known_hosts or an /etc/hosts
    line, a loop of an operation (delegate_to) are no link
  - an address in a part's variables (haproxy_backend_servers: 192.168.56.3:80, filebeat_output_logstash_hosts:
    logs.test:5044) that is a host of the inventory: the part reaches what runs there
Kubernetes (manifests): a workload's environment (env, envFrom a ConfigMap of the repository) giving another
  workload's address (X_ADDR: productcatalogservice:3550, a database's URI): the workload calls it, or uses it (a
  database, a cache). A ConfigMap several workloads take: only the variables a workload's own code reads.
Docker Compose: a service's depends_on and links (a database, a cache, a broker: used; another service: called) and
  the addresses of other services in its environment (DB_HOST=db, MONGO_URL=mongodb://mongo:27017).
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any


def sample_base(path: str) -> str:
    """(0.10.1) A sample file to copy (site.yml.sample, hosts.example): the path it stands for."""
    from supagent.knowledge.docs import sample_base as base

    return base(path)

INVENTORY_NAME = re.compile(r"(^|/)(hosts|inventory)([._-][\w.-]*)?$", re.I)
INVENTORY_DIR = re.compile(r"(^|/)inventor(y|ies)/", re.I)
HOST_TOKEN = re.compile(r"^[A-Za-z0-9_.-]*(?:\[[0-9a-zA-Z]+:[0-9a-zA-Z]+(?::\d+)?\])?[A-Za-z0-9_.-]*(?::\d{1,5})?$")


MASKED = re.compile(r"(?m)(:[ \t]+|^[ \t]*-[ \t]+|[\[,][ \t]*)\*\*\*(?=[ \t]*(?:#.*)?$|[ \t]*[,}\]])")
MASKED_KEY = re.compile(r"(?m)^([ \t]*(?:-[ \t]+)?)\*\*\*(?=[ \t]*:(?:[ \t]|$))")


def yaml_text(text: str) -> str:
    """A text whose masked secrets (password: ***) stay a value for YAML (*** is an alias there); (0.10.4) a masked
    key too (a Compose file's secrets: "***:", the name of a secret masked), else the whole file was no YAML."""
    return MASKED_KEY.sub(r'\1"***"', MASKED.sub(r'\1"***"', text or ""))


def _yaml(text: str) -> Any:
    text = yaml_text(text)
    try:
        import yaml

        class Loader(yaml.SafeLoader):                    # Ansible's !vault and !unsafe values: kept as text
            pass

        Loader.add_constructor(None, lambda loader, node: getattr(node, "value", None))
        docs = [d for d in yaml.load_all(text, Loader=Loader) if d is not None]   # noqa: S506 (a SafeLoader)
    except Exception:  # pylint: disable=broad-except   (a template, or not YAML)
        return None
    if len(docs) > 1 and all(isinstance(d, list) for d in docs):
        return [x for d in docs for x in d]               # (0.10.5) "---", comments, "---" again: one stream of
    return docs[0] if docs else None                      # documents (was: no YAML, the playbook unread)


def _expand(host: str) -> list[str]:
    """An inventory's host range (web[01:03], db-[a:c]) as its hosts."""
    m = re.search(r"\[([0-9a-zA-Z]+):([0-9a-zA-Z]+)(?::(\d+))?\]", host)
    if not m:
        return [host]
    a, b, step = m.group(1), m.group(2), max(1, int(m.group(3) or 1))
    if a.isdigit() and b.isdigit():
        width = len(a) if a.startswith("0") else 0
        items = [str(i).zfill(width) for i in range(int(a), min(int(b), int(a) + 255 * step) + 1, step)]
    elif len(a) == 1 and len(b) == 1:
        items = [chr(c) for c in range(ord(a), ord(b) + 1, step)]
    else:
        return [host]
    return [host[:m.start()] + x + host[m.end():] for x in items]


# --------------------------------------------------------------------------------------------------------------- #
# inventories
# --------------------------------------------------------------------------------------------------------------- #
class Inventory:
    def __init__(self, path: str) -> None:
        self.path = path
        self.groups: dict[str, dict[str, Any]] = {}       # name -> {hosts: {host: line}, children: [..], vars, line}
        self.hostvars: dict[str, dict[str, Any]] = defaultdict(dict)

    def group(self, name: str, line: int) -> dict[str, Any]:
        return self.groups.setdefault(name, {"hosts": {}, "children": [], "vars": {}, "line": line})

    def hosts_of(self, group: str, seen: set[str] | None = None) -> dict[str, int]:
        """A group's hosts, its children's too: {host: the line naming it}."""
        seen = seen if seen is not None else set()
        if group in seen or group not in self.groups:
            return {}
        seen.add(group)
        out = dict(self.groups[group]["hosts"])
        for c in self.groups[group]["children"]:
            for h, ln in self.hosts_of(c, seen).items():
                out.setdefault(h, ln)
        return out

    def all_hosts(self) -> list[str]:
        return sorted({h for g in self.groups.values() for h in g["hosts"]})

    def parents(self, group: str) -> list[str]:
        return [g for g, v in self.groups.items() if group in v["children"]]


def _ini_inventory(path: str, text: str) -> Inventory | None:
    inv = Inventory(path)
    current, kind = "ungrouped", "hosts"
    hosts = 0
    for i, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        m = re.match(r"^\[([^\]:\s]+)(?::(hosts|children|vars))?\]\s*(?:[#;].*)?$", line)
        if m:
            current, kind = m.group(1), m.group(2) or "hosts"
            inv.group(current, i)
            continue
        if re.match(r"^\[", line):
            return None                                   # another kind of INI file
        if kind == "vars":
            k, _, v = line.partition("=")
            if k.strip():
                inv.group(current, i)["vars"][k.strip()] = v.strip().strip("\"'")
            continue
        token = line.split()[0]
        if kind == "children":
            inv.group(current, i)["children"].append(token)
            continue
        rest = line[len(token):].split()
        if "=" in token or (rest and rest[0] in ("=", ":")) or not HOST_TOKEN.match(token):
            return None                                   # key = value lines: settings, not an inventory
        for h in _expand(re.sub(r":\d{1,5}$", "", token)):   # (a host's SSH port: host:2222)
            inv.group(current, i)["hosts"].setdefault(h, i)
            hosts += 1
            for kv in rest:
                k, eq, v = kv.partition("=")
                if eq:
                    inv.hostvars[h][k] = v.strip("\"'")
    named = [g for g in inv.groups if g not in ("ungrouped", "all")]
    return inv if named else None                          # (an /etc/hosts-like file: no group, no inventory)


def _yaml_inventory(path: str, text: str) -> Inventory | None:
    data = _yaml(text)
    if not isinstance(data, dict):
        return None
    top = data.get("all") if isinstance(data.get("all"), dict) else data
    if not isinstance(top, dict) or not any(isinstance(v, dict) and ("hosts" in v or "children" in v)
                                            for v in ([top] if "all" in data else list(top.values()))):
        return None
    inv = Inventory(path)
    first: dict[str, int] = {}                            # (0.11.1) each key's first line, read once: a search of
    for i, line in enumerate(text.split("\n"), 1):       # the text from its top for each host took minutes at
        at = line.find(":")                               # 10,000 hosts (a key ends at a colon then a space or the
        while at >= 0 and line[at + 1:at + 2] not in ("", " ", "\t"):   # line's end: "web-01:", "db-1: {...}")
            at = line.find(":", at + 1)
        if at > 0:
            first.setdefault(line[:at].strip().strip("'\""), i)

    def line_of(name: str) -> int:
        return first.get(name, 1)

    above: set[int] = set()                               # (a YAML alias of a group inside itself: once)

    def walk(name: str, node: Any) -> None:
        g = inv.group(name, line_of(name))
        if not isinstance(node, dict) or id(node) in above:
            return
        above.add(id(node))
        for h, hv in (node.get("hosts") or {}).items() if isinstance(node.get("hosts"), dict) else []:
            for x in _expand(str(h)):
                g["hosts"].setdefault(x, line_of(str(h)))
                if isinstance(hv, dict):
                    inv.hostvars[x].update(hv)
        if isinstance(node.get("vars"), dict):
            g["vars"].update(node["vars"])
        for c, cv in (node.get("children") or {}).items() if isinstance(node.get("children"), dict) else []:
            g["children"].append(str(c))
            walk(str(c), cv)
        above.discard(id(node))

    if "all" in data:
        walk("all", top)
    else:
        for name, node in top.items():
            walk(str(name), node)
    return inv if inv.all_hosts() or len(inv.groups) > 1 else None


def inventories(units: list[dict[str, Any]]) -> dict[str, Inventory]:
    out = {}
    for u in units:
        path = u["path"] or ""
        low = sample_base(path).lower()                     # (0.10.1) hosts.example, inventory.ini.sample
        if not (INVENTORY_NAME.search(low) or INVENTORY_DIR.search(low)) or \
                low.endswith((".py", ".php", ".sh", ".cfg", ".j2", ".md", ".json", ".rb", ".js")) or \
                "/group_vars/" in "/" + low or "/host_vars/" in "/" + low:
            continue
        text = u["text"] or ""
        inv = _yaml_inventory(path, text) if low.endswith((".yml", ".yaml")) else _ini_inventory(path, text)
        if inv is not None and "plugin" not in (_yaml(text) or {} if low.endswith((".yml", ".yaml")) else {}):
            out[path] = inv
    return out


# --------------------------------------------------------------------------------------------------------------- #
# variables
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# plays and roles
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# the facts
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# Kubernetes
# --------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------------------------------------------------------------------------- #
# Docker Compose
# --------------------------------------------------------------------------------------------------------------- #


