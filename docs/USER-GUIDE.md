# supagent user guide

For supagent 0.22.1 on Apache Superset 6.1. The installation is in [START-HERE.md](START-HERE.md) (one page) and `INSTALL.txt`; every setting in [SETTINGS.md](SETTINGS.md).

| You are | Read |
|---|---|
| Somebody who asks questions | The first page, down to *Daily reports* |
| Somebody who knows the data (AI Editor) | also *Teach*, *The Map*, *The Data dictionary* |
| The administrator | also *For the administrator* and *When something is wrong* |

Four entries in the menu: **Chat** (ask), **Map** (what is linked to what), **Teach** (tell the chat what your words mean), **Settings** (administrators).

The chat does one thing, fast: **it reads your metrics, your indices and your dashboards, gives the figure, and says whether it is usual**. It reads Prometheus and Mimir,
OpenSearch, Superset, Grafana and Kibana (OpenSearch Dashboards). It creates and changes nothing.

Grafana panels are computed on Prometheus or Mimir and, since 0.14.2, on **OpenSearch or Elasticsearch** datasources: counts, averages, sums,
percentiles, rates, ratios, logs. The figures of the last ones are read through Superset's own OpenSearch database, with your rights. What is not computed (PPL,
ES|QL and DSL queries, traces, value scripts, derivatives, calculations on each step of time) is named with its reason.

## Open the chat: production at a glance

Before you ask anything, the empty chat says the state of production in one sentence: *2 of 15 figures need attention*, or *Nothing unusual*. Under it, the few lines to look at, the worst first, each with its figure and its
usual value. **Click a line: its question is asked.** What was unusual in the last 24 hours and is back to usual is one line more. The LLM is not used for this, and the page follows production as long as it stays open (every two minutes).

**The ready questions (0.20.0)** are *How is production?*, when its dashboards are chosen, and the ones that an administrator adds: *Settings → What the chat does → More ready questions*, a question and the dashboards that answer it
(*How is the night batch?*: two titles). It is answered as *How is production?* is, from these dashboards only. No other question is proposed there.

## What to ask

| You want | Write |
|---|---|
| The state of production | *How is production?* |
| What happened together | *Why did it happen?* (after an answer) |
| One dashboard | *Analyse Shop servers* |
| A server (0.16.1) | *CPU of srv-12*, *free space on srv-12*, *memory of srv-12 and srv-14*, *CPU by region* |
| One name | *Any problem on QUEUE_A?* |
| Another period | *And yesterday?*, *yesterday evening*, *since Monday*, *the weekend*, *last 6 hours*, *2026-09-24 08:00 to 12:00* |
| One moment | *What happened at 04:15?*, *errors 2 hours ago*, *yesterday at 14h*: half an hour on each side |
| A ranking | *Failed jobs by application yesterday* |
| The first ones (0.19.0) | *Which 5 servers have the highest CPU now?*, *top 3 pools by failed jobs this week* |
| A figure (0.15.0) | *Which server had the most failed runs last week?*, *average amount of the orders per country yesterday*, *in prometheus, network traffic per region* |
| Several figures (0.18.0) | *Failed jobs and CPU per server yesterday*, *what share of the orders was returned, by country?* |
| A chart (0.20.0) | *Chart of the failed jobs by application yesterday*, *plot the CPU of srv-12*, *compare SHOP and STOCK in a chart*; after an answer: *make a chart of it* |
| What a word means, for this conversation (0.20.0) | *For us a bad job is FAILED or KILLED*, then *how many bad jobs yesterday?*; *only PROD from now on* |
| Two dates (0.18.0) | *Compare the failed jobs of yesterday with last Monday, by application* |
| Over time (0.18.0) | *Failed jobs per hour yesterday*, *open tickets per day over the last 7 days* |
| Errors, wherever they are (0.19.0) | *Errors last night?*, *what failed yesterday?*, *what changed since yesterday?*, *what changed for SHOP?* |
| Since when, how often, the first and the last (0.19.0) | *Since when does PRICE fail?*, *how often is it late?*, *when was the last run of PRICE?*, *the oldest open ticket?* |
| At what hour (0.19.1) | *What time did the batch finish last night?*, *when does it start usually?*, *did it finish late?*, *is the daily report out?*, *at what time is the report due?* |
| The records themselves (0.19.1) | *The last 5 failed jobs*, *the 10 oldest open tickets*, *the 3 biggest orders yesterday* |
| From one date to the other (0.19.1) | *How long do tickets stay open?*, *average delivery time by country* |
| What a thing is (0.19.1) | *What is SHOP?*, *what does SHOP do?*, then *is it ok?*, *and STOCK?* |
| Who is missing (0.19.0) | *Which servers sent nothing today?*, *which jobs did not run last night?* |
| Several times (0.19.0) | *Which jobs failed 3 times or more this week?* |
| Why (0.19.0) | *Why do the jobs of PRICE fail?*: the error codes, the places, compared with the usual |
| When it is full (0.19.0) | *When will the disk of srv-12 be full?* |
| No figure in mind (0.19.0) | *What's up?*, *it's slow*, *which region is the worst?*, *compare SHOP and STOCK*: read from what fails; the answer says which figure it took |
| A link (0.19.0) | *Does the queue follow the number of jobs?* |
| One server, whole (0.19.0) | *How is srv-12?*: its state, processor, memory, disks, databases, probes |
| How something goes (0.19.1) | *Did the night batch finish?*, *anything weird with the orders?*, *what's up with the tickets?*: its number and what goes wrong in it, beside the usual |
| Near a limit (0.19.1) | *Are the servers overloaded?*, *is srv-3 full?*, *did we run out of licences?*: yes or no, and which ones, at their highest moment |
| Up or down (0.19.1) | *Did the returns go up last month?*: yes or no, against the month before |
| The last one (0.19.1) | *How long did the last run take?*, *how late was the last report?* |
| After a list (0.19.1) | *Was that on POOL_B?*, *is SHOP the worst?*, *and the failed ones?* |
| What there is (0.19.0) | *What do you know about the orders?*, *which metrics are there on the network?* |
| The list | *Which dashboards do you know?* |
| A daily report | *Send me the production report every day at 8:00* |

