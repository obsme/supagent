# An MCP server for the monitoring

Any AI assistant that speaks MCP can ask the monitoring a question in plain words and get figures back, with their usual value and their source. The server is a small python program **outside of Superset**: it needs `fastmcp` and nothing else.

```
 AI assistant                 this MCP server                supagent (in Superset)              sources
 ------------  MCP / HTTPS    ---------------  HTTPS         ----------------------
 "failed jobs  -------------> checks the token -----------> POST /supagent/api/tools/ask
  yesterday?"  token of the   of the caller,   its own key  1 what the team taught      ---->  OpenSearch   (osagg)
               company's      writes who asked (+ a token   2 names, fields, values     ---->  Prometheus   (promagg)
               middleware     what             of the       3 a small form by the LLM   ---->  dashboards   (Grafana, Kibana, Superset)
                                               middleware)  then the figures, compared
```

**Who knows what**

| | Knows | Does not know |
|---|---|---|
| The assistant | that `ask` answers questions on the production: the description of the tool says which subjects | the names of indices, fields and metrics, SQL, PromQL |
| This server | who may call, where supagent is | the sources, their passwords, how a question is answered |
| supagent | every metric and field that was learned and explained, what the team taught, how to calculate and compare | who the assistant is, beyond the key of this server |

**How a question finds its source.** "How many failed jobs?" and "CPU of srv-1" are the same call, `ask`. supagent chooses: first what the team wrote in *Teach*, which says which words go to which index, metric or dashboard, and with which conditions; then the formulas of the usual exporters (CPU, memory, disk of a server; tablespaces and sessions of Oracle; connections and replication lag of PostgreSQL, MongoDB, MySQL; probes; errors and latency of Loki and Mimir: always Prometheus); then the names, fields, values and descriptions it learned, where the LLM completes a small form. The form is checked by the program, which writes the query. The dashboards come last, or when they are asked for. The tool `route` says where a question would go and why, without reading anything.

**What comes back.** The answer in plain words, the figure first, its usual value beside it, the source at the end. Its last lines are for the assistant:

```
status: answered
next: Memory usage of srv-1 yesterday | Load of srv-1 yesterday
```

| status | What the assistant does |
|---|---|
| `answered` | gives the figures as they are |
| `partly` | gives them, and says what is missing |
| `unclear` | several things match: calls again with one of the questions of `choices`, or asks the person which one |
| `no_data` | the right source has nothing in this period: says so |
| `not_found` | nothing here gives it: says so, and never makes up a figure |
| `not_allowed` | the Superset user of this server may not query the source that has it: says so, and which one (supagent 0.20.1) |
| `refused` | a change was asked: this server only reads |
| `unavailable` | a source or the LLM did not answer: calls again in a minute |

`next` gives whole questions that go with this answer, only ones that can be answered here: the figures looked at beside this one, why, by whom. The same is in the data of the answer (`status`, `rows`, `sources`, `period`, `limited_to`, `choices`, `next`) for a program that reads no text. `limited_to` is what every figure was limited to; `not_limited_to` is there when a part of the question could not be applied.

A server is found under any of its writings (`srv-1`, `srv-1.example.com`, `SRV-1:9100`), and several at once with a star or a regular expression (`srv-par-*`, `srv-(par|lon)-0[1-3]`). The signs `.*`, `\d`, `[1-3]`, `(a|b)` and `|` are read. When no name is written so the status is `not_found`, and `unclear` with a choice when more than 100 are: never the figures of all of them.

**What can be said to a security review**
- Everything is read-only. No tool takes a query, none gives one back.
- Two locks: the caller's token is checked here; this server's key is checked by supagent. A caller's token is never passed on.
- The key of this server belongs to **one Superset user, and every caller reads with the rights of that user**. Give that user only the databases and the dashboards that all callers may see, but both OpenSearch and Prometheus: without Prometheus, a question on a server's CPU may be answered with a field of an index that has *CPU* in its name. For two groups with different rights: two users, two keys, two servers.
- **Grafana and Kibana are read with one service account**, not with that user's rights. By default every user of the agent, so every caller here, sees what their dashboards show, also figures of a Prometheus this user has no right on. To
  close them: the settings `grafana.roles` and `osd.roles` of supagent, the Superset roles that may read them.
- A key that is removed (`superset supagent api remove`) and a Superset user that is deactivated are refused at the next call.
- Secrets are in variables or files, never in `config.toml`; none is written in a log. The log has one line for each call: who, which tool, how long.
- supagent answers a few questions at a time (setting `api.at_once`), each with a time limit (`api.seconds`): the pages of Superset stay served.

## Install

