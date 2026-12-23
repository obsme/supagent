"""What the documents say, rule by rule, in documents written the way teams write them: a page's properties, tables of services, of
databases, of topics, of places, sentences, diagrams, a repository's configurations, scripts and code. Each example lists the links
that must come out of it, and some that must not."""
from __future__ import annotations

import pytest

PAGES = {
    "a service's own page": ("checkout", """Owner: team-shop
Database: pg-01
Runs on: app-01
Domain: retail
Also known as: chk
Depends on: payment, orders
Logs: app-logs-*
Metrics: http_requests_total
Part of: the shop platform
Host: every server
""", ["checkout owned_by team-shop", "checkout uses pg-01", "checkout runs_on app-01", "checkout part_of retail", "retail is_a domain", "checkout alias chk", "checkout calls payment",
      "checkout calls orders", "checkout logs_to app-logs-*", "checkout emits http_requests_total", "checkout part_of shop", "shop is_a platform"], ["checkout runs_on every server"]),
    "what runs in each namespace": ("Places", """| Namespace | Workloads |
|---|---|
| shop | checkout, payment |
| ops_x | orders (nightly), nothing here |
| (none) | - |
""", ["checkout runs_on shop", "payment runs_on shop", "orders runs_on ops_x"], ["nothing here runs_on ops_x"]),
    "topics": ("Topics", """| Topic | Producer | Consumers | Schema |
|---|---|---|---|
| orders-placed | checkout | payment, orders | v1 |
| orders-paid | payment | orders | avro |
""", ["orders-placed is_a topic", "checkout sends_to orders-placed", "payment reads_from orders-placed", "orders reads_from orders-placed", "payment sends_to orders-paid"],
               ["orders-placed alias v1", "orders-paid alias avro"]),
    "a catalogue of services": ("Services of the shop", """| Service | Host | Logs | Metrics | Owner | Alias |
|---|---|---|---|---|---|
| checkout | app-01 | app-logs-* | http_requests_total | team-shop | chk |
| payment | Sim Lifecycle | nope | nope | team-pay | |
""", ["checkout runs_on app-01", "checkout logs_to app-logs-*", "checkout watched_by http_requests_total", "checkout owned_by team-shop", "payment owned_by team-pay"],
                                ["payment runs_on Sim Lifecycle", "payment logs_to nope"]),
    "databases": ("Databases", """| Database | Schema | Host | Used by |
|---|---|---|---|
| orders-db | sales | pg-01 | checkout, payment |
""", ["orders is_a database", "checkout uses orders", "payment uses orders", "orders alias sales", "orders runs_on pg-01"], []),
    "a group of servers": ("Fleet", "Machine group web-eu (production): app-01, db-01, pg-01\n", ["app-01 in_group web-eu", "db-01 in_group web-eu", "pg-01 in_group web-eu"], []),
    "a short name in brackets": ("Identity Hub", "Identity Hub (IH) calls payment.\n", ["Identity Hub alias IH"], []),
    "when, not where": ("nightly-export", "nightly-export runs on Sundays at 04:15. checkout runs on app-01, db-01 and pg-01.\n",
                        ["checkout runs_on app-01", "checkout runs_on db-01", "checkout runs_on pg-01"], ["nightly-export runs_on Sundays"]),
    "a cache of sessions": ("Caches", "shop-cache stores the sessions of checkout.\n", ["checkout uses shop-cache"], []),
    "an address in front": ("Network", "The address shop-vip.example.com balances app-01 and db-01 for checkout.\n",
                            ["app-01 in_group shop-vip.example.com", "db-01 in_group shop-vip.example.com", "shop-vip.example.com routes_to checkout"], []),
    "through a gateway, and never": ("Flow", "checkout calls payment through gateway. checkout never calls orders. The gateway routes to orders.\n",
                                     ["checkout calls payment", "checkout calls gateway", "checkout not_calls orders", "gateway calls orders"], ["checkout calls orders"]),
    "logs and counters": ("checkout", "checkout writes its logs to app-logs-*. checkout (its counters: http_requests_total) is watched.\n",
                          ["checkout logs_to app-logs-*", "checkout emits http_requests_total"], []),
    "a PlantUML diagram": ("Flow", """```plantuml
@startuml
[checkout] --> [payment] : calls
queue "orders-placed" as q
q --> [orders]
[payment] ..> q : consumes
@enduml
```
""", ["checkout calls payment", "orders reads_from orders-placed", "payment reads_from orders-placed"], ["orders-placed calls orders"]),
    "a Mermaid diagram": ("Flow", """```mermaid
graph LR
  checkout -->|calls| payment
  topic[orders-placed topic] -->|consumed| orders
  orders-queue --> orders
```
""", ["checkout calls payment", "orders reads_from orders-placed topic", "orders reads_from orders-queue"], ["orders-queue calls orders"]),
}
FILES = {
    "app/values.yaml": ("""namespace: shop
env:
  DB_HOST: pg-01
  DB_NAME: ordersdb
  SMTP_HOST: smtp-01:25
  OTEL_EXPORTER_OTLP_ENDPOINT: http://otel-01:4317
  S3_ENDPOINT: http://minio-01:9000
  SEARCH_URL: http://search-01:9200
""", ["checkout runs_on shop", "checkout sends_to otel-01", "checkout sends_to minio-01", "checkout reads_from search-01", "checkout sends_to smtp-01", "ordersdb runs_on pg-01", "checkout uses ordersdb"], []),
    "app/run.sh": ("#!/bin/sh\ncqlsh cass-01 -e 'select 1'\npsql -h pg-01 -d ordersdb -c 'select 1'\n# old: s3://bucket/x\naws s3 cp out.csv s3://shop-exports/x.csv\n",
                   ["checkout sends_to shop-exports", "checkout uses ordersdb", "ordersdb runs_on pg-01"], ["checkout sends_to bucket"]),
    "src/Main.java": ('package a;\n@RestController\npublic class CheckoutController {\n  Counter c = registry.counter("shop.orders.placed");\n  Timer t = Timer.builder("http.requests").register(r);\n'
                      '  @GetMapping("/orders")\n  public List<String> list(String a) {\n    if (a != null) { return x; }\n    return y;\n  }\n}\n',
                      ["checkout emits http_requests_seconds", "checkout emits shop_orders_placed_total"], []),
    "src/main.go": ('package main\nvar c = prometheus.NewCounterVec(prometheus.CounterOpts{\n  Name: "http_requests_total",\n}, nil)\nfunc Serve(a string) error {\n  return nil\n}\n',
                    ["checkout emits http_requests_total"], []),
    "src/index.ts": ("const c = new client.Counter({ name: 'http_requests_total', help: 'x' })\nexport class Shop {}\nasync function start() {}\napp.get('/orders', h)\n",
                     ["checkout emits http_requests_total"], []),
    "src/m.py": ('c = meter.create_counter("shop.orders.placed")\n', ["checkout emits shop_orders_placed_total"], []),
    "jaeger/jaeger.yaml": ("extensions:\n  jaeger_storage:\n    opensearch:\n      index-prefix: shop\nurl: http://search-01:9200/_bulk?index=app-logs-1\n",
                           ["jaeger writes shop-span-*", "jaeger writes app-logs-*"], []),
    "units/checkout.service": ("[Unit]\nDescription=x\n[Service]\nExecStart=/bin/x --db postgresql://u@pg-01/ordersdb\n", ["checkout uses ordersdb", "ordersdb runs_on pg-01"], []),
}