French works the same way (*Comment va la production ?*, *et hier soir ?*, *depuis lundi*).

**Periods as people say them (0.19.0)**: *last business day*, *from 01/09 to 15/09*, *in September*, *week 38*, *month to date*, *same day last week*. The answer always says the dates that it read.

**A slip, an unclear or a wrong question (0.19.0)**:

| You write | The chat |
|---|---|
| *failed jobs yestarday* | answers for yesterday, and says *Read as: yestarday = yesterday* |
| *cpu*, *disk*, *jobs* (one word) | gives the figure, or what can be read about it |
| *the RISK application*, when none has this name | offers the ones that hold it: click one |
| *failed jobs on 31/02*, *failed jobs next week* | says that this day does not exist, or that nothing is recorded yet, and gives the last 24 hours |
| *restart srv-3* | says that it only reads, and what can be asked instead |
| a word that nothing here has (0.19.1) | reads it as what it can only be, and says which; when it can be several things, **asks you once: click one**. It knows afterwards. The choice is in the *Teach* list: change it or remove it there |
| the same, and nothing here is near it | says so (*I do not know ABCD*) and where to teach it. It never gives another figure in its place |
| *new york*, *France*, *srv west 9* (0.19.1) | reads NEW_YORK, FR, srv-west-009, when your data write them so |
| *DAILY_PNL*, when the names are longer (0.19.1) | reads DAILY_PNL_OFFICIAL and says so, or asks which one when several names have it |
| *and the pending ones?*, when there is no such state (0.19.1) | offers the states that these records have |
| *the failed jobs*, when two sources have them (0.19.1) | answers from one, and offers the same question of the other: one click |

### The usual exporters

Nothing to configure for these: the program knows how each figure is calculated, and which value is a problem. No LLM, one to four seconds. An exporter that you do not have is simply not proposed.

| Exporter | Ask |
|---|---|
| Servers (node, windows, telegraf) | *CPU*, *memory*, *disk*, *load*, *network*, *swap*, *which servers are down?*, *failed units*, *restarts*, *clock offset*, *open files* |
| Oracle | *is Oracle up?*, *tablespaces*, *Oracle connections*, *ASM space* |
| PostgreSQL | *PostgreSQL connections*, *replication lag*, *longest transaction*, *deadlocks*, *database size* |
| MongoDB, MySQL, Redis | *MongoDB connections*, *replication lag*, *Redis memory*, *databases down* |
| blackbox | *which probes fail?*, *probe time*, *certificates that expire soon* |
| Loki, Mimir | *Loki errors*, *Mimir latency*, *what did Mimir refuse?* |
| All of them | *which exporters do not answer?* |

An exporter writes hundreds of metrics and most are never looked at. They are not deleted and need no sorting by you: the ones of your dashboards and of this table come first, what an exporter says about itself comes last, and a metric
that you write by its exact name is always found.

## A question to the data themselves

**A question is asked of the data**: the indices (OpenSearch, through osagg) and the metrics (Prometheus, through promagg). **A dashboard is read only when you ask for it (0.20.0)**: the state of production, *analyse* or *open* a
dashboard, *the dashboard ...*, *any problem on* a name. A dashboard whose title looks like your question (*Failed jobs*) does not take it any more, nor does the word *chart*. When the data cannot answer, the chat says why
(the LLM did not answer, you may not query this database, nothing is learned of it yet, nothing here says this word) and gives the dashboards that come near as buttons: you decide.

For a figure that is not one of the usual ones above:

1. The program finds the one to three sources whose names, fields, values and descriptions fit your words; the definitions of the *Catalog* come with them:
   its rules and guides (of a long text, the sentences that write the condition), its glossary, its saved metrics, what the codes of a field mean (*2 = failed*), and before them what was said in this conversation.
2. The LLM fills in a small form: which source, what to calculate, which conditions, one line per what. It never writes a query.
3. The form is checked against what the source really has. A field or a value that does not exist is refused with the right names, once. Then **each figure must prove its name (0.19.0)**: *cancelled orders* must be the ones with STATUS = CANCELLED, *errors* must be counted
   and not an average of something else. What cannot be proved is corrected, asked again, or said to be missing.
4. The query is written by the program, explained by osagg before it runs (it is refused if it would bring the documents back one by one), then run for your period and
   for the same period of the weeks before.
5. The answer is written by the program: who comes first, the table, what is unusual. It uses the words of your question (*Failed jobs by pool, yesterday*); the line **Source** under it says exactly what was read: *documents in parcel-runs where
   STATUS = FAILED by ROBOT*. Read it: when a word of your question was understood in another way, it shows there.

An index whose records had stopped before your period is taken only when no other fits, and the answer says the day of its last record. **A 0, or *none*, is real**: the source has records of this period and none is what you asked; for a limit, the answer gives the nearest value (*above 90%: none, the nearest is 89.6*). When it has none at all, the answer says so first. In a table of several figures, **–** means that a source does not measure this name at all.