1. In Superset, once (supagent 0.19.0 or later):
   ```
   superset supagent api add mcp --user <the Superset user it reads as>
   ```
   The key is shown once. That user needs the role *AI Agent* and the rights on the databases.
2. On the machine of the MCP server (python 3.11 or later):
   ```
   python3 -m venv venv && venv/bin/pip install -r requirements.txt
   cp config.example.toml config.toml        # then edit it: each option is explained there
   ```
   `[server] host` is this machine only at first; `0.0.0.0` opens it to the others, with `cert` and `key`, or behind a gateway that makes the HTTPS.
3. Which kind of token does your middleware give? This says it, with the `[auth]` lines to copy:
   ```
   export TOKEN_URL=... CONSUMER_KEY=... CONSUMER_SECRET_FILE=/path      # and SCOPE, CERT_PATH, KEY_PATH, CA_BUNDLE as in supagent's settings
   venv/bin/python live_test.py --token-only
   ```
4. `venv/bin/python server.py config.toml`. The address for the assistants is `https://<host>:<port>/mcp`; `/health` is for the load balancer.

As a service:
```
[Service]
WorkingDirectory=/opt/monitoring-mcp
EnvironmentFile=/etc/monitoring-mcp.env
ExecStart=/opt/monitoring-mcp/venv/bin/python server.py config.toml
Restart=on-failure
User=monitoring-mcp
[Install]
WantedBy=multi-user.target
```

## The authentication

It is the one supagent uses for its LLM (`llm.middleware.*`): OAuth2 *client credentials*, consumer key and secret as HTTP Basic, and when they are set a client certificate, a scope, a CA. It is used on both sides:

- **A caller** gets a token from the middleware and sends it as `Authorization: Bearer`. Here it is checked in one of three ways (`[auth] kind`): `jwt`, a signed token, with the public keys of the middleware; `introspection`, a token the middleware is asked about; `tokens`, fixed ones, to begin.
- **This server**, when a gateway stands in front of Superset (`auth = "middleware"`), gets a token of its own the same way, keeps it until shortly before its end, and renews it at once when it is refused. Its key for supagent travels beside it, in `X-Supagent-Key`.

Set `audience` whenever the tokens have one: without it, a token made for another service of the company opens this one.

## The tests

```
venv/bin/pip install -r requirements-test.txt
venv/bin/python -m pytest tests                 # offline: a played middleware and a played supagent, about 30 s
venv/bin/python live_test.py --cpu "cpu usage of <a server> yesterday" --jobs "how many failed jobs yesterday?"
```

The live test uses your middleware and your supagent: it gets a token, checks that no token and a wrong token are refused, lists the tools, and checks that the first question is asked of Prometheus and the second of OpenSearch. It prints no secret and ends with 1 when a step failed.

## Add something

- **A tool in supagent** appears here by itself within a minute: the list comes from supagent.
- **Another service**: one more `[[api]]` block. It has to answer `GET <url>` with `{"tools": [{"name", "description", "parameters"}]}` (`parameters`: a JSON Schema) and `POST <url>/<name>` with `{"text": ..., "data": {...}}`, or `{"error": "a sentence"}` with another status than 200.
- **A tool of your own**: one file in `plugins/`, see `plugins/_example.py`.
- **ClickHouse, or another database**: it belongs behind supagent's `ask`, so that one question still finds its source by itself and the rights stay in one place. It is not in supagent yet. Until then a plugin can answer a few fixed questions on it.

## When something is wrong

| What is seen | Why |
|---|---|
| 401 for every caller | The log says why: *a token was refused: ...*. The keys of the middleware were not reached (`ca_bundle`, `cert_path`), or `issuer` or `audience` differ from the token: `live_test.py --token-only` shows the lines to have |
| No tool in the list | supagent was not reached or refused the key: the log of this server says why, `/health` says `degraded` |
| `The tools API is off` | no caller was made in Superset: `superset supagent api add` |
| `may not use the agent` | the Superset user of the key has not the role *AI Agent* |
| `Other questions are being answered` | more than `api.at_once` questions at a time for one web process. This server already waited 40 seconds for its turn: too many programs ask for the web processes that Superset has |
| `No answer within 50 s` | a long period or a slow source; `api.seconds` stays under the time limit of the web server |
| *The LLM did not answer in time* | supagent gives its LLM 30 s to understand a question. Ask again; for a question asked every day, a route that says the whole calculation needs no LLM |
| A question goes to the wrong source | the page *Teach* of supagent: write the question with its *?* to see where it goes, then the sentence that settles it (*failed jobs = runs with STATUS=FAILED*). For a program: the tool `route` says the same; it is not in the list given to assistants (`GET <url>?all=1` shows it) |
