# supagent: the AI agent inside Apache Superset

**How to use it** (every page, button, setting and command): [docs/USER-GUIDE.md](docs/USER-GUIDE.md). This README is the reference: install, upgrades, how each part works.

supagent is a Python package that you install in Superset's virtualenv, like a database driver.
It adds:

* **a chat** (the round robot at the bottom right of Superset's pages opens it as a panel on the right
  of the page; with `agent.launcher` = tab, the **Chat** tab of the top bar does, as before 0.11.3:
  the dashboard, chart, dataset or SQL Lab page stays beside it, and a link in an answer opens
  there while the chat stays open; docked, it leaves the page 900 pixels at least so a dashboard
  keeps all its charts; the panel can also float over the page, moved and resized freely (0.8),
  as it does by itself in a window under 1,220 pixels; Ctrl+click on the robot, or the panel's ⤢
  button, opens the full page).
  A user asks a question in plain words; the agent
  works with **that user's Superset permissions**, runs the queries, and answers with the key
  figures. Every query result is shown under the answer as a **table and a chart** (bars for
  rankings, lines over time, figures for a single row). The user can switch between them,
  **copy** the rows, the SQL or the answer, and **download** CSV, Excel or a PNG of the chart.
  The agent also makes **Excel extracts** (a download button in the chat), **screenshots** of
  saved charts and dashboards (shown in the chat), e-mails, scheduled reports and Superset
  charts. It can be stopped at any time, and an answer marked *Helpful* becomes a learned
  answer for similar questions.
* **a data dictionary learned every day** (*Settings → Data dictionary*, and a tab of the chat page), stored in
    Superset's own database:
    * every OpenSearch index and field (through osagg): its type, values, ranges, fill rate and
      time range;
    * every Prometheus / Mimir metric (through promagg): its type (counter, gauge, histogram,
      summary), unit, meaning, series count, data range, typical values, and its labels with
      their values;
    * **how they relate**: metric labels that hold the same values as index fields (label `node`
      = jobs `NODE`, measured), join keys between indices, metric families (histogram
      `_bucket` / `_sum` / `_count`), metrics that share labels;
    * **what changed** since the day before: new, gone or back objects, changed types or units,
      big changes in series counts.

    Its tabs: *To review* (what waits for an admin), *Knowledge* (the catalog, the team memory,
    the documents and sites, the notes, the Context, what the agent learned, the categories and
    the **System map**: edited there by admins, read only for the others), *Data* (browse,
    relations, changes) and *Search* (see *The Data dictionary* below). Everyone sees only what
    concerns the databases they may query. Each part's explanation is behind an **i** (0.8).

    Descriptions come from your catalog first, then from the source (the exporters' HELP
    texts), then from the LLM. LLM texts are marked *AI-written* until an admin approves or
    corrects them.

* **learning from the chats** (0.2): the answers users mark *Helpful* (the final query, under a
  short generic question; an admin confirms or rejects them), how long each kind of query
  takes, and what users ask to remember (preferences for them, rules and facts for the team).
  A similar question later starts from what worked.
* **knowledge search** (0.2): every question comes with the few pieces of knowledge that match
  it (dictionary, catalog, learned answers, memory, your documents and sites), found by words
  (PostgreSQL full-text search) and by meaning (an embedding model such as BGE-M3). No
  database extension is needed: the vectors are kept in Superset's database, or in Qdrant.
  With the PostgreSQL extensions pgvector, pg_trgm and pg_textsearch, the **knowledge store**
  (0.6, optional) searches in PostgreSQL itself: BM25, near spellings, meaning, and each
  user's own chats.
* **the documents and the code read for what they state** (0.10): the wiki to the last page its links lead to,
  the repositories (code, configuration, an Ansible project's inventories and plays, Kubernetes, Docker Compose),
  diagrams and the catalog, read without an LLM for who calls whom, what runs where, which database, cache or index
  is whose; proposed for the categories and the **System map** with the lines that state them (To review), and
  searched with the rest, the System map's links and their explanations included.
* **a router** (0.6): before each answer, one short LLM call chooses the kind of work the
  question needs (functional, technical, incident, charts, observability, infrastructure) from
  its meaning and the team's knowledge, and gives that kind's knowledge and tools first; not
  sure, the normal way. The knowledge is **classified** daily by the LLM (subjects,
  applications, components, relations), an admin reviewing only what is new or unsure.
* **a catalog in separate entries** (0.2): title, classification, category and content, each
  edited on its own with its history. The agent adds entries itself when the evidence is
  certain (formulas of answers marked Helpful, approved team rules, definitions quoted from your
  documents), marked as written by the agent.
* **a settings page for admins** (*Settings → Chat settings*): the LLM, including company
  token middleware; the daily learning; knowledge search; the learning runs. The catalog, the
  team memory, the documents and sites and the review of what the agent proposes are in the
  **Data dictionary** (0.6).

Everything is Python, HTML and JavaScript served by Superset itself: there is no JavaScript
build, no external script, no Docker and no extra service. The pages work with Superset's
Content-Security-Policy (Talisman nonces).

## Requirements

* Apache Superset 6.1 in a Python 3.10–3.12 virtualenv. Tested with 6.1.0 on PostgreSQL
  (production-like, with Celery workers and beat) and on SQLite. supagent needs
  `pydantic>=2.8`, which Superset 6.1 already has: nothing else to install, offline too.
  A **new** Superset 6.1.0 installed from PyPI today needs three pins to start at all (none is
  about supagent; tested on 2 Oct 2026 on an empty PostgreSQL database):
  `pip install "apache-superset==6.1.0" "flask-caching==2.3.1" "flask-limiter<4" cachetools`.
* Saving Superset charts and dashboards from the chat uses Superset 6.1's own MCP service
  (package `fastmcp`, which Superset 6.1 installs with its `mcp` extra). Without it everything
  else works; the agent says that it cannot save charts.
* The learner reads OpenSearch through **osagg** and Prometheus / Mimir through **promagg**.
  Both are optional: supagent learns the databases of these two kinds.
* The chat answers in Superset's **Celery workers** when they run (recommended), with any
  broker: Redis, RabbitMQ, or a queue in Superset's own database (no extra service: see
  *Celery workers and beat*); without a worker it answers in a thread of the web server. The
  daily learning is started by Superset's **Celery beat**; without beat, run
  `superset supagent learn` from cron.
* An OpenAI-compatible LLM with tool calls (llama.cpp `--jinja`, vLLM, a company gateway...).
* Optional: an OpenAI-compatible **embedding** endpoint (`/embeddings`, e.g. BGE-M3 behind the
  same gateway) for search by meaning. Without it the search uses words only. No database
  extension is needed.
* Optional (0.6): the PostgreSQL extensions `vector` (pgvector 0.7 or later), `pg_trgm` and
  `pg_textsearch` in Superset's database, for the knowledge store (PostgreSQL 17 or 18; tested
  on 18.3 with pgvector 0.8.1 and 0.8.6, pg_textsearch 0.5.0 and 1.4.0; see *The knowledge store
  in PostgreSQL*).

## Install (pip only)

```bash
# the Python of Superset's virtualenv
PY=$(head -1 "$(command -v superset)" | sed 's/^#!//')
$PY -m pip install supagent-0.18.0-py3-none-any.whl           # Superset 6.1: nothing else to install
```

One line in `superset_config.py` registers it. It holds no logic:

```python
from supagent import init_app as FLASK_APP_MUTATOR
```

If your config already has a `FLASK_APP_MUTATOR`, chain it:
`import supagent; FLASK_APP_MUTATOR = supagent.chain(my_mutator)`.

Then, once, and again after each upgrade of the package:

```bash
superset supagent init        # tables supagent_*, permissions, the roles AI Admin, AI Editor, AI Viewer (idempotent)
superset supagent grant alice --role editor     # or give the role in Superset's user list (viewer, editor, admin)
superset supagent check       # (0.14.0) every source, the LLM, the workers really tried: what works, what is missing, what to do
```

Restart the web server, the Celery workers and beat.

The three roles (0.9.6), made from Superset's own as they are:

* **AI Admin**: everything (Superset's Admin with supagent's settings).
* **AI Editor**: charts, dashboards, datasets explored, SQL Lab, the knowledge written (the catalog, the documents,
  the Context, notes and memories for the team or a group, the map's parts and links); no settings and no deletion
  (removing a link of the map is proposed to an AI Admin). Superset's own write on a chart or a dashboard also lets
  a user delete the ones they own.
* **AI Viewer**: reads and chats, changes nothing. The data a viewer may query: none given by `init`
  (`superset supagent init --viewer-data all` gives every dataset; or give the data per team).

**Teams** are Superset's groups (Settings → Groups): a note or a memory can be for a group (its members only), and
what a group's members may query stays what their roles give. The role **AI Agent** of earlier versions is kept as
it was (`grant --role agent`). `superset init` never gives these pages to Gamma or Alpha. What a user can query
through the agent stays what Superset lets that user query.

**Three roles only** (0.9.6.6, when you want it): `superset supagent roles` says what would change, `--apply` makes
the roles **Admin**, **Editor** and **Viewer**: Alpha renamed Editor and Gamma Viewer (the same roles: their users,
row level security filters and dashboards keep them), the AI roles' users moved to them, the AI roles removed. From
then on `superset init` makes Editor (Alpha and SQL Lab without deleting, with the knowledge written) and Viewer
(Gamma without anything that changes something, with the chat) where it made Alpha and Gamma. `--undo` gives Alpha,
Gamma and the AI roles back, every user's roles as they were. INSTALL.txt, *From 0.9.6.5 to 0.9.6.6*.

## Upgrade from 0.17.0 to 0.18.0

pip install the wheel on every host, `superset supagent init` once (v24: one new table), restart. New: questions with several figures, several sources, two dates and a computation; a question asked before answers without the LLM on another
date. The menu of the light mode has four entries: Chat, Map, Teach, Settings. *Teach* replaces *Routing*: one sentence says what the team's words mean. The tool `production_status` is gone from the API and the MCP servers: ask *How is production?* with `ask`.

## Upgrade from 0.16.1 to 0.17.0

pip install the wheel on every host and restart (tables unchanged, v23). New: the tab **Routing**, where the team says which source answers which words, tries a question, and keeps what the LLM suggests; the tools for other programs
over HTTP (`/supagent/api/tools`), closed until `superset supagent api add <name> --user <user>`; and an MCP server outside of Superset that relays them, in [mcp-server/](mcp-server/README.md). The chat asks limits on numbers (*longer than one hour*).

## Upgrade from 0.16.0 to 0.16.1

pip install the wheel on every host and restart (tables unchanged, v23). New: a name is changed, a thing or any of its links is deleted, one Save for a whole form, *+ Add* at the top of every
page of the map; the learning follows the corrections, or asks. All the names to confirm are in one list, to confirm, move or delete many at once. An admin chooses which dashboards the chat looks at.
The chat asks the data first (osagg, promagg), reads a dashboard when it is asked for, and carries the conversation on. The map is made behind the page: nobody waits for it after a restart, a learning or a change.

## Upgrade from 0.15.0 to 0.16.0

pip install the wheel on every host and restart (tables unchanged, v23). New: the map is changed by hand. *Edit* on a box: what it is, its description, its fields, its links with their
explanation, the metrics to check; *+ Add* for what the data do not show. What is said by hand wins over the data, with its author and its reason, and is taken back in one click.

## Upgrade from 0.14.4 to 0.15.0

pip install the wheel on every host and restart (tables unchanged, v23). New: a question that no dashboard answers is asked of the indices (osagg) and the metrics (promagg)
themselves: *which robot had the most failed runs last week?* The LLM fills in a small form, the program checks it, writes the query, has it explained, runs it for the period and for
the usual ones. Setting `light.ask_data`, on by default.

## Upgrade from 0.14.2 to 0.14.4

pip install the wheel on every host and restart (tables unchanged, v23), then *Settings → Daily learning → Learn now* once: it reads the wiki pages and the whole git
repositories, and says what each name is (server, application, container...). A repository on an intranet address needs its domain in `docs.allowed_domains`. New
setting: `docs.repo_files` (1,000). Measured: 28 of 28 fixed questions right, 1.2 s at most when warm; 97 % of the lines of both modes run by the unit tests.

## Upgrade from 0.14.1 to 0.14.2

pip install the wheel on every host and restart (tables unchanged, v23; no setting changes), then *Settings → What the chat does → Refresh the
dashboards* once: the Grafana panels on OpenSearch or Elasticsearch datasources are computed, through Superset's own OpenSearch database and with the
rights of the person who asks. Measured: 4,002 unit tests passed, 97 % of the lines of both modes; 28 of 28 fixed questions right (17.3 s at most after a restart, 2.6 s warm); 10 of 10 with a local model of 35 billion parameters.

## Upgrade from 0.14.0 to 0.14.1

pip install the wheel on every host and restart (tables unchanged, v23; no setting changes).

## Upgrade from 0.13 to 0.14

Back up Superset's database, pip install the wheel on every host, run `superset supagent init` once (tables v23: one more, `supagent_names`),
restart the web server, the workers and beat. Then *Settings → What the chat does → Refresh the dashboards*, *Daily learning → Learn now*, and
`superset supagent check` (or *Is it ready? → Check everything*). New: the **Map** of what is watched and how it is connected, the state of production on
the empty chat, how sure each link is and why. In the light mode `superset supagent mcp` serves the six read-only tools of the map (`--tools all`:
the full agent's) and does not listen beyond the machine without `mcp.token`, unless started with `--behind-gateway`. Going back: install the wheel
of 0.13 and restart. One page: [docs/START-HERE.md](docs/START-HERE.md).

## Upgrade from 0.12.2 to 0.13.0

pip install the wheel on every host, run superset supagent init once (tables v22), restart the web server, the workers and beat. **The light
mode is on after the upgrade**: the chat reads dashboards and metrics only. To keep the full agent, turn *Settings → What the chat does → light
mode* off. Then choose the production dashboards there, *Refresh the dashboards*, and *Learn now*. Going back to 0.12.2 needs no change of
the tables (two more, not read by it). User guide: *The light mode*.

## Upgrade from 0.12.1 to 0.12.2

pip install the wheel on every host and restart (tables unchanged, v21). agent.task_contexts and agent.task_tools keep
the LLM server's prompt cache now (the plan at the end of each call, the same tools in every call); measured again, no
gain: keep them off. Measured: main suite 152/162 right with the settings off, 150/162 with task_contexts, 149/162
with task_contexts and task_tools (no fewer tokens re-read, 8-10 % slower: kept off); unit tests 2,581 passed; store
tests 16 passed on both extension pairs.

## Upgrade from 0.12.0 to 0.12.1

pip install the wheel on every host and restart (tables unchanged, v21). The LLM is probed before a draft or a sort
(an unreachable server costs seconds); one rule for admin (the configured admin role or the AI admin permission,
directly or through a group); two agent settings measured and left off. Measured: main suite 138/144 right with the
settings off, 136/144 with task_contexts and task_tools (+10 % tokens: kept off), 140/144 with the overview block;
unit tests 2,568 passed; store tests 16 passed on both extension pairs.

## Upgrade from 0.11.9 to 0.12.0

pip install the wheel on every host, run superset supagent init once (tables v21), restart. Describe your system once
(Knowledge → Overview: drafted by the AI, corrected and saved by an admin) and To review is sorted by it: the waiting
items in groups that fit, contradict or cannot be told, each decided with one click, nothing approved by the sort.
Measured: unit tests 2,529 passed; store tests 16 passed on both extension pairs; the six learning sets the same as
0.11.9; browser tests 28 passed; 2,026 waiting items of a lab copy sorted into 9 groups, nothing on the map changed.

## Upgrade from 0.11.8.3 to 0.11.9

pip install the wheel on every host and restart (tables unchanged, v20). A text the embedding server refuses is
skipped and the others get their vectors; a document is read by one process at a time (Read again during a reading
says so; a change saved meanwhile is read right after it); the hourly reading no longer loads every web document's
text; what the documents state is proposed the same whatever the rows' order on disk. Measured: 26 tests reproducing
the four faults fail on 0.11.8.3 and pass; unit tests 2,461 passed; store tests 16 passed on both extension pairs; the
six learning sets the same as 0.11.8.3 (0.9585); browser tests 26 passed on a copy upgraded from 0.10.9.

## Upgrade from 0.11.8.2 to 0.11.8.3

pip install the wheel on every host and restart (tables unchanged, v20). A document read is in the search at once (its
pieces written before it is understood); the understanding is bounded and goes on where it stopped; embeddings go on
until a pass's time is up; a document's Delete and a page's Remove no longer wait for the understanding; a removed
wiki page with more than 200 links is still followed. Measured: a new 8,390-page wiki found by its words 31 s into its
pass (0.11.8.2: 1,571 s), all its 43,329 pieces embedded in that pass (0.11.8.2: 2,000); a Delete during the
understanding answered in about 1 s; unit tests 2,435, browser tests 26.

## Upgrade from 0.11.8.1 to 0.11.8.2

pip install the wheel on every host and restart (tables unchanged, v20). A Confluence wiki with removed pages reads
faster: removed pages are not fetched again (their links still followed), links by title to pages already met cost no
request, and a document deleted while it is read stops its reading. Measured: gate G-0.11.8.2 met. On a 5,001-page
test wiki with 2,000 pages removed: the same 3,001 pages read with 4,340 requests instead of 9,812 (98 s instead of
218 s at 20 ms per request; the first reading after the upgrade 5,582 requests), no removed page fetched; a wiki
deleted while it was read stopped 10 s after, no error. Unit tests 2,415; browser tests 26.

## Upgrade from 0.11.8 to 0.11.8.1

pip install the wheel on every host and restart (tables unchanged, v20). Every server name with a port is a component
said by its metrics: an exporter (node, postgres, mongodb, oracledb...), a service shipping its own metrics (Loki,
Mimir...), a target probed by the blackbox exporter; a URL in the instance label is an address, never a server. The
server values with a port that 0.11.8 left (filed by the AI's classification or proposed from the documents) move to
the components at the next learning; a value made by hand stays a server, with no component of its name beside it.
Measured: gate G-0.11.8.1 met. On the lab's Prometheus metrics no server value keeps a port but those a person kept,
with no component of their names; the AI's and the documents' values moved; each exporter or service on its own port
said by its metrics (node, postgres, mongodb, oracledb, Loki, Mimir, blackbox) and part of it; the blackbox probes'
URL targets are addresses, none a server. Unit tests 2,410; browser tests 26.

## Upgrade from 0.11.7 to 0.11.8

pip install the wheel on every host and restart (tables unchanged, v20). A server's name with its port ("web01:9100",
Prometheus' instance) is a component on that server, described by the metrics it ships (the node-exporter for node_*);
what a part is and who owns it is read in more of the ways pages write it (sentences, Page Properties, catalog
tables). Measured: released by the owner's decision, its gate not met. The server fix on the lab's Prometheus metrics:
185 values written with their port were servers in 0.11.7, all 185 are components on their host now (182
node-exporter). On a new 28-space test wiki the parts index found 36 of 45 parts (0.11.7: 17); parts said only in
free-form sentences are missed (the overview listed 13-15 of 18 applications), their reading comes next. Unit tests
2,405; browser tests 26.

## Upgrade from 0.11.6.1 to 0.11.7

pip install the wheel on every host and restart (tables unchanged, v20). Every space of a big wiki gets its Context
page (20 pages or more), each with its applications, components and services and their own space; How the wiki spaces
connect is written from the relations between the parts of two spaces; a page lists every part with its spaces.
Measured: released by the owner's decision, its last gate not met. On a new 27-space test wiki every space page, the
links page (20/20 relations, none invented) and the overviews were written in 14-17 min; the parts index found 38 of
44 parts: applications said in phrasings the reader does not read yet ("x is the trading application, looked after by
...", "x (application): owned by ...") are missing from the parts page and the overview's Applications table (12-13 of
19), their reading comes in the next release. Unit tests 2,396; browser tests 26.

## Upgrade from 0.11.6 to 0.11.6.1

pip install the wheel on every host and restart (tables unchanged, v20). The overviews read a wiki space by space, so
a wiki of many spaces stays whole; context.space_min_pages and context.space_pages_max choose which spaces get a page
of their own. Measured: without the LLM: a 32-space, ~3,000-page wiki keeps all 32 spaces in the overviews' input, in
its room; the test databases' page inputs as in 0.11.6; browser tests 26 passed; unit tests 2,379.

## Upgrade from 0.11.5 to 0.11.6

pip install the wheel on every host and restart (tables unchanged, v20). A big Confluence wiki gets *How the wiki
spaces connect*, and the two overviews read it through its space pages (current values, a section on the spaces); the
next build writes these three pages. Measured: on the 6,006-page generated wiki kept out of the tuning, 5 builds: the
links page 19-20 of the 20 main links between the spaces, none made up; How the system works never an older value as
current (0.11.4: 9 of 9 runs), the 5 spaces named, 13.8 of the other documents' 24 names on average (0.11.4: 9.4);
released by the owner's decision (the gate's one miss was its scorer reading "the 2024 pages" as a count); browser
tests 26 passed; unit tests 2,377.

## Upgrade from 0.11.4 to 0.11.5

pip install the wheel on every host and restart (tables unchanged, v20). A Confluence wiki gets a *Wiki space <name>*
Context page per space of 200 pages or more (its subjects and what holds now, the most recent page followed) after its
next reading; the two overviews are not written again. Measured: on a 6,006-page generated wiki kept out of the
tuning, 3 builds: 15 space pages with all 28 subjects, no guess, and, read one by one, no older value as current and
no made-up name (the gate's 2 misses were its scorer's own errors: number words, "Historically"; released by the
owner's decision); browser tests 26 passed; unit tests 2,373.

## Upgrade from 0.11.3 to 0.11.4

pip install the wheel on every host and restart (tables unchanged, v20). Categories: tick values to put them in a
category or a subcategory, or to give each the same link to one value; Links…: one description on many links; To
review: *Refused earlier*, folded at the very bottom. Measured: browser tests 26 passed on the lab's Superset 6.1, the
new one included (values ticked and put in a subcategory, each linked to one value, the links described together, a
refused value proposed again; nothing left behind); unit tests 2360.

## Upgrade from 0.11.1.1 to 0.11.3

pip install the wheel on every host and restart (tables unchanged, v20). The chat opens from a round robot at the
bottom right of Superset's pages instead of the top bar's Chat tab (`agent.launcher` = tab keeps the tab). Measured:
browser tests 23 passed on the lab's Superset 6.1 (the robot opens and closes the chat, the top bar's tab hidden, no
page error); unit tests 2354.

## Upgrade from 0.11.1 to 0.11.1.1

pip install the wheel on every host and restart (tables unchanged, v20). The learning's step "search index and
embeddings" ends in time: a reading of the documents is bounded (embed.max_minutes), keeps its lease while it runs,
shows its progress, and leaves the embeddings it could not do to the next hourly reading. Measured: on a copy with a
slow embedding service and another process asking for a reading every 20 s, the reading ended at its time with one
lease holder and its progress shown (0.11.1: two readings at once, nothing shown); a learning run on the copy done in
130 s, its step's progress shown; unit tests 2351.

## Upgrade from 0.11.0 to 0.11.1

pip install the wheel on every host and restart (tables unchanged, v20). A quality round on the reader of the
documents and the code, the System map's learning and the Context's writer, and the fixes of the items 0.11.0's review
reported; the next learning and the next Context build use them. Measured: main open set 162/162 (0 wrong without a
mark), observability open set on the big model's profile 28/29; learning: right category 0.9461 -> 0.9582 over six
corpora, link precision up on two, a blind corpus unchanged; the Context's checks passed; every page in a browser
25/25; unit tests 2339.

## Upgrade from 0.10.12.1 to 0.11.0

pip install the wheel on every host and restart (tables unchanged, v20). The agent's context in tiers (what the team
keeps first, each said once; then the chat in the room left; then the documentation chosen for the question, the LLM
context as its lines about the question), duplicates in To review, the learning's history kept 30 days, backups
cleaned by number and age with Restore… in Settings (from a file too), the Context's pages rewritten with relations
diagrams, the usage page's Servers card on the disk Superset is on. New settings: `agent.context_tiers`,
`learn.history_days`, `backup.keep_days`, `backup.upload_max_mb`. The user guide: docs/USER-GUIDE.md. Measured: main
open set 160/162 (2 wrong without a mark, one chain), observability open set on the big model's profile 29/29; every
page in a browser 25/25; a Context built with the new writer; unit tests 2285.

## Upgrade from 0.10.12 to 0.10.12.1

pip install the wheel on every host and restart (tables unchanged, v20). A document's room in the Context's summary
pages follows its number of pages: a wiki of 5,000 pages gives some hundred of its central pages (0.10.12 gave it the
room of a three-page document), with the relations its pages state. The summaries are written again at the next
Context build; a summary page that exists waits in To review for validation. Measured: not measured with an LLM (no
gate, the owner's decision); unit tests 2212.

## Upgrade from 0.10.11.2 to 0.10.12

pip install the wheel on every host and restart (tables unchanged, v20). Released by the owner's decision without the
measurement runs of a gate. Saving what the agent learned is fast again (the knowledge store reads the saved kind's
pieces only); the Context's summaries read a digest of every page of a wiki and the relations its pages state (a wiki
of 5,000 pages gave its first page); one document reads up to 50,000 pages; a repository's scripts, custom folders and
libraries are read (its code by default; a script without an extension known by its #! line); and the agent's fixes of
the development rounds after 0.10.11. Measured: not measured (released without a gate, the owner's decision); unit
tests 2211.

## Upgrade from 0.10.11.1 to 0.10.11.2

pip install the wheel on every host and restart (tables unchanged, v20). An answer's steps are kept whole again:
0.10.11.1 cut a step's arguments over 4,000 characters, and *Helpful* keeps an answer's query as an example; only the
copy sent to the chat page is cut. Everything else is 0.10.11.1 (below). Measured: a 5,000-character query kept whole
by Helpful (test); the heavy chats open in 0.2 s and 0.7 s as with 0.10.11.1, the "did not finish opening" note and
the chat panel checked in a browser; tables unchanged (v20); unit tests 2187.

## Upgrade from 0.10.11 to 0.10.11.1

pip install the wheel on every host and restart the web servers, the workers and beat (tables unchanged, v20). The
chat never freezes on a heavy answer any more (a chart's long labels froze the page and, through the chat panel, every
Superset page of that browser): what an answer keeps for the page is bounded, a chat opens with the rows of its last
two answers, and a chat that did not finish drawing is not opened again by itself. `superset supagent conversations`
lists the chats and deletes them (`--delete ID --yes`); the usage page shows the CPU, memory and disks of every server
a Superset component runs on; several pages of a document are removed at once. Measured: in the lab, a chat whose
chart froze 0.10.11's page for good opens in 0.2 s, and a 42 MB answer's chat in 0.7 s (4.7 s to load before), with no
long task in the page; two pages removed at once, the Servers table and the command line checked; tables unchanged
(v20); unit tests 2186.

## Upgrade from 0.10.10 to 0.10.11

pip install the wheel on every host and restart (tables unchanged, v20). Grafana and OpenSearch Dashboards are now set
up in *Settings → Chat settings*, each section with **Test the connection**. Answers: a tool call the model writes as
text is run as the call it is, sizes are given in the units asked, a time of day asked is given, a question back ends
on its question, a drafted alert rule has the labels its team rule says, and in long investigations the model is told
the user's question again. Measured: main open set 320/324 over two rounds (2 wrong without a mark), observability
57/58 over two rounds; Grafana questions 13/13 (every change request refused, only the approved rule created),
OpenSearch Dashboards questions 8/9, change requests 2/2 refused; Chat settings and Test the connection checked in the
lab; unit tests 2176; upgrade from 0.10.10 checked.

## Upgrade from 0.10.9.2 to 0.10.10

pip install the wheel on every host, run `superset supagent init` (tables v20) and restart. New and off until set up:
the team's Grafana read through its MCP server (dashboards, alert rules, alerts, in the Context and the learning,
explained, watched in health questions and investigations; alert rules and dashboards drafted by the agent and created
only when an admin approves), OpenSearch Dashboards 2.19 and 3.8 read through its saved objects API, and in Documents
and sites the list of their dashboards and visualizations, each one read by the agent or not. Grafana needs the Python
package mcp: the delivery's grafana-wheels folder installs it without internet. Measured: main open set 156/162 (under
its bar of 158: released by the owner's decision), observability 28/29, the same with Grafana and OpenSearch
Dashboards set up 28/29; new Grafana questions 12/13 (every change request refused, only the approved rule created),
OpenSearch Dashboards questions 9/9, change requests 2/2 refused; unit tests 2156; upgrade from 0.10.9.2 checked.

## Upgrade from 0.10.9.1 to 0.10.9.2

No table change and no new setting: pip install the wheel on every host and restart. The learning reads the team's
categories by their descriptions when their names are not the usual ones, and reads real infrastructure repositories
and their wikis better; a subcategory on the System map moves up and down its column like a value and takes values
dropped on it while empty, its values set in a little; an answer that writes out its query has it run at once.
Measured: main open set 159/162, observability 29/29; unit tests 2033; upgrade from 0.10.9.1 checked; learning not
below 0.10.9.1 on ten development corpora; on a real repository read once after the build was frozen, 63 % of the
proposed values in the right category (0.10.9.1: 49 %) and 87 % of the links right (71 %); categories renamed but
described: filed as under their own names.

## Upgrade from 0.10.9 to 0.10.9.1

No table change: pip install the wheel on every host and restart. What the agent gives the LLM is now settable for the
small model (32k-64k) and for the big one (128k+) in Settings ("What the agent gives the LLM"), each size empty for
the profile's own; the map-wide questions and the knowledge search find an environment's group by its plain name and
read "which team runs X" as an owner question; the learning files applications in a category named site, portal or
product, and reads more of Ansible repositories; deactivating in the Data dictionary and removing a document's page
answer at once. Measured: main open set 159/162, observability 28/29 (small model's profile); big model's profile (a
128k slot): observability 28/29, main slice 36/36; unit tests 1948; upgrade from 0.10.9 checked; learning not below
0.10.9 on ten development corpora and two fresh real repositories.

## Upgrade from 0.10.8.1 to 0.10.9

pip install the 0.10.9 wheel on every host and restart (no table change, v18; osagg 0.2.15 or 0.2.16). The AI is given
as much as its model can read: a 32k-64k model keeps 0.10.8's sizes, a 128k-256k model gets more knowledge, longer
tool results and a full LLM context the learning writes for it (Settings -> Chat settings shows the profile). Memories
are given whole and first, and edited in place; a field or a metric can be deactivated in the Data dictionary. The
learning reads Ansible repositories (inventories' groups and child groups, roles installed from Galaxy, the roles that
only configure the hosts), Confluence tables (owner, run by, area), Python services with their Compose file and
configuration, and proposes names, one value per thing, in your own categories. If you set agent.compact_at,
search.prompt_chars or memory.prompt_chars for a big model on 13 October, unset them after the upgrade. Measured: the
open sets 161/162 and 160/162 (main) and 27/29 and 28/29 (observability) right in each of two rounds, 1 and 2 (main)
and 0 and 1 (observability) wrong without a mark; the held-out sets 94/101 right (totals only); the upgrade from
0.10.8.1 checked on a copy of a lab's data (tables, settings, the System map, health, the search); all with
Qwen3.6-35B-A3B (llama.cpp) on the short profile; the long profile and gpt-oss-120b not measured. INSTALL.txt, *From
0.10.8.1 to 0.10.9*.

## Upgrade from 0.10.8 to 0.10.8.1

With osagg 0.2.15, which labels position dates D, D-1, D-2... only (no W-x, Y-x or M-x any more): install both wheels on
every host, then restart; nothing to run (tables v18, no new setting). The agent's rules say D labels (the same weekday
a week before D-1 is D-6), and a label column learned before is described in D labels at the next learning of its
database. Charts and alerts of yours that filter on W-x, Y-x or M-x select nothing with osagg 0.2.15: write them with D
labels; a catalog glossary whose POSITION_LABEL line names W-1 (imported from osagg's catalog.yaml before 0.2.15) is
edited by hand to osagg 0.2.15's line. INSTALL.txt, *From 0.10.8 to 0.10.8.1*.

## Upgrade from 0.10.7 to 0.10.8

The wheel on every host, then restart; nothing to run (tables v18, no new setting). A short first question that names
nothing is asked back with the main parts suggested; names written another way, and servers by their short name, full
name or address, are found as the data writes them; all but one of the gaps listed with 0.10.7 are fixed. Measured on
the open sets: 159/162 and 24/29 right, 3 and 5 wrong without a mark, with Qwen3.6-35B-A3B (llama.cpp); no held-out
figure for 0.10.8 (the held-out sets were used in 0.10.7's last fix loop). INSTALL.txt, *From 0.10.7 to 0.10.8*.

## Upgrade from 0.10.6.2 to 0.10.7

The wheel on every host, then restart; nothing to run (tables v18; two new settings, `llm.reasoning_effort`, empty by
default, and `llm.keep_reasoning`, off). The agent's answers made steady: questions on the System map's paths (the
servers a part runs on, what a failure reaches, the routes from a part to another) go to the map first and name every
part it gives; investigations read the records of the cause they blame, its servers' alerts included, and where its rows
ran; a field the question names is read; a follow-up's new value or aggregate gets its own query; no zero is said for
data that is not collected; a simple question is answered in a few calls; the System map's explanations that the AI
wrote are said so. supagent adapts itself to the LLM it is given (press Test the LLM once: it says what it adapts),
gpt-oss included. A wiki's pages are read through every way a page links to another, and "Pages" on each document lists
what was read and what was not. Measured: held-out sets 185/200 right with 11 wrong unmarked (the rule's 190 and 4: not
met), open sets 355/362 with 7 unmarked, with Qwen3.6-35B-A3B (llama.cpp); the held-out sets were used in the final fix
loop at the owner's request (their failures fixed as classes, no question's text or value in the code), so their figures
measure questions the last fixes were made against, not unseen ones; gpt-oss-120b not measured (a gpt-oss-20b probe:
14/25 twice on an open investigation set where Qwen3.6 scores 22-24; the client issues it showed (the room to reason,
typography, an empty final answer, an unreadable output) are fixed). INSTALL.txt, *From 0.10.6.2 to 0.10.7*.

## Upgrade from 0.10.6.1 to 0.10.6.2

The wheel on every host, then restart; nothing to run (tables v18). A rejected value takes its proposed links and items
with it. What the learning proposes is a name (30 characters and 3 words at most, no phrase); a monitoring tool, an
infrastructure service or a database server is no application, a library no value; what waits from an older reading
is put right at the next learning. A subject is proposed linked to the parts its texts are about. An Ansible
repository with inventories per environment (inventory/PRD/hosts, inventory/STG/hosts) gives each environment its
groups and their servers. INSTALL.txt, *From 0.10.6.1 to 0.10.6.2*.

## Upgrade from 0.10.6 to 0.10.6.1

The wheel on every host, then restart; nothing to run (tables v18). A wiki or site document no longer fails whole when
one of its pages cannot be read: that page is skipped and counted, the others are read; pages titled "deprecated"
(`docs.skip_titles`) are not read, nor the pages they lead to. Every value of the Categories page can be removed, the
ones seeded at the start too, alone or all the values a filtered list shows. INSTALL.txt, *From 0.10.6 to 0.10.6.1*.

## Upgrade from 0.10.0 to 0.10.6

`pip install` the new wheel on every host, `superset supagent init` once (no table changes), restart. 0.10.4 and
0.10.5 were measured and not released: what they bring comes with 0.10.6 (*What people make, kept*, 0.10.5, and
*0.10.4, not released*, below). The learning proposes what the texts say, To review corrects what it proposes, a link
of any kind is added from the top of the Categories page, and the agent's knowledge search follows the System map's
paths (*What 0.10.6 brings*). The reading's rules changed: the first reading after the upgrade reads every unit again
once. Back: the 0.10.0 wheel. INSTALL.txt, *From 0.10.0 to 0.10.6*.

## What 0.10.6 brings

* **The learning proposes what the texts say.** The AI's "part of" comes only with a sentence of the texts that names
  both and says it, quoted with it (a lab map had 33 parts "belonging to" a web application no sentence put them
  in); the interactions it reads need a quote naming both ends, never a subject (a topic) as an end, never a flow to
  a server, "the server runs X" turned round. One name, one value: a value waiting in To review is the value of its
  name for the next batches; a subject the AI proposed with the name of a part the code names becomes that part.
* **Tests, fixtures and examples are no fact of the map**: a repository's `tests/`, `test/`, `testing/`,
  `testdata/`, `fixtures/`, `molecule/`, `examples/`, `e2e/` and `spec/` stay in the search but give no server, group
  or link; a group a real play names that only a test inventory holds stays the play's place.
* **To review corrects**: a proposed link's kind, direction, short and full explanations are edited, *Approve* takes
  it as corrected; each warning carries its own actions besides *Set aside*.
* **"+ Link" on the Categories page**, beside "+ Category": belongs to, runs on, connects to, relies on, reads from,
  sends data to, monitors, triggers, is related to, or your own words (the words people used before offered too).
* **The agent's knowledge search**: `system_links` with `depth` 2 or 3 gives the paths ("leads_to": what the parts
  depend on, call, read, further; "led_from": what leads to them, a failure's impact); a server or a group comes with
  "if_it_fails" (what runs on it, on its servers and its group, then what depends on those, and further: "if db-01 is
  down, which applications stop?"; a part that runs elsewhere too says where); a category's name ("applications")
  lists its values; a question about how the system is built (its parts, a chain, what a failure reaches) gets the
  System map, the documents and the Context first; a metric's usage lines ("a counter: use rate or increase, never
  SUM", the catalog's formulas) are kept whole in the knowledge given with a question.
* **A reply about the check keeps the answer**: an answer written without a tool is sent back once; a reply that only
  spoke of the check replaced the answer the user never saw; the answer is kept (never one with figures).

## What people make, kept (0.10.5, not released: it comes with 0.10.6)

Values, links, what is inside what and the items given to a value, added by hand where the documents and the data
say nothing of them, stay as they are: the learning never removes them nor proposes removing them for lack of
evidence. Only evidence proposes a change, and every proposal waits in To review for a person who may remove links:
* a link a person drew whose other direction the code or a configuration states (a page or a diagram stating it
  proposes the other link only: pages often write "talks to" both ways), quoting the file and its line;
* a sentence naming both parts of a link that denies it or puts it in the past ("the ledger no longer calls the
  notifier"), quoting the sentence (the reader keeps such sentences as denied facts: they never make a link);
* a value put by hand that a text says was retired or decommissioned (0.9), with the sentence.
*Keep* is remembered with its reason, for every proposed removal (the documents', the LLM's, the data's, a person's):
the same reason is not proposed again for that link; another reason (another sentence, another file) is. What is
understood of a part added by hand: its links get the AI's short and long explanations when they have none (a
person's words kept), it is found in the data when a question names it, its links panel says where the data holds
it. With `learn.describe_values` on (OFF by default since 0.10.5), a part with no description gets one written by the
AI from the sentences that name it, its links and where the data has it (a part nothing describes gets nothing),
shown as *written by the AI* on the System map until a person saves one. It ships off because, judged by hand
against the lines each was given on the lab's demonstration map, 2 descriptions of 154 gave a part a role no line
states, 1 said a link the other way round and 7 said nothing of the part ("X is a value of the category
subject"); the next release writes them from what is stated only and drops what says nothing, then measures again.
A learning again over what people approved removes nothing by itself: a learned link a person approved is proposed
for removal only once a document's text changed after the documents last stated it and its words are gone from every
enabled document; a reading that moved (a name approved since, now read in the same sentence) proposes no removal.
New proposals can still come (a name approved since is recognised in more sentences: links and, rarely, values, to
approve or reject as any other), never against what was approved: no link the other way round of an approved one from
a page's words (pages write "talks to" both ways; the code and the configurations still propose what they state), no
call from what holds data or messages to its clients, no link to a VIP (the service behind it gets it), no flow from
a server or a group. Measured on the lab's sets, every proposal approved and the learning run again with no document
changed: no removal proposed on any of them, and the map's precision kept within 0.03 (on the held-out set of this
release: 2 new links, precision 0.908 then 0.909); on one of them 0.10.4 proposed removing 31% of the approved
learned links, 0.10.0 22%.

## 0.10.4, not released (it comes with 0.10.6)

0.10.4 is the
learning's and the search's work: the documents and the code read better (*The documents and the code, read*:
0.10.4), VIPs on the System map, the data and the categories linked (*The data and the categories*, 0.10.2), a
question's part names found with other separators or a one-letter slip. The agent answers as in 0.10.0: its checks
made after 0.10.0 (corrections checked again, claimed queries, bare doubts, steps announced in -ing, a link's limit,
brief crossings) were measured with more silent mistakes on a held set and are **off** (settings, to turn on by
hand). The first reading after the upgrade reads every unit again once. What a person added by hand (values, links,
what is inside what, items) is never removed nor proposed for removal because the learning found nothing about it;
reset-knowledge now also keeps the learned values a person's work rests on (before, a link a person drew went with
its learned end). INSTALL.txt, *From 0.10.0 to 0.10.6*.

## Upgrade from 0.9.6.x to 0.10.6

`pip install` the new wheel on every host, `superset supagent init` once (tables v17 to v18: two new tables, what the
documents and the code state; nothing else changes), restart. The documents, the wiki pages and the repositories are
read at the next indexing for what they state and proposed in To review (*The documents and the code, read*,
0.10); the System map's approved values and links are searched with the rest; 0.9.7's checks of the agent's work
are on (*Checks of an answer before it is shown*); a value of the data named by a question is found whatever its
writing, a part's links panel says where it is in the data, and To review proposes where each category is in the
data and lists what would confuse the agent or the search (*The data and the categories*, 0.10.2); a reply that
disputes or corrects an answer can be checked again on another path (0.10.3), and an answer that says a query ran
when none did, a doubt with nothing new and the limit a System map link names can be checked (0.10.4), all OFF by
default: *Checks of an answer before it is shown*. Back: the 0.9.6.9 wheel (the two tables stay, unused).
INSTALL.txt, *From 0.9.6.x to 0.10.6*.

## Upgrade from 0.9.6.8 to 0.9.6.9

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). The System map edited where it is
drawn: a funnel on each category and part (filter on it, and back); a part put inside another (moved or copied) or
taken out; values, subcategories and categories added; a value removed. INSTALL.txt, *From 0.9.6.8 to 0.9.6.9*.

## Upgrade from 0.9.6.7 to 0.9.6.8

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). reset-knowledge takes the wiped
Context pages out of the knowledge store too; the three-roles setting no longer touches Superset's role sync.
INSTALL.txt, *From 0.9.6.7 to 0.9.6.8*.

## Upgrade from 0.9.6.6 to 0.9.6.7

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). New: `superset supagent
reset-knowledge --context --categories --links` says what the learning made that would go (what people made stays),
`--yes` wipes it after a backup, to make it again with learn, classify, interactions --again and context --build
--force. INSTALL.txt, *From 0.9.6.6 to 0.9.6.7*.

## Upgrade from 0.9.6.5 to 0.9.6.6

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). New, when you want it: three roles
only, Admin, Editor and Viewer (`superset supagent roles`, then `--apply`; `--undo` to go back). INSTALL.txt, *From
0.9.6.5 to 0.9.6.6*.

## Upgrade from 0.9.6.4 to 0.9.6.5

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). The System map in levels: a category
drawn inside another (Categories -> Edit -> Inside: a server's disks inside it), opened and closed with a click; the
map filtered on a part; big categories grouped by what their parts hold. INSTALL.txt, *From 0.9.6.4 to 0.9.6.5*.

## Upgrade from 0.9.6.3 to 0.9.6.4

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). The System map answers in under a
second on a big platform: the sentences that explain its parts are read in the background and kept for every
process. INSTALL.txt, *From 0.9.6.3 to 0.9.6.4*.

## Upgrade from 0.9.6.2 to 0.9.6.3

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). Two more kinds of secret masked in the
documents (a DSN without a URL scheme, a key named as such); read the repositories again. INSTALL.txt, *From 0.9.6.2
to 0.9.6.3*.

## Upgrade from 0.9.6.1 to 0.9.6.2

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). A Bitbucket repository's clone
address is read as the repository. INSTALL.txt, *From 0.9.6.1 to 0.9.6.2*.