*Per day* without a date is the last 15 days, *per week* the last 8 weeks. The days before the first record of an index are not shown as *0*: the answer says when it begins.

*How many tickets are still open?* counts all those that are open now, whatever the day they came. Say a date (*opened yesterday*) to count those of that day.

**What you say of a word is kept for the conversation (0.20.0).** *For us a bad job is a job FAILED or KILLED*, *by long I mean more than 2 hours*, *only PROD from now on*: the chat answers *Noted*, uses it in every question after, and
says *Read as you said* in the answer. Say what it is about when a word has two meanings: *for batch jobs, "long" means longer than 4 hours*; the orders keep their own. *Forget that* ends it. It stays in this conversation and is given to nobody else; what the whole team means is written in *Teach*.

**Then go on in short; the conversation is kept (0.16.1).** *And the week before?*, *only for robot-3*, *only FR and DE*, *compare FR and DE*, *and its memory?*, *which one is higher?*, *what is the main error of them?*, *why?*, *who receives it?*, *which country has the most?*, *how often is it late?*, *the oldest one?*, *split it by channel*, *show me the first one*, *compare the top two*, *remove robot-3*, *just the first two*, *and the least?*, *and the total?*, *what is the average?*, *the best zone?*, *are they late?*, *when was the peak?*, *which one is getting worse?*, *is it worse than yesterday?*, *compare*, *the total last week?*, *and the trend?*, *in %*, *is it a lot?*, *the same for STOCK*: the subject, the period and the
names of the last answers are carried on, until you name others. A name that nothing holds is said (*I do not know ABCD*), one that this figure does not have too (*Orders: no region here. It has: country, channel...*), and the subject stays. Most of these follow-ups need no LLM. When a short one leaves too much out (*what runs on the first?*), it is first written as a whole question, and the answer ends with how it was read: *Read as: what runs on
srv-7?*. If that is not what you meant, ask the whole question yourself. To choose the source yourself, name it: *in the parcel-runs index, ...*, *in prometheus, ...*. (0.22.0) Then nothing else is read. Any sign between its words will do (*parcel_runs\**, *parcel runs*); after an answer, *only on the parcel-runs index* asks the same question there. When two indices have the same name but for a sign and the one that you name has ended, the answer offers the other one.

**Show the chat how to ask (0.22.0)**: *failed runs of robot-3 yesterday, like the chart Breakdown of the stops*, or after an empty answer *see this chart: Breakdown of the stops*. The index of the chart, its conditions and what it splits by are used for your question, and the first line of the answer says so.

**A question that names no source (0.19.0)**: *errors*, *what failed last night?*. The program looks at the fields and metrics that say by themselves that something went wrong: a status with the value FAILED, a flag LATE, an HTTP code 5xx, a server that
does not answer. Those that your dashboards show come first. Nothing to configure, no LLM.

**To get better answers, teach the chat your words** (*Teach*, below), and describe the data in the *Catalog* (*Data dictionary*, below): a sentence on an index, on a field, and the team's own definitions as rules, for example *Failure rate: the part
of the runs with STATUS = FAILED; the test channel is never counted*. They are given to the LLM with the sources they name.

**How to write a filter so that it is always applied (0.20.0)**: one short sentence, the word that people say, then the field and its value as the data write them. *A heavy job is a run with DURATION_S > 7200.* *An abandoned job is STATUS = KILLED.* *A red job
is a run in ENV = PROD whose STATUS is FAILED or KILLED.* Write it where it is easiest: in *Teach*, in a rule, or in the description of the index. One place is enough. Then ask *how many heavy jobs yesterday?*: the answer shows the filter
beside the name, *Heavy jobs (DURATION_S > 7200)*, and on its *Source* line. When it shows in neither, it was not applied.

**When you know the fields (0.20.1)**: name them, the program applies what you type. A sentence that only explains can come first, in the message or in one before; it counts for the whole conversation.

| You write | What is done |
|---|---|
| *errors of SHOP today with DAY_LABEL = D*, *... for the day label D*, *STATUS != SUCCESS* | The condition is in the query, always. If no record has this value, the answer says which values there are; if the source has no such field, it says so |
| *... and show me their categories and their descriptions* | The total, how many of each category, then the last ten records with these fields |
| *the last 5 errors of SHOP with their message and their server*, *list the failed jobs of yesterday* | The records themselves, the newest first, with these fields |
| *The fields of the errors are APPLICATION, STATUS, CATEGORY. How many today?* | The first sentence says where to look, the second one is the question |
| *cpu usage of srv-3*, *of srv-3.example.com*, *and for srv-4?* | A metric that has this server is searched, also when the server was never learned. If none gives its CPU, the answer says in which metrics the server is |
| *do the same for STOCK*, *same but yesterday*, *same by region*, *use DAY_LABEL D-1* | The question before, with this change only: its conditions, its list and its columns stay |

When nothing can be read, the answer says what was looked at and why. No page of the team is given in the place of a figure.

**The name of a server (0.21.0)**: write it as you like, with or without its domain, its port or its capitals. For several of them:

| You write | What is read |
|---|---|
| *cpu of srv-lon-\**, *srv-lon-.\**, *all srv-lon* | Every server whose name begins so, one line for each |
| *cpu of srv-(lon\|par)-0[1-3]*, *srv-1\|srv-2*, *srv-lon-\d+* | A regular expression with `.*`, `\d`, `[1-3]`, `(a\|b)` or `\|`: the servers that it matches, up to 100. When none is written so, or more are, the answer says it. A pool or a job too: *queue of POOL_0[1-3]* |
| *failed jobs and memory of srv-lon-\** | Both figures, from two sources, for the same servers |
| *load on the lon servers*, *the servers in London* | Every server that has this piece in its name |
| *cpu of app-1*, when there are two (*app-1.paris...*, *app-1.london...*) | The chat asks which one; *both* gives both |
| *is srv-3 up?* | Whether it answers; how it is, when nothing measures that |

