# Every setting of supagent

142 settings. Most are never changed: the ones to set are on the Settings page, in the order of the user guide.

On the page, or `superset supagent settings --set key=value`, or `SUPAGENT_<KEY>` in `superset_config.py` or in the environment (capitals, dots as underscores: `SUPAGENT_LLM_BASE_URL`).
The page wins over the configuration, which wins over the environment. No restart is needed. This file is written by `lab/make_settings_doc.py`.

## The chat

| Setting | Default | What it does |
|---|---|---|
| `light.superset` | on | Read the Superset dashboards |
| `light.superset_new` | on | A Superset dashboard made from now on is looked at by the chat; off: it waits until someone switches it on (Data dictionary, Dashboards) |
| `light.grafana` | on | Read the Grafana dashboards (needs grafana.mcp_url) |
| `light.kibana` | on | Read the Kibana / OpenSearch Dashboards dashboards (needs osd.url); their values are read in the OpenSearch database of Superset that has their indices |
| `light.metrics` | on | Also read one metric or one index field asked for by its name or its meaning, when no dashboard shows it |
| `light.ask_data` | on | Ask the metrics (Prometheus) and the indices (OpenSearch) themselves, first: the CPU, the memory, the disk or the network of a server without the LLM; else the LLM chooses the source, the calculation and the conditions in a form (one call more), the program checks it, writes the query and compares with the usual. Dashboards are read when the question asks for one, or for the state of production. Off: dashboards only |
| `light.status_boards` |  | Production dashboards: their titles, one per line. They answer "how is production?" and make the daily report. Empty: those whose title says production, health, status or overview |
| `light.questions` |  | More ready questions on the chat's opening page, beside "How is production?": each one with the dashboards that answer it, {"How is the night batch?": ["title", "title"]}. It is answered as "How is production?" is, from these dashboards only |
| `light.prepare` | on | When someone opens the chat, read the production dashboards for them at once: "how is production?" is then answered without waiting |
| `light.read_seconds` | 30 | Seconds the panels of one question may take to be read; those not read by then are said, never waited for |
| `light.max_panels` | 24 | Panels read for one question at most (a report: all of them) |
| `light.threads` | 6 | Panels read at the same time |
| `light.max_llm_calls` | 2 | LLM calls for one question at most (one when the values read first are enough) |
| `light.llm_timeout` | 120 | Seconds to wait for the LLM; after that the figures are given without its text |
| `light.answer_tokens` | 350 | Length of an answer at most, in tokens |
| `light.context_tokens` | 3000 | Tokens of data given to the LLM with a question at most (the unusual values first) |
| `light.meaning` | on | Also search by meaning when an embedding model is set (embed.model): finds a metric said in other words or another language |
| `light.refresh_minutes` | 60 | The list of dashboards and panels is read again every N minutes |

## The Map

| Setting | Default | What it does |
|---|---|---|
| `map.kinds` | 10 | Boxes on the Map: the kinds of things (servers, applications...) most used by the dashboards; the others are named under it |
| `map.show` |  | Labels or fields the Map must show as a kind of thing (e.g. trader), one per line |
| `map.hide` |  | Labels or fields the Map must not show as a kind of thing, one per line |
| `map.seconds` | 8 | Seconds to read what one thing of the Map is linked to; what is not read by then is said |

## Daily reports

| Setting | Default | What it does |
|---|---|---|
| `reports.enabled` | on | Daily reports: "send me the production status every day at 8" in the chat (needs Celery beat and a worker) |
| `reports.max_per_user` | 5 | Reports one person may have at most |
| `reports.catch_up_hours` | 6 | A report whose hour passed while the scheduler was stopped still runs if it is at most this many hours late |

## The LLM

