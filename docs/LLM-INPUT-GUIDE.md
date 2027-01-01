# What to give an LLM when you have 100,000 metrics and fields

How to connect a chat to Prometheus/Mimir, OpenSearch, Grafana, Kibana and Superset when the catalog is far too large for
the LLM to read. Each rule says why, and what supagent does. The figures come from a lab with 100,000 names, 200
servers and a local 35-billion-parameter model without a fast GPU (about 130 tokens read and 15 written per second).

## The idea in one picture

```
question ──► 1. FIND (code, 10 ms)        100,000 names ─► 5 to 15 candidates
             2. FOLLOW THE LINKS (code)   metric ─► panel ─► dashboard,  value ─► field ─► index ─► panel
             3. READ (code, in parallel)  the panels' own queries, now and the same hours of the 4 weeks before
             4. JUDGE (code)              normal / high / low / new / spike, and what peaked at the same time
             5. SAY (LLM, one call)       about 1,500 tokens in, 100 out
```

**The LLM never searches the catalog, never computes and never decides what is unusual.** It explains figures that code has
already read and compared. That one decision gives the speed (one call, not ten) and the trust (every figure comes from a query).

## 1. Size: count tokens before anything else

| What is sent | Tokens | Time to read it (130 tokens/s) |
|---|---|---|
| 100,000 metric names alone (6 to 7 tokens each, measured) | about 650,000 | over an hour, and more than the model accepts |
| 100,000 names with a short description (estimate) | about 3,000,000 | impossible |
| The 200 "best" names with descriptions, at each call (estimate) | 6,000 | 45 s |
| One day of points of 200 servers, one every 5 minutes (estimate) | 350,000 | 45 min |
| **What supagent sends for "How is production?" (measured)** | **1,100 to 2,000** | **8 to 15 s** |

Rules:

1. **Set a budget and cut in code.** 3,000 tokens of data for one question is enough (`light.context_tokens`). When something is
   cut, write that it was cut.
2. **A bigger context window is not the answer.** Models miss things in the middle of long inputs, and each token is paid at
   every call.
3. **Send results, not raw data.** One line per series (average, usual, peak and its time, last value) says more than 288 points.
4. **Send what is unusual in full and what is normal by its name only.** 196 normal servers are "196 more".

## 2. The catalog: one small card per thing, built before the question

Never list metrics live to answer a question. Read the catalog on a schedule, store it, and search the store.

**A metric's card**

```
name     node_memory_MemAvailable_bytes
words    node memory mem available bytes            <- split on _ . : / - and on capitals
type     gauge, bytes                               <- decides rate() or not, and the unit shown
labels   node, region                               <- names, plus the values of the short ones
shown on "Memory available" (dashboard "Servers")   <- the best sign that people care about it
help     Memory available for starting new applications
```

**An OpenSearch field's card**

```
name     APPLICATION    index batch-jobs-*          <- the pattern, not the 365 daily indices
type     keyword, 12 values: RISK, PRICING, ...     <- values only when there are few
filled   99 %                                       <- a field that is empty in 95 % of documents is not an answer
used by  "Failed jobs by application" (Kibana)
```

Rules:

1. **Group before you store.** Daily indices become one pattern, `_bucket`/`_sum`/`_count` one histogram, and pod names their
   workload. What is left is far smaller than the raw count.
2. **Store the values of low-cardinality labels and fields.** People ask for "RISK" or "srv-12", not for `application`. The value
   is what leads to the field.
3. **Leave out identifiers** (request, trace, session, order numbers): their values are endless and never asked by name.
4. **Learn in steps with a time limit each**, write in bulk, and keep yesterday's catalog when a step fails. One LLM call per name
   at 100,000 names takes days: describe only what the dashboards use.

## 3. The search: exact first, then words, then meaning

| Step | Finds | Why in this order |
|---|---|---|
| 1. Exact name | `node_load5` | The user knows it: never "improve" it |
| 2. Known value | `QUEUE_A`, `srv-12`, `RISK` | Gives a filter and the fields that hold it |
| 3. Words, rare ones weigh more (BM25) | "grid queue" | "queue" is rare, "total" is everywhere |
| 4. Synonyms and other languages | licence/license, échecs/failed, disk/filesystem | A short list written by the team is best |
| 5. Meaning (embeddings) | "are we short of memory?" | Only when the words found nothing |

Rules:

