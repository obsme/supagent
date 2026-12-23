"""More of what a repository states: inventories written every way, plays whose hosts come from variables, a generic role deploying the
service its variables name, compose files, Helm and Terraform; settings files that look like inventories and are none."""
from __future__ import annotations

import pytest

from test_docs_readers import env  # noqa: F401
from test_projects_010 import triples, units


def read(files):
    from supagent.knowledge.projects import facts

    found, names = facts(units(files))
    return triples(found), names


def test_an_inventory_in_yaml_with_its_variables(ctx):
    t, names = read({
        "inventory/hosts.yml": "all:\n  children:\n    web:\n      hosts:\n        app-1:\n          http_port: 8080\n        app-2:\n      vars:\n        tier: front\n    db:\n      hosts:\n        db-1:\n"
                               "    prod:\n      children:\n        web:\n        db:\n",
        "site.yml": "- hosts: web\n  roles: [storefront]\n- hosts: db\n  roles: [postgres]\n",
        "roles/storefront/tasks/main.yml": "- service: {name: storefront, state: started}\n", "roles/postgres/tasks/main.yml": "- service: {name: postgresql, state: started}\n",
        "roles/storefront/templates/app.conf.j2": "db.url=jdbc:postgresql://{{ groups['db'][0] }}:5432/shop\n"})
    assert {("app-1", "in_group", "web"), ("db-1", "in_group", "db"), ("web", "in_group", "prod"), ("storefront", "runs_on", "web"), ("postgres", "runs_on", "db"), ("storefront", "uses", "postgres")} <= t, t
    t, _n = read({"inventory/hosts.yml": "web:\n  hosts:\n    app-1:\n    app-2:\ndb:\n  hosts:\n    db-1:\n", "site.yml": "- hosts: web\n  roles: [shop]\n", "roles/shop/tasks/main.yml": "- service: name=shop state=started\n"})
    assert ("app-2", "in_group", "web") in t and ("shop", "runs_on", "web") in t                # the groups at the top


def test_what_is_no_inventory(ctx):
    from supagent.knowledge import projects as P

    assert P._ini_inventory("a", "[a]\nkey = value\n") is None and P._ini_inventory("a", "[[a]]\nx\n") is None and P._yaml_inventory("a.yml", "- a\n") is None and P._yaml_inventory("a.yml", "a: 1\n") is None
    inv = P._ini_inventory("hosts", "[web]\napp-[a:c].shop port=1\nnode-[01:03]\nweird-[x\n\n[both:children]\nweb\nboth\n") if P.HOST_TOKEN.match("weird-[x") else P._ini_inventory("hosts", "[web]\napp-[a:c].shop port=1\nnode-[01:03]\n\n[both:children]\nweb\nboth\n")
    assert {"app-a.shop", "app-c.shop", "node-01", "node-03"} <= set(inv.all_hosts()) and set(inv.hosts_of("both")) == set(inv.all_hosts())        # a group that holds itself: read once


@pytest.mark.parametrize("path,place", [("prd/hosts", ("prd", None)), ("orders/prd/hosts", ("prd", "orders")), ("environments/prd/hosts", ("prd", None)), ("inventories/hosts-prd", None), ("hosts", None), ("", (None, None))])
def test_the_environment_an_inventorys_place_says(ctx, path, place):
    from supagent.knowledge.projects import inventory_place

    got = inventory_place(path)
    assert got == place if place else isinstance(got, tuple)


def test_hosts_named_by_variables(ctx):
    from supagent.knowledge import projects as P

    H = P.hosts_pattern
    assert H("{{ groups['web'] }}", []) == "web" and H("{{ groups.web }}", []) == "web" and H("{{ target }}", [{"target": "db"}]) == "db"
    assert H("{{ target | default('web') }}", []) == "web" and H("{{ target }}", [], {"target": "web"}) == "web" and "{{" in H("{{ target }}", []) and "{{" in H("{{ a + b }}", [])
    inv = P._ini_inventory("hosts", "[app_production]\na1\n\n[app_qa]\na2\n\n[db]\nd1\n")
    assert P.env_places("app_{{ runtime_env | default('staging') }}", [], inv, []) == [("group", "app_production"), ("group", "app_qa")]
    assert P.env_places("app_{{ e }}", [{"e": "qa"}], inv, []) == [] and P.env_places("{{ a }}_{{ b }}", [], inv, []) == [] and P.env_places("db", [], inv, []) == []
    pl = P._places
    assert pl("all:!db", inv)[:1] == [("host", "a1")] and pl("a1", inv) == [("host", "a1")] and pl("app_*", inv) == [("group", "app_production"), ("group", "app_qa")] and pl("{{ x }}", inv) == []
    assert pl("unknown", inv) == [] and pl("unknown", None) == [("group", "unknown")] and pl("db[0]", inv) == [("group", "db")] and pl("localhost", inv) == []
    w = P._when_group
    assert w("inventory_hostname in groups['mon']") == "mon" and w("'web' in group_names") == "web" and w("inventory_hostname in groups[mon_name]") == "{{ mon_name }}" and w("a or b in groups['x'] or c") is None and w("x == 1") is None
    r = P._resolve
    assert r("{{ port }}", [{"port": 5432}]) == 5432 and r("http://{{ host }}:{{ port }}", [{"host": "db", "port": "{{ p }}"}, {"p": 1}]) == "http://db:1" and r("a {{ no }}", [{}]) == "a {{ no }}"


