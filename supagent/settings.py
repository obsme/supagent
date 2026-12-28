"""Settings: what the admin page and `superset supagent settings` change.

A value comes from, in order: the supagent_setting table (admin page, CLI), superset_config.py
(SUPAGENT_<KEY> with dots as underscores, e.g. SUPAGENT_LLM_BASE_URL), the environment (the
same name), the default below. Secrets are stored encrypted with Superset's SECRET_KEY and
never shown back (the admin page only says whether one is set).
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator


@dataclass(frozen=True)
class Spec:
    key: str
    default: Any
    kind: str            # str | int | float | bool | list | json | choice
    help: str
    secret: bool = False
    choices: tuple[str, ...] = ()


SPECS: list[Spec] = [
    # ---- what the chat reads, and how much time it may take (supagent.light)
    Spec("light.superset", True, "bool", "Read the Superset dashboards"),
    Spec("light.superset_new", True, "bool", "A Superset dashboard made from now on is looked at by the chat; off: it waits until someone switches it on "
         "(Data dictionary, Dashboards)"),
    Spec("light.grafana", True, "bool", "Read the Grafana dashboards (needs grafana.mcp_url)"),
    Spec("light.kibana", True, "bool", "Read the Kibana / OpenSearch Dashboards dashboards (needs osd.url); their "
         "values are read in the OpenSearch database of Superset that has their indices"),
    Spec("light.metrics", True, "bool", "Also read one metric or one index field asked for by its name or its meaning, "
         "when no dashboard shows it"),
    Spec("light.ask_data", True, "bool", "Ask the metrics (Prometheus) and the indices (OpenSearch) themselves, first: the CPU, the memory, the disk or the network "
         "of a server without the LLM; else the LLM chooses the source, the calculation and the conditions in a form (one call more), the program checks it, writes "
         "the query and compares with the usual. Dashboards are read when the question asks for one, or for the state of production. Off: dashboards only"),
    Spec("light.status_boards", [], "list", "Production dashboards: their titles, one per line. They answer \"how is "
         "production?\" and make the daily report. Empty: those whose title says production, health, status or overview"),
    Spec("light.questions", {}, "json", "More ready questions on the chat's opening page, beside \"How is production?\": each one with the dashboards that answer it, "
         "{\"How is the night batch?\": [\"title\", \"title\"]}. It is answered as \"How is production?\" is, from these dashboards only"),
    Spec("light.prepare", True, "bool", "When someone opens the chat, read the production dashboards for them at once: \"how is "
         "production?\" is then answered without waiting"),
    Spec("light.read_seconds", 30, "int", "Seconds the panels of one question may take to be read; those not read by "
         "then are said, never waited for"),
    Spec("light.max_panels", 24, "int", "Panels read for one question at most (a report: all of them)"),
    Spec("light.threads", 6, "int", "Panels read at the same time"),
    Spec("light.max_llm_calls", 2, "int", "LLM calls for one question at most (one when the values read first are "
         "enough)"),
    Spec("light.llm_timeout", 120, "int", "Seconds to wait for the LLM; after that the figures are "
         "given without its text"),
    Spec("light.answer_tokens", 350, "int", "Length of an answer at most, in tokens"),
    Spec("light.context_tokens", 3000, "int", "Tokens of data given to the LLM with a question at most (the unusual "
         "values first)"),
    Spec("light.meaning", True, "bool", "Also search by meaning when an embedding model is set (embed.model): finds a "
         "metric said in other words or another language"),
    Spec("map.kinds", 10, "int", "Boxes on the Map: the kinds of things (servers, applications...) most used by the dashboards; the "
         "others are named under it"),
    Spec("map.show", [], "list", "Labels or fields the Map must show as a kind of thing (e.g. trader), one per line"),
    Spec("map.hide", [], "list", "Labels or fields the Map must not show as a kind of thing, one per line"),
    Spec("map.seconds", 8, "int", "Seconds to read what one thing of the Map is linked to; what is not read by then is said"),
    Spec("light.refresh_minutes", 60, "int", "The list of dashboards and panels is read again every N minutes"),
    Spec("reports.enabled", True, "bool", "Daily reports: \"send me the production status every day at 8\" in the "
         "chat (needs Celery beat and a worker)"),
    Spec("reports.max_per_user", 5, "int", "Reports one person may have at most"),
    Spec("reports.catch_up_hours", 6, "int", "A report whose hour passed while the scheduler was stopped still runs "
         "if it is at most this many hours late"),
    # ---- the LLM (OpenAI-compatible chat completions with tool calls)
    Spec("llm.base_url", "", "str", "OpenAI-compatible API base: what comes before /chat/completions, "
         "e.g. https://llm-gateway.example/v1/openai or http://llm-host:8080/v1"),
    Spec("llm.model", "", "str", "Model name; empty: the first model the server lists"),
    Spec("llm.auth", "none", "choice", "How supagent authenticates to the LLM: none, token (a fixed "
         "access token), middleware (a token obtained from the company middleware, renewed before "
         "it expires)", choices=("none", "token", "middleware")),
    Spec("llm.token", "", "str", "The fixed access token (llm.auth = token)", secret=True),
    Spec("llm.middleware.token_url", "", "str", "Middleware token endpoint (OAuth2 client "
         "credentials: POST grant_type=client_credentials)"),
    Spec("llm.middleware.consumer_key", "", "str", "Consumer key (sent with the consumer secret as HTTP Basic)"),
    Spec("llm.middleware.consumer_secret", "", "str", "Consumer secret", secret=True),
    Spec("llm.middleware.cert_path", "", "str", "Client certificate file (PEM) for the middleware, if it "
         "requires one (mutual TLS)"),
    Spec("llm.middleware.key_path", "", "str", "Private key file (PEM) of the client certificate"),
    Spec("llm.middleware.scope", "", "str", "OAuth2 scope to ask for (empty: none)"),
    Spec("llm.middleware.renew_before", 60, "int", "Renew the token this many seconds before it expires"),
    Spec("llm.ca_bundle", "", "str", "CA file to trust for the middleware and the LLM (empty: the "
         "system's CAs)"),
    Spec("llm.verify_tls", True, "bool", "Check the TLS certificates of the middleware and the LLM"),
    Spec("llm.timeout", 900, "int", "Seconds to wait for one LLM answer"),
    Spec("llm.temperature", 0.2, "float", "Sampling temperature"),
    Spec("llm.thinking", False, "bool", "Let reasoning models think before each step (slower)"),
    Spec("llm.reasoning_effort", "", "choice", "Reasoning effort sent to models that always reason (gpt-oss: low, "
         "medium, high; empty: the server's default; not sent to a server that refuses it)",
         choices=("", "low", "medium", "high")),
    Spec("llm.extra_headers", {}, "json", "More HTTP headers for the LLM calls (JSON object)"),
    # ---- Grafana through its MCP server (mcp-grafana, streamable HTTP)
    Spec("grafana.mcp_url", "", "str", "The Grafana MCP server (mcp-grafana run with -t streamable-http), e.g. "
         "http://grafana-mcp.internal:8000/mcp; empty: no Grafana. Run it with --disable-write: supagent only reads"),
    Spec("grafana.mcp_token", "", "str", "The token the MCP server asks of its callers (its --server-auth-token), sent "
         "as a bearer token; empty: none", secret=True),
    Spec("grafana.grafana_token", "", "str", "A Grafana service account token sent with each request (the server then "
         "uses it, not its own credentials); empty: the server's own", secret=True),
    Spec("grafana.url", "", "str", "Grafana's address as people open it, for the links of the answers (e.g. https://grafana.example)"),
    Spec("grafana.roles", [], "list", "The Superset roles whose users may read Grafana in the chat; empty: "
         "everyone who may use the chat (all of them see what the server's credentials see)"),
    Spec("grafana.datasource", "", "str", "The UID of the Prometheus or Mimir datasource to ask when a panel "
         "does not say its own (a dashboard with a datasource variable); empty: such a panel is said as not read"),
    Spec("grafana.cache_seconds", 60, "int", "Seconds a Grafana answer is kept (its dashboards)"),
    Spec("grafana.timeout", 20, "int", "Seconds a call to the Grafana MCP server may take"),
    Spec("grafana.max_dashboards", 300, "int", "Grafana dashboards read at most"),
    Spec("grafana.read_new", True, "bool", "A Grafana dashboard listed for the first time is looked at by the chat; off: it waits "
         "until someone switches it on (Dashboards: Deactivate all turns this off, Activate all on)"),
    # ---- OpenSearch Dashboards through its saved objects API
    Spec("osd.url", "", "str", "OpenSearch Dashboards' address, e.g. https://dashboards.example:5601 (its saved objects "
         "API is read, and the links of the answers point there); empty: none"),
    Spec("osd.auth", "", "choice", "How supagent signs in to OpenSearch Dashboards: empty (none), basic (a user and "
         "its password), bearer (a token), header (a token in a header of its own)",
         choices=("", "basic", "bearer", "header")),
    Spec("osd.user", "", "str", "The user (osd.auth = basic): one that may only read the saved objects"),
    Spec("osd.secret", "", "str", "Its password or token (osd.auth basic, bearer or header)", secret=True),
    Spec("osd.header", "", "str", "The header's name (osd.auth = header)"),
    Spec("osd.tenant", "", "str", "The tenant whose saved objects are read (the security plugin's multi-tenancy: "
         "global, private or a tenant's name, sent as the securitytenant header); empty: the user's default"),
    Spec("osd.verify_tls", True, "bool", "Check OpenSearch Dashboards' certificate"),
    Spec("osd.ca_bundle", "", "str", "A CA file on the server to check its certificate with (a company CA)"),
    Spec("osd.roles", [], "list", "The Superset roles whose users may read OpenSearch Dashboards' dashboards in the chat; empty: everyone who may use it"),
    Spec("osd.max_objects", 10000, "int", "Saved objects read at most (dashboards, visualizations, saved searches)"),
    Spec("osd.timeout", 30, "int", "Seconds a call to OpenSearch Dashboards may take"),
    Spec("osd.read_new", True, "bool", "The same for a dashboard or a visualization of OpenSearch Dashboards (a new visualization of a "
         "dashboard that is looked at always is)"),
    Spec("agent.databases", [], "list", "Databases the chat may read (names or ids); empty: the OpenSearch "
         "(osagg) and Prometheus / Mimir (promagg) ones. Superset's database access still applies"),
    Spec("agent.osagg_max_scan_rows", 20000, "int", "OpenSearch: raw documents one query may read when it cannot be computed by "
         "OpenSearch itself (the connection's own cap applies if lower); above, it is refused at once with the reason instead of "
         "running for minutes. 0: the connection's cap"),
    Spec("agent.now", "", "str", "A fixed 'now' (YYYY-MM-DD HH:MM) for demos on old data; empty: the clock"),
    Spec("agent.disabled_tools", [], "list", "send_email: no report is sent by e-mail"),
    Spec("usage.keep_days", 90, "int", "Days the record of every LLM call is kept (the usage page); 0: kept"),
    # ---- learning
    Spec("learn.enabled", True, "bool", "Learn once a day (at the hour below, on the days below)"),
    Spec("learn.hour", 2, "int", "Daily at this hour (0-23, server time): ONE run per day, not every N hours"),
    Spec("learn.days", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"], "list",
         "Days of the week with a learning run (mon, tue, wed, thu, fri, sat, sun)"),
    Spec("learn.user", "", "str", "Superset user the learner reads the data as (empty: the first Admin)"),
    Spec("learn.history_days", 30, "int", "Days the learning's history is kept: the runs (learning, backups, restores, documents) "
         "finished before are removed every hour, with the changes they found; the last run of each kind is kept. 0: kept for ever"),
    Spec("learn.databases", [], "list", "Database names or ids to learn (empty: every osagg and promagg database)"),
    Spec("learn.indices", [], "list", "Only these indices (patterns with *, e.g. batch-jobs*); empty: every index "
         "the OpenSearch database lists. An index learned before that the patterns leave out is marked gone"),
    Spec("learn.indices_exclude", [], "list", "Never these indices (patterns with *)"),
    Spec("learn.one_table_each", True, "bool", "Names of the same documents are one table: a family of indices and an "
         "alias on all of them, an alias and its index, learned once (under a dataset's name, else the name already "
         "learned, else the data stream's, the alias's, the pattern's); an alias on only some indices of a family (a "
         "write alias on the newest) is kept with the family's table as a part, never told as a table of its own; a "
         "data stream is said to be one (its backing indices, its generations deleted by retention)"),
    Spec("learn.metrics", [], "list", "Only these metrics (patterns with *, e.g. node_*, batch_*); empty: every "
         "metric. A metric learned before that the patterns leave out is marked gone"),
    Spec("learn.metrics_exclude", [], "list", "Never these metrics (patterns with *, e.g. go_*)"),
    Spec("learn.step_minutes", 10, "int", "(0.13.0) Minutes one step of the learning may take at most: past them it is "
         "stopped, said in the run's log, and the next step starts"),
    Spec("learn.max_minutes", 30, "int", "Stop a learning run after this many minutes (the next run continues)"),
    Spec("learn.max_objects", 300000, "int", "Metrics or indices listed per database at most (0.13.0: was 20,000; the "
         "names come first, in one request; their statistics follow, the ones shown on dashboards first)"),
    Spec("learn.profile_every_days", 7, "int", "Refresh the statistics of each metric or index every N days (a "
         "rolling cycle: each day only its share; new ones at once). The list of metrics, indices and types is "
         "read every run"),
    Spec("learn.max_requests_per_minute", 180, "int", "Requests per minute to each database while learning (one at "
         "a time)"),
    Spec("learn.request_timeout", 30, "int", "Seconds before one learning request is given up"),
    Spec("learn.stop_after_errors", 5, "int", "Stop learning a database after this many failures in a row "
         "(429, 5xx, timeouts): the backend is busy"),
    Spec("learn.profile_hours", 24, "int", "Window of the value statistics (hours; one hour above 50,000 series)"),
    Spec("learn.stats_max_series", 200000, "int", "No value statistics for metrics with more series than this"),
    Spec("learn.series_sample", 1000, "int", "Series read per metric to learn its labels and their values"),
    Spec("learn.sample_docs", 100000, "int", "Documents sampled per index (per shard) for the field statistics"),
    Spec("learn.fields_per_request", 40, "int", "Field statistics per OpenSearch request (big indices: several "
         "requests)"),
    Spec("learn.group_rollover", True, "bool", "Learn dated or rolled-over indices (logs-2026.09.27, "
         "...-000123) as one family, through its latest member"),
    Spec("knowledge.apply_background", True, "bool", "A save in the Data dictionary answers at once; the catalog "
         "applied to the dictionary, the searchable pieces and their vectors follow in the background (seconds)"),
    Spec("roles.simple", False, "bool", "The roles are Admin, Editor and Viewer (0.9.6.6): supagent's AI roles merged "
         "into Superset's Admin, Alpha and Gamma, these two renamed Editor and Viewer; Superset's role sync makes "
         "Editor and Viewer where it made Alpha and Gamma. Set by superset supagent roles --apply (and --undo), not "
         "by hand"),
    Spec("roles.viewer_data", "none", "choice", "The data the Viewer role (AI Viewer) reads: none (give its users "
         "their databases' access as Superset does: a role or a group per team) or all (every database and dataset)",
         choices=("none", "all")),
    Spec("backup.enabled", True, "bool", "Every day, what people wrote is saved in one file (the catalog with the corrections of the map, the "
         "documents, the notes, the reports, the descriptions of the data, the settings; no secret): the history to go back to. Restored whole "
         "or by part (Settings, Backups; superset supagent restore)"),
    Spec("backup.hour", 1, "int", "The hour of the daily backup (the server's clock, 0-23)"),
    Spec("backup.days", [], "list", "The days of the daily backup (mon, tue...); empty: every day"),
    Spec("backup.keep", 14, "int", "Backups kept (the oldest are removed)"),
    Spec("backup.keep_days", 30, "int", "(0.11.0) Backups older than this many days are removed too (the newest one "
         "is always kept); the files a stopped backup left are removed after a day. 0: by number only"),
    Spec("backup.upload_max_mb", 2048, "int", "(0.11.0) Largest backup file that can be brought from elsewhere to be "
         "restored (Settings, Restore from a file), in MB"),
    Spec("backup.dir", "", "str", "The directory of the server where the backups are written (empty: "
         "supagent-backups in Superset's home). With several servers: a directory they share, or the backups are "
         "on the server that made them"),
    Spec("backup.vectors", False, "bool", "The vectors of the search pieces are saved too: several times bigger "
         "files, and a full restore needs no embedding (off: they are computed again from the texts)"),
    # ---- the search: words (PostgreSQL full-text) and vectors (embedding model)
    Spec("search.spelling", True, "bool", "Read a searched word that no piece of the knowledge holds (a letter missing, "
         "one too many, two swapped, a space inside a word, two words run together) as the known word one edit away; "
         "the search says what it read otherwise"),
    Spec("embed.model", "", "str", "Embedding model (e.g. bge-m3); empty: search by words only"),
    Spec("embed.base_url", "", "str", "Embedding API base (what comes before /embeddings); empty: the LLM's "
         "(llm.base_url), with the LLM's authentication (token or middleware)"),
    Spec("embed.batch", 16, "int", "Texts per embedding request"),
    Spec("embed.per_run", 2000, "int", "Pieces embedded per round: a reading goes round after round until its time "
         "(embed.max_minutes) is up (0.11.8.3; before: per reading, the next one went on)"),
    Spec("embed.max_minutes", 45, "int", "Minutes a reading of the documents and the search's pieces may take (hourly, "
         "after a document is read, the learning's step): its embeddings stop there, the next reading continues"),
    Spec("search.vector_store", "database", "choice", "Where the vectors are searched: database (Superset's "
         "database, compared in memory: no extension, no service) or qdrant (a Qdrant server)",
         choices=("database", "qdrant")),
    Spec("qdrant.url", "", "str", "Qdrant server (search.vector_store = qdrant), e.g. http://qdrant-host:6333"),
    Spec("qdrant.api_key", "", "str", "Qdrant API key", secret=True),
    Spec("qdrant.collection", "supagent", "str", "Qdrant collection"),
    Spec("search.store", "auto", "choice", "The knowledge store in PostgreSQL (words by BM25 with pg_textsearch, near "
         "spellings with pg_trgm, meaning with pgvector, the chats): auto = used once built (superset supagent store "
         "rebuild; init builds it when the extensions are there), on, off (the search of 0.5)",
         choices=("auto", "on", "off")),
    Spec("search.store_uri", "", "str", "PostgreSQL that holds the store (e.g. postgresql://user:pw@host/db); empty: "
         "Superset's database", secret=True),
    Spec("search.store_schema", "supagent_store", "str", "Schema of the store (its own: wiped with DROP SCHEMA, left "
         "out of a backup with pg_dump --exclude-schema)"),
    Spec("search.bm25", "auto", "choice", "Words ranked by: auto = BM25 of pg_textsearch when installed, else "
         "PostgreSQL's full-text search; builtin = PostgreSQL's full-text search", choices=("auto", "builtin")),
    Spec("search.chats", True, "bool", "The store keeps the chats: each user may search their own (the chat page's search box)"),
    Spec("search.chat_days", 365, "int", "Days of chats the store keeps"),
    Spec("search.chat_box_similarity", 0.72, "float", "The chat's search box: a chat found by meaning only (none of "
         "the words typed) when at least this close (cosine; 0.72 suits Qwen3-Embedding-0.6B: lower it for models "
         "whose scores are lower); chats with the words are always found"),
    Spec("embed.query_instruction", "", "str", "Text put before a question when it is embedded, for models trained "
         "with one (Qwen3-Embedding: 'Instruct: Given a question about the data, retrieve the metrics, tables and "
         "knowledge that answer it\\nQuery:'); empty: the question alone"),
    # ---- documents and sites
    Spec("docs.allowed_domains", [], "list", "Domains documents may be read from (e.g. wiki.company.com); "
         "empty: public sites only (no private addresses)"),
    Spec("docs.verify_tls", True, "bool", "Check the TLS certificate of the sites documents are read from (a document can "
         "say otherwise: Documents and sites, Edit); off: the connection is encrypted but the site is not checked"),
    Spec("docs.ca_bundle", "", "str", "CA file (PEM, a path on every Superset host) to trust for the documents' sites, "
         "e.g. the company's root CA (empty: the system's CAs; a document can give its own)"),
    Spec("docs.single_page", True, "bool", "Read only the page whose address was added (0.13.0): never the pages under it "
         "nor the pages it links to. Off: a document can read a whole site, wiki space or repository"),
    Spec("docs.repo_files", 1000, "int", "Files of a repository read at most, its documentation and its inventories first "
         "(0.14.3; with \"one page per address\" on, which is a rule for wikis and sites only)"),
    Spec("docs.max_kb", 2048, "int", "Largest page or file read (KB)"),
    Spec("docs.skip_titles", r"\bdeprecated\b", "str", "Pages of a wiki or a site whose title matches this pattern "
         "(a regular expression, any case; e.g. \\bdeprecated\\b|\\barchived\\b) are not read, nor the pages they lead to "
         "(the document's first page always is); empty: every page is read"),
    # ---- other agents (MCP server mode)
    Spec("mcp.user", "", "str", "Superset user the MCP server mode (`superset supagent mcp`, for other agents) "
         "acts as; empty: MCP_DEV_USERNAME of superset_config.py"),
    Spec("mcp.token", "", "str", "The token other agents must send to that server (Authorization: Bearer ...). Without one it "
         "only listens on this machine, unless started with --behind-gateway", secret=True),
    # ---- the tools for other programs, over HTTP (0.17.0)
    Spec("api.callers", "", "str", "Who may call /supagent/api/tools (JSON: a name, its Superset user, the hash of its key); written by "
         "`superset supagent api add`. Empty: the address answers 404", secret=True),
    Spec("api.at_once", 2, "int", "Questions of other programs answered at the same time by one web process; the next ones are told to come back (429)"),
    Spec("api.seconds", 50, "int", "Seconds an answer to another program may take: less than the time limit of your web server (gunicorn --timeout)"),
    # ---- files, e-mails
    Spec("tools.email_allowed_domains", [], "list", "E-mail domains a report may be sent to (empty: any)"),
    Spec("tools.keep_days", 7, "int", "Days the files of older answers (images, Excel) are kept"),
    Spec("chats.keep_days", 0, "int", "Delete the chats nobody used for this many days (0: keep every chat)"),
    # ---- how the chat opens on Superset's pages (0.11.3)
    Spec("agent.launcher", "robot", "choice", "How the chat opens on Superset's pages: robot (a round button at the "
         "bottom right of every page) or tab (Chat in Superset's top bar)", choices=("robot", "tab")),
    # ---- where answers are computed
    Spec("agent.executor", "auto", "choice", "Where questions are answered: celery (Superset's workers), "
         "thread (the web server), auto (celery when a worker answers, else thread)",
         choices=("auto", "celery", "thread")),
    Spec("agent.celery_queue", "", "str", "Celery queue of the answers and the learning runs (empty: the default "
         "queue); set it when the workers only read named queues (celery worker -Q ...)"),
    Spec("agent.queue_keep_days", 90, "int", "With Celery's queue in Superset's database (broker_url \"sqla+...\"): "
         "delivered messages are deleted after this many days (0: never; Celery itself never deletes them)"),
]


BY_KEY = {s.key: s for s in SPECS}


def _env_name(key: str) -> str:
    return "SUPAGENT_" + key.upper().replace(".", "_")


def _coerce(spec: Spec, value: Any) -> Any:
    if value is None:
        return spec.default
    if spec.kind in ("str", "choice"):
        v = str(value)
        if spec.kind == "choice" and v not in spec.choices:
            raise ValueError(f"{spec.key}: one of {', '.join(spec.choices)}")
        return v
    if spec.kind == "int":
        return int(value)
    if spec.kind == "float":
        return float(value)
    if spec.kind == "bool":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if spec.kind == "list":
        if isinstance(value, (list, tuple)):
            return [str(v) for v in value]
        text = str(value).strip()
        if text.startswith("["):
            return [str(v) for v in json.loads(text)]
        return [v.strip() for v in text.split(",") if v.strip()]
    if spec.kind == "json":
        return value if isinstance(value, (dict, list)) else json.loads(str(value) or "null")
    return value


_MEMO = "_supagent_settings"     # (0.10.9.1) flask.g: the stored settings read once for a page's request


@contextmanager
def memo() -> Iterator[None]:
    """(0.10.9.1) Within it, the stored settings are read from the database once (one query for all their rows, kept
    as plain values): a page of the Data dictionary reads dozens of them, a setting left at its default (no row) was
    a query each time."""
    from flask import g

    from supagent.models import Setting
    from superset import db

    mine = getattr(g, _MEMO, None) is None
    if mine:
        try:
            setattr(g, _MEMO, {r.key: (r.value, r.secret) for r in db.session.query(Setting)})
        except Exception:  # pylint: disable=broad-except  (tables not created yet: read one by one)
            db.session.rollback()
            mine = False
    try:
        yield
    finally:
        if mine:
            g.pop(_MEMO, None)


def _memo() -> dict[str, tuple[Any, Any]] | None:
    from flask import g, has_app_context

    return getattr(g, _MEMO, None) if has_app_context() else None


def get(key: str) -> Any:
    spec = BY_KEY[key]
    from supagent.models import Setting
    from superset import db

    rows = _memo()
    if rows is not None:
        value, secret = rows.get(key) or (None, None)
    else:
        try:
            row = db.session.get(Setting, key)
        except Exception:  # pylint: disable=broad-except  (tables not created yet)
            db.session.rollback()
            row = None
        value = row.value if row is not None else None
        secret = row.secret if row is not None and spec.secret else None
    if spec.secret and secret:
        return secret
    if not spec.secret and value is not None:
        return _coerce(spec, value)
    from flask import current_app

    conf = current_app.config.get(_env_name(key)) if current_app else None
    if conf is not None:
        return _coerce(spec, conf)
    env = os.environ.get(_env_name(key))
    if env is not None:
        return _coerce(spec, env)
    return spec.default


CHANGED = [0]                              # (0.10.9.2) settings this process wrote (what caches of them are keyed on)
YES_NO = ("1", "true", "yes", "on", "0", "false", "no", "off", "")


def _written(spec: Spec, value: Any) -> Any:
    """(0.11.0) A value as it is stored: a yes/no only from a word that says one (a typo was stored as "false": a TLS
    check off), a JSON setting only of its default's shape (a list for an object broke every call reading it)."""
    if spec.kind == "bool" and not isinstance(value, bool) and str(value).strip().lower() not in YES_NO:
        raise ValueError(f"{spec.key}: true or false")
    new = _coerce(spec, value)
    if spec.kind == "json" and new is not None and isinstance(spec.default, (dict, list)) and \
            not isinstance(new, type(spec.default)):
        raise ValueError(f"{spec.key}: a JSON {'object' if isinstance(spec.default, dict) else 'list'}")
    return new


