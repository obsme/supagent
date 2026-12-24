# supagent 0.18.0: install it and use it on your platform

For Apache Superset 6.1. One page; the details are in `INSTALL.txt` (every option) and `USER-GUIDE.md` (every page).

## Before you start

* The installation adds its own tables (`supagent_*`), permissions and roles, and changes none of Superset's tables. A backup of Superset's database is good
  practice; the installation does not need it.
* Superset databases of the types **promagg** (Prometheus, Mimir) and **osagg** (OpenSearch), if you want metrics and indices beside the dashboards.
* For Grafana: its MCP server (`mcp-grafana`) running where Superset's hosts reach it, and the Python package `mcp` in Superset's virtualenv
  (`INSTALL.txt`, step 9). Its service account needs the role Viewer only. Its panels on OpenSearch or Elasticsearch are computed through an **osagg**
  database of Superset that holds the same indices. For Kibana: the address of OpenSearch Dashboards. Either one can wait: the check says what is missing.

## Install (each Superset host)

```bash
PY=$(head -1 "$(command -v superset)" | sed 's/^#!//')
$PY -m pip install supagent-0.18.0-py3-none-any.whl
superset supagent init          # once, on one host: tables v24 and the permissions
superset supagent check         # what works, what is missing, what to do
```

Already on 0.14.4 or later: install the wheel, `superset supagent init`, restart; nothing to learn again. Before 0.14.4: the same, then *Settings → Daily learning → Learn now* once (it reads the git repositories whole: a few minutes).

New installation only: one line in `superset_config.py`, before `init`: `from supagent import init_app as FLASK_APP_MUTATOR`.
Then restart the web server, the Celery workers and Celery beat.

**Coming from 0.12.2 or before: the light mode is on after the installation.** The chat reads the dashboards and their metrics only, and it is
fast. The full agent (questions on any data, charts, the review of the dictionary) is one switch away: *Settings → Chat settings → What the chat
does → light mode* off. Nothing it knew is lost.

## Set it up (Superset → Settings → Chat settings), in this order

| | Do | Where on the page |
|---|---|---|
| 1 | Connect the LLM, then *Test the LLM* | LLM |
| 2 | Give the addresses of Grafana's MCP server and of OpenSearch Dashboards, *Test the connection* | Connections (closed: click it) |
| 3 | *Refresh the dashboards*, then choose the **production dashboards**: 3 to 5 titles | What the chat does |
| 4 | *Learn now* | Daily learning |
| 5 | **Check everything**: every line should be green; the others say what to do | Is it ready? |

`agent.now` must be empty on a live platform (the check says so when it is not).

## Try it (five minutes)

1. Open the chat: the state of production is there before you ask. Click one of its lines.
2. *How is production?*, then *Why did it happen?*, then *And yesterday evening?*
3. *Any problem on* + one of your servers or applications.
4. **Map**: type the name of a server or an application.
5. Two figures at once: *failed jobs and CPU per server yesterday*; then the same with *last Monday*.
6. **Teach**: *failed jobs = runs with STATUS=FAILED*, with a word and a field of yours. See what is understood, keep it, ask.
7. *Send me the production report every day at 8:00*

## Before showing it to people

* Learn and choose the production dashboards some hours before, then **Check everything** until no line is red.
* **After learning, ask *How is production?* and look at what was not read.** Green checks are not enough: they say that each source answers, not
  that every panel can be computed.
* **Ask the questions you will show once, after the clock hour has turned** (for 15:00: at 15:01, not at 14:55). The usual values are read again
  in each clock hour: that first reading can take 30 seconds and its answer may be incomplete ("10 not compared in time"); ask again a minute
  later. The next ones took under 3 seconds in the lab. The analysis written by the LLM comes some seconds after the figures.
* Look at what the check says of the panels that could not be computed: the chat names them too, with the reason.

## If something is wrong

| You see | It means |
|---|---|
| "Reading the production dashboards: 4 of 15 panels" | The first reading of the hour is the longest: the answer comes with what was read, the rest is read behind |
| A panel "not read", with its reason | The reason is the source's own (no access, too slow, no database of Superset reaches this index) |
| "The AI service did not answer" | The figures are right and complete without it |
| No "usual" value | Not enough history: it needs the same hours of at least one earlier day |
| "no Celery worker is seen" | No daily learning and no report until one runs; the chat works |

## Go back

Install the wheel of the version you had and restart: its pages and its commands work on the tables of this one (tried with 0.12.2 on those of 0.14; 0.18.0 only adds a table). Nothing has to be
removed.
The full agent (questions on any data, charts, the data dictionary's review) is still there: *What the chat does → light mode* off.