def test_which_part_of_a_group_a_line_reaches(ctx):
    from supagent.knowledge.projects import _target

    parts = {"postgresql", "redis", "shop"}
    assert _target({"postgresql", "shop"}, "x", [], "shop") == "postgresql" and _target({"shop"}, "x", [], "shop") is None
    assert _target(parts, "{{ h }}:{{ postgresql_port }}", [], "shop") == "postgresql" and _target(parts, "{{ h }}:6379", [], "shop") == "redis"
    assert _target(parts, "{{ h }}:{{ cache }}", [{"cache": 6379}], "shop") == "redis" and _target(parts, "{{ h }}", [], "shop") is None


def test_a_generic_role_deploys_the_service_its_variables_name(ctx):
    t, _n = read({
        "inventory/hosts": "[apps]\na1\na2\n\n[mon]\nm1\n\n[front]\nf1\n",
        "site.yml": "- hosts: apps\n  vars_files: [vars/apps.yml]\n  tasks:\n    - include_role: {name: java_service}\n      vars: {service_name: billing-api}\n    - include_role: {name: java_service}\n      vars: {service_name: orders-api}\n"
                    "      when: inventory_hostname in groups['front']\n    - block:\n        - copy: {src: files/portal.war, dest: /srv/portal.war}\n- name: no hosts\n  import_playbook: other.yml\n"
                    "- hosts: '{{ watch_group }}'\n  roles:\n    - {role: watcher, when: \"inventory_hostname in groups['mon']\"}\n",
        "vars/apps.yml": "db_host: d1\n", "roles/java_service/tasks/main.yml": "- systemd: {name: '{{ service_name }}', state: started}\n",
        "roles/watcher/defaults/main.yml": "watch_group: mon\nwatch_port: 9090\n", "roles/watcher/tasks/main.yml": "- service: name=watcher state=started\n- shell: systemctl restart watcher-agent\n"})
    assert {("billing-api", "runs_on", "apps"), ("orders-api", "runs_on", "front"), ("watcher", "runs_on", "mon")} <= t, t


def test_hosts_kept_per_environment(ctx):
    t, names = read({"inventories/prd/hosts": "lone-1\n\n[web]\np1\np2\n", "inventories/uat/hosts": "[web]\nu1\n",
                     "site.yml": "- hosts: web\n  roles: [shop]\n", "roles/shop/tasks/main.yml": "- service: name=shop state=started\n"})
    assert any(s == "p1" and v == "in_group" for s, v, _o in t) and any(s == "u1" for s, _v, _o in t) and {"p1", "u1"} <= set(names["hosts"]), t


def test_a_compose_file(ctx):
    t, names = read({"docker-compose.yml": "services:\n  shop:\n    image: shop:1\n    depends_on: [db]\n    environment:\n      - DB_URL=postgres://db:5432/shop\n      - NOTHING\n      - OTEL_EXPORTER_OTLP_ENDPOINT=http://${COLLECTOR_HOST}:4317\n    volumes:\n"
                                           "      - ./shop.conf:/etc/shop.conf\n      - $HOME/x:/x\n  db:\n    image: postgres:16\n  collector:\n    image: otel/collector\n  broken: 3\n", "shop.conf": "cache=redis://cache:6379\n",
                     "other/docker-compose.yml": "services: [a, b]\n"})
    assert ("shop", "uses", "db") in t or ("shop", "calls", "db") in t, t
    assert any(s == "shop" and o == "collector" for s, _v, o in t), t


def test_kubernetes_workloads_that_reach_each_other(ctx):
    dep = "apiVersion: apps/v1\nkind: Deployment\nmetadata: {{name: {n}}}\nspec:\n  template:\n    spec:\n      containers:\n        - name: {n}\n          image: {n}:1\n          env:\n{e}        - nothing\n"
    cm = "apiVersion: v1\nkind: ConfigMap\nmetadata: {name: shared}\ndata:\n  CART_ADDR: cart:7070\n  OTHER: x\n"
    t, _n = read({"k8s/shop.yaml": dep.format(n="shop", e="            - {name: DB_HOST, value: orders-db}\n            - {name: CART_ADDR, valueFrom: {configMapKeyRef: {name: shared, key: CART_ADDR}}}\n            - {name: PLACE, value: '<REPLACE_ME>'}\n"
                                                                  "            - {name: LOCAL_ADDR, value: 'localhost:1'}\n            - {name: FRONT_ADDR, value: FRONTEND_IP}\n"),
                  "k8s/cart.yaml": dep.format(n="cart", e="            - {name: A, value: b}\n"), "k8s/db.yaml": dep.format(n="orders-db", e="            - {name: A, value: b}\n"), "k8s/cm.yaml": cm,
                  "k8s/list.yaml": "- 1\n- 2\n"})
    assert {("shop", "calls", "cart"), ("shop", "uses", "orders-db")} <= t and len({x for x in t if x[0] == "shop"}) == 2, t
    t, _n = read({"k8s/shop.yaml": dep.format(n="shop", e="            - {name: CART_HOST, value: cart.shop.svc.cluster.local}\n            - {name: SITE_HOST, value: cart.example.com}\n            - {name: MODE, value: cart}\n"),
                  "k8s/cart.yaml": dep.format(n="cart", e="            - {name: SHOP_HOST, value: shop.example.com}\n")})
    assert {x for x in t if x[1] in ("calls", "uses")} == {("shop", "calls", "cart")}, t                    # a name on the internet, a word that is no address: no link


def test_the_kinds_of_a_repository(ctx):
    from supagent.knowledge.projects import kinds

    k = kinds(units({"Chart.yaml": "name: shop\n", "templates/a.yaml": "a: 1\n", "infra/main.tf": "resource x {}\n", "infra/vars.tf": "variable y {}\n"}), {}, [], [])
    assert {"helm", "terraform"} <= set(k["labels"]) and "Terraform: 2 files." in " ".join(k["sentences"])