@pytest.fixture()
def names(ctx):
    from supagent.knowledge import understand as U

    n = U.Names()
    for p in ("checkout", "payment", "orders", "gateway", "catalogue", "shop-cache"):
        n.add_part(p)
    for h in ("app-01", "db-01", "pg-01", "cass-01", "search-01"):
        n.hosts[U.norm(h)] = h
    n.indices[U.norm("app-logs-*")] = "app-logs-*"
    n.metrics.update({m: m for m in ("http_requests_total", "shop_orders_placed_total", "http_requests_seconds")})
    return n


def _said(unit, owner, names):
    from supagent.knowledge import understand as U

    unit = {"ukey": "x", "url": "", "doc_id": 1, "meta": {}, "path": "", **unit}
    unit["found"] = U.discover(unit)
    return {f"{f['subject']} {f['verb']} {f['obj']}" for f in U.facts_of(unit, owner, names, {})}


@pytest.mark.parametrize("about", PAGES)
def test_a_page(names, about):
    from supagent.knowledge import understand as U

    title, text, must, never = PAGES[about]
    said = _said({"kind": "page", "text": text, "title": title}, U._page_owner(title, names, {}), names)
    assert not set(must) - said, (sorted(set(must) - said), sorted(said))
    assert not set(never) & said, sorted(set(never) & said)


@pytest.mark.parametrize("path", FILES)
def test_a_file_of_the_checkout_repository(names, path):
    text, must, never = FILES[path]
    said = _said({"kind": "file", "text": text, "title": path, "path": path}, "checkout", names)
    assert not set(must) - said, (sorted(set(must) - said), sorted(said))
    assert not set(never) & said, sorted(set(never) & said)