| Setting | Default | What it does |
|---|---|---|
| `llm.base_url` |  | OpenAI-compatible API base: what comes before /chat/completions, e.g. https://llm-gateway.example/v1/openai or http://llm-host:8080/v1 |
| `llm.model` |  | Model name; empty: the first model the server lists |
| `llm.auth` | none | How supagent authenticates to the LLM: none, token (a fixed access token), middleware (a token obtained from the company middleware, renewed before it expires) |
| `llm.token` | *(secret)* | The fixed access token (llm.auth = token) |
| `llm.middleware.token_url` |  | Middleware token endpoint (OAuth2 client credentials: POST grant_type=client_credentials) |
| `llm.middleware.consumer_key` |  | Consumer key (sent with the consumer secret as HTTP Basic) |
| `llm.middleware.consumer_secret` | *(secret)* | Consumer secret |
| `llm.middleware.cert_path` |  | Client certificate file (PEM) for the middleware, if it requires one (mutual TLS) |
| `llm.middleware.key_path` |  | Private key file (PEM) of the client certificate |
| `llm.middleware.scope` |  | OAuth2 scope to ask for (empty: none) |
| `llm.middleware.renew_before` | 60 | Renew the token this many seconds before it expires |
| `llm.ca_bundle` |  | CA file to trust for the middleware and the LLM (empty: the system's CAs) |
| `llm.verify_tls` | on | Check the TLS certificates of the middleware and the LLM |
| `llm.timeout` | 900 | Seconds to wait for one LLM answer |
| `llm.temperature` | 0.2 | Sampling temperature |
| `llm.thinking` | off | Let reasoning models think before each step (slower) |
| `llm.reasoning_effort` |  | Reasoning effort sent to models that always reason (gpt-oss: low, medium, high; empty: the server's default; not sent to a server that refuses it) |
| `llm.extra_headers` |  | More HTTP headers for the LLM calls (JSON object) |

## Grafana

| Setting | Default | What it does |
|---|---|---|
| `grafana.mcp_url` |  | The Grafana MCP server (mcp-grafana run with -t streamable-http), e.g. http://grafana-mcp.internal:8000/mcp; empty: no Grafana. Run it with --disable-write: supagent only reads |
| `grafana.mcp_token` | *(secret)* | The token the MCP server asks of its callers (its --server-auth-token), sent as a bearer token; empty: none |
| `grafana.grafana_token` | *(secret)* | A Grafana service account token sent with each request (the server then uses it, not its own credentials); empty: the server's own |
| `grafana.url` |  | Grafana's address as people open it, for the links of the answers (e.g. https://grafana.example) |
| `grafana.roles` |  | The Superset roles whose users may read Grafana in the chat; empty: everyone who may use the chat (all of them see what the server's credentials see) |
| `grafana.datasource` |  | The UID of the Prometheus or Mimir datasource to ask when a panel does not say its own (a dashboard with a datasource variable); empty: such a panel is said as not read |
| `grafana.cache_seconds` | 60 | Seconds a Grafana answer is kept (its dashboards) |
| `grafana.timeout` | 20 | Seconds a call to the Grafana MCP server may take |
| `grafana.max_dashboards` | 300 | Grafana dashboards read at most |
| `grafana.read_new` | on | A Grafana dashboard listed for the first time is looked at by the chat; off: it waits until someone switches it on (Dashboards: Deactivate all turns this off, Activate all on) |

## Kibana / OpenSearch Dashboards

| Setting | Default | What it does |
|---|---|---|
| `osd.url` |  | OpenSearch Dashboards' address, e.g. https://dashboards.example:5601 (its saved objects API is read, and the links of the answers point there); empty: none |
| `osd.auth` |  | How supagent signs in to OpenSearch Dashboards: empty (none), basic (a user and its password), bearer (a token), header (a token in a header of its own) |
| `osd.user` |  | The user (osd.auth = basic): one that may only read the saved objects |
| `osd.secret` | *(secret)* | Its password or token (osd.auth basic, bearer or header) |
| `osd.header` |  | The header's name (osd.auth = header) |
| `osd.tenant` |  | The tenant whose saved objects are read (the security plugin's multi-tenancy: global, private or a tenant's name, sent as the securitytenant header); empty: the user's default |
| `osd.verify_tls` | on | Check OpenSearch Dashboards' certificate |
| `osd.ca_bundle` |  | A CA file on the server to check its certificate with (a company CA) |
| `osd.roles` |  | The Superset roles whose users may read OpenSearch Dashboards' dashboards in the chat; empty: everyone who may use it |
| `osd.max_objects` | 10000 | Saved objects read at most (dashboards, visualizations, saved searches) |
| `osd.timeout` | 30 | Seconds a call to OpenSearch Dashboards may take |
| `osd.read_new` | on | The same for a dashboard or a visualization of OpenSearch Dashboards (a new visualization of a dashboard that is looked at always is) |

## Answers: where they run, what they may read

| Setting | Default | What it does |
|---|---|---|
| `agent.databases` |  | Databases the chat may read (names or ids); empty: the OpenSearch (osagg) and Prometheus / Mimir (promagg) ones. Superset's database access still applies |
| `agent.osagg_max_scan_rows` | 20000 | OpenSearch: raw documents one query may read when it cannot be computed by OpenSearch itself (the connection's own cap applies if lower); above, it is refused at once with the reason instead of running for minutes. 0: the connection's cap |
| `agent.now` |  | A fixed 'now' (YYYY-MM-DD HH:MM) for demos on old data; empty: the clock |
| `agent.disabled_tools` |  | send_email: no report is sent by e-mail |
| `agent.launcher` | robot | How the chat opens on Superset's pages: robot (a round button at the bottom right of every page) or tab (Chat in Superset's top bar) |
| `agent.executor` | auto | Where questions are answered: celery (Superset's workers), thread (the web server), auto (celery when a worker answers, else thread) |
| `agent.celery_queue` |  | Celery queue of the answers and the learning runs (empty: the default queue); set it when the workers only read named queues (celery worker -Q ...) |
| `agent.queue_keep_days` | 90 | With Celery's queue in Superset's database (broker_url "sqla+..."): delivered messages are deleted after this many days (0: never; Celery itself never deletes them) |

## LLM usage

| Setting | Default | What it does |
|---|---|---|
| `usage.keep_days` | 90 | Days the record of every LLM call is kept (the usage page); 0: kept |

## The daily learning

| Setting | Default | What it does |
|---|---|---|
| `learn.enabled` | on | Learn once a day (at the hour below, on the days below) |
| `learn.hour` | 2 | Daily at this hour (0-23, server time): ONE run per day, not every N hours |
| `learn.days` | mon, tue, wed, thu, fri, sat, sun | Days of the week with a learning run (mon, tue, wed, thu, fri, sat, sun) |
| `learn.user` |  | Superset user the learner reads the data as (empty: the first Admin) |
| `learn.history_days` | 30 | Days the learning's history is kept: the runs (learning, backups, restores, documents) finished before are removed every hour, with the changes they found; the last run of each kind is kept. 0: kept for ever |
| `learn.databases` |  | Database names or ids to learn (empty: every osagg and promagg database) |
| `learn.indices` |  | Only these indices (patterns with *, e.g. batch-jobs*); empty: every index the OpenSearch database lists. An index learned before that the patterns leave out is marked gone |
| `learn.indices_exclude` |  | Never these indices (patterns with *) |
| `learn.one_table_each` | on | Names of the same documents are one table: a family of indices and an alias on all of them, an alias and its index, learned once (under a dataset's name, else the name already learned, else the data stream's, the alias's, the pattern's); an alias on only some indices of a family (a write alias on the newest) is kept with the family's table as a part, never told as a table of its own; a data stream is said to be one (its backing indices, its generations deleted by retention) |
| `learn.metrics` |  | Only these metrics (patterns with *, e.g. node_*, batch_*); empty: every metric. A metric learned before that the patterns leave out is marked gone |
| `learn.metrics_exclude` |  | Never these metrics (patterns with *, e.g. go_*) |
| `learn.step_minutes` | 10 | Minutes one step of the learning may take at most: past them it is stopped, said in the run's log, and the next step starts |
| `learn.max_minutes` | 30 | Stop a learning run after this many minutes (the next run continues) |
| `learn.max_objects` | 300000 | Metrics or indices listed per database at most (0.13.0: was 20,000; the names come first, in one request; their statistics follow, the ones shown on dashboards first) |
| `learn.profile_every_days` | 7 | Refresh the statistics of each metric or index every N days (a rolling cycle: each day only its share; new ones at once). The list of metrics, indices and types is read every run |
| `learn.max_requests_per_minute` | 180 | Requests per minute to each database while learning (one at a time) |
| `learn.request_timeout` | 30 | Seconds before one learning request is given up |
| `learn.stop_after_errors` | 5 | Stop learning a database after this many failures in a row (429, 5xx, timeouts): the backend is busy |
| `learn.profile_hours` | 24 | Window of the value statistics (hours; one hour above 50,000 series) |
| `learn.stats_max_series` | 200000 | No value statistics for metrics with more series than this |
| `learn.series_sample` | 1000 | Series read per metric to learn its labels and their values |
| `learn.sample_docs` | 100000 | Documents sampled per index (per shard) for the field statistics |
| `learn.fields_per_request` | 40 | Field statistics per OpenSearch request (big indices: several requests) |
| `learn.group_rollover` | on | Learn dated or rolled-over indices (logs-2026.09.27, ...-000123) as one family, through its latest member |

## Data dictionary

| Setting | Default | What it does |
|---|---|---|
| `knowledge.apply_background` | on | A save in the Data dictionary answers at once; the catalog applied to the dictionary, the searchable pieces and their vectors follow in the background (seconds) |

## Roles

| Setting | Default | What it does |
|---|---|---|
| `roles.simple` | off | The roles are Admin, Editor and Viewer (0.9.6.6): supagent's AI roles merged into Superset's Admin, Alpha and Gamma, these two renamed Editor and Viewer; Superset's role sync makes Editor and Viewer where it made Alpha and Gamma. Set by superset supagent roles --apply (and --undo), not by hand |
| `roles.viewer_data` | none | The data the Viewer role (AI Viewer) reads: none (give its users their databases' access as Superset does: a role or a group per team) or all (every database and dataset) |

## Backups

| Setting | Default | What it does |
|---|---|---|
| `backup.enabled` | on | Every day, what people wrote is saved in one file (the catalog with the corrections of the map, the documents, the notes, the reports, the descriptions of the data, the settings; no secret): the history to go back to. Restored whole or by part (Settings, Backups; superset supagent restore) |
| `backup.hour` | 1 | The hour of the daily backup (the server's clock, 0-23) |
| `backup.days` |  | The days of the daily backup (mon, tue...); empty: every day |
| `backup.keep` | 14 | Backups kept (the oldest are removed) |
| `backup.keep_days` | 30 | Backups older than this many days are removed too (the newest one is always kept); the files a stopped backup left are removed after a day. 0: by number only |
| `backup.upload_max_mb` | 2048 | Largest backup file that can be brought from elsewhere to be restored (Settings, Restore from a file), in MB |
| `backup.dir` |  | The directory of the server where the backups are written (empty: supagent-backups in Superset's home). With several servers: a directory they share, or the backups are on the server that made them |
| `backup.vectors` | off | The vectors of the search pieces are saved too: several times bigger files, and a full restore needs no embedding (off: they are computed again from the texts) |

## The search

| Setting | Default | What it does |
|---|---|---|
| `search.spelling` | on | Read a searched word that no piece of the knowledge holds (a letter missing, one too many, two swapped, a space inside a word, two words run together) as the known word one edit away; the search says what it read otherwise |
| `search.vector_store` | database | Where the vectors are searched: database (Superset's database, compared in memory: no extension, no service) or qdrant (a Qdrant server) |
| `search.store` | auto | The knowledge store in PostgreSQL (words by BM25 with pg_textsearch, near spellings with pg_trgm, meaning with pgvector, the chats): auto = used once built (superset supagent store rebuild; init builds it when the extensions are there), on, off (the search of 0.5) |
| `search.store_uri` | *(secret)* | PostgreSQL that holds the store (e.g. postgresql://user:pw@host/db); empty: Superset's database |
| `search.store_schema` | supagent_store | Schema of the store (its own: wiped with DROP SCHEMA, left out of a backup with pg_dump --exclude-schema) |
| `search.bm25` | auto | Words ranked by: auto = BM25 of pg_textsearch when installed, else PostgreSQL's full-text search; builtin = PostgreSQL's full-text search |
| `search.chats` | on | The store keeps the chats: each user may search their own (the chat page's search box) |
| `search.chat_days` | 365 | Days of chats the store keeps |
| `search.chat_box_similarity` | 0.72 | The chat's search box: a chat found by meaning only (none of the words typed) when at least this close (cosine; 0.72 suits Qwen3-Embedding-0.6B: lower it for models whose scores are lower); chats with the words are always found |

## Search by meaning

| Setting | Default | What it does |
|---|---|---|
| `embed.model` |  | Embedding model (e.g. bge-m3); empty: search by words only |
| `embed.base_url` |  | Embedding API base (what comes before /embeddings); empty: the LLM's (llm.base_url), with the LLM's authentication (token or middleware) |
| `embed.batch` | 16 | Texts per embedding request |
| `embed.per_run` | 2000 | Pieces embedded per round: a reading goes round after round until its time (embed.max_minutes) is up (0.11.8.3; before: per reading, the next one went on) |
| `embed.max_minutes` | 45 | Minutes a reading of the documents and the search's pieces may take (hourly, after a document is read, the learning's step): its embeddings stop there, the next reading continues |
| `embed.query_instruction` |  | Text put before a question when it is embedded, for models trained with one (Qwen3-Embedding: 'Instruct: Given a question about the data, retrieve the metrics, tables and knowledge that answer it\nQuery:'); empty: the question alone |

## Qdrant

| Setting | Default | What it does |
|---|---|---|
| `qdrant.url` |  | Qdrant server (search.vector_store = qdrant), e.g. http://qdrant-host:6333 |
| `qdrant.api_key` | *(secret)* | Qdrant API key |
| `qdrant.collection` | supagent | Qdrant collection |

## Wiki pages, repositories, documents

| Setting | Default | What it does |
|---|---|---|
| `docs.allowed_domains` |  | Domains documents may be read from (e.g. wiki.company.com); empty: public sites only (no private addresses) |
| `docs.verify_tls` | on | Check the TLS certificate of the sites documents are read from (a document can say otherwise: Documents and sites, Edit); off: the connection is encrypted but the site is not checked |
| `docs.ca_bundle` |  | CA file (PEM, a path on every Superset host) to trust for the documents' sites, e.g. the company's root CA (empty: the system's CAs; a document can give its own) |
| `docs.single_page` | on | Read only the page whose address was added (0.13.0): never the pages under it nor the pages it links to. Off: a document can read a whole site, wiki space or repository |
| `docs.repo_files` | 1000 | Files of a repository read at most, its documentation and its inventories first (0.14.3; with "one page per address" on, which is a rule for wikis and sites only) |
| `docs.max_kb` | 2048 | Largest page or file read (KB) |
| `docs.skip_titles` | \bdeprecated\b | Pages of a wiki or a site whose title matches this pattern (a regular expression, any case; e.g. \bdeprecated\b\|\barchived\b) are not read, nor the pages they lead to (the document's first page always is); empty: every page is read |

## The MCP server inside Superset

| Setting | Default | What it does |
|---|---|---|
| `mcp.user` |  | Superset user the MCP server mode (`superset supagent mcp`, for other agents) acts as; empty: MCP_DEV_USERNAME of superset_config.py |
| `mcp.token` | *(secret)* | The token other agents must send to that server (Authorization: Bearer ...). Without one it only listens on this machine, unless started with --behind-gateway |

## The tools for other programs

| Setting | Default | What it does |
|---|---|---|
| `api.callers` | *(secret)* | Who may call /supagent/api/tools (JSON: a name, its Superset user, the hash of its key); written by `superset supagent api add`. Empty: the address answers 404 |
| `api.at_once` | 2 | Questions of other programs answered at the same time by one web process; the next ones are told to come back (429) |
| `api.seconds` | 50 | Seconds an answer to another program may take: less than the time limit of your web server (gunicorn --timeout) |

## Files and e-mails

| Setting | Default | What it does |
|---|---|---|
| `tools.email_allowed_domains` |  | E-mail domains a report may be sent to (empty: any) |
| `tools.keep_days` | 7 | Days the files of older answers (images, Excel) are kept |

## The chats

| Setting | Default | What it does |
|---|---|---|
| `chats.keep_days` | 0 | Delete the chats nobody used for this many days (0: keep every chat) |