**The fields and the dates of an index (0.22.0)**:

| You write | What you get |
|---|---|
| *failed jobs, only on the job_events index* | The figures of this index, and of no other |
| *what's in the job_events index?* | Its records, its date, what each field holds, and questions to ask |
| *where is STATUS_INFO?* | The indices that have this field, and what it holds in each |
| *what values can STATUS_INFO take?*, *what statuses exist?* | The values that were learned |
| *notices closed this week*, *opened yesterday* | Counted by the date when they were closed, or opened, when the index has it; *Source* says which date was used |
| *no, only SHOP*, *no, by host* | The figure before, with this change |
| *errors of today for DAY_LABEL D-1*, *DAY_LABEL value (D-1)*, *the D-1 errors* | The records with this label. D-1, D+1 and D are three labels: the one that you type is the one that is read (0.22.1) |

**When your question can mean several things (0.21.0)**, the chat asks which one you mean, with two to four whole questions. Reply with the number, or with a word of it. It remembers the choice. To decide for everybody, write the word in *Teach*: what is taught there is never asked back.

**A limit on a number (0.17.0)**: *failed jobs that ran more than one hour*, *trades above 5,000,000 EUR*. It is asked of a number field of an index, in the unit of the field: give the field its unit in the *Catalog* when the learning did not find it. Since 0.20.0 the limit that you say comes
before a ready flag of the index (*LONG_RUNNING = true*). What has not ended has no duration: *running for more than 2 hours* is read from the time it began; an index that writes one line for each change of status cannot tell which jobs still run, and the answer says so. When a limit could not be applied, the answer says so.

## Several figures, two dates, a computation

Ask it in one sentence, as you would ask a colleague. The figures may come from different sources: jobs of OpenSearch, CPU of Prometheus.

| In your question | What the program does |
|---|---|
| *A and B per server* | Reads both, one line per server. Up to five figures |
| *share of*, *rate of*, *A compared with B*, *difference between* | Computes it on all the values read, not on the lines shown |
| *their part of the total* | One column more: the part of each line in the total |
| *compared with last Monday*, *yesterday and the day before*, *today and yesterday at the same time* | Reads both dates, with the same length, and gives the change |
| *the biggest increase*, *which one dropped the most* | Puts it first, by the change |
| *per hour*, *per day*, *per week* | One line for each. *Sales by channel and by day*: a column for each channel, up to five |
| *the top 5*, *the highest*, *the lowest*, *which one* | Puts it first and says it above the table |
| *above 80%*, *more than 100 failed jobs*, *at most 5* | Keeps only these, and says how many there are of all. None: it says who is the nearest |
| *which applications have no failed job* | Names them, of all the ones that were learned |
| *average*, *median*, *p95*, *longest* | Calculated by the source itself |

A figure that no source gives is named: *Not answered: "maximum duration"*; the others are answered. The line *Source* says exactly what was read for each figure.

The first time, the LLM reads the question: 10 to 30 seconds with a local model. **The same question on another date, or for another server or application, needs no LLM: 1 to 4 seconds.** Nothing to do for it. It is forgotten after two weeks, when
somebody teaches something, or when an answer is said to be not right.

**Does A follow B? (0.19.0)** *Is there a link between the CPU and the failed jobs?*, *does the queue follow the number of jobs this week?*: yes, only a little, or no, with a small picture of each over the same hours. The number beside (0.87 on a
scale of 0 to 1) says how alike the two lines move. A link is not a cause.

## Teach: what your words mean

The program finds the source of a question by the names, the fields and the descriptions it learned. Your team knows more. **Teach** (AI Editors and Admins) has one box: write one sentence, see what was understood, keep it.

| Write | It teaches |
|---|---|
| *failed jobs = runs with STATUS=FAILED* | A figure: its source, its calculation, its conditions. Questions with these words need no LLM, for any thing, period and "by" |
| *failed jobs, jobs en échec = ...* | Several ways to say it |
| *late = more than 2 hours after the planned time* | An explanation, given to the LLM when a question has the word |
| *stock = dashboard Shop* | The dashboard to read for this word |
| *https://wiki.example.com/runbook* | A wiki page: this page only, never the ones under it. The address of a git repository: the whole repository |
| Several lines, one sentence on each (0.19.0) | All of them, each with its result; the ones that are not understood stay in the box |
| *how many failed jobs yesterday?* | Nothing: it shows where the question goes, what is calculated and why. No figure is read |

The list under the box holds everything the chat was taught, also in older versions. **Try**, **Edit**, **Remove**, with *Undo*. A figure whose index or field no longer exists is marked *No longer used* with the reason; *Check everything* and the answers say it too. The longest words win: *failed jobs of the night* before *failed jobs*. **Suggest some**: the LLM reads up to six indices that
nobody explained and proposes sentences; keep the ones that are right.

A wiki on your intranet is refused until an administrator allows its domain: *Settings → Wiki page and documents → Allowed domains for documents*.

**The quickest way is under an answer:**

* **Not right?** opens the sentence that made the answer. Change it, **Keep it**, **Ask again**. Somebody who may not teach writes what was wrong: the AI Editors find it in the Teach list.
* **Helpful** asks *Always answer it this way?* and shows the sentence. Nothing is kept without your click.