## Upgrade from 0.9.6 to 0.9.6.1

`pip install` the new wheel on every host, restart. Nothing to run (tables v17). Fixes of the Context (pages complete,
a failing page no longer stops the build, Reject for a new page) and of Documents and sites (the certificate check,
a repository's code, a repository read again only as far as it changed); the agent's answers are 0.9.6's. INSTALL.txt,
*From 0.9.6 to 0.9.6.1*.

## Upgrade from 0.9.x to 0.9.6

`pip install` the new wheel on every host, `superset supagent init` once ("schema version 15 -> 17": nullable
columns for the groups of notes and memories, the Context page's proposed change, a learned answer's summary, a
link's proposed removal, its way and when the data last showed it; what each value of the categories was part of
becomes links ("belongs to"), the column kept unread for an older version), restart. `init` also makes the three roles
(AI Admin, AI Editor, AI Viewer) and keeps AI Agent as it was. Web and Confluence documents are cut again at their
next reading (their headings now stay headings): their pieces and vectors are made again once.

## Upgrade from 0.8 to 0.9.0

`pip install` the new wheel on every host, `superset supagent init` once ("schema version 14 -> 15": three nullable
columns of `supagent_link`, the long explanation of an interaction, where it was found and who explained it),
restart. What starts by itself (the investigations, `compare_logs`, the interactions explained, the classification
after the Context) and the way back to 0.8.2 (three SQL lines): INSTALL.txt, *From 0.8 to 0.9.0*.

## Upgrade from 0.7 to 0.8.0

`pip install` the new wheel on every host, `superset supagent init` once ("schema version 13 -> 15": new nullable
columns, the catalog's notes renamed guides, in the knowledge store too), restart. Steps, checks and the way back
(three SQL lines for the guides): INSTALL.txt, *Upgrade from 0.7 to 0.8.0*.

## Upgrade from 0.5.4 to 0.6.0

The same steps are in `INSTALL.txt`. What changes (each one can be switched off):

* **The router (MOA)**: before each answer, one short LLM call (60 s at most) chooses the kind
  of work. Off: `agent.router=false`.
* **The knowledge store**, when `vector`, `pg_trgm` or `pg_textsearch` is in Superset's
  database: `init` builds it, then the search runs in PostgreSQL. Off: `search.store=off`
  (the search of 0.5.4).
* **The chats** go into the store; each user can search their own (a search box above the
  chats). Off: `search.chats=false`.
* **The Data dictionary**: the catalog, the team memory, the Context, the documents and sites
  are now edited there, no longer in *Settings → Chat settings*. A save answers at once.
* **Categories** of the knowledge: classified by the LLM with the daily learning (400 items a
  day at most, `learn.classify_per_run`).
* Not changed: the classic pipeline answers (`agent.pipeline = classic`); the reranker is off.
* Superset's database: 6 new tables (`supagent_route`, `supagent_facet`, `supagent_tag`,
  `supagent_link`, `supagent_classified`, `supagent_item_use`) and the schema
  `supagent_store`; no existing table or column changes, nothing is deleted.
  `superset_config.py` does not change.

### A. Before the day (nothing changes yet)

**1. PostgreSQL**, connected to Superset's database (`SHOW shared_preload_libraries` needs a
superuser or a role with `pg_read_all_settings`; the two `SELECT`s work for any user, Superset's
too):

```sql
SHOW shared_preload_libraries;
SELECT extname, extversion, extnamespace::regnamespace AS schema FROM pg_extension
 WHERE extname IN ('vector', 'pg_trgm', 'pg_textsearch');
SELECT has_database_privilege('<Superset database user>', current_database(), 'CREATE');
```

* **pg_textsearch 0.5.x in `shared_preload_libraries`**: take it out (or upgrade
  pg_textsearch to 1.x), then restart PostgreSQL, *before* the upgrade. With 0.5.x a
  `ROLLBACK` after an error can fail (`ResourceOwnerEnlarge called after release started`) and
  leave the session stuck; preloaded, that is every session, Superset's own too, with 0.5.4
  already. Not preloaded, it is loaded only by the store's sessions, which never run a
  transaction. 1.x has the fix (and must be preloaded).
* The extensions must be in Superset's database itself (`CREATE EXTENSION` is per database),
  in any schema.
* CREATE privilege `f`: `GRANT CREATE ON DATABASE <Superset database> TO <Superset database
  user>;`, or keep the store off (step 8). Without it `init` says *knowledge store: not built*
  and the search of 0.5.4 answers.

**2.** Check the wheel (`sha256sum -c SHA256SUMS`) and keep the 0.5.4 wheel for a rollback.

### B. The upgrade (Superset stopped for a few minutes)

**3.** Stop the web servers, the Celery workers and Celery beat, on every host. A running 0.5.4
process must not load files of 0.6.0: install while everything is stopped.

**4. Back up:**

```bash
PY=$(head -1 "$(command -v superset)" | sed 's/^#!//')     # the Python of Superset's virtualenv
pg_dump -Fc -f superset-before-0.6.0.dump "<Superset's database>"
$PY -m pip freeze > pip-before-0.6.0.txt
```

**5. Install**, on every host that runs Superset (web servers, workers, beat). No other package
is installed or changed (pydantic is already there); `supagent[graph]` is not needed.

```bash
PY=$(head -1 "$(command -v superset)" | sed 's/^#!//')
$PY -m pip install supagent-0.6.0-py3-none-any.whl
$PY -m pip show supagent | head -2                     # Version: 0.6.0
```

**6. Once, on one host:**

```bash
superset supagent init
```

It prints, among other lines (the rehearsal of this upgrade on a copy of the lab's database):

```
tables: schema version 7 -> 9
knowledge store: built (2064 pieces, 14146 names, pg_textsearch 0.5.0, vectors 1024) in 10.8 s
```

and the warnings to read (e.g. pg_textsearch 0.5.0 is a pre-release: see step 1). *knowledge
store: not used* or *not built* with the reason: the search of 0.5.4 answers; check with
`superset supagent store status`. `init` takes a few minutes: the store (the lab at scale:
10,000 pieces and 380,000 names in 107 s), then the vectors of the last 2,000 chats' questions,
older ones hourly after (the rehearsal: 3 minutes in all, embeddings on a CPU). To keep the stop
short, build it after the start instead:

```bash
superset supagent settings --set search.store=off       # before init
# after step 9, while people work (the search of 0.5.4 answers meanwhile):
superset supagent settings --set search.store=auto
superset supagent store rebuild
```

**7.** The LLM and the embeddings are unchanged; check them from this host:
`superset supagent test-llm`.

**8. Optional:** start with 0.5.4's behaviour and switch the new parts on later:

```bash
superset supagent settings --set agent.router=false --set search.store=off
# back on, later:
superset supagent settings --set agent.router=true --set search.store=auto
superset supagent store rebuild                         # if init did not build it
```

**9.** Start the web servers, the workers and beat.

### C. Checks

**10. Check:**

```bash
superset supagent store status        # extensions, versions, rows; read its "warnings"
superset supagent check-knowledge     # exit code 0: everything the team put in reaches the agent
superset supagent ask --user <admin> "<a question your team often asks>"
```

In Superset: *Chat* (one question; the search box above the chats), *Settings → Data
dictionary* (tabs To review, Knowledge, Data, Learned by the agent, Search); *Settings → Chat
settings* shows "supagent 0.6.0 (tables v9)".

**11. Categories**, once (needs the LLM; then every day with the learning; a later run
continues). Then *Data dictionary → To review*: the new categories, the unsure tags, the "same
as" relations (the tags on a new category come up once the category is approved; `classify`
counts them already). The rehearsal: 93 items in 3 minutes (12 LLM calls), 18 new categories
and 42 tags to review.

```bash
superset supagent classify --minutes 30
```

### D. Roll back to 0.5.4

**12.** Stop everything, then:

```bash
$PY -m pip install supagent-0.5.4-py3-none-any.whl      # on every host
superset supagent init                                  # once: it records schema 7 again
```

and start everything. The new tables and the schema `supagent_store` stay, unused by 0.5.4 (to
drop the store, before going back, with 0.6.0: `superset supagent store wipe --yes`). The
vectors are still in `supagent_chunk`: nothing to embed again. The backup of step 4 is only for
a damaged database (services stopped; as Superset's database user, the errors *must be owner of
extension ...* are expected: the extensions stay; then `superset supagent init` of the version
installed):

```bash
pg_restore --clean --if-exists -d "<Superset's database>" superset-before-0.6.0.dump
```

Back to 0.6.0 later: steps 3, 5, 6, 9, then `superset supagent store sync` (the chats of the
meantime).

### E. Later, optional

pg_textsearch 1.x (then `superset supagent store rebuild`); a cross-encoder reranker
(`rerank.url`, measure it first: see *A cross-encoder reranker*); the governed pipeline and
other MCP servers (`pip install "supagent[graph]"`, see `INSTALL.txt`).

## Celery workers and beat

