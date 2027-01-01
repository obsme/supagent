# supagent 0.22.1: install it and use it on your platform

For Apache Superset 6.1. One page; the details are in `INSTALL.txt` (every option) and `USER-GUIDE.md` (every page).

## Before you start

* The installation adds its own tables (`supagent_*`), permissions and roles, and changes none of Superset's tables. A backup of Superset's database is good
  practice; the installation does not need it.
* Superset databases of the types **promagg** (Prometheus, Mimir) and **osagg** (OpenSearch), if you want metrics and indices beside the dashboards.
* For Grafana: its MCP server (`mcp-grafana`) running where Superset's hosts reach it, and the Python package `mcp` in Superset's virtualenv
  (`INSTALL.txt`, step 8). Its service account needs the role Viewer only. Its panels on OpenSearch or Elasticsearch are computed through an **osagg**
  database of Superset that holds the same indices. For Kibana: the address of OpenSearch Dashboards. Either one can wait: the check says what is missing.

## Install (each Superset host)

```bash
PY=$(head -1 "$(command -v superset)" | sed 's/^#!//')
$PY -m pip install supagent-0.22.1-py3-none-any.whl
superset supagent init          # once, on one host: tables v24 and the permissions
superset supagent check         # what works, what is missing, what to do
```

**An upgrade, from any version**: the same three commands, then restart, then *Settings → Daily learning → Learn now* once (not from 0.22.0: there is nothing to learn again): it learns what each field of your indices holds and by which date each index is read. The chat works before it has ended;
without it, the learning of the night does it, a part of the indices each time, those of your dashboards first.

New installation only: one line in `superset_config.py`, before `init`: `from supagent import init_app as FLASK_APP_MUTATOR`.
Then restart the web server, the Celery workers and Celery beat.

**The full agent is no longer in the package** (0.19.0). The chat is what was called the light mode, on by default since 0.13.0. If you had turned the light mode *off*, stay on 0.18.0.
Its old tables stay in the database, unused, until you type `superset supagent old-tables --drop`.

## Set it up (Superset → Settings → Chat settings), in this order

| | Do | Where on the page |
|---|---|---|
| 1 | Connect the LLM, then *Test the LLM* | LLM |
| 2 | Give the addresses of Grafana's MCP server and of OpenSearch Dashboards, *Test the connection* | Connections (closed: click it) |
| 3 | *Refresh the dashboards*, then choose the **production dashboards**: 3 to 5 titles | What the chat does |
| 4 | *Learn now* | Daily learning |
| 5 | **Check everything**: every line should be green; the others say what to do. Since 0.20.0 it fills in a real form with the LLM, runs a real query on each database, and names the roles that have the chat without the right to query | Is it ready? |
| 6 | If you want: *More ready questions*, each with its dashboards (they are shown when the chat opens) | What the chat does |

`agent.now` must be empty on a live platform (the check says so when it is not).

## Try it (five minutes)

1. Open the chat: the state of production is there before you ask. Click one of its lines.
2. *How is production?*, then *Why did it happen?*, then *And yesterday evening?*
3. *Any problem on* + one of your servers or applications.
4. **Map**: type the name of a server or an application.
5. Two figures at once: *failed jobs and CPU per server yesterday*; then the same with *last Monday*.
6. **Teach**: *failed jobs = runs with STATUS=FAILED*, with a word and a field of yours. See what is understood, keep it, ask.
7. *Send me the production report every day at 8:00*

8. *Chart of the failed jobs by application yesterday*, then *and today?*

**If the chat still answers from the dashboards**, or says that the data were not asked, type this on a Superset host, with the login of the person who asked:
`superset supagent check --user LOGIN`, then `superset supagent ask "number of failed jobs today" --user LOGIN --steps`. The lines *LLM*, *Rights* and the databases say what is missing.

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

Install the wheel of the version you had and restart: the tables of 0.22.1 are those of 0.18.0 to 0.22.0. Nothing has to be removed.