## How to read an answer

1. **The first line is the answer**: the figure with its usual value, who comes first, or *yes* / *no* when you asked that. The code writes it, not the LLM.
2. **A table** when there are several lines, **a small picture** when it says it quicker. When you ask for a chart (0.20.0) there is always one: a line over time, a line or a bar for each name, two bars for two dates; or the answer
   says why nothing can be drawn. The program draws what it read, never the LLM.
3. **What was not applied** (*Not limited to SHOP: …*) is said before the figure; what was not read, right under it. Nothing is left out in silence.
4. **Details** (one click): the source, the exact period, the conditions, the query.
5. **What to ask next**: at most three whole questions that can be answered here, one click each.

For a dashboard or the state of production, the first line is the state (*2 of 15 figures need attention*), then the unusual figures; two or three sentences of the LLM say what happened together.

*Usual* is the median of the same hours of the 4 weeks before; with less than 3 weeks of history, of the same hours of the days before. A panel
needs attention when a value is well above or below its usual one, when its peak is higher than the peaks of those weeks, or when it crosses the
panel's own threshold. **Fewer errors, a shorter duration or more free space than usual is not a problem**: it is said apart, *Better than usual*.

**Dates without hours** (a business date, one load a day): these data are read by whole days, the last one that is over, and the answer says it under the source. *Today* is read
as it is and not compared.

An answer does not wait for one slow panel: when most of them are read, it comes, names the ones still being read, and finishes them behind.
Ask again a minute later: they are there.

The figures appear first, the sentences a few seconds later. A number that the LLM writes and that was not read is removed from its text, and the answer says so. When the LLM was needed to understand the question and did not answer
in time, the first line says it, and no dashboard is read in its place: ask again, or click one.

## Daily reports