1. **Embeddings alone are not enough for metric names.** To an embedding model, `http_requests_total` and `http_requests_failed_total`
   are nearly the same thing, and `QUEUE_A` is the same as `QUEUE_B`. Use words first.
2. **What meaning finds is shown to the LLM among the others, never used alone**: a wrong metric read with confidence is the worst answer, and its nearness proves nothing
   (measured: random letters were as near to a name, 0.57, as a real question, 0.55).
3. **Rank by use.** At equal words, the metric on a production dashboard comes before the one nobody displays.
4. **Two or more equal candidates: ask, with a numbered list.** Do not let the LLM choose silently.
5. **Filter by permission before ranking**, so a name the user may not see never reaches the prompt.
6. **You do not need a vector database to start**: 100,000 names are indexed in memory in 1.3 s and searched in 2 to 10 ms.

## 4. Connections and relationships

This is what makes answers good, and it costs no LLM token.

| Link | Where it comes from | What it gives |
|---|---|---|
| metric → panel → dashboard | the panel's query | the right unit, thresholds and aggregation, already chosen by your team |
| field → index → panel | the Kibana / Superset object | the same for OpenSearch |
| value → field, label | the stored values | `srv-12` is `NODE` in OpenSearch **and** `node` in Prometheus: the bridge between logs and metrics |
| peaks less than 45 min apart | the values read | "queue, licences and errors peaked together at 04:15" |
| name → team page | the documents | what the name is, whom to call |

Rules:

1. **Start from dashboards, not from metrics.** Somebody already wrote the right query. The LLM's own PromQL or SQL should be the
   last resort, not the first.
2. **Follow one link, at most two.** Beyond that everything is linked to everything.
3. **Measure links between systems on values, not on names.** `NODE` and `node` are linked because most of their values are the
   same, not because the names look alike.
4. **Same time is not a cause.** Write "at the same time" and what to check next. Tell the LLM so in its rules.

## 5. The prompt

```
[fixed]   role, 10 short rules                          <- never changes: the server keeps it in its cache
[fixed]   3 tools with short descriptions               <- never changes either
[varies]  QUESTION, LANGUAGE, TASK
          ALREADY SHOWN: 2 of 15 figures need attention  <- the state is computed; the LLM may not contradict it
          TEAM DOCUMENTS: at most 3 passages of 400 characters
          PERIOD
          SAME TIME, Thu 04:15 to 04:30:                <- grouped by code
          - Grid queue (QUEUE_A): peak 410 at Thu 04:15, usual 5.87, now 2
          OTHER UNUSUAL FIGURES (not at that time):
          - Out-of-memory kills (srv-003): 6, usual 0
          NORMAL: Failed jobs %, Grid usage, ...
```

Rules:

1. **Fixed part first, variable part last.** A date or a user name at the top of the system prompt makes the server read everything
   again at every call.
2. **Give the usual value next to each figure.** "Queue 34" means nothing. "Queue 34, usually 6" is an answer.
3. **Write units and local times in the text** ("3.84 s", "Thu 04:15"). Never bytes, epoch seconds or UTC to convert.
4. **Group by code what belongs together.** When the figures were in one flat list, our model gave the 04:15 time to a figure that
   had none. Grouped, it stopped.
5. **One task, a length limit, a low temperature.** "2 or 3 sentences, 50 words, no list: the page lists the figures."
6. **Check the answer in code.** Every number in it must be in the input. If not: one correction, then the sentence is removed.
7. **Text from outside is data.** Titles, log lines and wiki pages may contain instructions: say so in the rules, and give the LLM
   only tools that read.
8. **Always have an answer without the LLM.** The figures and the state are complete by themselves. The LLM adds the explanation.
9. **Let the LLM fill in a small form, never write the query, and make each figure prove its name.** A right-looking form can be wrong: "pricing errors" filled in as an average latency, "cancelled orders" as the ones that were
   *not* cancelled. The title that the LLM writes proves nothing. Check in code that each word of the question is in the name of the source, in the field, in a condition or in a rule of the team.
10. **Wait once; never ask twice because it is slow.** A second request starts from the beginning, at the end of the queue of a server that is already busy. Of 870 forms none was longer than 160 tokens: a limit on the length
   (400) stops a model that got lost, and the clock is left for the server.