def test_the_outline_of_a_code_file():
    from supagent.knowledge import understand as U

    outline = lambda p: [(o["kind"], o["name"]) for o in U._outline(FILES[p][0], U.lang_of(p))]  # noqa: E731
    assert outline("src/Main.java") == [("class", "CheckoutController"), ("route", "GET /orders"), ("function", "list")]
    assert outline("src/main.go") == [("function", "Serve")] and outline("src/index.ts") == [("class", "Shop"), ("function", "start"), ("route", "GET /orders")]
    assert U._outline('class A:\n    """Orders placed.\n\n    more"""\n    def f(self):\n        pass\n', "python")[0]["doc"] == "Orders placed."
    assert U.lang_of("Dockerfile") and U.lang_of("group_vars/all") == "yaml" and U.lang_of("nginx.conf.j2") == "conf"


def test_a_word_misspelled_is_the_part(names):
    assert names.misspelled("catalouge") == "catalogue" and names.misspelled("catalogues") is None and names.misspelled("paymentt") == "payment"
    assert names.index("app-logs-2026.09.24") == "app-logs-*" and names.index("other") is None


# (0.14.1) more pages and files as teams write them: a kind of thing per line, what must be read, what must not
MORE_PAGES = {
    "a part, not another one": ("Flow", "The gateway, not the checkout, forwards to the catalogue. Payment, never the orders, calls the gateway. The checkout does not call the orders.",
                                {"gateway calls catalogue", "payment calls gateway", "checkout not_calls orders"}, {"gateway not_calls catalogue", "payment not_calls gateway", "checkout calls orders", "checkout sends_to catalogue"}),
    "tables under a caption": ("Shop", "Applications of the shop domain.\n\nService | Description\ncheckout | takes the orders\npayment | charges the card\n\nServices of the billing platform:\n\n"
                                       "Application | Owner\norders | the orders team\ngateway | the web team\n",
                               {"checkout part_of shop", "payment part_of shop", "orders part_of billing", "orders owned_by orders team"}, {"checkout part_of billing"}),
    "other companies": ("External", "External system | Contact\nstripe-api | support\nacme-bank | none\n", {"stripe-api is_a external", "acme-bank is_a external"}, {"acme-bank owned_by none"}),
    "several in one cell": ("Teams", "Service | Team\ncheckout, payment | Web team\n\u2014 | Web team\norders | -\n", {"checkout owned_by Web team"}, {"orders owned_by -"}),
}
MORE_FILES = {
    "fluent-bit.conf": ('[OUTPUT]\n    Name opensearch\n    Index app-logs\n[FILTER]\n    service_name = "checkout"\n    service.name => "payment"\n',
                        {"checkout sends_to fluent-bit", "payment sends_to fluent-bit", "fluent-bit writes app-logs-*"}, set()),
    ".env": ("DB_HOST=pg-01\nPAYMENT_DB_HOST=localhost\nORDERS_DB_HOST=db-01.example.net\nORDERS_DB_NAME=orders\nOTEL_EXPORTER_OTLP_ENDPOINT=http://tempo-gw:4317\n",
             {"checkout uses pg-01", "checkout sends_to tempo-gw", "orders runs_on db-01"}, {"checkout uses localhost"}),
    "jobs/export.sh": ("#!/bin/bash\n# az storage blob upload -c old\naws s3 cp report.csv s3://shop-exports/daily/\naz storage blob upload -c invoices -f x.csv\ncurl http://localhost/health\n",
                       {"checkout sends_to shop-exports", "checkout sends_to invoices"}, {"checkout sends_to old", "checkout calls localhost"}),
    "pom.xml": ('<project xmlns="http://maven.apache.org/POM/4.0.0" xsi:schemaLocation="http://maven.apache.org/xsd"></project>', set(), {"checkout calls maven.apache.org", "checkout calls maven"}),
}


@pytest.mark.parametrize("about", MORE_PAGES)
def test_more_pages(names, about):
    from supagent.knowledge import understand as U

    title, text, must, never = MORE_PAGES[about]
    said = _said({"kind": "page", "text": text, "title": title}, U._page_owner(title, names, {}), names)
    assert not must - said, (sorted(must - said), sorted(said))
    assert not never & said, sorted(never & said)


@pytest.mark.parametrize("path", MORE_FILES)
def test_more_files(names, path):
    text, must, never = MORE_FILES[path]
    said = _said({"kind": "file", "text": text, "title": path, "path": path}, "checkout", names)
    assert not must - said, (sorted(must - said), sorted(said))
    assert not never & said, sorted(never & said)