Ask in the chat, or use the **Daily reports** button. A report arrives in its own conversation: the state, a summary, what changed since the
last report, a line per dashboard, the unusual figures. The button runs a report now, pauses it, deletes it, or adds the e-mail. Reports need a
Celery worker (beat, or the worker's own clock): the page says when none runs.

## The Map and the documentation

The **Map** tab shows what is watched and how it is connected. A box is a *kind* of thing (servers, applications, pools...), with how many there
are and how many are unusual in the last 24 hours. Point at a box to see its links; click it to see its values.

Type a name in the search box (or press `/`): a server, an application, a metric, an index, a dashboard. You see that one thing in the middle and
around it what it is linked to *now*, with the share of each and where it was read. **All of them: shared** means the link tells nothing: every
server runs every pool. *Ask: Any problem on ...?* puts the question in the chat. The address of the page can be sent to a colleague; they see what
their own rights allow.

The same questions work in the chat: *what runs on srv-3?*, *which applications use POOL_03?*, *who owns PAYMENTS?*, *what does job PRICE wait for?* Name the thing in the question.
Then *any problem on it?* gives its figures.

**Documentation** (second tab of the page) is written when you open it, from the dashboards and the map: nothing to build or to keep up to date.
Filter it with the box on the left; download it as Word, PDF or Markdown.

A kind is missing, or one is of no use? *Edit* on its page (*Always on the first page*, *Delete this kind*). For all at once, *Settings → What the chat does*:
`map.show`, `map.hide` (the name of its label or field, one per line), `map.kinds` (how many boxes).

## Change the map by hand

The map is made from the data. What the data cannot know, or get wrong, an AI Editor or an AI Admin says by hand. It always wins, the learning keeps it, and it is shown with ✎, who said it, when and why.
The form of a thing has one **Save** for all that you wrote in it; the page then shows the result.

| To do | Where |
|---|---|
| Change its name | open it, **Edit**, *Its name here*. The data keep theirs, written under it: both names find it, in the search and in the chat, and its links and metrics are still read |
| Delete it from the map | open it, **Edit**, **Delete from the map**. Your data are not touched; the next learning does not bring it back. Many at once: **Select**, then **Delete** |
| Say what a thing is: *a component, not a server* | open it, **Edit**, *It is one of the*; tick *Also the n others written the same way* when they are too. For a name *to confirm*: **Yes** or **No...** on its card |
| See the names to confirm, all kinds together | **Names to confirm (n)**, at the top of the map |
| Confirm, move or delete many names at once | the same list: narrow it (a word, a kind, a label or a field), tick the names, or all that the filters show, then **They are right**, *They are...* another kind, or **Delete** |
| The same for all the names written alike, those to come too | the kind, **Edit**, *Names that are something else*: `*_proxy_*` |
| The same for all that one label or one field holds | the kind, **Edit**, *Read in* |
| Describe a thing, add its own fields, its other names | open it, **Edit**, *What is known of it* |
| Say what it belongs to, uses or runs on, and why | **Edit**, *Linked to*: *belongs to*, the other one, why. The other one is not on the map yet? Type its name: it is added with the link |
| Take a wrong link away | the same form, *Its links now*: **Remove**, or **Remove all** for a whole kind |
| Add what the data do not show, or a new kind | **+ Add**, at the top of every page of the map; also under the search when it finds nothing |
| Rename a kind, move it, delete it | the kind, **Edit** |
| Take a change back | **Undo** just after it, or **Changed by hand...** under the map: *Take back*, or *Back to here* in the history |

**The learning learns from it (0.16.1).** Two names that you moved to the same kind, and nothing says otherwise: the few others written like them follow, marked *likely*, with the names and who said it. When many would
follow, or when they are like names that you added, it asks: *38 others written the same way: components too?* **Yes** or **No**, in the message after the save or in **Changed by hand...**, where *Learned from them*
lists what followed. It never goes against git, a document, or what somebody said of another name; a correction taken back teaches nothing any more.

**Metrics to check.** On a thing, or on a kind for each of its things: a metric, or an index with a condition (`STATUS=FAILED`). They are read when the thing is opened, for it alone, against their usual,
and the chat gives them when it is asked about it. When none is set, nothing is read.

## How sure is it?

Every link and every group of names on the map comes with a word and its reason, the same in the chat, in the documentation and for other programs:

| Word | Means | Example of the reason |
|---|---|---|
| **sure** | Several proofs that do not depend on each other agree | seen together in 2 indices and on 4 panels |
| **likely** | One proof | seen together in one index |
| **to confirm** | Only the names look alike | the same name, no value in common |
| **✎ said by hand** | Somebody of your team said it (0.16.0) | Ann, 3 Mar 2026: the nightly copy |

The proofs are the names two sources share, the documents and the series that hold both, the panels that use both, and the pages of your team
that name both. The LLM decides none of them. To make a *to confirm* sure, say it by hand (*Edit*), or add a dashboard panel or a wiki page that uses both names; to remove
a kind that is wrong, *Edit*, *Delete this kind*.

## What each name is

A label does not say what its values are: `instance` holds servers, and also identifiers, containers and applications. The learning's last step sorts them, from git
(inventories, compose files, Kubernetes, roles), the documents ("the server X", a table's column *Application*), the labels and fields that hold each name, and the way it is written
compared with the names already proved. The page of a thing says the verdict and its reason: *sure* (two proofs agree), *likely* (one), *to confirm* (they disagree, or the name
of its label is all there is). To settle a name to confirm: **Yes** or **No...** on its card (0.16.0), or write it in the wiki page or the repository that supagent reads ("X is an application"), then *Learn now*.

## The map for other programs (MCP)

`superset supagent mcp` serves the map to other agents and projects, read only: `system_map` (start here), `find`, `describe`, `how_linked` and `read` (figures
for a question in words). The answers are short texts written by code, made for a small local model. It acts as the user
`mcp.user`: give that user only the databases and dashboards the other projects may see. Before it listens beyond the machine, set `mcp.token`; callers
send it as `Authorization: Bearer <token>`, over HTTPS when they are on another machine.

## The tools for other programs: HTTP, and an MCP server outside of Superset

`superset supagent mcp` runs inside Superset's own python. For a program that lives elsewhere, the same tools are served over HTTP, with two more: `ask` answers a whole question and finds its source by itself; `route` says where a question would go, without reading anything.

```
superset supagent api add <name> --user <the Superset user it reads as>      # its key, shown once; the same name again: a new key
superset supagent api list
superset supagent api remove <name>
curl -H "X-Supagent-Key: $KEY" https://superset.example/supagent/api/tools
curl -H "X-Supagent-Key: $KEY" -H "Content-Type: application/json" -d '{"question": "cpu usage of srv-1 yesterday"}' https://superset.example/supagent/api/tools/ask
```

The answer has `text` (for an AI or a person), `status` (0.19.0: `answered`, `partly`, `unclear`, `no_data`, `not_found`, `not_allowed` (0.20.1: a missing right), `refused`, `unavailable`: a program knows how far to trust it without reading the sentence), `choices` (what an unclear question may mean), `next` (what can be asked after it) and `data`: the sources, the period, each figure with its usual value (several figures: with the second date, the change and the computation), who decided the source, and `notes`: what the answer says of its own figures (a condition that was not applied, dashboards read instead). `limited_to` and `not_limited_to` (0.21.0) are the conditions applied to every figure and those that could not be: read the second one before you use a figure. The address answers 404 until a caller is made. The caller reads with the rights of its Superset user,
which needs one of supagent's roles, and only reads. Grafana and Kibana are read with their service account: `grafana.roles` and `osd.roles` say which Superset roles may read them (empty: all). The key goes in `X-Supagent-Key`, or in `Authorization: Bearer` when no gateway uses it. Settings: `api.at_once` (2 questions at a time for each web process; the next ones wait up to 20 seconds, then get 429) and
`api.seconds` (50, under the time limit of your web server). One line of the log for each call: who, which tool, how long, how many LLM calls.

**Many programs (0.20.1).** A message that was answered once needs no LLM the next time, from anybody who has the same rights: about one second. One web process gives about 2 such answers per second, and more processes give more; `api.at_once` protects the pages of
Superset, raising it does not make it faster. A new question needs the LLM, which reads them one after the other: that is the limit when many different questions come at the same moment. A route on *Teach* that says the whole calculation needs no LLM.

**For AI assistants, `mcp-server/`** (in the source, not in the wheel) is an MCP server in python that relays these tools and checks its callers with your company's middleware. Its [README](../mcp-server/README.md) has the architecture on one page.

## The Data dictionary

Behind *Settings → Data dictionary* (administrators), or its address `/supagent/dictionary/`. **Teach** and the **Map** are enough on most days. This page is for writing more, and for looking.

| Tab | What it is for |
|---|---|
| **Knowledge → Catalog** | The definitions of the team: a KPI, a rule, a term, a calendar. An answer uses them when the question has their words. Every change keeps the version before |
| **Knowledge → Documents** | Files, wiki pages, git repositories the chat may quote. One address = one page; a repository = all of it. A file: drop it on the page |
| **Knowledge → Dashboards** | Which dashboards and panels the chat may look at |
| **Knowledge → Notes** | What the team wrote with `/note ...` in the chat: a decision, a fact of a meeting. An answer says whose note it is and when |
| **Data** | Each metric, index and field: its meaning, unit, values. Correct the meaning or the unit here; what somebody wrote is never replaced by the learning. *Deactivate*: the chat no longer uses it |
| **Search** | The same search as the chat's, to see what it finds for some words |

**What each field holds (0.22.0).** The learning looks at the type and at the values of each field, and says what it is in a few words. You see it in **Data**, under the name of the field, when nobody wrote a description:

| It says | For example | In the chat |
|---|---|---|
| how it ended or is going | STATUS: OK, KO, RUNNING | *failed*, *errors*, *running* are read here |
| how serious it is | SEVERITY: critical, major; PRIORITY: P1, P2 | *critical ones*, *urgent tickets*, one line for each |
| what went wrong | ERROR_CATEGORY: MEMORY, NETWORK | *errors by category*; the records without a value are not errors |
| a category; always X; a label of days | QUEUE: day, night; ENV: always PROD; DAY_LABEL: D-1, D-2 | one line for each value |
| a code | EXIT_CODE: 0, 1, 137 | one line for each code; never added up |
| a measure | DURATION, from 0.2 to 4,210 | average, total, highest, *more than 10 minutes* |
| a free text | ERROR_DESCRIPTION | *show me the descriptions*: the texts are listed, never counted by value |
| the time of the records; when it started, ended, was created; a date to come | SENT_AT, END_TIME, DUE_DATE | *today*, *last week* are read by the time of the records |
| one for each record; a number that names something | RUN_ID, PID | not proposed for a figure |
| only 3% of the records have it; empty | a field of one step | never chosen when another field has the same value in every record |

**The date of an index (0.22.0).** Many indices have several dates: `@timestamp`, `@timestamp_date`, a trade time, a due date. The learning takes, in this order: the one that you wrote in the *Catalog* (`time_field`); the one that the charts of your team use for this index (Superset, Grafana, Kibana); the main date column of its dataset; else the date that nearly every record has, that is not in the future and that has hours. The page of the index says which one and why (*Dated by SENT_AT (dashboards (3 panels))*). If it is not the right one, write it in the *Catalog*: it is used at once. The line *Source* of each answer names it when it is not the plain timestamp: *dated by SENT_AT*.

The chat says all this too: *what's inside the parcel-runs index?*, *which fields does parcel-runs have?*, *what values can status take?*

## For the administrator

### The roles

`superset supagent init` makes three, beside Superset's own. What a person can read stays what Superset gives them: databases and datasets.

* **Row-level security**: supagent asks Prometheus and OpenSearch directly, where Superset's rules do not exist. So a metric or an index with row-level rules for the person who asks is not read: the answer says it, and to open
  it in Superset. The charts of Superset's own dashboards are read with the rules applied.
* The **names** learned (applications, servers, statuses) and the descriptions are the same for everyone who may query the database.
* **Grafana and Kibana** answer with one service account: give their dashboards to the right people with `grafana.roles` and `osd.roles`.

| | AI Viewer | AI Editor | AI Admin |
|---|:---:|:---:|:---:|
| The chat, the map, the reports, notes for oneself | yes | yes | yes |
| Teach, correct the map, write the catalog, documents, notes for all | no | yes | yes |
| Settings, LLM usage, backups, delete the knowledge | no | no | yes |

`superset supagent grant anna --role viewer`, or the list of users of Superset. `superset supagent roles --apply` merges them into Superset's own roles (Admin, Editor, Viewer); `--undo` goes back.

### The settings, in order

| Step | Where |
|---|---|
| 1. Connect the LLM, then *Test the LLM* | *LLM* |
| 2. Connect Grafana (its MCP server) and Kibana | *Connections* (closed: click it) |
| 3. Choose the systems, and the **production dashboards** (3 to 5 titles) | *What the chat does* |
| 4. Choose which dashboards the chat may look at | *What the chat does*, **Choose the dashboards** |
| 5. **Refresh the dashboards**, then **Learn now** | *What the chat does*, *Daily learning* |
| 6. Add the wiki page of your team | *Teach*: paste its address. Its domain first in *Connections → Wiki page and documents* when it is on the intranet |
| 7. **Check everything** | *Is it ready?*: one line for each source, the LLM, the workers, with what to do when it is not green. The same: `superset supagent check` |

The page shows the settings that matter; the limits are under *Advanced*. All of them, with their defaults: [SETTINGS.md](SETTINGS.md). A value saved on the page wins over `superset_config.py` (`SUPAGENT_LLM_MODEL`), which wins over the environment.
On the command line: `superset supagent settings --set key=value`, `--unset key`.

* **Choose the dashboards.** A dashboard switched off leaves the chat at once. To keep a few only: *Deactivate all*, then switch those on; the new ones then wait for you.
* **Wiki: one page.** Only the page whose address you add is read, never the pages under it. The address of a whole Confluence space is refused (`docs.single_page`).
* **Git: the whole repository.** Its README and its Ansible inventories first, up to `docs.repo_files` files (1,000). The inventories say which names are servers, and their groups.
* **The learning** reads the names, the types, the units, the values and the dashboards, every night at `learn.hour`. No LLM call. Each step has its own time limit; one that fails or hangs is said with its reason and the next ones go on.
  *Learn now* starts one at once.

### What runs by itself

Celery beat calls supagent every hour; one Celery worker does the work. A worker without beat looks at the clock every five minutes too. Without any worker the chat works, but nothing below happens: *Is it ready?* says so.

| What | When | Setting |
|---|---|---|
| The learning | every day at 2 | `learn.hour`, `learn.days` |
| The backup | every day at 1 | `backup.hour`; the last 14 are kept, 30 days at most (`backup.keep`, `backup.keep_days`) |
| The daily reports | at the time each person asked | `reports.enabled` |
| The record of the LLM calls | 90 days | `usage.keep_days` |
| The history of the learning | 30 days | `learn.history_days` |
| The files of the answers | 7 days | `tools.keep_days` |
| The chats | kept | `chats.keep_days` (0: never deleted) |

What people wrote (catalog, corrections of the map, documents, notes) is never removed by age.

### Backups

*Settings → More settings → Backups*. One file a day with all that people wrote: the catalog and the corrections of the map, the documents, the notes, the daily reports, the descriptions of the data, the settings. No secret, no chat.
**Restore** puts back the parts that you tick; the present state is saved first, so it can be undone. A file of another server can be brought: a note or a report goes back to the person of the same name, and is left out when that person is not there.
A backup made before 0.19.0 is restored too, without the parts that no longer exist.

### LLM usage

*Settings → LLM usage*: calls, tokens, time, by day, by person and by kind of work; the slowest answers; the state of the servers.

### Commands

On a Superset host, with Superset's own configuration: `superset supagent <command>`. A command that removes something only says what it would remove, until you add `--yes`.

| Command | What it does |
|---|---|
| `init` | The tables, the permissions, the roles. Run it after each installation; it can be run again |
| `check` | Is it ready? What works, what is missing, what to do |
| `grant USER... --role viewer/editor/admin` | Gives a role |
| `settings [--set KEY=VALUE] [--unset KEY]` | Shows or changes the settings |
| `test-llm [--profile]` | A token, the model, one word; `--profile`: its speed |
| `learn [--database NAME] [--minutes N] [--stop]` | A learning now |
| `index [--refresh-docs] [--minutes N]` | The search and its vectors now; the documents read again |
| `ask "QUESTION" --user NAME` | A question from the command line, with that person's rights |
| `search "WORDS" --user NAME` | What the search finds |
| `knowledge [--changes DAYS]` | What was learned, for each database |
| `names` | How many names were learned: counts only, no name |
| `stats [--days N]` | Where the time of the answers goes |
| `backup`, `backups`, `restore NAME [--parts a,b] [--yes]` | The backups |
| `conversations [--user NAME] [--delete ID] [--yes]` | Lists or deletes chats |
| `import-catalog FILE`, `export-catalog` | The catalog as one YAML file |
| `forget-learned [--database NAME] [--yes]` | Forgets what was learned, to learn it again |
| `old-tables [--drop]` | (0.19.0) The tables of the full agent that are still in the database; `--drop` removes them |
| `api add/list/remove`, `mcp` | The tools for other programs |
| `roles`, `store ...` | Three roles only; the search in PostgreSQL |

## When something is wrong

| You see | Do |
|---|---|
| "I found nothing here about ..." | Ask in other words, or write on the *Teach* page which source holds it. New dashboard: *Refresh the dashboards* |
| A panel under "Not read" | The reason is written next to it (no access, no data in this period, too slow) |
| "their OpenSearch indices are in no database of Superset you may use" | A Grafana or Kibana panel reads an index that no OpenSearch database of Superset gives you: add it, or its access |
| "Also wanted for this answer, not read: ..." | The LLM asked for one more dashboard and it did not come in 10 seconds: ask about that dashboard |
| "The LLM is busy at the moment, still waiting for it" | Nothing: it has up to 90 seconds. A question that was asked before, or that the team taught, needs no LLM |
| "The LLM did not answer in time" | Ask again in a moment. Often: *Settings → LLM usage* shows what keeps it busy; its server may need more places (*slots*, *replicas*) for the number of people |
| "The LLM answered, but it did not fill in the form" (0.20.0) | The server of the LLM, or a gateway before it, lets no form through (JSON schema, tools, plain JSON are tried in turn). *Is it ready?*, line *LLM*, tries this form and says so |
| "You may not query ..." (0.20.0) | Superset, *List Roles*: one of your roles needs *database access on* this database. *Is it ready?*, line *Rights*, names the roles that have the chat and not the data |
| "The AI service did not answer" | Settings → LLM → *Test*. The figures shown are right |
| No "usual" value | Not one earlier day of history for this panel |
| A question goes to the wrong source | *Not right?* under the answer, or *Teach*: write the question with its *?*, then the sentence that settles it |
| A figure is missing and you do not know why | Settings → *Check everything* |
| No report at the hour | The *Daily reports* drawer says whether a scheduler runs |
| An answer says that a source did not answer in time | The other figures are right. The source is asked again at the next question, after a minute at most |
| "This answer was lost (the process that wrote it was stopped)" | An answer whose process stops is begun again by itself once, within a minute or two. This one was too old for that, or it stopped twice: ask for a shorter period or for fewer things. When it comes back, a worker is short of memory |
| The LLM test fails | `superset supagent test-llm` on a web host **and** on a worker host: it says which step fails (address, certificate, token, model). The certificate files must exist on every host |
| The learning did not run | *Is it ready?*, line *Background work*: no worker, or no beat. A run that hangs: **Stop**, then **Learn now** |
| A database is not learned | The run says why: left out by `learn.databases`, or the user `learn.user` may not read it |
| A wiki page is not read | Its line in *Documents* says why: the domain is not allowed, a certificate, a sign-in |
| Somebody sees no data | The chat reads with their own rights: give the databases in Superset, or `superset supagent init --viewer-data all` |
| No *Chat* | The person has none of the three roles |