MASKED = "********"                     # (0.11.1) a header's value as shown or backed up
MASKED_VALUES = ("llm.extra_headers",)  # JSON objects whose values may be tokens (Authorization: Bearer ...)


def masked(key: str, value: Any) -> Any:
    """A setting's value as printed, described or backed up: the values of llm.extra_headers masked, where secrets
    are (a token put in a header); the value used is unchanged (get)."""
    if key in MASKED_VALUES and isinstance(value, dict):
        return {k: (MASKED if v not in (None, "") else v) for k, v in value.items()}
    return value


def _unmasked(key: str, value: Any) -> Any:
    """A masked value written back (the settings page saved, a backup restored): each masked header keeps the value
    stored (one not stored is left out), the others are written as given."""
    if key not in MASKED_VALUES or not isinstance(value, dict) or MASKED not in value.values():
        return value
    old = get(key)
    old = old if isinstance(old, dict) else {}
    return {k: (old[k] if v == MASKED else v) for k, v in value.items()
            if v != MASKED or old.get(k) not in (None, "")}


def set_value(key: str, value: Any, by: str = "") -> None:
    """Store a setting (value None: back to the default)."""
    spec = BY_KEY.get(key)
    if spec is None:
        raise KeyError(f"unknown setting {key!r}")
    from supagent.models import Setting
    from superset import db

    row = db.session.get(Setting, key) or Setting(key=key)
    if spec.secret:
        row.secret = None if value in (None, "") else str(value)
        row.value = None
    else:
        row.value = None if value is None else _unmasked(key, _written(spec, value))
    row.updated_by = by
    stored = (row.value, row.secret)
    db.session.merge(row)
    db.session.commit()
    CHANGED[0] += 1
    rows = _memo()
    if rows is not None:                       # a page's request that also writes one: read as written
        rows[key] = stored


# what the settings page shows first: enough to connect, choose what the chat reads and start; the others are folded under "Advanced",
# with their defaults
BASIC = {
    "light.superset", "light.grafana", "light.kibana", "light.status_boards", "light.questions", "reports.enabled",
    "llm.base_url", "llm.model", "llm.auth", "llm.token", "llm.middleware.token_url", "llm.middleware.consumer_key",
    "llm.middleware.consumer_secret", "llm.middleware.cert_path", "llm.middleware.key_path", "llm.middleware.scope",
    "grafana.mcp_url", "grafana.mcp_token", "grafana.url", "osd.url", "osd.auth", "osd.user", "osd.secret",
    "learn.enabled", "learn.hour", "docs.single_page"}


def describe() -> list[dict]:
    """Every setting with its current value (secrets: only whether they are set); `basic`: shown first."""
    out = []
    for spec in SPECS:
        value = get(spec.key)
        out.append({"key": spec.key, "kind": spec.kind, "help": spec.help, "choices": list(spec.choices), "basic": spec.key in BASIC,
                    "secret": spec.secret, "default": None if spec.secret else spec.default,
                    "value": (bool(value) if spec.secret else masked(spec.key, value))})
    return out