The web server alone is enough: without a worker, the answers run in threads of the web server,
and the daily learning waits for `superset supagent learn` (cron). With Superset's Celery
**workers**, the answers and the learning leave the web server; Celery **beat** starts the daily
learning (and Superset's alerts and reports).

**The queue.** The web servers and the workers talk through a broker. With Redis, configure it as
Superset's documentation says. Without Redis, Superset's own database can be the queue: in
`superset_config.py`, after the `SQLALCHEMY_DATABASE_URI` line, this is the whole change
(Superset's other Celery defaults are kept):

```python
from superset.config import CeleryConfig as SupersetCeleryConfig

class CeleryConfig(SupersetCeleryConfig):
    broker_url = "sqla+" + SQLALCHEMY_DATABASE_URI
    result_backend = "db+" + SQLALCHEMY_DATABASE_URI

CELERY_CONFIG = CeleryConfig
```

Without a `CELERY_CONFIG`, Superset's default queue is a SQLite file (`celerydb.sqlite`) in the
directory each process starts from: web servers and workers started elsewhere, or on other
hosts, do not see each other. The first start creates the tables `kombu_queue`, `kombu_message`,
`celery_taskmeta` and `celery_tasksetmeta` in Superset's database (a database in LATIN1 is fine:
the messages are ASCII). Celery never deletes a delivered message: supagent deletes them after
`agent.queue_keep_days` days (default 90; about 1 KB each, three months of Superset's reports
scheduler are about 150 MB, and keeping them does not slow the queue down). Celery beat removes
its own old results every night.

**Start them** with the `celery` of Superset's virtualenv, the same `SUPERSET_CONFIG_PATH` and the
same environment as the web server (the worker computes the answers: the LLM middleware's
certificate paths, `SUPAGENT_*`, `EXPORT_*`, `EMAIL_*`...), for example as services with
`Restart=always`:

```bash
celery --app=superset.tasks.celery_app:app worker --pool=prefork -O fair -c 4 --loglevel=INFO
celery --app=superset.tasks.celery_app:app beat --pidfile= -s /path/to/celerybeat-schedule --loglevel=INFO
```

`-c 4`: four answers or reports at once per worker (a learning run keeps one busy while it runs;
each takes about 250-300 MB). Then restart the web servers.

**Several web servers and workers** (behind a load balancer):

* Workers on as many hosts as needed, all with the same configuration, and **one beat** for all
  of them (two beats start everything twice: the learning still runs once, Superset's reports
  would not). The same supagent version on every web server and worker, upgraded together.
* **One question, one answer**: whatever the number of workers and web servers, a question is
  answered once, by the process that starts it first; the others leave it. A worker holds at
  most as many questions as it has processes, so a busy worker leaves the next ones to the others.
* `agent.executor` = `auto` (the default) sends the questions to the workers while one of them is
  alive: every worker writes a heartbeat in Superset's database every 30 seconds (with any broker:
  a queue in a database cannot carry Celery's ping) and removes it when it stops. With no worker
  alive, the web server answers at once; a question no worker started within 15 seconds (every
  worker busy, or one stopped since its last heartbeat) is answered by the web server that
  received it. `celery` sends every question to the workers (questions wait while none runs),
  `thread` never.
* The files an answer made are kept in Superset's database: the next answer finds them on any
  host ("mail me that Excel file"). One learning run at a time for all the hosts.

The settings page says "Celery workers answer (2)" with two workers alive.

## Connect the LLM

Use *Settings → Chat settings → LLM* (the **Test the LLM** button asks the model for one
word), or the command line:

```bash
# a server without authentication (e.g. llama.cpp in the same network)
superset supagent settings --set llm.base_url=http://llm-host:8080/v1

# a fixed access token
superset supagent settings --set llm.auth=token --set llm.token=...

# a company middleware that issues short-lived tokens (OAuth2 client credentials)
superset supagent settings \
  --set llm.base_url=https://llm-gateway.example/openai \
  --set llm.model=qwen3.6-27b \
  --set llm.auth=middleware \
  --set llm.middleware.token_url=https://middleware.example/oauth2/token \
  --set llm.middleware.consumer_key=... \
  --set llm.middleware.consumer_secret=... \
  --set llm.middleware.cert_path=/etc/superset/agent-client.pem \
  --set llm.middleware.key_path=/etc/superset/agent-client.key \
  --set llm.ca_bundle=/etc/superset/company-ca.pem
superset supagent test-llm
```

In **middleware** mode supagent does what the company code does. It sends
`POST <token_url>` with `grant_type=client_credentials` (plus `scope` if set), with the
consumer key and secret as HTTP Basic and the client certificate (mutual TLS). It reads
`access_token` and `expires_in` from the answer, then calls
`<base_url>/chat/completions` with `Authorization: Bearer <token>`. The token is reused
until `llm.middleware.renew_before` seconds (default 60) before it expires. A 401 from the
LLM renews it once. One token is shared by the threads of a process.

Secrets (the token and the consumer secret) are stored encrypted with Superset's
`SECRET_KEY` and are never shown again. Every setting can also come from `superset_config.py`
or from the environment, using the key in upper case with `SUPAGENT_` in front
(`SUPAGENT_LLM_MIDDLEWARE_CONSUMER_SECRET`). The admin page wins over the config, and the
config wins over the environment.

Reasoning models: `llm.thinking` (default off) sends `chat_template_kwargs.enable_thinking=false`
(Qwen 3 and similar). If a gateway refuses that field, supagent stops sending it.

**supagent adapts itself to the LLM** (0.10.7). *Test the LLM* (or `superset supagent test-llm`) profiles the
server and the model with a few calls of made-up text, never your data: does the model reason before it answers
(its reasoning counted in `max_tokens`), does a short answer come back empty, does the server take
`reasoning_effort`, `chat_template_kwargs`, tool calls with `tool_choice` auto, required and none, how the model
writes a name, its context. The profile is kept for every process (the web server's workers, the Celery workers),
which use it from their first call: room to reason, `tool_choice` "auto" where "required" or "none" is refused, the
fields the server takes. What the answers teach (a field refused, a reasoning seen) is kept too, and the nightly
learning profiles the LLM again when it is a week old or the address or the model changed. The button says what
supagent adapts ("nothing to adapt" for Qwen on llama.cpp).

**gpt-oss** (gpt-oss-20b, gpt-oss-120b; vLLM, llama.cpp, a gateway): it always reasons (the harmony format's
analysis channel), so each call gets room to reason, a short answer cut empty is asked again with more room, the
harmony format is read when a server leaves it in the text, and names written with non-breaking hyphens or narrow
spaces are made plain. Settings: `llm.model` as the endpoint lists it; `llm.reasoning_effort` `medium` (`high` for
deeper investigations, slower; empty: the server's default); `llm.thinking` off; `llm.max_answer_tokens` 8192
(16384 with `high`); `llm.temperature` as it is (0.2, what the agent was measured with).

## The daily learning

**One run per day**, at `learn.hour` (server time, default 02:00) on the days of `learn.days`
(default every day). Celery beat ticks every hour only to catch up: a day that has no run yet
gets it at the next tick, after an install or an outage too. Nothing is learned every N hours.

A run is gentle with Mimir and OpenSearch, because production has millions of series and
billions of documents:

* **Cheap daily pass**: the list of metrics with their type, unit and HELP text (one metadata
  request), the list of indices with their mappings. New, gone and changed objects are found
  this way every day.
* **Rolling profiles**: the statistics (series count, data range, typical values, label and
  field values, fill rates) are refreshed for each metric or index every
  `learn.profile_every_days` days (default 7), about a seventh of them each day, plus the new
  ones. **It is never a full scan every day**: a metric is profiled once, then again on its own
  day of the cycle. A profile costs about one request of its own (0.2.4): the series counts of
  50 metrics come from one query, the labels of metrics with a few series from one shared
  series request, and each metric has one combined statistics query. Metrics above
  `learn.stats_max_series` series get no value statistics. The start of the data (the depth of
  the history) is looked up with the time left, about 8 label-index requests per 50 metrics,
  then once a month.
* **Thousands of metrics**: the first profiles take a few runs. A database that reaches its
  share of `learn.max_minutes` is marked **partial** on the settings page ("stopped at its share
  of the time: the next run continues"); the next run starts with the metrics not profiled yet. To go
  faster the first time, run it once at night with more time
  (`superset supagent learn --database "<name>" --minutes 240`), leave out what nobody asks
  about (`learn.metrics_exclude`: `go_*`, `process_*`, `promhttp_*`...) and, if the Mimir team
  agrees, raise `learn.max_requests_per_minute`.
* **Dated and rolled-over indices** (`logs-2026.09.27`, `traces-000123`) are learned as one
  family: the newest member is profiled, the family keeps the pattern.
* **Field statistics** are batched (`learn.fields_per_request` per request) on a sample of
  `learn.sample_docs` documents per shard.
* **Limits**: at most `learn.max_requests_per_minute` requests per minute to each database, one
  at a time, each with `learn.request_timeout` seconds; after `learn.stop_after_errors`
  overload errors in a row (429, 503, timeouts, circuit breakers) the run leaves that database
  for the day. A run stops after `learn.max_minutes` (default 30); the next one continues.

The databases are learned one after the other, **the ones never learned first**, each with **a
fair share of the time left** (the time left divided by the databases left: a database of
thousands of metrics goes on at the next run instead of keeping the others waiting; a quick one
leaves its time to the next), and the **AI descriptions are written during the learning**: while the learner reads the databases (slowly on purpose, one request at a time),
the LLM describes what has none yet, as the objects are learned: the catalog first (what people
wrote always wins), then metrics and indices, fields and labels (100 objects at a time, 10 per
LLM call, each call saved at once; a label is described once per database for every metric that
has it, and the labels of that name found later take that description without an LLM call, a
person's first; exporters' HELP texts and catalog texts count as descriptions; marked *AI-written*). A
database of thousands of metrics that takes two hours to learn gets its descriptions during
those two hours, not after them. Every osagg and promagg database is learned, except the ones
`learn.databases` leaves out and the ones the learning user (`learn.user`) may not read: each
run lists those, with the reason (settings page, and `superset supagent learn --plan`). While a
run is going, the runs list shows the database being learned and what it does there ("profiles:
1,200 of 4,904 due, 1,300 requests"), the ones still to come ("next: logs, jobs"), the ones left
out with the reason, the new objects found so far and the AI descriptions written meanwhile (LLM
calls and tokens, apart from the ones copied from a label of the same name).

**Steps of a run**: *steps* under each run lists everything it did, with the time it started and
how long it took: per database the objects listed, new, due and profiled, the requests and
errors, the batches read one metric at a time (with their first error), the history lookups, the
changes by type (new, gone, back, type, unit, cardinality) and the search update; then the
descriptions written while reading, the wait for the last ones, the relations, the catalog, the
categories, the descriptions still missing, the agent's catalog entries, the generic questions,
the search index and its embeddings, and the check of "where the data is". A run that is stopped
keeps the step it was doing, marked. Each step is also written in the server log
(`supagent learn: run 9: read the database (Mimir): 4190.2 s {...}`).

Once every database is read, it measures the **relations** between them all (a metric label and
an index field hold the same values; the evidence is kept; a relation an admin marked **Wrong**
in *Data dictionary → Relations* is never measured again nor given to the agent, and a catalog
entry of classification *relationships* states the right one), applies the **catalog**, describes
what is still missing with the time left (the run's time plus ten minutes; the next run goes on
where it stopped), lets the agent write the **catalog entries it is certain of** (below), and
updates the knowledge search.

**Stopping a run**: *Stop learning* on the settings page (or `superset supagent learn --stop`)
marks the running run **stopped at once** (also a run whose process died, e.g. a restart during
the run); it keeps what it learned, and *Learn now* starts a new one right away. The run's own
work ends at its next check, every few seconds at most, also while it waits (for the last
descriptions, or for the people's answers first); a request to a database or an LLM call already
in progress finishes in the background.

**Starting again**: `superset supagent forget-learned` shows what the learning learned, per
database (without `--yes` nothing changes); `--yes` forgets it: the indices, fields, metrics,
labels and families with their statistics and AI-written descriptions, the measured relations
and the history of changes, for every database or those given with `--database`. The next run
(`superset supagent learn`, or the daily one) learns them again as new. Kept: the catalog
entries (applied again), the learned answers, query timings, memory, documents, chats and
settings, and what admins did in the Data dictionary page (descriptions written or approved
there, synonyms, relations marked Wrong: those objects stay, with their learned facts cleared);
`--everything` forgets that too.

`superset supagent learn --plan` tells what today's run would do, without reading any data:
objects due, requests, minutes at the rate limit. **Learn now** on the settings page, or
`superset supagent learn`, runs one at once. Limit what is learned with `learn.indices` /
`learn.indices_exclude` and `learn.metrics` / `learn.metrics_exclude` (patterns with `*`). These say
what the dictionary holds: an index or a metric learned before that a new pattern leaves out is
marked gone at the next run (the agent no longer sees it), not only skipped.

Lab measurement (Raspberry Pi 4, first 0.2 run): 6 indices and 95 fields, 28 metrics with 94
labels, and a federated database of 4 tenants with 35 metrics. The lab's metrics stopped on 25
September, so the end of each metric's data was searched in the series index, and its history
checked once: 5 requests to OpenSearch and 1,451 to Mimir (about 23 per metric), at 60 per minute,
no error; 27 minutes with 40 LLM descriptions. The history is checked again only once a month,
and a metric whose data stopped now costs about 6 requests when its profile is due (an estimate:
that path has not run in the lab yet, nothing being due for 7 days); a live metric about 3.

**Not to be used**: a description written by a person (Data dictionary page, catalog) that says a
field, label, metric or index is not used, at its start or at the start of one of its sentences
("Not used", "Deprecated: take HOST", "This field is no longer used", "Ne pas utiliser", "Ce champ
n'est plus utilisé"...), is honoured (a word inside an explanation, such as "mode idle = unused", is
not such a statement): "where the data is" never proposes it and
lists it as *DO NOT USE* under its index or metric, `describe_data` and the dataset information
mark it, and a query or a chart that uses it is refused with the team's words, so that the agent
takes another field. A description written by the LLM never counts.

## The catalog

What people know about the data, kept as **separate entries** so that one edit never touches
the rest: the glossary, one entry per index, groups of metrics, relationships, health checks,
rules the agent always follows, notes and runbooks, formulas. Each entry has a title, a
classification, a category and its content (YAML for the structured ones, checked with the
line and column of an error before it is saved). Every change is kept and can be restored;
deleting is soft; two admins editing the same entry cannot overwrite each other.

When two entries define the same index, metric, term or check, the most recent change wins,
except that **a person's entry always wins over the agent's**; the catalog (Data dictionary) lists such
conflicts. `superset supagent import-catalog catalog.yaml` splits a whole catalog (the format
of the osagg bundle's `catalog.yaml`) into entries (`--replace` also deletes the structured
entries the file does not have); `export-catalog` merges them back into one YAML. Upgrading
from 0.1 splits the former single catalog into entries once and keeps it as a backup.

### Entries written by the agent

With `learn.agent_catalog` (on by default) the agent adds entries itself, **only on evidence
it can check**, never on its own judgement:

* **formulas**: a calculated column (name = expression, on a table) of answers confirmed with
  *Helpful*: the same expression in two confirmed answers (or one, used three times), never
  another expression under that name, never an answer marked *Not helpful*. Plain reads
  (`COUNT(*)`, `SUM(bytes)`, `ROUND(AVG(x), 2)`) are not formulas. A formula learned on a
  database is found only by the users who may query that database;
* **team rules and facts** an admin approved in the team memory: they move into rule and note
  entries (and leave the memory, so the prompt carries them once);
* **definitions from your documents** (`learn.agent_catalog_docs`): the LLM points at the
  sentences that define a term; an entry keeps only a sentence that is word for word in the
  document and reads as a definition ("X is the...", "X means...", "X: ...", a glossary table
  row). The value is the document's own sentence, never the LLM's words. One glossary entry
  per document, read once per new or changed content.

They are marked **agent** in the list (a filter shows them), and each shows its evidence (the
answers, the approval, the document). When the evidence breaks (an answer marked *Not
helpful*, another expression, the document removed), the agent takes its entry back. **Once a
person edits an agent entry it is theirs**: the agent never changes it again; delete it and the
agent never writes it again. `superset supagent agent-catalog` runs this pass at once.

## Context: the system, functionally and technically

Every night (`context.hour`, 04:00, after the day's learning run) the agent writes the **Context**:
the documentation of your system, in two parts, *Functional* and *Technical* (Data dictionary →
Context). It is written from what the team shares: the documents and sites, the catalog, the team
memory, the data dictionary (databases, domains, relations, and the values of the labels and fields
that name servers, services, applications, environments, regions, clusters and teams) and the
answers marked Helpful. Raw chats are not read: each was answered with its user's own permissions.

* **Facts pages**, written without the LLM: each data source (engine, domains with their counts,
  the 25 indices and metrics that matter most: described by people, in the catalog, used by the
  answers and the learned answers; formulas, links with the other sources), each inventory (servers
  and hosts, services and jobs, applications, environments, regions, clusters, Mimir tenants and
  teams, with their values), the glossary, and the rules and facts of the team. With 10,000 metrics
  and 80,000 labels a page stays short: it never lists every description (the Data dictionary has
  them all).
* **Summary pages**, written by the LLM from the evidence given only, citing it and marked
  *AI-written*: how the system works, the technical overview, and a page per main application
  (what it is, its chain, its data, what people ask about it). A summary page is written again only
  when its evidence changed: a night with nothing new asks the LLM nothing. At most
  `context.max_llm_calls` calls per build (12); the next night goes on. The steps, calls and tokens
  of each build are in the runs list of the settings page (kind *context*); Stop stops it; it never
  runs next to a learning run. `superset supagent context --build` builds it now, *Build now* in the
  Context tab too.
* **Who sees what**: a page is shown only to the users who may query every database it draws from
  (the tab, and the agent's knowledge search, where it ranks below the catalog and the documents).
* **Corrections**: an admin corrects a page in the tab; the agent then never writes over it (until
  *Give it back to the agent*).
* **Read as documentation** (0.8): the contents on the left (functional, technical; a box finds the pages by their
  words), the page on the right with its sources; **Word (.docx) and PDF** of a page or of the whole Context
  (pure Python: a cover, the contents with their page numbers, bookmarks, tables and code kept).
* Code read through MCP servers can become one more source of evidence later.

## Questions about an earlier answer

"Create the chart in Superset of that finding", "the same for srv-emea-001", "enregistre ce
graphique": with the new question, the agent is given what the last two answers of the chat were
computed from: the queries that produced the rows they showed (the tool, the database, the exact
SQL or PromQL, the time window and the columns), each under the question it answered, marked as
the queries that ran (a query only written in an answer's text did not). The earlier answers
themselves are given as they were. When the question refers back ("that", "this finding", "the same", "ce
résultat"...), "where the data is" (below) is looked for with the question it refers to, not only
with its own few words.

A finding that is a calculation (a percentage such as the CPU busy %, a ratio, PromQL
arithmetic) is not a column or saved metric of the metric's dataset: the agent saves its query as
a Superset **virtual dataset** (`create_virtual_dataset`: a PromQL finding as
`SELECT ts, <labels>, value FROM promql('<the PromQL>')` on its promagg database), then saves the
chart on that dataset with the finding's time range. Creating a dataset needs Superset's
*Dataset write* permission (Alpha, Admin; not Gamma), and `promql()` needs access to the whole
database; Superset's own check of the SQL's tables applies. The same name and query give back the
same dataset (no copies when the agent tries again).

## How the agent finds the data (0.3)

Before the LLM starts, supagent looks for **where the data of the question is**: the metrics,
indices and fields whose names (split on `_ : . -`), HELP texts, descriptions and synonyms share
words with the question (built-in synonyms such as cpu / processor, mem / memory,
es / elasticsearch, and French words), and the ones earlier answers read for the same words. The
best ones are given to the agent with their database id, type, unit, labels and a SQL to adapt,
so that a question like "the CPU of the Elasticsearch cluster over the last 12 hours" goes
straight to the right metric. The live list of metric names is used (cached five minutes): it
works while the dictionary is empty or still learning. Only the databases the agent may use
(`agent.databases`, by default the osagg and promagg ones) and the user may query are searched.

Under an answer, the chat shows the results it is based on, each named by what it shows ("FAILED by
APPLICATION · 23 Sep"); a query the agent ran again in the same shape (fixed after an error, a check
or a rule) replaces its earlier try, which stays in the answer's tool calls.

The instructions are short and strict (the rules every answer needs; the sections on saving
charts, investigations, files / e-mails / reports and images only when the question asks for
them), and in the chat only the tools the question needs are offered. In the chat the page draws
every query result as a table and a chart: the agent runs the query, it does not make images.

Since 0.4 the instructions and the tools are the same from one question and one user to the
next, and what is found for the question (where the data is, the knowledge, the learned
answers, the user's memories) comes with the question: the LLM server keeps the instructions
and the tools in its prompt cache (llama.cpp, vLLM) instead of reading them again for every
question (in the lab: 3,188 of 4,700 prompt tokens from the cache, the first step of an answer
16 s faster). Words meet across their forms (failed, failure, failing) and a match on a rare
word counts more than one on a word hundreds of names have (elasticsearch against node).

**The team's words** come first: the glossary terms of the question (all the words of a term, or
its rare word; a code such as `D-1` or `W-4` that its definition uses; the terms a found term names,
or that name it) are given in full with the question, before where the data is. With the question,
nothing is given twice: the knowledge found leaves out the metrics and indices already in "Where
the data is" (and the same metric in another database), the learned answers, the memories and the
rules already given, so that its room goes to the catalog, the documents and the Context.

**What is happening now** ("in production", "with an application", "on this metric, chart or
dashboard", "is everything normal"): the agent finds the dashboards and charts about the subject
(Superset's charts and dashboards are part of its knowledge: what each shows, its dataset, metrics and
filters, the dashboards it is on), reads their latest data, the team's checks and limits
(`check_health`) and the alerts firing, compares with the same window of the previous weeks
(`compare_to_usual`), and answers subject by subject (normal or not, value, usual, limit, since when),
with a screenshot of a chart that shows a problem. It can also save a query in SQL Lab, give a link
that opens SQL Lab or Explore, and read the data of an existing chart, when asked.

Mimir tenants (`__tenant_id__`) usually separate applications or subjects: the agent filters on the
tenant a question is about, compares by tenant, and never adds tenants up unless asked.

**Several databases with the same data** (two OpenSearch clusters, a DR replica, one Mimir reached
directly, federated and through a gateway): the same index or metric name can hold other data in
each. The database comes from, in this order:
* the question: a database it names (its whole name, or words of its name no other database has,
  next to a word for a database: "on the DR replica cluster", "in the federated Prometheus"), or a
  Mimir tenant only one database has;
* the charts and dashboards the question or the chat is about (an id, a link, a title in quotes, or
  one a tool of the answer read): the database of each chart's dataset. "Is the dashboard 'Tenants
  via the gateway' normal?" is answered from the gateway's database, not from another one with the
  same metric;
* otherwise `agent.preferred_databases` (names or ids, in order), then the catalog's metrics database,
  then the database the team's charts use for that index or metric. "Where the data is" names the
  database used, the others that have the name, and why.

The first two are checked: a query on the same index or metric in another database is sent back
before it runs, with the database to use; another database is read only when the question names it
(its name, or "database 4").

A value the question names that is in more than one kind of data ("BILLING_API": an application of
the jobs index and a label of HTTP metrics) is shown with where it is, when the question does not say
which data it means; the answer then says which one it took and names the other, and when it read
only one of them without naming the other, a line under the answer does (*Not read for this answer:
... Ask if you meant that data.*).

While it answers, the agent:
* **asks when the question can mean two things** that give different numbers (two fields or
  metrics that fit, a term nobody defined, a period not said where no default applies), and
  nothing given decides (the team's words, the memory, the learned answers, the chat): one short
  question naming the readings and the one it would take; otherwise it answers and says in one
  line which reading it took. The answer to that question is learned (see below);
* **applies the team's rules**: they come again next to the question and win over the learned
  answers; a rule that filters on a field or label ("ENVIRONMENT_TYPE = 'UAT'") is checked on each
  query and saved chart **before it runs**: one on data that has that field and does not use it is
  sent back with the rule and the condition to add (`"ENVIRONMENT_TYPE" <> 'UAT'`, a chart filter
  `{"column": "ENVIRONMENT_TYPE", "op": "!=", "value": "UAT"}`); sent again unchanged, it runs and the
  answer is marked (unless the question asks for the rule's value). In the lab the model ignored the
  rule even after being told once; a query refused before it runs is always written again;
* **adds no condition of its own**: every condition of a query (a status, an environment, a threshold,
  a chart filter) must come from what was said: the question and the chat, the team's rules and words,
  the memory, the documents and learned answers found, the formulas of the instructions, or the rows an
  earlier query of the same answer gave. "Late" jobs counted among the successful ones only, or "over 45
  minutes" read from the 60-minute bucket, are sent back before they run (once per condition); kept
  anyway, the answer says which condition nobody asked for. Open questions (what is happening, why) are
  not checked: the agent chooses what to look at;
* **counts events, not samples**: `COUNT(*)` on a counter of a metrics database (requests, errors,
  jobs) is sent back once with `SUM(increase)`;
* **queries the question's period**: a question with a date or a period needs queries on the time of
  the data (the index's time field, `ts` for metrics), not on business dates (position date, D-1)
  unless it speaks of them; a question about one whole day needs that whole day (not 00:00-06:00,
  not the next day), a span of days ("14 to 20 September") exactly those days. Sent back once before
  it runs, like the rules;
* **does what a chart was asked for**: a saved chart asked for the top N of something that still
  shows more (a row limit does not cut the categories of every chart type) is told NOT DONE, with
  how to do it (a dataset of the query that keeps the top N), never to claim it;
* reads **a reply to its question** ("The failed jobs.") with the question it answers, and a short
  reply after an answer ("Only PROD.") with the question it completes;
* is sent back once when a question asks **how many** and the answer gives only shares or rates;
* saves charts with the **query context** Superset's front end would save (Superset's MCP service
  saves none): their data API, CSV and text reports work;
* when its calls run out (twice `agent.max_steps` when it builds charts and dashboards), writes what
  it did and saved and what remains, instead of stopping without an answer; that answer, and the last
  result shown when the model writes nothing, get the same checks (numbers, rules, conditions);
* sends back once an answer that **goes round in circles** (a model writing its working notes again
  and again until its token limit), then cuts it where it repeats and says so; one LLM answer has at
  most `llm.max_answer_tokens` tokens (8192);
* has **every number checked** (`agent.check_numbers`): a number of its answer must come from what
  it was given: a value of a result as shown or rounded, a share as a percentage, seconds in
  minutes or hours, bytes in kB to GB, a column's total or average, the total of its first rows, a
  row count, a rate within a row, a duration between two times, or a number of the question, the
  chat or the knowledge. Otherwise the answer goes back once ("compute totals, rates and
  differences in the query"), and a number still made up is marked in the answer (*Check: these
  numbers or names do not come from the results of this answer's queries*). Names with digits
  (servers, hosts: `srv-amer-002`), in `code` too, are checked the same way: a series is never
  continued. A big result tells the model how many rows have an empty value (200 servers and one
  job without a server, not 201 servers);
* is told **why a result is empty**, from the data dictionary (no extra query): a value in the
  wrong case (`'failed' is written 'FAILED'`), not a value of the field or label (the closest
  ones), a time window before the data starts or after it stopped;
* never runs the **same call twice** in an answer (reading again after a save is allowed);
* gets an **empty LLM answer** asked again twice; still empty after a query succeeded, the answer
  shows that result instead of failing;
* is sent back once when its answer **announces a step without taking it** ("Let me run the
  query.");
* gets a one-line **correction** when its answer says all is well while a check or a query it
  relies on could not run;
* when the user **disputes or corrects** the previous answer ("that's wrong", "no, I meant the sold ones", "you
  included the cancelled trades", "c'est faux"; 0.10.3): the previous answer's queries go with the reply; the model
  says which assumption the reply changes, searches the knowledge again with the user's words and runs a new query
  that applies it; an answer without a query is sent back with a query made compulsory, one that ran only the same
  queries is sent back once; a figure the check confirms is kept with its query, a figure the user states that the
  data does not confirm is answered with the data's (`agent.correction_check`, off by default since 0.10.4);
* a **doubt with nothing new** ("are you sure?", "that doesn't look right"; 0.10.4) is no evidence: the answer is
  checked again with a new query, an assumption changes only when the knowledge or the data shows it wrong, and a
  word the knowledge does not define keeps its reading, said, with the other likely reading's figure and a question
  (`agent.bare_doubt_check`, off by default since 0.10.4);
* an answer that **says a query ran when none did** ("I ran a query", "the query executed"; 0.10.4) is sent back
  with a query made compulsory, even as a follow-up whose figures are the chat's, and marked if it still says so
  (`agent.claimed_query_check`, off by default since 0.10.4);
* `check_health` asked about named servers or applications also gives the **brief crossings** of a check's
  threshold, too short to be a breach (worst value, time, minutes beyond; 0.10.4): a System map link may name a
  limit without a duration ("a 1-minute load above 2 is too high") and the answer compares them with it
  (`tools.brief_crossings`, off by default since 0.10.4);
* compares with **the usual** (`compare_to_usual`, when a question asks whether something is
  unusual, and in investigations): the same window on the previous weeks, median and median
  absolute deviation per series, a verdict normal / high / low (unknown with fewer than 3 weeks).

## The governed pipeline (0.6, optional)

`superset supagent settings --set agent.pipeline=governed` (back: `classic`, the default). The model no longer
writes queries; each answer goes through:

1. **the decider**: the tables (an index or a metric in one database) and the knowledge the question needs,
   chosen from every source. Candidates come from the dictionary directly (names, descriptions, synonyms,
   associations, the values the question names, the database or chart it names, learned answers, the team's
   charts), ranked by a small learned gate, then one LLM call chooses among the best and says what is ambiguous
   or missing. The gate learns only from answers a person confirmed (Helpful, an admin's confirmation, the
   reply to a question back), hourly, around fixed defaults;
2. **the plan**: one LLM call fills a typed plan (tables, measures, groups, conditions, period, top N) where
   every condition names its source (the question's words, the chat, a knowledge item, an earlier step);
3. **the checks**, by code: a condition nobody gave, a period that is not the question's, a top N nobody asked
   for, a value the data does not have, a dimension the question asks per that is not grouped, a counter
   averaged, a unit that cannot be converted are sent back once; the team's rules are added by code;
4. **the queries**, built by code from the plan: through Superset's chart data API when the table has a
   dataset (its permissions and row-level security apply), else as execute_sql with the user's permissions;
5. **the answer**: written from a figures sheet made by code, its numbers checked, with a line saying how it
   was counted (each condition with its source).

Charts and dashboards to save, files, e-mails, screenshots, status and "is it normal" questions, notes,
questions for another MCP source, and a question no plan passed the checks for, go to the classic agent (its
steps say so).
With `pip install "supagent[graph]"` the pipeline runs as a LangGraph graph and other MCP servers can be added
(`mcp.servers`, see INSTALL.txt).

### The router (MOA, 0.6)

Before each answer, one short LLM call reads what the question asks and chooses the kind of work it needs:
*functional* (the business meaning or figures of the data), *technical* (how the systems work), *incident*
(what went wrong and why, now or over a past period: see *Investigations*), *charts* (Superset charts and dashboards themselves),
*observability* (is it normal, anomalies, health) or *infrastructure* (servers and services: CPU, memory,
latency, errors, availability). Nothing in it is about one business: what is specific to a deployment comes from
its own knowledge (shown to the router with its categories) and its own confirmed examples. The route gives the
knowledge of its kind first, the tools it needs and a short instruction; in the governed pipeline, *charts*,
*observability* and *incident* go to the classic agent. The LLM scores every kind (0-100); when the best is not
clearly ahead, nothing is routed: the normal way, as before (`agent.router`, `router.min_confidence`).

It learns from the answers people confirmed whose execution followed the route. Similar questions of the team
are shown to the LLM (how this team names things); the same question asked again is not: its examples only vote,
and decide alone when two or more agree or when an admin set the route (*Data dictionary → To review*). An admin
confirming an answer judged the answer, not its route: that is not an admin example. On the lab's two benchmarks
(the 94 questions of the held-out test half): 82% routed right with no example (57% before 0.6.0b3), 88% with
examples, 83% with a wrong confirmed example of the same question (31% before).

## The Data dictionary (0.6)

One page for everything the agent knows, in four tabs (deep links: `#review`, `#catalog`, `#memory`,
`#docs`, `#notes`, `#context`, `#learned`, `#categories`, `#map`, `#browse`, `#relations`, `#changes`, `#search`).
What each part is says itself behind its **i**; what cannot be undone (a delete) is confirmed in a small card that
says what goes with it (0.8):

* **To review** (admins; the page opens on it when something waits, the count is on the tab and in Settings): the
  team memory proposed from the chats, the answers marked Helpful, the categories and relations the LLM proposes,
  each a card with its actions (approve, correct, merge, reject; approve all shown). A filter (0.10.1: a part, a
  repository, a document, a word: what a proposal names or where it was read) shows only those, its counts the
  filter's, and *Approve all shown* / *Reject all shown* (values and links) act on them: what one repository
  proposed reviewed at once (the first 50 of each kind are shown). A proposed value is edited
  whole before it is approved (**Edit…**, 0.8.2: its category, its name, what it covers, its other names and what
  it is part of, then *Save and approve*, or *Save* to decide later). Then, folded, what the agent already uses
  and an admin may check (the kinds of work learned by the router). The AI-written descriptions of the data are
  not listed there (0.8.2: tens of thousands on a platform); *Data → Browse → AI-written, not approved* shows
  them, to correct the ones that matter;
* **Knowledge**: the catalog, the team memory, the documents and sites, the notes, the Context, **Learned by the
  agent** (the learned answers, most useful first, which an admin may correct before confirming them: Edit, then
  *Check the query* runs it with the admin's permissions, and a changed query is confirmed only if it runs; the
  catalog entries the agent wrote; where the data of the questions was, where an admin also puts words on a table
  by hand, which never fade; query timings), the categories and the **System map**; edited here, read only for
  users who are not admins;
* **Data**: browse the dictionary, the relations, the changes; **Search**: the knowledge as the agent searches it.

The catalog's classifications: glossary, index, metrics, relationships, checks, rule, **guide** (documentation,
runbooks, how-tos: called "note" before 0.8, renamed so that it is not taken for the users' quick notes; a YAML
with "note" still imports) and formula.

A save answers at once; what follows (the catalog applied to the dictionary, the search pieces, their vectors,
the knowledge store) runs in the background of the process that saved (`knowledge.apply_background`), and the line
next to the tabs says when the agent's search is up to date (on the lab: saves 0.03-0.5 s instead of 0.8-1.6 s,
up to date about 2 s later; a process that stops meanwhile loses nothing: the hourly indexing catches up).

**Categories** (0.6, `superset supagent classify`, and every day with the learning): every piece of knowledge
(catalog entries, memories, documents, Context pages, learned answers, indices, metric families) is classified by
the LLM: functional or technical, its subjects, the applications and the components it is about, and its
relations to other items and tables (about, depends on, part of, explains, runs on). The values come first from
what people wrote (the categories written on catalog entries and documents); the learning reads others in the
data (the values of the fields each category is read from, `categories.fields`) and the LLM may propose new ones.
**Nothing the learning finds changes the categories before an admin approves it** (0.9, `categories.review_all`,
on): the values read in the data, the categories the learning gave to the data's objects, the LLM's values, tags
and relations all wait in *To review* (each value says whether the LLM proposed it or which field it was read
from; a category's values found in the data are approved together in one click); no value in use is merged,
retired or changed by the learning: a proposed value that has the name of an approved value of another category
says so, and one click merges it. The router and the search read the approved ones. In
*Data dictionary → Knowledge → Categories* an admin also adds a value by hand (used at once) and, with Edit,
changes a value's category (subject, application, component) as well as its text, its description and its other
names; a value moved or renamed onto one that exists is merged with it, items included. A value can be **part of
several others** (a jvm of two applications and four components): its items count as about each of them, the
LLM proposes these relations for new values and for known ones (To review), and **Categories → System map**
draws the whole system from them (see *The System map*), with the items about each value that exist now. Categories of your own
(server, environment, team...) are added there too, each with the field names its values are read from in the
data (`categories.fields`): their values are kept with where they come from, and two such fields of one index
show which values go together, proposed as "part of" for an admin to approve. In that list (0.8.2) **Edit**
changes the name of one of yours (its values follow) and the field names of any, and **Remove** takes one of yours
away with its values and everything that names them (the items they were given to, the "part of", the interactions
of the map), after asking and saying what goes. In To review every suggestion can
be approved, rejected or changed first (Change…). With `categories.review_all` off, what the LLM is sure of is
used at once and the values of the data are approved at once (the behaviour before 0.9); the values the LLM
proposes, the "part of" relations and the removals always wait.

More about the categories in 0.9:

* **What each category is**: a sentence an admin writes in *Categories → Categories and where their values come
  from → Edit*, or on the System map (the **i** in the category's name). It is shown with the category (under its
  name on the map) and given to the agent with the system picture and to the router with the parts a question
  names (`categories.about`).
* **Where each value comes from**: a value read in the data says which field of which indices and which label of
  which metrics it was read from ("field NODE of 12 indices such as jobs, steps, alerts (Platform)", "label host
  of 2,314 metrics such as node_cpu_seconds_total, node_load1, up (Metrics)"), in Categories, in To review and on
  the map's panel: the tables and the fields a query about that part needs.
* **A category read from the data is not the LLM's**: its values (hundreds of servers, hosts, environments) are
  read once each from the fields and labels you configured, whatever the number of metrics that carry the label
  (this is what made `superset supagent classify` take more than half an hour on a platform: every value was
  looked up again for every metric, one query each; now a second for thousands of metrics). The LLM is neither
  given their list nor asked to add to it; it still classifies the knowledge items into subjects, applications,
  components and the categories you fill by hand.
* **"Part of" is chosen in a box where you type**: the matching values are listed (the server searches the names
  and the other names of every value, the wider categories first), several are chosen one after the other and
  shown as chips; nothing typed lists the first values and says how many more there are. No list of thousands is
  loaded. It is the same box in a proposed value's *Edit…* and *Part of…*, a relation's *Change…*, a new value
  and a value's *Edit*.
* **Parts that look retired are proposed, never retired by the learning** (*To review → Parts that look
  retired*). Two signs: a value the learning read in the data that none of its category's fields and labels has
  shown for `categories.retire_days` days (14; asked of the data itself over that period, and seen so by two
  checks on two days; nothing is concluded from a list that may be cut, a query that failed, an index with no
  time field, or data that stopped as a whole); and any value, **the ones you put by hand too**, that a document,
  a catalog entry, a Context page or a team note says was retired or decommissioned (the sentence is shown). A
  value put by hand with no base in the data is only ever proposed by the second sign. *Retire* keeps the value,
  marked retired (no longer used nor drawn; adding it again by hand brings it back); *Keep* declines that reason
  for good. A value seen again in the data loses its proposal.
* **The classification is a run of its own**: *Settings → Daily learning → Classify now* (or `superset supagent
  classify`) is listed with the learning runs, with its steps (the values read in the data's fields, what waits,
  the items that changed, the categories given by the LLM, the parts that look retired, the interactions the
  documents state, the interactions explained), their time and counts, and what it asked of the LLM (calls,
  tokens, seconds). Never two runs at a time.
* **Right after the Context** (0.9, `context.classify_after`, on): each Context build (the nightly one, one asked
  in the page or with `superset supagent context --build`) is followed by the classification, which then reads
  what the Context wrote that night with the documents, the metrics and the data: the categories of the items,
  the part-of of the values, the interactions the texts state. The nightly learning leaves the categories to it
  (its step says *after tonight's Context build*) unless a Context was already built that day; a learning run an
  admin starts, or one with the Context off, does them at its end as before.

**Search** (*Data dictionary → Search*, 0.7): everything the search finds for the words, as the agent searches
(at most 500, 20 per page). Each name opens the item: charts and dashboards in Superset, everything else in the
dictionary's side panel, at an address (`…/supagent/dictionary/#open/<item>`) that can be shared with someone
who may read it.

## The System map (0.8)

*Data dictionary → Knowledge → System map*: the architecture of the system as the categories describe it, for every
user of the dictionary (each sees the parts with an item of the databases they may query, and what those are part
of). One column per category (subjects, applications, components, then your own: servers, environments...), each
part in a box with what it does: its description, else the sentence of a document, a guide or a Context page that
names it (the one that says what it is, from a document first), and how many items are about it now (a part whose
items are gone says so). The parts are joined by **links** (0.9.6, see below), arrows with no text on them: a
click on one shows what it is and what to do when following it (see *Every interaction explained*). *Focus on…* shows a part with what it is part of, what it is made of and what it interacts with. Click a
part: its panel (part of, made of, interactions, its knowledge in the search). Admins: **Edit** to move the boxes
(their places are kept for everyone), draw an interaction (a part, *Draw an interaction from here*, then another
part), write what a part is (or take the sentence found), hide a part. Exports: **PNG, SVG, PDF** (the map as
drawn, the focus too).

What is shown (0.9):

* **Fold and open with a click on a category's name**: its parts become one box (its name, how many, the first
  ones) and come back with a second click, or a click on the box. Any category folds; one read from the data with
  more than 18 parts (60 for the others) starts folded. There is no Open / Fold button any more. What a viewer
  folds is theirs for the time of the page; in *Edit*, an admin's fold is kept as the view everyone starts from.
* **What you see, chosen in the box above the map**: type to find categories and parts, choose several (chips);
  nothing chosen shows everything. A category shows its parts; a part shows itself with what it is part of, what
  it is made of (a part with parts says how many) and what it interacts with; categories and parts together show
  the parts chosen and, around them, only those categories. Each category of the legend is also a switch, and the
  cross in a category's name on the map hides it; *Show the hidden categories* brings them back. Only the lines
  between what is shown are drawn, so the map of "applications, pools and services" is three clicks away. The
  categories chosen are each viewer's own (kept in the browser, not for the others); the columns close up, and a
  box an admin placed by hand stays next to its column.
* **What a category is**: its description under its name, and in its panel (the **i** in its name) with how many
  parts it has and the fields its values are read from; an admin writes it there.
* **Full screen**: the map with its tools, its legend and its side panel on the whole screen (the browser's full
  screen, else the whole window); *Escape* or the button comes back.
* **Move a category** (admins, *Edit*): drag its name; its boxes follow, the ones placed by hand too. Kept for
  everyone.
* **Groups of categories** (admins, *Edit* → *Group categories…*): a name and the categories it holds (servers,
  resources and network under "Infrastructure"); their columns are put side by side inside a frame with the
  group's name. Display only: nothing changes for the categories, their values or the agent. A category is in one
  group; a renamed or removed category is followed.

**Links (0.9.6).** One kind of relation between two parts: the **link**. Each says what it is (its description:
"runs on", "sends the payment files to"), what it does (what to do when following it: what to check on the other
part, what a problem there does here), and its way: from one part to the other (an arrow) or both ways (an arrow at
both ends); several links can join the same two parts. What each value was "part of" in earlier versions became a
link at the upgrade (tables v17), described by what it was ("belongs to"); what the learning reads keeps what it read
("runs on", "depends on") as the link's description, and the agent follows it as such. A part's panel on the map, and
*Links…* on its line in Categories, list its links from its end (→ to the other part, ← from it, ↔ both ways) and add
one; a link's panel shows it, corrects it, turns it around or makes it both ways. An investigation follows a link a
person drew from its start to its end (both ways: from either end), as it follows "depends on" and "reads from";
what an item is about still goes up only the links read as "belongs to" (an item about a server is about its
application), and the map groups a big category by the links read as "belongs to" and "runs on". Who does what:

* **Added**: by an editor (a part's panel or *Links…* in Categories: the other part, what the link is, what it
  does, its way; or *Edit* → *Add a link from here*, then the other part on the map), or found by the learning, then
  approved in *To review*: the sentence of a document, a guide, a
  Context page or a note that states it; what the logs and the spans show; the values two fields of an index have
  together; the values a metric's series carry together (below).
* **Removed**: by an AI Admin. An AI Editor proposes it (with why: the link stays drawn, dashed, and followed until
  decided); the learning proposes it too when the sentence it was read from is no longer in its text or the text is
  gone, or when the data has not shown it for `categories.data_link_days` days (21). An AI Admin removes it or
  keeps it (the link's panel, or *To review → Links proposed for removal*). Nothing is removed by itself.
* **Read from the metrics' labels** (`categories.label_links`, on): a series that carries a server (instance,
  node, host) with a component or a service links them ("runs on" the server); a disk, a volume with a server:
  "belongs to" it; a server with an application, a subject or a tenant (`tenant_name`): "belongs to" it.
  These are facts of the data: linked at once, with where they were seen (the metric, the labels, the number of
  series), and proposed for removal once the data stops showing them. Off: proposed in To review like an index's.
  The categories read the labels through `categories.fields` (e.g. `{"server": "^(instance|node|host)$",
  "application": "^(tenant_name|application)$"}`).
* **Parts that only mean something with what they belong to** (`categories.qualified`, e.g. `{"disk": "server"}`):
  every server has its own sda; the value is "srv-1 /dev/sda1", linked to srv-1 ("belongs to"), never one "sda"
  shared by every server.

**Hundreds of parts (0.9.6).** An open category of more than 40 parts shows them by what they belong to (servers
under their application, services under theirs, by their links: the category that gives the fewest groups
covering most of them),
each group one box ("PAYMENTS · 8 servers") opened and closed with a click; a group or a column shows its first 60
parts, the others behind one box. Links to a folded group or category go to its box, once per kind. On a lab map of
718 parts and 1,070 links, every category open draws 229 boxes and 2,827 elements instead of 718 and 7,969.

The map follows the categories by itself (0.8.2): it is read again each time it is shown, when the window comes
back and every 20 seconds while it is looked at (once a minute for who is not an admin; never while an admin
edits it; not after 15 minutes with nobody at the page), and says what the reading
brought next to its title ("Updated: new part ..."), the new box and the new "part of" outlined for a moment;
*Show* brings them in view. An admin sees every category, the ones with no value yet too (a dashed "No value
yet" box that leads to Categories), and how many proposed values wait in To review: the map draws the approved
values, a proposed one comes once approved.

## Investigations (0.9)

"Today the night batch of the billing applications is far behind, the runs take longer than usual: why?" is not one
query. It is finding out what is really off, where, what that depends on, what changed, and checking the cause
before naming it. A question that asks what is wrong and why (its words: *why*, *cause*, *what happened*,
*investigate*...; or the router's *incident* route, which covers what is wrong now as well as a past period) gets:

* **The system around the question**, built without the LLM from what the team prepared and given with the
  question: the parts it names (values of the categories: a family, an application, a pool, a service...), what
  each consists of (the applications of a family, the servers of a pool), what they **depend on, run on, read
  from, send data to and call** (the interactions of the System map, with their notes), one step further (what an
  upstream application reads, the servers of the pool they run on), **where each kind of part is in the data** (the
  fields and metric labels its category is read from), how the tables join and which field holds the usual value
  of a measure (the catalog), the health checks. A plain question that names a family gets only what the family
  consists of, so that "the billing applications" is counted on the right values.
* **`compare_groups`**: what is unusual in a table, and where is it concentrated? **One call compares every
  measure of the table** over the question's scope with the same time of each of the 8 previous days that have
  data (their median), in total and value by value for each of the table's fields of few values (application,
  server, step, region, version...: the ones asked first, then the others, so that the field that localizes is
  not missed because nobody thought of it):
  * the number of rows, each duration **against the field that holds its usual** (`usual_of` in the catalog), the
    average of each numeric field (waits, volumes...);
  * for a business date (`POSITION_LABEL = 'D-1'`), **the stages of the rows**: the table's time fields in the
    order the rows reach them (scheduled, released, started, ended), each with its description from the catalog:
    how many rows had reached it by that time of day, how long after the stage before, how many were still
    waiting for it and since when, against the same time of day of the earlier days. The rows are the business
    date's, as they were at that time on each day: a run not started yet counts the same way on every day. The
    first stage that is clearly off is said first: released late (they waited for something upstream), released
    on time but not started (they wait for a slot), started but longer.
  * for each measure that is off, **the field that holds the change**: the one whose values that stand out hold
    most of it on the fewest rows (the region whose every run is late, rather than the application of which a
    third is, or the ten servers of that region); the others it is also seen on are named after it.
  * **what the related tables hold about what stands out**: the latest records of the last 7 days that the
    catalog's joins lead to (the changes made to that application, the alerts raised on those servers); for a
    field nothing joins, the records whose text mentions the value (a change that says it concerns that
    perimeter).

  * **the reference days your team compares with** (`agent.compare_against`: *yesterday, 1 week ago, 4 weeks
    ago* by default; any of yesterday, N days ago, N weeks ago, N months ago, 1 year ago, a date; weeks and
    months are the same weekday): each figure that stands out is given on those days too ("3 now, 1 yesterday,
    1 one week ago, 1 four weeks ago"). A figure that is **as usual against the last days and far from an older
    reference day** is said, with where: a change that is ten days old no longer shows against the last eight
    days, and does against four weeks ago. A question that names its own days ("compared with three months ago")
    gets them (`against`), each compared in full: what differs from that day, and where. On a Monday, "yesterday"
    is the Friday; a reference day with no data says so. A figure far from the last days and **the same as on
    the same weekday of the earlier weeks** is said to be what that weekday is, not a change (twice the volume
    every Monday).
  * **since when**: for what stands out, the earlier days that were already off the same way ("off since
    2026-09-17 (the 2 days before too)", or "new on this day").
  * **a lead followed once, in the same call**: when the rows wait at a stage where they do not usually, on one
    value of a field (the runs of one pool waiting for a slot, the orders of one country paid and not shipped),
    the tool asks the next question itself, whatever the question's scope left out:
    * `outside_the_scope`: **who else is there**. The rows outside the question's scope that share that value
      during the window, against the same window of the earlier days and by the scope's own fields: "on POOL =
      P1, the rows outside the scope during the window: 911 against 350 usually (above usual). Who they are:
      ENVIRONMENT = TEST (562 rows, none on the earlier days)"; or that nothing else has more rows there than
      usual. A row is there when its life overlaps the window (from its first stage to its last): a row's own
      time moves as it advances, and would count a day in progress and a finished one differently.
    * `the_rows_there`: **the same comparison over every row that has this value** (the business date kept, the
      scope's other conditions left out): whether all of them are held or only the question's, what lasts
      longer there and where (four servers of the pool three times slower), since when, and the related records
      about it (the alerts of those servers). `agent.compare_follow` (on) turns it off; it costs about as many
      queries again, and is not started once half of the call's time is spent.
  * **what is off on its own**: after the first late stage, fewer rows at the later stages are its wake; a stage
    whose rows take longer to reach it from the stage before (a run half longer once started), or are held there,
    is said separately: a late start does not explain a longer run. Rows that wait at a stage since less long
    than usual came late to it, and are not counted as held.

  The tool knows nothing of a kind of system: a table, its time field, its numeric fields, its fields of few
  values, its other time fields, what the catalog says of them and the joins it declares. The runs of a batch,
  orders (created, paid, shipped), tickets or requests are compared the same way; with a business-date label in
  the scope the rows are the business date's, else the rows of the window.

  Noise is kept out: a count of 13 against 8 where counts differ from one day to the next (a count that is the
  same every day has moved when it moves), an average over two rows, 10 s instead of 60 where the usual of all
  is an hour, a status (its values change as a row advances, and the earlier days are read as they ended), a
  field the runs not started do not have yet (their server), a value that holds nearly all the rows (the one kind
  of run there is: no place to look). Four servers of seven three times slower with the three others as usual is
  a place to look, though more than half of the values stand out. A value never seen on the earlier days stands
  out in a count when there are more rows in all (as many rows in all are rows that moved to it). A value that
  took the place of another (a new version of an application) is read against the history of the one it
  replaces: "2.0 (new, in place of 1.9: x3 its usual)". A weekend is read once. A window that starts the day
  before does not skip every other day. One measure can still be asked for its values in full (`measure:
  "avg(FIELD)"`, `"ratio(A, B)"`, `"count"`). The result stays within the room of a tool result (about 6,500
  characters), what it found first.
  **A scope written loosely is read as it was meant**: a condition on a time in `where` (the rows since 01:00
  today) would leave every earlier day empty: a date moves with each earlier day (on any time field, cast or cut
  to its day), what is no date (since now minus six hours) is left out and said, a condition between two fields
  or on the hour stays. `"APP" = 'a' OR "APP" = 'b' AND "ENV" = 'P'` is read with the alternatives of one field
  taken together (in SQL the AND binds first, and 'a' would be read over every environment and every day). A
  condition that holds only while a row is in progress (`"STATUS" = 'QUEUED'`: no row of the earlier days has
  it) is left out and said: the stages already say how many rows wait at each. A state written as a
  business-date label, a subquery, or a scope that matches nothing are refused with how to write it. **A
  business date is the one of the day asked about**: on a window that ended days ago, the label D-1 is that
  day's own, and each earlier day's own from there. When nothing stands out, the result says to answer that
  (`next`), so that a question whose premise is wrong is not investigated for thirty calls.
  **What one call costs**: about ten small aggregations per field (the window, the 8 earlier days, the reference
  days), so about a hundred for nine fields, each filtered on the scope and pushed down to OpenSearch, three at a
  time (`agent.compare_threads`; 1 on a busy cluster); a lead followed adds about sixty. After
  `agent.compare_seconds` (45) it reads no further field and answers with what it has. With osagg 0.2.13 a call
  takes 4 to 6 seconds on a hundred thousand rows, 8 to 10 when it follows a lead.
* **`compare_logs`** (0.9): **what do the logs say that they do not usually?** Application logs, batch logs,
  events in an OpenSearch index (or any table with a time field and a field of text): the lines of the window
  (the quiet levels, INFO and DEBUG, left out unless asked) are grouped into **patterns**, what changes from one
  line to the next left out: the numbers, the times, the ids, the names written as identifiers
  (`GC overhead on node105: heap 97% used` and `... node107: heap 95% used` are one pattern; a list of names
  is one name, a line cut in the middle of its list the same pattern), the quoted values. Each pattern is counted
  against the same window of the 8 earlier days that have data, and said when it is:
  * **new** (none on the earlier days; from 2 lines for an error, 5 for a warning), **far above its usual**
    (twice, and beyond the day-to-day noise), or **rare** (there on fewer than half the earlier days: "there on
    only 1 of the earlier days (2026-08-07 with 63)": a weekly job, or the start of something);
  * as frequent as usual but **with numbers far from their usual**: each number of a line is compared by its
    place, named by the words around it ("its number \"after [#] min\" is 60 against 30 usually (x2)"): the same
    slow write every night, 40 s tonight against 8 s;
  * **gone** (there on most earlier days, none now: a heartbeat that stopped), and **as every day** (a warning
    that comes every night is no finding, and is said to be one);
  * with **where its lines come from**, counted: the values of the table's fields of few values (the servers, the
    applications, the steps, the loggers), and the names the lines hold when they are a few (written back in
    the pattern when nearly all of its lines hold one: `no free slot on GRID_EU_STD for <name>`); when
    (its first and last line); an example; the errors first, then the most lines.

  The patterns are found from up to 450 lines of each level read in each window (its latest of each third),
  scaled to the lines the window has; the ones that are said are then **counted line by line** in the database
  (a piece of text all their lines hold), with their first and last line and where they come from counted by
  field: a burst at the end of the window does not lean the counts or the places. A big table: after
  40 seconds the counting stops and the rest is said to be estimated. The scope (`where`) is written as for
  `compare_groups` (a business-date label or date moves with each earlier day); `against` gives each pattern on
  reference days too. Nothing in it knows a kind of log: the message field is the text field of the table (the
  one named like a message first), the level field the one named like a level. The picture of a question names
  the log tables of its parts and their fields (*Their logs*).
* **`system_links`**: what the System map says of any part by its name (what it is, what it is part of and
  consists of, its interactions both ways, where its kind is in the data): to go from the part that looks wrong to
  what it depends on, and to what depends on it. The *technical* route offers it too.
* **Five steps**, in this order: the facts in one call (`compare_groups` on the question's table and scope, from
  the start of the runs to now); the reading of its stages (the first that is clearly off says what kind of
  problem it is, and fewer rows at the stages after it are its wake, while a stage off on its own is a second
  finding to explain: released late, look upstream; waiting for a slot, who holds it is in the same result,
  `outside_the_scope` and `the_rows_there`; longer, look at the steps, the servers, the version, the volume);
  why (the related records it gives, what those parts depend
  on, the health of their servers and services, their logs, the changes before it, what the team wrote of such a
  day); the
  check of the cause (it must cover the same runs and the same time, and what is not affected must be free of it;
  what else happened and does not match is said to be ruled out; a day the team documented, with the effect it
  documented, is the explanation); then the answer: what is wrong with its figures against usual, where, since
  when, the cause with the record or the figure that shows it, what was ruled out, what could not be checked.
* **Twice the calls** of an answer (`agent.max_steps`), and the reminder to conclude two calls before the end.
  The calls are kept for what is not yet known: the third query of an answer that differs from earlier ones only
  by its dates (the same query once per day) is sent back with how to get every day at once (one query grouped by
  day, or `compare_groups`), and eight tool calls at most are run from one message of the model.
* **A check of what is blamed**: a part of the system the answer gives as the cause must be tied to the question's
  parts, by the System map within two steps or by a result of the answer's own queries on those parts. A part
  that is neither (the servers of another pool that had an alert that night) is sent back once, then marked under
  the answer.
* **Investigation paths**: an investigation marked *Helpful* keeps its path, written generic by the LLM in the
  background: the kind of problem, the kind of cause, the checks in their order (tools, tables, fields and metrics
  by name; no value of that one case), what confirms the cause, what was ruled out. It waits in *To review* with
  the answers marked Helpful (*Investigation path*; an admin corrects, confirms or rejects it) and in *Learned by
  the agent*. Once confirmed it is given with the next investigations of that kind of problem. One symptom has
  several known causes ("the batch is late": a late feed, servers out of memory, a release, a licence...): each
  is its own path, and they come together, the closest and the most often found first, three with their steps and
  the others with their cause and what confirms it; the agent is told to find which one holds, with the check
  that tells them apart, and that another cause is possible. Nothing is kept when the answer found no cause.
* **The path of every answer marked Helpful** (0.9): the same learning for a small request as for a big one. A
  count, an extract, a check or a confirmation marked *Helpful* keeps, with its query, **its path**: the data it
  used (each table with the fields its queries name, each metric with its labels) and its steps in their order
  (the tool, what it was asked on, the shape of the query). It is read from the answer itself, without the LLM,
  and holds no value of that one case: the dates, names and numbers of the queries are left out, and so are the
  steps that failed. An answer that ran no query to keep (a health check, a comparison with usual, a comparison
  of groups) is learned **as its path** (*path (no query to run)*); one that only looked things up teaches
  nothing. The path is shown in *To review* and in *Learned by the agent* under the query, and given to the agent
  with the learned answer for the next similar question (`its path: ...`), so that it goes to the same tables,
  fields and metrics by the same steps. **An admin corrects it** in their own words in *Edit* (the path box under
  the query) before confirming the answer; emptied, it goes back to what the answer did; what an admin wrote
  stays when the same question is later answered another way. A path is given only to who may query its
  database, like every learned answer.

**What to prepare** (the more of it, the less the agent has to discover query by query):

* *Categories*: the families, the applications, and your own categories (server, pool, service, feed...) with the
  field names their values are read from (`categories.fields`: the same pattern covers the index field and the
  metric label), and what is **part of** what (an application of a family, a server of a pool).
* *System map*: the **interactions** between parts, with a few words each (which jobs, which step). The daily
  learning proposes the ones your documents state (below).
* *Catalog*: for each index its `time_field`, its `relationships` (to: another index, keys: the fields that
  join them: `compare_groups` follows them to the changes of the application or the alerts of the servers that
  stand out) and, on the field that holds a usual value, `usual_of: <the measured field>` (an average duration
  kept on each run: `AVG_DURATION: {usual_of: DURATION}`); **a description of each time field** (when a run was
  released: "when its feeds and upstream jobs were done"; started: "when it got a slot"; ended): the stages are
  given with those words, and they say what a late stage waits for; the `relationships` between metric labels and
  index fields; the health `checks`.
* *Documents and guides*: how a night goes, what waits for what, the calendar (month end, maintenance windows),
  what each alert means. They are searched, and read for interactions.

**What is still missing** is listed for you, without the LLM: `superset supagent check-system` counts what the
agent knows of the system (per category: the values, those that are part of something, those with interactions,
the fields and metric labels they are read from; the interactions by kind; per table of the catalog: its time
field, its joins, its usual values; the health checks; the paths) and says in words what it does not find: a
category whose values interact on the map but are read from no field, values that were left with no interaction
while others of their category have some, a table with no time field, a field named like a usual value
(`AVG_...`, `USUAL_...`) whose measured field is not said, no join between the tables, no health check, what waits
in *To review*. `--question "..."` adds what the agent is given for that question, the parts it names of which
nothing is said, and the words it writes as names (`ABC_DEF`) that are neither a value of the categories nor a
table, a field, a metric or a value the agent learned. Admins see the same list on the System map page (*N points
to complete for investigations*).

**Interactions proposed from your texts** (`learn.interactions`, on): with the daily learning the LLM reads each
document, guide, Context page and team note next to the names of the known parts it mentions, and proposes how
those interact (depends on, runs on, reads from, sends data to, calls, triggers, monitors), each with the sentence
that says so. A proposal is kept only when that sentence is in the text word for word and both parts are named
there; it waits in *To review* (with its sentence) and is neither drawn on the map nor followed by an
investigation before an admin approves it; a rejected one is never proposed again; a text is read once.
`superset supagent interactions` runs the pass at once (`--again` reads every text again, after many new values).

**Interactions the logs show** (0.9, `learn.interactions_logs`, on; no LLM): a scheduler writes what a run waits for
("APP_B.EU.02 still waiting for its inputs after 40 min: APP_A.EU, MD_EOD_RATES"), an application what it calls
("request to MDCACHE took 840 ms") or where it writes ("commit to RESULTS_DB took 3.2 s"). With the classification,
the recent lines of each log table (a time field, a text field and a field of a category's values: its
application) are read, spread over each hour of the last 14 days (the lines of the levels that are not quiet
too), and grouped into patterns; the patterns that state an interaction are then read whole (their own lines,
the first and the last of each day). A line ties the part it
comes from to the parts it names (the map's names, and the identifiers that start with one: a job of an
application), the kind read in its words (waits for, inputs: depends on; calls, requests: calls; reads, loads:
reads from; writes, publishes, commits: sends data to). A line that states no interaction (a GC pause on a server,
no free slot) proposes nothing; a kind the map already has ties only the categories it ties there (an application
calls services: a pool named in the same line is not something it calls). A pair seen on 5 lines and 2 days at
least waits in *To review* with its evidence ("18 lines of app_logs on 3 of the last 14 days, such as ..."), never
drawn nor followed before an admin approves it; one drawn, proposed or rejected already is never proposed again.
The step keeps to its time (`learn.interactions_logs_seconds`, 120 s), checked before each of its queries: up to
about 900 small queries per log table (729 for the simulated platform's 14 days; some search a piece of text in the
messages), the ones left over not sent (what was read is used; the next night goes on). Not timed on a large
index: on a big or shared cluster, lower it or switch the step off.
On a simulated batch platform, from 14 days of its logs, it found the 18 real dependencies between its applications
and none that was not (16 of the 18 from 7 days).

**Every interaction explained** (0.9): a **short explanation** (a few words from the first part's side: *waits
for the positions of its perimeter*, *writes its results there*) and a **long one**, what to do when an
investigation follows it (what to check on the other part in the same window and for the same perimeter, what a
problem there does here). The LLM writes both with each interaction it reads in a text; for the others (drawn by
an admin, older ones) the classification's step *interactions explained* writes them from what is known of the
two parts, the sentence that states it and the Context sentences that name both. Only an empty explanation is
written: what an admin wrote stays, and a link says who explained it (*Explained by the AI*, *by alice and the
AI*). On the System map the lines carry no text: **a click on a line** (or on its name in a part's panel) shows
its short explanation, the long one folded under *What to do when following it*, who explained it and the
sentence it was read in; an admin corrects both there, in the new-interaction form, or in *To review* before
approving a proposal. The agent gets them: the short ones with the system around a question, the long ones of the
question's parts in it too (*What to do when following them*, within its room), and both from `system_links`.

**New, or every night?** `check_health` says of each breach on how many of the seven previous days the same
series breached the same check in the same window (`earlier_days`), marks the ones that do so on most days
(`usual: true`) and lists the new ones first: an alert that fires every night is not what changed today. Only the
checks that breached are run again. `compare_to_usual` gives each series on the team's reference days too
(`then`: its average over the same window yesterday, a week ago, four weeks ago, or on the days asked with
`against`). `promql_query` does the same for a level: a query of a few series (12 at
most, over two days at most) gives each one what it was over the same window of the 7 previous days (`usual_avg`,
`usual_max`) and says so in words (`against_usual`: "every series is as on the same window of the 7 previous
days: these levels are their usual, not a change", or which series differ): a pool that is full every night and a
queue that is as long every night are not causes.

Also in 0.9: `compare_to_usual` refuses a counter read as it is (its value only grows: it says to compare its rate
or its increase) and says when a value far from its median is still within what the earlier weeks differ by; the
times of the metric tools ("now-6h") follow `agent.now` when an admin pinned it.

## The work plan of a big request (0.9.2)

A big request (an investigation, a question of many parts, several charts and a dashboard, a request of 60 words or
more) gets a work plan the system keeps outside the conversation, so a long answer loses neither its context nor the
work left to do (`agent.ledger`, on):

* the agent writes the request's tasks first with the tool `work_plan`, sets the one it works on *in progress*, and
  each one *done* with a line of what it found, or *dropped* with why;
* the system attaches what each tool returned (a line: the rows, the conclusion of a comparison, the error) to the
  task in progress: the results are the tools', never the model's words;
* an investigation starts with its steps as tasks (the facts, where, why, the check of the cause, what changed
  behind it), and each finding of `compare_groups` becomes a task: explain it or rule it out; a step the agent
  writes again in its own words ("The facts: compare_groups on the night jobs") is that step, not a new task;
* plan updates go with the next tool call, not as calls of their own;
* every few calls the agent is reminded of the plan; it gets the plan again with its last calls and when the
  conversation was shortened (the model's context full);
* before the answer, once: its own tasks with no result, the findings the answer neither names nor rules out, and an
  investigation's open step "what changed behind the cause" are sent back (do them, or say why not);
* the chat shows the plan as a checklist under the answer (open while the agent works), and "continue" in the next
  message takes up the tasks left, with the notes of the done ones.

## Checks of an answer before it is shown (0.9.2)

On top of the checks of the earlier versions (the numbers come from the results, the team's rules are applied, a
follow-up keeps its conditions, a cause is tied to the question's parts):

* **Names and times no tool gave**: a follow-up may restate the chat without a query, but not when it presents names
  (bold, list items, a table's first column, identifiers) or times of day that neither the previous answer nor the
  question holds ("Which traders work on it?" answered with names no result gave).
* **A tool call made compulsory** (`agent.force_tool`, on): an answer that still gives figures, names or times no tool
  returned, with no query run in it, or a query written out and not run, is sent back once with the next call made
  compulsory (`tool_choice` "required"; a server that refuses it is asked with "auto").
* **A query written and not run is no answer**, even without figures ("The SQL query used: ..."), unless the
  question asks for the query itself.
* **Asked back, not guessed** (`agent.ask_unclear`, on): a question that names one thing several values match ("the
  options book" when five books are options books; "the pricer" for a day's data) or that starts a conversation with
  something never said ("show me the late ones") is answered with one short question naming the candidates. A name
  before a noun ("the <APP> jobs"), a noun before a noun ("the most job failures"), a value of any field the noun
  names already said, words that together name one value ("the official PnL report") or a day said in another part
  of the message never make it ask.
* **The subject a follow-up names**: "how many trades of that desk were cancelled", "that desk's PnL" keep only the
  conditions on that subject, not the narrower ones of the previous answer (voice trades, one trader), also when the
  previous answer only selected it ("which desk does the first one work on?"); "of them" keeps them all.
* **A follow-up that names a value no query used**: "And the flash PnL?" after the official PnL needs its own query
  (FLASH is a value of a field of the table just read that no query, question or answer of the exchange used): no
  answer from the chat, and a tool call is made compulsory if it comes back without one.
* **The period of a query**: the question's period must be on the time its words name ("orders placed from ... to
  ..." on the orders' time), else on the table's time field. A JOIN with the period on one of its tables passes (the
  join keeps the other tables' rows of those); a date of the same event (ORDER_DATE for ORDER_TIME) and the date the
  answer a follow-up continues put its period on count as the table's time, and so does any of a table's own dates
  when its time field only says when the record was indexed (@timestamp).
* **A term defined as a relation between rows** (`agent.definition_links`, on): when the question says a term the
  glossary defines as a relation ("the refunds of those orders") and the answer read the tables apart (no JOIN, no
  key IN (SELECT ...)), the answer is sent back once to link them on their key, the period on the first part. By
  code, no LLM call.
* **Metrics**: "were there any restarts that day?" counts events (increase), not samples; a query with no time
  condition that finds nothing is told that it read only the backend's default window (the last 24 h) and where the
  metric's data begins and ends, so that "no data" is never concluded from it.
* **What a query shows by its own text** (before it runs, or after the answer): two result columns computing the same
  aggregate under different names (a condition lost: "SUM(x) AS errors, SUM(x) AS total"); a time of day read from
  hour buckets and given as the moment ("04:00" for a peak at 04:26).
* **Saved charts**: "make it a pie chart" changes the saved chart (Superset's `update_chart` otherwise writes an
  unsaved preview); an answer that says a chart was changed when only a preview was made is marked.
* Dates and times given with the question are no figures (a made-up "43" is not grounded by "10:43"), and what the
  model says about a check before its corrected answer ("here is the corrected answer:") is cut.
* **0.9.7**, each a setting (on), by code:
  * a query that found nothing for a value its field does not hold, when another field of its tables holds it
    ("EMEA" is a region, the query filtered the country): that field is named to the agent, told to run the query
    again on it rather than answer a count of 0 (`agent.value_elsewhere`);
  * a share whose whole was read through an inner join with the part's table (the whole kept only its rows that have
    a part) is sent back once (`agent.share_join_check`);
  * a follow-up that names no period keeps the chat's: when its queries read from more than a day before the chat's
    days and none starts inside them, the answer is sent back once (`agent.period_window_check`; not when the question
    asks for a comparison or for what is usual);
  * a query whose WHERE puts a condition on the table a LEFT JOIN keeps optional (`WHERE r."STATUS" = 'OPEN'` after
    `LEFT JOIN returns r`: the rows without a return dropped, as by an inner join) is sent back before it runs, with
    the two ways to write it (the condition in the join's ON, or inside the aggregate with CASE WHEN); sent again
    unchanged, it runs (`agent.outer_join_check`);
  * an answer that shows a query as the one behind its figures when no call ran it (its figures came from other
    queries) is sent back once to run it or to show the queries run (`agent.shown_sql_check`); a template with
    placeholders, the query run written otherwise, and a question that asks for the SQL are not judged;
  * the period check reads an end written `BETWEEN '<first day>' AND '<last day>'` or `<= '<last day>'` on a field
    of days as ending with that day (it was read as that day's midnight: the query sent back as missing the day).
* **A test, off: the definition of a term** (`agent.definition_check`): when a question uses a term the glossary
  defines with how to compute it, one short LLM call compares the definition with the answer's queries. Measured on
  202 stored answers of the end-to-end suite: it flags 16 of the 33 wrong ones, and 55 of the 169 right ones (most of
  them queries that ignore a rule with no effect that day, such as a restatement on a day without any): it stays off.

## Investigations: the inputs, their logs, the records (0.9.3)

* When the rows of the first comparison were late before they were ready (the first stage off comes before the one
  at which they start to run), they waited for their inputs: the inputs of the parts in the comparison's scope, two
  steps up the System map, come with its result (`agent.inputs_walk`), with what those inputs' logs say that they do
  not usually (`agent.inputs_logs`: `compare_logs` called by the system, first where the change is concentrated, then
  everywhere, three calls at most; what is there every day is left out). An answer that then blames a pool's
  capacity (slots, a full queue) is sent back once to follow the inputs.
* `records_about(names, until, days)`: what was recorded on the parts named (changes, releases, restarts, alerts,
  incidents: every record table of the data dictionary, by its keyword fields and its text) over the days before the
  effect began; the agent is asked to give it the parts it blames, not only the applications of the question.
* The calendar facts of the days an investigation looks at (`agent.calendar_facts`): the n-th weekday of the month,
  the last business day of the month, quarter or year, the first business day... are searched in the team's
  knowledge, and what literally speaks of such a day comes with the question.
* More checks of an answer: a share of rows ("what share of the revenue was refunded") counted from two tables apart
  is sent back to count the part within the rows; a SUM, AVG or COUNT over a join that repeats the rows it sums is
  sent back before it runs (`agent.join_check`).
* Long work: from `agent.compact_at` prompt tokens the older tool results are cut to their first lines and the work
  plan given again; a turn that only keeps the plan does not use up a call; out of calls, the answer is what the
  plan's notes say was found.

## The subjects of a chat (0.8)

A chat often follows one subject over several questions, then changes subject, then comes back. Each question now
belongs to a subject (the chat shows a thin line where one starts or comes back), and its answer is given the
messages of that subject only: from its start (the first exchange, what the follow-ups refer to; the exchanges in
between shortened; the last three in full; 24,000 characters at most), never the other subjects' messages.

* **The same subject**: a reply to the agent's question, a short completion ("Only PROD."), a question that starts
  with *and*, *also*, *what about*, *same*..., one that refers to the answer (*that*, *those*, *it*), another day,
  period or value for the same thing, or a question about the same data (its named values, the tables the resolver
  says it needs and the tables the subject's answers read, its words).
* **A new subject**: the question says so (*another question*, *autre sujet*), or it is about other data with
  nothing in common with the chat.
* **Back to an earlier subject**: the question is about that subject's data (or says *back to...*).
* When the words cannot tell, one short LLM call (30 s at most) says which subject the question continues; not sure,
  the same subject: more context costs tokens, less context costs right answers.

Within a subject, a follow-up for another day ("And on the 23rd?", "Et le 23 ?", "And the day before?", "la
veille") is the previous question for that day: the day is read from the one named before, the answer gets its own
query with the previous question's conditions, and the period check reads the earlier question with the new day in
place (its "shipped on", its "during the night" kept). "Back to …" takes the scope of the question it goes back to,
not the last answer's conditions.

`agent.subjects=false`: the last exchanges of the chat, as before 0.8.

## Notes (0.7)

What a meeting decided, a fact the team must not lose: any user of the agent writes it down in a few seconds.

* **Where**: the chat's **Notes** button (on every Superset page, in the panel too): write (Ctrl+Enter saves),
  search, read the team's notes and the catalog's; or type `/note ...` in the question box (for the team) or
  `/mynote ...` (for you): saved at once, the LLM is not asked. *Data dictionary → Knowledge → Notes* lists them
  with pages.
* **Who reads them**: a team note, every user of the agent; a personal one, its author only (an admin does not
  see it). Its author changes or deletes it; an admin may change, pin (first for everyone) or delete a team note,
  or make a **catalog entry** of it (classification note: verified from then on).
* **The agent** finds the notes like the documents (the knowledge search, and `search_notes` with words and days
  for "what did we decide on Monday"), and always says whose note it is and of which day: a note is **not
  verified**. It is never a team rule, and never the source of a query's condition (the check of conditions
  leaves note lines out). The daily classification includes team notes.
* **The agent as a notes assistant**: ask it in the chat, in your words: "note that the ops meeting moved the
  express orders to FASTPOST from 18 September 14:00", "add to my note about the carriers that QUICKSHIP is back
  on the 21st", "show my notes of last week", "undo the last change to that note", "delete my note about the
  carriers review". It acts as you, with the page's rights: it reads the team's notes and your own, writes a
  team note (or a personal one when you say "for me", "my note", "personal"), changes your notes (an admin, the
  team's too) and keeps each note's earlier versions (`undo` puts the last one back). It deletes a note only in
  its answer to your **yes**: it shows the note first and asks. A request about notes is given the notes tools
  only (no data queries), and an answer that says a note was saved, changed or deleted while no such tool call
  did it is sent back once, then marked "no note was ... in this answer".

## Charts and dashboards, looked at every night (0.7)

With the nightly Context build (`charts.scan`), the agent looks at the team's Superset charts as the learning
user, through Superset's own chart data API (the dataset's permissions and row-level security apply):

* **what the data did**: each chart's metrics per day over the last five weeks, with the chart's own dimensions
  and conditions, on the dataset's main time column; the last full day before "now" against the same weekday of
  the four weeks before, per series (median and median absolute deviation, as `compare_to_usual`): **high**,
  **low**, normal. A difference of a few events is not unusual; a series that is a count without a row on a day
  the data has counts 0 (no breach is 0 breaches); data that **stopped** (the dataset's own last day is before)
  is said as such, never as "low". A chart left out says why: raw records, no metric, no time column, a fixed
  period that ended, its dataset gone.
* **what it shows**, in words: written by the LLM from what the chart reads (its metrics and dimensions with the
  dictionary's descriptions, its conditions, its dashboards), marked AI-written, written again only when that
  changes; one Context facts page per dashboard (its charts, what each shows, the last check).
* **the agent** answers "is there anything unusual on the X dashboard?" with `chart_anomalies` (a dashboard, a
  chart, or every chart; `look_now` looks again as the user): only charts the user may see; on a dataset with
  row-level security for that user, a look now as them (written nowhere). The charts' pieces in the knowledge
  search and the dashboard pages say only whether something was unusual, never the figures.
* **gentle**: `charts.max_charts` (200, the charts on dashboards first), `charts.minutes` (20),
  `charts.max_requests_per_minute` (12 per database), one query per dataset for its first and last day; a
  database that answers it is overloaded (a circuit breaker, 429...) `learn.stop_after_errors` times in a row is
  left for the next night; Stop; the LLM after the people, `charts.max_llm_calls` (40) a night.
  `superset supagent charts [--scan] [--understand] [--chart N]` runs it now and prints what was found.

## Learning from the chats

* **Learned answers** (0.2.2): only an answer marked *Helpful* is learned: its final successful
  query (SQL, PromQL or chart), with its time and size, under a short generic question the
  agent writes (no ids, dates or names of one case; the user's own words are not kept). If the
  agent finds the same question already learned, the answer joins it (one more *Helpful*)
  instead of making a duplicate. It is listed as *helpful, to review*; an admin confirms or
  rejects it in *Data dictionary → Learned*. *Not helpful* (or taking *Helpful* back)
  withdraws it, unless an admin confirmed it. A similar question of anyone in the team starts
  from the confirmed ones first, then the helpful ones, on the databases the user may query.
  The first answer of a chat names it the same way (a 2-6 word generic title).
* **Ranked by what happened** (0.6): after every answer, the items its prompt was given (learned
  answers, catalog entries, memories, documents, Context pages), the tables its queries read, and the
  learned queries it ran again (and whether they worked) are recorded. Each learned item's usefulness
  comes from what people said of the answers it was given to (Helpful, Not helpful): the learned answers
  proposed for a question follow it, one that people keep saying is wrong is no longer proposed (unless
  an admin confirmed it), and *Data dictionary → Learned by the agent* lists them most useful first with
  their reasons; one unused for 90 days says so (retire it there).
* **Search your own chats** (0.6): the box above the conversations finds a user's own earlier chats (the
  knowledge store: every word typed, or close in meaning, `search.chat_box_similarity`; else the words in
  the messages) and opens the one chosen on the message found.
* **Where the data was** (0.3, `learn.associations`): after each answer, the words of the
  question and the metrics or indices its successful queries read; the next questions with those
  words find them first. *Not helpful* takes them back; one that sent the agent to data that was
  not there (an error, no rows, while the answer came from elsewhere) loses a use; one no answer
  used for 60 days, or to a metric or index that is gone, is not used. *Data dictionary → Learned
  by the agent → Where the data of the questions was* (0.7) shows them one row per table: the
  words that led there, a word that also led to other tables or databases said so (such a word
  alone does not say where the data is), the answers and the Helpful among them, with a search, a
  database filter and pages; an admin's *Wrong* takes a word away from a table.
  `learn.associations = false` switches this off. Learned answers and memories that name a metric
  or index that no longer exists are not given to the agent. Measured (0.7, the lab's two
  benchmarks, the questions of one half never teaching): "Where the data is" finds the right table
  first (MRR) 0.45-0.53 without what the answers taught, 0.82-0.88 with it; weighting the Helpful
  answers more, a word's specificity, two-word phrases, a cap per table, or the tables of the most
  similar earlier questions (meaning) did no better on both halves, so the learning stays as it is.
* **What users state**: a message that tells something about the data ("KO means failed") is read
  for durable facts and rules like the explicit ones below (team ones wait for an admin). So is
  the answer to a question the agent asked back ("the killed jobs too": what the word meant), and
  the reason given with *Not helpful* (the chat asks what was wrong, optional): the admins see the
  reasons (`superset supagent gaps`), and what they say about the data is proposed to the memory.
* **Query timings** per kind of query (values replaced by `?`) and table or metric: the agent is
  told which way is fast. The page shows each query whole, with its last error; admins also
  see the last one as it ran.
* **The limits of osagg and promagg**: they are not full SQL engines. The agent is told what
  each can run (in its instructions, and next to each database it lists): filters and
  aggregates pushed down, the latest per key with `GROUP BY` + `MAX`, pairs of values as
  `(A = x AND B = y) OR ...`, no subquery, `WITH`, window function or self-join over raw rows,
  work in steps with `WHERE key IN (...)`. A query osagg cannot push down may read at most
  `agent.osagg_max_scan_rows` raw documents (20,000): above, osagg refuses it at once with the
  reason (it counts before reading), and the refusal tells the agent how to rewrite it.
* **Answers come from the tools**: the knowledge given with a question is a summary, never an
  answer. An answer written with no tool call, or showing results (a JSON block, a table of
  numbers, "SQL run") that no query returned, goes back to the model once to be done with the
  tools. `SUM(value)` or `AVG(value)` of a counter (its value is cumulative) is refused before it
  runs, with `rate` / `increase` and the catalog's formulas for that metric.
* **Big results** reach the LLM as a summary (row count, columns, the first 25 rows, min / max /
  average / sum of the numbers, the most frequent values) unless the question asks for every row; the user still gets every row in the table, chart and files.
  Reading a metric of more than 50,000 series without aggregation is refused with advice.
* **Memory**: when a question says *always*, *from now on*, *remember*, *by default*,
  *toujours*, *désormais*, *retiens*... or an answer is marked *Helpful*, the LLM extracts the
  durable points: a user's preferences (used at once, in that user's answers only) and the
  team's rules and facts (used after an admin approves them, `memory.team_approval`). A message
  that tells something ("STATUS_INFO = KO means the job failed") is read the same way. Every
  question gets at most `memory.prompt_chars` characters of them (rules, then preferences, then
  facts); the facts left out are still found by the knowledge search. Users see and delete
  theirs with the chat's *Memory* button; admins review the team's in *Data dictionary → To review*.

### A second, independent computation (0.7, a test: off)

`agent.cross_check` (off): when the classic agent answers with figures from its own queries, the governed
pipeline computes the same question its own way, and the answer says so when its figures differ from the
answer's headline figures. Measured on the lab's 112 labelled classic answers of the domain benchmark (56
questions; 21 answers wrong): it decided 45% of them (the governed side gives the rest to the classic agent or
asks back); it disagreed with 4 of the 21 wrong answers (19%) and with 12 of the 91 right ones (13%): a
disagreement meant a wrong answer 1 time in 4, and an agreement a right one 85% of the time (81% without the
check), for 24 s more per answer (median). Not worth it as it is: it stays off.

## Measuring it

**LLM usage** (admins: the tab next to *Settings*): every call to the LLM, recorded with what it was for
(the chat's answers, the daily learning, the Context, the memory, the learned answers, the agent
catalog, tidying, tests), for whom, its model, its context size, the tokens written, the share from the
LLM server's prompt cache, its time and whether it failed. For a period (24 hours, 7, 30 or 90 days, or
dates; by hour or by day): totals, tokens or calls over time by task, per person, per task, per model,
the answers (time, LLM and tool calls per answer, sent back by the checks, marked), the biggest
contexts and the slowest answers. Kept `usage.keep_days` days (90).

The commands also say:

* `superset supagent stats [--days 7]`: where the time of the answers goes (LLM and tools), the
  LLM calls and tool calls per answer, the prompt sizes, the share the LLM server's prompt cache
  saved, the slowest answers.
* `superset supagent evaluate`: does "Where the data is" find the data of the answers users
  marked *Helpful* (hit@1, hit@3, mean reciprocal rank, and the ones it misses)? Also measured
  after each learning run (in its statistics): it tells whether the learning improves.
* `superset supagent gaps [--days 30]`: the questions not answered well (marked *Not helpful*,
  failed, no data found for their words) and the learned answers about data that is gone: what to
  add to the dictionary (synonyms, descriptions) or the catalog.
* `superset supagent test-llm --profile`: the LLM server's answer time with and without thinking,
  tool calls, and whether its prompt cache works.

## Knowledge search

Every question comes with the `search.top_k` pieces of knowledge that match it best (at most
`search.prompt_chars` characters), and the agent can search more (`search_knowledge`). The
pieces are the learned metrics and indices, the catalog's rules, notes, glossary terms and formulas,
the learned answers, the memories, the documents, the Context pages and Superset's charts and
dashboards. They are found:

* by **words**: PostgreSQL full-text search, built in (other databases: counted in Python);
* by **meaning** when `embed.model` is set: vectors of an OpenAI-compatible embedding endpoint
  (e.g. `bge-m3`, named exactly as the gateway lists it; `embed.base_url`, empty: the LLM's; same
  authentication as the LLM, middleware included: tested in the lab through a mock of the company
  middleware), stored in Superset's
  database as float16 (2 KB per piece with 1,024 dimensions) and searched in memory, or in a
  **Qdrant** server (`search.vector_store = qdrant`, `qdrant.url`);

and the two rankings are fused. A piece found by meaning only must be close enough (cosine 0.35
at least, and within 0.2 of the closest piece): a weak neighbour is noise, not knowledge; each
result of `search_knowledge` says which search found it. A user only finds what they may see: pieces about databases
they may query, the team's pieces and their own memories; the filter is applied before
ranking. Pieces follow their origin at once: a description written in the Data dictionary, a
catalog entry saved, deleted, restored or imported, a memory, a document, a Context page: its
pieces are written and their vectors computed straight away (more than 64 at once: at the next
indexing, hourly, `embed.per_run` at a time). Each glossary term is its own piece. A change also
makes every web server and worker read the dictionary, the catalog and what not to use again at
its next question (a stamp in Superset's database). A description the catalog no longer gives is
taken back from the dictionary, unless a person wrote another one since.

`superset supagent check-knowledge` says whether everything the team put in is given to the agent:
pieces out of step or without a vector, catalog entries ignored (invalid) or in conflict, names
the catalog describes that the dictionary does not have (misspelled, or not learned yet: their text
reaches nothing), rules not given in full (the first 30, 1,500 characters each, are in the
instructions; the others are found by the search), team memories and learned answers waiting for
an admin, documents that could not be read. Exit code 1 when there is a problem.

### Misspelled words, documents cut at their sections (0.9.6)

* **A word no piece holds is read as the knowledge spells it** (`search.spelling`, on): a word of 5 letters at
  least, letters only (a name or an identifier keeps its own near-spelling search), that no piece the user may see
  holds is read as the known word one typing slip away: a letter missing or typed twice, two letters swapped, a key
  next to it, a vowel for another; never the first letter; the slip looked for in the word's stem first; the one
  most pieces hold. Two words typed apart are read as the word they make when one of them is unknown or the
  knowledge never has them side by side ("wo rking", not "set up"); a word that is two known words run together as
  those two when some piece has them side by side. A word some piece holds as typed is never changed. The search
  says it: `search_knowledge` gives `searched_for` and `spelling`, the chat's step shows "Searched for: … 'refunnd'
  read as 'refund'", the Data dictionary's search too, and the agent's background knowledge names the words it
  read otherwise. Known means held by a piece the user may see in the store's live index (a word written a minute
  ago counts); the candidates come from the store's list of words (built with it, kept in step).
* **Documents cut at their sections**: a Markdown text (a document's page, a repository's file, a web or a
  Confluence page whose headings now stay headings, a Context page, a guide) is cut at its headings first, the
  sections that follow together while they fit, each piece titled with the headings it is under ("Bulk API ›
  Query parameters"); a repository's Markdown file is named by its front matter's title (or its first heading)
  with its path, its front matter not searched. Web and Confluence documents are cut again at their next reading
  (their text changes: their pieces and vectors are made again once).
* **Two pieces of one page at most** among a search's results (the room goes to other pages), one line per page in
  the background knowledge, and the agent reads the part of each piece its words are in. The terms of a glossary
  and the rules of an entry are each a piece of their own and are not capped (0.9.7, `search.terms_uncapped`, on):
  two terms a question uses that the same glossary defines both come with it. A page several documents read (a
  wiki's spaces whose pages link to each other, each read to the last page its links lead to) counts once (0.10.0):
  its sections come once, two pieces of it at most, whatever document read it.

Measured (lab) on 2,311 public documentation pages read as four documents, with 500 link texts written by the
docs' authors as questions, by words only: the right page among the ten first 81 → 90 out of 100 (first: 49 → 60);
with one word misspelled (a letter missing, doubled, swapped, a key next to it, a space inside, two words run
together) 39-47 → 80-86 (two slips in one word: 45 → 53, not modelled); three rare words scattered over a page (a
known-item test) 93 → 93. With an embedding model (a small one, on the same pages; the meaning of the query as
read): 87 → 93 (first: 59 → 66), misspelled (the same six kinds) 57-81 → 87-94. Correct English words absent from these pages: 49 of
300 read as a neighbour (shown, "read as").

### A cross-encoder reranker (0.6, optional)

`rerank.url` (empty: none): the first `rerank.depth` pieces the search found (40) are read with the question by a
reranker model served over HTTP (a cross-encoder reads the question and the piece together, which the words and
the vectors cannot), then ordered by both ranks, the search's and the reranker's (`rerank.weight`). APIs:
`rerank.api = jina` (Jina, Cohere, vLLM, llama.cpp's server with `--reranking`, Infinity) or `tei`
(text-embeddings-inference); `rerank.auth` none, token or the LLM's (on the same gateway as the embeddings). A
reranker that fails or answers later than `rerank.timeout` (2 s) is skipped for a minute: the search's own order.
The router never waits for it. Serve a multilingual model next to the embeddings (e.g. Qwen3-Reranker-0.6B or
bge-reranker-v2-m3), and measure it on your data before switching it on: on the lab at production size (64,016
objects, no learned answers yet), a generic multilingual cross-encoder (jina-reranker-v2-base-multilingual) made
the decider's ranking worse (MRR 0.535 to 0.49 with equal weights; worse with more weight), preferring the short,
on-topic descriptions of look-alike metrics over the real tables' pieces; on a CPU it also took 8.5 s per question.

### The knowledge store in PostgreSQL (0.6)

With PostgreSQL and its extensions **pgvector** (`vector`, 0.7 or later for `halfvec`), **pg_trgm** and **pg_textsearch**
(PostgreSQL 17 or 18; each extension is optional, the store uses those it finds), the search runs in PostgreSQL instead (`supagent/knowledge/pgstore.py`), three ways at once, the ranks fused:

* **words**: BM25 of pg_textsearch (a rare word counts more than a common one), on the words of each piece (names
  cut at `_` and at capitals, light stems, English and French stop words out); without pg_textsearch, PostgreSQL's
  full-text search with an index;
* **near spellings**: pg_trgm on the names and values of the data (metrics, indices, labels, fields, the values
  seen, synonyms, glossary terms): a name or a value typed with a typo or as a variant (`BILLNG`,
  `node_cpu_secnds_total`) still finds its table;
* **meaning**: the vectors of `embed.model` in an HNSW index (`halfvec`), so no process holds them in memory,
  however many pieces there are.

It also keeps **each user's chats** (their questions, the beginning of the answers, the tables they read; found by
their owner only: the tool `search_my_chats`, offered when a question refers to an earlier chat) and the **routes
people confirmed** (Helpful, an admin's confirmation, the reply to a question back): the governed decider counts
the tables that answered the questions most like a new one (`neighbors`, with the pieces found by near spelling as
`spelling`), and its gate learns how much to trust them.

The store is derived and can be wiped at any time: it lives in a schema of its own (`search.store_schema`, default
`supagent_store`) in Superset's database, or in another PostgreSQL (`search.store_uri`); `superset supagent init`
builds it the first time it finds the extensions, `superset supagent store rebuild` builds a new version beside the
one in use and then switches to it, `store wipe` drops the schema (the search of 0.5 answers until the next
rebuild), `store status` shows the extensions, their versions, the size and the warnings, `store search` searches it
as a user would. It follows the pieces as they change, hourly for the chats, routes and names, and is built again
when the embedding model changes. Its connections are its own (autocommit, closed after use). `search.store = off`
goes back to the search of 0.5 without touching anything else, and the vectors stay in `supagent_chunk`, so going
back to 0.5.4 needs no new embedding. Settings: `search.store`, `search.store_uri`, `search.store_schema`,
`search.bm25`, `search.chats`, `search.chat_days`, `embed.query_instruction`.

**pg_textsearch before 0.6.1**: tested on PostgreSQL 18.3 with 0.5.0, a `ROLLBACK` after an error inside a
transaction can fail with `ResourceOwnerEnlarge called after release started` (pg_textsearch issue #247). That
happens in every session when the library is in `shared_preload_libraries`, and without it in sessions that touched
a BM25 index. The session is then stuck in its aborted transaction until it is closed. The store never runs a
transaction there, but Superset's own sessions do: do not preload 0.5.x, and upgrade to 1.x (it needs the preload
and has the fix). `store status` warns about it.

**Misspelled and hard questions** (0.10). The three ways (words, near spellings, meaning) are fused by their
scores; a question written as a sentence is fused by ranks, a list of keywords or a name by scores. A searched word
no piece holds is read as a word of the documents two typing slips away at most, and the names the documents write
(a host, a service, a metric) are found as typed, exactly or nearly. A **judge** decides whether a search is weak
(a word near the knowledge's words that nothing reads; a reranker's low score, `rerank.judge_floor`; without a
reranker, `search.judge_meaning_floor`, off): only then is the question written again once by the LLM (spelling
fixed, names kept) and both searches fused (`search.rewrite` = weak, the default; `search.rewrite_seconds`, 4 s,
then the first search alone; `off`: never). A question found well never waits for it. The words no piece holds
are named by the search tool only: the knowledge block given with each question keeps its room for the pieces.

**The System map in the search** (0.10). Each approved value of a category is a piece of its own: its description,
its other names, the category it is drawn inside, what it is part of and its parts, and every approved link it has,
both ways, with the link's short and long explanations ("Ledger sends to Vault (both ways): writes the settled
orders every night"). A question about a part or about how parts connect finds the map's own words beside the
documents, the metrics, the fields and the catalog. A value or a link added, approved, edited or removed: the map's
pieces are written again before the next search of every server process (0.10.1: a stamp in supagent_meta written
after the change's commit, read at most every 2 s; the chat's answers run in the Celery workers, which saw the change
only at the hourly indexing in 0.10.0). A proposed or rejected value or link is not searched.

## Documents and sites

Admins add documents (text, Markdown or HTML files) and web pages or whole sites (the pages
under the same address, up to a number of pages, read again every N days) in *Data dictionary →
Knowledge → Documents and sites*. Fetching is safe by default: http(s) only, `docs.max_kb` per page, 20 s per
request, redirects checked; only `docs.allowed_domains` are read (with none set, only public addresses: no
intranet, no localhost). PDF is not read (it would need a package Superset does not have).

**The site's certificate** (0.9.6.1): checked with the system's CAs (as before), or with a CA file (a PEM file
on every Superset host: the document's own, or `docs.ca_bundle` for every document, e.g. the company's root CA),
or not checked (*Edit*: certificate not checked; or `docs.verify_tls` off: the connection stays encrypted, the site
is not authenticated). A site whose certificate this server does not trust says so, with these two ways to read it.

**A site behind a sign-in** (0.8): a token (`Authorization: Bearer`), a user with a password or an app token
(Basic), or a token in a header of its own (e.g. `Private-Token`). The secret is kept encrypted with Superset's
SECRET_KEY, sent only to the document's own site (never after a redirect to another site), never shown on the page
nor written in a log or an error; an empty secret in Edit keeps the saved one, an address moved to another site
needs it again. A sign-in page or an HTTP 401/403 says "the site asked to sign in". What a sign-in reads becomes
searchable by everyone who can open the Data dictionary: use a token that only reads what they may see.

**Wikis and repositories** (0.8), detected from the address (or chosen: *Read as*):

* **Confluence** (Data Center / Server: `/display/SPACE/...`, `/pages/viewpage.action?pageId=`, `/spaces/SPACE/...`;
  Cloud: `/wiki/spaces/...`): the page and the pages under it, breadth first, or a whole space, through the REST
  API (the page's storage format, code macros and tables kept), up to the number of pages asked. The pages its
  links name are read too (0.10, 0.10.7), whichever way a link names them: by title in the storage format, by its
  address on the same wiki (`/display/SPACE/Title`, `/spaces/SPACE/pages/ID`, `viewpage.action?pageId=` or
  `?spaceKey=&title=`, a short link `/x/AbCd`), through the wiki's own URL as its API gives it (a wiki read through
  another name or address), over http or https, with or without the port, by address or by the page's id in the
  storage format. A link's full address is kept after its words when they do not say it.
* **Bitbucket** (Data Center: `/projects/P/repos/R/browse/...`, or its clone address `/scm/P/R.git` (0.9.6.2); Cloud:
  `bitbucket.org/ws/repo/src/...` or `bitbucket.org/ws/repo.git`): the text
  files of a folder (Markdown, txt, rst, adoc, HTML, YAML, JSON, CSV, config, XML, SQL), README and docs first, each
  at most `docs.max_kb`, through the REST API. **All the code** (0.9.6.1, *A repository: read*; the default since
  0.10.12): the source code too
  (Python, Java, Kotlin, Scala, Groovy, JavaScript, TypeScript, Go, Rust, C, C++, C#, Ruby, PHP, shell, PowerShell,
  Terraform, SQL, Dockerfile, Makefile, Jenkinsfile, build files, Puppet, Salt, PL/SQL...; a file without an
  extension when its first line is #!; 0.10.12: one asked for its documentation that has none has its code read),
  20,000 files listed (0.10.12; was 5,000), never the
  files that hold keys (`.env`, `*.pem`, `*.key`, `id_rsa`, `secrets.yaml`...) nor the vendored and built ones
  (`node_modules`, `vendor`, `dist`, `*.min.js`, lock files; in `build`, its scripts only). In every file a
  repository gives (its
  documentation too), a password, token or key given a value, a URL's password, a private key and cloud or git
  tokens are masked (`***`) before anything is kept. **Read
  again only as far as it changed** (0.9.6.1): the branch's last commit is kept with each file; the same commit,
  nothing is read; another one, only the files changed between the two commits (a deleted file removed), and the
  search makes again the pieces of those files only.
* Other addresses: the web pages under the same address.

**In the search** (0.8): each page is cut in its own pieces (a piece never mixes two pages; named after their
page since 0.9.6.1, so that a changed page makes again its pieces only), each with the page's address, so the agent finds the passage a question needs and names its page; they go in the knowledge store when
Superset's PostgreSQL has pgvector, pg_textsearch or pg_trgm (words, near spellings, meaning), else in the search of
0.5. The table says how many pieces each document has in the search.

**Pages** (0.10.7, on each document): every page read (its title and address, its space, its size, how many links
and images it has), the pages not read and why (not readable: 404, 403, a sign-in page; no text; larger than
`docs.max_kb`; a title matching `docs.skip_titles`; read by another document of the same site), and when the
number of pages asked was reached, how many linked pages were left: raise it in *Edit* to read more of the site. A
new address reads 2,000 pages at most by default (up to 50,000: 0.10.12; was 200 and 5,000).

## The documents and the code, read (0.10)

What the team's documents say about the platform (which application calls which, where its data and its logs go,
what runs on which servers) becomes knowledge the System map, the Context and the agent use, each statement with the
line that says it. Read **without an LLM** (`knowledge.understand`, on), at each indexing, only the units whose text
changed (a page, a file):

* **Code**: the services and the stores it reaches by their addresses (http, gRPC, AMQP, Kafka, NATS, JDBC, Redis,
  a database's URL), the databases it writes and reads, the caches, the metrics it registers (prometheus_client,
  Micrometer, Go, OpenTelemetry meters), where it logs; cut at its declarations for the search (functions,
  classes, routes), each piece saying what it is part of (its file, its language, its repository, the service it is
  the code of).
* **Configuration**: the addresses of other services (`DB_HOST=db`, `CACHE_URL=redis://cache:6379`), a shipper's
  indices, a monitoring server's targets.
* **An Ansible project**, read across its files: its inventories (read even without an extension: `hosts`,
  `inventory/`, `group_vars/<group>`): every host in its groups and the groups in theirs; its plays: what runs
  where; its roles: a role that runs a service or deploys an application is a part named by the role, a role that
  only configures the hosts is not; a template that names another group's hosts: who reaches whom. Each inventory group is a **server group** with a Context page of
  its own ("Server group: web": its servers, what runs on them), never merged with a part of the same name; a name
  that is both a part and a server group is titled with its repository ("Server group: web (logging-deploy)").
* **Kubernetes**: a workload's environment and the ConfigMaps it takes. **Docker Compose**: `depends_on`, `links`,
  the addresses of other services in a service's environment; its services are parts the documents can name.
* **Pages and prose documents**: the sentences that say a part calls, uses, reads from, writes to, sends to or runs
  on another ("HAProxy on lb1", "runs on web1, web2 and web3"), tables, and the **diagrams** read from their source
  (draw.io, Gliffy, Mermaid, PlantUML: an arrow between two boxes a link). A wiki is read to the last page its
  links lead to, each page with its links and its images' text.
* **The catalog** (`knowledge.understand_catalog`, on): its guides, notes, rules, definitions and glossaries.

**Proposed for the categories and the System map** (`knowledge.propose`, on), compared with what exists, each
waiting in *To review* with where it was read (the line of a file, the sentence of a page, the arrow of a diagram):
the parts they name as values (a service an application; a database, a cache or a tool a component; a host a value
of the server category), the links between them (calls, sends data to, reads from, depends on, runs on, monitors; a
server part of its group), a part's indices and metrics as its items. Stated again: confirmed, nothing proposed. A
learned link the other way round: its removal proposed. No longer stated: a proposal withdrawn, an approved link's
removal proposed (never removed alone); not when a reading suddenly finds less than half of what it found (a
document not fetched a moment). Nothing a person made or refused is changed or proposed again. The descriptions of
what is approved, short and long, are written by the classification and the interactions' reading (LLM). Each kind
of link is explained as what it is: a flow (calls, reads from, sends data to, depends on, triggers) says what the
first part waits for, reads, sends or uses; a part that runs on a place (a server, a group of servers, a cluster)
says what it is or does there and what to check on that place (its health, resources, restarts); a monitor what it
watches; each link from its own two parts only (before, every kind was explained as a flow: a part that runs on a
server "waited for the health of" the other servers). `superset supagent interactions --explain` writes the missing
explanations at once, the approved links first; `--again` writes again those the AI wrote alone (an admin's words
stay), continuing where the last run stopped, until it says done; `--kinds runs_on,monitors` only those kinds (the
ones explained as flows before 0.10.0: the flows keep their explanations).

**What a repository is** is said on its Context page ("An Ansible project: 2 inventories (12 hosts in 5 groups), 4
playbooks, 9 roles; what it deploys: ...", Kubernetes manifests, a Helm chart, a Compose file, Terraform, code by
language, scripts); a part's Context page says the repositories it was read in, its other names, its code, what it
uses and what uses it, its data and the pages about it; a page per wiki space too.

**The agent**: a question of how parts are connected (where something runs, what it calls or uses, where its data
or its logs go, what a failure reaches; in French too) gets the System map's interactions around the parts it
names, one step out and one further, as an investigation has; a server says what runs on the groups it is part of
("X runs on srv-1 through its group web").

**Read better in 0.10.4** (measured on two fresh corpora held out from the work, then on the work's own; the
reading's rules changed, so the first run after the upgrade reads every unit again once):
* **Pages**: a denied or past statement is no link ("never calls", "used to read", "n'utilise plus"); the subject of
  a verb is the part before it ("..., and Heartbeat pings Elasticsearch"), a clause after a colon or a "which" has
  its own; arrows between parts ("frontend → checkout", "Grafana ← Prometheus (its data source)", a queue at the
  start of an arrow is read from); a table of hosts ("Host | Role | Services"); a route ("through the proxy to the
  app server"); where a part runs and what it calls, writes or reads in French, Spanish, German, Portuguese and
  Italian; a misspelled part ("Promethues": a letter missing, one too many, two swapped); a list item stays one
  sentence (a page's list items are kept as "- item": such pages get new pieces in the search once, at their next
  reading); a common word ("user", "web") in another project's file is a word, not that project's service.
* **Configuration**: Prometheus' scrape jobs and alertmanagers, Grafana's data sources, the Beats' modules and
  monitors, Monit's checks, Caddy's upstreams, in their own files or in a deployment's variables; a public address
  is its organisation's (hooks.slack.com: slack), a license's, a schema's, a download's or a page to read's none;
  `http://${CATALOGUE_HOST}:8080` is the catalogue; an address variable's default in code is a call.
* **Compose and Kubernetes**: a service's build folder and the folders it mounts speak for it; network aliases are
  its other names; extension files (`x-compose.yml`) and Swarm stacks are read; a workload versioned after its
  application (`details-v1` of the app `details`) is that application; a templated manifest is read.
* **Ansible**: a role's services are other names of its part (Monit's "check process postfix" is the mail server);
  a role making accounts or databases (`postgresql_db`, `mysql_user`) uses that database; a role publishing a web
  site is an application; `node-exporter` is no language add-on, `k8s_manifests` no part; the files a role copies
  named after their path (`etc_monit_conf.d_postfix`) are read, never one whose name speaks of a secret.
* **VIPs**: an address whose name says vip (`orders-vip.example.com`, `vip-orders`, `x.vip.example.com`), a VIP
  variable (`orders_vip`, `haproxy_vip_fqdn`, `virtual_ip`), keepalived's `virtual_ipaddress`, a table's VIP column
  ("VIP | Service | Servers") and a sentence naming a VIP: on the System map a VIP is an address (the servers'
  category) linked to the services it fronts, with the servers behind it in it; a caller's address on a VIP is a
  call to its service.

**Read better in 0.10.5**: an environment file (`.env`, `app.env.j2`, `.env.example`) is a configuration; an address
naming a server or a VIP (`redis://:{{ pw }}@cache-1`, `amqp://app:{{ pw }}@mq-1.example.net`, a scrape target
`db-1:9187`, `PAYMENT_ADAPTER_URL=http://app-1:8080`) is the service running there whose technology its line says
(its scheme, its port, its key's name; the inventory's groups and the plays' roles say what runs where), when one
part only matches (the parts running on every server are left out unless the line says them); a templated password
keeps an address whole; a fully qualified name whose first label is an inventory's host is that host; an upstream
`orders_backend` is orders; keepalived and the like hold a VIP, they are never behind it; "query Loki via Grafana" is
a step, "Loki collects the logs via promtail" is promtail sending to Loki; the link's kind from the address's line (a
mail relay is sent to, a broker is sent to unless the unit consumes from it, an object store is written to, a search
cluster is written by an indexer and read otherwise). A YAML file written as several documents ("---", comments,
"---" again) is read (a playbook so written was not read at all); a server or a group of servers is where parts run,
never what a page, a table's row or a flow is about; a table's "Target Group" column says where a role runs (its "all":
every server, no value); "(... on host)" reads the hosts in its brackets only; a commented scrape target is scraped by
no one; a diagram's box for many ("Services") is no part; a denial stays in its clause ("never talks to a database:
it asks Y" denies nothing of Y). A PlantUML box is named by its label's first line, and a box holding other boxes stands for
the one it holds; an arrow with no word from a scraper monitors, from a dashboard reads, from a log shipper sends; a
table with a holder's column ("Keepalived on", "Held by") is a VIP table; a play deploying with its own tasks places
the services it starts; a role carrying a Compose file of several services is no part (its files speak for their
own tool); a job's targets are its targets' list only (no label's value, no template's expression); a verb inside a
part's name ("photo-store") is no verb. Measured on a fresh held-out set written in the formats of one of the lab's
development sets (names and phrasing new): 31 of its 43 relations found (0.10.4: 22), precision 0.908 (0.10.4:
0.718), no link on a pair it says is never true.

**The LLM's reading** (`knowledge.understand_llm`, off): the LLM reads the pages and the prose documents too
(`knowledge.llm_units` a run, `knowledge.llm_seconds` a page), each link kept only with the page's own words that
state it. Off by default: measured on the lab's sets, it added more wrong links than right ones.

**What it does not read yet** (measured on repositories and wiki pages it had never seen): part of the links a
project states are missed and some of what is proposed is wrong: review before approving. A name qualified by its
application ("the storage Prometheus") is not told from a same-named part of another; Compose services deployed by
an Ansible play are not placed on the play's hosts; a host named by its IP address in a sentence is not read.
Several documents of one wiki whose pages link to each other (one per space) reach the same pages: each page is read
once (0.10.1), by the document with the lowest id that reaches it, and the Context has a page per wiki space whatever
document read its pages.

Commands: `superset supagent understand [--propose] [--show]` reads now (the units whose text changed), proposes,
and prints every link read with its source; `superset supagent index` then makes the search's pieces.

## The data and the categories (0.10.2)

The values the learning reads in the data (up to 1,000 per metric label or index field) are linked to the
categories and found by the search:

* **A value named by a question** (a server, a service, a status), written as the data writes it or not ("web shop",
  "WEB_SHOP" for the data's "Web-Shop"; up to five words read together, the longest match first: a word inside a
  value is not a value alone), gets first which metrics' labels and indices' fields hold it, as the data writes it (a
  filter needs its case), and the category values named so. A category value named by one of its other names gets
  where it is in the data. These pieces come on top of the documents' pieces, never in their place, and only for the
  databases the user may query (`search.values`, on). A value most of the data holds (true, error) says nothing and
  is left out; a number alone is no value.
* **Where a part is in the data**: its links panel (Categories page, System map) lists, per label or field, the value
  as written there and its metrics or indices.
* **Where a category is in the data, proposed from its values**: a label or a field holding several values of a
  category (3 at least and a fifth of them, a good part of its own values being the category's) and not read for it
  yet waits in To review, *Where the categories are in the data*: "label svc of 120 metrics holds 14 of the 20
  applications and 36 other values". An admin reads the category from it (`categories.fields`: the agent knows where
  the category is in the data, the next learning proposes the other values as values of the category, to approve)
  or sets it aside.
* **What could confuse the agent or the search**, in To review with why and what to do (`superset supagent lint`
  prints it): a value proposed again in another category (merge it into the approved one in one click, or reject or
  rename it), one name for two things, one thing written two ways in a category (merged in one click, the other
  writing kept as another name), the System map in a circle (parts of each other, two parts each running on the
  other), documents holding the same pages, a term defined twice differently. *Set aside*: not said again.

## Backups of the knowledge (0.9)

What people and the learning put into the agent's knowledge is long to make again. A **backup** is one zip file
holding its latest state, a part per folder:

| Part | What it holds |
|---|---|
| `categories` | the values of the categories, what they are part of, the items they are given to, the relations and the interactions of the System map, the map's arrangement, the categories themselves (their fields, their descriptions) |
| `catalog` | the catalog's entries and their versions |
| `memory` | the team's and the users' memories |
| `documents` | the documents and sites, with their texts |
| `notes` | the notes |
| `context` | the Context pages |
| `learned` | the learned answers and the investigation paths, the examples, the words that lead to a table, the kinds of work people confirmed |
| `dictionary` | the descriptions of the data's objects (written by people or by the LLM), their units, other names and categories |
| `settings` | the settings |
| `vectors` | (`backup.vectors`, off) the vectors of the search pieces: several times bigger files, and a full restore then needs no embedding |

**Never a secret** in a file (the LLM's token, a site's sign-in: on the same Superset a restore keeps them, elsewhere
they are entered again), and not the chats, the usage figures nor the runs.

* **Every day** at `backup.hour` (`backup.enabled`, on; `backup.days`) one is made by the workers' beat, before the
  learning; the last `backup.keep` (14) are kept: the history to go back to. *Settings → Backups of the knowledge →
  Back up now*, or `superset supagent backup`, makes one at once (without the beat, plan that command yourself).
* **Where**: `backup.dir` on the server (default: `supagent-backups` in Superset's home; files readable by their
  owner only). With several servers, give them a directory they share: the scheduled backup is written by the
  worker, the page lists and restores the files of the web server. *Download* keeps one elsewhere.
* **Restore**, whole or by part: *Restore…* on a backup, choose the parts, confirm; or `superset supagent restore
  <name> --parts categories,catalog --yes` (without `--yes` it lists what the backup holds). The present rows of
  each part asked are replaced by the backup's, with their ids; the other parts stay as they are. **The present
  state is saved first** in a backup of its own (`…-before-restore.zip`, the last 5 kept): a restore can be undone.
  A part put back alone may name items that no longer exist (a category given to an entry deleted since): they
  are simply not shown. The descriptions of the data go back on the objects of the same name (the objects
  themselves are learned again from the data). The search follows at once; the vectors of what came back are
  computed by the hourly indexing (or `superset supagent index`).
* Backups and restores are **runs**, listed in the settings with the learning runs (their parts, their counts,
  their time); never while another run is running. A backup made by a later version is refused.

`superset supagent backups` lists them. For the whole of Superset's database (the chats too), your database's own
dump stays the tool; this one is the knowledge, by part.

## Where things are kept

Tables in Superset's database. They have no foreign key to Superset's tables, so deleting a
user or a database is never blocked. `superset supagent init` creates them and adds the
columns of newer versions.

| table | holds |
|---|---|
| supagent_setting | settings (secrets encrypted) |
| supagent_source, supagent_object, supagent_relation | the learned dictionary |
| supagent_run, supagent_change | learning runs and what they found different |
| supagent_conversation, supagent_message | the chats (each user sees only their own) |
| supagent_file | images and Excel files of the answers (kept `tools.keep_days`, default 7) |
| supagent_example | questions answered well (*Helpful*) with their SQL |
| supagent_entry, supagent_entry_version | the catalog entries and every version of them |
| supagent_recipe, supagent_query_stat | learned answers, query timings |
| supagent_memory | preferences, rules and facts (personal or team) |
| supagent_doc | documents and sites (their text) |
| supagent_chunk | the searchable pieces of knowledge (text and vector) |
| supagent_association | words of the questions and the data they led to |
| supagent_context | the Context pages |
| supagent_usage, supagent_llm_call | where the time of the answers goes; the LLM calls (the LLM usage page) |
| supagent_route | per answer: the tables shown, chosen and read, and the router's route (0.6) |
| supagent_facet, supagent_tag, supagent_link, supagent_classified | the categories, the items' tags and relations, what was classified (0.6) |
| supagent_item_use | which learned items each answer was given and used (their ranking, 0.6) |
| supagent_note | the notes users write (team or personal, 0.7) |
| supagent_chart_scan | per chart: the nightly look's findings and what it shows (0.7) |
| supagent_meta | the schema version and the workers' heartbeats |
| supagent_document | the 0.1 catalog, kept as a backup after the upgrade |

The knowledge store (0.6, optional) is a schema of its own, `supagent_store` (`search.store_schema`),
derived from these tables: `superset supagent store wipe` drops it, `store rebuild` builds it again.

Files are kept in the database so that the web server can serve what a worker on another
host wrote. Files bigger than `tools.max_file_mb` (default 50 MB) are named but not kept.

## Command line

```
superset supagent init                 tables, permissions, role "AI Agent"
superset supagent settings [--set k=v] [--unset k]
superset supagent test-llm [--profile]                                  the LLM (--profile: thinking, tools, cache)
superset supagent stats [--days N] | evaluate | gaps [--days N]         where the time goes, resolver, gaps
superset supagent learn [--database NAME] [--no-llm] [--minutes N] [--plan] [--stop]
superset supagent context [--build] [--no-llm] [--force]                 the Context: its pages, or build it now
superset supagent prompt "question" --user U [--full]                    what the LLM is given for a question
superset supagent import-catalog FILE [--replace] | export-catalog
superset supagent agent-catalog [--no-docs]                              entries the agent is certain of
superset supagent tidy-learned [--limit N]                               generic questions, duplicates merged
superset supagent forget-learned [--database D] [--everything] [--yes]    learn again from scratch (dry run
                                                                          without --yes)
superset supagent remove-auto-learned                                    answers 0.2.1 saved by themselves
superset supagent index [--refresh-docs]                                 searchable pieces and vectors
superset supagent understand [--propose] [--show]                       what the documents and the code
                                                                          state, read now (0.10)
superset supagent check-knowledge [--json]                               is everything put in given to the agent?
superset supagent lint [--json]                                          what would confuse the agent or the search,
                                                                          with what to do (0.10.2)
superset supagent search "words" [--user U]                              what the agent would find
superset supagent knowledge [--changes DAYS]
superset supagent describe "words" [--name INDEX_OR_METRIC] [--user U]   what the agent reads
superset supagent ask "question" --user U [--pipeline classic|governed]  an answer in this process
superset supagent classify [--minutes N] [--limit N]                      categories of the knowledge, now: a run
                                                                          listed in the settings with its steps (0.9)
superset supagent interactions [--minutes N] [--limit N] [--again]        the interactions the texts state, proposed (0.9)
superset supagent interactions --explain [--again [--kinds K,...]] [--minutes N] [--limit N]
                                                                          the links' explanations written now; --again:
                                                                          the AI's own written again (of these kinds)
superset supagent check-system [--question "..."] [--user U] [--json]     what the agent knows of the system, and
                                                                          what is missing for investigations (0.9)
superset supagent backup [--vectors] | backups                            a backup of the knowledge now; the list (0.9)
superset supagent restore NAME [--parts a,b] [--yes]                      a backup put back, whole or by part (0.9)
superset supagent charts [--scan] [--understand] [--chart N]              the nightly look at the charts, now (0.7)
superset supagent store status | rebuild | sync | wipe [--yes] | search "words" [--user U] [--chats]
                                                                          the knowledge store (0.6)
superset supagent grant USER...
superset supagent conversations [--user U] [--limit N]                   the chats, with their size (0.10.11.1)
superset supagent conversations --delete ID [--delete ID ...] --yes      deleted (without --yes: what would
                                                                         go); --user U --all --yes: all of U's
superset supagent push-descriptions [--labels] | push-metrics            catalog -> datasets
superset supagent mcp [--host 127.0.0.1 --port 5009] [--tools map|all]   the tools for other agents
```

## Other agents (MCP)

`superset supagent mcp` serves tools over MCP (streamable HTTP) for another agent: in the light mode the six
read-only tools of the monitoring map (0.14.0), else, or with `--tools all`, the full agent's. It acts as the Superset
user `mcp.user` (default `MCP_DEV_USERNAME`). It listens beyond localhost only with a token (`mcp.token`) or, with
`--behind-gateway`, when your gateway checks the callers.

## Operations

* **Where answers run**: `agent.executor` = `auto` (the Celery workers while one is alive,
  else a thread of the web server; see *Celery workers and beat*), `celery` or `thread`. An answer with no progress for 35 minutes
  is marked as failed, so a restarted worker never locks a conversation.
* **Many users at once**: every question runs on its own (a Celery task, or a thread of the web
  server); there is no one-at-a-time limit in supagent, and a running answer holds no
  connection of Superset's database pool while it waits for the LLM or a query. What limits
  answers in parallel is: the LLM server (how many requests it serves at once: llama.cpp
  `--parallel`, vLLM batches, a gateway's quota per client); the Celery workers'
  `--concurrency`; without Celery, the web server's workers and threads (gunicorn
  `-w 4 -k gthread --threads 8`: heavy queries of the agent then share the web server's
  processes, so give it several workers).
* **Page files after an upgrade**: Superset lets browsers keep static files for a year
  (`SEND_FILE_MAX_AGE_DEFAULT`); since 0.2.4 every CSS and JavaScript file of supagent has its
  content hash in its URL, so an upgrade is seen at once, with no hard reload. (Before 0.2.4 a
  browser could keep the former files: a half-dark page, or former fixes missing; Ctrl+F5 once.)
* **People first**: the background LLM work (the daily learning's descriptions, learned answers
  and memory from a *Helpful*) waits while answers are being computed (2 minutes at most per
  call), so that the LLM serves the people waiting first.
* **A chat from the command line**: `superset supagent conversations` lists the chats with their size
  (`--user NAME`, `--limit N`); `--delete ID --yes` deletes one (repeat `--delete`), `--user NAME --all --yes`
  all of a user's; without `--yes` it only says what would go (0.10.11.1).
* **The servers**: the usage page's *Servers* table shows every host a Superset component runs on (web
  server, Celery worker, beat) with its CPU, load, memory, swap and disks, what the Superset processes take
  there, and 24 hours of CPU and memory; each process writes its host's figures every minute (read from /proc:
  Linux, nothing to install), a component silent for 5 minutes is shown as gone (0.10.11.1).
* **Old chats**: `chats.keep_days` (0, the default: keep every chat) deletes the chats nobody
  used for that many days, with their messages and files (90: three months); what they taught
  stays. The delivered messages of a queue in Superset's database: `agent.queue_keep_days`
  (default 90).
* **The chat panel** on Superset's pages is added through Superset's own place for custom page
  scripts (`tail_js_custom_extra.html`; what a deployment put there is kept), only for the users
  who may chat, never on embedded or standalone dashboards. It shows the chat page in a frame of
  the same site: Talisman's default `frame_options` (SAMEORIGIN) allows it; with DENY the panel
  says so and offers the full page. Drag its left edge to resize it; it stays open from page to
  page in the browser tab.
* **Stop**: the chat's Stop button stops the answer at once: the chat takes the next question
  right away. A step already running (an LLM call, a query) ends on its own in the
  background; its result is thrown away and the agent does nothing more for that answer.
* **Upgrade**: `pip install` the new wheel, `superset supagent init`, then restart (from 0.5.4
  to 0.6.0: *Upgrade from 0.5.4 to 0.6.0* above, with the checks before). From 0.1:
  `init` adds the new tables and columns and splits the catalog into entries (the former
  catalog is kept as a backup). From 0.2.0 / 0.2.1: learned answers users marked *Helpful*
  wait for an admin's review; the ones those versions saved by themselves are no longer
  listed nor used (`init` says how many; `superset supagent remove-auto-learned` deletes them).
* **Uninstall**: remove the config line and restart. The tables stay until you drop them
  (`supagent_*`).
* **Logs**: logger `supagent` (answers, learning runs); the runs are also on the settings page.
* **Metadata database not UTF-8** (PostgreSQL created with LATIN1, MySQL without
  `?charset=utf8mb4`): supagent stores what the database can hold (– becomes -, ’ becomes ',
  accents of the encoding are kept) and logs it once at start. For full Unicode, the metadata
  database has to be UTF-8.
