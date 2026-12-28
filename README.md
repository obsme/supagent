# supagent: ask your monitoring, inside Apache Superset

supagent is a Python package installed in Superset's virtualenv, like a database driver. People ask in plain words, in the chat; the figures come from the
OpenSearch indices, the Prometheus or Mimir metrics and the dashboards (Superset, Grafana, Kibana) that they may already read. It reads only: it creates and changes nothing.

* **Use it**: [docs/USER-GUIDE.md](docs/USER-GUIDE.md). **Install it**: [docs/START-HERE.md](docs/START-HERE.md) (one page), `INSTALL.txt` (every option).
* **Every setting**: [docs/SETTINGS.md](docs/SETTINGS.md). **What changed**: [CHANGES.md](CHANGES.md).
* **For AI assistants**: [mcp-server/README.md](mcp-server/README.md), an MCP server outside of Superset.
* **The reasons**: [docs/LLM-INPUT-GUIDE.md](docs/LLM-INPUT-GUIDE.md), what to give an LLM when there are 100,000 metrics and fields.

Since 0.19.0 the package holds one thing: what was called the *light mode*. The *full agent* (which wrote its own SQL, made charts, kept memories and categories) is no longer
in it; its last version is the tag `v0.18.0`.

## What it adds to Superset

| | |
|---|---|
| **Chat** | A question, its figures, their usual value, what is unusual, the source. A panel on every page of Superset, or a page |
| **Map** | What is watched and how it is connected: servers, applications, pools, jobs... found in the data, corrected by hand |
| **Teach** | One box to say what the team's words mean |
| **Daily reports** | *Send me the production report every day at 8:00*, in the chat |
| **Settings** | The LLM, the dashboards, the learning, the backups, the usage; *Is it ready?* tries everything and says what to do |
| **Tools for other programs** | The same answers over HTTP and MCP, with a key for each caller |

## How a question is answered

The rule of the whole program: **the LLM reads the question, the code reads the data.** The LLM never writes a query, never sees a figure before it was checked, and cannot add a figure to an answer.

```
question
  |  what the team taught, a server's CPU / memory / disk..., a question already understood      -> no LLM
  |  a dashboard, or the state of production, asked for by name                                   -> the dashboards
  |  the names, the dates, "by", "top 5", "compared with"                 light/window.py finder.py texts.py
  |  the few sources that fit the words, among all the names learned      light/finder.py names.py kpis.py
  |  one small form filled in by the LLM: which source, what to count     light/asking.py form.py
  |  the form checked against the fields and the values that exist        light/asking.py
  |  the queries, written and explained by the code, with the person's own rights
  |                                          light/measures.py ops.py several.py reading.py
  |  the same hours of the weeks before: what is usual                    light/reading.py
answer: sentences and tables by the code; two or three sentences more by the LLM on a dashboard
```

| Folder or file | What it holds |
|---|---|
| `supagent/light/` | The chat (`agent.py`), the readings, the map (`entities.py`, `cards.py`, `edits.py`), Teach (`teach.py`, `routing.py`), the reports, the tools for other programs (`api.py`, `mcp.py`), the check (`ready.py`), the learning's own steps (`learning.py`) |
| `supagent/knowledge/` | What is learned and written: the metrics and the indices, the documents, the catalog, the search, the backups |
| `supagent/sources.py` | The databases of Superset the chat may read, as the person who asks |
| `supagent/llm.py` | The connection to the LLM, its middleware, what happens when it is slow or silent |
| `supagent/runner.py`, `tasks.py`, `workers.py` | Where an answer runs, and what runs by itself |
| `supagent/views.py`, `templates/`, `static/` | The pages |
| `supagent/models.py` | 22 tables, all named `supagent_*`, in Superset's database |

## What happens when something is down

An answer comes in every case, and says what it could not read.

| | What the chat does |
|---|---|
| The LLM does not answer | After the first wait it is tried for 2 seconds at a time until it answers. What was taught, the servers' figures, the questions already understood and the dashboards you ask for are answered without it; for the rest, the answer says that the LLM is silent, and why |
| One source hangs | Each source has its own threads: the others are read, the answer says which one is missing. A source that was silent twice is given 10 seconds in the next minute, not 30 |
| A worker is stopped in the middle | The answer is begun again by itself, once, within a minute or two; if its process stops again, it is said lost and the conversation goes on |
| No worker at all | The web server answers; *Is it ready?* says that the learning and the reports wait |
| Many people at once | Each question runs on its own; other programs wait for their turn (`api.at_once`), and are told when to come back |

## Requirements

* Apache Superset 6.1, Python 3.10 to 3.12. Nothing else to install, offline too. (A *new* Superset 6.1.0 from PyPI needs pins of its own to start: `INSTALL.txt`.)
* An LLM with an OpenAI-compatible address (llama.cpp, vLLM, a company gateway). A model of 27 to 35 billion parameters on one machine is enough.
* The Superset database types **osagg** (OpenSearch) and **promagg** (Prometheus, Mimir) for the data; at least one of them, or dashboards.
* Recommended: Superset's Celery workers and beat, for the learning, the reports and the backups. The queue can be Redis or Superset's own database.
* Optional: an embedding model (search by meaning); the package `mcp` and Grafana's MCP server (Grafana); PostgreSQL's `vector`, `pg_trgm`, `pg_textsearch` (faster search).

## Security

* The data are read with the rights of the person who asks: databases, datasets. A metric or an index with a row-level rule for this person is not read, and the answer says so. Grafana and Kibana are read with a service account; `grafana.roles` and `osd.roles` say who may use them.
* A query is a `SELECT` written by the program, explained before it runs, refused when it would bring back the documents one by one, and limited in time.
* Secrets are encrypted with Superset's `SECRET_KEY`, never shown again, never in a backup nor in a log.
* The addresses for other programs answer 404 until a caller is made (`superset supagent api add`); each caller has its own key, kept as a hash, and reads as one Superset user.
* Pages work with Superset's Content-Security-Policy; no script from outside.

## Work on it

```bash
python -m pytest tests -q               # with Superset 6.1's virtualenv; TZ=UTC. No LLM and no network is needed
python lab/make_settings_doc.py         # after a change of supagent/settings.py: docs/SETTINGS.md
cd mcp-server && python -m pytest -q
```