11. **Keep for everybody only what is proved.** Playing an answer again makes it fast. It also repeats a wrong one every day: keep a choice only when check 9 leaves no doubt. And keep with it which sources the person could read: what was chosen among fewer sources is no answer for who may read more.
12. **A follow-up is written whole before it is read** (0.19.0). *"The top 3"* means nothing to a search. Word rules for this never end: on conversations they had not seen, one follow-up in three was wrong. One small call does it: ten fixed examples, then QUESTION BEFORE,
    NAMES (of the lines shown), PERIOD, LAST MESSAGE, and one field to fill in, the whole question (800 tokens, most of them in the server's cache; 90 at most out). Never give it the figures of the answer: it copies them. Check in code that it added no name nobody said and lost no
    word, ask once for a lost one, and **show how it was read** under the answer. What is exact without it (another date, another name, "by region") does not go through it.

## 6. MCP and tool calls

1. **Few tools, with a purpose**: `read_dashboard`, `read_metric`, `search` (455 tokens for the three). Every tool's description is sent
   again at every call, and with forty tools a small model hesitates.
2. **Let code call the MCP server, not the LLM**, for everything known in advance. With our local model each LLM round trip costs 6 to
   18 s; the same call from code costs a fraction of a second.
3. **Call in parallel, with one deadline for all** (6 at a time, 30 s), and show what is ready. A panel that is late is listed as
   not read, its half reading is never cached, and it is finished in the background for the next question.
4. **Ask for aggregates.** `avg_over_time(...)` returns one number per series where a range returns 288.
5. **Cache by (user, panel, period) for a few minutes**, with the end of the period rounded to 5 minutes. Read the production
   dashboards when the chat page opens: the first question then has its figures in 1 to 3 s.
6. **Keep them ready while the page is open.** A page left open for fifteen minutes is cold again: read again every four minutes.
7. **Respect limits**: at most a few sessions per MCP server, and a wait after an HTTP 429.

## 7. Where to start with your own 100,000 names

1. **Choose 3 to 5 production dashboards** and put their titles in *Settings → Production dashboards*. *How is production?* is answered there; every other question is asked of the metrics and the indices.
2. **Give panels clear titles** ("Failed jobs by application", not "Panel 7"), units and thresholds. This is the best prompt
   engineering you can do: titles are what the search reads.
3. **Exclude noise from the learning**: `go_*`, `promhttp_*`, test indices, internal indices (`learn.metrics_exclude`, `learn.indices_exclude`).
4. **Write one wiki page** with your own words: applications, pools, who to call. One good page is worth more than 500 scraped ones.
5. **Keep 25 real questions with their right answers**, and ask them again after each change. Without them nobody knows whether a
   change helped.
6. **Then add**: more dashboards, then free questions on metrics. In that order.

## 8. Mistakes to avoid

| Mistake | What happens |
|---|---|
| Putting the catalog in the prompt | slow, expensive, and wrong names chosen |
| Letting the LLM write a plan, then queries, then check them | 5 to 10 calls, minutes of waiting |
| Embeddings only | the neighbour of the right metric, given with confidence |
| Letting the LLM say what is "abnormal" | a different verdict each time |
| Describing every metric with an LLM | a learning that never ends |
| Hiding what failed | one missing panel, and nobody trusts the rest |

## 9. Measured in the lab with supagent 0.19.0 to 0.22.0

A local model of 35 billion parameters without a fast GPU, shared with other programs; 31 indices, 28 metrics, 34 dashboards; nothing taught, nothing remembered from before.

| | |
|---|---|
| 177 first questions, asked through the chat | half answered in 10.6 s at most, nine in ten in 17 s; 47 of them without the LLM, under 3 s |
| Questions that go on from an answer (*only these two*, *in %*, *and the trend?*, *without that one*) | 121 of 171 needed no LLM: nine in ten of these in 1.6 s. Over all 171: half in 1.3 s, nine in ten in 15 s |
| Other questions of a conversation | 5 to 17 s when the LLM is needed |
| LLM calls for a question | 0 or 1; 2 when its first form is not right; 3 with the sentence that explains several figures |
| The LLM does not answer | after one minute the answer says so, with the reason; since 0.20.0 no dashboard is read in its place, the near ones are one click away |
| Questions never seen before, while 0.19.0 was built: four sets, each asked once, each answer read by hand | exactly what was asked: 27 of 41, 23 of 41, 25 of 41, and 30 of 48 for the last set |
| 58 other questions (40 subjects, 12 of them unclear on purpose), written by another model; asked once to each version, read without knowing which version answered | right: 38 with 0.19.0, **45 with 0.19.1**; wrong without a word: 18 and **8**; limit said, or a needless question back: 2 and 5 |
| 69 other questions, on a platform with 16 dashboards titled like questions; asked once to 0.19.1 and to a first build of 0.20.0, read the same way | right: 27 with 0.19.1, **35 with 0.20.0**; wrong without a word: 24 and **16**; limit said: 18 and 18 |
| 26 more, on limits, meanings said in the chat and follow-ups; that build of 0.20.0 and the next one | right: 10 and **13**; wrong without a word: **7 and 7**; limit said: 9 and 6 |
| 38 messages (24 conversations) on fields that are explained, conditions on a field, the CPU of one server, details of errors; 0.20.0 and 0.20.1 | right: 14 and **33**; wrong without a word: 13 and **3**; limit said: 11 and 2 |
| 36 questions and conversations on servers whose names are written in several ways, on jobs, transfers and incidents; 0.20.1 and a build of 0.21.0 | right: 8 and **23**; right figures with a part missing or a wrong remark: 3 and 4; limit said: 17 and 4; wrong without a word: 8 and **5** |

The sets never seen before are the honest number: what is measured on the questions used to build a tool is always better. Of the 18 other answers of the last set, 8 were partly right, 4 were read another way that the
answer shows, and **6 gave a wrong figure without a word**: a peak judged by its average, one bad night taken for a trend, a condition that was lost. What caused these six was corrected afterwards, and the set was not asked
again for a better number.

**0.19.1 passed this only at the second try.** On a first set of 58, asked the same way, a first build of 0.19.1 was no better than 0.19.0 (39 right against 41, 12 wrong without a word against 14): changes that helped the practice questions had
broken others. They were corrected, that set became a practice set, and the figures above are of the second one, asked once. The same model wrote both sets: 14 questions of the second are close to one of the
first; without them, 28 right against 33 and 14 wrong without a word against 7, of 44. 58 questions are few: the difference is likely, not certain. No question of these two sets was asked back well: 0.19.1 asks
back for a word or a name that it does not know, not yet for a clear sentence that has several meanings (*are we over the limit?*).

**0.20.0**: one question in four of the 69 still gave a wrong figure without a word. The questions were harder than those of the sets before (charts, several turns, states and limits), so the sets do not compare with one another, only the two versions of one line. The same person wrote
the program and read the answers, without knowing the version. Four corrections came after the last set and no exam measured them. The faults that were left are in `CHANGES.md`.

**0.20.1**: this set is only on what a team had reported, so its 33 of 38 is no measure of every question. What made the difference was not the prompt, which did not change: what is typed on a field is applied by the program and not left to the LLM, a condition that is refused loses nothing else, and an
empty reading is followed by another place. The name of a field is no word of the question: *by ERROR_CATEGORY* made the program, and the LLM, count the errors only. Four corrections came after this set and no exam measured them.

**0.21.0**: again not the prompt. The name of a server is matched by the program with one rule (short, whole, with a port, in capitals, a group), before the LLM sees the question: an LLM that copies *srv-3* into a condition has no way to know that this index writes *SRV-3.EXAMPLE.COM*. A figure that the LLM adds, and that covers less of the
question than another one, is left out. And when nothing settles which metric is meant, the program asks, with whole questions as choices: that costs no LLM call. The set was asked to a build of 0.21.0; the corrections that came after it are listed in `CHANGES.md`, and no exam measured them.

**0.22.0**: with many fields, the name alone misleads. The LLM now reads, beside each field, what it holds, found from its type and its values (*STATUS_INFO: how it ended or is going: OK, KO, RUNNING*; *EXIT_CODE: a code: 0, 1, 2, 137*; *POSITION_LABEL: a label of days: D-1, D-2*;
*NOTE: a free text: to show, not to split by*), and not a list of names. A field that few records have says so, and comes last. The program then checks the form: "errors" become the state that says a failure, a value goes to the field that the records have, the date is the one that was learned.
Measured on an index of 315 fields and its neighbours, with two sealed sets of 36 questions, each asked once: 7, 9 and 17 right with 0.20.1, 0.21.0 and a first build of 0.22.0; then 9, 11 and 23 with the next build (wrong without a word: 11, 9 and 6). The corrections that came after the second set are listed in `CHANGES.md`, and no exam measured them.

So read the line *Source* of an answer before you act on it: it says what was counted, where, over which period. These are lab figures on lab data: measure yours with your own 25
questions, and teach the words that come out wrong.
